const number = value => value === null || value === undefined ? 'unavailable' : Number(value).toLocaleString('en-US', {maximumFractionDigits: 5});
async function refresh() {
  const status = document.getElementById('status');
  try {
    const response = await fetch('/metrics.json', {cache: 'no-store'});
    if (!response.ok) throw new Error('METADATA_UNAVAILABLE');
    const data = await response.json();
    const diagnosticResponse = await fetch('/status.json', {cache: 'no-store'});
    if (!diagnosticResponse.ok) throw new Error('METADATA_UNAVAILABLE');
    const diagnostic = await diagnosticResponse.json();
    status.textContent = `FUNCTIONAL STAGING: ${diagnostic.functional_staging_gate} · ECONOMIC CALIBRATION: ${diagnostic.economic_calibration.replaceAll('_', ' ')} · OPTIMIZATION DISABLED`;
    const labels = [ ['Real provider requests', data.real_provider_requests], ['Requests optimized', 0],
      ['Requests left untouched', data.requests.filter(r => r.route === 'SIRIUSX').length],
      ['Input tokens avoided', data.input_tokens_avoided], ['Attributable saving $ (before unpriced overhead)', data.attributable_optimizer_net_saving_usd],
      ['Direct usage-based estimate $', data.direct_baseline_cost_usd], ['SiriusX usage-based estimate $', data.siriusx_provider_cost_usd],
      ['Compressor cost $', 0], ['Mean latency delta ms', data.mean_latency_delta_ms], ['P95 latency delta ms', data.p95_latency_delta_ms],
      ['Direct / SiriusX cache hits', `${data.direct_cache_hits} / ${data.siriusx_cache_hits}`],
      ['Fallback count', data.fallback_count], ['Quality failures', data.quality_failures], ['Errors', data.errors] ];
    const metrics = document.getElementById('metrics'); metrics.replaceChildren();
    for (const [label, value] of labels) {
      const card = document.createElement('div'); card.className = 'metric'; card.textContent = label;
      const amount = document.createElement('span'); amount.textContent = typeof value === 'string' && value.includes(' / ') ? value : number(value);
      card.append(amount); metrics.append(card);
    }
    const rows = document.getElementById('requests'); rows.replaceChildren();
    for (const r of data.requests) {
      const row = document.createElement('tr');
      const fields = [`${r.case} / ${r.route}${r.stream ? ' stream' : ''}`, `${r.strategy} / ${r.reason_code}`, r.model,
        `${number(r.input_tokens)} / ${number(r.original_input_tokens_estimate)}`, number(r.cached_tokens),
        `${number(r.planner_expected_cost_usd)} / ${number(r.provider_cost_usd)}`, number(r.provider_cost_prediction_error_usd),
        `${number(r.time_to_first_token_ms)} / ${number(r.total_latency_ms)}`, `${r.evaluator_result} / ${r.fallback_action}`, `${r.cache_impact} / ${r.error}`];
      for (const value of fields) { const cell = document.createElement('td'); cell.textContent = value; row.append(cell); }
      rows.append(row);
    }
  } catch { status.textContent = 'METADATA UNAVAILABLE · no raw data will be displayed'; }
}
refresh(); setInterval(refresh, 5000);
