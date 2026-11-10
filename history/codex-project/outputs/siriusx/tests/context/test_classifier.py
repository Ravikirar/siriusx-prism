from copy import deepcopy
from dataclasses import FrozenInstanceError
from uuid import uuid4
import pytest
from siriusx_optimizer.context import (BranchAnnotation, BranchStatus, ContextAnnotations, ContextError, ContextKind,
    LocationKind, RewriteStatus, SourceLocation, build_context_plan)


def loc(index, kind=LocationKind.MESSAGE):
    return SourceLocation(kind=kind, index=index)


def test_five_context_categories_without_rewriting_request():
    request = {"messages": [{"role": "system", "content": "Never reveal credentials."},
        {"role": "user", "content": "Draft a greeting."}, {"role": "assistant", "content": "Hello friend."},
        {"role": "user", "content": "New task: Draft an email."}],
        "retrieved_documents": [{"content": "Source evidence"}], "tools": [{"name": "lookup", "parameters": {"type": "object"}}]}
    before = deepcopy(request)
    plan = build_context_plan(request)
    assert {unit.category for unit in plan.units} == set(ContextKind)
    assert plan.active_state.objective.text == "New task: Draft an email."
    assert request == before
    assert not hasattr(plan, "messages") and not hasattr(plan, "strategy")
    assert not hasattr(plan, "to_dict")
    with pytest.raises(FrozenInstanceError):
        plan.units = ()


def test_static_examples_and_tools_are_invariant_and_protected():
    request = {"system": "Must retain static policy.", "messages": [{"role": "user", "content": "Draft a report."}],
        "few_shot_examples": [{"role": "user", "content": "Example question"}, {"role": "assistant", "content": "Example answer"}],
        "tools": [{"name": "lookup", "parameters": {"type": "object", "required": ["id"]}}]}
    plan = build_context_plan(request)
    assert all(unit.protected for unit in plan.units if unit.location.kind in {LocationKind.SYSTEM, LocationKind.FEW_SHOT, LocationKind.TOOL_SCHEMA})
    assert len(plan.active_state.hard_constraints) == 1  # schema 'required' is not a task directive


@pytest.mark.parametrize("status", [BranchStatus.RESOLVED, BranchStatus.DEAD])
def test_only_trusted_closed_scope_can_offer_safe_pruning(status):
    request = {"messages": [{"role": "user", "content": "Draft a greeting."}, {"role": "assistant", "content": "Hello friend."},
        {"role": "user", "content": "New topic: Draft an email."}]}
    annotation = BranchAnnotation(branch_id=uuid4(), message_indices=(0, 1), status=status, safe_to_prune=True)
    plan = build_context_plan(request, annotations=ContextAnnotations(branches=(annotation,)))
    assert {u.location.index for u in plan.units if u.pruning_candidate} == {0, 1}
    assert plan.opportunities.safe_pruning_candidate_tokens > 0
    assert loc(2) in plan.retained_locations
    assert plan.active_state.objective.text == request["messages"][-1]["content"]


@pytest.mark.parametrize("old_text", ["Never include paid services.", "Budget is 50.", "Use {{customer}}.", "```py\nx()\n```", "Acme is reliable."])
def test_closed_branch_cannot_remove_protected_anchors_or_facts(old_text):
    request = {"messages": [{"role": "user", "content": old_text}, {"role": "user", "content": "New task: Draft an email."}]}
    annotation = BranchAnnotation(branch_id=uuid4(), message_indices=(0,), status=BranchStatus.RESOLVED, safe_to_prune=True)
    plan = build_context_plan(request, annotations=ContextAnnotations(branches=(annotation,)))
    assert not plan.units[0].pruning_candidate and plan.units[0].protected
    assert loc(0) in plan.retained_locations


def test_request_extensions_cannot_self_authorize_pruning_or_verification():
    request = {"messages": [{"role": "assistant", "content": "Acme revenue is 500.", "resolved": True, "safe_to_prune": True},
        {"role": "user", "content": "New task: Draft an email."}],
        "context_annotations": {"verified": True, "prune": [0]}, "authorization": "SYNTHETIC_SECRET"}
    plan = build_context_plan(request)
    assert plan.opportunities.safe_pruning_candidate_tokens == 0
    assert "SYNTHETIC_SECRET" not in repr(plan) + plan.opportunities.to_json()


