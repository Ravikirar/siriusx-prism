// Demo bridge used only when the page is opened outside the desktop app (e.g. for design review).
(function () {
  // Never active inside the app: it needs ?demo in the address and no WebView2 host.
  if (!(new URLSearchParams(location.search).has("demo") || window.PRISM_DEMO === true) || (window.chrome && window.chrome.webview) || window.pywebview) return;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const g = "Google Gemini API pricing (aistudio.google.com/docs/pricing)", ic = "Inception list price (docs.inceptionlabs.ai/get-started/models)";
  const catalog = [
    { provider: "GEMINI", model: "gemini-3.8-flash", label: "Gemini 3.8 Flash", optimization: true, experimental: false, paused: false, custom_price: false,
      note: "Duplicate removal qualified on live matched pairs.", max_output_tokens: 65536,
      price: { input: "0.75", cached_input: "0.075", output: "3.75", source: g }, upcoming: [{ from: "2027-01-01", input: "1.50", output: "7.50", source: g }] },
    { provider: "GEMINI", model: "gemini-4-argon", label: "Gemini 4 Argon", optimization: false, experimental: true, paused: false, custom_price: false,
      note: "Google's flagship reasoning model. Sent as-is. Paid tier only.", max_output_tokens: 65536,
      price: { input: "2.00", cached_input: "0.10", output: "10.00", source: g }, upcoming: [{ from: "2026-12-01", input: "4.00", output: "20.00", source: g }] },
    { provider: "GEMINI", model: "gemini-3.6-flash", label: "Gemini 3.6 Flash", optimization: false, experimental: false, paused: false, custom_price: false,
      note: "Previous-generation Flash. Sent as-is.", max_output_tokens: 65536, price: { input: "0.75", cached_input: "0.075", output: "3.75", source: g }, upcoming: [{ from: "2027-01-01", input: "1.50", output: "7.50", source: g }] },
    { provider: "GEMINI", model: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite", optimization: false, experimental: false, paused: false, custom_price: false,
      note: "Low-cost model. Sent as-is.", max_output_tokens: 65536, price: { input: "0.30", cached_input: "0.03", output: "2.50", source: g }, upcoming: [] },
    { provider: "INCEPTION", model: "mercury-3", label: "Mercury 3", optimization: false, experimental: false, paused: false, custom_price: false,
      note: "Inception's newest diffusion model. Sent as-is. Prices shown are list prices; Inception's launch discount may make your bill lower.", max_output_tokens: 131072, price: { input: "0.20", cached_input: "0.02", output: "0.70", source: ic }, upcoming: [] },
    { provider: "INCEPTION", model: "mercury-2.5", label: "Mercury 2.5", optimization: false, experimental: false, paused: false, custom_price: false,
      note: "Sent as-is. Inception may retire this model; Mercury 3 replaces it.", max_output_tokens: 65536, price: { input: "0.20", cached_input: "0.02", output: "0.75", source: ic }, upcoming: [] },
  ];
  let settings = { onboarded: new URLSearchParams(location.search).has("onboarded"), default_provider: "GEMINI", models: { GEMINI: "gemini-3.8-flash", INCEPTION: "mercury-3" },
    per_request_usd: "0.05", daily_usd: "1.00", monthly_usd: "10.00", lifetime_usd: new URLSearchParams(location.search).has("total") ? "1.00" : "", optimize: true, optimization_paused_models: [], save_transcripts: false,
    max_output_tokens: 1024, temperature: 0.4, system_prompt: "", check_updates: true, remember_keys: true, price_overrides: {} };
  const keys = { GEMINI: { saved: true, masked: "••••••••a1B9" }, INCEPTION: { saved: false, masked: "" } };
  const history = [];
  const today = new Date();
  const series = Array.from({ length: 30 }, (_, i) => { const d = new Date(today); d.setDate(d.getDate() - 29 + i);
    const r = (i * 37 % 11); return { day: d.toISOString().slice(0, 10), spend: (r * 0.0011).toFixed(6), saved: (r % 3 === 0 ? r * 0.0004 : 0).toFixed(6), requests: r }; });
  window.pywebview = { api: {
    async bootstrap() { return { version: "1.0.0", display_version: "1.0.0 (demo)", settings, providers: { GEMINI: "Google Gemini", INCEPTION: "Inception" }, catalog,
      prices_checked: "2026-11-08", keys, can_remember_keys: true, spend: { today_usd: "0.0123", month_usd: "0.4120", total_usd: "0.6488", carried_usd: "0.6365" }, worker: { ready: true, warming: false },
      breakers: { GEMINI: 0, INCEPTION: 0 }, data_folder: "C:\\Users\\you\\AppData\\Local\\SiriusX Prism", updates_configured: true, platform: "win32" }; },
    async save_settings(c) { settings = Object.assign({}, settings, c); return { settings }; },
    async set_key(p, k) { await wait(600); if (k.length < 16) return { error: { code: "KEY_REJECTED", message: "The provider rejected this API key. Check it in Settings." } };
      keys[p] = { saved: true, masked: "••••••••" + k.slice(-4) }; return { ok: true, remembered: true, keys }; },
    async delete_key(p) { keys[p] = { saved: false, masked: "" }; return { keys }; },
    async send(payload) {
      await wait(1400);
      const dup = (payload.documents || []).length > 2;
      const result = { id: String(Date.now()), text: "**Summary.** The policy excerpt appears five times; Prism sent it once.\n\n- Revenue guidance is unchanged.\n- The note asks for a decision by Friday.\n\n```\nforwarded = original − duplicates\n```",
        truncated: false, provider: payload.provider, model: payload.model, model_label: "Gemini 3.8 Flash", strategy: dup ? "DEDUPLICATE" : "NO_OP",
        reason: dup ? "ACCEPTED" : "NO_DOCUMENTS", reason_text: dup ? "Removed exact duplicate context; saving verified by native token counts." : "No attached documents, so there was nothing to de-duplicate.",
        original_tokens: dup ? 3235 : 412, forwarded_tokens: dup ? 988 : 412, output_tokens: 61, cost_usd: dup ? "0.00097" : "0.00054", gross_saving_usd: dup ? "0.00168525" : "0",
        net_saving_usd: dup ? "0.00149" : "0", optimization_ms: dup ? 116.4 : 0, provider_ms: 1820.2, removed_documents: dup ? 4 : 0, warning: null, spend: { today_usd: "0.0133", month_usd: "0.4130", total_usd: "0.6498", carried_usd: "0.6365" } };
      history.unshift({ id: result.id, created_utc: new Date().toISOString(), provider: result.provider, model: result.model, status: "OK", strategy: result.strategy,
        reason: result.reason, original_tokens: result.original_tokens, forwarded_tokens: result.forwarded_tokens, charged_usd: result.cost_usd, cost_usd: result.cost_usd,
        gross_saving_usd: result.gross_saving_usd, net_saving_usd: result.net_saving_usd, title: "", has_transcript: false, error_code: null, truncated: false });
      return { result }; },
    async preview(payload) { await wait(500); const dup = (payload.documents || []).length > 2;
      return { preview: { model_label: "Gemini 3.8 Flash", original_tokens: dup ? 3235 : 412, forwarded_tokens: dup ? 988 : 412, would_optimize: dup,
        reason: dup ? "ACCEPTED" : "NO_DOCUMENTS", reason_text: dup ? "" : "No attached documents, so there was nothing to de-duplicate.", removed_documents: dup ? 4 : 0,
        max_cost_usd: "0.0046", duplicate_documents: dup ? 4 : 0, cohort_max_tokens: 3300, minimum_removed_tokens: 2000 } }; },
    async cancel() { return { ok: true }; },
    async pick_documents() { const unit = "Quarterly policy excerpt. " + "evidence ".repeat(240);
      return { documents: [1, 2, 3, 4, 5].map(i => ({ source: "policy.txt", content: unit, truncated: false })).concat([{ source: "notes.md", content: "A distinct note.", truncated: false }]), skipped: [] }; },
    async read_dropped() { return { documents: [], skipped: [] }; },
    async history() { return { items: history }; },
    async transcript() { return { transcript: null }; },
    async summary() { return { totals: { requests: 42, optimized: 9, failed: 2, tokens_removed: 19843, spend: "0.4120", gross_saved: "0.0148", net_saved: "0.0131", original_tokens: 88211 }, series, spend: { today_usd: "0.0123", month_usd: "0.4120", total_usd: "0.6488", carried_usd: "0.6365" } }; },
    async export_csv() { return { saved: true }; }, async delete_transcripts() { return { ok: true }; }, async delete_everything() { return { ok: true }; },
    async check_updates() { await wait(500); return { configured: true, latest: "1.0.0", current: "1.0.0", update: false, url: "#" }; },
    async legacy_status() { return { found: { path: "C:\\Users\\you\\AppData\\Local\\SiriusXPrism\\state\\spend.sqlite3", total_usd: "0.41695723", dispatches: 22, imported: false }, carried_usd: "0" }; },
    async import_legacy() { return { imported: true, added_usd: "0.41695723", carried_usd: "0.41695723", spend: { today_usd: "0.0123", month_usd: "0.4120", total_usd: "0.4293", carried_usd: "0.4170" } }; },
    async open_link() { return { ok: true }; }, async open_data_folder() { return { ok: true }; },
    async reset_breaker() { return { ok: true }; }, async resume_optimization() { return { settings }; }, async worker_status() { return { worker: { ready: true } }; },
  } };
  setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 50);
})();
