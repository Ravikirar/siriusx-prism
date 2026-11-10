"""Same scrypt verifier, reviewed backend only; no credential caching.

The dependency is pinned for the measured Beta.2 profile. If unavailable,
hashlib performs the identical work factor and derives identical verifiers.
An accelerated-backend failure never falls through to a weaker derivation.
"""
import hashlib
from typing import Any

Scrypt: Any
cryptography: Any

try:
    import cryptography as _cryptography
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt as _Scrypt
except ImportError:
    Scrypt = None
    cryptography = None
else:
    Scrypt = _Scrypt
    cryptography = _cryptography

ACCELERATED = Scrypt is not None and cryptography.__version__ == '50.0.1'


def verifier(token, salt):
    password=token.encode('ascii')
    salt_bytes=bytes.fromhex(salt)
    if ACCELERATED:
        return Scrypt(salt=salt_bytes,length=32,n=16384,r=8,p=1).derive(password).hex()
    return hashlib.scrypt(password,salt=salt_bytes,n=16384,r=8,p=1,dklen=32).hex()
