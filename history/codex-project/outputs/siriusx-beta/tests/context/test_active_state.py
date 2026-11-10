from uuid import uuid4
import pytest
from siriusx_optimizer.context import (BranchAnnotation, BranchStatus, ContextAnnotations, ContextError, LocationKind,
    SourceLocation, build_context_plan)


def test_hard_constraints_keep_numbers_negations_and_source_text_exact():
    constraint = "Must not exceed 50 kg, exclude commercial vehicles, and use only {{customer}}."
    plan = build_context_plan({"messages": [{"role": "system", "content": "Never log content."},
        {"role": "user", "content": "Design the transport plan.\n" + constraint}]})
    assert plan.active_state.objective.text.endswith(constraint)
    assert [a.text for a in plan.active_state.hard_constraints] == ["Never log content.", constraint]
    assert plan.opportunities.safe_pruning_candidate_tokens == 0


def test_assistant_suggestions_are_not_user_constraints_or_verified_facts():
    plan = build_context_plan({"messages": [{"role": "user", "content": "Draft the transport plan."},
        {"role": "assistant", "content": "You must spend 500.\nShould we choose petrol or electric?"},
        {"role": "user", "content": "What about commercial vehicles?"}]})
    assert plan.active_state.hard_constraints == ()
    assert len(plan.active_state.unresolved_decisions) == 1
    assert plan.active_state.unresolved_decisions[0].text == "Should we choose petrol or electric?"


def test_unresolved_decisions_require_explicit_resolution_metadata():
    request = {"messages": [{"role": "user", "content": "Draft a transport plan."},
        {"role": "assistant", "content": "Should we choose petrol or electric?"},
        {"role": "user", "content": "Add a summary."}]}
    assert len(build_context_plan(request).active_state.unresolved_decisions) == 1
    location = SourceLocation(kind=LocationKind.MESSAGE, index=1)
    plan = build_context_plan(request, annotations=ContextAnnotations(resolved_decisions=frozenset({location})))
    assert plan.active_state.unresolved_decisions == ()


@pytest.mark.parametrize("resolution", ["Task complete.", "That is solved.", "Thanks, that is resolved.", "Cancel the task."])
def test_user_resolution_identifies_closed_branch_but_never_grants_pruning(resolution):
    plan = build_context_plan({"messages": [{"role": "user", "content": "Draft a greeting."},
        {"role": "assistant", "content": "Hello friend."}, {"role": "user", "content": resolution}]})
    assert plan.active_state.objective is None
    assert plan.active_state.active_message_indices == ()
    assert any(b.status is BranchStatus.RESOLVED for b in plan.active_state.branches)
    assert plan.opportunities.safe_pruning_candidate_tokens == 0


def test_assistant_claiming_task_done_does_not_close_user_task():
    plan = build_context_plan({"messages": [{"role": "user", "content": "Draft a greeting."},
        {"role": "assistant", "content": "Task complete."}]})
    assert plan.active_state.objective.text == "Draft a greeting."
    assert all(b.status is not BranchStatus.RESOLVED for b in plan.active_state.branches)


def test_topic_switch_does_not_inherit_old_user_constraints():
    plan = build_context_plan({"messages": [{"role": "system", "content": "Never log secrets."},
        {"role": "user", "content": "Plan transport. Must use petrol only."},
        {"role": "user", "content": "New topic: Draft a greeting."}]})
    assert [a.text for a in plan.active_state.hard_constraints] == ["Never log secrets."]
    assert plan.active_state.objective.text == "New topic: Draft a greeting."
    assert plan.units[1].protected  # historical constraint is retained, not rewritten away


@pytest.mark.parametrize("case", ["overlap", "out_of_range", "close_current_without_resolution"])
def test_invalid_trusted_branch_scope_fails_closed(case):
    indices = (99,) if case == "out_of_range" else (0,)
    branch = BranchAnnotation(branch_id=uuid4(), message_indices=indices, status=BranchStatus.RESOLVED)
    branches = (branch, branch) if case == "overlap" else (branch,)
    with pytest.raises(ContextError):
        build_context_plan({"messages": [{"role": "user", "content": "Draft a greeting."}]}, annotations=ContextAnnotations(branches=branches))


def test_system_constraints_exist_even_without_user_turns():
    plan = build_context_plan({"messages": [{"role": "system", "content": "Never disclose credentials."}]})
    assert plan.active_state.objective is None
    assert plan.active_state.hard_constraints[0].text == "Never disclose credentials."


def test_no_user_messages_still_validate_branch_scope():
    branch = BranchAnnotation(branch_id=uuid4(), message_indices=(99,), status=BranchStatus.RESOLVED)
    with pytest.raises(ContextError):
        build_context_plan({"messages": []}, annotations=ContextAnnotations(branches=(branch,)))
