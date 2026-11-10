import pytest
from siriusx_optimizer.context import (ContextAnnotations, ContextError, EntityKind, EntityMention, ReferentHint,
    RewriteReason, RewriteStatus, build_context_plan)


def request(first, query):
    return {"messages": [{"role": "user", "content": first}, {"role": "assistant", "content": "Historical response."},
        {"role": "user", "content": query}]}


@pytest.mark.parametrize("pronoun,kind,entity", [("it", EntityKind.OBJECT, "Tata Ace"), ("its", EntityKind.OBJECT, "Tata Ace"),
    ("he", EntityKind.PERSON, "Arjun"), ("she", EntityKind.PERSON, "Anita"), ("they", EntityKind.GROUP, "the delivery team"),
    ("this", EntityKind.TOPIC, "electric mobility"), ("that", EntityKind.ORGANIZATION, "Acme")])
def test_typed_unique_referent_can_resolve_pronouns(pronoun, kind, entity):
    query = f"What about {pronoun}?"
    annotations = ContextAnnotations(entities=(EntityMention(message_index=0, text=entity, kind=kind, confidence=0.99),))
    plan = build_context_plan(request(f"Describe {entity}.", query), annotations=annotations)
    rewrite = plan.query_rewrite
    assert rewrite.status is RewriteStatus.REWRITTEN and rewrite.referent == entity
    assert query in rewrite.rewritten_query and f"Describe {entity}." in rewrite.rewritten_query
    assert rewrite.required_message_indices == (0, 2)


@pytest.mark.parametrize("confidence,rewritten", [(0.0, False), (0.5, False), (0.8999, False), (0.9, True), (1.0, True)])
def test_commercial_vehicle_follow_up_requires_supported_high_confidence(confidence, rewritten):
    first = "Compare insurance for private vehicles in India."
    query = "What about commercial vehicles?"
    annotation = ContextAnnotations(referents=(ReferentHint(follow_up_message_index=2, antecedent_message_index=0,
        referent="insurance", confidence=confidence),))
    plan = build_context_plan(request(first, query), annotations=annotation)
    assert (plan.query_rewrite.status is RewriteStatus.REWRITTEN) == rewritten
    if rewritten:
        assert first in plan.query_rewrite.rewritten_query and query in plan.query_rewrite.rewritten_query
    else:
        assert plan.query_rewrite.rewritten_query is None
        assert plan.query_rewrite.required_message_indices == (0, 1, 2)


def test_multiple_entities_do_not_resolve_by_recency_alone():
    annotations = ContextAnnotations(entities=(EntityMention(message_index=0, text="Tata Ace", kind=EntityKind.OBJECT, confidence=0.99),
        EntityMention(message_index=0, text="Ford Transit", kind=EntityKind.OBJECT, confidence=0.99)))
    plan = build_context_plan(request("Compare Tata Ace and Ford Transit.", "Is it suitable?"), annotations=annotations)
    assert plan.query_rewrite.status is RewriteStatus.PRESERVE_CONTEXT
    assert plan.query_rewrite.reason is RewriteReason.AMBIGUOUS_REFERENT
    assert plan.query_rewrite.referent is None


def test_explicit_hint_can_disambiguate_multiple_entities():
    annotations = ContextAnnotations(referents=(ReferentHint(follow_up_message_index=2, antecedent_message_index=0, referent="Ford Transit", confidence=0.99),))
    plan = build_context_plan(request("Compare Tata Ace and Ford Transit.", "Is it suitable?"), annotations=annotations)
    assert plan.query_rewrite.referent == "Ford Transit"


def test_topic_switch_limits_referents_to_active_topic():
    req = {"messages": [{"role": "user", "content": "Describe Tata Ace."}, {"role": "assistant", "content": "History."},
        {"role": "user", "content": "New topic: Describe Ford Transit."}, {"role": "user", "content": "Is it suitable?"}]}
    annotations = ContextAnnotations(entities=(EntityMention(message_index=0, text="Tata Ace", kind=EntityKind.OBJECT, confidence=0.99),
        EntityMention(message_index=2, text="Ford Transit", kind=EntityKind.OBJECT, confidence=0.99)))
    rewrite = build_context_plan(req, annotations=annotations).query_rewrite
    assert rewrite.status is RewriteStatus.REWRITTEN and rewrite.referent == "Ford Transit"
    assert "Tata Ace" not in rewrite.rewritten_query


