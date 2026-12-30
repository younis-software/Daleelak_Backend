// Public invalidation only. Never stream pending submissions or owner details.
const clients = new Set();

export function watchPlaces(req, res) {
  res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache, no-transform', 'X-Accel-Buffering': 'no' });
  res.write('retry: 5000\n\n');
  clients.add(res);
  const timer = setInterval(() => res.write(': keepalive\n\n'), 25000);
  res.once('close', () => {
    clearInterval(timer);
    clients.delete(res);
  });
}

export function notifyPlaces(event = 'hours') {
  for (const client of clients) client.write('data: ' + event + '\n\n');
}
