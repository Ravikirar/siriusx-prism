import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const base = new URL('../siriusx_beta5/dashboard/', import.meta.url);
const user = readFileSync(new URL('index.html', base), 'utf8');
const admin = readFileSync(new URL('admin.html', base), 'utf8');
const userJs = readFileSync(new URL('app.mjs', base), 'utf8');
const adminJs = readFileSync(new URL('admin.mjs', base), 'utf8');

test('user and owner panels state free testing and metadata-only scope', () => {
  assert.match(user, /Private beta — free testing/);
  assert.match(admin, /nobody is charged/);
  assert.match(user, /Prompts, responses, and keys are not stored/);
  assert.doesNotMatch(userJs + adminJs, /innerHTML|localStorage|sessionStorage|document\.cookie/);
});

test('each credential is cleared before requesting its own metadata endpoint', () => {
  assert.match(userJs, /token\.value = ''/);
  assert.match(adminJs, /token\.value = ''/);
  assert.match(userJs, /fetch\('\/beta\/metadata'/);
  assert.match(adminJs, /fetch\('\/beta\/admin\/metadata'/);
  assert.doesNotMatch(userJs, /\/beta\/admin\/metadata/);
});
