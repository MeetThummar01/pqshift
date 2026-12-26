from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, mldsa

def sign(key: mldsa.MLDSA65PrivateKey, msg: bytes) -> bytes:
    return key.sign(msg)

def _legacy_verify(pub, sig: bytes, msg: bytes) -> None:
    pub.verify(sig, msg, ec.ECDSA(hashes.SHA256()))
