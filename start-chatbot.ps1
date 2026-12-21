[CmdletBinding()]
param([switch]$CheckOnly, [ValidateRange(0,65535)][int]$Port = 0)
$ErrorActionPreference = 'Stop'
$backend = $PSScriptRoot
$python = @('.venv','venv') | ForEach-Object { Join-Path $backend "$_\Scripts\python.exe" } | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) { throw 'No .venv or venv Python interpreter exists in Daleelak_Backend.' }
if (-not $Port) {
    $baseUrl = $env:CHATBOT_URL
    if (-not $baseUrl) {
        Get-Content -LiteralPath (Join-Path $backend '.env') -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_ -match '^\s*CHATBOT_URL\s*=\s*(.*?)\s*$') { $baseUrl = $matches[1].Trim().Trim([char]34,[char]39) }
        }
    }
    if (-not $baseUrl) { $baseUrl = 'http://127.0.0.1:5001' }
    $Port = ([uri]$baseUrl).Port
}
if ($Port -lt 1) { throw 'CHATBOT_URL must specify a valid HTTP port.' }
if (-not $CheckOnly) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
        if ($health.status -eq 'ok' -and $health.service -eq 'daleelak-chatbot') {
            Write-Host "Chatbot already running on port $Port."
            return
        }
    } catch { }
}
# Discover modules without loading slow native ML DLLs twice; server startup imports them.
$probeCodeText = "import importlib.util; mods=('flask','pandas','numpy','sklearn','groq','dotenv','requests','pytest'); missing=[m for m in mods if importlib.util.find_spec(m) is None]; print('Missing modules: '+', '.join(missing) if missing else 'Required modules found'); raise SystemExit(bool(missing))"
$oldPreference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    $version = & $python --version 2>&1
    $versionCode = $LASTEXITCODE
    if ($versionCode -eq 0) {
        $probe = & $python -c $probeCodeText 2>&1
        $probeCode = $LASTEXITCODE
        $pipCheck = & $python -m pip check 2>&1
        $pipCode = $LASTEXITCODE
    }
} finally { $ErrorActionPreference = $oldPreference }
if ($versionCode -ne 0) { throw "Cannot run $python. Repair its base Python installation." }
if ($probeCode -ne 0 -or $pipCode -ne 0) {
    Write-Host "Installing missing/broken requirements into $python ..."
    & $python -m pip install -r (Join-Path $backend 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Python dependency conflicts remain.' }
    & $python -c $probeCodeText
    if ($LASTEXITCODE -ne 0) { throw 'A required Python module is still missing.' }
}
Write-Host "Python ready: $python ($($version -join ' '))"
if ($CheckOnly) { return }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Port $Port is occupied by another service. Close it or correct CHATBOT_URL."
}
$logDirectory = Join-Path (Split-Path -Parent $backend) '.daleelak-logs'
$null = New-Item -ItemType Directory -Path $logDirectory -Force
$env:DALEELAK_LOG_DIR = $logDirectory
$env:CHATBOT_PORT = [string]$Port
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location -LiteralPath $backend
Write-Host "Starting chatbot: http://127.0.0.1:$Port"
& $python -u (Join-Path $backend 'chatbot.py')
if ($LASTEXITCODE -ne 0) { throw "Chatbot exited with code $LASTEXITCODE." }
