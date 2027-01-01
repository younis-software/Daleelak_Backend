import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { javaArgs, javaTool, storage } from './runtime.mjs';

let worker;
let sequence = 0;

function startWorker() {
  const child = spawn(javaTool('java'), javaArgs, {
    cwd: storage, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
  });
  const pending = new Map();
  function stop() {
    if (worker?.child === child) worker = undefined;
    if (!child.killed && child.exitCode === null) child.kill();
    for (const job of pending.values()) {
      clearTimeout(job.timer);
      job.reject(new Error('Driving routes unavailable'));
    }
    pending.clear();
  }
  child.once('error', stop);
  child.once('exit', stop);
  child.stdin.once('error', stop);
  const lines = createInterface({ input: child.stdout });
  lines.on('line', line => {
    const [id, ...values] = line.split(' ');
    const job = pending.get(id);
    if (!job) return;
    const metres = values.map(Number);
    if (metres.length !== job.count || !metres.every(Number.isFinite)) return stop();
    clearTimeout(job.timer);
    pending.delete(id);
    job.resolve(metres);
  });
  return { child, pending, stop };
}

// The worker never persists coordinates. Keep only in-flight requests.
export function drivingMetres([lng, lat], places) {
  if (!places.length) return Promise.resolve([]);
  const pairs = places.flatMap(p => [Number(p.latitude), Number(p.longitude)]);
  if (![lat, lng, ...pairs].every(Number.isFinite)) throw new Error('Invalid route input');
  const { child, pending, stop } = worker ??= startWorker();
  if (pending.size >= 8) throw new Error('Routing queue is full');
  const id = String(++sequence);
  return new Promise((resolve, reject) => {
    const timer = setTimeout(stop, 10500);
    pending.set(id, { resolve, reject, count: places.length, timer });
    child.stdin.write([id, lat, lng, ...pairs].join(' ') + '\n');
  });
}

export function stopRouting() {
  worker?.stop();
}

// Compare all eligible routes *before* the card limit. Keep the direct
// measurement in a separate field, never substitute it for a missing route.
export function rankDriving(places, distances) {
  if (places.length !== distances.length) throw new Error('Incomplete driving matrix');
  return places.flatMap((place, i) => {
    const metres = distances[i];
    if (!Number.isFinite(metres) || metres < 0) return [];
    return [{ ...place, distance_meters: metres, distance_mode: 'driving' }];
  }).sort((a, b) => a.distance_meters - b.distance_meters || a.place_id - b.place_id);
}
