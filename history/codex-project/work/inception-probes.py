"""Local pre-dispatch probes only; no credentials or real provider calls."""
from pathlib import Path
import json
import httpx

root = Path(__file__).resolve().parents[1] / "outputs/staging-inception-rc1"
fake_auth = "Bearer TEST_DATA_NOT_A_REAL_KEY"
secret = "TEST_DATA_गुप्त_秘密_🔐"
checks = []
with httpx.Client(base_url="http://127.0.0.1:8183", trust_env=False, timeout=5) as client:
    for path in ("/health/live", "/health/ready", "/version"):
        response = client.get(path)
        assert response.status_code == 200
        if path == "/version":
            assert response.json()["version"] == "0.1.0-rc.1"
        checks.append({"probe": path, "status": response.status_code})
    for label, headers, payload, status, reason in (
        ("missing_auth", {}, {"model": "mercury-2.5", "messages": []}, 401, "AUTHORIZATION_REQUIRED"),
        ("forbidden_route", {"authorization": fake_auth}, {"model": "FORBIDDEN_MODEL", "messages": [{"role": "user", "content": secret}]}, 403, "PROVIDER_ROUTE_FORBIDDEN"),
        ("malformed_messages", {"authorization": fake_auth}, {"model": "mercury-2.5", "messages": secret}, 400, "INVALID_REQUEST")):
        response = client.post("/v1/chat/completions", json=payload, headers=headers)
        assert response.status_code == status and response.json()["error"]["code"] == reason
        assert fake_auth not in response.text and secret not in response.text
        checks.append({"probe": label, "status": status, "reason": reason})
    response = client.get("http://127.0.0.1:8184/metrics.json")
    assert response.status_code == 200
    metrics = response.json()
    assert metrics["provider"] == "INCEPTION" and metrics["model"] == "mercury-2.5"
    assert metrics["real_provider_requests"] == 0 and metrics["gate"] == "NOT_PASSED"
    checks.append({"probe": "empty_real_metadata_dashboard", "status": 200})
result = {"local_probes": checks, "passed": len(checks), "failed": 0,
          "provider_calls": 0, "authentications_attempted": 0,
          "scope": "Health/version, pre-dispatch denial paths and empty dashboard only"}
(root / "LOCAL_DEPLOYMENT_PROBES.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps({"local_probes_passed": len(checks), "provider_calls": 0}))
