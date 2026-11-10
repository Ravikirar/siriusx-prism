"""Final metadata-only report. No network, credential, retry or RC1 edits."""
import json
from pathlib import Path
import sys
sys.path.insert(0, 'outputs/staging-inception-rc1')
import staging as s
import checkpoint_investigation as ci
import g_stream_investigation as g
import dashboard

s.verify_release()
checkpoint, state = g.load()
partner_state = ci.read_json(g.ROOT / 'partner-state.json')
assert set(partner_state) == {'status', 'observation', 'expected_attempts', 'expected_charged_or_reserved_usd'}
partner = g.validate_record(partner_state['observation'])
assert partner['route'] == 'SIRIUSX' and partner['case'] == 'G' and partner['request_order'] == 2
assert state['status'] == 'STOPPED' and state['next_step'] == 1
records = state['observations'] + [partner]
ledger = s.initialize_ledger(s.load_config(), s.ROOT / 'run')
assert ledger.attempts == partner_state['expected_attempts'] == checkpoint['initial_attempts'] + 2
assert str(ledger.charged) == partner_state['expected_charged_or_reserved_usd']
parity = records[0]['client_probe']['outbound_request'] == partner['client_probe']['outbound_request'] == partner['server_probe']['outbound_request']
assert parity
root = g.ROOT
result = {'functional_staging_gate': 'BLOCKED', 'streaming_G_functional_parity': 'BLOCKED',
    'siriusx_G_partner': 'PASSED' if partner['error'] == 'NONE' else 'BLOCKED', 'cache_functional_trials': 'UNFINISHED',
    'streaming_G_classification': g.classify(records), 'blocked_stage': 'DIRECT_NO_BODY_SEND_COMPLETION_NO_PROVIDER_HEADERS',
    'economic_calibration': 'BLOCKED_BY_PROVIDER_ACCOUNTING', 'economic_accounting': 'UNVERIFIED',
    'new_attempts': 2, 'cumulative_attempts': ledger.attempts, 'cumulative_charged_or_reserved_usd': str(ledger.charged),
    'rc1_changed': False, 'optimization_enabled': False, 'automatic_retries': 0, 'direct_replayed': False,
    'repeat_pairs_sent': 0, 'cache_calls_sent': 0, 'stop_reason': state['stop_reason']}
ci.atomic_json(root / 'conclusions.json', result)
prior_metrics = ci.read_json(root / 'previous-metrics.json')
receipts = [s.Receipt(**r) for r in prior_metrics['requests']]
for r in records:
    p = r['client_probe']['outbound_request']
    o = ci.Observation(r['case'], r['route'], True, False, 30, r['client_probe']['http_status'], r['wall_clock_latency_ms'],
        r['ttft_ms'], r['prompt_tokens'], r['cached_input_tokens'], r['completion_tokens'], r['reasoning_tokens'], r['total_tokens'],
        r['returned_model_id'], p['sha256'], p['byte_length'], True, r['quality'], r['error'])
    receipts.append(ci.receipt(o, checkpoint['trial']))
ci.atomic_json(s.ROOT / 'run/metrics.json', s.summary(receipts, 'NO_OP_PARITY', 'NETWORK_ERROR'))
dashboard.dashboard_data()  # Closed schema, recomputed instead of trusting a report string.
c, p = partner['client_probe'], partner['server_probe']
co, po = c['stage_offsets_ms'], p['stage_offsets_ms']

def number(n):
    return 'NOT OBSERVED' if n is None else f'{n:.3f}' if type(n) is float else str(n)

report = '# STAGING_REPORT_RC1\n\nSIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1\n\n'
report += 'FUNCTIONAL STAGING GATE: BLOCKED\n\nECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING\n\n'
report += 'The requested G pair was attempted once per route. DIRECT failed with NETWORK_ERROR after 11,149.542 ms, without a recorded body-send completion, provider headers or stream bytes. Its full $0.0033728 reservation remains charged/reserved. The still-unsent SiriusX partner then passed in 1,266.826 ms. The DIRECT request was never repeated. No repeat pair or cache trial was sent because the pair did not pass.\n\n'
table = [('Streaming G root cause', result['streaming_G_classification'] + ' (classification H)'),
    ('Failure boundary', 'DIRECT request start to transport/body-send completion; no send completion or provider response observed'),
    ('Direct first-byte latency', 'NOT OBSERVED; zero stream chunks'),
    ('SiriusX upstream first-byte latency', number(po['first_upstream_byte_received']) + ' ms after server request receipt'),
    ('SiriusX client first-byte latency', number(co['first_client_byte_received']) + ' ms after client request start'),
    ('SiriusX first content delta / TTFT', number(partner['ttft_ms']) + ' ms after client request start'),
    ('Stream completion latency', number(partner['wall_clock_latency_ms']) + ' ms client wall time'),
    ('Upstream first byte to ASGI handoff', number(p['durations_ms']['upstream_byte_to_ASGI_client_handoff']) + ' ms'),
    ('Request body parity', 'PASS: prepared DIRECT body = SiriusX ingress body = observed gateway outbound body; DIRECT transmission was not confirmed'),
    ('SSE parser status', 'SiriusX upstream and client probes PASS; DIRECT had no data to parse; RC1 remains opaque byte relay'),
    ('Cache trials status', 'UNFINISHED; 0 of 6 sent'),
    ('Functional staging status', 'BLOCKED: DIRECT G failure prevents complete/repeated paired checks'),
    ('Economic calibration status', 'BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED'),
    ('Budget used', '$' + str(ledger.charged) + ' estimated/reserved of $1; includes failed reservations'),
    ('Live attempts', str(ledger.attempts) + '/100 cumulative; 2 new'), ('RC1 changed', 'NO'),
    ('Production upstream timeout', '30 seconds unchanged'), ('G external observation deadline', '90 seconds only'),
    ('Optimization / deduplication / semantic compression', 'DISABLED'), ('Automatic retries', 'NONE'),
    ('Deployment', 'NONE')]
