"""The steps the page shows while something runs."""

import json
import threading
import time

import pytest

from pqshift import ai, antigravity, checks, drafter, review, scanner, steps, workspace
from pqshift.web import app as web

from conftest import PQC_VAULT, RSA_VAULT, reply


def states(trail):
    return [(step["key"], step["attempt"], step["state"]) for step in trail.view()]


@pytest.mark.parametrize("raw, code", [
    ("", ""), ("Here it is: {", ""), ('{"code": ', ""), ('{"code": "', ""),
    ('{"code": "a\\nb', "a\nb"), ('{"code": "a\\', "a"), ('{"code": "a\\u00', "a"), ('{"code": "caf\\u00e9', "café"),
    ('{"code": "say \\"hi\\"", "summary": "no', 'say "hi"'), ('{"summary": "s", "code" : "x"}', "x"),
])
def test_code_is_read_from_an_unfinished_answer(raw, code):
    assert steps.code_so_far(raw) == code


def test_every_cut_of_a_real_answer_gives_the_start_of_the_code():
    raw = json.dumps(reply('# "é" \\ 😀\n' + PQC_VAULT))
    whole = json.loads(raw)["code"]
    for end in range(len(raw)):
        so_far = steps.code_so_far(raw[:end]).encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
        assert whole.startswith(so_far)


def test_the_first_piece_of_the_answer_ends_the_thinking():
    trail = steps.Trail()
    trail.expect("think", "write", "check")
    trail.start("think")
    trail.listen("note", "Waiting")
    trail.listen("thinking", "\n\nFirst. ")
    trail.listen("thinking", "Second.")
    assert trail.view()[0]["text"] == "First. Second." and trail.view()[0]["detail"] == ""
    trail.listen("writing", '{"code": "a\\nb')
    assert states(trail) == [("think", 1, "ok"), ("write", 1, "live"), ("check", 1, "wait")]
    assert trail.view()[1]["code"] == "a\nb" and trail.view()[1]["lines"] == 2
    trail.listen("again", "Once more")
    assert "code" not in trail.view()[1] and trail.view()[1]["detail"] == "Once more"
    json.dumps(trail.view())


def test_long_thinking_keeps_the_newest_part():
    trail = steps.Trail()
    trail.start("think")
    trail.listen("thinking", "old " * steps.MAX_THINKING)
    trail.listen("thinking", "newest")
    step = trail.view()[0]
    assert len(step["text"]) == steps.MAX_THINKING and step["text"].endswith("newest") and step["cut"]


def test_a_draft_that_needs_two_attempts_keeps_both(project):
    said, seen, answers = [], [], [RSA_VAULT, PQC_VAULT]

    class Spy(steps.Trail):
        def checks(self, found):
            seen.append([check["state"] for check in found])
            super().checks(found)

    def ask(question):
        question.listen("thinking", f"Thought {len(answers)}")
        answer = reply(answers.pop(0))
        question.listen("writing", json.dumps(answer))
        return answer

    draft = drafter.write_draft(project.with_tests(True), scanner.scan(project)[0], RSA_VAULT, ask, "test", progress=Spy(said.append))
    assert [(s["key"], s["attempt"], s["state"]) for s in draft.steps] == [
        ("tests", 1, "ok"), ("read", 1, "ok"),
        ("think", 1, "ok"), ("write", 1, "ok"), ("check", 1, "bad"),
        ("think", 2, "ok"), ("write", 2, "ok"), ("check", 2, "ok"),
    ]
    assert "passed" in draft.steps[0]["detail"] and "app/vault.py" in draft.steps[1]["files"]
    assert [s["text"] for s in draft.steps if s["key"] == "think"] == ["Thought 2", "Thought 1"]
    assert not any("code" in step or "raw" in step for step in draft.steps)
    assert draft.steps[4]["detail"].startswith("RSA and ECC no longer protect new data")
    assert seen[0] == ["live"] + ["wait"] * 5 and seen[-1] == ["ok"] * 6
    assert said[0] == "Running the tests on the current code" and "Writing draft 2 of up to 3" in said


def test_a_plain_progress_function_still_works(project):
    said = []
    drafter.write_draft(project, scanner.scan(project)[0], RSA_VAULT, lambda q: reply(PQC_VAULT), "test", progress=said.append)
    assert said == ["Writing draft 1 of up to 3", "Checking draft 1"]


def test_checks_show_the_names_they_end_up_with(project):
    seen = []
    results = checks.run_all(project, scanner.scan(project)[0], RSA_VAULT, PQC_VAULT, watch=seen.append)
    assert [c["name"] for c in seen[0]] == [c["name"] for c in seen[-1]] == [r.name for r in results]
    assert seen[-1][-1]["state"] == "skip"  # tests that were not allowed to run never look like a pass


