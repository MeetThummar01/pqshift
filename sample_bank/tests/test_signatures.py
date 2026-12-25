"""Payments, audit entries and login tokens must be impossible to alter unnoticed."""

import json

from bank import audit, payments, sessions
from bank.audit import AuditTrail
from bank.encoding import b64, canonical, unb64
from bank.keyring import Keyring
from bank.payments import PaymentSigner
from bank.sessions import SessionTokens
from tests.conftest import altered

PAYMENT = {"id": 7, "from": "NG-1001", "to": "NG-1002", "amount": 500}


def test_payment_round_trip(keyring):
    signer = PaymentSigner(keyring)
    assert signer.verify(json.loads(json.dumps(signer.sign(PAYMENT))))


def test_altered_payment_is_rejected(keyring):
    signer = PaymentSigner(keyring)
    signed = signer.sign(PAYMENT)
    assert not signer.verify({**signed, "instruction": {**PAYMENT, "amount": 5000}})
    fields = {k: v for k, v in signed.items() if isinstance(v, str)}
    for field, changed in altered(fields):
        assert not signer.verify({**signed, **changed}), field


def test_payment_from_another_bank_is_rejected(keyring):
    other = PaymentSigner(Keyring())
    ours = PaymentSigner(keyring).sign(PAYMENT)
    assert not other.verify({**ours, "kid": other.sign(PAYMENT)["kid"]})


def test_payments_and_audit_from_before_the_upgrade_still_verify(legacy):
    keyring, records = legacy
    signer = PaymentSigner(keyring)
    assert signer.verify(records["payment"])
    assert not signer.verify({**records["payment"], "instruction": PAYMENT})
    assert signer.sign(PAYMENT)["alg"] == payments.ALG

    trail = AuditTrail(keyring, records["audit"])
    assert trail.verify()
    assert trail.append("login", {"customer": "tomas"})["alg"] == audit.ALG
    assert trail.verify()
    trail.entries[0] = {**trail.entries[0], "body": {**trail.entries[0]["body"], "event": "logout"}}
    assert not trail.verify()


def test_audit_trail_detects_edits_removals_and_reordering(keyring):
    trail = AuditTrail(keyring)
    for number in range(3):
        trail.append("transfer", {"id": number})
    entries = trail.entries
    assert trail.verify()
    edited = {**entries[1], "body": {**entries[1]["body"], "detail": {"id": 99}}}
    assert not AuditTrail(keyring, [entries[0], edited, entries[2]]).verify()
    assert not AuditTrail(keyring, [entries[0], entries[2]]).verify()
    assert not AuditTrail(keyring, [entries[1], entries[0], entries[2]]).verify()


def test_session_token_expires(keyring):
    tokens = SessionTokens(keyring)
    token = tokens.issue("amara", now=1000)
    assert tokens.customer(token, now=1000 + 14 * 60) == "amara"
    assert tokens.customer(token, now=1000 + 16 * 60) is None


def test_forged_session_tokens_are_rejected(keyring):
    tokens = SessionTokens(keyring)
    header, claims, signature = tokens.issue("amara").split(".")
    forged = b64(canonical({**json.loads(unb64(claims)), "sub": "tomas"}))
    unsigned = b64(canonical({**json.loads(unb64(header)), "alg": "none"}))
    for token in (
        f"{header}.{forged}.{signature}", f"{unsigned}.{claims}.", f"{header}.{claims}.",
        f"{header}.{claims}.!!", "a.b.c", "nonsense", "",
    ):
        assert tokens.customer(token) is None, token
    assert SessionTokens(Keyring()).customer(f"{header}.{claims}.{signature}") is None
    assert json.loads(unb64(header))["alg"] == sessions.ALG