report += '| Measurement | Result |\n|---|---|\n' + '\n'.join('| ' + k + ' | ' + v + ' |' for k, v in table) + '\n\n'
report += '## Failure attribution\n\n'
report += 'The latest DIRECT failure occurred before the transport reported completed request-body sending. No HTTP status, provider headers, first byte, SSE event or content delta was observed. The exact DNS/connect/TLS/write substage was not captured for that failed call, so a narrower root cause cannot be assigned. A later credential-free DNS/TCP/TLS check passed in 365.069 ms; it sent no HTTP request, used no key and consumed no provider attempt. That later result does not explain the earlier connection failure.\n\n'
report += 'The original 30-second SiriusX G timeout was not reproduced by its single current partner. Prompt upstream arrival and a 0.320445 ms upstream-to-ASGI handoff show no current gateway buffering/forwarding delay in this sample. One successful partner cannot establish repeatability. No RC1 defect has been proven. Classification is exactly H: UNKNOWN; the current DIRECT connection failure and historical SiriusX timeout remain distinct unresolved events.\n\n'
report += '## Monotonic stream path\n\n'
report += 'Each probe stores absolute monotonic timestamps and offsets relative to its own start, plus stage-to-stage durations. Windows client and Linux server clocks are never subtracted from one another. Gateway send timestamps measure ASGI handoff completion, not physical network transmission. HTTPX segments are not TCP packet captures.\n\n'
report += '| Stage | DIRECT client offset ms | SiriusX client offset ms | SiriusX server offset ms |\n|---|---|---|---|\n'
d = records[0]['client_probe']['stage_offsets_ms']
rows = [('Request start/receipt', d['request_start'], co['client_request_start'], po['SiriusX_request_received']),
    ('Request body received by gateway', None, None, po['request_body_received']),
    ('Provider request construction', None, None, po['provider_request_started']),
    ('Request body send completed', d['request_body_sent'], co['client_request_body_sent'], po['provider_request_sent']),
    ('Response headers received', d['provider_headers_received'], co['client_headers_received'], po['provider_headers_received']),
    ('First provider/upstream/client byte', d['first_provider_byte_received'], co['first_client_byte_received'], po['first_upstream_byte_received']),
    ('First complete SSE event', d['first_complete_SSE_event_received'], co['first_complete_SSE_event_received'], po['first_complete_SSE_event_parsed']),
    ('First content delta', d['first_content_delta_received'], co['first_content_delta_received'], po['first_content_delta_parsed']),
    ('First ASGI client handoff', None, None, po['first_client_byte_forwarded']),
    ('Final SSE event / DONE', d['final_event_received'], co['final_client_event'], po['final_upstream_event']),
    ('Final ASGI client handoff', None, None, po['final_client_event']),
    ('Stream completed', d['stream_completed'], co['stream_completed'], po['stream_completed']),
    ('Timeout/error observation', d['timeout_error'], co['timeout_error'], po['timeout_error'])]
for name, a, b, e in rows:
    report += '| ' + ' | '.join([name, number(a), number(b), number(e)]) + ' |\n'
report += '\nServer stage durations: ' + '; '.join(k.replace('_', ' ') + ' = ' + number(v) + ' ms' for k, v in p['durations_ms'].items()) + '.\n\n'
report += '## Request and framing parity\n\n'
outbound = p['outbound_request']
report += f"All three prepared/observed bodies match SHA-256 `{outbound['sha256']}`, {outbound['byte_length']} bytes. Model is `{s.MODEL}`; stream=true; tools and response_format are absent. The provider endpoint is the fixed Inception /v1/chat/completions endpoint. Non-secret headers match: content-type=application/json, accept=text/event-stream, accept-encoding=identity. The hash applies only to the exact public synthetic G payload, not customer content. It proves body equality at the observer boundaries, not successful DIRECT TLS transmission.\n\n"
for label, trace in [('DIRECT client', records[0]['client_probe']), ('SiriusX upstream', p), ('SiriusX client', c)]:
    f = trace['framing']
    report += f"- {label}: {f['network_chunk_count']} chunks; sizes={f['network_chunk_sizes_bytes']}; total={f['total_bytes']} bytes; complete SSE events={f['complete_SSE_events']}; partial buffer lengths={f['partial_buffer_lengths_bytes']}; event spans chunks={f['event_boundaries_span_chunks']}; UTF-8 spans chunks={f['UTF8_codepoints_span_chunks']}; DONE={f['terminator_DONE_observed']}; parser={f['parser_status']}; observer thread CPU={f['observer_parse_cpu_ms']:.6f} ms.\n"
