"""The review page. It only listens on this computer."""

import secrets
import threading
import webbrowser

from flask import Flask, Response, abort, jsonify, render_template, request

from pqshift import ai as ai_mod, antigravity, plan, ranking, review, target
from pqshift.workspace import ERRORS, Workspace


def create_app(where: str = "", ai: str = "auto", run_tests: bool | None = None, model: str = "") -> Flask:
    app = Flask(__name__)
    app.config["TOKEN"] = secrets.token_urlsafe(32)
    app.config["MAX_CONTENT_LENGTH"] = 1_000_000
    spaces: dict[str, Workspace] = {}  # holds the open project under "now"
    opening = {"running": False, "message": "", "error": "", "target": ""}
    jobs: dict[str, dict] = {}
    ai_login = {"running": False, "error": ""}
    ai_cached: dict[str, ai_mod.AIStatus | None] = {"status": None}
    lock = threading.RLock()

    def current_ai(refresh: bool = False) -> dict:
        with lock:
            now = spaces.get("now")
            login_snap = dict(ai_login)
            cached = ai_cached["status"]
        if now is not None and not refresh:
            st = now.ai_status
        elif cached is not None and not refresh:
            st = cached
        else:
            st = ai_mod.status(ai)
            with lock:
                ai_cached["status"] = st
        return {
            "provider": st.provider,
            "label": st.label,
            "installed": st.installed,
            "logged_in": st.logged_in,
            "account": st.account,
            "message": st.message,
            "login_running": login_snap["running"],
            "login_error": login_snap["error"],
        }

    def space() -> Workspace:
        with lock:
            if "now" not in spaces:
                raise review.ReviewError("Open a project first.")
            return spaces["now"]

    def start_opening(link: str) -> None:
        with lock:
            if opening["running"]:
                raise review.ReviewError("A scan is already running.")
            if ai_login["running"]:
                raise review.ReviewError("Google sign-in is still in progress. Finish signing in, then open a project.")
            if any(job["running"] for job in jobs.values()):
                raise review.ReviewError("AI is still writing a draft. Wait for it, then open another project.")
            opening.update(running=True, message="Starting", error="", target=link)
        threading.Thread(target=_open, args=(link,), daemon=True).start()

    def _open(link: str) -> None:
        def report_progress(message: str) -> None:
            with lock:
                opening["message"] = message

        try:
            opened = Workspace(link, ai, run_tests, report_progress, model=model)
            with lock:
                jobs.clear()
                spaces["now"] = opened
                ai_cached["status"] = opened.ai_status
        except ERRORS as error:
            with lock:
                opening["error"] = str(error)
        except Exception:
            app.logger.exception("Opening failed")
            with lock:
                opening["error"] = "The scan failed. The terminal running pqshift has the details."
        finally:
            with lock:
                opening["running"] = False

    app.config["OPEN"] = start_opening

    @app.before_request
    def only_this_page():
        # Approving changes source code, so other websites and hosts must not be able to call this.
        if request.host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            abort(403)
        if request.method == "POST":
            sent = request.headers.get("X-Pqshift-Token", "")
            if not secrets.compare_digest(sent.encode(), app.config["TOKEN"].encode()):
                abort(403)

    @app.after_request
    def lock_down(response):
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Exception)
    def explain(error):
        if isinstance(error, ERRORS):
            return jsonify(error=str(error)), 409
        if hasattr(error, "code"):
            return jsonify(error=error.description), error.code
        app.logger.exception("Unexpected error")
        return jsonify(error="Something went wrong. The terminal running pqshift has the details."), 500

    @app.get("/")
    def page():
        sample = str(target.SAMPLE) if target.SAMPLE.is_dir() else ""
        return render_template("index.html", token=app.config["TOKEN"], sample=sample)

    @app.get("/favicon.ico")
    def no_icon():
        return "", 204

    @app.get("/api/state")
    def state():
        with lock:
            opening_snap = dict(opening)
            jobs_snap = {k: dict(v) for k, v in jobs.items()}
            now = spaces.get("now")
        ai_info = current_ai()
        if now is None:
            return jsonify(project=None, opening=opening_snap, ai=ai_info, items=[], jobs={}, log=[], log_intact=True)
        with now._lock:
            items, listed = [], set()
            ranked = now.ranked
            for item in ranked:
                listed.add(item.site.path)
                items.append(_item(now, item, now.reviews.latest(item.site.path)))
            for record in now.reviews.approved():
                if record["path"] not in listed:
                    items.append(_clean_item(now, record))
            entries, intact = now.reviews.history()
            return jsonify(
                project=now.project.name, headline=plan.headline(ranked, now.report), note=now.note, opening=opening_snap,
                ai=ai_info, can_draft=bool(now.ask), run_tests=now.project.run_tests, items=items, aside=_aside(now),
                log=entries[::-1], log_intact=intact, jobs=jobs_snap,
            )

    @app.get("/api/jobs")
    def job_list():
        with lock:
            return jsonify(jobs={k: dict(v) for k, v in jobs.items()}, opening=dict(opening), ai_login=dict(ai_login))

    @app.get("/api/ai/status")
    def ai_status():
        return jsonify(current_ai(refresh=True))

    @app.post("/api/ai/login")
    def ai_login_start():
        with lock:
            if ai_login["running"]:
                raise review.ReviewError("Google sign-in is already in progress.")
            ai_login.update(running=True, error="")
            snap = dict(ai_login)
        threading.Thread(target=_run_login, daemon=True).start()
        return jsonify(snap), 202

    def _run_login() -> None:
        try:
            st = antigravity.login()
            with lock:
                ai_cached["status"] = st
                ai_login["running"] = False
                now = spaces.get("now")
            if now is not None:
                refreshed = now.refresh_ai(status=st)
                with lock:
                    ai_cached["status"] = refreshed
        except ERRORS as error:
            with lock:
                ai_login["error"] = str(error)
        except Exception:
            app.logger.exception("Google sign-in failed")
            with lock:
                ai_login["error"] = "Google sign-in failed. Check the terminal for details."
        finally:
            with lock:
                ai_login["running"] = False

    @app.get("/plan.md")
    def plan_file():
        now = space()
        name = "".join(c if c.isalnum() or c in "-_" else "-" for c in now.project.name)
        return Response(
            now.plan(), mimetype="text/markdown", headers={"Content-Disposition": f'attachment; filename="pqshift-plan-{name}.md"'},
        )

    @app.post("/api/open")
    def open_project():
        start_opening(_field("target"))
        with lock:
            return jsonify(dict(opening)), 202

    @app.post("/api/draft")
    def draft():
        path = _field("path")
        allow = (request.get_json(silent=True) or {}).get("run_tests")
        if allow is not None and type(allow) is not bool:
            abort(400, "run_tests must be true or false.")
        now = space()
        now.site(path)
        with lock:
            if opening["running"]:
                raise review.ReviewError("A scan is running. Wait for it to finish.")
            if jobs.get(path, {}).get("running"):
                raise review.ReviewError(f"A draft for {path} is already being written.")
            jobs[path] = {"running": True, "message": "Starting", "error": ""}
            job_snap = dict(jobs[path])
        threading.Thread(target=_draft, args=(now, path, allow), daemon=True).start()
        return jsonify(job_snap), 202

    def _draft(now: Workspace, path: str, allow: bool | None) -> None:
        def report_progress(message: str) -> None:
            with lock:
                if path in jobs:
                    jobs[path]["message"] = message

        try:
            now.draft(path, allow, report_progress)
        except ERRORS as error:
            with lock:
                if path in jobs:
                    jobs[path]["error"] = str(error)
        except Exception:
            app.logger.exception("Drafting failed")
            with lock:
                if path in jobs:
                    jobs[path]["error"] = "Drafting failed. The terminal running pqshift has the details."
        finally:
            with lock:
                if path in jobs:
                    jobs[path]["running"] = False

    @app.post("/api/approve")
    def approve():
        space().approve(_field("draft"), _field("reviewer"), _field("sha256"))
        return jsonify(ok=True)

    @app.post("/api/reject")
    def reject():
        space().reviews.reject(_field("draft"), _field("reviewer"), _field("reason"))
        return jsonify(ok=True)

    return app


