"""Closed experiment metadata schema; no customer content or generic payload sink."""
from decimal import Decimal
import math
import re

from siriusx_optimizer.enums import ReasonCode
from siriusx_optimizer.plugins.models import PluginCode
from siriusx_beta2.errors import Code

FIELDS = frozenset('''stage source pairs admissions stop_reason maximum_generation_calls maximum_operations
automatic_retries global_optimization_enabled cache_economics privacy_incidents secret_incidents
tool_integrity_incidents generation_calls_attempted generation_calls_completed provider_operations
worker_stats inflight queued spawned reaped terminated started callbacks_started closed
live_worker_pids idle_worker_pids warming pair nominal_density constructed_density before_receipt
after_receipt direct optimized economics completed model usage quality http_status ttft_ms latency_ms
provider_request_id streaming strategy reason fallback_action transform_ms worker_ms capacity_ready
optimization_ms economic_quote cache_state cache_reason original_provider_tokens transformed_provider_tokens
actual_tokens_removed actual_reduction_percent original_tokens forwarded_tokens removed_tokens
baseline_input_usd optimized_input_usd baseline_output_reservation_usd optimized_output_reservation_usd
incremental_output_reservation_usd count_tokens_reservation_usd execution_usd latency_penalty_usd
other_fixed_reservation_usd baseline_total_usd optimized_total_usd provider_gross_saving_usd
modelled_net_usd modelled_net_percent monetary_thresholds_passed accepted eligible provider_measured
verified_input_gross_percent output_cost_direct_usd output_cost_optimized_usd tokens body_sha256
operation route request_id reserved_usd body_bytes attempted error provider_tokens returned_model
promptTokenCount cachedContentTokenCount candidatesTokenCount thoughtsTokenCount totalTokenCount
before after beta_dispatches beta_reserved_usd lifetime_reserved_usd cap_usd ready pid maximum_generations
maximum_new_reservation_usd worker_capacity_ready integrity_quality dispatched'''.split())
LABELS = {str(code.value) for group in (ReasonCode, PluginCode, Code) for code in group}
LABELS.update('''RUNNING PASSED NOT_PASSED STOPPED LIVE_GEMINI_COUNT_TOKENS TEST_DATA UNVERIFIED
UNVERIFIED_NO_CACHE_SAVING_CLAIM PASS FAIL UNKNOWN NONE RAW_FORWARD NO_OP DEDUPLICATE COUNT DIRECT SIRIUSX
BILLABLE_GENERATION NON_BILLABLE_TOKEN_COUNT CACHE_INELIGIBLE BELOW_DOCUMENTED_CACHE_MINIMUM A B C
CAMPAIGN_CALL_LIMIT CACHE_REFERENCE_PRESENT PROVIDER_SECRET_LEAKAGE PROVIDER_HTTP_ERROR PROVIDER_RESPONSE_LIMIT
CACHE_EVIDENCE_CONFLICT INPUT_ACCOUNTING_MISMATCH OUTPUT_CAP_EXCEEDED OUTPUT_QUALITY_FAIL PROVIDER_TIMEOUT
PROVIDER_PROTOCOL_ERROR LATENCY_GATE_FAIL FINAL_ECONOMIC_GATE_FAIL ORIGINAL_CACHE_MARGIN_FAIL
MINI_TRANCHE_FAILED_CLOSED QUALITY_INTEGRITY_FAIL TOOL_INTEGRITY_FAIL REQUEST_BODY_BINDING_FAIL
NATIVE_COUNT_EVIDENCE_UNVERIFIED PRIVACY_OR_ROUTE_BLOCKED CACHE_OR_CAPACITY_UNVERIFIED
OPTIMIZER_FAILED_ROUTE_BLOCKED MODEL_PARITY_FAIL POST_DISPATCH_ECONOMIC_GATE_FAIL
CALIBRATION_POLICY_BLOCKED'''.split())


def validate(value, *, depth=0):
    try:
        if depth > 24:
            raise ValueError
        if type(value) is dict:
            if set(value)-FIELDS or any(type(key) is not str for key in value):
                raise ValueError
            for key, item in value.items():
                if type(item) is str:
                    if key == 'body_sha256':
                        if not re.fullmatch('[0-9a-f]{64}', item): raise ValueError
                    elif key in ('request_id', 'provider_request_id'):
                        if not re.fullmatch('[A-Za-z0-9_.:-]{1,160}', item): raise ValueError
                    elif key in ('model', 'returned_model'):
                        if not re.fullmatch(r'gemini-3\.8-flash(?:-[0-9]{3,12})?', item): raise ValueError
                    elif key.endswith('_usd') or key.endswith('_percent'):
                        if len(item) > 80 or not Decimal(item).is_finite(): raise ValueError
                    elif item not in LABELS:
                        raise ValueError
                else:
                    validate(item, depth=depth+1)
        elif type(value) in (list, tuple):
            if len(value) > 1000: raise ValueError
            for item in value: validate(item, depth=depth+1)
        elif value is not None and type(value) not in (int, bool, float):
            raise ValueError
        elif type(value) is float and not math.isfinite(value):
            raise ValueError
    except Exception:
        raise ValueError('MINI_METADATA_REJECTED') from None
