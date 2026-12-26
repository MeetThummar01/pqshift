from cryptography.hazmat.primitives.asymmetric import ed25519

def sign_audit(entry: bytes) -> bytes:
    priv = ed25519.Ed25519PrivateKey.generate()
    return priv.sign(entry)
