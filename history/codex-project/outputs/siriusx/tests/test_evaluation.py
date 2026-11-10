"""Content corruption is never authorized by semantic confidence alone."""
from dataclasses import FrozenInstanceError, replace
import logging
import pytest

from siriusx_optimizer import (CheckCode, EvaluationResult, QualityStatus, SemanticCheck,
    SemanticSummary, evaluate_representation)


from callback_fixtures import PassingEvaluator, ConfiguredSemanticEvaluator


@pytest.mark.parametrize("before,after,code,kwargs", [
    ("Budget is 50.", "Budget is 500.", CheckCode.NUMERICAL, {}),
    ("include records", "exclude records", CheckCode.CONSTRAINT, {}),
    ("You must comply.", "You may comply.", CheckCode.CONSTRAINT, {}),
    ("Answer {{protected_secret}}.", "Answer briefly.", CheckCode.TEMPLATE_VARIABLE, {}),
    ("Value ${amount}", "Value ${total}", CheckCode.TEMPLATE_VARIABLE, {}),
    ("User {user_id}", "User", CheckCode.TEMPLATE_VARIABLE, {}),
    ("Hello $customer", "Hello", CheckCode.TEMPLATE_VARIABLE, {}),
    ("```python\nx = 1\n```", "```python\ny = 1\n```", CheckCode.CODE, {"promises_code_integrity": True}),
    ("~~~js\nx()\n~~~", "~~~js\ny()\n~~~", CheckCode.CODE, {"promises_code_integrity": True}),
    ("```python\nx()", "```python\nx()", CheckCode.CODE, {"promises_code_integrity": True}),
    ('{"name":"Ada"}', '{"name":', CheckCode.STRUCTURE, {"require_json_structure": True}),
    ('{"name":"Ada"}', '{}', CheckCode.STRUCTURE, {"require_json_structure": True}),
    ('{"type":"object","required":["name"]}', '{"type":"object"}', CheckCode.STRUCTURE, {"preserve_json_schema": True}),
    ("Contact Acme Corporation.", "Contact the company.", CheckCode.PROTECTED_ANCHOR, {"protected_entities": ("Acme Corporation",)}),
    ("Keep PRIVATE_ANCHOR.", "Keep anchor.", CheckCode.PROTECTED_ANCHOR, {"protected_anchors": ("PRIVATE_ANCHOR",)}),
])
def test_corruption_fails_even_with_approving_plugin(before, after, code, kwargs):
    result = evaluate_representation(before, after, semantic_evaluator=PassingEvaluator(), **kwargs)
    assert result.status is QualityStatus.FAIL
    assert code in result.failed_checks
    assert result.semantic_check.summary is SemanticSummary.NOT_RUN
    assert result.evaluator_latency_ms >= 0


@pytest.mark.parametrize("cue", ["not", "never", "must not", "without", "exclude", "except", "only", "don't", "can’t"])
def test_negation_preservation(cue):
    result = evaluate_representation(f"Proceed {cue} consent.", "Proceed with consent.")
    assert result.status is QualityStatus.FAIL
    assert CheckCode.NEGATION in result.failed_checks


def test_constraint_scope_cannot_swap_despite_same_cue_counts():
    result = evaluate_representation("Do not allow A. Allow B.", "Allow A. Do not allow B.")
    assert CheckCode.CONSTRAINT in result.failed_checks


@pytest.mark.parametrize("before,after", [
    ("50%", "5%"), ("2026-09-26", "2026-09-27"), ("v1.2.3", "v1.2.4"),
    ("ID-A19", "ID-A91"), ("50 kg", "50 g"), ("50 percent", "50"),
    ("$50", "€50"), (".5", "5"), ("-50", "50"), ("May 5", "June 5"),
    ("५० रुपये", "५०० रुपये"), ("50 and 50", "50"), ("50°C", "50°F"),
    ("ID-A19", "ORDER-A19"),
])
def test_numeric_preservation(before, after):
    result = evaluate_representation(before, after)
    assert CheckCode.NUMERICAL in result.failed_checks


def test_identical_representation_passes_without_semantic_plugin():
    text = "Must not change 50 kg. {{customer}}\n```py\nx = 1\n```"
    result = evaluate_representation(text, text, promises_code_integrity=True)
    assert result.status is QualityStatus.PASS and result.confidence == 1
    assert result.failed_checks == ()
    assert result.semantic_check.summary is SemanticSummary.IDENTICAL
    assert EvaluationResult.from_json(result.to_json()) == result
    with pytest.raises(FrozenInstanceError):
        result.status = QualityStatus.FAIL


def test_changed_text_requires_semantics_not_just_integrity():
    result = evaluate_representation("The sky is blue.", "The sky is green.")
    assert result.status is QualityStatus.UNKNOWN and result.confidence is None
    assert result.numerical_integrity is QualityStatus.PASS
    result = evaluate_representation("Hello there.", "Hello.", semantic_evaluator=PassingEvaluator())
    assert result.status is QualityStatus.PASS and result.confidence == 0.99


@pytest.mark.parametrize("status,summary", [(QualityStatus.FAIL, SemanticSummary.MISMATCH),
    (QualityStatus.WARN, SemanticSummary.INCONCLUSIVE), (QualityStatus.UNKNOWN, SemanticSummary.INCONCLUSIVE)])
