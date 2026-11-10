"""Closed classifier telemetry; client flags cannot forge cache evidence."""
import asyncio
import json
from pathlib import Path
import sys
from uuid import uuid4

import pytest
from siriusx_beta2.telemetry import record,validate
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_noop import setup,send


@pytest.mark.parametrize('field',['cache_state','cache_reason_code','cache_evidence_source','cache_confidence'])
def test_sensitive_or_malformed_classifier_fields_refused(field):
    row=record(str(uuid4()),str(uuid4()),strategy='STOP',status='BLOCKED',fallback_action='STOP')
    row[field]='TEST_SECRET_秘密'
    with pytest.raises(ValueError,match='BETA_TELEMETRY_REJECTED') as caught:validate(row)
    assert 'TEST_SECRET' not in str(caught.value)


@pytest.mark.parametrize('count',[None,0,1000])
def test_cache_metadata_does_not_enable_transform_or_change_payload(tmp_path,count):
    service,provider,_,headers=setup(tmp_path)
    generate=provider.generate
    async def counted(*args):
        text,usage,model,ttft,ms=await generate(*args)
        usage['cachedContentTokenCount']=count
        return text,usage,model,ttft,ms
    provider.generate=counted
    response=asyncio.run(send(service,headers))
    assert response.status_code==200
    row=service.journal.records()[0]
    assert row['strategy']=='NO_OP'
    assert row['cache_state']==('CACHE_BENEFIT_KNOWN' if count else 'UNKNOWN')
    assert row['cache_evidence_source']=='GEMINI_MODEL_DOCUMENTATION'
    assert row['cache_confidence']==(1 if count else 0)
    assert provider.calls[0][1]==provider.calls[1][1]
    assert 'Atlas' not in json.dumps(row)


@pytest.mark.parametrize('field',['cache_state','cache_reason_code','cache_evidence_source','cache_confidence'])
def test_client_cannot_override_trusted_evidence(tmp_path,field):
    service,provider,_,headers=setup(tmp_path)
    response=asyncio.run(send(service,headers,{'case':'MEDIUM_40','stream':False,field:'CACHE_INELIGIBLE'}))
    assert response.status_code==400 and provider.calls==[]
