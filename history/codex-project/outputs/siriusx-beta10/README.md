# SiriusX Prism 0.1.0-beta.10 — owner-local spend correction

Beta.9's owner EXE blocked the second same-day request before provider dispatch:
its inherited private-user daily ceiling was $0.03 while each Inception request
reserves $0.02. The retained owner already had $0.02 reserved that day. This
is a spend-policy rejection, not an API-key or provider failure.

Beta.10 is a separate owner-only release. It allows one owner to use the
existing shared $0.25 daily and $1 lifetime ceilings. The shared $0.10 hourly
ceiling, $0.02 per-request reservation, 10 owner requests per day, historical
ledger, circuit breaker, privacy/route checks, NO_OP strategy and no-retry
behavior remain enforced. No reservation is deleted or refunded. Beta.9 and
all earlier releases remain unchanged.

The Windows package includes the retained metadata-only spend ledger. On the
original computer it uses that existing state; on another computer it seeds
local state once from the included snapshot. Run only one installation against
a shared budget. Enter the current Inception key in the masked field. The app
does not save or log that key, request content, or response text.

This release has only offline mocked tests and a packaged EXE self-test. The
already-approved Beta.9 owner-service live request passed before this spend
correction; Beta.10 itself has made no live provider call.
