import os
from cryptography.hazmat.primitives.asymmetric import mlkem
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def seal(note: bytes) -> bytes:
    key = mlkem.MLKEM768PrivateKey.generate()
    secret, ct = key.public_key().encapsulate()
    nonce = os.urandom(12)
    return ct + nonce + AESGCM(secret).encrypt(nonce, note, None)
