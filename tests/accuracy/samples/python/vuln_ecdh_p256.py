from cryptography.hazmat.primitives.asymmetric import ec

def derive_shared(peer_pub) -> bytes:
    priv = ec.generate_private_key(ec.SECP256R1())
    return priv.exchange(ec.ECDH(), peer_pub)
