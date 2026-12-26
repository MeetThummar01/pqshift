import pytest

from pqshift import checks
from pqshift.scanner import Site

from conftest import PQC_VAULT, RSA_VAULT

SITE = Site("app/vault.py", [], ["RSA"], ["encryption"])


def last(project, code):
    return checks.run_all(project.with_tests(True), SITE, RSA_VAULT, code)[-1]


def test_a_good_draft_passes_every_check_and_leaves_the_project_alone(project):
    results = checks.run_all(project.with_tests(True), SITE, RSA_VAULT, PQC_VAULT)
    assert len(results) == 6 and all(r.passed for r in results), results
    assert (project.root / "app/vault.py").read_text() == RSA_VAULT


LEGACY = '''

def _legacy_{name}(key, data):
    from cryptography.hazmat.primitives.asymmetric import padding
    return key.{call}(data, padding.OAEP(None, None, None))
'''


@pytest.mark.parametrize(
    "code, check, detail",
    [
        ("def broken(:", "valid Python", ""),
        (PQC_VAULT.replace("def seal(key, note", "def seal(note, key"), "still call it", "seal"),
        (PQC_VAULT.replace("def open_", "def unseal"), "still call it", "open_"),
        (PQC_VAULT + "\nimport subprocess\n", "unexpected imports", "subprocess"),
        (PQC_VAULT + "\nos.system('x')\n", "unexpected imports", "os.system"),
        (PQC_VAULT + "\nimport os as o\n", "unexpected imports", "renames os"),
        (PQC_VAULT + "\nfrom os import environ\n", "unexpected imports", "os.environ"),
        (PQC_VAULT + "\nopen('x')\n", "unexpected imports", "open()"),
        (PQC_VAULT + "\n().__class__\n", "unexpected imports", "__class__"),
        (RSA_VAULT, "no longer protect", "rsa.generate_private_key"),
        (RSA_VAULT + "\n# MLKEM768PrivateKey encapsulate decapsulate\n", "no longer protect", "never calls encapsulate"),
        (PQC_VAULT.replace("768", "1024"), "no longer protect", "ML-KEM-1024 instead of ML-KEM-768"),
        (PQC_VAULT + LEGACY.format(name="seal", call="encrypt"), "no longer protect", "may only decrypt or verify"),
    ],
)
def test_bad_drafts_are_refused_before_any_of_their_code_runs(project, monkeypatch, code, check, detail):
    monkeypatch.setattr(checks, "check_tests", lambda *a: pytest.fail("ran the draft"))
    result = last(project, code)
    assert not result.passed
    assert check in result.name
    assert detail in result.detail


def test_legacy_code_may_still_decrypt(project):
    assert last(project, PQC_VAULT + LEGACY.format(name="open", call="decrypt")).passed


def test_a_draft_that_breaks_the_tests_is_refused(project):
    result = last(project, PQC_VAULT.replace("return AESGCM(_derive(secret)).decrypt", "return b'' and AESGCM(_derive(secret)).decrypt"))
    assert not result.passed
    assert "tests pass" in result.name and "test_round_trip" in result.detail


def test_secrets_in_the_environment_are_hidden_from_the_tests(project, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    (project.root / "test_env.py").write_text(
        "import os\ndef test_env():\n    assert 'ANTHROPIC_API_KEY' not in os.environ\n"
    )
    assert checks.run_tests(project.with_tests(True), "app/vault.py").passed


def test_run_tests_stays_off_when_not_allowed(project):
    result = checks.run_all(project, SITE, RSA_VAULT, PQC_VAULT)[-1]
    assert result.passed is None and "allow it" in result.detail


def test_check_safe_blocks_indirect_aliasing_and_check_replacement_handles_type_hints(project):
    assert not checks.check_safe(RSA_VAULT, PQC_VAULT + "\nf = eval\nf('1')\n").passed
    assert not checks.check_safe(RSA_VAULT, PQC_VAULT + "\n(lambda g: g('os'))(__import__)\n").passed
    assert not checks.check_safe(RSA_VAULT, PQC_VAULT + "\nbreakpoint()\n").passed
    assert not checks.check_safe(RSA_VAULT, PQC_VAULT + "\nx: object = os\nx.system('id')\n").passed
    assert not checks.check_safe(RSA_VAULT, PQC_VAULT + "\npack = (os,)\n").passed

    hinted = (
        "from cryptography.hazmat.primitives.asymmetric import mlkem, rsa\n"
        "def new_key():\n    return mlkem.MLKEM768PrivateKey.generate()\n"
        "def seal(key: mlkem.MLKEM768PrivateKey | rsa.RSAPrivateKey, note: bytes) -> bytes:\n"
        "    s, ct = key.public_key().encapsulate()\n    return ct + s + note\n"
    )
    assert checks.check_replacement(project, SITE, hinted).passed

    sig_site = Site("app/sign.py", [], ["RSA"], ["signature"])
    fake_sig = "def verify(k, m, s):\n    return k.verify(s, m)\n"
    assert not checks.check_replacement(project, sig_site, fake_sig).passed

    dh_legacy = PQC_VAULT + "\ndef _legacy_dh():\n    return dh.generate_parameters(2, 2048)\n"
    assert not checks.check_replacement(project, SITE, dh_legacy).passed


def test_check_interface_tracks_annotated_constants():
    before = "ALG: str = 'RSA'\nTIMEOUT: int = 5\n_SECRET: str = 'x'\ndef f(x): return x\n"

    removed = checks.check_interface("ALG: str = 'RSA'\nTIMEOUT: int = 5\ndef f(x): return x\n", "def f(x): return x\n")
    assert not removed.passed
    assert "ALG" in removed.detail and "TIMEOUT" in removed.detail

    renamed = checks.check_interface(before, "ALG: str = 'ML-DSA'\nWAIT: int = 5\ndef f(x): return x\n")
    assert not renamed.passed
    assert "TIMEOUT" in renamed.detail and "ALG" not in renamed.detail

    unchanged = checks.check_interface(before, "ALG: str = 'ML-DSA'\nTIMEOUT: int = 10\ndef f(x): return x\n")
    assert unchanged.passed
    assert "3 public names" in unchanged.detail
