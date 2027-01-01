import { existsSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const storage = fileURLToPath(new URL('../.routing/', import.meta.url));
export const jar = 'graphhopper-web-9.1.jar';
export const javaArgs = ['-XX:ActiveProcessorCount=2', '-Xmx1152m', '-cp', '.' + delimiter + jar, 'DrivingRoutes'];

export function javaTool(name) {
  const file = process.platform === 'win32' ? name + '.exe' : name;
  const homes = [process.env.JAVA_HOME];
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) {
    homes.push(join(process.env.LOCALAPPDATA, 'DevTools', 'jdk-17'));
  }
  const home = homes.find(dir => dir && existsSync(join(dir, 'bin', file)));
  return home ? join(home, 'bin', file) : file;
}
