// Demo bridge used only when the page is opened outside the desktop app (e.g. for design review).
(function () {
  // Never active inside the app: it needs ?demo in the address and no WebView2 host.
  if (!new URLSearchParams(location.search).has("demo") || (window.chrome && window.chrome.webview) || window.pywebview) return;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const catalog = [
    { provider: "GEMINI", model: "gemini-3.8-flash", label: "Gemini 3.8 Flash", optimization: true, experimental: false, paused: false, custom_price: false,
      note: "Optimization qualified on live matched pairs (exact duplicate removal).", max_output_tokens: 65536,
      price: { input: "0.75", cached_input: "0.075", output: "3.75", source: "Google Gemini API pricing page" },
      upcoming: [{ from: "2027-01-01", input: "1.50", output: "7.50", source: "Announced change reported by third-party price trackers (verify)" }] },
    { provider: "GEMINI", model: "gemini-3.1-flash-lite", label: "Gemini 3.1 Flash-Lite", optimization: false, experimental: true, paused: false, custom_price: false,
      note: "Pass-through only. Not yet live-tested with Prism.", max_output_tokens: 65536, price: { input: "0.25", cached_input: "0.025", output: "1.50", source: "Google Gemini API pricing page" }, upcoming: [] },
    { provider: "INCEPTION", model: "mercury-2.5", label: "Mercury 2.5", optimization: false, experimental: false, paused: false, custom_price: false,
      note: "Pass-through only. Inception cache accounting isn't verified, so Prism never optimizes it.", max_output_tokens: 16384, price: { input: "0.25", cached_input: "0.25", output: "0.75", source: "Third-party price trackers; check your Inception dashboard" }, upcoming: [] },
    { provider: "INCEPTION", model: "mercury-3", label: "Mercury 3", optimization: false, experimental: true, paused: false, custom_price: false,
      note: "Pass-through only. Released Oct 2026; not yet live-tested with Prism.", max_output_tokens: 131072, price: { input: "0.20", cached_input: "0.20", output: "0.70", source: "Third-party price trackers; check your Inception dashboard" }, upcoming: [] },
  ];
  let settings = { onboarded: new URLSearchParams(location.search).has("onboarded"), default_provider: "GEMINI", models: { GEMINI: "gemini-3.8-flash", INCEPTION: "mercury-2.5" },
    per_request_usd: "0.05", daily_usd: "1.00", monthly_usd: "10.00", optimize: true, optimization_paused_models: [], save_transcripts: false,
    max_output_tokens: 1024, temperature: 0.4, system_prompt: "", check_updates: true, remember_keys: true, price_overrides: {} };
  const keys = { GEMINI: { saved: true, masked: "••••••••a1B9" }, INCEPTION: { saved: false, masked: "" } };
  const history = [];
  const today = new Date();
  const series = Array.from({ length: 30 }, (_, i) => { const d = new Date(today); d.setDate(d.getDate() - 29 + i);
    const r = (i * 37 % 11); return { day: d.toISOString().slice(0, 10), spend: (r * 0.0011).toFixed(6), saved: (r % 3 === 0 ? r * 0.0004 : 0).toFixed(6), requests: r }; });
  window.pywebview = { api: {
    async bootstrap() { return { version: "1.0.0rc1", display_version: "1.0.0 RC1 (demo)", settings, providers: { GEMINI: "Google Gemini", INCEPTION: "Inception" }, catalog,
      prices_checked: "2026-11-08", keys, can_remember_keys: true, spend: { today_usd: "0.0123", month_usd: "0.4120" }, worker: { ready: true, warming: false },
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
        net_saving_usd: dup ? "0.00149" : "0", optimization_ms: dup ? 116.4 : 0, provider_ms: 1820.2, removed_documents: dup ? 4 : 0, warning: null, spend: { today_usd: "0.0133", month_usd: "0.4130" } };
      history.unshift({ id: result.id, created_utc: new Date().toISOString(), provider: result.provider, model: result.model, status: "OK", strategy: result.strategy,
        reason: result.reason, original_tokens: result.original_tokens, forwarded_tokens: result.forwarded_tokens, charged_usd: result.cost_usd, cost_usd: result.cost_usd,
        gross_saving_usd: result.gross_saving_usd, net_saving_usd: result.net_saving_usd, title: "", has_transcript: false, error_code: null, truncated: false });
      return { result }; },
    async cancel() { return { ok: true }; },
    async pick_documents() { const unit = "Quarterly policy excerpt. " + "evidence ".repeat(240);
      return { documents: [1, 2, 3, 4, 5].map(i => ({ source: "policy.txt", content: unit, truncated: false })).concat([{ source: "notes.md", content: "A distinct note.", truncated: false }]), skipped: [] }; },
    async read_dropped() { return { documents: [], skipped: [] }; },
    async history() { return { items: history }; },
    async transcript() { return { transcript: null }; },
    async summary() { return { totals: { requests: 42, optimized: 9, failed: 2, tokens_removed: 19843, spend: "0.4120", gross_saved: "0.0148", net_saved: "0.0131", original_tokens: 88211 }, series, spend: { today_usd: "0.0123", month_usd: "0.4120" } }; },
    async export_csv() { return { saved: true }; }, async delete_transcripts() { return { ok: true }; }, async delete_everything() { return { ok: true }; },
    async check_updates() { await wait(500); return { configured: true, latest: "v1.0.0-rc.1", current: "1.0.0rc1", update: false, url: "#" }; },
    async open_link() { return { ok: true }; }, async open_data_folder() { return { ok: true }; },
    async reset_breaker() { return { ok: true }; }, async resume_optimization() { return { settings }; }, async worker_status() { return { worker: { ready: true } }; },
  } };
  setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 50);
})();