def test_saved_steps_do_not_change_what_the_reviewer_approves(project):
    site = scanner.scan(project)[0]
    reviews = review.Reviews(project)
    draft = drafter.write_draft(project, site, RSA_VAULT, lambda q: reply(PQC_VAULT), "test")
    record = reviews.save(site, RSA_VAULT, draft)
    assert record["steps"] and review.fingerprint(record) == review.fingerprint(record | {"steps": []})
    trail = steps.Trail()
    trail.expect("check", "apply")
    assert reviews.approve(record["id"], "Priya", record["after_sha256"], trail)["status"] == "approved"
    assert [step["key"] for step in trail.view()] == ["check", "apply"] and len(trail.view()[0]["checks"]) == 6


def test_opening_a_project_goes_through_its_steps(project):
    trail = steps.Trail()
    workspace.Workspace(str(project.root), "off", progress=trail)
    assert states(trail) == [("get", 1, "ok"), ("scan", 1, "ok"), ("rank", 1, "ok")]
    assert "1 uses old crypto" in trail.view()[1]["detail"]


def test_antigravity_passes_on_thoughts_and_text():
    import asyncio

    from acp import schema as s

    heard = []
    client = antigravity._RestrictedClient(lambda *said: heard.append(said))
    say = lambda kind, name, text: kind(session_update=name, content=s.TextContentBlock(type="text", text=text))
    asyncio.run(client.session_update("1", say(s.AgentThoughtChunk, "agent_thought_chunk", "Hm")))
    asyncio.run(client.session_update("1", say(s.AgentMessageChunk, "agent_message_chunk", '{"code"')))
    assert heard == [("thinking", "Hm"), ("writing", '{"code"')] and client.chunks == ['{"code"']


def _wait(client, ready):
    for _ in range(200):
        now = client.get("/api/jobs").get_json()
        if ready(now):
            return now
        time.sleep(0.05)
    pytest.fail(f"never got there: {now}")


def test_the_page_can_follow_a_draft_while_it_runs(project, monkeypatch):
    go = threading.Event()

    def ask(question):
        if question.tier == "fast":
            return {"files": []}
        question.listen("thinking", "Use a KEM.")
        question.listen("writing", '{"code": "import os\\n')
        assert go.wait(20)
        return reply(PQC_VAULT)

    status = ai.AIStatus("antigravity", "Antigravity", True, True)
    monkeypatch.setattr(ai, "resolve", lambda name="auto": (status, "test", ask))
    monkeypatch.setattr(ai, "providers", lambda mode="auto": {"antigravity": status, "claude": ai.AIStatus("claude-code", "Claude Code", False, False)})
    app = web.create_app(str(project.root))
    client, headers = app.test_client(), {"X-Pqshift-Token": app.config["TOKEN"]}
    app.config["OPEN"](str(project.root))
    _wait(client, lambda now: not now["opening"]["running"])
    item = client.get("/api/state").get_json()["items"][0]
    assert item["becomes"] == ["ML-KEM-768"]

    assert client.post("/api/draft", json={"path": "app/vault.py", "run_tests": False}, headers=headers).status_code == 202
    now = _wait(client, lambda now: any(s.get("code") for s in now["jobs"]["app/vault.py"]["steps"]))
    shown = {step["key"]: step for step in now["jobs"]["app/vault.py"]["steps"]}
    assert shown["think"]["text"] == "Use a KEM." and shown["write"]["code"] == "import os" and shown["check"]["state"] == "wait"
    first = client.get("/api/state").get_json()["jobs"]["app/vault.py"]["steps"]
    assert [step["key"] for step in first] == ["read", "think", "write", "check"]  # a reload shows them at once
    go.set()
    _wait(client, lambda now: not now["jobs"]["app/vault.py"]["running"])
    draft = client.get("/api/state").get_json()["items"][0]["draft"]
    assert draft["status"] == "ready" and [step["key"] for step in draft["steps"]] == ["read", "think", "write", "check"]


def test_a_failed_job_keeps_the_step_that_failed(project, monkeypatch):
    def ask(question):
        if question.tier == "fast":
            return {"files": []}
        raise ai.AIError("The model is away")

    status = ai.AIStatus("antigravity", "Antigravity", True, True)
    monkeypatch.setattr(ai, "resolve", lambda name="auto": (status, "test", ask))
    monkeypatch.setattr(ai, "providers", lambda mode="auto": {"antigravity": status, "claude": status})
    app = web.create_app(str(project.root))
    client = app.test_client()
    app.config["OPEN"](str(project.root))
    _wait(client, lambda now: not now["opening"]["running"])
    client.post("/api/draft", json={"path": "app/vault.py"}, headers={"X-Pqshift-Token": app.config["TOKEN"]})
    job = _wait(client, lambda now: not now["jobs"]["app/vault.py"]["running"])["jobs"]["app/vault.py"]
    assert job["error"] == "The model is away"
    assert [step["key"] for step in job["steps"] if step["state"] == "bad"] == ["think"]
