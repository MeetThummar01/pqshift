import json
from pathlib import Path

import pytest

from bank.keyring import Keyring


@pytest.fixture
def keyring():
    return Keyring()


@pytest.fixture
def legacy():
    """Records and keys saved before any upgrade, by the original RSA and ECC code."""
    path = Path(__file__).with_name("fixtures") / "legacy_records.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    return Keyring(saved["keyring"]), saved["records"]


def altered(record: dict):
    """Yield copies of a record, each with one character of one text field changed."""
    for field, value in record.items():
        middle = len(value) // 2
        swapped = "A" if value[middle] != "A" else "B"
        yield field, {**record, field: value[:middle] + swapped + value[middle + 1 :]}
