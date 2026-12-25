"""Saves drafts and applies one only after a named person approves it."""

import hashlib
import json
import os
import re
import secrets
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from difflib import unified_diff

from pqshift import checks
from pqshift.config import Project
from pqshift.drafter import Draft
from pqshift.scanner import Site

READY, FAILED, APPROVED, REJECTED = "ready", "failed", "approved", "rejected"
_lock = threading.RLock()


class ReviewError(Exception):
    pass


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_source(project: Project, path: str) -> str:
    """Read a source file exactly as stored, including its line endings."""
    return (project.root / path).read_bytes().decode("utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Reviews:
    def __init__(self, project: Project):
        self.project = project
        self.drafts_dir = project.state_dir / "drafts"
        self.log_path = project.state_dir / "log.jsonl"

    # Drafts

    def save(self, site: Site, before: str, draft: Draft) -> dict:
        code = draft.code.replace("\n", "\r\n") if "\r\n" in before else draft.code
        record = {
            "id": f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(3)}",
            "path": site.path,
            "created": _now(),
            "status": READY if draft.passed else FAILED,
            "roles": site.roles,
            "algorithms": site.algorithms,
            "before": before,
            "after": code,
            "after_sha256": digest(code),
            "summary": draft.summary,
            "look_closely_at": draft.look_closely_at,
            "before_release": draft.before_release,
            "checks": [asdict(check) for check in draft.checks],
            "attempts": draft.attempts,
            "failures": draft.failures,
            "source": draft.source,
        }
        with _lock:
            self._write(record)
            self._log("draft saved", record, by="pqshift", status=record["status"])
        return record

    def get(self, draft_id: str) -> dict:
        path = self.drafts_dir / f"{draft_id}.json"
        if not re.fullmatch(r"[0-9a-f-]+", draft_id) or not path.is_file():
            raise ReviewError(f"There is no draft {draft_id}.")
        return json.loads(path.read_text(encoding="utf-8"))

    def latest(self, path: str) -> dict | None:
        """Return the newest draft for a source file."""
        for file in sorted(self.drafts_dir.glob("*.json"), reverse=True):
            record = json.loads(file.read_text(encoding="utf-8"))
            if record["path"] == path:
                return record
        return None

    def _write(self, record: dict) -> None:
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        _replace(self.drafts_dir / f"{record['id']}.json", json.dumps(record, indent=2))

    # Decisions

    def approve(self, draft_id: str, reviewer: str, seen_sha256: str) -> dict:
        """Check the draft again and write it to the source file.

        `seen_sha256` is the hash of the code the reviewer was shown. If the draft or the
        source file has changed since then, nothing is written.
        """
        reviewer = _named(reviewer)
        with _lock:
            record = self.get(draft_id)
            if record["status"] != READY:
                raise ReviewError(f"This draft is {record['status']}, so it can't be approved.")
            if not digest(record["after"]) == record["after_sha256"] == seen_sha256:
                raise ReviewError("The draft is not the one you reviewed. Reload and read it again.")
            if read_source(self.project, record["path"]) != record["before"]:
                raise ReviewError(f"{record['path']} has changed since this draft was written. Draft it again.")

            # Other files may have changed since the draft was tested, so test it again.
            site = Site(record["path"], [], record["algorithms"], record["roles"])
            results = checks.run_all(self.project, site, record["before"], record["after"])
            record["checks"] = [asdict(check) for check in results]
            if not results[-1].passed:
                record["status"] = FAILED
                self._write(record)
                self._log("approval blocked", record, by=reviewer, reason=results[-1].name)
                raise ReviewError(f"Nothing was changed. This check now fails: {results[-1].name}.")
            if read_source(self.project, record["path"]) != record["before"]:
                raise ReviewError(f"{record['path']} changed while the checks ran. Draft it again.")

            _replace(self.project.root / record["path"], record["after"])
            record |= {"status": APPROVED, "decided": _now(), "reviewer": reviewer}
            self._write(record)
            self._log("approved and applied", record, by=reviewer)
        return record

    def reject(self, draft_id: str, reviewer: str, reason: str) -> dict:
        reviewer, reason = _named(reviewer), reason.strip()
        if not reason:
            raise ReviewError("Say why, so the next draft can fix it.")
        with _lock:
            record = self.get(draft_id)
            if record["status"] not in (READY, FAILED):
                raise ReviewError(f"This draft is already {record['status']}.")
            record |= {"status": REJECTED, "decided": _now(), "reviewer": reviewer, "reason": reason}
            self._write(record)
            self._log("rejected", record, by=reviewer, reason=reason)
        return record

    # Log. Each line holds the hash of the line before it, so an edit breaks the chain.

    def _log(self, event: str, record: dict, by: str, **extra) -> None:
        lines = self._log_lines()
        entry = {
            "time": _now(), "event": event, "by": by, "path": record["path"], "draft": record["id"],
            "before_sha256": digest(record["before"]), "after_sha256": record["after_sha256"],
            **extra, "previous": digest(lines[-1]) if lines else "",
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry, sort_keys=True) + "\n")

    def _log_lines(self) -> list[str]:
        return self.log_path.read_text(encoding="utf-8").splitlines() if self.log_path.exists() else []

    def history(self) -> tuple[list[dict], bool]:
        """Return log entries, oldest first, and whether the chain is unbroken."""
        previous, entries, intact = "", [], True
        for line in self._log_lines():
            entry = json.loads(line)
            intact = intact and entry["previous"] == previous
            previous = digest(line)
            entries.append(entry)
        return entries, intact


def _named(reviewer: str) -> str:
    reviewer = reviewer.strip()
    if not reviewer:
        raise ReviewError("Enter the reviewer's name.")
    return reviewer


def _replace(path, text: str) -> None:
    """Write a file in one step, so a crash can't leave half of it behind."""
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)


def diff(record: dict) -> str:
    return "\n".join(
        unified_diff(
            record["before"].splitlines(), record["after"].splitlines(),
            f"current/{record['path']}", f"draft/{record['path']}", lineterm="",
        )
    )
