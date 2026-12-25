import json
import sys
import time
from pathlib import Path

import pytest

from pqshift import ai, antigravity, cli, config, drafter, triage, workspace
from pqshift.scanner import Finding, Report, Site
from pqshift.web import app as web

FAKE_AGENT = '''\
import asyncio, json, os, sys
from pathlib import Path
import acp
import acp.schema as s

MODE = os.environ.get("FAKE_ACP_MODE", "ok")
LOG = Path(os.environ["FAKE_ACP_LOG"])

class FakeAgent(acp.Agent):
    def __init__(self):
        self.conn = None
        self.turns = {}
        self.model = "gemini-4-helium"
        self.effort = "high"
        self.session_mode = "turbo"
        self.sys_mode = "none"

    def on_connect(self, conn):
        self.conn = conn

    async def initialize(self, protocol_version, client_capabilities=None, client_info=None, **kwargs):
        if MODE == "hang_init":
            await asyncio.sleep(5)
        LOG.write_text(json.dumps({
            "fs": client_capabilities.fs.model_dump() if client_capabilities and client_capabilities.fs else None,
            "terminal": client_capabilities.terminal if client_capabilities else None,
        }))
        sys_cap = None if MODE == "no_sys" else s.SessionSystemPromptCapabilities()
        return s.InitializeResponse(
            protocol_version=protocol_version,
            agent_capabilities=s.AgentCapabilities(
                session_capabilities=s.SessionCapabilities(system_prompt=sys_cap)
            ),
        )

    async def auth_status(self, **kwargs):
        if MODE == "unauthenticated":
            return s.AuthStatusResponse(state="unauthenticated")
        return s.AuthStatusResponse(
            state="authenticated",
            accounts=[s.AuthAccount(label="Google", email="dev@bank.example", active=True)],
        )

    async def new_session(self, cwd, additional_directories=None, mcp_servers=None, system_prompt=None, config_options=None, **kwargs):
        if MODE == "unauthenticated":
            raise acp.RequestError.auth_required()
        if system_prompt is not None:
            self.sys_mode = system_prompt.mode
        opts = [
            s.SessionConfigOptionSelect(
                id="model",
                name="Model",
                category="model",
                current_value="gemini-4-helium",
                options=[
                    s.SessionConfigSelectOption(value="gemini-4-helium", name="Gemini Helium"),
                    s.SessionConfigSelectOption(value="gemini-4-neon", name="Gemini Neon"),
                ] if MODE != "free_plan" else [
                    s.SessionConfigSelectOption(value="gemini-4-helium", name="Gemini Helium"),
                ],
            ),
            s.SessionConfigOptionSelect(
                id="thought_level",
                name="Thought level",
                category="thought_level",
                current_value="high",
                options=[
                    s.SessionConfigSelectOption(value="medium", name="Medium"),
                    s.SessionConfigSelectOption(value="high", name="High"),
                ],
            ),
        ]
        modes = s.SessionModeState(
            current_mode_id="turbo",
            available_modes=[
                s.SessionMode(id="turbo", name="Turbo"),
                s.SessionMode(id="read-only", name="Read Only"),
            ],
        )
        return s.NewSessionResponse(session_id="sess-1", config_options=opts, modes=modes)

    async def set_config_option(self, config_id, session_id, value, **kwargs):
        if config_id == "model":
            self.model = value
        elif config_id == "thought_level":
            self.effort = value
        return s.SetSessionConfigOptionResponse(config_options=[])

    async def set_session_mode(self, session_id, mode_id, **kwargs):
        self.session_mode = mode_id
        return s.SetSessionModeResponse()

    async def prompt(self, session_id, prompt, **kwargs):
        n = self.turns.get(session_id, 0) + 1
        self.turns[session_id] = n
        text_in = prompt[0].text
        if MODE == "rate_limit_fallback" and self.model == "gemini-4-neon":
            raise acp.RequestError(429, "Rate limit exceeded")
        if MODE == "refusal":
            return s.PromptResponse(stop_reason="refusal")
        if MODE == "tool_stall":
            await self.conn.session_update(
                session_id,
                s.ToolCallStart(tool_call_id="tc1", title="Read file", name="read_text_file", session_update="tool_call"),
            )
            await asyncio.sleep(5)
            return s.PromptResponse(stop_reason="end_turn")
        if MODE == "tool_call":
            await self.conn.session_update(
                session_id,
                s.ToolCallStart(tool_call_id="tc1", title="Read file", name="read_text_file", session_update="tool_call"),
            )
            return s.PromptResponse(stop_reason="end_turn")
        if MODE == "perm_ask":
            res = await self.conn.request_permission(
                session_id,
                s.ToolCallUpdate(tool_call_id="tc2", title="Write file"),
                [s.PermissionOption(option_id="allow", name="Allow", kind="allow_once")],
            )
            LOG.write_text(json.dumps({"perm_outcome": res.outcome.outcome}))
        await self.conn.session_update(
            session_id,
            s.AgentThoughtChunk(content=s.TextContentBlock(type="text", text="thinking... not json"), session_update="agent_thought_chunk"),
        )
        if MODE == "triage":
            payload = {"files": []}
        else:
            payload = {
                "code": f"model={self.model};effort={self.effort};mode={self.session_mode};sys={self.sys_mode};has_sys_tag={'<system_instructions>' in text_in}",
                "build_edits": [], "summary": "ok", "look_closely_at": [], "before_release": [],
            }
        if MODE == "always_bad":
            reply_text = "{}"
        elif MODE == "bad_schema_once" and n == 1:
            reply_text = json.dumps({"wrong": 1})
        elif MODE == "repair" and n == 1:
            reply_text = "not valid json"
        else:
            reply_text = "```json\\n" + json.dumps(payload) + "\\n```"
        await self.conn.session_update(
            session_id,
            s.AgentMessageChunk(content=s.TextContentBlock(type="text", text=reply_text), session_update="agent_message_chunk"),
        )
        return s.PromptResponse(stop_reason="end_turn")

    async def cancel(self, session_id, **kwargs):
        pass

if __name__ == "__main__":
    use_unstable = os.environ.get("FAKE_ACP_UNSTABLE", "1") == "1"
    asyncio.run(acp.run_agent(FakeAgent(), use_unstable_protocol=use_unstable))
'''