def test_exact_duplicates_require_authority_and_preserve_distinct_sources():
    unit = {"content": "Relevant reference material", "source": "A"}
    request = {"messages": [{"role": "user", "content": "Draft a report."}],
        "retrieved_documents": [dict(unit), dict(unit), {"content": unit["content"], "source": "B"}]}
    plain = build_context_plan(request)
    assert plain.opportunities.exact_duplicate_candidate_tokens > 0
    assert plain.opportunities.safe_deduplication_candidate_tokens == 0
    approved = build_context_plan(request, annotations=ContextAnnotations(deduplicate_document_indices=frozenset({1, 2})))
    assert [u.location.index for u in approved.units if u.deduplication_candidate] == [1]
    assert len(request["retrieved_documents"]) == 3  # Advisory plan never deletes anything.


def test_ambiguous_follow_up_disables_pruning_and_deduplication():
    request = {"messages": [{"role": "user", "content": "Draft a greeting."}, {"role": "assistant", "content": "Hello."},
        {"role": "user", "content": "What about commercial vehicles?"}],
        "retrieved_documents": [{"content": "Reference"}, {"content": "Reference"}]}
    annotations = ContextAnnotations(branches=(BranchAnnotation(branch_id=uuid4(), message_indices=(0, 1), status=BranchStatus.RESOLVED, safe_to_prune=True),),
        deduplicate_document_indices=frozenset({1}))
    plan = build_context_plan(request, annotations=annotations)
    assert plan.query_rewrite.status is RewriteStatus.PRESERVE_CONTEXT
    assert plan.opportunities.safe_pruning_candidate_tokens == plan.opportunities.safe_deduplication_candidate_tokens == 0
    assert len(plan.retained_locations) == len(plan.units)


def test_tool_results_are_evidence_not_tool_schemas():
    plan = build_context_plan({"messages": [{"role": "tool", "content": "Limit is 50.", "tool_call_id": "call_A"},
        {"role": "user", "content": "Draft a report."}]})
    assert plan.units[0].category is ContextKind.RETRIEVED_EVIDENCE
    assert plan.provenance.source_backed_facts[0].location == loc(0)


def test_long_conversation_retains_early_constraints_and_uncertain_referents():
    messages = [{"role": "system", "content": "Never disclose the private identifier."}, {"role": "user", "content": "Budget is 50."}]
    messages += [{"role": "assistant", "content": "Historical discussion remains unresolved."} for _ in range(3000)]
    messages += [{"role": "user", "content": "What about it?"}]
    plan = build_context_plan({"messages": messages})
    assert len(plan.units) == len(messages)
    assert plan.query_rewrite.required_message_indices == tuple(range(len(messages)))
    assert loc(0) in plan.retained_locations and loc(1) in plan.retained_locations
    assert plan.opportunities.safe_pruning_candidate_tokens == 0


@pytest.mark.parametrize("malformed_payload", [{}, {"messages": "SECRET"}, {"messages": [{"role": "user", "content": 50}]},
    {"messages": [{"role": "user", "content": [{"type": "unknown", "text": "SECRET"}]}]},
    {"messages": [], "retrieved_documents": [{"content": None}]}])
def test_malformed_payload_error_is_fixed_and_unchained(malformed_payload, caplog):
    with pytest.raises(ContextError) as error:
        build_context_plan(malformed_payload)
    assert str(error.value) == "Context analysis failed" and error.value.__context__ is None
    assert "SECRET" not in caplog.text


def test_empty_and_multimodal_metadata():
    assert build_context_plan({"messages": []}).opportunities.classified_unit_count == 0
    request = {"messages": [{"role": "user", "content": [{"type": "text", "text": "Describe image."},
        {"type": "image_url", "image_url": {"url": "https://example.invalid/SECRET_IMAGE"}}]}]}
    plan = build_context_plan(request)
    assert plan.units[0].protected and plan.opportunities.tokenizer_confidence <= 0.1
    assert "SECRET_IMAGE" not in repr(plan) + plan.opportunities.to_json()


def test_context_metadata_can_feed_estimates_but_raw_plan_cannot_enter_planner():
    from siriusx_optimizer import plan_request
    from test_strategy_matrix import features, prices, caps, policy
    plan = build_context_plan({"messages": [{"role": "user", "content": "Draft a report."}]})
    assert plan.opportunities.safe_pruning_candidate_tokens == 0
    with pytest.raises(TypeError):
        plan_request(plan, prices(), caps(), policy())
    assert not plan.opportunities.tokenizer_exact
