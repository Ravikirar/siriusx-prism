"""Native Gemini protocol for fixed public synthetic fixtures only."""
# ruff: noqa: BLE001 -- Never expose payload-bearing parser errors.
import hashlib
import json
import re
from decimal import Decimal

MODEL = 'gemini-3.1-flash-lite'
BASE = 'https://generativelanguage.googleapis.com/v1beta/models/' + MODEL
GENERATE = BASE + ':generateContent'
STREAM = BASE + ':streamGenerateContent?alt=sse'
COUNT = BASE + ':countTokens'
GATEWAY = 'http://127.0.0.1:8187/v1/chat/completions'
PROBE = 'http://127.0.0.1:8187/__gemini_probe'
EXPECTED = '50|2.1|नमस्ते🌍'
CODES = {'NONE', 'HARNESS_FAILED', 'CAP_REACHED', 'CALIBRATION_NOT_PASSED', 'OVERHEAD_UNPRICED',
    'INTERACTIVE_INPUT_REQUIRED', 'STAGING_LOCK_UNAVAILABLE',
    'HTTP_ERROR', 'TIMEOUT', 'NETWORK_ERROR', 'USAGE_INVALID', 'MODEL_MISMATCH', 'QUALITY_FAIL',
    'STREAM_INVALID', 'PARITY_FAIL', 'ACCOUNTING_INCONSISTENT', 'CACHE_USAGE_UNREPORTED',
    'NET_VALUE_BELOW_MARGIN', 'LATENCY_BUDGET_EXCEEDED', 'PRIVACY_POLICY_BLOCKED', 'PROVIDER_ROUTE_FORBIDDEN'}


class Stop(ValueError):
    def __init__(self, code):
        super().__init__(code if code in CODES else 'HARNESS_FAILED')


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def metadata(body):
    return {'sha256': hashlib.sha256(body).hexdigest(), 'byte_length': len(body)}


def payload(stream=False):
    prefix = 'Public fictional inventory. Do not infer facts from repetitions.\n' + '\n'.join(
        f'Fictional item {n:03d}: blue boxes, amount 50, never 500, version 2.1.' for n in range(85))
    return {'model': MODEL, 'messages': [
        {'role': 'system', 'content': prefix},
        {'role': 'user', 'content': 'For item 000 return exactly ' + EXPECTED + ' and nothing else.'}],
        'temperature': 0, 'max_completion_tokens': 512, 'stream': stream,
        'stream_options': {'include_usage': True}, 'store': False}


def to_native(value):
    """Closed fixture mapping, shared by DIRECT and the external gateway hook."""
    try:
        assert set(value) == {'model', 'messages', 'temperature', 'max_completion_tokens', 'stream', 'stream_options', 'store'}
        assert value['model'] == MODEL and type(value['stream']) is bool
        assert value['temperature'] == 0 and value['max_completion_tokens'] == 512
        assert value['stream_options'] == {'include_usage': True} and value['store'] is False
        system, user = value['messages']
        assert set(system) == set(user) == {'role', 'content'}
        assert system['role'] == 'system' and user['role'] == 'user'
        assert all(type(v['content']) is str for v in (system, user))
        return {'systemInstruction': {'parts': [{'text': system['content']}]},
            'contents': [{'role': 'user', 'parts': [{'text': user['content']}]}],
            'generationConfig': {'temperature': 0, 'candidateCount': 1, 'maxOutputTokens': 512,
                'thinkingConfig': {'thinkingLevel': 'minimal'}}, 'store': False}
    except Exception:
        raise Stop('PARITY_FAIL') from None


def known_chat_bodies():
    from dedup_adapter import render, synthetic_request
    original = synthetic_request()
    short = synthetic_request()
    short['retrieved_documents'] = short['retrieved_documents'][:1]
    return tuple(encode(v) for v in (payload(False), payload(True), render(original), render(short)))


def native_for_chat(body):
    if body not in known_chat_bodies():
        raise Stop('PARITY_FAIL')
    return encode(to_native(json.loads(body)))


def count_body(native):
    # Include system instructions and all generation steering information.
    if native not in tuple(native_for_chat(v) for v in known_chat_bodies()):
        raise Stop('PARITY_FAIL')
    return encode({'generateContentRequest': {'model': 'models/' + MODEL, **json.loads(native)}})


def integer(value, *, zero=True):
    if type(value) is not int or not (0 if zero else 1) <= value <= 10000000:
        raise Stop('USAGE_INVALID')
    return value


def model_id(value):
    if type(value) is not str or not re.fullmatch(re.escape(MODEL) + r'(?:-[0-9]{3,12})?', value):
        raise Stop('MODEL_MISMATCH')
    return value