def _install_fake_agy(tmp_path: Path, monkeypatch, mode: str = "ok") -> Path:
    agent = tmp_path / "fake_agent.py"
    agent.write_text(FAKE_AGENT, encoding="utf-8")
    log = tmp_path / "caps.json"
    if sys.platform == "win32":
        shim = tmp_path / "agy.cmd"
        shim.write_text(
            f'@echo off\r\nif "%1"=="login" exit /b 0\r\nif "%1"=="acp" "{sys.executable}" "{agent}"\r\n',
            encoding="utf-8",
        )
    else:
        shim = tmp_path / "agy"
        shim.write_text(
            f'#!/bin/sh\nif [ "$1" = "login" ]; then exit 0; fi\nif [ "$1" = "acp" ]; then exec "{sys.executable}" "{agent}"; fi\n',
            encoding="utf-8",
        )
        shim.chmod(0o755)
    monkeypatch.setenv("PQSHIFT_AGY_BIN", str(shim))
    monkeypatch.setenv("FAKE_ACP_MODE", mode)
    monkeypatch.setenv("FAKE_ACP_LOG", str(log))
    return log


def test_antigravity_probe_and_choose_states(tmp_path, monkeypatch):
    monkeypatch.setenv("PQSHIFT_AGY_BIN", str(tmp_path / "missing-agy"))
    st = antigravity.probe()
    assert not st.installed and not st.logged_in

    _install_fake_agy(tmp_path, monkeypatch, mode="unauthenticated")
    st2 = antigravity.probe()
    assert st2.installed and not st2.logged_in
    assert ai.choose("auto")[1] is None

    _install_fake_agy(tmp_path, monkeypatch, mode="ok")
    st3 = antigravity.probe()
    assert st3.installed and st3.logged_in and st3.account == "dev@bank.example"
    label, ask = ai.choose("auto")
    assert "dev@bank.example" in label and ask is antigravity.ask_antigravity

    # Also verify fallback when agent does not expose unstable auth/status
    monkeypatch.setenv("FAKE_ACP_UNSTABLE", "0")
    st4 = antigravity.probe()
    assert st4.installed and st4.logged_in and st4.account == ""


