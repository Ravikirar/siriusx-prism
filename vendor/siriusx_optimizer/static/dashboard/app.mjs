import { MOCK_RECORDS } from './fixtures.mjs';
import { STRATEGIES, aggregate, filterRecords, costAfter, netSaving, money, formatMoney, exportMetadata } from './metrics.mjs';

const $ = id => document.getElementById(id);
const number = value => new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(value);
const percent = value => value === null ? 'N/A' : `${Math.round(value * 100)}%`;
const latency = value => value === null ? '—' : `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.round(Math.abs(value))} ms`;
const label = value => value.replaceAll('_', ' ').toLowerCase().replace(/^./, letter => letter.toUpperCase());
const cacheStatus = row => row.outcome === 'STOPPED' ? 'Not sent' : row.cacheUsed ? 'Cache hit' : row.cacheEligible ? 'Cache miss' : 'Not eligible';
function node(tag, text = '', className = '') {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}
function metric(title, value, description, featured = false, icon = '↗') {
  const card = node('article', '', `metric-card${featured ? ' featured' : ''}`);
  const heading = node('div', title, 'metric-label');
  const symbol = node('span', icon, 'metric-icon'); symbol.setAttribute('aria-hidden', 'true');
  heading.append(symbol);
  card.append(heading, node('div', value, 'metric-value'), node('p', description, 'metric-description'));
  return card;
}
function health(title, value, description, warning = false) {
  const card = node('div', '', `health-item${warning ? ' warn' : ''}`);
  card.append(node('div', title, 'metric-label'), node('strong', value), node('small', description));
  return card;
}
function badge(value) { return node('span', label(value), `badge ${value}`); }
function showDetail(row) {
  const body = $('detail-body'); body.replaceChildren();
  $('detail-title').textContent = `${label(row.strategy)} · ${row.timestampBucket.slice(11, 16)} UTC`;
  body.append(node('div', row.requestId, 'detail-id'));
  const grid = node('dl', '', 'detail-grid');
  for (const [key, value] of [
    ['Original input tokens', number(row.originalTokens)], ['Tokens sent', row.tokensSent === null ? 'Not sent' : number(row.tokensSent)],
    ['Selected strategy', row.strategy], ['Reason code', row.reason], ['Target model', row.model],
    ['Quality result', row.qualityResult], ['Latency change', latency(row.latencyChangeMs)], ['Cache status', cacheStatus(row)],
    ['Cache impact', row.cacheImpact], ['Fallback action', row.fallbackAction], ['After-cost basis', `${label(row.costBasis)} · TEST DATA`], ['Outcome', row.outcome],
  ]) {
    const pair = node('div'); pair.append(node('dt', key), node('dd', value)); grid.append(pair);
  }
  body.append(grid);
  const breakdown = node('section', '', 'cost-breakdown');
  breakdown.append(node('h3', 'All-in cost comparison · USD'));
  const values = row.outcome === 'STOPPED' ? [['Expected baseline (not incurred)', money(row.costBefore)], ['After cost (not sent)', null], ['Net savings (excluded)', null]] : [
    ['Expected original cost', money(row.costBefore)], ['Target-model cost after', money(row.targetCostAfter)],
    ['Compressor cost', money(row.compressorCost)], ['Infrastructure cost', money(row.infrastructureCost)],
    ['Latency penalty', money(row.latencyPenalty)], ['Expected quality loss', money(row.qualityLoss)],
    ['Total cost after', costAfter(row)], ['Net cost saved', netSaving(row)],
  ];
  for (const [key, value] of values) {
    const line = node('div', '', `cost-line${['Total cost after', 'Net cost saved'].includes(key) ? ' total' : ''}`);
    line.append(node('span', key), node('span', formatMoney(value, 6))); breakdown.append(line);
  }
  body.append(breakdown);
  const loss = formatMoney(money(row.cacheDiscountDestroyed), 6);
  body.append(node('p', `Cache discount destroyed: ${loss}. This is an explanatory metric, already accounted for in target-model cost; it is not added again.`, 'detail-explanation'));
  if (row.fallbackAction === 'RAW_FORWARD') body.append(node('p', 'The selected optimization was not applied. Original tokens were sent; any incurred optimizer/compressor overhead reduces net savings.', 'detail-explanation'));
  if (row.outcome === 'STOPPED') body.append(node('p', 'Privacy gate stopped this request. No upstream tokens were sent. The unincurred baseline does not count as an optimization saving.', 'detail-explanation'));
  $('request-detail').showModal();
}
function renderRows(records) {
  const body = $('request-rows'); body.replaceChildren();
  for (const row of [...records].sort((a, b) => b.timestampBucket.localeCompare(a.timestampBucket))) {
    const tr = node('tr');
    const idCell = node('td');
    const link = node('button', row.requestId.slice(-6), 'request-link');
    link.setAttribute('aria-label', `Inspect request ${row.requestId}`); link.addEventListener('click', () => showDetail(row));
    idCell.append(link, node('span', `${row.timestampBucket.slice(11, 16)} UTC`, 'row-time')); tr.append(idCell);
    tr.append(node('td', number(row.originalTokens)), node('td', row.tokensSent === null ? '—' : number(row.tokensSent)));
    const strategy = node('td'); strategy.append(badge(row.strategy), node('span', row.reason, 'row-reason')); tr.append(strategy);
    tr.append(node('td', row.model), node('td', formatMoney(money(row.costBefore))));
    const after = node('td', formatMoney(costAfter(row)));
    after.append(node('span', row.outcome === 'STOPPED' ? 'NOT SENT' : `${row.costBasis} · TEST`, 'row-basis')); tr.append(after);
    const net = netSaving(row);
    tr.append(node('td', formatMoney(net), net === null ? '' : net > 0n ? 'positive' : net < 0n ? 'negative' : ''));
    tr.append(node('td', latency(row.latencyChangeMs), row.latencyChangeMs !== null && row.latencyChangeMs < 0 ? 'positive' : ''));
    const cache = node('td', cacheStatus(row), 'cache-cell'); cache.append(node('small', label(row.cacheImpact))); tr.append(cache);
    const quality = node('td'); quality.append(badge(row.qualityResult)); tr.append(quality);
    tr.append(node('td', label(row.fallbackAction))); body.append(tr);
  }
  $('empty').hidden = records.length !== 0;
}
function renderCharts(records, summary) {
  const chart = $('savings-chart'); chart.replaceChildren();
  const buckets = [...new Set(records.map(row => row.timestampBucket))].sort();
  const values = buckets.map(bucket => records.filter(row => row.timestampBucket === bucket).reduce((sum, row) => sum + (netSaving(row) ?? 0n), 0n));
  const largest = Math.max(1, ...values.map(value => Number(value < 0n ? -value : value)));
  buckets.forEach((bucket, index) => {
    const value = values[index];
    const column = node('div', '', 'chart-column');
    column.title = `${bucket}: ${formatMoney(value, 6)}`;
    const bar = node('div', '', `chart-bar${value < 0n ? ' negative' : ''}`);
    bar.style.setProperty('--bar-size', `${Math.abs(Number(value)) / largest * 130}px`);
    column.append(node('span', formatMoney(value, 4), 'chart-value'), bar, node('span', `${bucket.slice(11, 13)}:00`, 'chart-time'));
    chart.append(column);
  });
  if (!buckets.length) chart.append(node('p', 'No savings data in this view.', 'empty'));
  const distribution = $('distribution'); distribution.replaceChildren();
  for (const item of summary.distribution.filter(item => item.count > 0)) {
    const line = node('div', '', 'dist-row'); const track = node('div', '', 'dist-track'); const fill = node('div', '', 'dist-fill');
    fill.style.setProperty('--bar-size', `${summary.total ? item.count / summary.total * 100 : 0}%`); track.append(fill);
    line.append(node('span', label(item.strategy)), track, node('span', String(item.count), 'dist-count')); distribution.append(line);
  }
  if (!summary.total) distribution.append(node('p', 'No strategies in this view.', 'empty'));
  $('distribution-count').textContent = `${summary.total} requests`;
}
let visibleRecords = [];
function render() {
  visibleRecords = filterRecords(MOCK_RECORDS, { strategy: $('strategy-filter').value, outcome: $('outcome-filter').value, hours: $('time-filter').value });
  const summary = aggregate(visibleRecords);
  $('metrics').replaceChildren(
    metric('Net dollars saved', formatMoney(summary.netSaved, 4), `${summary.actualCount} mock actual-labeled · ${summary.estimatedCount} estimated totals`, true, '$'),
    metric('Input tokens avoided', number(summary.tokensAvoided), 'Original − sent tokens · sent requests only', false, '≋'),
    metric('Requests optimized', number(summary.optimized), `${summary.untouched} left untouched · ${summary.stopped} stopped`, false, '↗'),
    metric('Cache hit retention', percent(summary.cacheRetention), `${summary.cacheRetained} of ${summary.cacheBaseline} original hits retained`, false, '◈'),
  );
  $('health-metrics').replaceChildren(
    health('Left untouched', number(summary.untouched), 'NO_OP, bypass & raw fallback'),
    health('Compressor cost', formatMoney(summary.compressorCost, 4), 'Includes failed attempts'),
    health('Average latency Δ', summary.averageLatencyMs === null ? 'N/A' : latency(summary.averageLatencyMs), `${summary.latencySamples} sent-request samples`),
    health('Fallback rate', percent(summary.fallbackRate), `${summary.fallbackCount} raw fallbacks + stops`, summary.fallbackCount > 0),
    health('Evaluator failure rate', percent(summary.evaluatorFailureRate), `${summary.evaluatorFailures} evaluator errors`),
    health('Privacy stops', number(summary.stopped), 'Excluded from savings'),
  );
  renderCharts(visibleRecords, summary); renderRows(visibleRecords);
  $('request-count').textContent = String(visibleRecords.length);
  $('results-note').textContent = `${visibleRecords.length} of ${MOCK_RECORDS.length} mock requests · metrics follow filters`;
}
function safelyRender() {
  try { render(); } catch { $('app-error').hidden = false; }
}
try {
  for (const strategy of STRATEGIES) { const option = node('option', label(strategy)); option.value = strategy; $('strategy-filter').append(option); }
  for (const id of ['strategy-filter', 'outcome-filter', 'time-filter']) $(id).addEventListener('change', safelyRender);
  $('reset').addEventListener('click', () => { for (const id of ['strategy-filter', 'outcome-filter', 'time-filter']) $(id).value = 'ALL'; safelyRender(); });
  $('close-detail').addEventListener('click', () => $('request-detail').close());
  $('export').addEventListener('click', () => {
    try {
      const url = URL.createObjectURL(new Blob([exportMetadata(visibleRecords)], { type: 'application/json' }));
      const link = node('a'); link.href = url; link.download = 'siriusx-mock-metadata.json'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { $('app-error').hidden = false; }
  });
  safelyRender();
} catch { $('app-error').hidden = false; }
