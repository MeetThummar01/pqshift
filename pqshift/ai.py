"""Shared AI provider interface for pqshift: Antigravity ACP (Google login), Claude, or off."""

import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace


class AIError(Exception):
    pass


class AuthRequiredError(AIError):
    pass


@dataclass(frozen=True)
class Question:
    system: str
    prompt: str
    schema: dict
    model: str = ""
    effort: str = "high"
    tier: str = "strong"  # "fast" for triage, "strong" for drafting


Ask = Callable[[Question], dict]


class Reply(dict):
    """An AI's answer, plus which model wrote it."""

    def __init__(self, data: dict, model: str = "", model_name: str = "", effort: str = ""):
        super().__init__(data)
        self.model = model
        self.model_name = model_name or model
        self.effort = effort


@dataclass(frozen=True)
class AIStatus:
    provider: str
    label: str
    installed: bool
    logged_in: bool
    account: str = ""
    message: str = ""
    offer_google: bool = False  # Claude is standing in until someone signs in to Antigravity


def _claude_status(name: str) -> AIStatus:
    if name == "api" or (name == "auto" and (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))):
        has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
        return AIStatus(
            "api", "Claude API", True, has_key,
            message="" if has_key else "Set ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN to use the Claude API.",
        )
    if name == "claude-code" or (name == "auto" and shutil.which("claude")):
        has_cli = bool(shutil.which("claude"))
        return AIStatus(
            "claude-code", "Claude Code", has_cli, has_cli,
            message="" if has_cli else "Install Claude Code or pick another AI option.",
        )
    return AIStatus("off", "no AI", False, False, message="AI is turned off.")


def resolve(name: str = "auto") -> tuple[AIStatus, str, Ask | None]:
    """Return (status, label, ask_callable) in a single probe pass."""
    from pqshift import antigravity, claude

    if name == "agy":
        name = "antigravity"
    if name == "off":
        return AIStatus("off", "no AI", False, False, message="AI is turned off."), "no AI", None
    if name not in ("auto", "antigravity", "api", "claude-code"):
        raise AIError(f"Unknown AI source {name!r}. Use auto, antigravity, api, claude-code or off.")

    agy_probe = None
    if name == "antigravity" or (name == "auto" and antigravity.find_agy()):
        st = antigravity.probe()
        if st.installed and st.logged_in:
            label = f"Antigravity ({st.account})" if st.account else "Antigravity (Google)"
            return st, label, antigravity.ask_antigravity
        if name == "antigravity":
            return st, st.label, None
        agy_probe = st

    if name == "auto":
        if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
            name = "api"
        elif shutil.which("claude"):
            name = "claude-code"
        else:
            return agy_probe or antigravity.probe(), "no AI", None

    st = replace(_claude_status(name), offer_google=agy_probe is not None)
    if name == "api":
        return st, "Claude API", claude.ask_api
    return st, "Claude Code login", claude.ask_claude_code


def status(name: str = "auto") -> AIStatus:
    """Return provider availability and Google login state without modifying anything."""
    return resolve(name)[0]


def choose(name: str = "auto") -> tuple[str, Ask | None]:
    """Pick how to reach AI: Antigravity ACP, Claude API, Claude Code, or off."""
    _, label, ask = resolve(name)
    return label, ask