def _field(name: str) -> str:
    value = (request.get_json(silent=True) or {}).get(name)
    if not isinstance(value, str):
        abort(400, f"Missing {name}.")
    return value


def _draft_view(record: dict | None) -> dict | None:
    if not record:
        return None
    keep = (
        "id", "status", "created", "summary", "look_closely_at", "before_release", "checks",
        "attempts", "failures", "source", "after_sha256", "reviewer", "decided", "reason",
    )
    return {k: record[k] for k in keep if k in record} | {
        "diff": review.diff(record), "also": [edit["path"] for edit in record.get("edits", [])],
    }


def _item(space: Workspace, item: ranking.Ranked, latest: dict | None) -> dict:
    site, asset = item.site, item.asset
    return {
        "path": site.path, "score": item.score, "band": "Upgraded" if site.legacy_only else item.band,
        "data": asset.data, "owner": asset.owner, "algorithms": site.algorithms, "step": site.step, "action": site.action,
        "draftable": site.draftable, "upgraded": site.legacy_only, "tests": space.test_command(site.path) if site.draftable else "",
        "parts": [vars(part) for part in item.parts],
        "findings": [{"file": f.file, "line": f.line, "message": f.message, "snippet": f.snippet} for f in site.findings[:40]],
        "draft": _draft_view(latest),
    }


def _clean_item(space: Workspace, record: dict) -> dict:
    """An upgraded file the scanner has nothing left to say about."""
    asset = space.project.asset(record["path"])
    return {
        "path": record["path"], "score": 0, "band": "Upgraded", "data": asset.data, "owner": asset.owner,
        "algorithms": [], "step": "", "action": "", "draftable": False, "upgraded": True, "tests": "",
        "parts": [], "findings": [], "draft": _draft_view(record),
    }


def _aside(space: Workspace) -> list[dict]:
    """Everything the scan saw that isn't work for this project."""
    report = space.report
    waiting = [{"text": reason, "files": paths[:50], "count": len(paths)} for reason, paths in plan.groups(report.waiting)]
    return [
        {"title": f"Waiting for others ({len(report.waiting)})", "rows": waiting},
        {"title": f"Already post-quantum ({len(report.done)})",
         "rows": [{"text": f.message, "files": [f"{f.file}, line {f.line}"], "count": 1} for f in report.done[:50]]},
        {"title": f"No change needed, according to AI ({len(report.leave)})",
         "rows": [{"text": s.step, "files": [s.path], "count": 1} for s in report.leave]},
        {"title": f"Other security problems ({len(report.other)})",
         "rows": [{"text": f.message, "files": [f"{f.file}, line {f.line}"], "count": 1} for f in report.other[:50]]},
    ]


def serve(where: str, port: int, ai: str, open_browser: bool = True, model: str = "") -> None:
    app = create_app(where, ai, model=model)
    address = f"http://127.0.0.1:{port}"
    print(f"Review page: {address}  (Ctrl+C to stop)")
    if where:
        app.config["OPEN"](where)
    if open_browser:
        threading.Timer(1.0, webbrowser.open, [address]).start()
    app.run(host="127.0.0.1", port=port, threaded=True)
