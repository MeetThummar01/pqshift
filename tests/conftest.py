import sys
from pathlib import Path

import pytest

from pqshift import ai, config

ROOT = Path(__file__).resolve().parent.parent

RSA_VAULT = '''\
"""Encrypts notes with RSA."""

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def _oaep():
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def seal(key, note: bytes) -> bytes:
    return key.public_key().encrypt(note, _oaep())


def open_(key, sealed: bytes) -> bytes:
    return key.decrypt(sealed, _oaep())
'''

PQC_VAULT = '''\
"""Encrypts notes with ML-KEM-768 and AES-GCM."""

import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mlkem
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def _derive(secret):
    return HKDF(hashes.SHA256(), 32, salt=None, info=b"notes v2").derive(secret)


def new_key():
    return mlkem.MLKEM768PrivateKey.generate()


def seal(key, note: bytes) -> bytes:
    secret, wrapped = key.public_key().encapsulate()
    nonce = os.urandom(12)
    return wrapped + nonce + AESGCM(_derive(secret)).encrypt(nonce, note, None)


def open_(key, sealed: bytes) -> bytes:
    secret = key.decapsulate(sealed[:1088])
    return AESGCM(_derive(secret)).decrypt(sealed[1088:1100], sealed[1100:], None)
'''

VAULT_TEST = """\
from app import vault


def test_round_trip():
    key = vault.new_key()
    assert vault.open_(key, vault.seal(key, b"hello")) == b"hello"
"""

SETTINGS = """\
[project]
source = ["app"]
test_command = ["{python}", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

[policy]
quantum_year = 2035
migration_years = 2

[[asset]]
path = "app/vault.py"
data = "Customer notes"
sensitivity = "confidential"
protect_years = 10
exposure = "internal"
stored = false
owner = "Support"
"""


@pytest.fixture(autouse=True)
def _own_settings(tmp_path_factory, monkeypatch):
    """Tests must not read or change the AI this person chose."""
    path = tmp_path_factory.mktemp("settings") / "settings.json"
    monkeypatch.setattr(ai, "settings_path", lambda: path)


@pytest.fixture
def project(tmp_path):
    """A tiny project with one RSA file and one quick test."""
    (tmp_path / "app").mkdir()
    (tmp_path / "app/__init__.py").touch()
    (tmp_path / "app/vault.py").write_bytes(RSA_VAULT.encode())
    (tmp_path / "test_vault.py").write_text(VAULT_TEST)
    (tmp_path / "pytest.ini").write_text("[pytest]\npythonpath = .\n")
    (tmp_path / "pqshift.toml").write_text(SETTINGS)
    return config.load(tmp_path)


def reply(code: str) -> dict:
    return {"code": code, "summary": "Moved to ML-KEM.", "look_closely_at": ["The key"], "before_release": []}
