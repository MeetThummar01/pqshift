"""Shared AI provider interface for pqshift: Antigravity ACP (Google login), Claude, or off."""

import json
import os
import secrets
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from pqshift import target

NAMES = {"antigravity": "Antigravity", "claude": "Claude"}  # the two a person can choose between, default first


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
    # Called while the AI answers, with one of these and some text: "thinking", "writing" (a piece of the
    # raw answer), "again" (the answer starts over, and why) or "note" (something else worth showing).
    listen: Callable[[str, str], None] = field(default=lambda kind, text: None, compare=False, repr=False)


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
    standing_in_for: str = ""  # the chosen AI, when it isn't signed in and this one is used instead


OFF = AIStatus("off", "no AI", False, False, message="AI is off.")

# Everything AI writes for people is shown on the page, so it follows the same writing standard as the page.
STE = (
    "Write all text for people in ASD-STE100 Simplified Technical English. Use a maximum of 20 words in each sentence. "
    "Give one idea in each sentence. Use the active voice and the simple present, past or future tense. Start an instruction with its verb. "
    "Use articles (a, an, the). Do not use contractions, -ing verb forms, semicolons, em dashes, idioms or words with the same meaning for "
    "one thing. Prefer simple words: use, not utilize. Keep names of code, algorithms and files as they are."
)


def side(name: str) -> str:
    """Which of the two choices a provider or --ai value belongs to."""
    return "claude" if name in ("claude", "api", "claude-code") else "antigravity"


def settings_path() -> Path:
    return target.home() / "settings.json"


def _settings() -> dict:
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def preferred() -> str:
    """The AI someone chose on the page, or Antigravity."""
    saved = _settings().get("ai")
    return saved if saved in NAMES else "antigravity"


def prefer(name: str) -> None:
    """Remember which AI to use first."""
    if name not in NAMES:
        raise AIError(f"Unknown AI {name!r}. Choose antigravity or claude.")
    path = settings_path()
    temporary = path.with_name(f".settings.{secrets.token_hex(4)}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps({**_settings(), "ai": name}, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        raise AIError(f"pqshift cannot save your selection. {error}") from error


def _check(name: str) -> AIStatus:
    """Find out whether one AI is installed and signed in."""
    from pqshift import antigravity, claude

    if name == "antigravity":
        return antigravity.probe()
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    if name == "api" or (name == "claude" and has_key):
        return AIStatus(
            "api", "Claude API", True, has_key,
            message="" if has_key else "To use the Claude API, set ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN.",
        )
    return claude.probe()


def _first_ready(check: Callable[[str], AIStatus]) -> AIStatus:
    """The chosen AI if it's signed in, else the other one if that is."""
    first = preferred()
    chosen = check(first)
    if chosen.logged_in:
        return chosen
    other = check(next(name for name in NAMES if name != first))
    return replace(other, standing_in_for=NAMES[first]) if other.logged_in else chosen


def providers(mode: str = "auto") -> dict[str, AIStatus]:
    """Check both AIs at once. Nothing is checked when AI is off."""
    if mode == "off":
        return {}
    claude_kind = mode if mode in ("api", "claude-code") else "claude"
    with ThreadPoolExecutor(2) as pool:
        return dict(zip(NAMES, pool.map(_check, ("antigravity", claude_kind))))


def pick(mode: str, found: dict[str, AIStatus]) -> AIStatus:
    """Which of the checked AIs to use."""
    if mode == "off":
        return OFF
    return _first_ready(found.__getitem__) if mode == "auto" else found[side(mode)]


def connect(status: AIStatus) -> tuple[AIStatus, str, Ask | None]:
    """Turn a status into (status, label, ask_callable). There is nothing to ask when it isn't signed in."""
    from pqshift import antigravity, claude

    if status.provider == "api":  # works without a key too, through an `ant auth login` profile
        return status, "Claude API", claude.ask_api
    if not status.logged_in:
        return status, "no AI", None
    if status.provider == "claude-code":
        return status, "Claude Code login", claude.ask_claude_code
    label = f"Antigravity ({status.account})" if status.account else "Antigravity (Google)"
    return status, label, antigravity.ask_antigravity


def resolve(name: str = "auto") -> tuple[AIStatus, str, Ask | None]:
    """Return (status, label, ask_callable) in a single probe pass."""
    if name == "agy":
        name = "antigravity"
    if name == "off":
        return OFF, "no AI", None
    if name == "auto":
        return connect(_first_ready(_check))
    if name not in ("antigravity", "claude", "api", "claude-code"):
        raise AIError(f"Unknown AI source {name!r}. Use auto, antigravity, claude, api, claude-code or off.")
    return connect(_check(name))


def status(name: str = "auto") -> AIStatus:
    """Return provider availability and login state without modifying anything."""
    return resolve(name)[0]


def choose(name: str = "auto") -> tuple[str, Ask | None]:
    """Pick how to reach AI: Antigravity ACP, Claude API, Claude Code, or off."""
    _, label, ask = resolve(name)
    return label, ask
