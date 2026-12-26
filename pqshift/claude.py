"""Two ways to ask Claude a question: the API, or the Claude Code login already on this computer.

Claude only returns text in a fixed shape. It has no tools, so it can't read or change anything itself.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time

from pqshift.ai import AIError, AIStatus, Ask, Question, Reply, choose as _choose


ClaudeError = AIError
DEFAULT_MODELS = {"fast": "claude-sonnet-5-6", "strong": "claude-opus-5-6"}


def _model_for(question: Question) -> str:
    return question.model or DEFAULT_MODELS.get(question.tier, "claude-opus-5-6")


def probe() -> AIStatus:
    """Detect whether Claude Code is installed and signed in."""
    exe = shutil.which("claude")
    if not exe:
        return AIStatus(
            "claude-code", "Claude Code", False, False,
            message="Claude Code isn't installed. Get it from https://claude.com/claude-code, or set ANTHROPIC_API_KEY.",
        )
    try:
        result = subprocess.run(
            [exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return AIStatus("claude-code", "Claude Code", True, False, message="Timed out checking the Claude login.")
    except OSError as error:
        return AIStatus("claude-code", "Claude Code", True, False, message=f"Could not start Claude Code: {error}")
    try:
        login = json.loads(result.stdout)
        signed_in, account = bool(login["loggedIn"]), login.get("email") or ""
    except (ValueError, KeyError, TypeError):
        signed_in, account = True, ""  # older versions can't say, so let the first question find out
    return AIStatus(
        "claude-code", "Claude Code", True, signed_in, account if signed_in else "",
        "" if signed_in else "Sign in to Claude (on the page, or with pqshift login --claude) to use it.",
    )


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

    base_model = _model_for(question)
    models = [base_model]
    if base_model == "claude-opus-5-6" and os.environ.get("PQSHIFT_NO_FALLBACK") != "1":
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
        return Reply(json.loads(text), reply.model, effort=question.effort)
    except (TypeError, ValueError):
        raise ClaudeError("Claude's reply was not valid JSON.") from None


def _model_used(usage, asked: str) -> str:
    """Claude Code also runs small side tasks on other models, so find the one that wrote the answer."""
    if not isinstance(usage, dict) or not usage:
        return ""
    if asked in usage:
        return asked
    written = {name: use.get("outputTokens", 0) for name, use in usage.items() if isinstance(use, dict)}
    return max(written, key=written.get, default="")


def ask_claude_code(question: Question) -> dict:
    """Use the Claude Code CLI and its existing login, with every tool turned off."""
    command = [
        shutil.which("claude") or "claude", "-p", "--model", _model_for(question), "--effort", question.effort,
        "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt", question.system,
        "--output-format", "json", "--json-schema", json.dumps(question.schema),
    ]
    # An empty folder, so the CLI can't pick up project instructions from the scanned code.
    with tempfile.TemporaryDirectory(prefix="pqshift-ai-", ignore_cleanup_errors=True) as folder:
        try:
            result = subprocess.run(
                command, input=question.prompt, cwd=folder, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=900,
            )
        except subprocess.TimeoutExpired:
            raise ClaudeError("Claude did not answer within 15 minutes.") from None
        except OSError as error:
            raise ClaudeError(f"Could not start the Claude CLI: {error}") from error
    try:
        reply = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ClaudeError(f"The Claude CLI failed: {(result.stderr or result.stdout).strip()[-500:]}") from None
    if not isinstance(reply, dict) or reply.get("is_error") or "structured_output" not in reply:
        detail = reply.get("result") or reply.get("subtype") if isinstance(reply, dict) else "unexpected JSON shape"
        raise ClaudeError(f"The Claude CLI failed: {detail}")
    return Reply(reply["structured_output"], _model_used(reply.get("modelUsage"), _model_for(question)), effort=question.effort)


def choose(name: str = "auto") -> tuple[str, Ask | None]:
    """Compatibility wrapper forwarding to pqshift.ai.choose."""
    return _choose(name)
