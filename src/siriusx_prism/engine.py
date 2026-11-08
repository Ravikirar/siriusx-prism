"""Request orchestration: validation, budget holds, optimization gates,
provider call, accounting checks, settlement. No automatic retries."""
import threading
import time
from collections import deque
from datetime import date
from decimal import Decimal
from time import perf_counter

from . import gemini, inception, models, optimizer
from . import http as http_mod
from .errors import Code, PrismError

MAX_PROMPT_CHARS = 200_000
MAX_SYSTEM_CHARS = 8_000
MAX_DOCUMENTS = 64
MAX_DOCUMENT_CHARS = 400_000
MAX_TOTAL_CHARS = 1_500_000
MILLION = Decimal(1_000_000)
BILLING_UNCERTAIN = {Code.TIMEOUT, Code.NETWORK, Code.RESPONSE_INVALID, Code.RESPONSE_BLOCKED,
                     Code.ACCOUNTING, Code.CANCELLED, Code.INTERNAL}


class Breaker:
    """Pause a provider after 3 consecutive failures or 4 of the last 10."""

    def __init__(self, pause_seconds=300, clock=time.monotonic):
        self.recent = deque(maxlen=10)
        self.consecutive = 0
        self.until = 0.0
        self.pause_seconds = pause_seconds
        self.clock = clock

    @property
    def paused(self):
        return self.clock() < self.until

    @property
    def seconds_left(self):
        return max(0, int(self.until - self.clock()))

    def success(self):
        self.recent.append(False)
        self.consecutive = 0

    def failure(self):
        self.recent.append(True)
        self.consecutive += 1
        if self.consecutive >= 3 or sum(self.recent) >= 4:
            self.until = self.clock() + self.pause_seconds
            self.recent.clear()
            self.consecutive = 0

    def reset(self):
        self.until = 0.0
        self.recent.clear()
        self.consecutive = 0


def _clean_documents(raw):
    if raw is None:
        return []
    if type(raw) is not list or len(raw) > MAX_DOCUMENTS:
        raise PrismError(Code.TOO_LARGE if type(raw) is list else Code.INVALID_REQUEST)
    result = []
    for item in raw:
        if type(item) is not dict:
            raise PrismError(Code.INVALID_REQUEST)
        source, content = item.get("source"), item.get("content")
        if type(source) is not str or not source.strip() or len(source) > 200 or type(content) is not str:
            raise PrismError(Code.INVALID_REQUEST)
        if len(content) > MAX_DOCUMENT_CHARS:
            raise PrismError(Code.TOO_LARGE)
        doc = {"source": source.strip(), "content": content}
        if item.get("protected") is True:
            doc["protected"] = True
        result.append(doc)
    return result


