import os
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mlkem, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def seal(pub: mlkem.MLKEM768PublicKey, data: bytes) -> bytes:
    secret, ct = pub.encapsulate()
    nonce = os.urandom(12)
    return ct + nonce + AESGCM(secret).encrypt(nonce, data, None)

def _legacy_decrypt(rsa_key, ct: bytes) -> bytes:
    return rsa_key.decrypt(ct, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
