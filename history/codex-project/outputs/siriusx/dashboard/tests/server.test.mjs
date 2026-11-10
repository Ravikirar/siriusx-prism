import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from '../serve.mjs';
test('local static server has a closed file allowlist and no network/content endpoints', async () => {
  const server = createServer(); await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  try {
    const page = await fetch(origin);
    assert.equal(page.status, 200); assert.match(page.headers.get('content-security-policy'), /connect-src 'none'/);
    assert.equal(page.headers.get('cache-control'), 'no-store'); assert.equal(page.headers.get('x-content-type-options'), 'nosniff');
    const html = await page.text(); assert.match(html, /METADATA ONLY/); assert.match(html, /TEST DATA/); assert.doesNotMatch(html, /<iframe|<textarea|type="password"/);
    for (const pathname of ['/metrics.mjs', '/fixtures.mjs', '/app.mjs', '/styles.css']) assert.equal((await fetch(origin + pathname)).status, 200);
    for (const pathname of ['/package.json', '/tests/metrics.test.mjs', '/api/telemetry', '/?secret=秘密', '/.env']) {
      const response = await fetch(origin + pathname); assert.equal(response.status, 404); assert.equal(await response.text(), 'Not found');
    }
    const upload = await fetch(origin, { method: 'POST', body: '秘密_SECRET' }); assert.equal(upload.status, 404); assert.equal(await upload.text(), 'Not found');
  } finally { await new Promise(resolve => server.close(resolve)); }
});