def test_antigravity_acp_isolation_models_and_repair(tmp_path, monkeypatch):
    log = _install_fake_agy(tmp_path, monkeypatch, mode="repair")
    q_strong = ai.Question("sys", "draft", drafter.SCHEMA, effort="high", tier="strong")
    out = antigravity.ask_antigravity(q_strong)
    assert out["code"] == "model=gemini-4-neon;effort=high;mode=read-only;sys=append;has_sys_tag=False"
    caps = json.loads(log.read_text(encoding="utf-8"))
    assert not (caps["fs"] and (caps["fs"]["read_text_file"] or caps["fs"]["write_text_file"]))
    assert not caps["terminal"]

    # When agent does not support system_prompt capability, prompt embeds <system_instructions>
    monkeypatch.setenv("FAKE_ACP_MODE", "no_sys")
    out_nosys = antigravity.ask_antigravity(ai.Question("sys", "draft", drafter.SCHEMA, effort="medium", tier="fast"))
    assert out_nosys["code"] == "model=gemini-4-helium;effort=medium;mode=read-only;sys=none;has_sys_tag=True"

    # Schema mismatch triggers 1-turn repair; persistent bad schema raises AIError
    monkeypatch.setenv("FAKE_ACP_MODE", "bad_schema_once")
    assert antigravity.ask_antigravity(q_strong)["summary"] == "ok"
    monkeypatch.setenv("FAKE_ACP_MODE", "always_bad")
    with pytest.raises(ai.AIError, match="expected JSON format"):
        antigravity.ask_antigravity(q_strong)

    # Free plan falls back cleanly to Helium without failing
    monkeypatch.setenv("FAKE_ACP_MODE", "free_plan")
    out_free = antigravity.ask_antigravity(q_strong)
    assert "model=gemini-4-helium;" in out_free["code"]

    # Rate limit on Neon retries and falls back to Helium
    monkeypatch.setenv("FAKE_ACP_MODE", "rate_limit_fallback")
    monkeypatch.setattr(antigravity.time, "sleep", lambda s: None)
    assert "model=gemini-4-helium;" in antigravity.ask_antigravity(q_strong)["code"]

    # Non-end_turn stop_reason & auth_required raise clear errors
    monkeypatch.setenv("FAKE_ACP_MODE", "refusal")
    with pytest.raises(ai.AIError, match="refusal"):
        antigravity.ask_antigravity(q_strong)
    monkeypatch.setenv("FAKE_ACP_MODE", "unauthenticated")
    with pytest.raises(ai.AuthRequiredError):
        antigravity.ask_antigravity(q_strong)

    # Explicit unknown model raises AIError listing advertised models
    monkeypatch.setenv("FAKE_ACP_MODE", "ok")
    with pytest.raises(ai.AIError, match="Available: Gemini Helium"):
        antigravity.ask_antigravity(ai.Question("sys", "draft", drafter.SCHEMA, model="unknown-model"))

    # Permission request is denied (cancelled), and tool attempts (even stalled) fail closed fast
    monkeypatch.setenv("FAKE_ACP_MODE", "perm_ask")
    with pytest.raises(ai.AIError, match="disallowed tool call"):
        antigravity.ask_antigravity(q_strong)
    assert json.loads(log.read_text(encoding="utf-8"))["perm_outcome"] == "cancelled"

    monkeypatch.setenv("FAKE_ACP_MODE", "tool_stall")
    with pytest.raises(ai.AIError, match="disallowed tool call"):
        antigravity.ask_antigravity(q_strong)

    # Handshake timeout turns into a clear AIError rather than blank OSError
    monkeypatch.setenv("FAKE_ACP_MODE", "hang_init")
    monkeypatch.setattr(antigravity, "PROBE_TIMEOUT", 0.3)
    with pytest.raises(ai.AIError, match="timed out"):
        antigravity.ask_antigravity(q_strong)


