from datetime import date
import textwrap

import pytest

from pqshift import config


def _write_toml(tmp_path, extra: str = "") -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    body = textwrap.dedent(
        """\
        [project]
        name = "demo"
        source = ["."]
        """
    )
    if extra:
        text = textwrap.dedent(extra)
        if text.lstrip().startswith("["):
            body += "\n" + text
        else:
            body = text + "\n" + body
    (tmp_path / "pqshift.toml").write_text(body, encoding="utf-8")


def test_milestones_defaults_to_rbi_proposed_dates(tmp_path):
    _write_toml(tmp_path)
    project = config.load(tmp_path)
    assert project.milestones.priority_deadline == date(2028, 12, 31)
    assert project.milestones.final_deadline == date(2029, 12, 31)


def test_milestones_accepts_custom_iso_dates(tmp_path):
    _write_toml(
        tmp_path,
        """\
        [milestones]
        priority_deadline = "2027-06-30"
        final_deadline = "2029-03-31"
        """,
    )
    project = config.load(tmp_path)
    assert project.milestones.priority_deadline == date(2027, 6, 30)
    assert project.milestones.final_deadline == date(2029, 3, 31)


@pytest.mark.parametrize(
    "snippet, message",
    [
        ('milestones = "bad"\n', "[milestones] must be a table."),
        ('[milestones]\nextra = "2028-01-01"\n', "[milestones] has an unknown setting"),
        ('[milestones]\npriority_deadline = 20281231\n', "milestones.priority_deadline"),
        ('[milestones]\npriority_deadline = "2028-13-40"\n', "milestones.priority_deadline"),
        ('[milestones]\nfinal_deadline = "not-a-date"\n', "milestones.final_deadline"),
        (
            '[milestones]\npriority_deadline = "2030-01-01"\nfinal_deadline = "2029-12-31"\n',
            "priority_deadline",
        ),
    ],
)
def test_milestones_rejects_invalid_config(tmp_path, snippet, message):
    _write_toml(tmp_path, snippet)
    with pytest.raises(config.ConfigError, match=message.replace("[", "\\[").replace("]", "\\]")):
        config.load(tmp_path)


def _ranked_item(path: str, score_band_target: str, legacy_only: bool = False):
    from pqshift import ranking
    from pqshift.config import Asset, Policy
    from pqshift.scanner import Finding, Site

    # Craft asset/finding combinations that deterministically land in Fix now (>=75), Fix next (50-74), or Plan (<50).
    presets = {
        "Fix now": ("restricted", 20, "external", "critical"),      # 40 + 35 + 15 + 10 = 100
        "Fix next": ("confidential", 10, "partner", "high"),       # 28 + 21 + 12 + 8 = 69
        "Plan": ("internal", 0, "internal", "low"),                # 14 + 0 + 5 + 2 = 21
    }
    sensitivity, protect_years, exposure, severity = presets[score_band_target]
    site = Site(
        path=path,
        findings=[Finding(path, 1, "r", "RSA", "kem", severity, "msg", "rsa.generate_private_key()")],
        algorithms=["RSA"],
        roles=["encryption"],
        legacy_only=legacy_only,
    )
    asset = Asset(path=path, data=path, sensitivity=sensitivity, protect_years=protect_years, exposure=exposure, stored=True, owner="Team")
    item = ranking.score(site, asset, Policy(), year=2026)
    assert item.band == score_band_target
    return item


@pytest.mark.parametrize(
    "today, legacy_only, approved, expected_status",
    [
        (date(2026, 12, 26), True, (), "Done"),
        (date(2026, 12, 26), False, ("bank/kyc.py",), "Done"),
        (date(2026, 12, 31), False, (), "On track"),   # 2028-12-31 is 731 days away >= 2 * 365 (730)
        (date(2027, 1, 2), False, (), "At risk"),     # 729 days away < 730
        (date(2029, 1, 1), False, (), "Overdue"),     # -1 days left
    ],
)
def test_milestones_statuses_for_priority_deadline(tmp_path, today, legacy_only, approved, expected_status):
    from pqshift import milestones

    _write_toml(tmp_path)
    project = config.load(tmp_path)
    ranked = [
        _ranked_item("bank/kyc.py", "Fix now", legacy_only=legacy_only),
        _ranked_item("bank/payments.py", "Fix next"),
    ]
    result = milestones.evaluate(project, ranked, approved_paths=approved, today=today)
    assert result["proposal"] is True
    assert "proposal" in result["notice"].lower()
    assert "not final" in result["notice"].lower()
    prio, final = result["items"]
    assert prio["key"] == "priority"
    assert prio["deadline"] == "2028-12-31"
    assert prio["total"] == 1
    assert prio["status"] == expected_status
    assert prio["days_left"] == (date(2028, 12, 31) - today).days
    assert final["key"] == "final"
    assert final["deadline"] == "2029-12-31"
    assert final["total"] == 1
    assert final["upgraded"] == 0
    assert final["remaining"] == 1


