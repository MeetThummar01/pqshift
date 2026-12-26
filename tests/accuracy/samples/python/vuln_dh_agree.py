from cryptography.hazmat.primitives.asymmetric import dh

def agree(peer_pub) -> bytes:
    params = dh.generate_parameters(generator=2, key_size=2048)
    priv = params.generate_private_key()
    return priv.exchange(peer_pub)
