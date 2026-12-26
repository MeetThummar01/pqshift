from cryptography.hazmat.primitives.asymmetric import padding, rsa

def wrap_secret(secret: bytes) -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.public_key().encrypt(secret, padding.PKCS1v15())
