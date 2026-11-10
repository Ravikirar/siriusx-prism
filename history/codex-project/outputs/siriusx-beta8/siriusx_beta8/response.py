"""Closed Mercury response normalization; only assistant text leaves this module."""
import math
from dataclasses import dataclass
from typing import NoReturn

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.adapter import MODEL

TOP_FIELDS = frozenset({'id', 'object', 'created', 'model', 'choices', 'usage',
    'system_fingerprint', 'service_tier'})
PATHS = frozenset({'$', 'model', 'choices', 'choices[0]', 'choices[0].index',
    'choices[0].message', 'choices[0].message.role', 'choices[0].message.content',
    'choices[0].message.tool_calls', 'choices[0].message.function_call',
    'choices[0].message.refusal', 'choices[0].finish_reason', 'usage',
    'usage.prompt_tokens', 'usage.completion_tokens', 'usage.total_tokens',
    'usage.cached_input_tokens', 'usage.prompt_tokens_details',
    'usage.prompt_tokens_details.cached_tokens', 'usage.reasoning_tokens',
    'usage.completion_tokens_details',
    'usage.completion_tokens_details.reasoning_tokens'})
TYPES = frozenset({'missing', 'null', 'object', 'array', 'string', 'integer',
    'number', 'boolean', 'invalid_json'})
EXPECTS = frozenset({'object', 'array[1]', 'string', 'nonempty_string',
    'assistant', 'stop', 'zero', 'integer_0_to_10000000', 'null_or_array_empty',
    'null', 'consistent_total', 'consistent_count', 'bounded_structure',
    'valid_json'})


def kind(value):
    if value is None:
        return 'null'
    if type(value) is dict:
        return 'object'
    if type(value) is list:
        return 'array'
    if type(value) is str:
        return 'string'
    if type(value) is bool:
        return 'boolean'
    if type(value) is int:
        return 'integer'
    return 'number'


@dataclass(frozen=True)
class Diagnostic:
    validation_code: str
    path: str
    expected_type: str
    observed_type: str
    top_level_fields: tuple[str, ...]
    other_top_level_field_count: int
    required_fields_present: dict[str, bool]

    def as_record(self):
        return {'validation_code': self.validation_code, 'path': self.path,
            'expected_type': self.expected_type, 'observed_type': self.observed_type,
            'top_level_fields': list(self.top_level_fields),
            'other_top_level_field_count': self.other_top_level_field_count,
            'required_fields_present': self.required_fields_present.copy()}


class ResponseValidationError(BetaError):
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(Code.UPSTREAM, 502)


def _fail(root, path, expected, observed, code='RESPONSE_SCHEMA_MISMATCH') -> NoReturn:
    if path not in PATHS or expected not in EXPECTS or observed not in TYPES:
        raise ValueError('BETA8_INTERNAL_VALIDATION_ERROR')
    fields = tuple(sorted(key for key in root if key in TOP_FIELDS)) if type(root) is dict else ()
    extras = len(root) - len(fields) if type(root) is dict else 0
    present = {key: key in root for key in ('model', 'choices')} if type(root) is dict else {
        'model': False, 'choices': False}
    raise ResponseValidationError(Diagnostic(code, path, expected, observed,
        fields, extras, present))


def invalid_json() -> NoReturn:
    _fail(None, '$', 'valid_json', 'invalid_json')


def _bounded(root, value, depth=0, remaining=None):
    # Unknown provider fields may be ignored, but cannot bypass a structure bound.
    if remaining is None:
        remaining = [4096]
    remaining[0] -= 1
    if depth > 16 or remaining[0] < 0:
        _fail(root, '$', 'bounded_structure', kind(value))
    if type(value) is dict:
        for item in value.values():
            _bounded(root, item, depth + 1, remaining)
    elif type(value) is list:
        for item in value:
            _bounded(root, item, depth + 1, remaining)
    elif type(value) is float and not math.isfinite(value):
        _fail(root, '$', 'bounded_structure', 'number')


def _count(root, value, path):
    if type(value) is not int or not 0 <= value <= 10_000_000:
        _fail(root, path, 'integer_0_to_10000000', kind(value) if value is not _MISSING else 'missing')
    return value


_MISSING = object()


