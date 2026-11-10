from dataclasses import asdict
import json
from threading import Event
from uuid import uuid4

import pytest
from siriusx_optimizer import evaluation as old
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits, PluginSpec
from siriusx_optimizer.plugins.execution import execution_scope
from siriusx_optimizer.plugins.registration import register_method, CallbackKind, ExecutionClass
from siriusx_optimizer.enums import QualityStatus
from siriusx_beta2.telemetry import record, validate
from siriusx_beta2.errors import Code
from integrity_snapshot import evaluate_representation,semantic_metadata,prepare_integrity_snapshot
from probe_common import Job,fixture,contract,linear_context
from callback_probe import ConfiguredEvaluator,FailingEvaluator
from integrity_worker import transform


@pytest.mark.parametrize('status',list(QualityStatus))
def test_external_semantics_stay_isolated_and_identical(status):
    callback=ConfiguredEvaluator(status.value)
    registration=register_method(callback,'evaluate',CallbackKind.SEMANTIC_EVALUATOR)
    assert registration.execution_class is ExecutionClass.SYNC_EXTERNAL and registration.isolation_compatible
    supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000))
    try:
        supervisor.startup(warm_workers=2)
        with execution_scope(supervisor):
            a=old.evaluate_representation('sky blue.','sky green.',semantic_evaluator=callback)
            b=evaluate_representation('sky blue.','sky green.',semantic_evaluator=callback)
        assert a.status is status and semantic_metadata(a)==semantic_metadata(b)
        assert supervisor.stats()['callbacks_started']==2
    finally: supervisor.close()


def test_evaluator_crash_does_not_export_secret_or_exception(caplog):
    supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000))
    try:
        supervisor.startup(warm_workers=2)
        with execution_scope(supervisor):
            result=evaluate_representation('blue.','green.',semantic_evaluator=FailingEvaluator())
        assert result.status is QualityStatus.UNKNOWN
        assert 'SYNTHETIC_UNICODE' not in result.to_json()+caplog.text
    finally: supervisor.close()


def test_identical_text_does_not_invoke_custom_callback():
    result=evaluate_representation('same 50 must not.','same 50 must not.',semantic_evaluator=FailingEvaluator())
    assert result.status is QualityStatus.PASS


def test_deep_json_recursion_behavior_is_reference():
    for depth in range(420,521):
        text='['*depth+'0'+']'*depth
        assert semantic_metadata(old.evaluate_representation(text,text,require_json_structure=True))==semantic_metadata(
            evaluate_representation(text,text,require_json_structure=True)), 'RECURSION_SEMANTIC_DRIFT'


def test_snapshot_never_enters_metadata_or_error(caplog):
    original,removable=fixture(Job('MEDIUM'))
    config,pricing,caps=contract()
    ctx=linear_context(original,removable,pricing,caps,config.execution_usd_per_second)
    snapshot=prepare_integrity_snapshot(original,ctx)
    metadata=record(str(uuid4()),str(uuid4()),strategy='STOP',status='FAILED',
                    reason_code=Code.INTERNAL.value,error_category=Code.INTERNAL.value,fallback_action='STOP')
    with pytest.raises(ValueError) as caught:validate({**metadata,'snapshot':snapshot})
    assert str(caught.value)=='BETA_TELEMETRY_REJECTED'
    assert 'Atlas' not in json.dumps(metadata)+caplog.text+str(caught.value)


@pytest.mark.parametrize('value',[None,[],{}, {'cohort':'MEDIUM'},
    {'cohort':'MEDIUM','layout':'INTERLEAVED','nonce':'a'*32,'callback':'anything'},
    {'cohort':'MEDIUM','layout':'INTERLEAVED','nonce':'SECRET'},
    {'cohort':'UNKNOWN','layout':'INTERLEAVED','nonce':'a'*32}])
def test_worker_rejects_malformed_without_payload_error(value):
    with pytest.raises(ValueError) as caught:transform(value)
    assert str(caught.value)=='OFFLINE_JOB_INVALID'


def test_pre_cancelled_supervised_job_never_executes_or_leaks():
    supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=2000))
    cancelled=Event();cancelled.set()
    try:
        result=supervisor.call(PluginSpec(module='integrity_worker',function='transform'),asdict(Job('MEDIUM')),cancelled=cancelled)
        assert not result.success and supervisor.stats()['started']==0
        assert supervisor.stats()['inflight']==0
    finally:supervisor.close()
