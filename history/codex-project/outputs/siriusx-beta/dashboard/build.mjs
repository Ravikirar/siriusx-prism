// Production build has no third-party dependencies, dev server, or source maps.
import { readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { MOCK_RECORDS } from './fixtures.mjs';
const root = dirname(fileURLToPath(import.meta.url));
const versionSource = await readFile(resolve(root, '../siriusx_optimizer/version.py'), 'utf8');
const version = versionSource.match(/^__version__ = "([0-9]+\.[0-9]+\.[0-9]+-rc\.[0-9]+)"$/m)?.[1];
if (!version) throw new Error('Release version unavailable');
const output = resolve(process.argv[2] || resolve(root, '../siriusx_optimizer/static/dashboard'));
await mkdir(output, { recursive: true });
for (const asset of ['styles.css', 'app.mjs', 'metrics.mjs', 'fixtures.mjs']) await copyFile(resolve(root, asset), resolve(output, asset));
const html = (await readFile(resolve(root, 'index.html'), 'utf8'))
  .replace('<span id="release-version">source preview</span>', `<span id="release-version">${version}</span>`)
  .replace('href="./styles.css"', 'href="/dashboard/styles.css"').replace('src="./app.mjs"', 'src="/dashboard/app.mjs"');
await writeFile(resolve(output, 'index.html'), html);
await writeFile(resolve(output, 'version.json'), JSON.stringify({ version }) + '\n');
await writeFile(resolve(output, 'metadata.json'), JSON.stringify({ source: 'MOCK_TEST_DATA', version, records: MOCK_RECORDS }) + '\n');
console.log(`Built production dashboard ${version} (${MOCK_RECORDS.length} synthetic metadata records)`);
