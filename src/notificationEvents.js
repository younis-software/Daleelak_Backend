import { EventEmitter } from 'node:events';

// Send only an invalidation. Reading data always requires a fresh authorization check.
const events = new EventEmitter();

export function notifyAccount(id, kind = 'inbox') {
    events.emit(String(id), kind);
}

export function watchAccount(req, res) {
    const key = String(req.userId);
    res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store, no-transform', 'X-Accel-Buffering': 'no' });
    const send = kind => res.write('data: ' + kind + '\n\n');
    events.on(key, send);
    send('ready');
    const heartbeat = setInterval(() => res.write(': keepalive\n\n'), 25000);
    const expiry = setTimeout(() => res.end(), 15 * 60 * 1000);
    res.once('close', () => {
        clearInterval(heartbeat);
        clearTimeout(expiry);
        events.off(key, send);
    });
}