def test_restricted_client_rejects_callbacks_and_triage_runs_concurrently(tmp_path, monkeypatch):
    import asyncio, acp
    client = antigravity._RestrictedClient()
    for call in (
        client.read_text_file(),
        client.write_text_file(),
        client.create_terminal(),
        client.create_elicitation(),
        client.mcp_message(),
        client.ext_method("custom/foo", {}),
    ):
        with pytest.raises(acp.RequestError):
            asyncio.run(call)

    _install_fake_agy(tmp_path, monkeypatch, mode="triage")
    sites = []
    for i in range(10):
        p = f"f{i}.py"
        (tmp_path / p).write_text("x = 1\n")
        sites.append(Site(p, [Finding(p, 1, "rsa", "RSA", "kem", "high", "enc", "")], ["RSA"], ["encryption"]))
    proj = config.load(tmp_path)
    note = triage.describe(proj, Report(sites=sites), antigravity.ask_antigravity)
    assert note == ""


def test_cli_login_and_web_ai_login_endpoints(tmp_path, monkeypatch, capsys):
    _install_fake_agy(tmp_path, monkeypatch, mode="ok")
    assert cli.main(["login"]) == 0
    assert "dev@bank.example" in capsys.readouterr().out

    # Test Workspace.refresh_ai() transitions from unauthenticated to authenticated
    monkeypatch.setenv("FAKE_ACP_MODE", "unauthenticated")
    (tmp_path / "vault.py").write_text("from cryptography.hazmat.primitives.asymmetric import rsa\n")
    ws = workspace.Workspace(str(tmp_path), ai="auto")
    assert ws.ask is None and "Sign in" in ws.note
    with pytest.raises(ai.AuthRequiredError):
        ws.draft("vault.py")
    monkeypatch.setenv("FAKE_ACP_MODE", "ok")
    st_after = ws.refresh_ai()
    assert st_after.logged_in and ws.ask is antigravity.ask_antigravity

    app = web.create_app()
    client = app.test_client()
    headers = {"X-Pqshift-Token": app.config["TOKEN"]}
    st = client.get("/api/ai/status").get_json()
    assert st["provider"] == "antigravity" and st["logged_in"]

    # Failed login surfaces error in /api/state (ai.login_error)
    monkeypatch.setattr(antigravity, "login", lambda no_browser=False: (_ for _ in ()).throw(ai.AIError("browser closed")))
    assert client.post("/api/ai/login", json={}, headers=headers).status_code == 202
    for _ in range(100):
        if not client.get("/api/jobs").get_json()["ai_login"]["running"]:
            break
        time.sleep(0.05)
    assert client.get("/api/state").get_json()["ai"]["login_error"] == "browser closed"

    # Successful login clears error and marks logged_in
    monkeypatch.setattr(antigravity, "login", lambda no_browser=False: ai.AIStatus("antigravity", "Antigravity (Google)", True, True, "dev@bank.example"))
    assert client.post("/api/ai/login", json={}, headers=headers).status_code == 202
    for _ in range(100):
        if not client.get("/api/jobs").get_json()["ai_login"]["running"]:
            break
        time.sleep(0.05)
    final_ai = client.get("/api/state").get_json()["ai"]
    assert final_ai["logged_in"] and final_ai["login_error"] == ""
