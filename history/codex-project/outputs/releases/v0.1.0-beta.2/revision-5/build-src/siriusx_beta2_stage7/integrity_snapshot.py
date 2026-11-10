"""Request-local exact-identity proof. Never exported, persisted or telemetry.

This Beta.2 candidate does not replace any frozen RC1 function. Different
representations always use the unchanged evaluator, including supervised
semantic callbacks. Reflexivity eliminates redundant extraction only after
exact string equality, while all non-reflexive validity checks still run.
"""
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from time import perf_counter

from siriusx_beta2 import fixtures as f
from siriusx_optimizer import evaluation as old
from siriusx_optimizer.enums import QualityStatus, Strategy
from siriusx_optimizer.provenance import provenance_preserved
from siriusx_optimizer.strategies.base import protected_chunk, verify_transform
from siriusx_optimizer.tool_integrity import validate_tool_chains


def semantic_metadata(result):
    """Only fixed output metadata; ignore observational evaluator latency."""
    return replace(result, evaluator_latency_ms=0.0)


@dataclass(frozen=True, slots=True)
class TextIntegritySnapshot:
    text: str = field(repr=False)
    identical_result: old.EvaluationResult

    def __reduce_ex__(self, protocol):
        raise TypeError('EPHEMERAL_INTEGRITY_NOT_SERIALIZABLE')


def _identity_result(text, *, protected_anchors=(), protected_entities=(),
        promises_code_integrity=False, require_json_structure=False,
        preserve_json_schema=False, json_schema=None, original_facts=(), optimized_facts=(),
        semantic_evaluator=None):
    # Keep validation/order/exception behavior equivalent to frozen _evaluate.
    if type(text) is not str:
        raise ValueError('INVALID_INTEGRITY_INPUT')
    for values in (protected_anchors, protected_entities):
        if type(values) is not tuple or any(type(v) is not str or not v for v in values):
            raise ValueError('INVALID_INTEGRITY_INPUT')
    for flag in (promises_code_integrity, require_json_structure, preserve_json_schema):
        if type(flag) is not bool:
            raise ValueError('INVALID_INTEGRITY_INPUT')
    failed = []
    # Exact identity proves equal NEGATION, CONSTRAINT, NUMERICAL and VARIABLE
    # Counters, including multiplicity, units, signs, comparators and Unicode.
    # Equality does NOT prove anchor presence, valid fences/schema/provenance.
    if any(text.count(value) == 0 for value in set(protected_anchors + protected_entities)):
        failed.append(old.CheckCode.PROTECTED_ANCHOR)
    if promises_code_integrity:
        blocks = tuple(match.group() for match in old.CODE.finditer(text))
        fences = len(re.findall(r'^[ \t]*(?:`{3,}|~{3,})', text, re.MULTILINE))
        if fences != 2 * len(blocks):
            failed.append(old.CheckCode.CODE)
    if require_json_structure or preserve_json_schema or json_schema is not None:
        valid = False
        try:
            value = old._json(text)
            # The same successfully parsed value has the same recursive shape.
            # Traverse shape once anyway to preserve recursion failure behavior.
            old._shape(value)
            valid = True
            if preserve_json_schema:
                old._validate_schema(value)
            if json_schema is not None:
                old._validate_schema(json_schema)
                valid = old._schema_valid(value, json_schema)
        except (json.JSONDecodeError, ValueError, TypeError, RecursionError):
            valid = False
        if not valid:
            failed.append(old.CheckCode.STRUCTURE)
    if not (provenance_preserved(original_facts, optimized_facts) and
            all(fact.value in text for fact in original_facts)):
        failed.append(old.CheckCode.PROVENANCE)
    semantic = old.SemanticCheck(status=QualityStatus.UNKNOWN, confidence=None, summary=old.SemanticSummary.NOT_RUN)
    if not failed:
        semantic = old.SemanticCheck(status=QualityStatus.PASS, confidence=1.0, summary=old.SemanticSummary.IDENTICAL)
    def integrity(*codes):
        return QualityStatus.FAIL if any(code in failed for code in codes) else QualityStatus.PASS
    return old.EvaluationResult(status=QualityStatus.FAIL if failed else semantic.status,
        confidence=1.0 if failed else semantic.confidence, failed_checks=tuple(failed),
        protected_anchor_integrity=integrity(old.CheckCode.PROTECTED_ANCHOR, old.CheckCode.TEMPLATE_VARIABLE, old.CheckCode.CODE),
        constraint_integrity=QualityStatus.PASS, numerical_integrity=QualityStatus.PASS,
        structured_output_integrity=integrity(old.CheckCode.STRUCTURE),
        provenance_integrity=integrity(old.CheckCode.PROVENANCE), semantic_check=semantic, evaluator_latency_ms=0.0)


