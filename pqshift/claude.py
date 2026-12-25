"""Two ways to ask Claude a question: the API, or the Claude Code login already on this computer.

Claude only returns text in a fixed shape. It has no tools, so it can't read or change anything itself.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass


class ClaudeError(Exception):
    pass


@dataclass(frozen=True)
class Question:
    system: str
    prompt: str
    schema: dict
    model: str
    effort: str = "high"


Ask = Callable[[Question], dict]


def ask_api(question: Question) -> dict:
    """Call the Claude API with a key or an `ant auth login` profile."""
    import anthropic

    def call(model: str):
        with anthropic.Anthropic().beta.messages.stream(
            model=model,
            max_tokens=64000,
            system=question.system,
            messages=[{"role": "user", "content": question.prompt}],
            output_config={"effort": question.effort, "format": {"type": "json_schema", "schema": question.schema}},
            # If a safety filter declines the request, the API retries it on another Claude model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            return stream.get_final_message()

    models = [question.model]
    if question.model == "claude-opus-5-6" and os.environ.get("PQSHIFT_NO_FALLBACK") != "1":
        models.append("claude-sonnet-5-6")
    reply = None
    for idx, model in enumerate(models):
        for delay in (2, 5, None):
            try:
                reply = call(model)
                break
            except anthropic.AuthenticationError as error:
                raise ClaudeError("The Claude API rejected the credentials.") from error
            except anthropic.RateLimitError as error:
                if delay is not None:
                    time.sleep(delay)
                    continue
                if idx == len(models) - 1:
                    raise ClaudeError("The Claude API rate limit was reached. Try again in a few minutes.") from error
            except anthropic.APIStatusError as error:
                raise ClaudeError(f"The Claude API returned an error: {error.message}") from error
            except anthropic.APIConnectionError as error:
                raise ClaudeError("Could not reach the Claude API.") from error
        if reply is not None:
            break
    if reply.stop_reason != "end_turn":
        raise ClaudeError(f"Claude stopped without a usable answer: {reply.stop_reason}.")
    text = next((b.text for b in reversed(reply.content) if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ClaudeError("Claude's reply was not valid JSON.") from None


def ask_claude_code(question: Question) -> dict:
    """Use the Claude Code CLI and its existing login, with every tool turned off."""
    command = [
        shutil.which("claude") or "claude", "-p", "--model", question.model, "--effort", question.effort,
        "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt", question.system,
        "--output-format", "json", "--json-schema", json.dumps(question.schema),
    ]
    # An empty folder, so the CLI can't pick up project instructions from the scanned code.
    with tempfile.TemporaryDirectory(prefix="pqshift-ai-", ignore_cleanup_errors=True) as folder:
        try:
            result = subprocess.run(
                command, input=question.prompt, cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=900,
            )
        except subprocess.TimeoutExpired:
            raise ClaudeError("Claude did not answer within 15 minutes.") from None
        except OSError as error:
            raise ClaudeError(f"Could not start the Claude CLI: {error}") from error
    try:
        reply = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ClaudeError(f"The Claude CLI failed: {(result.stderr or result.stdout).strip()[-500:]}") from None
    if reply.get("is_error") or "structured_output" not in reply:
        raise ClaudeError(f"The Claude CLI failed: {reply.get('result') or reply.get('subtype')}")
    return reply["structured_output"]


def choose(name: str = "auto") -> tuple[str, Ask | None]:
    """Pick how to reach Claude: `api`, `claude-code`, `off`, or whichever is set up."""
    if name == "auto":
        if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
            name = "api"
        else:
            name = "claude-code" if shutil.which("claude") else "off"
    sources = {"api": ("Claude API", ask_api), "claude-code": ("Claude Code login", ask_claude_code), "off": ("no AI", None)}
    if name not in sources:
        raise ClaudeError(f"Unknown AI source {name!r}. Use auto, api, claude-code or off.")
    return sources[name]
