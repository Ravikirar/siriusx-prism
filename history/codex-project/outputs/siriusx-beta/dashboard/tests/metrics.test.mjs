import test from 'node:test';
import assert from 'node:assert/strict';
import { MOCK_RECORDS } from '../fixtures.mjs';
import { aggregate, costAfter, netSaving, money, formatMoney, filterRecords, validateRecords, exportMetadata } from '../metrics.mjs';
const sample = (changes = {}) => ({ ...MOCK_RECORDS[1], ...changes });

test('aggregate has exact all-in net value, sent tokens, and operational denominators', () => {
  const stats = aggregate(MOCK_RECORDS);
  assert.equal(stats.total, 16); assert.equal(stats.optimized, 9); assert.equal(stats.untouched, 6); assert.equal(stats.stopped, 1);
  assert.equal(stats.tokensAvoided, 337000); assert.equal(stats.netSaved, 1558000n); assert.equal(stats.compressorCost, 94000n);
  assert.equal(stats.cacheRetention, 0.75); assert.equal(stats.cacheBaseline, 4); assert.equal(stats.cacheRetained, 3);
  assert.equal(stats.fallbackRate, 4 / 16); assert.equal(stats.evaluatorFailureRate, 1 / 16);
  assert.equal(stats.averageLatencyMs, 35 / 15); assert.equal(stats.actualCount, 3); assert.equal(stats.estimatedCount, 12);
  assert.equal(stats.distribution.reduce((sum, entry) => sum + entry.count, 0), 16);
});
test('cache discount destroyed is explanatory, never charged twice', () => {
  const record = MOCK_RECORDS[5];
  assert.equal(costAfter(record), 105000n); assert.equal(netSaving(record), 125000n);
  assert.equal(costAfter(sample({ cacheDiscountDestroyed: '5.000000' })), costAfter(sample()));
});
test('raw fallback overhead produces negative net value without token savings', () => {
  const summary = aggregate([MOCK_RECORDS[7]]);
  assert.equal(summary.netSaved, -19000n); assert.equal(summary.tokensAvoided, 0); assert.equal(summary.optimized, 0); assert.equal(summary.untouched, 1);
});
test('privacy stops do not claim avoided upstream tokens or dollars', () => {
  const summary = aggregate([MOCK_RECORDS[9]]);
  assert.equal(summary.tokensAvoided, 0); assert.equal(summary.netSaved, 0n); assert.equal(summary.averageLatencyMs, null);
  assert.equal(netSaving(MOCK_RECORDS[9]), null); assert.equal(costAfter(MOCK_RECORDS[9]), null);
});
test('cache retention excludes misses and stopped requests from denominator', () => {
  const summary = aggregate([MOCK_RECORDS[0], MOCK_RECORDS[1], MOCK_RECORDS[5], { ...MOCK_RECORDS[9], cacheEligible: true, cacheBeforeHit: true }]);
  assert.equal(summary.cacheRetention, 1 / 2); assert.equal(summary.cacheBaseline, 2);
});
test('quality FAIL is distinct from evaluator error', () => {
  assert.equal(aggregate([MOCK_RECORDS[7]]).evaluatorFailureRate, 0);
  assert.equal(aggregate([MOCK_RECORDS[8]]).evaluatorFailureRate, 1);
});
test('empty metrics use N/A for rates and latency', () => {
  const stats = aggregate([]);
  assert.equal(stats.netSaved, 0n); assert.equal(stats.cacheRetention, null); assert.equal(stats.fallbackRate, null);
  assert.equal(stats.evaluatorFailureRate, null); assert.equal(stats.averageLatencyMs, null); assert.equal(stats.total, 0);
});
test('money remains exact for micro-dollar sums and large sums', () => {
  assert.equal(money('0.000001') + money('0.000002'), 3n);
  assert.equal(money('999999999.999999') * 10000n, 9999999999999990000n);
  assert.equal(formatMoney(-1n, 6), '−$0.000001'); assert.equal(formatMoney(999999n, 2), '$1.00');
  for (const bad of [0.1, 'NaN', '-0.010000', '0.1', '1e3', '0.0000001']) assert.throws(() => money(bad), /^Error: Dashboard metadata rejected$/);
});
test('all filters change the same population used by aggregate metrics and exports', () => {
  const filtered = filterRecords(MOCK_RECORDS, { strategy: 'SEMANTIC_COMPRESSION', outcome: 'OPTIMIZED' });
  assert.equal(filtered.length, 2); assert.equal(aggregate(filtered).compressorCost, 75000n);
  assert.equal(JSON.parse(exportMetadata(filtered)).records.length, 2);
  assert.equal(filterRecords(MOCK_RECORDS, { hours: '1' }).length, 10);
  assert.equal(filterRecords(MOCK_RECORDS, { hours: '3' }).length, 14);
  assert.equal(filterRecords(MOCK_RECORDS, { strategy: 'NO_OP', outcome: 'OPTIMIZED' }).length, 0);
});
test('negative token reductions are retained instead of clamped into savings', () => {
  assert.equal(aggregate([sample({ tokensSent: 60000 })]).tokensAvoided, -10000);
});
test('unknown and nested sensitive fields reject the whole export with a fixed error', () => {
  for (const key of ['prompt', 'messages', 'response', 'authorization', 'api_key', 'embedding', 'extension']) {
    const record = sample({ [key]: { content: '秘密_SUPER_SECRET_🔐' } });
    assert.throws(() => exportMetadata([record]), error => error.message === 'Dashboard metadata rejected' && !error.message.includes('秘密'));
  }
});
test('free-text secrets cannot enter allowlisted model, ID, enums, timestamps or money', () => {
  for (const key of ['model', 'requestId', 'strategy', 'reason', 'cacheImpact', 'qualityResult', 'costBasis', 'costBefore', 'timestampBucket']) {
    assert.throws(() => validateRecords([sample({ [key]: 'sk-秘密_SECRET' })]), /^Error: Dashboard metadata rejected$/);
  }
});
test('invalid values and inconsistent outcomes fail closed', () => {
  for (const changes of [{ originalTokens: NaN }, { tokensSent: -1 }, { originalTokens: 1.5 }, { latencyChangeMs: Infinity }, { cacheUsed: {} }, { outcome: 'STOPPED' }, { strategy: 'NO_OP', tokensSent: 1 }, { qualityResult: 'UNKNOWN' }, { timestampBucket: '2026-02-31T10:00:00Z' }]) {
    assert.throws(() => validateRecords([sample(changes)]), /^Error: Dashboard metadata rejected$/);
  }
  assert.throws(() => validateRecords([sample(), sample()]));
});
test('thousands of writes/exported metadata retain exact monetary arithmetic', () => {
  const rows = Array.from({ length: 5000 }, (_, index) => sample({ requestId: `a0000000-0000-4000-8000-${String(index).padStart(12, '0')}`, costBefore: '0.000003', targetCostAfter: '0.000002', infrastructureCost: '0.000000' }));
  assert.equal(aggregate(rows).netSaved, 5000n); assert.equal(JSON.parse(exportMetadata(rows)).records.length, 5000);
});
