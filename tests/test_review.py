import json
import time

import pytest

from pqshift import ai, cli, drafter, review, scanner
from pqshift.web import app as web

from conftest import PQC_VAULT, RSA_VAULT, reply


@pytest.fixture
def saved(project):
    """A project with one draft that passed its checks."""
    tested = project.with_tests(True)
    site = scanner.scan(tested)[0]
    draft = drafter.write_draft(tested, site, RSA_VAULT, lambda q: reply(PQC_VAULT), "test")
    reviews = review.Reviews(tested)
    return tested, reviews, reviews.save(site, RSA_VAULT, draft)


def current(project):
    return (project.root / "app/vault.py").read_bytes().decode()


def test_approval_applies_the_draft_and_records_who(saved):
    project, reviews, record = saved
    assert current(project) == RSA_VAULT
    reviews.approve(record["id"], " Priya ", record["after_sha256"])
    assert current(project) == PQC_VAULT
    assert scanner.scan(project) == []
    entries, intact = reviews.history()
    assert intact and [(e["event"], e["by"]) for e in entries] == [("draft saved", "pqshift"), ("approved and applied", "Priya")]
    with pytest.raises(review.ReviewError, match="approved"):
        reviews.approve(record["id"], "Priya", record["after_sha256"])


def test_nothing_is_applied_without_a_name_or_the_reviewed_code(saved):
    project, reviews, record = saved
    with pytest.raises(review.ReviewError, match="name"):
        reviews.approve(record["id"], "  ", record["after_sha256"])
    with pytest.raises(review.ReviewError, match="not the one you reviewed"):
        reviews.approve(record["id"], "Priya", "0" * 64)
    path = reviews.drafts_dir / f"{record['id']}.json"
    path.write_text(json.dumps({**record, "after": PQC_VAULT + "\n# swapped\n"}))
    with pytest.raises(review.ReviewError, match="not the one you reviewed"):
        reviews.approve(record["id"], "Priya", record["after_sha256"])
    assert current(project) == RSA_VAULT


def test_nothing_is_applied_if_the_source_changed(saved):
    project, reviews, record = saved
    (project.root / "app/vault.py").write_bytes((RSA_VAULT + "# newer\n").encode())
    with pytest.raises(review.ReviewError, match="has changed"):
        reviews.approve(record["id"], "Priya", record["after_sha256"])
    assert current(project).endswith("# newer\n")


def test_approval_tests_again_and_stops_if_another_file_broke_it(saved):
    project, reviews, record = saved
    (project.root / "test_vault.py").write_text("def test_no():\n    assert False\n")
    with pytest.raises(review.ReviewError, match="Nothing was changed"):
        reviews.approve(record["id"], "Priya", record["after_sha256"])
    assert current(project) == RSA_VAULT
    assert reviews.get(record["id"])["status"] == "failed"


def test_failed_drafts_cannot_be_approved(project):
    site = scanner.scan(project)[0]
    draft = drafter.write_draft(project, site, RSA_VAULT, lambda p: reply(RSA_VAULT), "test")
    reviews = review.Reviews(project)
    record = reviews.save(site, RSA_VAULT, draft)
    with pytest.raises(review.ReviewError, match="failed"):
        reviews.approve(record["id"], "Priya", record["after_sha256"])


def test_windows_line_endings_are_kept(project):
    windows = RSA_VAULT.replace("\n", "\r\n")
    (project.root / "app/vault.py").write_bytes(windows.encode())
    site, reviews = scanner.scan(project)[0], review.Reviews(project)
    draft = drafter.write_draft(project, site, windows, lambda p: reply(PQC_VAULT), "test")
    record = reviews.save(site, windows, draft)
    reviews.approve(record["id"], "Priya", record["after_sha256"])
    assert current(project) == PQC_VAULT.replace("\n", "\r\n")


def test_editing_the_log_is_noticed(saved):
    project, reviews, record = saved
    reviews.reject(record["id"], "Priya", "Wrong info string")
    text = reviews.log_path.read_text()
    reviews.log_path.write_text(text.replace('"ready"', '"failed"', 1))
    assert not reviews.history()[1]


def test_the_command_line_needs_a_person(saved, capsys, monkeypatch):
    project, _, record = saved
    monkeypatch.setattr("sys.stdin", open(project.root / "pytest.ini"))
    assert cli.main(["approve", str(project.root), record["id"], "--by", "Priya"]) == 1
    assert "person at the keyboard" in capsys.readouterr().err
    assert current(project) == RSA_VAULT


def test_the_page_drafts_rejects_and_approves(project, monkeypatch):
    prompts = []

    def ask(question):
        prompts.append(question.prompt)
        if "protects" in question.schema.get("properties", {}).get("files", {}).get("items", {}).get("properties", {}):
            return {
                "files": [{
                    "path": "app/vault.py",
                    "protects": "Customer notes",
                    "sensitivity": "confidential",
                    "protect_years": 10,
                    "exposure": "internal",
                    "stored": False,
                    "action": "fix_in_code",
                    "waiting_on": "",
                    "step": "Replace RSA with ML-KEM-768.",
                }]
            }
        return reply(PQC_VAULT)

    st = ai.AIStatus("test", "Test AI", True, True)
    monkeypatch.setattr(ai, "resolve", lambda name="auto": (st, "test", ask))
    app = web.create_app()
    client = app.test_client()
    headers = {"X-Pqshift-Token": app.config["TOKEN"]}

    def post(url, **body):
        return client.post(url, json=body, headers=headers)

    assert post("/api/open", target=str(project.root)).status_code == 202
    for _ in range(300):
        if not client.get("/api/jobs").get_json()["opening"]["running"]:
            break
        time.sleep(0.05)

    def draft():
        assert post("/api/draft", path="app/vault.py", run_tests=True).status_code == 202
        for _ in range(300):
            if not client.get("/api/jobs").get_json()["jobs"]["app/vault.py"]["running"]:
                break
            time.sleep(0.05)
        return client.get("/api/state").get_json()["items"][0]["draft"]

    first = draft()
    assert first["status"] == "ready" and "+    return mlkem.MLKEM768PrivateKey.generate()" in first["diff"]
    assert post("/api/reject", draft=first["id"], reviewer="Priya", reason="").status_code == 409
    assert post("/api/reject", draft=first["id"], reviewer="Priya", reason="Bind the key id").status_code == 200
    second = draft()
    assert "Bind the key id" in prompts[-1]
    assert post("/api/approve", draft=second["id"], reviewer="Priya", sha256=second["after_sha256"]).status_code == 200
    assert current(project) == PQC_VAULT
    assert client.get("/api/state").get_json()["items"][0]["upgraded"]


def test_other_sites_cannot_use_the_page(project):
    client = web.create_app(project).test_client()
    assert client.get("/").status_code == 200
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/draft", json={"path": "app/vault.py"}).status_code == 403
    assert client.post("/api/draft", json={"path": "app/vault.py"}, headers={"X-Pqshift-Token": "é"}).status_code == 403