report += '\nUpstream/client segment sizes, total bytes, SSE counts and terminator agree. The expected Unicode reply passed the in-memory deterministic quality check; reply text was discarded. Live G did not split UTF-8 or SSE events across segments in this sample. Offline checks cover all byte boundaries and randomized fragmentation; native-image proof preserved byte-for-byte segments with single-byte UTF-8 splits. Diagnostic parsing is outside production; RC1 has no SSE parser.\n\n'
report += '## Functional gate\n\n| Check | Result |\n|---|---|\n'
functional = [('Request parity', 'PASS at observed body boundaries; DIRECT transmission unconfirmed'),
    ('Non-stream parity', 'PASS: retained earlier corpus successes'), ('Stream parity', 'BLOCKED: DIRECT G connection failure; SiriusX partner PASS; paired repeats not run'),
    ('Tools', 'PASS: retained forced tool and tool-result history checks'), ('Unicode', 'SiriusX G PASS; DIRECT G repeatability unresolved'),
    ('Structured output', 'PASS: retained F nonstream and stream checks'),
    ('Failure handling', 'PASS in offline regressions: privacy stop, forbidden route, 30-second timeout semantics, cancellation, no retry and pessimistic ledger retention'),
    ('Cache functional behavior', 'UNFINISHED: all six trials remain pending')]
report += '\n'.join('| ' + k + ' | ' + v + ' |' for k, v in functional) + '\n\n'
report += '## Economic calibration\n\n| Measurement | Result |\n|---|---|\n'
report += '| Token accounting repeatability | UNVERIFIED: original identical DIRECT B counts 2312, 2355, 2302; no offset or normalization |\n'
report += '| Cache accounting | UNVERIFIED: six cache trials not run; current SiriusX G reports zero cached tokens |\n'
report += '| Cost-model reliability | UNVERIFIED: configured rate estimates/reservations are not reconciled billing or promotional-credit deductions |\n\n'
report += '| Route | HTTP | Prompt | Cached | Completion | Reasoning | Total | Returned model | Quality | Error |\n|---|---|---|---|---|---|---|---|---|---|\n'
for r in records:
    values = [r['route'], r['client_probe']['http_status'], r['prompt_tokens'], r['cached_input_tokens'], r['completion_tokens'],
        r['reasoning_tokens'], r['total_tokens'], r['returned_model_id'], r['quality'], r['error']]
    report += '| ' + ' | '.join('UNKNOWN' if v is None else str(v) for v in values) + ' |\n'
report += '\nCounts are preserved as returned. Cache and reasoning tokens are subsets, not added twice. No token savings, normalized usage, fixed accounting offset or optimizer economic benefit is claimed. Dashboard optimizer input tokens avoided and attributable savings remain zero; its wider controlled/economic gate remains NOT_PASSED. Previous B/F min/max/median/spread and range-overlap evidence is preserved in [previous-report.md](run/g-stream-investigation/previous-report.md). This incomplete G pair cannot establish a new direct/proxy usage variance range.\n\n'
report += '## Verification and restoration\n\n'
report += 'All 98 external staging tests passed, including the one-call partner/no-replay regression; Ruff passed. In the exact frozen image, 6 baseline and 9 observer checks passed with network disabled: G and both cache templates preserve all byte segments, provider timeout behavior, privacy stops and forbidden-route stops. Execution timeout stayed 750 ms; ProviderHTTP timeout stayed 30 seconds; sealed callback methods were not replaced. Image, complete environment, user, resources, ports and security settings match the original container. The observer changes only the external launcher and adds a read-only mount.\n\n'
report += 'The temporary observer was stopped and the original unchanged RC1 gateway was restored. Restoration is confirmed by [final-verification.json](run/g-stream-investigation/final-verification.json). Frozen 99-file SHA inventories for both source and release passed. Existing RC1 full-suite release evidence remains historical; only the external staging suite was rerun during this investigation. No optimization, deployment, production-timeout change or RC1 patch occurred.\n\n'
report += 'Artifacts retain metadata only: [DIRECT journal](run/g-stream-investigation/state.json), [SiriusX partner journal](run/g-stream-investigation/partner-state.json), [configuration equality](run/g-stream-investigation/configuration-proof.json), [credential-free connectivity](run/g-stream-investigation/connectivity-only.json), [conclusions](run/g-stream-investigation/conclusions.json). Journals refuse failed or uncertain replay. Keys existed only in the hidden prompt and active request memory; no prompts, outputs, raw SSE, API keys, Authorization values, cookies or arbitrary exceptions were written.\n'
(s.ROOT / 'STAGING_REPORT_RC1.md').write_text(report, encoding='utf-8')
print(json.dumps(result))