def evaluate_representation(original, optimized, **options):
    """Same public result semantics; unknown/changed inputs use frozen behavior."""
    start = perf_counter()
    if type(original) is not str or type(optimized) is not str or original != optimized:
        return old.evaluate_representation(original, optimized, **options)
    try:
        snapshot = TextIntegritySnapshot(original, _identity_result(original, **options))
        return replace(snapshot.identical_result, evaluator_latency_ms=(perf_counter()-start)*1000)
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        # No exception/log/content export; frozen routing stops remain intact.
        return old.evaluate_representation(original, optimized, **options)


@dataclass(frozen=True, slots=True)
class TransformDelta:
    removed_unit_ids: tuple[int, ...]
    retained_unit_ids: tuple[int, ...]
    ordering: tuple[int, ...]
    removed_byte_count: int
    protected_unit_flags: tuple[bool, ...]
    # Never substitute a local count for the authoritative provider recount.
    authoritative_token_count: int | None = None


@dataclass(frozen=True, slots=True)
class IntegritySnapshot:
    """Immutable derived state bound to the exact original, active-call only.

    Protected fixed fields are extracted once. Every evidence unit is retained
    as exact ephemeral bytes: the delta proves *all* numeric/constraint/source
    values in retained unique evidence unchanged, without rescanning its text.
    There is no global cache, digest/fingerprint, output/export or persistence.
    """
    original_binding: bytes = field(repr=False)
    fixed_fields_binding: str = field(repr=False)
    unit_bytes: tuple[bytes, ...] = field(repr=False)
    unique_unit_values: tuple[str, ...] = field(repr=False)
    protected_unit_flags: tuple[bool, ...]
    numeric_values: tuple[tuple[str, int], ...] = field(repr=False)
    dates: tuple[tuple[str, int], ...] = field(repr=False)
    negation_markers: tuple[tuple[str, int], ...] = field(repr=False)
    hard_constraints: tuple[tuple[str, int], ...] = field(repr=False)
    template_variables: tuple[tuple[str, int], ...] = field(repr=False)
    message_roles: tuple[str, ...]
    tool_call_ids: tuple[str, ...] = field(repr=False)
    tool_result_ids: tuple[str, ...] = field(repr=False)
    provenance_anchors: tuple[str, ...] = field(repr=False)
    tool_valid: bool
    context_binding: tuple = field(repr=False)
    text_snapshot: TextIntegritySnapshot = field(repr=False)
    preparation_latency_ms: float

    def __reduce_ex__(self, protocol):
        raise TypeError('EPHEMERAL_INTEGRITY_NOT_SERIALIZABLE')


def _fixed(request):
    return json.dumps({key:value for key,value in request.items() if key != 'retrieved_documents'},
                      ensure_ascii=False, sort_keys=True)