def test_explicit_new_topic_with_dangling_pronoun_is_not_guessed():
    annotations = ContextAnnotations(entities=(EntityMention(message_index=0, text="Tata Ace", kind=EntityKind.OBJECT, confidence=1),))
    plan = build_context_plan(request("Describe Tata Ace.", "New topic: Is it suitable?"), annotations=annotations)
    assert plan.query_rewrite.status is RewriteStatus.PRESERVE_CONTEXT and plan.query_rewrite.reason is RewriteReason.TOPIC_SWITCH


def test_query_rewrite_keeps_numbers_negations_and_variables_verbatim():
    first = "Plan insurance for Tata Ace.\nMust not exceed 50 USD. Exclude commercial vehicles. Use {{customer}}."
    query = "What about it without changing 50 USD?"
    annotation = ContextAnnotations(referents=(ReferentHint(follow_up_message_index=2, antecedent_message_index=0, referent="Tata Ace", confidence=0.99),))
    rewrite = build_context_plan(request(first, query), annotations=annotation).query_rewrite
    assert rewrite.status is RewriteStatus.REWRITTEN
    assert first in rewrite.rewritten_query and query in rewrite.rewritten_query
    assert "Must not exceed 50 USD" in rewrite.rewritten_query and "{{customer}}" in rewrite.rewritten_query


def test_assistant_only_antecedent_is_not_grounded_into_a_query():
    req = {"messages": [{"role": "user", "content": "Draft a report."},
        {"role": "assistant", "content": "Acme owns Venus."}, {"role": "user", "content": "What about it?"}]}
    annotation = ContextAnnotations(referents=(ReferentHint(follow_up_message_index=2, antecedent_message_index=1, referent="Acme", confidence=1),))
    plan = build_context_plan(req, annotations=annotation)
    assert plan.query_rewrite.status is RewriteStatus.PRESERVE_CONTEXT
    assert plan.query_rewrite.reason is RewriteReason.UNSUPPORTED_ANTECEDENT


def test_conflicting_hints_preserve_context():
    hints = tuple(ReferentHint(follow_up_message_index=2, antecedent_message_index=0, referent=name, confidence=0.99) for name in ("Tata Ace", "Ford Transit"))
    rewrite = build_context_plan(request("Compare Tata Ace and Ford Transit.", "Is it suitable?"), annotations=ContextAnnotations(referents=hints)).query_rewrite
    assert rewrite.status is RewriteStatus.PRESERVE_CONTEXT and rewrite.reason is RewriteReason.AMBIGUOUS_REFERENT


def test_low_confidence_english_hindi_and_emoji_preserve_original_query():
    for question in ("What about it?", "उसके बारे में क्या? 🔐", "What about commercial vehicles? 🌍"):
        plan = build_context_plan(request("Describe the project.", question))
        assert plan.query_rewrite.original_query == question and plan.query_rewrite.rewritten_query is None
        assert plan.query_rewrite.status is RewriteStatus.PRESERVE_CONTEXT
        assert plan.query_rewrite.required_message_indices == (0, 1, 2)


@pytest.mark.parametrize("annotation", [
    ContextAnnotations(entities=(EntityMention(message_index=4, text="SECRET", kind=EntityKind.OBJECT, confidence=1),)),
    ContextAnnotations(referents=(ReferentHint(follow_up_message_index=4, antecedent_message_index=0, referent="SECRET", confidence=1),)),
])
def test_no_user_messages_still_validate_trusted_source_annotations(annotation):
    with pytest.raises(ContextError):
        build_context_plan({"messages": [{"role": "assistant", "content": "SECRET"}]}, annotations=annotation)


def test_missing_literal_referent_cannot_be_invented():
    annotation = ContextAnnotations(referents=(ReferentHint(follow_up_message_index=2, antecedent_message_index=0, referent="INVENTED_SECRET", confidence=1),))
    with pytest.raises(ContextError) as error:
        build_context_plan(request("Describe Tata Ace.", "Is it suitable?"), annotations=annotation)
    assert "INVENTED_SECRET" not in str(error.value)
