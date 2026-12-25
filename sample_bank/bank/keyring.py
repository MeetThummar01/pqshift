"""Holds the bank's private keys, grouped by purpose and algorithm.

Every stored record names the key that protects it (`kid`), so a purpose can move
to a new algorithm while older records stay readable with their original key.
A real bank would back this with an HSM. This one keeps PEM text in memory.
"""

import secrets
from collections.abc import Callable


class Keyring:
    def __init__(self, entries: dict[str, dict[str, str]] | None = None):
        self._entries = dict(entries or {})

    def active(self, purpose: str, alg: str, create: Callable[[], bytes]) -> tuple[str, bytes]:
        """Return (kid, private key PEM) for this purpose and algorithm, creating it once."""
        for kid, entry in self._entries.items():
            if entry["purpose"] == purpose and entry["alg"] == alg:
                return kid, entry["pem"].encode()
        kid = f"{purpose}-{secrets.token_hex(4)}"
        pem = create()
        self._entries[kid] = {"purpose": purpose, "alg": alg, "pem": pem.decode()}
        return kid, pem

    def get(self, kid: str, purpose: str) -> bytes:
        """Return the private key PEM for `kid`. Raises KeyError if it belongs to another purpose."""
        entry = self._entries[kid]
        if entry["purpose"] != purpose:
            raise KeyError(kid)
        return entry["pem"].encode()

    def export(self) -> dict[str, dict[str, str]]:
        return dict(self._entries)
