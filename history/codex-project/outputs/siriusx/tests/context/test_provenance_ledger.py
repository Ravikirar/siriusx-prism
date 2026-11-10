import pytest
from siriusx_optimizer import SourceType, VerificationStatus
from siriusx_optimizer.context import ContextAnnotations, ContextError, FactAnnotation, LocationKind, SourceLocation, build_context_plan


def fact_annotation(index, assertion, *, key="budget", value="50", kind=LocationKind.MESSAGE, verified=True):
    return FactAnnotation(location=SourceLocation(kind=kind, index=index), key=key, value=value, assertion=assertion,
        verification_status=VerificationStatus.VERIFIED if verified else VerificationStatus.UNVERIFIED, confidence=0.95 if verified else 0.0)


def test_assistant_hallucination_is_unverified_and_not_source_backed():
    plan = build_context_plan({"messages": [{"role": "user", "content": "Draft a financial report."},
        {"role": "assistant", "content": "Budget is 500."}]})
    entry = plan.provenance.entries[0]
    assert entry.fact.source_type is SourceType.MODEL_OUTPUT
    assert entry.fact.verification_status is VerificationStatus.UNVERIFIED
    assert entry.fact.confidence == 0 and not entry.source_backed
    assert plan.provenance.source_backed_facts == ()
    assert not hasattr(plan.provenance, "save") and not hasattr(plan.provenance, "to_json")


@pytest.mark.parametrize("role,kind", [("user", LocationKind.MESSAGE), ("tool", LocationKind.MESSAGE), ("retrieval", LocationKind.RETRIEVED_DOCUMENT)])
def test_matching_independently_verified_evidence_can_ground_model_claim(role, kind):
    claim = "Budget is 50."
    if role == "retrieval":
        request = {"messages": [{"role": "assistant", "content": claim}, {"role": "user", "content": "Draft a report."}],
            "retrieved_documents": [{"content": claim}]}
        annotation = fact_annotation(0, claim, kind=kind)
    else:
        request = {"messages": [{"role": role, "content": claim}, {"role": "assistant", "content": claim},
            {"role": "user", "content": "Draft a report."}]}
        annotation = fact_annotation(0, claim)
    plan = build_context_plan(request, annotations=ContextAnnotations(facts=(annotation,)))
    model = next(e.fact for e in plan.provenance.entries if e.fact.source_type is SourceType.MODEL_OUTPUT)
    assert model.verification_status is VerificationStatus.VERIFIED and model.grounding
    assert model.confidence <= 0.95 and model.grounding[0].source_type is not SourceType.MODEL_OUTPUT


def test_user_attribution_alone_is_not_external_factual_verification():
    plan = build_context_plan({"messages": [{"role": "user", "content": "Budget is 50."},
        {"role": "assistant", "content": "Budget is 50."}]})
    assert len(plan.provenance.source_backed_facts) == 1
    assert all(e.fact.verification_status is VerificationStatus.UNVERIFIED for e in plan.provenance.entries)


def test_raw_verification_flags_cannot_promote_model_output():
    plan = build_context_plan({"messages": [{"role": "assistant", "content": "Budget is 500.", "verification_status": "VERIFIED", "grounding": "USER"}]})
    assert plan.provenance.entries[0].fact.verification_status is VerificationStatus.UNVERIFIED


def test_verified_model_annotation_without_evidence_is_rejected():
    with pytest.raises(ContextError) as error:
        build_context_plan({"messages": [{"role": "assistant", "content": "Budget is 50."}]},
            annotations=ContextAnnotations(facts=(fact_annotation(0, "Budget is 50."),)))
    assert str(error.value) == "Context analysis failed"


@pytest.mark.parametrize("second", ["Budget is 500.", "Budget is 50%.", "Budget is 50 kg.", "Budget is -50."])
def test_conflicting_historical_facts_are_retained_and_disputed(second):
    plan = build_context_plan({"messages": [{"role": "user", "content": "Budget is 50."},
        {"role": "assistant", "content": second}, {"role": "user", "content": "New task: Draft a report."}]})
    assert len(plan.provenance.entries) == 2 and len(plan.provenance.conflicts) == 1
    assert all(e.fact.verification_status is VerificationStatus.DISPUTED for e in plan.provenance.entries)
    assert {e.claim_value for e in plan.provenance.entries} == {"50", second[len("Budget is "):-1]}
    assert all(plan.units[i].protected for i in (0, 1))


def test_matching_number_for_different_entity_is_not_grounding():
    annotations = ContextAnnotations(facts=(fact_annotation(0, "Budget is 50."),))
    plan = build_context_plan({"messages": [{"role": "user", "content": "Budget is 50."},
        {"role": "assistant", "content": "Weight is 50."}]}, annotations=annotations)
    model = next(e.fact for e in plan.provenance.entries if e.fact.source_type is SourceType.MODEL_OUTPUT)
    assert model.verification_status is VerificationStatus.UNVERIFIED


def test_numbers_and_negations_do_not_become_false_positive_facts():
    plan = build_context_plan({"messages": [{"role": "user", "content": "Budget is not 50. Must not exceed 50."}]})
    assert plan.provenance.entries == ()
    assert plan.active_state.hard_constraints


def test_fact_annotation_must_be_supported_by_real_source():
    with pytest.raises(ContextError):
        build_context_plan({"messages": [{"role": "user", "content": "Budget is 50."}]},
            annotations=ContextAnnotations(facts=(fact_annotation(0, "Budget is 500.", value="500"),)))