def prepare_integrity_snapshot(original, ctx):
    started = perf_counter()
    # Plain-data validation/detachment is still performed by the frozen core.
    before = f.distinct(original)
    fixed = _fixed(original)
    keys = tuple(f.p.encode(doc) for doc in original['retrieved_documents'])
    text = json.dumps(before, ensure_ascii=False, sort_keys=True)
    result = _identity_result(text, require_json_structure=True,
        protected_anchors=(json.dumps(f.SYSTEM, ensure_ascii=False)[1:-1], 'Atlas', 'नमस्ते🌍'),
        promises_code_integrity=True)
    messages = original.get('few_shot_examples', []) + original['messages']
    return IntegritySnapshot(original_binding=f.p.encode(original), fixed_fields_binding=fixed,
        unit_bytes=keys,
        unique_unit_values=tuple(json.dumps(doc,ensure_ascii=False,sort_keys=True) for doc in before['retrieved_documents']),
        protected_unit_flags=tuple(protected_chunk(doc,i,ctx.chunk_permissions) for i,doc in enumerate(original['retrieved_documents'])),
        numeric_values=tuple(sorted(Counter(match.group() for match in old.NUMERIC.finditer(fixed)).items())),
        dates=tuple(sorted(Counter(match.group() for match in old.NAMED_DATE.finditer(fixed)).items())),
        negation_markers=tuple(sorted(old._tokens(old.NEGATION,fixed).items())),
        hard_constraints=tuple(sorted(old._clauses(fixed).items())),
        template_variables=tuple(sorted(Counter(old.VARIABLE.findall(fixed)).items())),
        message_roles=tuple(message['role'] for message in messages),
        tool_call_ids=tuple(call['id'] for message in messages for call in message.get('tool_calls',[])),
        tool_result_ids=tuple(message['tool_call_id'] for message in messages if message['role']=='tool'),
        provenance_anchors=tuple(doc.get('source','') for doc in before['retrieved_documents']),
        tool_valid=validate_tool_chains(original,ctx.tool_protocol).valid,
        context_binding=(ctx.tool_protocol,ctx.chunk_permissions),
        text_snapshot=TextIntegritySnapshot(text,result),preparation_latency_ms=(perf_counter()-started)*1000)


def prove_delta(snapshot, original, optimized):
    if type(snapshot) is not IntegritySnapshot or snapshot.original_binding != f.p.encode(original):
        return None
    if _fixed(optimized) != snapshot.fixed_fields_binding:
        return None
    # Indexed multiset matching is O(n); preserve exact bytes and unique order.
    from collections import defaultdict, deque
    available: defaultdict[bytes, deque[int]] = defaultdict(deque)
    for index,key in enumerate(snapshot.unit_bytes):
        available[key].append(index)
    retained, unique, seen = [], [], set()
    for doc in optimized['retrieved_documents']:
        key = f.p.encode(doc)
        if not available[key]:
            return None
        retained.append(available[key].popleft())
        if key not in seen:
            seen.add(key)
            unique.append(json.dumps(doc,ensure_ascii=False,sort_keys=True))
    if tuple(unique) != snapshot.unique_unit_values:
        return None
    kept = set(retained)
    removed = tuple(i for i in range(len(snapshot.unit_bytes)) if i not in kept)
    return TransformDelta(removed_unit_ids=removed,retained_unit_ids=tuple(retained),ordering=tuple(retained),
        removed_byte_count=sum(len(snapshot.unit_bytes[i]) for i in removed),
        protected_unit_flags=snapshot.protected_unit_flags)


def checked_integrity(original, optimized, ctx, *, snapshot=None):
    """Return ephemeral delta with the result; avoid a second proof traversal."""
    started = perf_counter()
    prepared_before_entry = snapshot is not None
    # This independent frozen surface/prefix/protected multiplicity check stays.
    verify_transform(original,optimized,ctx,Strategy.DEDUPLICATE)
    try:
        snapshot = snapshot if snapshot is not None else prepare_integrity_snapshot(original,ctx)
        if snapshot.context_binding != (ctx.tool_protocol,ctx.chunk_permissions):
            return f.integrity(original,optimized,ctx), None
        delta = prove_delta(snapshot,original,optimized)
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        # Unusual/malformed structures take the unmodified reference path.
        return f.integrity(original,optimized,ctx), None
    if delta is None:
        return f.integrity(original,optimized,ctx), None
    if not snapshot.tool_valid:
        raise f.p.Stop('QUALITY_FAIL')
    result = snapshot.text_snapshot.identical_result
    if result.status is not QualityStatus.PASS:
        raise f.p.Stop('QUALITY_FAIL')
    return replace(result,evaluator_latency_ms=(perf_counter()-started)*1000+
                   (snapshot.preparation_latency_ms if prepared_before_entry else 0)), delta


def integrity(original,optimized,ctx,*,snapshot=None):
    """Exact Beta.2 result semantics, accelerated only with exact evidence."""
    return checked_integrity(original,optimized,ctx,snapshot=snapshot)[0]
