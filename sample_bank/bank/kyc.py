"""Encrypts identity documents: AES-GCM for the file, RSA to wrap the AES key."""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from bank.encoding import b64, unb64
from bank.keyring import Keyring

PURPOSE = "kyc"
ALG = "RSA-OAEP-3072+A256GCM"


def _create_key() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _oaep() -> padding.OAEP:
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


class KycStore:
    def __init__(self, keyring: Keyring):
        self._keyring = keyring

    def seal(self, customer_id: str, document: bytes) -> dict:
        """Encrypt a document so it only opens for the same customer."""
        kid, pem = self._keyring.active(PURPOSE, ALG, _create_key)
        public_key = serialization.load_pem_private_key(pem, password=None).public_key()
        data_key, nonce = AESGCM.generate_key(256), os.urandom(12)
        return {
            "alg": ALG,
            "kid": kid,
            "customer_id": customer_id,
            "wrapped_key": b64(public_key.encrypt(data_key, _oaep())),
            "nonce": b64(nonce),
            "ciphertext": b64(AESGCM(data_key).encrypt(nonce, document, customer_id.encode())),
        }

    def open(self, record: dict) -> bytes:
        """Decrypt a document. Raises InvalidTag if any part was altered."""
        if record["alg"] != ALG:
            raise ValueError(f"unsupported algorithm: {record['alg']}")
        private_key = serialization.load_pem_private_key(
            self._keyring.get(record["kid"], PURPOSE), password=None
        )
        try:
            data_key = private_key.decrypt(unb64(record["wrapped_key"]), _oaep())
        except ValueError as error:
            raise InvalidTag from error
        return AESGCM(data_key).decrypt(
            unb64(record["nonce"]), unb64(record["ciphertext"]), record["customer_id"].encode()
        )
