"""Ephemeral deterministic checks with optional trusted semantic evaluation.

No cosine score establishes quality. Passing these checks alone cannot establish
semantic equivalence for changed text. Results contain only fixed metadata.
"""
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
import json
import math
import re
from time import perf_counter
from typing import Protocol, runtime_checkable

from .plugins.execution import invoke_method
from .plugins.registration import CallbackKind
from .contracts import Contract
from .enums import QualityStatus
from .provenance import ProvenanceFact, provenance_preserved


class CheckCode(StrEnum):
    NEGATION = "NEGATION"
    CONSTRAINT = "CONSTRAINT"
    NUMERICAL = "NUMERICAL"
    TEMPLATE_VARIABLE = "TEMPLATE_VARIABLE"
    CODE = "CODE"
    STRUCTURE = "STRUCTURE"
    PROTECTED_ANCHOR = "PROTECTED_ANCHOR"
    PROVENANCE = "PROVENANCE"
    SEMANTIC = "SEMANTIC"
    EVALUATOR_ERROR = "EVALUATOR_ERROR"


class SemanticSummary(StrEnum):
    NOT_RUN = "NOT_RUN"
    IDENTICAL = "IDENTICAL"
    VERIFIED = "VERIFIED"
    MISMATCH = "MISMATCH"
    INCONCLUSIVE = "INCONCLUSIVE"
    EVALUATOR_ERROR = "EVALUATOR_ERROR"


@dataclass(frozen=True, slots=True, kw_only=True)
class SemanticCheck(Contract):
    status: QualityStatus
    confidence: float | None
    summary: SemanticSummary

    def __post_init__(self):
        Contract.__post_init__(self)
        compatible = {
            QualityStatus.PASS: {SemanticSummary.VERIFIED, SemanticSummary.IDENTICAL},
            QualityStatus.FAIL: {SemanticSummary.MISMATCH},
            QualityStatus.WARN: {SemanticSummary.INCONCLUSIVE},
            QualityStatus.UNKNOWN: {SemanticSummary.NOT_RUN, SemanticSummary.INCONCLUSIVE, SemanticSummary.EVALUATOR_ERROR},
        }
        if self.summary not in compatible[self.status] or self.status is QualityStatus.PASS and self.confidence is None:
            raise ValueError("Invalid semantic evaluation metadata")


@dataclass(frozen=True, slots=True, kw_only=True)
class EvaluationResult(Contract):
    status: QualityStatus
    confidence: float | None
    failed_checks: tuple[CheckCode, ...]
    protected_anchor_integrity: QualityStatus
    constraint_integrity: QualityStatus
    numerical_integrity: QualityStatus
    structured_output_integrity: QualityStatus
    provenance_integrity: QualityStatus
    semantic_check: SemanticCheck
    evaluator_latency_ms: float

    def __post_init__(self):
        Contract.__post_init__(self)
        integrities = (self.protected_anchor_integrity, self.constraint_integrity, self.numerical_integrity,
            self.structured_output_integrity, self.provenance_integrity)
        if self.status is QualityStatus.PASS and (self.confidence is None or self.failed_checks or
                any(v is not QualityStatus.PASS for v in integrities) or self.semantic_check.status is not QualityStatus.PASS):
            raise ValueError("Passing evaluation requires all checks")
        if self.status is QualityStatus.PASS and self.confidence > self.semantic_check.confidence:
            raise ValueError("Confidence cannot exceed semantic confidence")
        if self.status is QualityStatus.FAIL and not self.failed_checks:
            raise ValueError("Failed evaluation requires check codes")
        if any(v is QualityStatus.FAIL for v in integrities) and self.status is not QualityStatus.FAIL:
            raise ValueError("Integrity failure cannot be overridden")
        if len(set(self.failed_checks)) != len(self.failed_checks):
            raise ValueError("Unique evaluation checks required")
        if self.semantic_check.status is QualityStatus.FAIL and (self.status is not QualityStatus.FAIL or CheckCode.SEMANTIC not in self.failed_checks):
            raise ValueError("Semantic failure cannot be overridden")
        if CheckCode.EVALUATOR_ERROR in self.failed_checks and self.status is not QualityStatus.UNKNOWN:
            raise ValueError("Evaluator error requires unknown quality")


