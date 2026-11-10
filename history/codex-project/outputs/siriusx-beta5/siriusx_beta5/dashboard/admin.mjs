const form = document.querySelector('#auth');
const token = document.querySelector('#token');
const status = document.querySelector('#status');
const metrics = document.querySelector('#metrics');
const totals = document.querySelector('#totals');
const rows = document.querySelector('#rows');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const bearer = token.value;
  token.value = '';
  metrics.hidden = true;
  status.textContent = 'Loading…';
  try {
    const response = await fetch('/beta/admin/metadata', {
      headers: { Authorization: `Bearer ${bearer}` }, cache: 'no-store'
    });
    if (!response.ok) throw new Error('Denied');
    const data = (await response.json()).metrics;
    const fields = [
      ['Active users', data.active_beta_users], ['Requests', data.requests],
      ['NO_OP', data.no_op], ['Optimized', data.optimized], ['STOP', data.stop],
      ['Provider failures', data.provider_failures],
      ['Estimated provider spend USD', data.provider_spend_estimated_usd],
      ['Estimated gross saving USD', data.provider_gross_saving_usd],
      ['Modeled net saving USD', data.modelled_net_saving_usd],
      ['Optimization latency P95 ms', data.optimization_latency_p95_ms],
      ['Quality incidents', data.quality_failures],
      ['Circuit-breaker events', data.circuit_breaker_events]
    ];
    totals.replaceChildren();
    for (const [label, value] of fields) {
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = label;
      detail.textContent = String(value ?? '—');
      totals.append(term, detail);
    }
    rows.replaceChildren();
    for (const user of data.users) {
      const row = document.createElement('tr');
      for (const value of [user.client_id, user.requests_today, user.reserved_today_usd,
                           user.daily_cap_usd]) {
        const cell = document.createElement('td');
        cell.textContent = String(value);
        row.append(cell);
      }
      rows.append(row);
    }
    metrics.hidden = false;
    status.textContent = 'Cohort metrics loaded.';
  } catch {
    status.textContent = 'Unable to load owner metrics.';
  }
});
