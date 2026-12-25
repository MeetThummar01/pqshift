"""Seals archived account statements with an ephemeral P-256 key exchange and AES-GCM."""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from bank.encoding import b64, unb64
from bank.keyring import Keyring

PURPOSE = "statements"
ALG = "ECDH-P256+A256GCM"


def _create_key() -> bytes:
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _derive(shared_secret: bytes) -> bytes:
    return HKDF(hashes.SHA256(), 32, salt=None, info=b"northgate statements v1").derive(shared_secret)


class StatementArchive:
    def __init__(self, keyring: Keyring):
        self._keyring = keyring

    def seal(self, account_id: str, statement: str) -> dict:
        """Encrypt a statement so it only opens for the same account."""
        kid, pem = self._keyring.active(PURPOSE, ALG, _create_key)
        archive_key = serialization.load_pem_private_key(pem, password=None).public_key()
        ephemeral = ec.generate_private_key(ec.SECP256R1())
        key = _derive(ephemeral.exchange(ec.ECDH(), archive_key))
        nonce = os.urandom(12)
        return {
            "alg": ALG,
            "kid": kid,
            "account_id": account_id,
            "ephemeral": b64(
                ephemeral.public_key().public_bytes(
                    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
                )
            ),
            "nonce": b64(nonce),
            "ciphertext": b64(AESGCM(key).encrypt(nonce, statement.encode(), account_id.encode())),
        }

    def open(self, record: dict) -> str:
        """Decrypt a statement. Raises InvalidTag if any part was altered."""
        if record["alg"] != ALG:
            raise ValueError(f"unsupported algorithm: {record['alg']}")
        private_key = serialization.load_pem_private_key(
            self._keyring.get(record["kid"], PURPOSE), password=None
        )
        try:
            ephemeral = ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), unb64(record["ephemeral"])
            )
        except ValueError as error:
            raise InvalidTag from error
        key = _derive(private_key.exchange(ec.ECDH(), ephemeral))
        return (
            AESGCM(key)
            .decrypt(unb64(record["nonce"]), unb64(record["ciphertext"]), record["account_id"].encode())
            .decode()
        )
