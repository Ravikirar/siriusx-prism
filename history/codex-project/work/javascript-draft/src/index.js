const STRATEGIES = new Set(['cache_align', 'prune', 'compress', 'native_compact', 'route']);
const REASONS = new Set(['NET_VALUE_POSITIVE', 'NET_VALUE_NON_POSITIVE', 'PRIVACY_POLICY_BLOCKED', 'PROVIDER_ROUTE_FORBIDDEN', 'QUALITY_BELOW_FLOOR', 'QUALITY_UNKNOWN', 'LATENCY_LIMIT', 'TOKEN_LIMIT', 'CAPABILITY_UNAVAILABLE', 'COMPRESSOR_FAILED', 'EVALUATOR_FAILED', 'QUALITY_GATE_FAIL', 'NO_OP', 'INVALID_METADATA']);
const ACTIONS = new Set(['FORWARD_RAW_TO_ORIGINAL_PROVIDER', 'DO_NOT_FORWARD']);
function number(value, name, max = Infinity) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > max) throw new TypeError(`Invalid ${name}`);
}
function tokens(value, name) { number(value, name); if (!Number.isSafeInteger(value)) throw new TypeError(`Invalid ${name}`); }
function flag(value, name) { if (typeof value !== 'boolean') throw new TypeError(`Invalid ${name}`); }
function identifier(value, name) { if (typeof value !== 'string' || !/^[a-zA-Z0-9_.:-]{1,80}$/.test(value)) throw new TypeError(`Invalid ${name}`); }
function validate(input) {
  const { original: o, policy: p, candidates } = input;
  identifier(o.provider, 'provider'); identifier(o.model, 'model');
  flag(o.routeAllowed, 'routeAllowed');
  tokens(o.inputTokens, 'inputTokens'); tokens(o.cachedTokens, 'cachedTokens'); tokens(o.outputTokens, 'outputTokens');
  if (o.cachedTokens > o.inputTokens) throw new TypeError('Cached tokens exceed input');
  number(o.inputRate, 'inputRate'); number(o.cachedRate, 'cachedRate'); number(o.outputRate, 'outputRate');
  number(o.latencyMs, 'latencyMs'); tokens(o.tokenLimit, 'tokenLimit');
  number(p.minimumQualityConfidence, 'minimumQualityConfidence', 1);
  number(p.maxFailureProbability, 'maxFailureProbability', 1);
  for (const key of ['minimumNetSaving', 'maxLatencyMs', 'latencyCostPerMs', 'customerFailureCost']) number(p[key], key);
  if (!Array.isArray(candidates) || candidates.length > 100) throw new TypeError('Invalid candidates');
  const ids = new Set();
  for (const c of candidates) {
    identifier(c.id, 'candidate id'); if (ids.has(c.id)) throw new TypeError('Duplicate candidate id'); ids.add(c.id);
    identifier(c.provider, 'candidate provider'); identifier(c.model, 'candidate model');
    if (!STRATEGIES.has(c.strategy)) throw new TypeError('Invalid strategy');
    for (const k of ['routeAllowed', 'privacyAllowed', 'capabilityAvailable']) flag(c[k], k);
    for (const k of ['inputTokens', 'cachedTokens', 'outputTokens', 'tokenLimit']) tokens(c[k], k);
    if (c.cachedTokens > c.inputTokens) throw new TypeError('Cached tokens exceed input');
    for (const k of ['inputRate', 'cachedRate', 'outputRate', 'optimizerCost', 'evaluationCost', 'addedLatencyMs']) number(c[k], k);
    if (c.qualityConfidence !== null) number(c.qualityConfidence, 'qualityConfidence', 1);
    if (c.failureProbability !== null) number(c.failureProbability, 'failureProbability', 1);
  }
}
// Rates are USD per million tokens. Cache discounts are counted exactly once.
export function targetCost(route) {
  return ((route.inputTokens - route.cachedTokens) * route.inputRate + route.cachedTokens * route.cachedRate + route.outputTokens * route.outputRate) / 1_000_000;
}
function fallback(o, reason) {
  const permitted = o.routeAllowed && o.inputTokens + o.outputTokens <= o.tokenLimit;
  return { reason, action: permitted ? 'FORWARD_RAW_TO_ORIGINAL_PROVIDER' : 'DO_NOT_FORWARD' };
}
export function plan(input) {
  validate(input);
  const { original: o, policy: p } = input;
  const baselineCost = targetCost(o);
  const assessments = input.candidates.map(c => {
    let rejection = null;
    if (!c.routeAllowed) rejection = 'PROVIDER_ROUTE_FORBIDDEN';
    else if (!c.privacyAllowed) rejection = 'PRIVACY_POLICY_BLOCKED';
    else if (!c.capabilityAvailable) rejection = 'CAPABILITY_UNAVAILABLE';
    else if (c.inputTokens + c.outputTokens > c.tokenLimit) rejection = 'TOKEN_LIMIT';
    else if (c.qualityConfidence === null || c.failureProbability === null) rejection = 'QUALITY_UNKNOWN';
    else if (c.qualityConfidence < p.minimumQualityConfidence || c.failureProbability > p.maxFailureProbability) rejection = 'QUALITY_BELOW_FLOOR';
    else if (o.latencyMs + c.addedLatencyMs > p.maxLatencyMs) rejection = 'LATENCY_LIMIT';
    const target = targetCost(c);
    const inferenceSavings = baselineCost - target;
    const latencyPenalty = c.addedLatencyMs * p.latencyCostPerMs;
    const qualityExpectedLoss = (c.failureProbability ?? 0) * p.customerFailureCost;
    const netValue = inferenceSavings - c.optimizerCost - c.evaluationCost - latencyPenalty - qualityExpectedLoss;
    if (!rejection && netValue <= p.minimumNetSaving) rejection = 'NET_VALUE_NON_POSITIVE';
    return { id: c.id, strategy: c.strategy, eligible: rejection === null, reason: rejection ?? 'NET_VALUE_POSITIVE',
      costs: { baselineCost, targetCost: target, inferenceSavings, optimizerCost: c.optimizerCost, evaluationCost: c.evaluationCost, latencyPenalty, qualityExpectedLoss, netValue },
      addedLatencyMs: c.addedLatencyMs, qualityConfidence: c.qualityConfidence, failureProbability: c.failureProbability,
      cacheImpact: c.cachedTokens === o.cachedTokens ? 'retained' : c.cachedTokens < o.cachedTokens ? 'reduced' : 'increased' };
  });
  if (!o.routeAllowed) return { action: 'DO_NOT_FORWARD', strategy: 'blocked', reason: 'PRIVACY_POLICY_BLOCKED', selectedCandidateId: null, provider: null, model: null, baselineCost, expectedNetSaving: 0, fallback: { reason: 'PROVIDER_ROUTE_FORBIDDEN', action: 'DO_NOT_FORWARD' }, assessments };
  const best = assessments.filter(a => a.eligible).sort((a,b) => b.costs.netValue-a.costs.netValue || a.addedLatencyMs-b.addedLatencyMs || a.id.localeCompare(b.id))[0];
  if (!best) {
    const f = fallback(o, o.inputTokens + o.outputTokens > o.tokenLimit ? 'TOKEN_LIMIT' : 'NET_VALUE_NON_POSITIVE');
    return { action: f.action, strategy: f.action === 'DO_NOT_FORWARD' ? 'blocked' : 'no_op', reason: f.reason, selectedCandidateId: null, provider: f.action === 'DO_NOT_FORWARD' ? null : o.provider, model: f.action === 'DO_NOT_FORWARD' ? null : o.model, baselineCost, expectedNetSaving: 0, fallback: f, assessments };
  }
  const c = input.candidates.find(c => c.id === best.id);
  return { action: 'FORWARD_OPTIMIZED', strategy: c.strategy, reason: 'NET_VALUE_POSITIVE', selectedCandidateId: c.id, provider: c.provider, model: c.model, baselineCost, expectedNetSaving: best.costs.netValue, fallback: fallback(o, 'QUALITY_GATE_FAIL'), assessments };
}

