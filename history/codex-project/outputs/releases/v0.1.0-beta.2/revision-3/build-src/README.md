# SiriusX Prism 0.1.0-beta.2 — offline remediation overlay

This is a separate operational beta package against the unchanged 0.1.0-rc.1
core. It is prepared and tested offline, **not deployed or approved for live
traffic**. The optimization beta remains blocked by cache accounting and the
complete dedupe latency gate. Do not approve requests 26–100 or enter a provider key for this work.

The UNKNOWN-cache profile runs the frozen ephemeral analyzer and pure planner
with no eligible transformation candidates. It sends the original only after
authentication, current privacy/route checks, native original counting and
durable spend reservation. It avoids an irrelevant transform subprocess,
candidate counting and duplicate scanning. The disconnect watcher wakes on its
stop event while retaining its 50 ms disconnect checks. Output JSON, numeric,
Unicode and provider-count checks still precede response release, including
buffered streaming. No retry, deduplication, compression or model routing is
enabled by this overlay.

The configured 500 ms, 15% duplicate density, 2,000 duplicate tokens, $0.0005/5%
gross and $0.00025/3% net floors are unchanged. Authentication retains scrypt
N=16384, r=8, p=1. Hourly/day/lifetime caps remain $0.10/$0.25/$1.00. Read the
remediation report for measured percentiles and remaining limitations.

The second offline revision uses the pinned cryptography 50.0.1 scrypt
backend, with exactly the same N=16384, r=8, p=1, dklen=32 and existing
verifiers. It neither caches credentials nor skips revocation reads. Missing
dependencies retain the original hashlib algorithm; that slower fallback does
not inherit the accelerated profile's latency qualification. Dependencies were
copied from an already installed bundled runtime into isolated test storage;
the frozen runtime was not modified. requirements-beta2.txt pins the measured
dependency versions for review before any separately authorized deployment.

CacheApplicability emits closed metadata with five states and matched
provider/model/service evidence. Missing or zero cached usage, a nonce and
store=false never prove cache ineligibility. The configured Gemini model still
has UNKNOWN applicability. The gateway withholds all transformation candidates.
The 96-case matrix and dedupe benchmark use explicitly marked sealed local
mock evidence; they cannot authorize a live Gemini request.

The default CLI state path deliberately points to `../siriusx-beta/run`, reusing
its retained authentication, shutdown flags and authoritative spend.sqlite3.
Beta.2 writes a separate metadata-beta2.jsonl journal. A version upgrade must
never initialize a fresh spend ledger or replace the retained state. Its
current live=false, shutdown=true and optimization=false flags stay unchanged.
The prior source, pinned core image and prior release are not replaced.

No launch command is executed in this remediation. Future deployment requires
an explicit separate approval and the retained ledger, not a fresh state
directory. This source overlay uses the already installed frozen core runtime;
it contains no credentials, real run state, database, prompts or model outputs.
Synthetic fixture definitions and tests are public test source only.

See ../PRIVATE_BETA_REMEDIATION_REPORT.md and
../siriusx-beta-remediation/ for offline measurements and regression evidence.
The second revision's evidence is in ../siriusx-beta2-remediation/.

