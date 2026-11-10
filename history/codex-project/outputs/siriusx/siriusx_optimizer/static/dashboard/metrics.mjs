// Strict mock view model. This is not an expansion of persisted TelemetryRecord.
export const STRATEGIES = Object.freeze(['NO_OP', 'CACHE_ALIGN', 'DEDUPLICATE', 'PRUNE_CONTEXT', 'NATIVE_COMPACTION', 'SEMANTIC_COMPRESSION', 'MODEL_ROUTE', 'RAW_FORWARD', 'STOP']);
export const REASONS = Object.freeze(['NO_MEANINGFUL_SAVING', 'CACHE_PREFIX_PRESERVED', 'DUPLICATE_CONTEXT_FOUND', 'LOW_RELEVANCE_CONTEXT_FOUND', 'NATIVE_COMPACTION_PREFERRED', 'SEMANTIC_COMPRESSION_PROFITABLE', 'CHEAPER_MODEL_ROUTE_PROFITABLE', 'COMPRESSION_COST_EXCEEDS_SAVING', 'QUALITY_BELOW_FLOOR', 'EVALUATOR_FAILED', 'OPTIMIZER_FAILED', 'PRIVACY_POLICY_BLOCKED', 'USER_BYPASS_REQUESTED']);
export const MODELS = Object.freeze(['sx-balanced-test', 'sx-fast-test', 'sx-reasoning-test']);
export const FIELDS = Object.freeze(['requestId', 'timestampBucket', 'originalTokens', 'tokensSent', 'strategy', 'reason', 'model', 'costBefore', 'targetCostAfter', 'compressorCost', 'infrastructureCost', 'latencyPenalty', 'qualityLoss', 'costBasis', 'latencyChangeMs', 'cacheEligible', 'cacheBeforeHit', 'cacheUsed', 'cacheImpact', 'cacheDiscountDestroyed', 'qualityResult', 'fallbackAction', 'outcome']);
const MONEY_FIELDS = ['costBefore', 'compressorCost', 'infrastructureCost', 'latencyPenalty', 'qualityLoss', 'cacheDiscountDestroyed'];
export function money(value) {
  if (typeof value !== 'string' || !/^\d{1,9}\.\d{6}$/.test(value)) throw new Error('Dashboard metadata rejected');
  return BigInt(value.replace('.', ''));
}
function reject() { throw new Error('Dashboard metadata rejected'); }
export function validateRecords(records) {
  if (!Array.isArray(records) || records.length > 10000) reject();
  const seen = new Set();
  for (const row of records) {
    if (!row || Object.getPrototypeOf(row) !== Object.prototype || Object.keys(row).length !== FIELDS.length || Object.keys(row).some(key => !FIELDS.includes(key))) reject();
    if (typeof row.requestId !== 'string' || !/^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i.test(row.requestId) || seen.has(row.requestId)) reject();
    seen.add(row.requestId);
    if (typeof row.timestampBucket !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:00:00Z$/.test(row.timestampBucket) || !Number.isFinite(Date.parse(row.timestampBucket)) || new Date(row.timestampBucket).toISOString().replace('.000', '') !== row.timestampBucket) reject();
    if (!STRATEGIES.includes(row.strategy) || !REASONS.includes(row.reason) || !MODELS.includes(row.model)) reject();
    if (!['ESTIMATED', 'ACTUAL'].includes(row.costBasis) || !['SENT', 'STOPPED'].includes(row.outcome) || !['NONE', 'RAW_FORWARD', 'STOP'].includes(row.fallbackAction) || !['PASS', 'WARN', 'FAIL', 'UNKNOWN'].includes(row.qualityResult) || !['PRESERVED', 'IMPROVED', 'REDUCED', 'DESTROYED', 'NOT_APPLICABLE'].includes(row.cacheImpact)) reject();
    if (!Number.isSafeInteger(row.originalTokens) || row.originalTokens < 0 || row.originalTokens > 100000000 || !(row.tokensSent === null || Number.isSafeInteger(row.tokensSent) && row.tokensSent >= 0 && row.tokensSent <= 100000000)) reject();
    if (![row.cacheEligible, row.cacheBeforeHit].every(value => typeof value === 'boolean') || !(row.cacheUsed === null || typeof row.cacheUsed === 'boolean')) reject();
    if (row.cacheBeforeHit && !row.cacheEligible || row.cacheUsed && !row.cacheEligible) reject();
    if (!(row.latencyChangeMs === null || Number.isSafeInteger(row.latencyChangeMs) && Math.abs(row.latencyChangeMs) <= 3600000)) reject();
    for (const key of MONEY_FIELDS) money(row[key]);
    if (row.targetCostAfter !== null) money(row.targetCostAfter);
    if (row.outcome === 'STOPPED') {
      if (row.strategy !== 'STOP' || row.fallbackAction !== 'STOP' || row.tokensSent !== null || row.targetCostAfter !== null || row.latencyChangeMs !== null || row.cacheUsed !== null) reject();
    } else {
      if (row.strategy === 'STOP' || row.fallbackAction === 'STOP' || row.tokensSent === null || row.targetCostAfter === null || row.cacheUsed === null) reject();
      if ((['NO_OP', 'RAW_FORWARD'].includes(row.strategy) || row.fallbackAction === 'RAW_FORWARD') && row.tokensSent !== row.originalTokens) reject();
      if (row.fallbackAction === 'NONE' && !['NO_OP', 'RAW_FORWARD'].includes(row.strategy) && row.qualityResult !== 'PASS') reject();
    }
    if (row.reason === 'EVALUATOR_FAILED' && row.qualityResult !== 'UNKNOWN') reject();
    if (row.reason === 'PRIVACY_POLICY_BLOCKED' && row.outcome !== 'STOPPED') reject();
  }
  return records;
}
export function costAfter(row) {
  if (row.targetCostAfter === null) return null;
  return money(row.targetCostAfter) + money(row.compressorCost) + money(row.infrastructureCost) + money(row.latencyPenalty) + money(row.qualityLoss);
}
export function netSaving(row) {
  const after = costAfter(row);
  return after === null ? null : money(row.costBefore) - after;
}
export function isOptimized(row) {
  return row.outcome === 'SENT' && row.fallbackAction === 'NONE' && !['NO_OP', 'RAW_FORWARD'].includes(row.strategy);
}
export function aggregate(records) {
  validateRecords(records);
  const sent = records.filter(row => row.outcome === 'SENT');
  const latencies = sent.filter(row => row.latencyChangeMs !== null);
  const cacheBaseline = sent.filter(row => row.cacheBeforeHit);
  const total = records.length;
  return {
    total, sent: sent.length, optimized: sent.filter(isOptimized).length,
    untouched: sent.filter(row => !isOptimized(row)).length, stopped: total - sent.length,
    tokensAvoided: sent.reduce((sum, row) => sum + row.originalTokens - row.tokensSent, 0),
    netSaved: sent.reduce((sum, row) => sum + netSaving(row), 0n),
    compressorCost: records.reduce((sum, row) => sum + money(row.compressorCost), 0n),
    averageLatencyMs: latencies.length ? latencies.reduce((sum, row) => sum + row.latencyChangeMs, 0) / latencies.length : null,
    latencySamples: latencies.length,
    cacheRetention: cacheBaseline.length ? cacheBaseline.filter(row => row.cacheUsed).length / cacheBaseline.length : null,
    cacheRetained: cacheBaseline.filter(row => row.cacheUsed).length, cacheBaseline: cacheBaseline.length,
    fallbackCount: records.filter(row => row.fallbackAction !== 'NONE').length,
    fallbackRate: total ? records.filter(row => row.fallbackAction !== 'NONE').length / total : null,
    evaluatorFailures: records.filter(row => row.reason === 'EVALUATOR_FAILED').length,
    evaluatorFailureRate: total ? records.filter(row => row.reason === 'EVALUATOR_FAILED').length / total : null,
    actualCount: sent.filter(row => row.costBasis === 'ACTUAL').length,
    estimatedCount: sent.filter(row => row.costBasis === 'ESTIMATED').length,
    distribution: STRATEGIES.map(strategy => ({ strategy, count: records.filter(row => row.strategy === strategy).length })),
  };
}
export function filterRecords(records, { strategy = 'ALL', outcome = 'ALL', hours = 'ALL' } = {}) {
  validateRecords(records);
  if (!['ALL', ...STRATEGIES].includes(strategy) || !['ALL', 'OPTIMIZED', 'UNTOUCHED', 'STOPPED', 'FALLBACK'].includes(outcome) || !['ALL', '1', '3'].includes(hours)) reject();
  const latest = records.length ? Math.max(...records.map(row => Date.parse(row.timestampBucket))) : 0;
  return records.filter(row => (strategy === 'ALL' || row.strategy === strategy) &&
    (hours === 'ALL' || Date.parse(row.timestampBucket) > latest - Number(hours) * 3600000) &&
    (outcome === 'ALL' || outcome === 'OPTIMIZED' && isOptimized(row) || outcome === 'UNTOUCHED' && row.outcome === 'SENT' && !isOptimized(row) || outcome === 'STOPPED' && row.outcome === 'STOPPED' || outcome === 'FALLBACK' && row.fallbackAction !== 'NONE'));
}
export function formatMoney(micro, digits = 4) {
  if (micro === null) return '—';
  if (typeof micro !== 'bigint' || ![2, 4, 6].includes(digits)) reject();
  const negative = micro < 0n;
  const absolute = negative ? -micro : micro;
  const divisor = 10n ** BigInt(6 - digits);
  const rounded = (absolute + divisor / 2n) / divisor;
  const scale = 10n ** BigInt(digits);
  return `${negative ? '−' : ''}$${rounded / scale}.${String(rounded % scale).padStart(digits, '0')}`;
}
export function exportMetadata(records) {
  validateRecords(records);
  return JSON.stringify({ mode: 'MOCK_TEST_DATA', records: records.map(row => Object.fromEntries(FIELDS.map(key => [key, row[key]]))) }, null, 2);
}
