"""One opened project: its scan, its ranking and its drafts. The command line and the page both use this."""

import os
import threading
from collections.abc import Callable

from pqshift import checks, claude, drafter, plan, ranking, review, scanner, target, triage

ERRORS = (
    target.TargetError, claude.ClaudeError, scanner.ScanError, drafter.DraftError, review.ReviewError, target.config.ConfigError,
)
Progress = Callable[[str], None]


def quiet(message: str) -> None:
    pass


class Workspace:
    def __init__(self, where: str, ai: str = "auto", run_tests: bool | None = None, progress: Progress = quiet, model: str = ""):
        self._lock = threading.RLock()
        self.model = model or os.environ.get("PQSHIFT_MODEL", "")
        self.ai_name, self.ask = claude.choose(ai)
        self.project = target.open_project(where, run_tests, progress)
        self.reviews = review.Reviews(self.project)
        self.report = scanner.survey(self.project, progress)
        self.note = triage.describe(self.project, self.report, self.ask, progress, model=self.model)

    @property
    def ranked(self) -> list[ranking.Ranked]:
        with self._lock:
            return ranking.rank(self.project, self.report.sites)

    def plan(self) -> str:
        with self._lock:
            return plan.write(self.project, self.ranked, self.report, self.note)

    def site(self, path: str) -> scanner.Site:
        """Return the scanned file at this path, if a draft makes sense for it."""
        path = path.replace("\\", "/")
        with self._lock:
            for site in (*self.report.sites, *self.report.waiting, *self.report.leave):
                if site.path != path:
                    continue
                if site.legacy_only:
                    raise review.ReviewError(f"{path} is already upgraded. It only uses the old algorithm to read old records.")
                if not site.draftable:
                    raise review.ReviewError(f"pqshift can't draft {path}. {site.reason or site.step}")
                return site
        raise review.ReviewError(f"The scan found nothing to fix in {path}.")

    def draft(self, path: str, run_tests: bool | None = None, progress: Progress = quiet) -> dict:
        """Have Claude write a replacement, check it and save it for review."""
        if not self.ask:
            raise claude.ClaudeError("Drafting needs Claude. Log in with Claude Code or set ANTHROPIC_API_KEY.")
        site = self.site(path)
        project = self.project if run_tests is None else self.project.with_tests(run_tests)
        before = review.read_source(project, site.path)
        last = self.reviews.latest(site.path)
        reason = last["reason"] if last and last["status"] == review.REJECTED else ""
        result = drafter.write_draft(project, site, before, self.ask, self.ai_name, reason, progress, model=self.model)
        return self.reviews.save(site, before, result)

    def approve(self, draft_id: str, reviewer: str, seen_sha256: str) -> dict:
        with self._lock:
            record = self.reviews.approve(draft_id, reviewer, seen_sha256)
            for path in (record["path"], *(edit["path"] for edit in record.get("edits", []))):
                scanner.rescan(self.project, self.report, path)
            for site in self.report.sites:
                site.step = site.step or triage.default_step(site, self.project)
            return record

    def test_command(self, path: str) -> str:
        found = checks.test_plan(self.project, path)
        if not found:
            return ""
        folder, command = found
        name = command[0].replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return " ".join([name, *command[1:]]) + (f" in {folder}" if folder != "." else "")
