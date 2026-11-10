// Development static server: loopback only, explicit file allowlist, no request logging.
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
const root = path.dirname(fileURLToPath(import.meta.url));
const files = new Map([['/', ['index.html', 'text/html; charset=utf-8']], ['/index.html', ['index.html', 'text/html; charset=utf-8']], ['/styles.css', ['styles.css', 'text/css; charset=utf-8']], ['/app.mjs', ['app.mjs', 'text/javascript; charset=utf-8']], ['/metrics.mjs', ['metrics.mjs', 'text/javascript; charset=utf-8']], ['/fixtures.mjs', ['fixtures.mjs', 'text/javascript; charset=utf-8']]]);
export function createServer() {
  return http.createServer(async (request, response) => {
    const headers = {
      'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'Cache-Control': 'no-store',
      'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
    };
    // Query strings, paths outside the allowlist, and methods with bodies are rejected.
    const match = files.get(request.url);
    if (!match || !['GET', 'HEAD'].includes(request.method)) {
      response.writeHead(404, { ...headers, 'Content-Type': 'text/plain' }); response.end('Not found'); return;
    }
    try {
      const body = await readFile(path.join(root, match[0]));
      response.writeHead(200, { ...headers, 'Content-Type': match[1] }); response.end(request.method === 'HEAD' ? undefined : body);
    } catch { response.writeHead(500, { ...headers, 'Content-Type': 'text/plain' }); response.end('Dashboard unavailable'); }
  });
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.SIRIUSX_DASHBOARD_PORT || 4173);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('Invalid dashboard port');
  const server = createServer();
  server.on('error', () => { process.stderr.write('Dashboard server could not start.\n'); process.exitCode = 1; });
  server.listen(port, '127.0.0.1', () => process.stdout.write(`SiriusX mock dashboard: http://127.0.0.1:${port}\n`));
}
