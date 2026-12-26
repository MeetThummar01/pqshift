from cryptography.hazmat.primitives.asymmetric import mldsa

def sign_msg(msg: bytes) -> tuple[bytes, bytes]:
    key = mldsa.MLDSA65PrivateKey.generate()
    return key.public_key().public_bytes_raw(), key.sign(msg)
