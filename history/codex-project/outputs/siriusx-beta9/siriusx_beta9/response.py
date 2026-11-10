"""Classify an exhausted output budget without returning empty provider text."""
from siriusx_beta8.response import Diagnostic, ResponseValidationError
from siriusx_beta8.response import normalize as beta8_normalize


def normalize(value):
    if type(value) is dict:
        choices = value.get('choices')
        if type(choices) is list and len(choices) == 1 and type(choices[0]) is dict:
            choice = choices[0]
            message = choice.get('message')
            if (choice.get('finish_reason') == 'length' and type(message) is dict
                    and message.get('content') is None):
                fields = tuple(sorted(key for key in value if key in {
                    'id', 'object', 'created', 'model', 'choices', 'usage',
                    'system_fingerprint', 'service_tier'}))
                raise ResponseValidationError(Diagnostic(
                    'OUTPUT_BUDGET_EXHAUSTED', 'choices[0].message.content',
                    'nonempty_string', 'null', fields, len(value) - len(fields),
                    {key: key in value for key in ('model', 'choices')}))
    return beta8_normalize(value)
