"""Verifier compatibility across backends; synthetic credentials only."""
import hashlib
import json
from uuid import uuid4

import pytest
from siriusx_beta2 import kdf
from siriusx_beta2.controls import AuthStore,atomic_json
from siriusx_beta2.errors import BetaError


@pytest.mark.parametrize('length',[43,44,63,64,65,80,96,112,127,128])
@pytest.mark.parametrize('salt_index',range(4))
def test_same_scrypt_verifiers_across_supported_lengths_and_salts(length,salt_index):
    token=('TEST_DATA_Abc123-_=' .replace('=','')*10)[:length]
    salt=hashlib.sha256(str(salt_index).encode()).hexdigest()[:32]
    expected=hashlib.scrypt(token.encode('ascii'),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()
    assert kdf.verifier(token,salt)==expected


def test_legacy_verifier_authentication_revocation_and_no_token_persistence(tmp_path):
    identity=str(uuid4());token='TEST_DATA_'+'x'*43;salt='ab'*16
    expected=hashlib.scrypt(token.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()
    store=AuthStore(tmp_path/'auth.json')
    atomic_json(store.path,{identity:{'salt':salt,'verifier':expected,'revoked':False,'cases':['SMALL_40']}})
    assert store.authenticate('Bearer '+identity+'.'+token)==(identity,frozenset({'SMALL_40'}))
    with pytest.raises(BetaError,match='AUTH_REQUIRED'):
        store.authenticate('Bearer '+identity+'.'+'y'*43)
    store.revoke(identity)
    with pytest.raises(BetaError,match='AUTH_REQUIRED'):
        store.authenticate('Bearer '+identity+'.'+token)
    assert token not in store.path.read_text()


def test_new_verifiers_readable_by_original_hashlib_and_salts_not_reused(tmp_path):
    store=AuthStore(tmp_path/'auth.json');token='TEST_DATA_'+'x'*43
    for _ in range(2):store.enroll(str(uuid4()),token,['SMALL_40'])
    entries=json.loads(store.path.read_text())
    assert len({entry['salt'] for entry in entries.values()})==2
    for entry in entries.values():
        assert entry['verifier']==hashlib.scrypt(token.encode(),salt=bytes.fromhex(entry['salt']),
            n=16384,r=8,p=1,dklen=32).hex()
    assert token not in store.path.read_text()


def test_dependency_absent_preserves_work_factor(monkeypatch):
    monkeypatch.setattr(kdf,'ACCELERATED',False)
    token='TEST_DATA_'+'x'*43;salt='ab'*16
    assert kdf.verifier(token,salt)==hashlib.scrypt(token.encode(),salt=bytes.fromhex(salt),
        n=16384,r=8,p=1,dklen=32).hex()


def test_accelerated_failure_does_not_use_hashlib_or_leak_secret(tmp_path,monkeypatch):
    store=AuthStore(tmp_path/'auth.json');identity=str(uuid4());token='TEST_DATA_'+'x'*43
    store.enroll(identity,token,['SMALL_40'])
    class Failing:
        def __init__(self,**kwargs):pass
        def derive(self,password):raise RuntimeError('TEST_SECRET_秘密')
    monkeypatch.setattr(kdf,'ACCELERATED',True);monkeypatch.setattr(kdf,'Scrypt',Failing)
    def forbidden(*args,**kwargs):pytest.fail('Backend failure must fail authentication')
    monkeypatch.setattr(kdf.hashlib,'scrypt',forbidden)
    with pytest.raises(BetaError,match='AUTH_REQUIRED') as caught:
        store.authenticate('Bearer '+identity+'.'+token)
    assert 'TEST_SECRET' not in str(caught.value)
