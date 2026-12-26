"""One opened project: its scan, its ranking and its drafts. The command line and the page both use this."""

import os
import threading
from collections.abc import Callable
from datetime import date

from pqshift import ai as ai_mod, checks, drafter, migrate, milestones, plan, ranking, review, scanner, signing, target, triage

ERRORS = (
    target.TargetError, ai_mod.AIError, scanner.ScanError, drafter.DraftError, review.ReviewError, signing.SigningError, target.config.ConfigError,
)
Progress = Callable[[str], None]


def quiet(message: str) -> None:
    pass


class Workspace:
    def __init__(self, where: str, ai: str = "auto", run_tests: bool | None = None, progress: Progress = quiet, model: str = ""):
        self._lock = threading.RLock()
        self.ai_mode = ai
        self.model = model or os.environ.get("PQSHIFT_MODEL", "")
        self.ai_status, self.ai_name, self.ask = ai_mod.resolve(ai)
        self.project = target.open_project(where, run_tests, progress)
        self.reviews = review.Reviews(self.project)
        self.report = scanner.survey(self.project, progress)
        self.note = triage.describe(self.project, self.report, self.ask, progress, model=self.model, ai_name=self.ai_name)
        if not self.ask and self.ai_status.provider == "antigravity" and self.ai_status.installed and self.ai_status.message and not self.note:
            self.note = self.ai_status.message

    def bind_ai(self, status: ai_mod.AIStatus | None = None) -> ai_mod.AIStatus:
        """Bind AI credentials synchronously so can_draft updates immediately after sign-in."""
        if status is not None and status.logged_in and status.provider == "antigravity":
            from pqshift import antigravity

            label = f"Antigravity ({status.account})" if status.account else "Antigravity (Google)"
            st, name, ask = status, label, antigravity.ask_antigravity
        else:
            st, name, ask = ai_mod.resolve(self.ai_mode)
        with self._lock:
            self.ai_status, self.ai_name, self.ask = st, name, ask
            if ask:
                self.note = ""
        return st

    def triage_ai(self, progress: Progress = quiet) -> None:
        """Run triage in the background once AI credentials are bound."""
        with self._lock:
            ask, name = self.ask, self.ai_name
        if not ask:
            return
        note = triage.describe(
            self.project, self.report, ask, progress, model=self.model, ai_name=name, lock=self._lock,
        )
        with self._lock:
            self.note = note

    def refresh_ai(self, progress: Progress = quiet, status: ai_mod.AIStatus | None = None) -> ai_mod.AIStatus:
        """Re-check AI credentials (for example after Google login) and triage without blocking state reads."""
        st = self.bind_ai(status)
        self.triage_ai(progress)
        return st

    @property
    def ranked(self) -> list[ranking.Ranked]:
        with self._lock:
            return ranking.rank(self.project, self.report.sites)

    def approved_paths(self) -> set[str]:
        with self._lock:
            return {
                path
                for path, record in self.reviews.latest_by_path().items()
                if record["status"] == review.APPROVED and record.get("kind", "upgrade") != "migration"
            }

    def milestones(self, today: date | None = None) -> dict:
        with self._lock:
            return milestones.evaluate(self.project, self.ranked, approved_paths=self.approved_paths(), today=today)

    def plan(self) -> str:
        with self._lock:
            return plan.write(self.project, self.ranked, self.report, self.note, approved_paths=self.approved_paths())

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
        """Have AI write a replacement, check it and save it for review."""
        with self._lock:
            ask, status, ai_name, model = self.ask, self.ai_status, self.ai_name, self.model
        if not ask:
            if status.installed and not status.logged_in:
                raise ai_mod.AuthRequiredError(status.message or "Sign in with Google (`pqshift login`) to draft changes.")
            raise ai_mod.AIError(status.message or "Drafting needs Antigravity (`agy login`) or Claude.")
        site = self.site(path)
        project = self.project if run_tests is None else self.project.with_tests(run_tests)
        before = review.read_source(project, site.path)
        last = self.reviews.latest(site.path)
        reason = last["reason"] if last and last["status"] == review.REJECTED else ""
        result = drafter.write_draft(project, site, before, ask, ai_name, reason, progress, model=model)
        return self.reviews.save(site, before, result)

    def migrate_draft(self, path: str, progress: Progress = quiet) -> dict:
        """Draft a standalone migration script for an already-upgraded stored-data Python file."""
        path = path.replace("\\", "/")
        with self._lock:
            ask, status, ai_name, model = self.ask, self.ai_status, self.ai_name, self.model
            found = next((s for s in (*self.report.sites, *self.report.waiting, *self.report.leave) if s.path == path), None)
        if not ask:
            if status.installed and not status.logged_in:
                raise ai_mod.AuthRequiredError(status.message or "Sign in with Google (`pqshift login`) to draft migrations.")
            raise ai_mod.AIError(status.message or "Drafting needs Antigravity (`agy login`) or Claude.")
        if found is None:
            raise review.ReviewError(f"The scan found no legacy readers in {path}.")
        if not found.legacy_only:
            raise review.ReviewError(f"{path} must be upgraded with legacy readers before drafting a migration script.")
        if not path.endswith(".py"):
            raise review.ReviewError("Migration script drafting currently supports Python files only.")
        asset = self.project.asset(path)
        if not asset.declared or not asset.stored:
            raise review.ReviewError(f"{path} must be declared with stored = true in pqshift.toml.")
        source = review.read_source(self.project, path)
        script_path = migrate.script_relpath(path)
        dest = self.project.state_dir / script_path
        before = dest.read_bytes().decode("utf-8") if dest.exists() else ""
        last = self.reviews.latest(script_path)
        reason = last["reason"] if last and last["status"] == review.REJECTED else ""
        result = migrate.draft_migration(self.project, found, source, ask, ai_name, reason, progress, model=model)
        return self.reviews.save(found, before, result, kind="migration", source_path=path)

    def approve(self, draft_id: str, reviewer: str, seen_sha256: str) -> dict:
        record = self.reviews.approve(draft_id, reviewer, seen_sha256)
        paths = [] if record.get("kind") == "migration" else [record["path"], *(edit["path"] for edit in record.get("edits", []))]
        rescanned = {path: scanner.findings_in(self.project.root, path) for path in paths}
        with self._lock:
            for path in paths:
                scanner.rescan(self.project, self.report, path, findings=rescanned[path])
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
