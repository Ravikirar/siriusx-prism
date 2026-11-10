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
  metrics.hidden = true;
  status.textContent = 'Loading…';
  try {
    const response = await fetch('/beta/metadata', {
      headers: { Authorization: `Bearer ${bearer}` }, cache: 'no-store'
    });
    if (!response.ok) throw new Error('Denied');
    const data = await response.json();
    rows.replaceChildren();
    for (const item of data.records) {
      const row = document.createElement('tr');
      for (const field of ['timestamp_bucket', 'strategy', 'tokens_before', 'tokens_after',
                           'tokens_saved', 'estimated_provider_saving_usd', 'optimization_latency_ms']) {
        cell(row, item[field]);
      }
      rows.append(row);
    }
    totals.textContent = `Requests: ${data.requests}`;
    metrics.hidden = false;
    status.textContent = 'Activity loaded.';
  } catch {
    status.textContent = 'Unable to load your activity.';
  }
});
