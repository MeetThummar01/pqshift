"""Official Antigravity ACP client (`agent-client-protocol` + `agy acp`) with Google Account login."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import acp
import acp.schema as s

from pqshift.ai import AIError, AIStatus, AuthRequiredError, Question

STREAM_LIMIT = 16 * 1024 * 1024  # 16 MiB so large JSON-RPC file payloads never overrun 64 KiB
PROBE_TIMEOUT = 10.0
PROMPT_TIMEOUT = 900.0
STRONG_MODELS = ("neon", "carbon", "helium", "hydrogen")
FAST_MODELS = ("helium", "hydrogen", "neon", "carbon")
STRIP_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY")
FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n\s*```\s*$", re.S)


def find_agy() -> str | None:
    """Return the Antigravity CLI path if installed."""
    explicit = os.environ.get("PQSHIFT_AGY_BIN", "").strip()
    if explicit:
        return shutil.which(explicit) or (explicit if os.path.isfile(explicit) else None)
    return shutil.which("agy")


def _launch_args(exe: str, *subargs: str) -> tuple[str, list[str]]:
    if sys.platform == "win32" and exe.lower().endswith((".cmd", ".bat")):
        return "cmd.exe", ["/d", "/c", exe, *subargs]
    return exe, list(subargs)


def _clean_env() -> dict[str, str]:
    # Keep HOME / USERPROFILE / AppData so `agy` reads cached Google OAuth credentials.
    return {k: v for k, v in os.environ.items() if k not in STRIP_KEYS}


def _run_coro(coro):
    """Run an async ACP coroutine on a fresh loop (ProactorEventLoop on Windows)."""
    loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            loop.close()


class _RestrictedClient(acp.Client):
    """Tool-less ACP client: denies every permission request and cancels on any tool call."""

    def __init__(self) -> None:
        self.chunks: list[str] = []
        self.tool_attempted: str = ""
        self.conn: Any = None
        self.session_id: str = ""
        self.abort_event = asyncio.Event()

    def on_connect(self, conn: acp.Agent) -> None:
        self.conn = conn

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        kind = getattr(update, "session_update", "")
        if isinstance(update, s.AgentMessageChunk) or kind == "agent_message_chunk":
            content = getattr(update, "content", None)
            if isinstance(content, s.TextContentBlock) or getattr(content, "type", "") == "text":
                self.chunks.append(getattr(content, "text", ""))
        elif isinstance(update, (s.ToolCallStart, s.ToolCallProgress)) or kind in ("tool_call", "tool_call_update"):
            name = getattr(update, "name", "") or getattr(update, "title", "") or "tool"
            self.tool_attempted = self.tool_attempted or name
            self.abort_event.set()
            if self.conn and self.session_id:
                try:
                    await self.conn.cancel(self.session_id)
                except Exception:
                    pass

    async def request_permission(
        self, session_id: str, tool_call: s.ToolCallUpdate, options: list[s.PermissionOption], **kwargs: Any,
    ) -> s.RequestPermissionResponse:
        name = getattr(tool_call, "name", "") or getattr(tool_call, "title", "") or "tool"
        self.tool_attempted = self.tool_attempted or name
        self.abort_event.set()
        return s.RequestPermissionResponse(outcome=s.DeniedOutcome())

    async def read_text_file(self, *args: Any, **kwargs: Any) -> s.ReadTextFileResponse:
        raise acp.RequestError.method_not_found("fs/read_text_file")

    async def write_text_file(self, *args: Any, **kwargs: Any) -> s.WriteTextFileResponse:
        raise acp.RequestError.method_not_found("fs/write_text_file")

    async def create_terminal(self, *args: Any, **kwargs: Any) -> s.CreateTerminalResponse:
        raise acp.RequestError.method_not_found("terminal/create")

    async def terminal_output(self, *args: Any, **kwargs: Any) -> s.TerminalOutputResponse:
        raise acp.RequestError.method_not_found("terminal/output")

    async def wait_for_terminal_exit(self, *args: Any, **kwargs: Any) -> s.WaitForTerminalExitResponse:
        raise acp.RequestError.method_not_found("terminal/wait_for_exit")

    async def kill_terminal(self, *args: Any, **kwargs: Any) -> s.KillTerminalResponse:
        raise acp.RequestError.method_not_found("terminal/kill")

    async def release_terminal(self, *args: Any, **kwargs: Any) -> s.ReleaseTerminalResponse:
        raise acp.RequestError.method_not_found("terminal/release")

    async def create_elicitation(self, *args: Any, **kwargs: Any) -> s.CreateElicitationResponse:
        raise acp.RequestError.method_not_found("elicitation/create")

    async def mcp_message(self, *args: Any, **kwargs: Any) -> Any:
        raise acp.RequestError.method_not_found("mcp/message")

    async def ext_method(self, method: str, params: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        raise acp.RequestError.method_not_found(method)


def _flatten_options(options: list[Any]) -> list[tuple[str, str]]:
    """Return (value, label) pairs from SelectOption or SelectGroup lists."""
    flat = []
    for item in options or []:
        if hasattr(item, "options"):
            for sub in item.options:
                flat.append((sub.value, getattr(sub, "name", sub.value)))
        elif hasattr(item, "value"):
            flat.append((item.value, getattr(item, "name", item.value)))
    return flat


def _pick_model(options: list[tuple[str, str]], requested: str, tier: str, strict: bool = True) -> str | None:
    if requested:
        req = requested.lower()
        for value, label in options:
            if value.lower() == req or label.lower() == req:
                return value
        for value, label in options:
            if req in value.lower() or req in label.lower():
                return value
        if not strict:
            return None
        available = ", ".join(label for _, label in options) or "none advertised"
        raise AIError(f"Model {requested!r} is not available for your Google account. Available: {available}.")
    order = FAST_MODELS if tier == "fast" else STRONG_MODELS
    for keyword in order:
        for value, label in options:
            if keyword in value.lower() or keyword in label.lower():
                return value
    return None


SAFE_MODES = ("read-only", "plan", "default")


def _safe_choice(choices: list[tuple[str, str]]) -> str | None:
    by_lower = {v.lower(): v for v, _ in choices}
    for wanted in SAFE_MODES:
        if wanted in by_lower:
            return by_lower[wanted]
    return None


async def _configure_session(
    conn: Any, session: s.NewSessionResponse, question: Question, forced_model: str = "",
) -> str:
    """Apply model, effort, and non-turbo mode on the ACP session; return resolved model name."""
    resolved = forced_model or question.model
    options = list(session.config_options or [])
    saw_mode = False

    def find_opt(pred):
        return next((o for o in options if getattr(o, "type", "select") == "select" and pred(o)), None)

    model_opt = find_opt(lambda o: (getattr(o, "category", None) or "").lower() == "model" or o.id.lower() == "model")
    if model_opt is not None:
        choices = _flatten_options(getattr(model_opt, "options", []))
        chosen = _pick_model(choices, forced_model or question.model, question.tier, strict=not forced_model)
        if chosen:
            resolved = chosen
            if chosen != getattr(model_opt, "current_value", None):
                resp = await asyncio.wait_for(
                    conn.set_config_option(model_opt.id, session.session_id, chosen), timeout=PROBE_TIMEOUT,
                )
                if getattr(resp, "config_options", None):
                    options = list(resp.config_options)
        elif not resolved:
            resolved = getattr(model_opt, "current_value", "") or "antigravity-default"

    effort_opt = find_opt(
        lambda o: (getattr(o, "category", None) or "").lower() == "thought_level" or o.id.lower() in ("thought_level", "effort")
    )
    if effort_opt is not None:
        choices = _flatten_options(getattr(effort_opt, "options", []))
        target = next((v for v, _ in choices if v.lower() == question.effort.lower()), None)
        if target and target != getattr(effort_opt, "current_value", None):
            await asyncio.wait_for(
                conn.set_config_option(effort_opt.id, session.session_id, target), timeout=PROBE_TIMEOUT,
            )

    mode_opt = find_opt(lambda o: (getattr(o, "category", None) or "").lower() == "mode" or o.id.lower() == "mode")
    if mode_opt is not None:
        saw_mode = True
        safe = _safe_choice(_flatten_options(getattr(mode_opt, "options", [])))
        if safe and safe != getattr(mode_opt, "current_value", None):
            await asyncio.wait_for(
                conn.set_config_option(mode_opt.id, session.session_id, safe), timeout=PROBE_TIMEOUT,
            )

    if not saw_mode and getattr(session, "modes", None):
        mode_choices = [(m.id, getattr(m, "name", m.id)) for m in (session.modes.available_modes or [])]
        safe = _safe_choice(mode_choices)
        if safe and safe != getattr(session.modes, "current_mode_id", None):
            await asyncio.wait_for(conn.set_session_mode(session.session_id, safe), timeout=PROBE_TIMEOUT)

    return resolved or "antigravity-default"


def _account_label(resp: s.AuthStatusResponse) -> str:
    accounts = getattr(resp, "accounts", None) or []
    active = next((a for a in accounts if getattr(a, "active", False)), accounts[0] if accounts else None)
    if not active:
        return ""
    return getattr(active, "email", None) or getattr(active, "label", None) or getattr(active, "name", "") or ""


async def _probe_async(exe: str) -> AIStatus:
    cmd, args = _launch_args(exe, "acp")
    with tempfile.TemporaryDirectory(prefix="pqshift-acp-probe-", ignore_cleanup_errors=True) as temp_dir:
        client = _RestrictedClient()
        try:
            async with acp.spawn_agent_process(
                client, cmd, *args, env=_clean_env(), cwd=temp_dir,
                transport_kwargs={"limit": STREAM_LIMIT, "stderr": subprocess.DEVNULL},
            ) as (conn, _proc):
                await asyncio.wait_for(
                    conn.initialize(
                        acp.PROTOCOL_VERSION,
                        client_capabilities=s.ClientCapabilities(fs=None, terminal=False, auth=None),
                        client_info=s.Implementation(name="pqshift", version="0.1.0"),
                    ),
                    timeout=PROBE_TIMEOUT,
                )
                try:
                    auth = await asyncio.wait_for(conn.auth_status(), timeout=PROBE_TIMEOUT)
                    if auth.state in ("authenticated", "not_required"):
                        return AIStatus("antigravity", "Antigravity (Google)", True, True, account=_account_label(auth))
                    if auth.state == "unauthenticated":
                        return AIStatus(
                            "antigravity", "Antigravity (Google)", True, False,
                            message="Sign in with your Google Account (`pqshift login` or `agy login`) to use AI.",
                        )
                except acp.RequestError as error:
                    if error.code == -32000:
                        return AIStatus(
                            "antigravity", "Antigravity (Google)", True, False,
                            message="Sign in with your Google Account (`pqshift login` or `agy login`) to use AI.",
                        )
                    if error.code != -32601:
                        raise
                # Fallback if agent does not implement auth/status: test session creation.
                try:
                    await asyncio.wait_for(conn.new_session(cwd=temp_dir, mcp_servers=[]), timeout=PROBE_TIMEOUT)
                    return AIStatus("antigravity", "Antigravity (Google)", True, True)
                except acp.RequestError as error:
                    if error.code == -32000:
                        return AIStatus(
                            "antigravity", "Antigravity (Google)", True, False,
                            message="Sign in with your Google Account (`pqshift login` or `agy login`) to use AI.",
                        )
                    raise
        except TimeoutError:
            return AIStatus("antigravity", "Antigravity (Google)", True, False, message="Timed out checking Antigravity login.")
        except (OSError, acp.RequestError) as error:
            return AIStatus("antigravity", "Antigravity (Google)", True, False, message=f"Antigravity ACP check failed: {error}")


def probe() -> AIStatus:
    """Detect whether `agy` is installed and signed into a Google Account."""
    exe = find_agy()
    if not exe:
        return AIStatus(
            "antigravity", "Antigravity (Google)", False, False,
            message="Antigravity CLI (agy) is not installed. Install it from https://antigravity.google",
        )
    return _run_coro(_probe_async(exe))


def login(no_browser: bool = False) -> AIStatus:
    """Run interactive Google Account sign-in via the official Antigravity CLI."""
    exe = find_agy()
    if not exe:
        raise AIError("Antigravity CLI (agy) is not installed. Install it from https://antigravity.google")
    subargs = ("login", "--no-browser") if no_browser else ("login",)
    cmd, args = _launch_args(exe, *subargs)
    try:
        res = subprocess.run([cmd, *args], env=_clean_env(), timeout=300)
        if res.returncode != 0 and not no_browser:
            cmd2, args2 = _launch_args(exe, "acp", "--login")
            res = subprocess.run([cmd2, *args2], env=_clean_env(), timeout=300)
    except subprocess.TimeoutExpired:
        raise AIError("Google sign-in timed out after 5 minutes.") from None
    except OSError as error:
        raise AIError(f"Could not start Antigravity CLI: {error}") from error
    if res.returncode != 0:
        raise AIError("Google sign-in did not complete.")
    st = probe()
    if not st.logged_in:
        raise AuthRequiredError(st.message or "Google sign-in did not complete.")
    return st


def _extract_json(text: str) -> Any:
    stripped = text.strip()
    if m := FENCE.match(stripped):
        stripped = m[1].strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        idx = stripped.find("{")
        if idx != -1:
            try:
                obj, _ = json.JSONDecoder().raw_decode(stripped[idx:])
                return obj
            except json.JSONDecodeError:
                pass
    raise ValueError("Reply is not valid JSON.")


def _validate_schema(data: Any, schema: dict, path: str = "$") -> list[str]:
    """Validate parsed JSON against the subset of JSON Schema used by pqshift."""
    errors: list[str] = []
    expected = schema.get("type")
    if expected == "object":
        if not isinstance(data, dict):
            return [f"{path} must be an object"]
        for req in schema.get("required", []):
            if req not in data:
                errors.append(f"{path}.{req} is required")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in data:
                if key not in props:
                    errors.append(f"{path}.{key} is not allowed")
        for key, subschema in props.items():
            if key in data:
                errors.extend(_validate_schema(data[key], subschema, f"{path}.{key}"))
    elif expected == "array":
        if not isinstance(data, list):
            return [f"{path} must be an array"]
        if "items" in schema:
            for idx, item in enumerate(data):
                errors.extend(_validate_schema(item, schema["items"], f"{path}[{idx}]"))
    elif expected == "string":
        if not isinstance(data, str):
            errors.append(f"{path} must be a string")
    elif expected == "integer":
        if type(data) is not int:
            errors.append(f"{path} must be an integer")
    elif expected == "boolean":
        if type(data) is not bool:
            errors.append(f"{path} must be a boolean")
    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{path} must be one of {schema['enum']}")
    return errors


def _format_prompt(question: Question, use_system_field: bool) -> str:
    schema_text = json.dumps(question.schema, separators=(",", ":"))
    parts = []
    if not use_system_field and question.system:
        parts.append(f"<system_instructions>\n{question.system}\n</system_instructions>")
    parts.append(
        "Do not call any tools, read or write files, or run commands.\n"
        f"Return ONLY a single raw JSON object matching this JSON Schema (no markdown fences, no prose):\n{schema_text}"
    )
    parts.append(question.prompt)
    return "\n\n".join(parts)


async def _ask_once_async(exe: str, question: Question, forced_model: str = "") -> tuple[dict, str]:
    cmd, args = _launch_args(exe, "acp")
    with tempfile.TemporaryDirectory(prefix="pqshift-acp-", ignore_cleanup_errors=True) as temp_dir:
        client = _RestrictedClient()
        async with acp.spawn_agent_process(
            client, cmd, *args, env=_clean_env(), cwd=temp_dir,
            transport_kwargs={"limit": STREAM_LIMIT, "stderr": subprocess.DEVNULL},
        ) as (conn, _proc):
            init = await asyncio.wait_for(
                conn.initialize(
                    acp.PROTOCOL_VERSION,
                    client_capabilities=s.ClientCapabilities(fs=None, terminal=False, auth=None),
                    client_info=s.Implementation(name="pqshift", version="0.1.0"),
                ),
                timeout=PROBE_TIMEOUT,
            )
            supports_sys = bool(getattr(getattr(init.agent_capabilities, "session_capabilities", None), "system_prompt", None))
            session_kwargs: dict[str, Any] = {"cwd": temp_dir, "mcp_servers": []}
            if supports_sys and question.system:
                session_kwargs["system_prompt"] = s.SystemPrompt(
                    mode="append",
                    content=[s.TextContentBlock(type="text", text=question.system)],
                )
            try:
                session = await asyncio.wait_for(conn.new_session(**session_kwargs), timeout=PROBE_TIMEOUT)
            except acp.RequestError as error:
                if error.code == -32000:
                    raise AuthRequiredError("Sign in with your Google Account (`pqshift login`) to use Antigravity.") from error
                raise
            client.session_id = session.session_id
            resolved = await _configure_session(conn, session, question, forced_model)

            text = _format_prompt(question, supports_sys)
            for repair_turn in range(2):
                client.chunks.clear()
                prompt_task = asyncio.create_task(
                    conn.prompt(session.session_id, [s.TextContentBlock(type="text", text=text)])
                )
                abort_task = asyncio.create_task(client.abort_event.wait())
                try:
                    done, pending = await asyncio.wait(
                        {prompt_task, abort_task}, timeout=PROMPT_TIMEOUT, return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    if abort_task in done and client.tool_attempted:
                        try:
                            await conn.cancel(session.session_id)
                        except Exception:
                            pass
                        raise AIError(f"Antigravity attempted a disallowed tool call ({client.tool_attempted}) and was stopped.")
                    if prompt_task not in done:
                        try:
                            await conn.cancel(session.session_id)
                        except Exception:
                            pass
                        raise AIError("Antigravity did not answer within 15 minutes.")
                    resp = prompt_task.result()
                finally:
                    for task in (prompt_task, abort_task):
                        if not task.done():
                            task.cancel()
                if client.tool_attempted:
                    raise AIError(f"Antigravity attempted a disallowed tool call ({client.tool_attempted}) and was stopped.")
                if resp.stop_reason != "end_turn":
                    raise AIError(f"Antigravity stopped without a usable answer: {resp.stop_reason}.")

                raw = "".join(client.chunks)
                try:
                    parsed = _extract_json(raw)
                    errors = _validate_schema(parsed, question.schema)
                    if not errors:
                        return parsed, resolved
                    problem = "; ".join(errors[:5])
                except ValueError as err:
                    problem = str(err)

                if repair_turn == 1:
                    raise AIError(f"Antigravity's reply did not match the expected JSON format: {problem}")
                text = (
                    f"Your previous reply failed JSON validation: {problem}\n"
                    "Return ONLY a single valid raw JSON object matching the required schema, with no markdown fences."
                )
    raise AIError("Antigravity did not return a response.")


def _is_rate_limit(error: Exception) -> bool:
    text = str(error).lower()
    return any(tok in text for tok in ("429", "rate limit", "too many requests", "resource exhausted"))


def ask_antigravity(question: Question) -> dict:
    """Ask Antigravity over official ACP (`agy acp`) using the user's Google login."""
    exe = find_agy()
    if not exe:
        raise AIError("Antigravity CLI (agy) is not installed. Install it from https://antigravity.google")

    models_to_try = [""]
    if not question.model and question.tier == "strong" and os.environ.get("PQSHIFT_NO_FALLBACK") != "1":
        models_to_try.append("helium")

    for idx, forced in enumerate(models_to_try):
        for delay in (2, 5, None):
            try:
                parsed, _ = _run_coro(_ask_once_async(exe, question, forced))
                return parsed
            except AuthRequiredError:
                raise
            except TimeoutError:
                raise AIError("Antigravity timed out while starting or configuring the session.") from None
            except acp.RequestError as error:
                if error.code == -32000:
                    raise AuthRequiredError("Sign in with your Google Account (`pqshift login`) to use Antigravity.") from error
                if _is_rate_limit(error):
                    if delay is not None:
                        time.sleep(delay)
                        continue
                    already_light = "helium" in str(error).lower() or "hydrogen" in str(error).lower()
                    if idx < len(models_to_try) - 1 and not already_light:
                        break
                    raise AIError("Antigravity rate limit reached. Try again in a few minutes.") from error
                raise AIError(f"Antigravity ACP error: {error}") from error
            except OSError as error:
                raise AIError(f"Could not start Antigravity ACP: {error}") from error
    raise AIError("Antigravity rate limit reached. Try again in a few minutes.")