// Never forwards externally: the caller receives an envelope to send through a trusted adapter.
// Callbacks receive isolated copies so failures cannot mutate the raw fallback.
export async function optimize(rawRequest, input, { transform, evaluate, isRouteAllowed }) {
  const original = structuredClone(rawRequest);
  const metadata = structuredClone(input);
  const decision = plan(metadata);
  const permitted = async (provider, model) => { try { return (await isRouteAllowed(provider, model)) === true; } catch { return false; } };
  const rawFallback = async reason => {
    const f = fallback(metadata.original, reason);
    if (f.action === 'DO_NOT_FORWARD' || !await permitted(metadata.original.provider, metadata.original.model)) return { decision, action: 'DO_NOT_FORWARD', reason: 'PRIVACY_POLICY_BLOCKED', request: null, provider: null, model: null };
    return { decision, action: f.action, reason, request: original, provider: metadata.original.provider, model: metadata.original.model };
  };
  if (decision.action === 'DO_NOT_FORWARD') return { decision, action: decision.action, reason: decision.reason, request: null, provider: null, model: null };
  if (!await permitted(metadata.original.provider, metadata.original.model)) return { decision, action: 'DO_NOT_FORWARD', reason: 'PRIVACY_POLICY_BLOCKED', request: null, provider: null, model: null };
  if (decision.action !== 'FORWARD_OPTIMIZED') return rawFallback(decision.reason);
  let transformed;
  try { transformed = await transform(structuredClone(original), structuredClone(decision)); }
  catch { return rawFallback('COMPRESSOR_FAILED'); }
  let verdict;
  try { verdict = await evaluate(structuredClone(original), structuredClone(transformed), structuredClone(decision)); }
  catch { return rawFallback('EVALUATOR_FAILED'); }
  if (!verdict || verdict.status !== 'pass' || !Number.isFinite(verdict.confidence) || verdict.confidence < metadata.policy.minimumQualityConfidence || verdict.confidence > 1) return rawFallback('QUALITY_GATE_FAIL');
  // Recheck policy just before releasing the request to its intended route.
  if (!await permitted(decision.provider, decision.model)) return rawFallback('PROVIDER_ROUTE_FORBIDDEN');
  if (!await permitted(metadata.original.provider, metadata.original.model)) return { decision, action: 'DO_NOT_FORWARD', reason: 'PRIVACY_POLICY_BLOCKED', request: null, provider: null, model: null };
  return { decision, action: 'FORWARD_OPTIMIZED', reason: decision.reason, request: transformed, provider: decision.provider, model: decision.model };
}

const bucket = (n, edges) => edges.find(e => n < e)?.toString() ?? 'upper';
// Allowlisted schema only; no payload, free-form identifiers, hashes, embeddings, or errors.
export function telemetry(input, result) {
  const d = result.decision ?? result;
  return { schemaVersion: 1,
    inputTokenBucket: bucket(input.original.inputTokens, [1024,8192,32768,131072]),
    cachedTokenBucket: bucket(input.original.cachedTokens, [1024,8192,32768,131072]),
    baselineCostBucket: bucket(d.baselineCost, [0.001,0.01,0.1,1]),
    netSavingBucket: bucket(d.expectedNetSaving, [0.001,0.01,0.1,1]),
    strategy: STRATEGIES.has(d.strategy) || ['no_op','blocked'].includes(d.strategy) ? d.strategy : 'unknown',
    reason: REASONS.has(result.reason ?? d.reason) ? result.reason ?? d.reason : 'INVALID_METADATA',
    action: ACTIONS.has(result.action ?? d.action) || (result.action ?? d.action) === 'FORWARD_OPTIMIZED' ? result.action ?? d.action : 'DO_NOT_FORWARD' };
}
