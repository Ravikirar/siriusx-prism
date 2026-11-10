"""Tranche timing reconstruction: retain absent stages as unknown."""
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[2]
rows=[json.loads(line) for line in (ROOT/'outputs/siriusx-beta/run/metadata.jsonl').read_text().splitlines()]
out=[]
missing=('client_to_gateway_arrival','authentication','request_parsing','analyzer','native_token_count_waits',
         'cache_classification','planner','economic_estimator','quality_policy_prechecks','provider_dispatch',
         'provider_headers','provider_first_network_byte','post_processing','telemetry','client_completion')
for r in rows:
    if r['status']!='SENT':continue
    known={'request_id':r['request_id'],'gateway_start_to_validated_provider_completion_ms':r['total_latency_ms'],
           'reported_added_ms':r['added_latency_ms'],'reported_worker_transform_ms':r['transform_latency_ms'],
           'generation_adapter_window_derived_ms':r['total_latency_ms']-r['added_latency_ms'],
           'upstream_first_visible_text_ms':r['provider_ttft_ms'],
           'added_non_worker_transform_residual_ms':r['added_latency_ms']-r['transform_latency_ms'],
           'siriusx_pre_provider_local_ms':None,'provider_upstream_network_ms':None,
           'siriusx_post_provider_local_ms':None,'true_total_gateway_local_ms':None,
           'true_client_ttft_overhead_ms':None,'provider_variance_contribution_ms':None,
           'missing_stages':list(missing),
           'definition':'added = total entry-to-validation minus SAME REQUEST generation adapter window; includes countTokens network waits; excludes final telemetry fsync and client response'}
    out.append(known)
summary={'successes_reconstructed':len(out),'clock':'perf_counter monotonic',
         'native_count_calls_per_success':2,'same_request_generation_subtraction':True,
         'paired_direct_calls_in_tranche_1':0,'posthoc_stage_split_possible':False,
         'live_provider_variance_contribution_quantifiable':False,
         'metric_mislabel_found':True,'historical_elapsed_values_changed':False,
         'ttft_boundary_bug':'Provider TTFT is upstream visible text, not gateway-client TTFT; client SSE is buffered.',
         'prior_calibration_boundary_bug':'Both use monotonic send clocks, but SiriusX includes an extra probe fetch and final settlement/fsync; sequential DIRECT vs SIRIUSX generation samples cannot isolate local overhead.'}
Path(__file__).with_name('tranche1-timing-reconstruction.json').write_text(json.dumps({'summary':summary,'requests':out},indent=2),encoding='utf-8')
print(json.dumps(summary))
