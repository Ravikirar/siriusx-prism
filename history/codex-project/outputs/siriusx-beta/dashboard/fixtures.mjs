// All tokens, prices, observations, models and identifiers below are synthetic TEST DATA.
import { validateRecords } from './metrics.mjs';
const zero = '0.000000';
const base = {
  timestampBucket: '2026-09-26T10:00:00Z', originalTokens: 50000, tokensSent: 50000,
  strategy: 'NO_OP', reason: 'NO_MEANINGFUL_SAVING', model: 'sx-balanced-test',
  costBefore: '0.140000', targetCostAfter: '0.140000', compressorCost: zero,
  infrastructureCost: zero, latencyPenalty: zero, qualityLoss: zero, costBasis: 'ESTIMATED',
  latencyChangeMs: 0, cacheEligible: false, cacheBeforeHit: false, cacheUsed: false,
  cacheImpact: 'NOT_APPLICABLE', cacheDiscountDestroyed: zero, qualityResult: 'UNKNOWN',
  fallbackAction: 'NONE', outcome: 'SENT',
};
function row(index, changes) {
  return Object.freeze({ ...base, requestId: `d85b8a01-7147-4f89-901a-${String(index).padStart(12, '0')}`, ...changes });
}
export const MOCK_RECORDS = Object.freeze(validateRecords([
  row(1, { strategy: 'CACHE_ALIGN', reason: 'CACHE_PREFIX_PRESERVED', costBefore: '0.170000', targetCostAfter: '0.075000', qualityResult: 'PASS', cacheEligible: true, cacheBeforeHit: true, cacheUsed: true, cacheImpact: 'IMPROVED', latencyChangeMs: -70, costBasis: 'ACTUAL' }),
  row(2, { strategy: 'DEDUPLICATE', reason: 'DUPLICATE_CONTEXT_FOUND', tokensSent: 26000, targetCostAfter: '0.082000', qualityResult: 'PASS', latencyChangeMs: -130, infrastructureCost: '0.001000', costBasis: 'ACTUAL' }),
  row(3, { strategy: 'PRUNE_CONTEXT', reason: 'LOW_RELEVANCE_CONTEXT_FOUND', originalTokens: 64000, tokensSent: 24000, costBefore: '0.198000', targetCostAfter: '0.074000', qualityResult: 'PASS', latencyChangeMs: -90, infrastructureCost: '0.002000' }),
  row(4, { originalTokens: 600, tokensSent: 600, costBefore: '0.001800', targetCostAfter: '0.001800' }),
  row(5, { strategy: 'NATIVE_COMPACTION', reason: 'NATIVE_COMPACTION_PREFERRED', originalTokens: 92000, tokensSent: 30000, costBefore: '0.310000', targetCostAfter: '0.105000', qualityResult: 'PASS', latencyChangeMs: 35, infrastructureCost: '0.003000', costBasis: 'ACTUAL' }),
  row(6, { strategy: 'SEMANTIC_COMPRESSION', reason: 'SEMANTIC_COMPRESSION_PROFITABLE', tokensSent: 18000, costBefore: '0.230000', targetCostAfter: '0.068000', compressorCost: '0.024000', latencyPenalty: '0.009000', qualityLoss: '0.004000', qualityResult: 'PASS', latencyChangeMs: 210, cacheEligible: true, cacheBeforeHit: true, cacheUsed: false, cacheImpact: 'DESTROYED', cacheDiscountDestroyed: '0.020000' }),
  row(7, { strategy: 'MODEL_ROUTE', reason: 'CHEAPER_MODEL_ROUTE_PROFITABLE', originalTokens: 28000, tokensSent: 28000, costBefore: '0.126000', targetCostAfter: '0.036000', model: 'sx-fast-test', qualityResult: 'PASS', latencyChangeMs: -160, qualityLoss: '0.002000' }),
  row(8, { strategy: 'SEMANTIC_COMPRESSION', reason: 'QUALITY_BELOW_FLOOR', fallbackAction: 'RAW_FORWARD', qualityResult: 'FAIL', compressorCost: '0.019000', latencyChangeMs: 190 }),
  row(9, { strategy: 'RAW_FORWARD', reason: 'EVALUATOR_FAILED', fallbackAction: 'RAW_FORWARD', latencyChangeMs: 75, qualityResult: 'UNKNOWN', infrastructureCost: '0.001000' }),
  row(10, { strategy: 'STOP', reason: 'PRIVACY_POLICY_BLOCKED', outcome: 'STOPPED', fallbackAction: 'STOP', tokensSent: null, targetCostAfter: null, latencyChangeMs: null, cacheUsed: null }),
  row(11, { strategy: 'RAW_FORWARD', reason: 'USER_BYPASS_REQUESTED', originalTokens: 8000, tokensSent: 8000, costBefore: '0.024000', targetCostAfter: '0.024000', cacheEligible: true, cacheBeforeHit: true, cacheUsed: true, cacheImpact: 'PRESERVED', timestampBucket: '2026-09-26T09:00:00Z' }),
  row(12, { reason: 'COMPRESSION_COST_EXCEEDS_SAVING', model: 'sx-fast-test', originalTokens: 18000, tokensSent: 18000, costBefore: '0.018000', targetCostAfter: '0.018000', timestampBucket: '2026-09-26T09:00:00Z' }),
  row(13, { strategy: 'CACHE_ALIGN', reason: 'CACHE_PREFIX_PRESERVED', originalTokens: 76000, tokensSent: 76000, costBefore: '0.270000', targetCostAfter: '0.089000', qualityResult: 'PASS', latencyChangeMs: -40, cacheEligible: true, cacheBeforeHit: true, cacheUsed: true, cacheImpact: 'PRESERVED', timestampBucket: '2026-09-26T08:00:00Z' }),
  row(14, { strategy: 'DEDUPLICATE', reason: 'DUPLICATE_CONTEXT_FOUND', originalTokens: 120000, tokensSent: 46000, costBefore: '0.390000', targetCostAfter: '0.155000', qualityResult: 'PASS', latencyChangeMs: -210, infrastructureCost: '0.002000', timestampBucket: '2026-09-26T08:00:00Z' }),
  row(15, { strategy: 'RAW_FORWARD', reason: 'OPTIMIZER_FAILED', fallbackAction: 'RAW_FORWARD', latencyChangeMs: 45, timestampBucket: '2026-09-26T07:00:00Z' }),
  row(16, { strategy: 'SEMANTIC_COMPRESSION', reason: 'SEMANTIC_COMPRESSION_PROFITABLE', model: 'sx-reasoning-test', originalTokens: 150000, tokensSent: 45000, costBefore: '0.820000', targetCostAfter: '0.280000', compressorCost: '0.051000', qualityLoss: '0.006000', latencyPenalty: '0.008000', qualityResult: 'PASS', latencyChangeMs: 180, timestampBucket: '2026-09-26T07:00:00Z' }),
]));