@runtime_checkable
class SemanticEvaluator(Protocol):
    """Trusted synchronous plugin; must not retain, log, or transmit input content."""
    def evaluate(self, original: str, optimized: str) -> SemanticCheck: ...


NEGATION = re.compile(r"\b(?:not|never|without|exclude|except|only)\b|\b\w+n['’]t\b", re.I)
MODAL = re.compile(r"\b(?:must|may|shall|should|required|include|exclude|always)\b", re.I)
VARIABLE = re.compile(r"\{\{[^{}\n]+\}\}|\$\{[^{}\n]+\}|\{[A-Za-z_]\w*(?:[.!:\[][^{}\n]*)?\}|\$[A-Za-z_]\w*")
# Preserve complete alphanumeric numeric tokens: versions, dates, IDs and units.
NUMERIC = re.compile(r"(?<!\w)(?:[$€£₹][ \t]*)?[+-]?(?:\.\d+|(?=[\w./:%-]*\d)\w+(?:[./:%-]\w+)*%?)(?:[ \t]*(?:°[CF]|percent|percentage|kg|g|mg|km|cm|mm|m|ml|l|ms|bytes?|KB|MB|GB|seconds?|minutes?|hours?|USD|EUR|INR|GBP)\b)?(?!\w)", re.UNICODE | re.I)
NAMED_DATE = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d+(?:,?\s+\d{4})?\b", re.I)
CODE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$", re.M | re.S)


def _tokens(pattern, text):
    return Counter(match.group().casefold() for match in pattern.finditer(text))


def _clauses(text):
    # Conservative scope guard: retain complete sentences/lines with constraints.
    return Counter(part.strip() for part in re.split(r"(?<=[.!?])\s+|\n", text)
        if NEGATION.search(part) or MODAL.search(part))


def _json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Invalid structured representation")
            result[key] = value
        return result
    def constant(value):
        raise ValueError("Invalid structured representation")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def _shape(value):
    if type(value) is dict:
        return {key: _shape(item) for key, item in value.items()}
    if type(value) is list:
        return [_shape(item) for item in value]
    return type(value).__name__


def _validate_schema(schema, depth=0):
    """Validate the complete supported schema, including optional branches."""
    allowed = {"type", "properties", "required", "additionalProperties", "items", "enum", "const", "minimum", "maximum", "minItems", "maxItems", "minLength", "maxLength"}
    if depth > 64 or type(schema) is not dict or schema.keys() - allowed:
        raise ValueError("Unsupported schema configuration")
    if "type" in schema and (type(schema["type"]) is not str or schema["type"] not in {"object", "array", "string", "number", "integer", "boolean", "null"}):
        raise ValueError("Invalid schema configuration")
    if "properties" in schema:
        if type(schema["properties"]) is not dict or any(type(key) is not str for key in schema["properties"]):
            raise ValueError("Invalid schema configuration")
        for child in schema["properties"].values():
            _validate_schema(child, depth + 1)
    if "required" in schema:
        required = schema["required"]
        if type(required) is not list or any(type(key) is not str for key in required) or len(set(required)) != len(required):
            raise ValueError("Invalid schema configuration")
    if "additionalProperties" in schema:
        additional = schema["additionalProperties"]
        if type(additional) is dict:
            _validate_schema(additional, depth + 1)
        elif type(additional) is not bool:
            raise ValueError("Invalid schema configuration")
    if "items" in schema:
        _validate_schema(schema["items"], depth + 1)
    if "enum" in schema and (type(schema["enum"]) is not list or not schema["enum"]):
        raise ValueError("Invalid schema configuration")
    for key in ("minItems", "maxItems", "minLength", "maxLength"):
        if key in schema and (type(schema[key]) is not int or schema[key] < 0):
            raise ValueError("Invalid schema configuration")
    for key in ("minimum", "maximum"):
        if key in schema and (type(schema[key]) not in (int, float) or not math.isfinite(schema[key])):
            raise ValueError("Invalid schema configuration")


