from dataclasses import replace
from uuid import uuid4
import pytest
from siriusx_optimizer import (CheckCode, GroundingEvidence, ProvenanceFact, QualityStatus,
    SourceType, VerificationStatus, evaluate_representation, provenance_preserved)


def fact(**changes):
    return ProvenanceFact(**(dict(fact_id=uuid4(), value="Acme revenue is 50 million", source_type=SourceType.MODEL_OUTPUT,
        source_reference=uuid4()) | changes))


def test_prior_assistant_claim_is_unverified_by_default():
    claim = fact()
    assert claim.verification_status is VerificationStatus.UNVERIFIED and claim.confidence == 0
    assert claim.value not in repr(claim)
    assert not hasattr(claim, "to_json")
    result = evaluate_representation(claim.value, claim.value, original_facts=(claim,), optimized_facts=(claim,))
    assert result.status is QualityStatus.PASS  # Preserved attribution, NOT factual verification.
    assert claim.verification_status is VerificationStatus.UNVERIFIED


def test_unsupported_model_verification_rejected_without_echo():
    with pytest.raises(ValueError) as error:
        fact(verification_status=VerificationStatus.VERIFIED, confidence=1)
    assert "50 million" not in str(error.value)
    with pytest.raises(ValueError):
        GroundingEvidence(value="claim", source_type=SourceType.MODEL_OUTPUT, source_reference=uuid4(), confidence=1)


def test_explicit_independent_grounding_required():
    evidence = GroundingEvidence(value="Acme revenue is 50 million", source_type=SourceType.TOOL, source_reference=uuid4(), confidence=0.9)
    claim = fact(grounding=(evidence,), verification_status=VerificationStatus.VERIFIED, confidence=0.9)
    assert claim.source_type is SourceType.MODEL_OUTPUT
    with pytest.raises(ValueError):
        replace(claim, confidence=0.99)
    with pytest.raises(ValueError):
        replace(claim, value="Acme revenue is 500 million")


@pytest.mark.parametrize("changes", [
    {"source_type": SourceType.TOOL, "verification_status": VerificationStatus.VERIFIED},
    {"source_reference": uuid4()}, {"confidence": 1}, {"value": "Acme revenue is 500 million"},
    {"verification_status": VerificationStatus.DISPUTED},
])
def test_optimization_cannot_promote_or_change_fact(changes):
    before = fact()
    after = replace(before, **changes)
    assert not provenance_preserved((before,), (after,))
    result = evaluate_representation(before.value, after.value, original_facts=(before,), optimized_facts=(after,))
    assert result.status is QualityStatus.FAIL
    assert CheckCode.PROVENANCE in result.failed_checks


def test_lost_added_and_duplicate_facts_fail():
    before = fact()
    for after in ((), (before, before), (before, fact())):
        assert not provenance_preserved((before,), after)
    assert not provenance_preserved((before, before), (before,))
    result = evaluate_representation(before.value, "Acme revenue", original_facts=(before,), optimized_facts=())
    assert result.provenance_integrity is QualityStatus.FAIL


@pytest.mark.parametrize("source", list(SourceType))
def test_source_is_not_verification(source):
    assert fact(source_type=source).verification_status is VerificationStatus.UNVERIFIED


def test_reference_is_opaque_not_payload_url():
    with pytest.raises(ValueError) as error:
        fact(source_reference="https://example.com/?secret=SYNTHETIC")
    assert "SYNTHETIC" not in str(error.value)


def test_provenance_is_content_bearing_and_refused_by_telemetry(tmp_path):
    from siriusx_optimizer import JSONLineMetadataSink, TelemetryRejected
    claim = fact(value="SECRET-गुप्त-🔐")
    sink = JSONLineMetadataSink(tmp_path / "metadata.jsonl")
    with pytest.raises(TelemetryRejected) as error:
        sink.write(claim)
    assert claim.value not in str(error.value) + repr(claim)
    assert not (tmp_path / "metadata.jsonl").exists()
