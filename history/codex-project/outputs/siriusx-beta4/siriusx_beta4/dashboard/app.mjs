const form = document.querySelector('#auth');
const token = document.querySelector('#token');
const status = document.querySelector('#status');
const metrics = document.querySelector('#metrics');
const totals = document.querySelector('#totals');
const rows = document.querySelector('#rows');

function cell(row, value) {
  const item = document.createElement('td');
  item.textContent = String(value ?? '—');
  row.append(item);
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const bearer = token.value;
  token.value = '';
  status.textContent = 'Loading metadata…';
  metrics.hidden = true;
  try {
    const response = await fetch('/beta/metadata', {
      headers: { Authorization: `Bearer ${bearer}` }, cache: 'no-store'
    });
    if (!response.ok) throw new Error('Request denied');
    const data = await response.json();
    rows.replaceChildren();
    for (const item of data.records) {
      const row = document.createElement('tr');
      for (const field of ['timestamp_bucket', 'strategy', 'original_tokens',
                           'forwarded_tokens', 'cache_state', 'quality', 'modelled_net_saving_usd']) {
        cell(row, item[field]);
      }
      rows.append(row);
    }
    const avoided = data.records.reduce((sum, item) => sum + item.original_tokens - item.forwarded_tokens, 0);
    totals.textContent = `My requests: ${data.records.length} · Input tokens avoided: ${avoided} · Estimated provider USD: ${data.summary.estimated_provider_cost_usd}`;
    metrics.hidden = false;
    status.textContent = 'Metadata loaded.';
  } catch {
    status.textContent = 'Unable to load your metadata.';
  }
});