def test_pluggable_semantics_status(status, summary):
    result = evaluate_representation("Hello there.", "Hello.", semantic_evaluator=ConfiguredSemanticEvaluator(status, summary))
    assert result.status is status
    assert (CheckCode.SEMANTIC in result.failed_checks) == (status is QualityStatus.FAIL)


def test_schema_validation_and_bool_is_not_integer():
    schema = {"type": "object", "properties": {"amount": {"type": "integer"}}, "required": ["amount"], "additionalProperties": False}
    result = evaluate_representation('{"amount":50}', '{"amount":true}', json_schema=schema)
    assert result.structured_output_integrity is QualityStatus.FAIL
    valid = evaluate_representation('{"amount":50}', '{"amount":50}', json_schema=schema)
    assert valid.status is QualityStatus.PASS


@pytest.mark.parametrize("text", ['{"a":1,"a":1}', '{"a":NaN}', '{"a":Infinity}', '{broken'])
def test_invalid_json_fails_even_when_identical(text):
    result = evaluate_representation(text, text, require_json_structure=True)
    assert result.status is QualityStatus.FAIL


def test_unknown_schema_keywords_fail_closed():
    result = evaluate_representation('"a"', '"a"', json_schema={"pattern": "^b$"})
    assert result.structured_output_integrity is QualityStatus.FAIL


@pytest.mark.parametrize("schema", [{"required": "name"}, {"type": 42}, {"items": []},
    {"properties": {"unused": {"pattern": "private"}}}, {"maxLength": True},
    {"additionalProperties": "yes"}, {"enum": []}, {"minimum": float("nan")}])
def test_malformed_or_unsupported_schema_never_passes(schema):
    result = evaluate_representation('{}', '{}', json_schema=schema)
    assert result.status is QualityStatus.FAIL and CheckCode.STRUCTURE in result.failed_checks


def test_invalid_schema_representation_is_not_valid_merely_because_unchanged():
    result = evaluate_representation('{"type":42}', '{"type":42}', preserve_json_schema=True)
    assert result.status is QualityStatus.FAIL


def test_evaluator_exceptions_and_bad_results_are_sanitized(caplog, capsys):
    secret = "秘密-गुप्त-🔐-sk-SYNTHETIC"
    class Broken:
        def evaluate(self, original, optimized):
            raise RuntimeError(secret)
    with caplog.at_level(logging.DEBUG):
        result = evaluate_representation(secret, "short", semantic_evaluator=Broken())
    assert result.status is QualityStatus.UNKNOWN
    assert result.failed_checks == (CheckCode.EVALUATOR_ERROR,)
    assert secret not in result.to_json() + repr(result) + caplog.text + str(capsys.readouterr())
    class Bad:
        def evaluate(self, original, optimized):
            return {"summary": original, "similarity": 1.0}
    assert CheckCode.EVALUATOR_ERROR in evaluate_representation(secret, "short", semantic_evaluator=Bad()).failed_checks


def test_results_cannot_carry_raw_semantic_summary():
    with pytest.raises((TypeError, ValueError)) as error:
        SemanticCheck(status=QualityStatus.PASS, confidence=1.0, summary="PRIVATE_TEXT")
    assert "PRIVATE_TEXT" not in str(error.value)
    result = evaluate_representation("A", "A")
    with pytest.raises(ValueError):
        replace(result, protected_anchor_integrity=QualityStatus.FAIL)
    with pytest.raises(ValueError):
        replace(result, semantic_check=SemanticCheck(status=QualityStatus.PASS, confidence=0.1, summary=SemanticSummary.VERIFIED))


def test_deterministic_failure_skips_semantic_plugin():
    class NeverCall:
        def evaluate(self, original, optimized):
            pytest.fail("Semantic plugin must not override failed checks")
    assert evaluate_representation("50", "500", semantic_evaluator=NeverCall()).status is QualityStatus.FAIL


@pytest.mark.parametrize("original,optimized,kwargs", [(None, "a", {}), ("a", [], {}),
    ("a", "a", {"protected_anchors": ["a"]}), ("a", "a", {"promises_code_integrity": "yes"})])
def test_malformed_evaluator_input_fails_closed(original, optimized, kwargs):
    result = evaluate_representation(original, optimized, **kwargs)
    assert result.status is QualityStatus.UNKNOWN and CheckCode.EVALUATOR_ERROR in result.failed_checks


def test_no_content_in_serialized_result_or_telemetry(caplog, tmp_path):
    from test_telemetry import labels, record
    from siriusx_optimizer import JSONLineMetadataSink, TelemetryRejected
    secret = "उपयोगकर्ता-रहस्य-🔑"
    result = evaluate_representation(secret, secret)
    assert secret not in result.to_json() + repr(result) + caplog.text
    path = tmp_path / "metadata.jsonl"
    sink = JSONLineMetadataSink(path, labels=labels())
    sink.write(record())
    with pytest.raises(TelemetryRejected):
        sink.write({"evaluation": result.to_dict(), "content": secret})
    assert secret not in path.read_text()
