"""Choosing between Antigravity and Claude, and signing in to Claude, against a stand-in for Claude Code."""

import json
import shutil
import sys
import time

import pytest

from pqshift import ai, antigravity, claude, claude_login, cli
from pqshift.web import app as web

# Prints what Claude Code 2.1.358 prints, and keeps asking when the code is incomplete.
FAKE_CLAUDE = '''\
import json, os, sys
from pathlib import Path

signed_in = Path(__file__).with_name("signed-in")
if sys.argv[1:] == ["auth", "status"]:
    if os.environ.get("FAKE_CLAUDE") == "old":
        sys.exit("error: unknown command 'auth'")
    print(json.dumps({"loggedIn": signed_in.exists(), "email": "dev@bank.example"}))
    sys.exit(0 if signed_in.exists() else 1)
assert sys.argv[1:] == ["auth", "login"], sys.argv
print("Opening browser to sign in\\nIf the browser didn't open, visit:")
print("https://claude.ai/oauth/authorize?abc")
print("Paste code here if prompted > ", end="", flush=True)
for line in sys.stdin:
    if "#" not in line:
        print("That doesn't look like the full code. Copy all of it, including the # in the middle.", flush=True)
    elif line.strip() == "good#code":
        signed_in.touch()
        sys.exit(0)
    else:
        print("Couldn't log in: That code wasn't accepted. Sign in again to get a new code.", flush=True)
        sys.exit(1)
'''


def status(provider="antigravity", logged_in=True):
    return ai.AIStatus(provider, provider, True, logged_in, message="" if logged_in else "Sign in first.")


