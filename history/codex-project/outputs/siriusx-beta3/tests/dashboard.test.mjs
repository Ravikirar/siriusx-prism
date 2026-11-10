import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const html = readFileSync(new URL('../siriusx_beta3/dashboard/index.html', import.meta.url), 'utf8');
const js = readFileSync(new URL('../siriusx_beta3/dashboard/app.mjs', import.meta.url), 'utf8');

test('dashboard explains metadata retention without showing content fields', () => {
  assert.match(html, /derived request metadata/);
  assert.doesNotMatch(html, /raw prompt|raw completion/i);
  assert.match(js, /textContent/);
  assert.doesNotMatch(js, /innerHTML|localStorage|sessionStorage/);
});

test('owner bearer stays only in active fetch and the input is cleared', () => {
  assert.match(js, /token\.value = ''/);
  assert.match(js, /Authorization: `Bearer \$\{bearer\}`/);
  assert.doesNotMatch(js, /console\.|document\.cookie/);
});