def _schema_valid(value, schema):
    """Deliberately small strict schema subset; unsupported rules fail closed."""
    types = {"object": (dict,), "array": (list,), "string": (str,), "number": (int, float), "integer": (int,), "boolean": (bool,), "null": (type(None),)}
    if "type" in schema:
        if type(value) not in types[schema["type"]]:
            return False
    if "enum" in schema and not any(type(value) is type(v) and value == v for v in schema["enum"]):
        return False
    if "const" in schema and (type(value) is not type(schema["const"]) or value != schema["const"]):
        return False
    if type(value) is dict:
        properties = schema.get("properties", {})
        if any(key not in value for key in schema.get("required", [])):
            return False
        for key, item in value.items():
            if key in properties:
                if not _schema_valid(item, properties[key]):
                    return False
            elif schema.get("additionalProperties") is False:
                return False
            elif type(schema.get("additionalProperties")) is dict and not _schema_valid(item, schema["additionalProperties"]):
                return False
    if type(value) is list:
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", float("inf")):
            return False
        if "items" in schema and not all(_schema_valid(item, schema["items"]) for item in value):
            return False
    if type(value) is str and not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", float("inf")):
        return False
    if type(value) in (int, float) and not schema.get("minimum", -float("inf")) <= value <= schema.get("maximum", float("inf")):
        return False
    return True


def _evaluate(original, optimized, *, protected_anchors, protected_entities, promises_code_integrity,
              require_json_structure, preserve_json_schema, json_schema, original_facts, optimized_facts, semantic_evaluator):
    if type(original) is not str or type(optimized) is not str:
        raise ValueError("Text representations required")
    for values in (protected_anchors, protected_entities):
        if type(values) is not tuple or any(type(v) is not str or not v for v in values):
            raise ValueError("Protected anchors required")
    for flag in (promises_code_integrity, require_json_structure, preserve_json_schema):
        if type(flag) is not bool:
            raise ValueError("Boolean evaluation policy required")
    failed = []
    def check(code, passed):
        if not passed:
            failed.append(code)
    check(CheckCode.NEGATION, _tokens(NEGATION, original) == _tokens(NEGATION, optimized))
    check(CheckCode.CONSTRAINT, _tokens(MODAL, original) == _tokens(MODAL, optimized) and _clauses(original) == _clauses(optimized))
    check(CheckCode.NUMERICAL, all(Counter(m.group() for m in pattern.finditer(original)) == Counter(m.group() for m in pattern.finditer(optimized)) for pattern in (NUMERIC, NAMED_DATE)))
    check(CheckCode.TEMPLATE_VARIABLE, Counter(VARIABLE.findall(original)) == Counter(VARIABLE.findall(optimized)))
    anchor_counts = {value: (original.count(value), optimized.count(value)) for value in set(protected_anchors + protected_entities)}
    check(CheckCode.PROTECTED_ANCHOR, all(before > 0 and before == after for before, after in anchor_counts.values()))
    if promises_code_integrity:
        before = tuple(m.group() for m in CODE.finditer(original))
        after = tuple(m.group() for m in CODE.finditer(optimized))
        # Unclosed fences cannot be evaluated as preserved code.
        check(CheckCode.CODE, before == after and len(re.findall(r"^[ \t]*(?:`{3,}|~{3,})", original, re.M)) == 2 * len(before)
            and len(re.findall(r"^[ \t]*(?:`{3,}|~{3,})", optimized, re.M)) == 2 * len(after))
    if require_json_structure or preserve_json_schema or json_schema is not None:
        valid = False
        try:
            before, after = _json(original), _json(optimized)
            valid = _shape(before) == _shape(after)
            if preserve_json_schema:
                _validate_schema(before)
                _validate_schema(after)
                valid = valid and before == after
            if json_schema is not None:
                _validate_schema(json_schema)
                valid = valid and _schema_valid(before, json_schema) and _schema_valid(after, json_schema)
        except (json.JSONDecodeError, ValueError, TypeError, RecursionError):
            valid = False
        check(CheckCode.STRUCTURE, valid)
    check(CheckCode.PROVENANCE, provenance_preserved(original_facts, optimized_facts) and
        all(f.value in original and f.value in optimized for f in original_facts))
    semantic = SemanticCheck(status=QualityStatus.UNKNOWN, confidence=None, summary=SemanticSummary.NOT_RUN)
    if not failed:
        if original == optimized:
            semantic = SemanticCheck(status=QualityStatus.PASS, confidence=1.0, summary=SemanticSummary.IDENTICAL)
        elif semantic_evaluator is not None:
            semantic = invoke_method(semantic_evaluator, "evaluate", original, optimized, kind=CallbackKind.SEMANTIC_EVALUATOR)
            if type(semantic) is not SemanticCheck:
                raise ValueError("Typed semantic result required")
            semantic.__post_init__()
            if semantic.summary is SemanticSummary.IDENTICAL:
                raise ValueError("Changed text cannot claim identical")
    if semantic.status is QualityStatus.FAIL:
        failed.append(CheckCode.SEMANTIC)
    def integrity(*codes):
        return QualityStatus.FAIL if any(code in failed for code in codes) else QualityStatus.PASS
    return EvaluationResult(status=QualityStatus.FAIL if failed else semantic.status,
        confidence=1.0 if failed else semantic.confidence, failed_checks=tuple(failed),
        protected_anchor_integrity=integrity(CheckCode.PROTECTED_ANCHOR, CheckCode.TEMPLATE_VARIABLE, CheckCode.CODE),
        constraint_integrity=integrity(CheckCode.NEGATION, CheckCode.CONSTRAINT), numerical_integrity=integrity(CheckCode.NUMERICAL),
        structured_output_integrity=integrity(CheckCode.STRUCTURE), provenance_integrity=integrity(CheckCode.PROVENANCE),
        semantic_check=semantic, evaluator_latency_ms=0.0)


