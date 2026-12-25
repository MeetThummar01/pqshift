"""Agrees a fresh session key with a partner bank using P-256 key exchange.

The three messages run inside a mutually authenticated TLS connection:
    message, state = initiate()      # our side
    reply, key = respond(message)    # partner side
    key = complete(state, reply)     # our side, same key
"""

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def _public_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _derive(shared_secret: bytes, message: bytes, reply: bytes) -> bytes:
    """Bind the key to both messages, so changing either one gives a different key."""
    transcript = hashes.Hash(hashes.SHA256())
    transcript.update(len(message).to_bytes(4, "big") + message + reply)
    return HKDF(
        hashes.SHA256(), 32, salt=transcript.finalize(), info=b"northgate interbank v1"
    ).derive(shared_secret)


def initiate() -> tuple[bytes, object]:
    """Start a session. Send the message to the partner and keep the state private."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    return _public_bytes(private_key), private_key


def respond(message: bytes) -> tuple[bytes, bytes]:
    """Answer a partner's message. Returns (reply to send, 32-byte session key)."""
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), message)
    private_key = ec.generate_private_key(ec.SECP256R1())
    reply = _public_bytes(private_key)
    return reply, _derive(private_key.exchange(ec.ECDH(), peer), message, reply)


def complete(state: object, reply: bytes) -> bytes:
    """Finish a session and return the same 32-byte key the partner has."""
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), reply)
    return _derive(state.exchange(ec.ECDH(), peer), _public_bytes(state), reply)
