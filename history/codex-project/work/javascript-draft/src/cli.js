import { readFile } from 'node:fs/promises';
import { plan, telemetry } from './index.js';
try {
  if (!process.argv[2]) throw new Error('Usage: node src/cli.js <metadata.json>');
  const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
  const decision = plan(input);
  console.log(JSON.stringify({ decision, telemetry: telemetry(input, decision) }, null, 2));
} catch { console.error('Planning failed: check the metadata file and schema. No request was forwarded.'); process.exitCode = 1; }
