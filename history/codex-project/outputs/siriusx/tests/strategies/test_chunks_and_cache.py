from dataclasses import replace
from copy import deepcopy
import pytest
from siriusx_optimizer import ReasonCode, Strategy
from siriusx_optimizer.strategies import CacheAlignStrategy, ChunkPermissions, DeduplicateStrategy, PruneContextStrategy

def test_deduplication_requires_exact_full_unit_and_permission(make_case):
    request, context = make_case(Strategy.DEDUPLICATE)
    result = DeduplicateStrategy().execute(request, context)
    assert result.success and len(result.transformed_request['retrieved_documents']) == 2
    assert result.diagnostics.removed_context_units == 1
    unchanged = DeduplicateStrategy().execute(request, replace(context, chunk_permissions=ChunkPermissions()))
    assert unchanged.success and unchanged.transformed_request is request

@pytest.mark.parametrize('change', ['source', 'case', 'whitespace', 'metadata', 'protected', 'static', 'required', 'provenance'])
def test_equal_text_or_approximate_similarity_does_not_prove_duplicate(change, make_case):
    request, _ = make_case(Strategy.DEDUPLICATE)
    second = request['retrieved_documents'][1]
    if change == 'source':
        second['source'] = 'source-B'
    elif change == 'case':
        second['content'] = second['content'].upper()
    elif change == 'whitespace':
        second['content'] += ' '
    elif change == 'metadata':
        second['citation'] = 'Independent evidence'
    elif change == 'provenance':
        second['provenance'] = {'source_type': 'TOOL'}
    else:
        second[change] = True
    request, context = make_case(Strategy.DEDUPLICATE, request=request)
    result = DeduplicateStrategy().execute(request, context)
    assert result.success and len(result.transformed_request['retrieved_documents']) == 3

def test_empty_chunks_and_repeated_chat_turns_are_not_removed(make_case):
    request, _ = make_case(Strategy.DEDUPLICATE)
    request['retrieved_documents'][0]['content'] = ''
    request['retrieved_documents'][1]['content'] = ''
    request['messages'].insert(-1, dict(request['messages'][-1]))
    request, context = make_case(Strategy.DEDUPLICATE, request=request)
    result = DeduplicateStrategy().execute(request, context)
    assert result.success and result.transformed_request is request

def test_protected_indices_override_duplicate_removal(make_case):
    request, context = make_case(Strategy.DEDUPLICATE)
    permissions = replace(context.chunk_permissions, protected_indices=frozenset({1}))
    result = DeduplicateStrategy().execute(request, replace(context, chunk_permissions=permissions))
    assert result.success and result.transformed_request is request

def test_pruning_is_whole_chunk_and_preserves_all_other_fields(make_case):
    request, context = make_case(Strategy.PRUNE_CONTEXT)
    original = deepcopy(request)
    result = PruneContextStrategy().execute(request, context)
    assert result.success
    assert result.transformed_request['retrieved_documents'] == original['retrieved_documents'][:2]
    assert result.transformed_request['messages'] == original['messages']
    assert result.diagnostics.removed_context_units == 1

@pytest.mark.parametrize('case', ['no_permission', 'not_irrelevant', 'protected', 'static', 'required', 'provenance', 'protected_index'])
def test_pruning_cannot_infer_irrelevance_or_remove_protected_chunks(case, make_case):
    request, _ = make_case(Strategy.PRUNE_CONTEXT)
    if case == 'not_irrelevant':
        request['retrieved_documents'][2].pop('relevant')
    elif case in {'protected', 'static', 'required'}:
        request['retrieved_documents'][2][case] = True
    elif case == 'provenance':
        request['retrieved_documents'][2][case] = {'verified': True}
    request, context = make_case(Strategy.PRUNE_CONTEXT, request=request)
    if case == 'no_permission':
        context = replace(context, chunk_permissions=ChunkPermissions())
    elif case == 'protected_index':
        context = replace(context, chunk_permissions=replace(context.chunk_permissions, protected_indices=frozenset({2})))
    result = PruneContextStrategy().execute(request, context)
    assert result.success and result.transformed_request is request

def test_pruning_current_policy_restriction(make_case):
    request, context = make_case(Strategy.PRUNE_CONTEXT)
    result = PruneContextStrategy().execute(request, replace(context, policy=replace(context.policy, allow_context_pruning=False)))
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.POLICY_RESTRICTED

@pytest.mark.parametrize('flag', ['protected', 'static', 'required'])
@pytest.mark.parametrize('value', ['yes', 1, None])
def test_malformed_protection_flags_cannot_be_treated_as_false(flag, value, make_case):
    request, context = make_case(Strategy.PRUNE_CONTEXT)
    request['retrieved_documents'][2][flag] = value
    result = PruneContextStrategy().execute(request, context)
    assert not result.success and result.transformed_request is None

def test_reusable_prefix_is_not_aligned_again(make_case):
    request, context = make_case(Strategy.CACHE_ALIGN)
    from legacy_fixtures import Fixture_test_chunks_and_cache_NeverCall_100 as NeverCall
    assert CacheAlignStrategy(NeverCall()).execute(request, context).transformed_request is request

def test_adapter_authorized_top_level_order_only(make_case):
    request, context = make_case(Strategy.CACHE_ALIGN)
    context = replace(context, features=replace(context.features, stable_prefix_reusable=False))
    from legacy_fixtures import Fixture_test_chunks_and_cache_Adapter_111 as Adapter
    result = CacheAlignStrategy(Adapter()).execute(request, context)
    assert result.success and tuple(result.transformed_request) == tuple(reversed(request))
    assert result.transformed_request == request
    assert result.transformed_request['messages'] == request['messages']

@pytest.mark.parametrize('case', ['missing_key', 'unsupported', 'mutate_message', 'mutate_tools', 'mutate_prefix'])
def test_unsafe_cache_alignment_adapter_refused(case, make_case):
    request, context = make_case(Strategy.CACHE_ALIGN)
    context = replace(context, features=replace(context.features, stable_prefix_reusable=False))
    original = deepcopy(request)
    from legacy_fixtures import Fixture_test_chunks_and_cache_Adapter_127 as Adapter
    result = CacheAlignStrategy(Adapter(_fixture_case=case)).execute(request, context)
    assert not result.success and request == original
