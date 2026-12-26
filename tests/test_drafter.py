import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from pqshift import claude, drafter, scanner

from conftest import PQC_VAULT, RSA_VAULT, reply


def site_of(project):
    return scanner.scan(project)[0]


def test_a_failed_check_goes_back_to_claude(project):
    prompts, answers = [], [RSA_VAULT, PQC_VAULT]

    def ask(question):
        prompts.append(question.prompt)
        return reply(answers[len(prompts) - 1])

    draft = drafter.write_draft(project.with_tests(True), site_of(project), RSA_VAULT, ask, "test", "Too many comments")
    assert draft.passed and draft.attempts == 2 and len(draft.failures) == 1
    assert "Failed check" not in prompts[0] and "rsa.generate_private_key" in prompts[1]
    assert all("Too many comments" in p for p in prompts)
    assert "none are kept" in prompts[0] and "ML-KEM-768" in prompts[0]


def test_it_gives_up_after_three_attempts(project):
    calls = []
    draft = drafter.write_draft(
        project.with_tests(True), site_of(project), RSA_VAULT, lambda q: calls.append(q.prompt) or reply(RSA_VAULT), "test"
    )
    assert not draft.passed and len(calls) == draft.attempts == 3


def test_it_will_not_draft_when_the_tests_already_fail(project):
    (project.root / "test_vault.py").write_text("def test_no():\n    assert False\n")
    with pytest.raises(drafter.DraftError, match="already fail"):
        drafter.write_draft(project.with_tests(True), site_of(project), RSA_VAULT, lambda q: pytest.fail("asked"), "test")


@pytest.fixture
def fake_api(monkeypatch):
    """A local server that speaks the Claude API's streaming format."""
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["headers"] = dict(self.headers)
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            events = [
                {"type": "message_start", "message": {
                    "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
                    "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": seen["text"]}},
                {"type": "content_block_stop", "index": 0},
                {"type": "message_delta", "delta": {"stop_reason": seen["stop"], "stop_sequence": None}, "usage": {"output_tokens": 9}},
                {"type": "message_stop"},
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    yield seen
    server.shutdown()


def test_the_api_request_and_reply(fake_api):
    fake_api |= {"text": json.dumps(reply("x = 1")), "stop": "end_turn"}
    q = claude.Question("sys", "Rewrite this", drafter.SCHEMA, "claude-opus-5-6")
    out = claude.ask_api(q)
    assert out["code"] == "x = 1" and (out.model, out.effort) == ("claude-opus-5-6", "high")
    body = fake_api["body"]
    assert body["model"] == "claude-opus-5-6"
    assert body["output_config"]["format"]["schema"] == drafter.SCHEMA
    assert body["fallbacks"] == "default" and "tools" not in body


@pytest.mark.parametrize("text, stop", [("{}", "end_turn"), ("not json", "end_turn"), ("", "refusal"), ("{", "max_tokens")])
def test_unusable_api_replies_become_clear_errors(fake_api, text, stop):
    fake_api |= {"text": text, "stop": stop}
    q = claude.Question("sys", "Rewrite this", drafter.SCHEMA, "claude-opus-5-6")
    with pytest.raises((claude.ClaudeError, drafter.DraftError)):
        drafter._validate(claude.ask_api(q))


def test_claude_code_names_the_model_that_wrote_the_answer(monkeypatch):
    usage = {"claude-haiku-5-5": {"outputTokens": 12}, "claude-opus-5-6": {"outputTokens": 900}}
    printed = {"structured_output": reply("x = 1"), "modelUsage": usage}
    monkeypatch.setattr(claude.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(printed), ""))
    out = claude.ask_claude_code(claude.Question("sys", "Rewrite this", drafter.SCHEMA))
    assert out["code"] == "x = 1" and out.model == "claude-opus-5-6"
    # An alias such as "opus" isn't in the report, so take the model that wrote the most
    assert claude._model_used(usage, "opus") == "claude-opus-5-6"
    assert claude._model_used(None, "claude-opus-5-6") == ""  # never guess
