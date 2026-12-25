"""Wrote legacy_records.json with the bank's original RSA and ECC code.

Kept to show where the file came from. Don't run it after an upgrade: the point of
the fixture is that it was made by the old code.
"""

import json
from pathlib import Path

from bank.audit import AuditTrail
from bank.card_vault import CardVault
from bank.keyring import Keyring
from bank.kyc import KycStore
from bank.payments import PaymentSigner
from bank.statements import StatementArchive

keyring = Keyring()
trail = AuditTrail(keyring)
trail.append("login", {"customer": "amara"})
trail.append("transfer", {"id": 1, "amount": 500})
records = {
    "card": CardVault(keyring).store("4000001234567899"),
    "kyc": KycStore(keyring).seal("amara", b"passport scan"),
    "statement": StatementArchive(keyring).seal("NG-1001", "opening balance 250000"),
    "payment": PaymentSigner(keyring).sign({"id": 1, "from": "NG-1001", "to": "NG-1002", "amount": 500}),
    "audit": trail.entries,
}
Path(__file__).with_name("fixtures").joinpath("legacy_records.json").write_text(
    json.dumps({"keyring": keyring.export(), "records": records}, indent=2), encoding="utf-8"
)
