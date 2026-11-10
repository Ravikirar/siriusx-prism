"""Deployable, fixed synthetic Beta.2 route using the qualified Stage 7 path."""
import asyncio
import json
from decimal import Decimal
from hashlib import sha256
from importlib.resources import files
from threading import Event
from time import perf_counter
from typing import cast

from siriusx_beta2_stage7 import (
    beta_tranche,
    count_only,
    high_duplicate_cohort,
    live_policy,
    native_protocol,
    prism_gemini38_profile,
)
from siriusx_beta2_stage7.accounting import NativeSpendLedger
from siriusx_beta2_stage7.calibration import Stop

from . import fixtures
from .app import BetaService
from .errors import BetaError, Code
from .provider import GeminiProvider
from .telemetry import record


class GenerationCircuitBreaker(beta_tranche.ProviderCircuitBreaker):
    """Exact Stage 7 rolling-ten/consecutive rule, including early fourth failure."""

    def record(self, status):
        result = super().record(status)
        if sum(self.recent) >= 4:
            self.open = True
        return result or self.open

    def record_transport_failure(self):
        if self.open:
            return True
        self.recent.append(True)
        self.consecutive += 1
        self.open = self.consecutive >= 3 or sum(self.recent) >= 4
        return self.open


class QualifiedBetaService(BetaService):
    """Six fixed public synthetic workloads; no general customer prompt ingress."""

    manages_provider_failures = True
    model = prism_gemini38_profile.MODEL

    def __init__(self, directory, *, provider=None, supervisor=None, provider_key=None):
        config = prism_gemini38_profile.LIMITS
        selected = provider or GeminiProvider(config, base=prism_gemini38_profile.BASE,
                                               protocol=native_protocol)
        super().__init__(directory, config, provider=selected,
                         supervisor=supervisor or live_policy.LiveReadySupervisor(),
                         provider_key=provider_key)
        self.ledger = NativeSpendLedger(self.directory / 'spend.sqlite3', config)
        self.breaker = GenerationCircuitBreaker()

    def _guard(self, client_id, case):
        flags = self.controls.check(require_live=True)
        self.parent_ledger.check()
        self.auth.authorize_client(client_id, case)
        if self.breaker.open:
            raise BetaError(Code.UPSTREAM, 503)
        return flags

    async def _native_call(self, request_id, client_id, case, endpoint, bound, operation,
                           disconnected):
        self._guard(client_id, case)
        if await disconnected():
            raise BetaError(Code.CLIENT_DISCONNECTED, 499)
        cast(NativeSpendLedger, self.ledger).reserve_native(request_id, endpoint, bound)
        self._guard(client_id, case)

        async def guarded():
            self._guard(client_id, case)
            return await operation()

        try:
            result = await self.observe(
                asyncio.wait_for(guarded(), self.config.provider_timeout_seconds),
                disconnected)
        except BetaError as error:
            if error.provider_status is not None:
                self.breaker.record(error.provider_status)
            elif error.code in {Code.TIMEOUT, Code.UPSTREAM}:
                self.breaker.record_transport_failure()
            raise
        except TimeoutError:
            self.breaker.record_transport_failure()
            raise BetaError(Code.TIMEOUT, 504) from None
        self.breaker.record(200)
        return result

    @staticmethod
    def _candidate(index):
        _, _, original = beta_tranche.candidate(index, high_duplicate_cohort)
        transformed = fixtures.distinct(original)
        before = high_duplicate_cohort.native(original)
        after = high_duplicate_cohort.native(transformed)
        name = f'SYN-{index:02d}'
        manifest = json.loads(files('siriusx_beta2_stage7').joinpath('candidate_manifest.json').read_text())
        row = manifest[index - 1]
        if (row['id'] != name or row['model'] != prism_gemini38_profile.MODEL
                or row['offline_integrity'] != 'PASS'
                or row['original_body_sha256'] != sha256(native_protocol.encode(before)).hexdigest()
                or row['transformed_body_sha256'] != sha256(native_protocol.encode(after)).hexdigest()):
            raise BetaError(Code.INTERNAL, 500)
        return before, after

    async def run(self, request_id, client_id, case, stream, bypass, disconnected,
                  *, request_started=None):
        self._guard(client_id, case)
        if not self._provider_key:
            raise BetaError(Code.UPSTREAM, 503)
        if case not in {f'SYN-{i:02d}' for i in live_policy.ALLOWED}:
            raise BetaError(Code.WORKLOAD_FORBIDDEN, 403)
        self.ledger.admit(request_id)
        started = request_started if request_started is not None else perf_counter()
        original, candidate = self._candidate(int(case[-2:]))
        if (prism_gemini38_profile.cache_mechanism(original)
                or prism_gemini38_profile.cache_mechanism(candidate)):
            raise BetaError(Code.CACHE, 403)
        key = self._provider_key
        count_endpoint = prism_gemini38_profile.BASE + ':countTokens'
        count = await self._native_call(request_id, client_id, case, count_endpoint, 3300,
            lambda: self.provider.count(original, key), disconnected)
        before = count_only.record_receipt(original, count, 'LIVE_GEMINI_COUNT_TOKENS')
        if count > self.config.maximum_request_tokens:
            raise BetaError(Code.INVALID_REQUEST, 413)

        outbound, forwarded = original, count
        strategy, reason, quality, fallback = 'NO_OP', Code.CACHE.value, 'PASS', 'NONE'
        optimization_ms = 0.0
        economic_quote = None
        flags = self._guard(client_id, case)
        if bypass or not flags['optimization_enabled']:
            reason = Code.ROLLBACK.value
        elif count > 3300 or count >= prism_gemini38_profile.CACHE_MINIMUM:
            reason = Code.CACHE.value
        elif not self.supervisor.ready():
            reason = Code.CAPACITY.value
        else:
            projected = await self._native_call(request_id, client_id, case, count_endpoint, 3300,
                lambda: self.provider.count(candidate, key), disconnected)
            after = count_only.record_receipt(candidate, projected, 'LIVE_GEMINI_COUNT_TOKENS')
            proof = beta_tranche.qualify_exact(original, candidate, before, after, count_only,
                quality='PASS', capacity_ready=self.supervisor.ready(), added_ms=100)
            if proof.get('eligible') and proof.get('actual_tokens_removed', 0) >= 2000:
                cancelled = Event()
                try:
                    outbound, result = await self.observe(asyncio.to_thread(
                        live_policy.prepare, int(case[-2:]), original, candidate,
                        before, after, self.supervisor,
                        guard=lambda: self._guard(client_id, case), cancelled=cancelled),
                        disconnected, cancel_worker=cancelled)
                except Stop as error:
                    self._guard(client_id, case)
                    if error.code not in {'OPTIMIZER_FAILED', 'QUALITY_INTEGRITY_FAIL',
                                          'TOOL_INTEGRITY_FAIL', 'LATENCY_GATE_FAIL'}:
                        raise BetaError(Code.INTERNAL, 500) from None
                    reason, fallback = error.code, 'RAW_FORWARD'
                else:
                    strategy, reason, quality = 'DEDUPLICATE', Code.ACCEPTED.value, result['quality']
                    optimization_ms = result['optimization_ms']
                    economic_quote = result['economic_quote']
                    forwarded = after['tokens']
            else:
                reason = str(proof.get('reason', Code.SAVING.value))
        self._guard(client_id, case)
        suffix = ':streamGenerateContent?alt=sse' if stream else ':generateContent'
        text, usage, model, ttft, _provider_ms = await self._native_call(
            request_id, client_id, case, prism_gemini38_profile.BASE + suffix, forwarded,
            lambda: self.provider.generate(outbound, key, stream), disconnected)
        if (usage['promptTokenCount'] != forwarded
                or usage['cachedContentTokenCount'] not in (None, 0)
                or usage['candidatesTokenCount'] + (usage['thoughtsTokenCount'] or 0)
                   > self.config.maximum_output_tokens
                or not fixtures.output_quality(text)):
            self.controls.set(shutdown=True)
            raise BetaError(Code.ACCOUNTING if (usage['promptTokenCount'] != forwarded
                             or usage['cachedContentTokenCount'] not in (None, 0))
                            else Code.QUALITY, 502)
        price = self.config.money('input_usd_per_million') / Decimal(1000000)
        original_cost, forwarded_cost = Decimal(count) * price, Decimal(forwarded) * price
        net = economic_quote['modelled_net_usd'] if economic_quote else '0'
        applicability = prism_gemini38_profile.classify(original, before)
        elapsed = (perf_counter() - started) * 1000
        fallback_reasons = {'OPTIMIZER_FAILED': Code.OPTIMIZER.value,
                            'QUALITY_INTEGRITY_FAIL': Code.QUALITY.value,
                            'TOOL_INTEGRITY_FAIL': Code.QUALITY.value,
                            'LATENCY_GATE_FAIL': Code.LATENCY.value}
        telemetry_reason = (reason if reason in {item.value for item in Code}
                            else fallback_reasons.get(reason, Code.CACHE.value))
        self.journal.write(record(request_id, client_id, model=prism_gemini38_profile.MODEL,
            strategy=strategy, reason_code=telemetry_reason,
            input_tokens_before=count, input_tokens_after=forwarded,
            duplicate_tokens_removed=count-forwarded,
            provider_cost_before=str(original_cost), provider_cost_after=str(forwarded_cost),
            provider_gross_saving=str(original_cost-forwarded_cost),
            execution_cost=economic_quote['execution_usd'] if economic_quote else '0',
            modelled_net_saving=net, transform_latency_ms=optimization_ms,
            added_latency_ms=optimization_ms, provider_ttft_ms=ttft,
            total_latency_ms=elapsed, quality_status=quality, fallback_action=fallback,
            cached_input_tokens=usage['cachedContentTokenCount'],
            completion_tokens=usage['candidatesTokenCount'],
            reasoning_tokens=usage['thoughtsTokenCount'], total_tokens=usage['totalTokenCount'],
            **applicability.metadata()))
        return text, usage, model
