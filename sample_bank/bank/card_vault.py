"""Stores card numbers. Each number is encrypted directly with an RSA public key."""

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from bank.encoding import b64, unb64
from bank.keyring import Keyring

PURPOSE = "card-vault"
ALG = "RSA-OAEP-2048"


def _create_key() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _oaep() -> padding.OAEP:
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


class CardVault:
    def __init__(self, keyring: Keyring):
        self._keyring = keyring

    def store(self, card_number: str) -> dict:
        """Encrypt a card number and return the record to save."""
        kid, pem = self._keyring.active(PURPOSE, ALG, _create_key)
        public_key = serialization.load_pem_private_key(pem, password=None).public_key()
        return {
            "alg": ALG,
            "kid": kid,
            "last4": card_number[-4:],
            "ciphertext": b64(public_key.encrypt(card_number.encode(), _oaep())),
        }

    def reveal(self, record: dict) -> str:
        """Decrypt a saved record. Raises InvalidTag if it was altered."""
        if record["alg"] != ALG:
            raise ValueError(f"unsupported algorithm: {record['alg']}")
        private_key = serialization.load_pem_private_key(
            self._keyring.get(record["kid"], PURPOSE), password=None
        )
        try:
            card_number = private_key.decrypt(unb64(record["ciphertext"]), _oaep()).decode()
        except ValueError as error:
            raise InvalidTag from error
        if card_number[-4:] != record["last4"]:
            raise InvalidTag
        return card_number