def test_milestones_counts_clean_approved_files_in_final_adoption(tmp_path):
    from pqshift import milestones

    _write_toml(tmp_path)
    project = config.load(tmp_path)
    ranked = [_ranked_item("bank/kyc.py", "Fix now")]
    result = milestones.evaluate(project, ranked, approved_paths={"bank/clean.py"}, today=date(2026, 12, 26))
    prio, final = result["items"]
    assert prio["total"] == 1 and prio["remaining"] == 1
    assert final["total"] == 1 and final["upgraded"] == 1 and final["remaining"] == 0
    assert final["status"] == "Done"


def test_plan_markdown_includes_proposed_rbi_milestones_section(tmp_path):
    from pqshift import plan
    from pqshift.scanner import Report

    _write_toml(tmp_path)
    project = config.load(tmp_path)
    ranked = [
        _ranked_item("bank/kyc.py", "Fix now"),
        _ranked_item("bank/payments.py", "Fix next"),
    ]
    report = Report(sites=[r.site for r in ranked], files=2, seconds=0.5)
    md = plan.write(project, ranked, report, today=date(2026, 12, 26))
    assert "Proposed RBI milestones (not final rules)" in md
    assert "They are not final rules." in md
    assert "2028-12-31" in md
    assert "2029-12-31" in md
    assert "High-priority systems" in md
    assert "Wider adoption" in md
    assert "On track" in md


def test_cli_scan_shows_proposed_milestones_notice_and_statuses(capsys):
    from pqshift import cli
    from conftest import ROOT

    code = cli.main(["scan", str(ROOT / "sample_bank"), "--ai", "off"])
    assert code == 0
    out = capsys.readouterr().out
    assert "They are not final rules." in out
    assert "2028-12-31" in out
    assert "2029-12-31" in out
    assert "High-priority systems" in out
    assert "Wider adoption" in out


def test_api_state_includes_milestones_shape_and_ui_avoids_innerhtml(project):
    import time
    from pqshift.web import app as web_app
    from conftest import ROOT

    app = web_app.create_app(ai="off")
    client = app.test_client()
    empty_state = client.get("/api/state").get_json()
    assert "milestones" in empty_state
    assert empty_state["milestones"] is None

    headers = {"X-Pqshift-Token": app.config["TOKEN"]}
    assert client.post("/api/open", json={"target": str(project.root)}, headers=headers).status_code == 202
    for _ in range(300):
        if not client.get("/api/jobs").get_json()["opening"]["running"]:
            break
        time.sleep(0.05)

    data = client.get("/api/state").get_json()
    ms = data["milestones"]
    assert ms["proposal"] is True
    assert "proposal" in ms["notice"].lower()
    assert "not final" in ms["notice"].lower()
    assert [entry["key"] for entry in ms["items"]] == ["priority", "final"]
    for entry in ms["items"]:
        for key in ("label", "scope", "deadline", "total", "upgraded", "remaining", "days_left", "status"):
            assert key in entry

    js = {file.name: file.read_text(encoding="utf-8") for file in (ROOT / "pqshift" / "web" / "static").glob("*.js")}
    assert {"app.js", "dom.js", "steps.js", "ai.js", "card.js", "you.js", "work.js", "status.js", "sheet.js", "diff.js"} <= set(js)
    for text in js.values():  # code and AI text must never be parsed as HTML
        assert not any(way in text for way in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"))
    assert 'id: "milestones"' in js["status.js"] and "ms.notice" in js["status.js"]