def usage(value):
    """Retain native counts. Missing cache data is unknown, not silently zero."""
    try:
        u = value['usageMetadata']
        prompt = integer(u['promptTokenCount'], zero=False)
        output = integer(u['candidatesTokenCount'], zero=False)
        total = integer(u['totalTokenCount'], zero=False)
        cached = integer(u['cachedContentTokenCount']) if 'cachedContentTokenCount' in u else None
        thoughts = integer(u['thoughtsTokenCount']) if 'thoughtsTokenCount' in u else None
        if cached is not None and cached > prompt:
            raise Stop('USAGE_INVALID')
        if 'toolUsePromptTokenCount' in u and integer(u['toolUsePromptTokenCount']) != 0:
            raise Stop('USAGE_INVALID')
        # For this tool-free text fixture a missing thought field is consistent
        # only with an exact prompt+candidate total. Preserve its missing status.
        if total != prompt + output + (thoughts or 0):
            raise Stop('USAGE_INVALID')
        return {'promptTokenCount': prompt, 'cachedContentTokenCount': cached,
            'candidatesTokenCount': output, 'thoughtsTokenCount': thoughts, 'totalTokenCount': total}
    except Exception:
        raise Stop('USAGE_INVALID') from None


def prices(config, counts):
    prompt = counts['promptTokenCount']
    output = counts['candidatesTokenCount'] + (counts['thoughtsTokenCount'] or 0)
    cached = counts['cachedContentTokenCount']
    input_rate = Decimal(config['input_cost_per_million_usd'])
    cache_rate = Decimal(config['cached_input_cost_per_million_usd'])
    output_price = Decimal(config['output_cost_per_million_usd']) * output
    upper = ((prompt - (cached or 0)) * input_rate + (cached or 0) * cache_rate + output_price) / 1000000
    lower = upper if cached is not None else (prompt * cache_rate + output_price) / 1000000
    return {'provider_cost_estimate_usd': str(upper) if cached is not None else None,
        'provider_cost_lower_bound_usd': str(lower), 'provider_cost_upper_bound_usd': str(upper),
        'cost_basis': 'OBSERVED_USAGE_CONFIGURED_PAID_RATES_NOT_INVOICE' if cached is not None else 'CACHE_UNREPORTED_COST_RANGE_NOT_INVOICE'}


def candidate(value, *, final=False):
    """Transient visible text; no raw text is returned in persistent metadata."""
    try:
        if value.get('promptFeedback', {}).get('blockReason'):
            raise Stop('QUALITY_FAIL')
        candidates = value.get('candidates', [])
        assert type(candidates) is list and len(candidates) <= 1
        if not candidates:
            return '', False
        c = candidates[0]
        assert c.get('index', 0) == 0
        finish = c.get('finishReason')
        if finish is not None and finish != 'STOP':
            raise Stop('QUALITY_FAIL')
        if final and finish != 'STOP':
            raise Stop('QUALITY_FAIL')
        parts = c.get('content', {}).get('parts', [])
        assert type(parts) is list and len(parts) <= 64
        text = ''
        for part in parts:
            assert type(part) is dict and set(part) <= {'text', 'thought', 'thoughtSignature'}
            assert type(part.get('text', '')) is str
            if not part.get('thought', False):
                text += part.get('text', '')
        assert len(text) <= 2048
        return text, finish == 'STOP'
    except Stop:
        raise
    except Exception:
        raise Stop('QUALITY_FAIL') from None


class SSE:
    """Gemini SSE has native JSON events and STOP, not OpenAI [DONE]."""
    def __init__(self):
        self.buffer, self.lines = bytearray(), []
        self.text, self.model, self.counts = '', None, None
        self.done, self.events, self.final_usage = False, 0, False

    def feed(self, chunk):
        self.buffer.extend(chunk)
        if len(self.buffer) > 65536:
            raise Stop('STREAM_INVALID')
        while b'\n' in self.buffer:
            line, _, rest = self.buffer.partition(b'\n')
            self.buffer[:] = rest
            line = bytes(line).rstrip(b'\r')
            if line:
                self.lines.append(line)
                if sum(map(len, self.lines)) > 65536:
                    raise Stop('STREAM_INVALID')
            else:
                self.event()

    def event(self):
        try:
            data = b'\n'.join(line[5:].lstrip(b' ') for line in self.lines if line.startswith(b'data:'))
            self.lines.clear()
            if not data:
                return
            self.events += 1
            if self.events > 1024:
                raise Stop('STREAM_INVALID')
            value = json.loads(data.decode('utf-8'))
            current = model_id(value['modelVersion'])
            if self.model is not None and self.model != current:
                raise Stop('MODEL_MISMATCH')
            self.model = current
            text, done = candidate(value)
            if self.done and text:
                raise Stop('STREAM_INVALID')
            self.text += text
            if len(self.text) > 2048:
                raise Stop('STREAM_INVALID')
            self.done = self.done or done
            if 'usageMetadata' in value:
                u = value['usageMetadata']
                # Early native events can omit final output/total usage. Keep
                # only a complete final cumulative snapshot; never sum chunks.
                if all(k in u for k in ('promptTokenCount', 'candidatesTokenCount', 'totalTokenCount')):
                    self.counts = usage(value)
                    self.final_usage = self.done
        except Stop:
            raise
        except Exception:
            raise Stop('STREAM_INVALID') from None

    def finish(self):
        if self.buffer or self.lines or not self.done or not self.final_usage or self.counts is None or self.model is None:
            raise Stop('STREAM_INVALID')
