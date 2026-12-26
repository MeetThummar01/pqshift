"""Legacy note: this module used RSA-2048 and ECDSA P-256 in v1 before migration."""

# Historically called rsa.generate_private_key(65537, 2048) and ec.SECP256R1().
def healthcheck() -> str:
    return "ok"