class Engine:
    def __init__(self, *, settings_store, keys, ledger, session=None, supervisor=None, today=date.today):
        self.settings_store = settings_store
        self.keys = keys
        self.ledger = ledger
        self.session = session or http_mod.client()
        self.supervisor = supervisor or optimizer.NoSupervisor()
        self.today = today
        self.breakers = {name: Breaker() for name in models.PROVIDERS}
        self.gemini = gemini.GeminiClient(self.session)
        self.inception = inception.InceptionClient(self.session)
        self._busy = threading.Lock()

    # ------------------------------------------------------------------
    def profile(self, provider, model_id, settings):
        profile = models.find(provider, model_id)
        if profile is None:
            raise PrismError(Code.MODEL_UNSUPPORTED)
        return models.with_override(profile, settings.price_overrides.get(f"{provider}/{model_id}"))

    def validate(self, payload, settings):
        if type(payload) is not dict:
            raise PrismError(Code.INVALID_REQUEST)
        provider = payload.get("provider", settings.default_provider)
        model_id = payload.get("model") or settings.models.get(provider)
        profile = self.profile(provider, model_id, settings)
        prompt = payload.get("prompt")
        if type(prompt) is not str or not prompt.strip():
            raise PrismError(Code.INVALID_REQUEST)
        if len(prompt) > MAX_PROMPT_CHARS:
            raise PrismError(Code.TOO_LARGE)
        system = payload.get("system", settings.system_prompt) or ""
        if type(system) is not str or len(system) > MAX_SYSTEM_CHARS:
            raise PrismError(Code.INVALID_REQUEST)
        documents = _clean_documents(payload.get("documents"))
        if len(prompt) + len(system) + sum(len(d["content"]) for d in documents) > MAX_TOTAL_CHARS:
            raise PrismError(Code.TOO_LARGE)
        max_output = min(settings.max_output_tokens, profile.max_output_tokens)
        request = {"prompt": prompt, "system": system, "documents": documents,
                   "max_output_tokens": max_output, "temperature": settings.temperature}
        return profile, request

    def _key(self, provider):
        key = self.keys.get(provider)
        if not key:
            raise PrismError(Code.KEY_MISSING)
        return key

    @staticmethod
    def _title(prompt):
        line = " ".join(prompt.split())
        return line[:77] + "…" if len(line) > 78 else line

    def _guard(self, provider, cancelled):
        if cancelled is not None and cancelled.is_set():
            raise PrismError(Code.CANCELLED)
        breaker = self.breakers[provider]
        if breaker.paused:
            raise PrismError(Code.PROVIDER_PAUSED)

    def _record_provider_error(self, provider, error: PrismError):
        if error.code in (Code.PROVIDER_BUSY, Code.PROVIDER_ERROR, Code.TIMEOUT, Code.NETWORK):
            self.breakers[provider].failure()

    # ------------------------------------------------------------------
    def send(self, payload, cancelled: threading.Event | None = None) -> dict:
        if not self._busy.acquire(blocking=False):
            raise PrismError(Code.BUSY)
        try:
            settings = self.settings_store.load()
            profile, request = self.validate(payload, settings)
            key = self._key(profile.provider)
            self._guard(profile.provider, cancelled)
            price = profile.price_on(self.today())
            if profile.provider == "GEMINI":
                result = self._send_gemini(profile, price, request, key, settings, cancelled)
            else:
                result = self._send_inception(profile, price, request, key, settings, cancelled)
            if settings.save_transcripts:
                self.ledger.save_transcript(result["id"], system=request["system"], prompt=request["prompt"],
                                            documents=request["documents"], response=result["text"])
            return result
        finally:
            self._busy.release()

    def _limits(self, settings):
        return dict(per_request=settings.money("per_request_usd"), daily=settings.money("daily_usd"),
                    monthly=settings.money("monthly_usd"), lifetime=settings.lifetime())

    # ------------------------------------------------------------------
    def _send_gemini(self, profile, price, request, key, settings, cancelled):
        provider = profile.provider
        body = gemini.native(request, profile)
        try:
            before = self.gemini.count(body, profile, key, cancelled=cancelled)
        except PrismError as error:
            self._record_provider_error(provider, error)
            raise
        hold = (Decimal(before) * price.input_per_million
                + Decimal(request["max_output_tokens"]) * price.output_per_million) / MILLION
        request_id = self.ledger.reserve(provider=provider, model=profile.model_id, hold=hold,
                                         title=self._title(request["prompt"]) if settings.save_transcripts else "",
                                         **self._limits(settings))
        self.ledger.operation(request_id, "COUNT", 200)
        strategy, reason, outgoing, forwarded = "NO_OP", "NOT_QUALIFIED", body, before
        optimization_ms, net_saving = 0.0, Decimal(0)
        removed_documents = 0
        try:
            strategy, reason, outgoing, forwarded, optimization_ms, net_saving, removed_documents = \
                self._optimize(profile, price, request, body, before, key, settings, request_id, cancelled)
            self._guard(provider, cancelled)
            strict = strategy == "DEDUPLICATE"
            started = perf_counter()
            try:
                text, usage, truncated = self.gemini.generate(outgoing, profile, key, strict=strict,
                                                              cancelled=cancelled)
            except PrismError as error:
                self.ledger.operation(request_id, "GENERATE", error.status)
                self._record_provider_error(provider, error)
                if error.code is Code.ACCOUNTING and strict:
                    self._pause_optimization(profile)
                raise
            provider_ms = (perf_counter() - started) * 1000
            self.ledger.operation(request_id, "GENERATE", 200)
            self.breakers[provider].success()
        except PrismError as error:
            self.ledger.fail(request_id, code=error.code.value,
                             billing_possible=error.code in BILLING_UNCERTAIN and error.status in (None, 200),
                             strategy=strategy, reason=reason, original_tokens=before,
                             forwarded_tokens=forwarded)
            raise
        except Exception:
            self.ledger.fail(request_id, code=Code.INTERNAL.value, billing_possible=True,
                             original_tokens=before, forwarded_tokens=forwarded)
            raise PrismError(Code.INTERNAL) from None
        warning = None
        # Optimized requests must match the provider's own count exactly (as on the
        # qualified live pairs). Pass-through requests are billed from usage either way.
        if strategy == "DEDUPLICATE" and (usage.prompt != forwarded or usage.cached not in (None, 0)):
            warning = Code.ACCOUNTING.value
            self._pause_optimization(profile)
        cached = usage.cached or 0
        output = usage.output + (usage.thoughts or 0)
        cost = ((Decimal(usage.prompt - cached) * price.input_per_million
                 + Decimal(cached) * price.cached_input_per_million
                 + Decimal(output) * price.output_per_million) / MILLION)
        gross = Decimal(before - forwarded) * price.input_per_million / MILLION
        self.ledger.settle(request_id, cost=cost, strategy=strategy, reason=reason, original_tokens=before,
                           forwarded_tokens=forwarded, output_tokens=usage.output,
                           thought_tokens=usage.thoughts, gross_saving=gross, net_saving=net_saving,
                           optimization_ms=optimization_ms, provider_ms=round(provider_ms, 1),
                           truncated=truncated)
        return self._result(request_id, profile, text, truncated, strategy, reason, before, forwarded,
                            usage.output, cost, gross, net_saving, optimization_ms, provider_ms,
                            removed_documents, warning)

    def _pause_optimization(self, profile):
        name = f"{profile.provider}/{profile.model_id}"
        settings = self.settings_store.load()
        if name not in settings.optimization_paused_models:
            self.settings_store.update({"optimization_paused_models":
                                        settings.optimization_paused_models + [name]})

    def _optimize(self, profile, price, request, body, before, key, settings, request_id, cancelled):
        """Returns (strategy, reason, outgoing body, forwarded tokens, ms, net saving, removed docs)."""
        unchanged = lambda why: ("NO_OP", why, body, before, 0.0, Decimal(0), 0)  # noqa: E731
        name = f"{profile.provider}/{profile.model_id}"
        if not profile.optimization_qualified:
            return unchanged("NOT_QUALIFIED")
        if not settings.optimize:
            return unchanged("OFF")
        if name in settings.optimization_paused_models:
            return unchanged("PAUSED")
        documents = request["documents"]
        if len(documents) < 2:
            return unchanged("NO_DOCUMENTS")
        if optimizer.cache_state(profile, body, before, gemini.has_cache_reference) != "CACHE_INELIGIBLE":
            return unchanged("CACHE_UNKNOWN")
        if not self.supervisor.ready():
            return unchanged("CAPACITY")
        indices = optimizer.duplicate_indices(documents)
        if not indices:
            return unchanged("NO_DUPLICATES")
        kept = optimizer.candidate_documents(documents, indices)
        candidate_request = {**request, "documents": kept}
        candidate_body = gemini.native(candidate_request, profile)
        self._guard(profile.provider, cancelled)
        try:
            after = self.gemini.count(candidate_body, profile, key, cancelled=cancelled)
        except PrismError as error:
            self.ledger.operation(request_id, "COUNT", error.status)
            self._record_provider_error(profile.provider, error)
            raise
        self.ledger.operation(request_id, "COUNT", 200)
        if after > before:
            return unchanged("OPTIMIZER")
        preliminary = optimizer.quote(price, before, after, 100, request["max_output_tokens"])
        if not preliminary["accepted"]:
            return unchanged(preliminary["reason"])
        original_form = optimizer.chat_form(request, profile, documents)
        candidate_form = optimizer.chat_form(request, profile, kept)
        try:
            ctx = optimizer.plan(original_form, profile, price, before, after, indices,
                                 request["max_output_tokens"])
        except Exception:  # noqa: BLE001 - planner failure keeps the original request
            ctx = None
        if ctx is None:
            return unchanged("PLANNER")
        started = perf_counter()
        try:
            elapsed = optimizer.execute(self.supervisor, original_form, candidate_form, ctx, indices, started)
            if gemini.native(candidate_request, profile) != candidate_body:
                raise ValueError
        except TimeoutError:
            return unchanged("LATENCY")
        except Exception:  # noqa: BLE001 - never expose payload or worker errors
            return unchanged("OPTIMIZER")
        final = optimizer.quote(price, before, after, elapsed, request["max_output_tokens"])
        if not final["accepted"]:
            return unchanged(final["reason"])
        return ("DEDUPLICATE", "ACCEPTED", candidate_body, after, round(elapsed, 2),
                final["net_usd"], len(indices))

    # ------------------------------------------------------------------
    def preview(self, payload, cancelled: threading.Event | None = None) -> dict:
        """Free dry run for Gemini: native countTokens only, no generation, no charge.
        Reports what Prism would send and whether the saving gates would pass."""
        if not self._busy.acquire(blocking=False):
            raise PrismError(Code.BUSY)
        try:
            settings = self.settings_store.load()
            profile, request = self.validate(payload, settings)
            if profile.provider != "GEMINI":
                raise PrismError(Code.MODEL_UNSUPPORTED)
            key = self._key(profile.provider)
            self._guard(profile.provider, cancelled)
            price = profile.price_on(self.today())
            body = gemini.native(request, profile)
            try:
                before = self.gemini.count(body, profile, key, cancelled=cancelled)
            except PrismError as error:
                self._record_provider_error(profile.provider, error)
                raise
            after, reason, removed_documents = before, None, 0
            name = f"{profile.provider}/{profile.model_id}"
            documents = request["documents"]
            indices = optimizer.duplicate_indices(documents) if len(documents) >= 2 else []
            if not profile.optimization_qualified:
                reason = "NOT_QUALIFIED"
            elif not settings.optimize:
                reason = "OFF"
            elif name in settings.optimization_paused_models:
                reason = "PAUSED"
            elif len(documents) < 2:
                reason = "NO_DOCUMENTS"
            elif optimizer.cache_state(profile, body, before, gemini.has_cache_reference) != "CACHE_INELIGIBLE":
                reason = "CACHE_UNKNOWN"
            elif not indices:
                reason = "NO_DUPLICATES"
            else:
                candidate = gemini.native({**request, "documents": optimizer.candidate_documents(documents, indices)},
                                          profile)
                try:
                    after = self.gemini.count(candidate, profile, key, cancelled=cancelled)
                except PrismError as error:
                    self._record_provider_error(profile.provider, error)
                    raise
                quote = optimizer.quote(price, before, after, 100, request["max_output_tokens"]) \
                    if 0 < after <= before else {"accepted": False, "reason": "OPTIMIZER"}
                reason = quote["reason"]
                removed_documents = len(indices) if quote["accepted"] else 0
            would = reason == "ACCEPTED"
            sent = after if would else before
            hold = (Decimal(sent) * price.input_per_million
                    + Decimal(request["max_output_tokens"]) * price.output_per_million) / MILLION
            return {"model_label": profile.label, "original_tokens": before, "forwarded_tokens": sent,
                    "would_optimize": would, "reason": reason, "reason_text": optimizer.REASONS.get(reason, ""),
                    "removed_documents": removed_documents, "max_cost_usd": str(hold),
                    "duplicate_documents": len(indices), "cohort_max_tokens": optimizer.COHORT_MAX_TOKENS,
                    "minimum_removed_tokens": optimizer.MIN_DUPLICATE_TOKENS}
        finally:
            self._busy.release()

    # ------------------------------------------------------------------
    def _send_inception(self, profile, price, request, key, settings, cancelled):
        provider = profile.provider
        body = inception.outbound(request, profile)
        text_bytes = sum(len(m["content"].encode()) for m in body["messages"])
        estimated_input = text_bytes // 2 + 64
        hold = (Decimal(estimated_input) * price.input_per_million
                + Decimal(request["max_output_tokens"]) * price.output_per_million) / MILLION
        request_id = self.ledger.reserve(provider=provider, model=profile.model_id, hold=hold,
                                         title=self._title(request["prompt"]) if settings.save_transcripts else "",
                                         **self._limits(settings))
        reason = "NOT_QUALIFIED"
        try:
            self._guard(provider, cancelled)
            started = perf_counter()
            try:
                text, usage, truncated = self.inception.generate(body, profile, key, cancelled=cancelled)
            except PrismError as error:
                self.ledger.operation(request_id, "GENERATE", error.status)
                self._record_provider_error(provider, error)
                raise
            provider_ms = (perf_counter() - started) * 1000
            self.ledger.operation(request_id, "GENERATE", 200)
            self.breakers[provider].success()
        except PrismError as error:
            self.ledger.fail(request_id, code=error.code.value,
                             billing_possible=error.code in BILLING_UNCERTAIN and error.status in (None, 200),
                             reason=reason)
            raise
        except Exception:
            self.ledger.fail(request_id, code=Code.INTERNAL.value, billing_possible=True)
            raise PrismError(Code.INTERNAL) from None
        warning = None
        if usage is None:
            cost, prompt_tokens, output_tokens = hold, None, None
            warning = "USAGE_MISSING"
        else:
            cost = (Decimal(usage.prompt - usage.cached) * price.input_per_million
                    + Decimal(usage.cached) * price.cached_input_per_million
                    + Decimal(usage.output) * price.output_per_million) / MILLION
            prompt_tokens, output_tokens = usage.prompt, usage.output
        self.ledger.settle(request_id, cost=cost, strategy="NO_OP", reason=reason,
                           original_tokens=prompt_tokens, forwarded_tokens=prompt_tokens,
                           output_tokens=output_tokens, thought_tokens=usage.reasoning if usage else None,
                           gross_saving=Decimal(0), net_saving=Decimal(0), optimization_ms=0,
                           provider_ms=round(provider_ms, 1), truncated=truncated)
        return self._result(request_id, profile, text, truncated, "NO_OP", reason, prompt_tokens,
                            prompt_tokens, output_tokens, cost, Decimal(0), Decimal(0), 0.0, provider_ms,
                            0, warning)

    @staticmethod
    def _result(request_id, profile, text, truncated, strategy, reason, before, forwarded, output, cost,
                gross, net, optimization_ms, provider_ms, removed_documents, warning):
        return {"id": request_id, "text": text, "truncated": bool(truncated), "provider": profile.provider,
                "model": profile.model_id, "model_label": profile.label, "strategy": strategy,
                "reason": reason, "reason_text": optimizer.REASONS.get(reason, ""),
                "original_tokens": before, "forwarded_tokens": forwarded, "output_tokens": output,
                "cost_usd": str(cost), "gross_saving_usd": str(gross), "net_saving_usd": str(net),
                "optimization_ms": round(optimization_ms, 1), "provider_ms": round(provider_ms, 1),
                "removed_documents": removed_documents, "warning": warning}

    # ------------------------------------------------------------------
    def test_key(self, provider, key) -> dict:
        """Gemini keys are checked with a free countTokens call. Inception has no
        free check, so its key is verified by the user's first real request."""
        if provider != "GEMINI":
            return {"ok": True, "checked": False, "cost_usd": "0"}
        settings = self.settings_store.load()
        profile = self.profile(provider, settings.models.get(provider), settings)
        body = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}]}
        self.gemini.count(body, profile, key)
        return {"ok": True, "checked": True, "cost_usd": "0"}

    def close(self):
        try:
            self.session.close()
        finally:
            self.supervisor.close()
