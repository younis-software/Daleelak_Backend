// One-time preparation. No user locations or API keys are sent to the providers.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { jar, javaArgs, javaTool, storage } from './runtime.mjs';

mkdirSync(storage, { recursive: true });
process.chdir(storage);

function run(command, args) {
  execFileSync(command, args, { windowsHide: true, stdio: 'inherit' });
}

function obtain(file, url, sha) {
  const temp = file + '.part';
  const ready = existsSync(file);
  if (!ready) run('curl', ['-fSL', '--proto', '=https', '--retry', '2', '-o', temp, url]);
  if (sha && createHash('sha256').update(readFileSync(ready ? file : temp)).digest('hex') !== sha) {
    throw new Error('Unexpected GraphHopper artifact. Check the file in .routing.');
  }
  if (!ready) renameSync(temp, file);
}

obtain(jar, 'https://repo.maven.apache.org/maven2/com/graphhopper/graphhopper-web/9.1/' + jar,
  'f74b20c46373a4477669e201d5ec6fd8f4c816185c4b4df385bbd14f19b0aa97');
obtain('jordan.osm.pbf', 'https://download.geofabrik.de/asia/jordan-latest.osm.pbf');
run(javaTool('javac'), ['-proc:none', '-cp', jar, '-d', '.',
  fileURLToPath(new URL('DrivingRoutes.java', import.meta.url))]);
run(javaTool('java'), [...javaArgs, 'prepare']);
console.log('Jordan car routing ready. Road data © OpenStreetMap contributors, ODbL.');
