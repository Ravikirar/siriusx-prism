# Security

- Network access is limited to a fixed list of HTTPS hosts. Redirects are not followed, and response sizes are bounded.
- API keys are sent only to their own provider and are kept in memory or Windows Credential Manager, never in Prism's files or logs.
- The interface runs under a strict Content Security Policy. It has no remote scripts or inline scripts, and inline styles are blocked.
- Requests are never retried automatically. A provider is paused for five minutes after 3 consecutive failures, or 4 of its last 10 requests.
- Before anything is sent, Prism reserves the most a request could cost against your per-request, daily, monthly and optional total limits. A failure that might still be billed keeps that reservation.
- Duplicate removal runs in a separate worker process with no network access. Every removal is checked with the provider's own token counter before it is used.

Report security problems privately through https://siriusxai.com/prism. Please don't open public issues for them.