@pytest.fixture(autouse=True)
def _no_real_ai(monkeypatch):
    """Neither AI is there unless a test adds it."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(antigravity, "probe", lambda: status(logged_in=False))
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda cmd, **kw: None if cmd == "claude" else real(cmd, **kw))


@pytest.fixture
def fake_claude(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("claude")
    script = folder / "claude.py"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    if sys.platform == "win32":
        shim = folder / "claude.cmd"
        shim.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        shim = folder / "claude"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        shim.chmod(0o755)
    others = shutil.which
    monkeypatch.setattr(shutil, "which", lambda cmd, **kw: str(shim) if cmd == "claude" else others(cmd, **kw))
    return folder


class Page:
    def __init__(self, **options):
        self.app = web.create_app(**options)
        self.client = self.app.test_client()

    def post(self, url, **body):
        return self.client.post(url, json=body, headers={"X-Pqshift-Token": self.app.config["TOKEN"]})

    def wait(self, ready):
        for _ in range(200):
            jobs = self.client.get("/api/jobs").get_json()
            if ready(jobs):
                return jobs
            time.sleep(0.05)
        raise AssertionError(jobs)

    def ai(self):
        """(chosen, in use, standing in for)"""
        now = self.client.get("/api/state").get_json()["ai"]
        return *(next((p["id"] for p in now["providers"] if p[key]), "") for key in ("chosen", "in_use")), now["standing_in_for"]


def test_antigravity_is_first_until_someone_chooses_claude(monkeypatch):
    signed_in = {"antigravity": True, "claude": True}
    monkeypatch.setattr(ai, "_check", lambda name: status("claude-code" if name == "claude" else name, signed_in[name]))
    assert ai.resolve()[2] is antigravity.ask_antigravity
    ai.prefer("claude")
    assert ai.resolve()[2] is claude.ask_claude_code and ai.status().standing_in_for == ""

    # The other one stands in, and says for which
    signed_in["claude"] = False
    assert ai.resolve()[2] is antigravity.ask_antigravity and ai.status().standing_in_for == "Claude"
    assert ai.pick("auto", ai.providers()) == ai.status()
    # An explicit --ai never switches
    assert ai.resolve("claude")[2] is None

    signed_in["antigravity"] = False
    chosen, _, ask = ai.resolve()
    assert ask is None and (chosen.provider, chosen.message) == ("claude-code", "Sign in first.")

    ai.settings_path().write_text("{broken", encoding="utf-8")
    assert ai.preferred() == "antigravity"
    with pytest.raises(ai.AIError):
        ai.prefer("gpt")


def test_claude_code_can_only_be_used_when_signed_in(fake_claude, monkeypatch):
    assert not claude.probe().logged_in and ai.resolve("claude-code")[2] is None
    (fake_claude / "signed-in").touch()
    assert claude.probe().account == "dev@bank.example" and ai.resolve("claude")[2] is claude.ask_claude_code
    monkeypatch.setenv("FAKE_CLAUDE", "old")  # can't tell, so let the first question find out
    assert claude.probe().logged_in
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert ai.resolve("claude")[2] is claude.ask_api
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(shutil, "which", lambda cmd, **kw: None)
    assert ai.resolve("claude-code")[2] is None and "is not installed" in claude.probe().message


def test_signing_in_to_claude_on_the_page(fake_claude, project, monkeypatch):
    monkeypatch.setattr(claude, "ask_claude_code", lambda question: {"files": []})
    page = Page()
    page.post("/api/open", target=str(project.root))
    page.wait(lambda jobs: not jobs["opening"]["running"])
    assert page.ai() == ("antigravity", "", "") and not page.client.get("/api/state").get_json()["can_draft"]

    started = page.post("/api/ai/login", provider="claude", no_browser=True)
    assert started.status_code == 202 and started.get_json()["provider"] == "claude"
    waiting = lambda jobs: jobs["ai_login"]["phase"] == "awaiting_code"
    assert page.wait(waiting)["ai_login"]["auth_url"] == "https://claude.ai/oauth/authorize?abc"

    # Half a code can be pasted again without starting over, more than once
    for _ in range(2):
        assert page.post("/api/ai/login/code", code="good").status_code == 200
        again = page.wait(waiting)["ai_login"]
        assert "Copy all of the code" in again["error"] and again["auth_url"] and again["running"]
    assert page.post("/api/ai/login/code", code="good#code").status_code == 200
    done = page.wait(lambda jobs: not jobs["ai_login"]["running"] and not jobs["ai_triage"]["running"])
    assert done["ai_login"]["phase"] == "done" and not done["ai_login"]["error"]

    # Signing in doesn't change the choice. Claude stands in, and drafting works.
    assert page.ai() == ("antigravity", "claude", "Antigravity")
    assert page.client.get("/api/state").get_json()["can_draft"]
    assert page.post("/api/ai/choose", provider="claude").status_code == 200
    assert page.ai() == ("claude", "claude", "")
    assert Page().ai() == ("claude", "claude", "")  # still there after a restart


def test_a_refused_claude_code_says_why(fake_claude):
    page = Page()
    page.post("/api/ai/login", provider="claude", no_browser=True)
    page.wait(lambda jobs: jobs["ai_login"]["phase"] == "awaiting_code")
    page.post("/api/ai/login/code", code="old#code")
    login = page.wait(lambda jobs: not jobs["ai_login"]["running"])["ai_login"]
    assert login["phase"] == "error" and login["error"] == "That code wasn't accepted. Sign in again to get a new code."


def test_the_page_choice_replaces_the_command_line_one(fake_claude, monkeypatch):
    monkeypatch.setattr(antigravity, "probe", status)
    page = Page(ai="claude")
    assert page.ai() == ("claude", "", "")
    assert page.post("/api/ai/choose", provider="antigravity").status_code == 200
    assert page.ai() == ("antigravity", "antigravity", "")
    for bad in ("gpt", ["claude"], None):
        assert page.post("/api/ai/choose", provider=bad).status_code == 400
        assert page.post("/api/ai/login", provider=bad).status_code == 400
    assert Page(ai="off").client.get("/api/state").get_json()["ai"]["providers"] == []


def test_a_login_that_expires_while_drafting_shows_on_the_page(fake_claude, project, monkeypatch):
    (fake_claude / "signed-in").touch()

    def expired(question):
        (fake_claude / "signed-in").unlink(missing_ok=True)
        raise ai.AIError("Your login expired.")

    monkeypatch.setattr(claude, "ask_claude_code", expired)
    page = Page()
    page.post("/api/open", target=str(project.root))
    page.wait(lambda jobs: not jobs["opening"]["running"])
    assert page.ai()[1] == "claude"
    page.post("/api/draft", path="app/vault.py")
    jobs = page.wait(lambda jobs: not jobs["jobs"]["app/vault.py"]["running"])
    assert jobs["jobs"]["app/vault.py"]["error"] == "Your login expired."
    assert page.ai()[1] == "" and not page.client.get("/api/state").get_json()["can_draft"]


def test_claude_that_is_not_installed(monkeypatch):
    refused = Page().post("/api/ai/login", provider="claude")
    assert refused.status_code == 409 and "is not installed" in refused.get_json()["error"]


def test_only_claude_links_are_shown():
    session = claude_login.ClaudeLoginSession("claude")
    for bad in ("https://claude.ai.evil.example/oauth/authorize?x", "https://evil.example/claude.ai/oauth/authorize?x", "http://claude.ai/oauth/authorize?x"):
        assert not session.url_pattern.search(bad)
    assert not antigravity._valid_oauth_url("https://me@claude.ai/oauth/authorize?x", session.url_hosts)
    assert not antigravity._valid_oauth_url("https://claude.ai/oauth/authorize?x")  # Google's login only takes Google


def test_signing_in_to_claude_in_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(claude_login, "login", lambda: status("claude-code"))
    assert cli.main(["login", "--claude"]) == 0
    assert "Antigravity is still used first" in capsys.readouterr().out