def normalize(value):
    """Port staging's safe content/usage extraction into one owner-only normalizer.

    Historical staging accepted tool-call outputs. Owner ingress still forbids
    tools and structured output, so unsolicited tool calls fail closed here.
    """
    if type(value) is not dict:
        _fail(value, '$', 'object', kind(value))
    _bounded(value, value)
    model = value.get('model', _MISSING)
    if model != MODEL or type(model) is not str:
        _fail(value, 'model', 'string', 'missing' if model is _MISSING else kind(model))
    choices = value.get('choices', _MISSING)
    if type(choices) is not list or len(choices) != 1:
        _fail(value, 'choices', 'array[1]', 'missing' if choices is _MISSING else kind(choices))
    choice = choices[0]
    if type(choice) is not dict:
        _fail(value, 'choices[0]', 'object', kind(choice))
    if 'index' in choice and (type(choice['index']) is not int or choice['index'] != 0):
        _fail(value, 'choices[0].index', 'zero', kind(choice['index']))
    message = choice.get('message', _MISSING)
    if type(message) is not dict:
        _fail(value, 'choices[0].message', 'object',
            'missing' if message is _MISSING else kind(message))
    role = message.get('role', _MISSING)
    if role != 'assistant' or type(role) is not str:
        _fail(value, 'choices[0].message.role', 'assistant',
            'missing' if role is _MISSING else kind(role))
    tools = message.get('tool_calls')
    if tools is not None and (type(tools) is not list or tools):
        _fail(value, 'choices[0].message.tool_calls', 'null_or_array_empty', kind(tools),
              'UNSUPPORTED_TOOL_CALL')
    if message.get('function_call') is not None:
        _fail(value, 'choices[0].message.function_call', 'null',
              kind(message['function_call']), 'UNSUPPORTED_TOOL_CALL')
    if message.get('refusal') is not None:
        _fail(value, 'choices[0].message.refusal', 'null', kind(message['refusal']))
    content = message.get('content', _MISSING)
    if type(content) is not str or not content:
        _fail(value, 'choices[0].message.content', 'nonempty_string',
            'missing' if content is _MISSING else kind(content))
    finish = choice.get('finish_reason', _MISSING)
    if finish != 'stop' or type(finish) is not str:
        _fail(value, 'choices[0].finish_reason', 'stop',
            'missing' if finish is _MISSING else kind(finish))
    usage = value.get('usage')
    if usage is None:
        return content, None, MODEL
    if type(usage) is not dict:
        _fail(value, 'usage', 'object', kind(usage))
    canonical = {}
    for name in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        canonical[name] = _count(value, usage.get(name, _MISSING), 'usage.' + name)
    if canonical['prompt_tokens'] + canonical['completion_tokens'] != canonical['total_tokens']:
        _fail(value, 'usage.total_tokens', 'consistent_total', 'integer')
    for flat, details, nested, limit in (
            ('cached_input_tokens', 'prompt_tokens_details', 'cached_tokens', canonical['prompt_tokens']),
            ('reasoning_tokens', 'completion_tokens_details', 'reasoning_tokens', canonical['completion_tokens'])):
        flat_value = usage.get(flat, _MISSING)
        detail = usage.get(details, _MISSING)
        nested_value = _MISSING
        if detail is not _MISSING and detail is not None:
            if type(detail) is not dict:
                _fail(value, 'usage.' + details, 'object', kind(detail))
            nested_value = detail.get(nested, _MISSING)
        if flat_value is not _MISSING and flat_value is not None:
            flat_value = _count(value, flat_value, 'usage.' + flat)
        else:
            flat_value = _MISSING
        if nested_value is not _MISSING and nested_value is not None:
            nested_value = _count(value, nested_value, 'usage.' + details + '.' + nested)
        else:
            nested_value = _MISSING
        if flat_value is not _MISSING and nested_value is not _MISSING and flat_value != nested_value:
            _fail(value, 'usage.' + details + '.' + nested, 'consistent_count', 'integer')
        final = nested_value if nested_value is not _MISSING else flat_value
        if final is not _MISSING:
            if final > limit:
                _fail(value, 'usage.' + details + '.' + nested, 'consistent_count', 'integer')
            canonical[details] = {nested: final}
    return content, canonical, MODEL
