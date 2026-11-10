import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const html = readFileSync(new URL('../siriusx_beta4/dashboard/index.html', import.meta.url), 'utf8');
const js = readFileSync(new URL('../siriusx_beta4/dashboard/app.mjs', import.meta.url), 'utf8');

test('private-user dashboard states metadata retention and tenant scope', () => {
  assert.match(html, /derived request metadata/);
  assert.match(html, /only your request metadata/);
  assert.doesNotMatch(js, /data\.spend|lifetime_reserved_usd/);
  assert.doesNotMatch(js, /innerHTML|localStorage|sessionStorage|document\.cookie/);
});

test('bearer is cleared before displaying per-client metrics', () => {
  assert.match(js, /token\.value = ''/);
  assert.match(js, /Authorization: `Bearer \$\{bearer\}`/);
  assert.match(js, /data\.summary\.estimated_provider_cost_usd/);
});
