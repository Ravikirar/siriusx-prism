import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
test('production build is reproducible, versioned, content-blind and dev-server-free', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'siriusx-build-'));
  try {
    for (const name of ['a', 'b']) execFileSync(process.execPath, ['build.mjs', join(directory, name)], { cwd: new URL('..', import.meta.url) });
    const names = await readdir(join(directory, 'a'));
    assert.deepEqual(names.sort(), ['app.mjs', 'fixtures.mjs', 'index.html', 'metadata.json', 'metrics.mjs', 'styles.css', 'version.json'].sort());
    for (const name of names) assert.deepEqual(await readFile(join(directory, 'a', name)), await readFile(join(directory, 'b', name)));
    const { version } = JSON.parse(await readFile(join(directory, 'a/version.json'), 'utf8'));
    const source = await readFile(new URL('../../siriusx_optimizer/version.py', import.meta.url), 'utf8');
    assert.equal(version, source.match(/^__version__ = "([^"]+)"$/m)[1]);
    const metadata = JSON.parse(await readFile(join(directory, 'a/metadata.json'), 'utf8'));
    assert.equal(metadata.source, 'MOCK_TEST_DATA'); assert.equal(metadata.records.length, 16);
    assert.match(await readFile(join(directory, 'a/index.html'), 'utf8'), new RegExp(version.replaceAll('.', '\\.')));
  } finally { await rm(directory, { recursive: true, force: true }); }
});
