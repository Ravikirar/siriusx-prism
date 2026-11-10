"""Inception NO_OP owner route on the existing private-beta controls."""
import asyncio
import json

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7.prism_gemini38_profile import POLICY
from siriusx_beta4.ops import event
from siriusx_beta5.service import FreeBetaService
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.planner import plan_request

from .adapter import ENDPOINT, MODEL, PROVIDER, outbound, validate
from .ledger import InceptionSpendLedger
from .provider import InceptionProvider
from .telemetry import Journal, record


class InceptionOwnerService(FreeBetaService):
    model = MODEL

    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None):
        super().__init__(directory, client_ids=client_ids, admin_token=admin_token,
                         provider=provider or InceptionProvider(), supervisor=supervisor,
                         provider_key=provider_key)
        # Same SQLite file and caps; the new method makes one full $0.02 hold
        # atomically under both shared and per-user limits before generation.
        self.ledger = InceptionSpendLedger(self.directory / 'spend.sqlite3', self.config)
        self.journal = Journal(self.directory / 'metadata-beta6.jsonl')

    def admin_metadata(self):
        result = super().admin_metadata()
        result['provider_spend_estimated_usd'] = None
        result['estimated_provider_cost_usd'] = None
        result['billing_coverage'] = False
        result['provider_cost_status'] = 'UNVERIFIED'
        return result

    async def _inception_call(self, request_id, client_id, body, disconnected):
        self._guard(client_id)
        if await disconnected():
            raise BetaError(Code.CLIENT_DISCONNECTED, 499)
        self.ledger.reserve_inception(request_id, ENDPOINT)
        self._guard(client_id)

        async def guarded():
            self._guard(client_id)
            return await self.provider.generate(body, self._provider_key)

        was_open = self.breaker.open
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
        else:
            self.breaker.record(200)
            return result
        finally:
            if not was_open and self.breaker.open:
                try:
                    self.breaker_journal.write(event(request_id, client_id, http_status=503,
                        reason_code=Code.UPSTREAM.value))
                except Exception:  # noqa: BLE001 - fail closed if audit fails
                    self.controls.set(shutdown=True)
                    raise BetaError(Code.INTERNAL, 500) from None

    async def run_owner(self, request_id, client_id, original, bypass, disconnected):
        with self.ledger.bind(client_id):
            flags = self._guard(client_id)
            validate(original)
            if not self._provider_key:
                raise BetaError(Code.UPSTREAM, 503)
            self.ledger.admit(request_id)
            body = outbound(original)
            if len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 65536:
                raise BetaError(Code.INVALID_REQUEST, 413)
            capabilities = ProviderCapabilities(provider=PROVIDER, model=MODEL,
                supports_prompt_cache=True, supports_native_compaction=False,
                supports_streaming=False, supports_tools=False, supports_vision=False,
                context_window=16384, cache_minimum_tokens=0,
                cache_requires_exact_prefix=True)
            # Unknown Inception economics: this zero-rate placeholder is used
            # only by the pure planner with an empty candidate set. It is never
            # used for reservation, pricing claims, or optimization eligibility.
            pricing = ProviderPricing(provider=PROVIDER, model=MODEL,
                input_cost_per_million=0, cached_input_cost_per_million=0,
                output_cost_per_million=0)
            features = analyze_request(original, capabilities=capabilities, policy=POLICY,
                context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED if flags['privacy_allowed']
                    else PrivacyStatus.BLOCKED, original_route_allowed=flags['route_allowed'],
                    estimated_output_tokens=original.get('max_completion_tokens', 512),
                    user_bypass=bypass))
            decision = plan_request(features, pricing, capabilities, POLICY, ())
            expected = Strategy.RAW_FORWARD if bypass else Strategy.NO_OP
            if decision.selected_strategy is Strategy.STOP:
                raise BetaError(Code.PRIVACY if not flags['privacy_allowed'] else Code.ROUTE, 403)
            if decision.selected_strategy is not expected:
                raise BetaError(Code.INTERNAL, 500)
            reason = (Code.ROLLBACK.value if bypass or not flags['optimization_enabled']
                      else Code.CACHE.value)
            text, usage, model, provider_ms = await self._inception_call(
                request_id, client_id, body, disconnected)
            if model != MODEL or type(text) is not str or not text:
                self.controls.set(shutdown=True)
                raise BetaError(Code.QUALITY, 502)
            self.journal.write(record(request_id, client_id, reason_code=reason,
                tokens=usage.get('prompt_tokens') if usage is not None else None,
                output_tokens=usage.get('completion_tokens') if usage is not None else None,
                provider_ms=provider_ms))
            return text, usage or {}, model, 'NO_OP'
