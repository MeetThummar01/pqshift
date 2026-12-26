import os
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

def seal_sym(master: bytes, data: bytes) -> bytes:
    key = HKDF(hashes.SHA256(), 32, salt=None, info=b"sym v1").derive(master)
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, None)
