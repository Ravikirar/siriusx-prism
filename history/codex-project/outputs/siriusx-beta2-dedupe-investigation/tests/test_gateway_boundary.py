"""The prototype cannot bypass the real beta's privacy/cache gates."""
import asyncio
from pathlib import Path
import sys

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'siriusx-beta2/tests'))
from test_noop import setup, send
from siriusx_beta2 import fixtures as f
from probe_common import Job, fixture


@pytest.mark.parametrize('cohort', ['MEDIUM','LARGE'])
def test_old_benchmark_fixture_is_byte_identical(cohort):
    new, permissions = fixture(Job(cohort))
    original, expected = f.fixture(cohort+'_40','a'*32)
    assert f.p.encode(new) == f.p.encode(original)
    assert permissions == expected


@pytest.mark.parametrize('blocked', ['privacy_allowed','route_allowed'])
@pytest.mark.parametrize('bypass', [False,True])
def test_privacy_or_route_block_prevents_every_callback_or_provider_operation(tmp_path,blocked,bypass):
    service,provider,_,headers = setup(tmp_path)
    service.controls.set(**{blocked:False})
    response = asyncio.run(send(service,{**headers,'X-SiriusX-Bypass':str(bypass).lower()}))
    assert response.status_code == 403 and provider.calls == []
    assert service.journal.records()[0]['fallback_action'] == 'STOP'


@pytest.mark.parametrize('malformed', [b'null',b'[]',b'{',b'{"case":"LARGE_40","stream":null}',
    b'{"case":"LARGE_40","stream":false,"callback":"kernel:transform"}',
    b'{"case":"LARGE_40","case":"MEDIUM_40","stream":false}'])
def test_malformed_or_callback_bearing_ingress_is_rejected(tmp_path,malformed):
    service,provider,_,headers = setup(tmp_path)
    response = asyncio.run(send(service,headers,raw=malformed))
    assert response.status_code == 400 and provider.calls == []


def test_unknown_cache_still_does_not_reach_either_dedupe_path(tmp_path):
    service,provider,_,headers = setup(tmp_path)
    response = asyncio.run(send(service,headers))
    assert response.status_code == 200
    row = service.journal.records()[0]
    assert row['cache_state'] == 'UNKNOWN' and row['strategy'] == 'NO_OP'
    assert provider.calls[0][1] == provider.calls[1][1]
    assert [kind for kind,_ in provider.calls] == ['count','generate']
