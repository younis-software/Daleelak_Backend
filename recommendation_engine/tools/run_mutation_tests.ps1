<#
.SYNOPSIS
    Runs mutation testing for recommendation_engine (Windows PowerShell 5.1 or PowerShell 7+).

.DESCRIPTION
    Thin wrapper around tools\mutation_test.py. It finds Python 3.9+, optionally sets
    RECOMMENDATION_DATASET_PATH for the test runs, and passes the options through.
    The dataset CSV is only read, never modified.

.EXAMPLE
    # full run, real-dataset tests enabled
    powershell -ExecutionPolicy Bypass -File .\tools\run_mutation_tests.ps1 -Dataset C:\data\amman_places_final_v3.csv

.EXAMPLE
    # validate the mutation catalogue only (no tests run, no file touched)
    .\tools\run_mutation_tests.ps1 -DryRun

.EXAMPLE
    # long run in slices of 10 minutes; repeat the same command until it reports COMPLETED
    .\tools\run_mutation_tests.ps1 -Dataset C:\data\amman_places_final_v3.csv -Resume -MaxSeconds 600

.EXAMPLE
    # restore source files if an earlier run was killed hard
    .\tools\run_mutation_tests.ps1 -Recover

.EXAMPLE
    # prove that interruption / crashes never leave a mutated file behind
    .\tools\run_mutation_tests.ps1 -SelfTest
#>
[CmdletBinding()]
param(
    [string]$Dataset,
    [ValidateSet('all', 'curated', 'ast')][string]$Origin = 'all',
    [string]$File,
    [string]$Id,
    [int]$Limit = 0,
    [double]$MaxSeconds = 0,
    [switch]$Resume,
    [switch]$DryRun,
    [switch]$Recover,
    [switch]$OnlyRelevant,
    [switch]$SkipFinalBaseline,
    [switch]$SelfTest,
    [double]$FailUnder = -1
)

$ErrorActionPreference = 'Stop'
$toolsDir = $PSScriptRoot
if (-not $toolsDir) { $toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Path }
$projectRoot = Split-Path -Parent $toolsDir

function Find-Python {
    $candidates = @(
        @{ Exe = 'py';      Args = @('-3') },
        @{ Exe = 'python';  Args = @() },
        @{ Exe = 'python3'; Args = @() }
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $checkArgs = @($c.Args) + @('-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)')
            & $c.Exe @checkArgs *> $null
            if ($LASTEXITCODE -eq 0) { return $c }
        } catch { }
    }
    return $null
}

$python = Find-Python
if (-not $python) {
    Write-Error 'Python 3.9 or newer was not found on PATH (tried: py -3, python, python3).'
    exit 2
}

$oldDataset = $env:RECOMMENDATION_DATASET_PATH
$oldUtf8 = $env:PYTHONUTF8
$exitCode = 0
Push-Location $projectRoot
try {
    $env:PYTHONUTF8 = '1'
    if ($Dataset) {
        if (-not (Test-Path -LiteralPath $Dataset -PathType Leaf)) {
            Write-Error "Dataset file not found: $Dataset"
            exit 2
        }
        $env:RECOMMENDATION_DATASET_PATH = (Resolve-Path -LiteralPath $Dataset).Path
    }

    # pytest is needed for the baseline and for every mutant
    $pytestCheck = @($python.Args) + @('-m', 'pytest', '--version')
    & $python.Exe @pytestCheck *> $null
    if ($LASTEXITCODE -ne 0 -and -not $Recover -and -not $DryRun) {
        Write-Error 'pytest is not installed for this Python. Run: python -m pip install -r requirements.txt'
        exit 2
    }

    if ($SelfTest) {
        $pyArgs = @($python.Args) + @('-B', (Join-Path $toolsDir 'selftest_safety.py'))
    } else {
        $pyArgs = @($python.Args) + @('-B', (Join-Path $toolsDir 'mutation_test.py'), '--origin', $Origin)
        if ($File)              { $pyArgs += @('--file', $File) }
        if ($Id)                { $pyArgs += @('--id', $Id) }
        if ($Limit -gt 0)       { $pyArgs += @('--limit', "$Limit") }
        if ($MaxSeconds -gt 0)  { $pyArgs += @('--max-seconds', "$MaxSeconds") }
        if ($FailUnder -ge 0)   { $pyArgs += @('--fail-under', "$FailUnder") }
        if ($Resume)            { $pyArgs += '--resume' }
        if ($DryRun)            { $pyArgs += '--dry-run' }
        if ($Recover)           { $pyArgs += '--recover' }
        if ($OnlyRelevant)      { $pyArgs += '--only-relevant' }
        if ($SkipFinalBaseline) { $pyArgs += '--skip-final-baseline' }
    }

    & $python.Exe @pyArgs
    $exitCode = $LASTEXITCODE
}
finally {
    # never leave the caller's environment changed
    $env:RECOMMENDATION_DATASET_PATH = $oldDataset
    $env:PYTHONUTF8 = $oldUtf8
    Pop-Location
}
exit $exitCode
