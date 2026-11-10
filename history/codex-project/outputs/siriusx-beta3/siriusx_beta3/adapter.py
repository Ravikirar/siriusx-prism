"""Closed, in-memory Chat Completions to Gemini adapter.

Unsupported fields fail closed. The adapter never persists source content.
"""
import json

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7.prism_gemini38_profile import MODEL

ALLOWED = frozenset({'model', 'messages', 'retrieved_documents', 'tools', 'temperature',
                     'max_completion_tokens', 'response_format', 'stream', 'store'})
MESSAGE_FIELDS = frozenset({'role', 'content'})
DOCUMENT_FIELDS = frozenset({'content', 'source', 'protected', 'static', 'required'})
MAX_OWNER_BODY_BYTES = 65536  # New ingress bound; Beta.2's 2 KiB SYN-only bound is unchanged.


def validate(value):
    try:
        if type(value) is not dict or not {'model', 'messages'} <= value.keys() or set(value) - ALLOWED:
            raise ValueError
        if value['model'] != MODEL or type(value['messages']) is not list or not 1 <= len(value['messages']) <= 64:
            raise ValueError
        if any(type(item) is not dict or set(item) != MESSAGE_FIELDS or
               item['role'] not in {'system', 'developer', 'user', 'assistant'} or
               type(item['content']) is not str or len(item['content']) > 65536
               for item in value['messages']):
            raise ValueError
        conversational_turn_seen = False
        for item in value['messages']:
            if item['role'] in {'user', 'assistant'}:
                conversational_turn_seen = True
            elif conversational_turn_seen:
                # Moving a late system/developer instruction would alter the
                # original order, so this adapter refuses that request.
                raise ValueError
        if not any(item['role'] == 'user' for item in value['messages']):
            raise ValueError
        docs = value.get('retrieved_documents', [])
        if type(docs) is not list or len(docs) > 128 or any(
                type(doc) is not dict or not {'content', 'source'} <= doc.keys() or
                set(doc) - DOCUMENT_FIELDS or type(doc['content']) is not str or
                type(doc['source']) is not str or not doc['source'] or
                any(type(doc[flag]) is not bool for flag in ('protected', 'static', 'required') if flag in doc)
                for doc in docs):
            raise ValueError
        if type(value.get('stream', False)) is not bool or type(value.get('store', False)) is not bool or value.get('store', False):
            raise ValueError
        temperature = value.get('temperature', 0)
        if type(temperature) not in (int, float) or not 0 <= temperature <= 2:
            raise ValueError
        output = value.get('max_completion_tokens', 512)
        if type(output) is not int or not 1 <= output <= 512:
            raise ValueError
        tools = value.get('tools', [])
        if type(tools) is not list or len(tools) > 16:
            raise ValueError
        for tool in tools:
            if (type(tool) is not dict or set(tool) != {'type', 'function'} or tool['type'] != 'function'
                    or type(tool['function']) is not dict or
                    not {'name', 'description', 'parameters'} <= tool['function'].keys() or
                    set(tool['function']) - {'name', 'description', 'parameters'} or
                    type(tool['function']['name']) is not str or not tool['function']['name'] or
                    type(tool['function']['description']) is not str or
                    type(tool['function']['parameters']) is not dict):
                raise ValueError
        response_format = value.get('response_format')
        if response_format is not None and (type(response_format) is not dict or
                response_format.get('type') not in {'json_object', 'json_schema'}):
            raise ValueError
        if response_format is not None and response_format['type'] == 'json_schema' and (
                set(response_format) != {'type', 'json_schema'} or
                type(response_format['json_schema']) is not dict or
                type(response_format['json_schema'].get('schema')) is not dict):
            raise ValueError
        if response_format is not None and response_format['type'] == 'json_object' and set(response_format) != {'type'}:
            raise ValueError
        # Enforce a bound after parsing as well as at ingress. No NaN, recursion
        # overflow, arbitrary Python objects, or provider-specific cache refs.
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > MAX_OWNER_BODY_BYTES:
            raise ValueError
        return value
    except Exception:  # noqa: BLE001 - fixed error cannot include content
        raise BetaError(Code.INVALID_REQUEST, 400) from None


def native(request):
    """Deterministic mapping; NO_OP passes this exact result to provider."""
    validate(request)
    messages = request['messages']
    system = [m['content'] for m in messages if m['role'] in {'system', 'developer'}]
    contents = []
    for message in messages:
        if message['role'] in {'system', 'developer'}:
            continue
        text = message['content']
        if message['role'] == 'user' and message is next((m for m in reversed(messages) if m['role'] == 'user'), None):
            docs = request.get('retrieved_documents', [])
            if docs:
                text += '\n\nRetrieved evidence:\n' + '\n'.join(
                    f"Source {doc['source']}: {doc['content']}" for doc in docs)
        contents.append({'role': 'model' if message['role'] == 'assistant' else 'user', 'parts': [{'text': text}]})
    if not contents:
        raise BetaError(Code.INVALID_REQUEST, 400)
    generation = {'temperature': request.get('temperature', 0), 'candidateCount': 1,
                  'maxOutputTokens': request.get('max_completion_tokens', 512),
                  'thinkingConfig': {'thinkingLevel': 'low'}}
    schema = request.get('response_format')
    if schema is not None:
        generation['responseMimeType'] = 'application/json'
        if schema['type'] == 'json_schema':
            generation['responseJsonSchema'] = schema['json_schema']['schema']
    result = {'contents': contents, 'generationConfig': generation, 'store': False}
    if system:
        result['systemInstruction'] = {'parts': [{'text': '\n'.join(system)}]}
    if request.get('tools'):
        result['tools'] = [{'functionDeclarations': [tool['function'] for tool in request['tools']]}]
        # Existing owner policy never initiates tool calls during this gateway
        # stage. Schemas remain intact for model input and integrity checks.
        result['toolConfig'] = {'functionCallingConfig': {'mode': 'NONE'}}
    return result
