# SiriusX Prism 0.1.0-beta.12

One owner-local executable selects between the two already integrated provider
routes. The selection is explicit; no key is auto-tested across destinations.
The Inception route uses the unchanged Beta.10 NO_OP service. The Gemini route
uses the Beta.11 exact-count and process-isolated economic path. Both retain
privacy, circuit-breaker, spend, no-retry, and metadata-only controls.

This release does not integrate CodeCraft, Novita, iNeed, or arbitrary API
keys. Keys are provider-specific, and accepting a new one safely requires an
approved endpoint/model, parser, bounded timeouts, route policy, and offline
tests. The app rejects unsupported provider choices rather than sending a key
to a guessed endpoint.