def evaluate_representation(original: str, optimized: str, *, protected_anchors: tuple[str, ...] = (),
        protected_entities: tuple[str, ...] = (), promises_code_integrity: bool = False,
        require_json_structure: bool = False, preserve_json_schema: bool = False, json_schema: dict | None = None,
        original_facts: tuple[ProvenanceFact, ...] = (), optimized_facts: tuple[ProvenanceFact, ...] = (),
        semantic_evaluator: SemanticEvaluator | None = None) -> EvaluationResult:
    """Inspect content only during this call; return fixed metadata, never excerpts.

    Any plugin/input failure becomes UNKNOWN/EVALUATOR_ERROR without logging or
    propagating payload-bearing exceptions. Custom evaluators are supervised.
    """
    from dataclasses import replace
    start = perf_counter()
    try:
        result = _evaluate(original, optimized, protected_anchors=protected_anchors, protected_entities=protected_entities,
            promises_code_integrity=promises_code_integrity, require_json_structure=require_json_structure,
            preserve_json_schema=preserve_json_schema, json_schema=json_schema, original_facts=original_facts,
            optimized_facts=optimized_facts, semantic_evaluator=semantic_evaluator)
    except Exception as error:
        from .plugins.execution import raise_if_routing_stop
        raise_if_routing_stop(error)
        result = EvaluationResult(status=QualityStatus.UNKNOWN, confidence=None, failed_checks=(CheckCode.EVALUATOR_ERROR,),
            protected_anchor_integrity=QualityStatus.UNKNOWN, constraint_integrity=QualityStatus.UNKNOWN,
            numerical_integrity=QualityStatus.UNKNOWN, structured_output_integrity=QualityStatus.UNKNOWN,
            provenance_integrity=QualityStatus.UNKNOWN,
            semantic_check=SemanticCheck(status=QualityStatus.UNKNOWN, confidence=None, summary=SemanticSummary.EVALUATOR_ERROR),
            evaluator_latency_ms=0.0)
    return replace(result, evaluator_latency_ms=(perf_counter() - start) * 1000)
