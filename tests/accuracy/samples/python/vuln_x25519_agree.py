from cryptography.hazmat.primitives.asymmetric import x25519

def exchange(peer_pub: bytes) -> bytes:
    priv = x25519.X25519PrivateKey.generate()
    return priv.exchange(x25519.X25519PublicKey.from_public_bytes(peer_pub))
