# SiriusX Prism 0.1.0-beta.10 — owner spend correction

The Beta.9 Windows app displayed `BETA_SPEND_LIMIT_REACHED` before provider
dispatch. The retained owner had $0.02 reserved on the current UTC day. Its
next Inception call required a $0.02 pre-dispatch hold, which exceeded the
inherited $0.03 private-user daily cap. The API key was not the cause, and the
blocked attempt did not make a provider generation call.

Beta.10 is a separate owner-only overlay. Its one existing owner identity may
use the unchanged shared $0.25 daily and $1 lifetime ceilings. The shared
$0.10 hourly ceiling, $0.02 per-request hold, 10 requests per user per day,
historical reservations, privacy/route controls, circuit breaker, metadata-only
telemetry, and no-retry behavior remain. The owner ledger is reused without
erasing or refunding any reservation. Beta.9 and earlier releases are unchanged.

Offline verification reproduced the Beta.9 second-request block, accepted the
same reservation through Beta.10, and confirmed the shared hourly limit still
blocks. A temporary copy of the retained owner ledger accepted the next
$0.02 reservation, reaching $0.37107948 reserved lifetime in the copy; the
real ledger was not changed. The focused privacy/NO_OP test passed. The
packaged EXE self-test sends two mocked same-day requests and checks privacy
STOP and metadata secrecy. No live provider request was made for Beta.10.

The owner enters the current Inception key in the masked desktop field. It
remains in process memory and is not included in the package. The app is for
owner-local use; Inception optimization economics remain unqualified, so the
planner selects NO_OP.
