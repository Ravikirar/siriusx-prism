"""Explicit local owner reactivation; old invitation tokens remain invalid."""
import secrets
from pathlib import Path

from siriusx_beta2.controls import AuthStore, Controls, ParentLedgerGuard, atomic_json
from siriusx_beta2.errors import BetaError, Code


def reactivate_local_owner(directory, owner_id):
    """Rotate a revoked verifier only after the local owner clicks Activate.

    No token is returned or persisted. This desktop-only identity reuses its
    original spend allocation; it never creates a new tenant or resets holds.
    """
    state = Path(directory)
    Controls(state / 'controls.json').check()
    ParentLedgerGuard().check()
    auth = AuthStore(state / 'auth-verifiers.json')
    entries = auth._read()
    if owner_id not in entries or not entries[owner_id]['revoked']:
        raise BetaError(Code.AUTH_REQUIRED, 401)
    fresh_token = secrets.token_urlsafe(48)
    fresh_salt = secrets.token_hex(16)
    entries[owner_id] = {**entries[owner_id], 'salt': fresh_salt,
        'verifier': AuthStore._hash(fresh_token, fresh_salt), 'revoked': False}
    atomic_json(auth.path, entries)
    fresh_token = None
