# SiriusX Prism 0.1.0-beta.7

Owner-local timeout overlay for both existing Gemini and Inception routes. Beta.6 and all earlier releases are unchanged. The owner services and provider adapters default to 5-second connect, 10-second write, 60-second response-header, 15-second response-body, and 80-second total **per upstream operation** limits. `OwnerDeadlines` accepts bounded overrides for a local runtime. It does not alter optimizer, privacy, economic, spend, circuit-breaker, or retry policy.

Use `siriusx_beta7.service.GeminiOwnerService` or `InceptionOwnerService` with `siriusx_beta7.app.create_app`. Credentials are injected only into service memory by the owner runtime. The release gate and packaged smoke use fake providers; they make no real provider calls.
