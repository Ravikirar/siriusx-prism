"""Prepare a separate external provider profile; never copy credentials/run state."""
from pathlib import Path
import json

workspace = Path(__file__).resolve().parents[1]
source = workspace / "outputs/staging-rc1"
target = workspace / "outputs/staging-inception-rc1"
assert not target.exists(), "PROFILE_ALREADY_EXISTS"
target.mkdir()
names = ["staging.py", "corpus.py", "dashboard.py", "compose.yaml", "registry.json", "config.json",
         "keep-staging-alive.py", "start-services.ps1", "run-staging.ps1", "Run staging.cmd",
         "tests/test_staging.py", "tests/test_dashboard.py", "dashboard/index.html",
         "dashboard/dashboard.css", "dashboard/dashboard.js"]
for name in names:
    text = (source / name).read_text(encoding="utf-8")
    for before, after in (("gpt-4.1-mini-2025-04-14", "mercury-2.5"),
                          ("https://api.openai.com/v1/chat/completions", "https://api.inceptionlabs.ai/v1/chat/completions"),
                          ("OPENAI", "INCEPTION"), ("OpenAI", "Inception"),
                          ("8181", "8183"), ("8182", "8184"),
                          ("siriusx-controlled-staging-rc1", "siriusx-inception-staging-rc1")):
        text = text.replace(before, after)
    path = target / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

config_path = target / "config.json"
config = json.loads(config_path.read_text())
config.update(input_cost_per_million_usd="0.20", cached_input_cost_per_million_usd="0.02",
              completion_cost_per_million_usd="0.75", minimum_request_interval_seconds=10,
              pricing_source="https://docs.inceptionlabs.ai/get-started/models", pricing_checked_date="2026-09-27",
              pricing_note="Configurable conservative standard-rate snapshot, not authoritative defaults or an invoice. Reserves use undiscounted rates; launch discount and promotional credit are not assumed. Account grant, remaining balance and eligibility must be checked locally.")
config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
registry_path = target / "registry.json"
registry = json.loads(registry_path.read_text())
registry["description"] = "CONTROLLED INCEPTION STAGING ONLY. Conservative undiscounted rates checked 2026-09-27, not authoritative defaults. Prefix cache minimum/TTL undocumented; cache probability remains zero. No credentials."
registry["providers"][0]["pricing"].update(input_cost_per_million="0.20", cached_input_cost_per_million="0.02", output_cost_per_million="0.75")
registry["providers"][0]["capabilities"]["cache_minimum_tokens"] = 0
registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
print("Separate Inception profile prepared. No run state, keys or artifacts copied.")
