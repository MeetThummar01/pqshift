"""The review page. It only listens on this computer."""

import secrets
import threading

from flask import Flask, abort, jsonify, render_template, request

from pqshift import drafter, ranking, review, scanner
from pqshift.cli import find_site
from pqshift.config import ConfigError, Project

EXPECTED_ERRORS = (ConfigError, scanner.ScanError, drafter.DraftError, review.ReviewError)


def create_app(project: Project, ai: str = "auto") -> Flask:
    app = Flask(__name__)
    app.config["TOKEN"] = secrets.token_urlsafe(32)
    reviews = review.Reviews(project)
    jobs: dict[str, dict] = {}
    jobs_lock = threading.Lock()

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
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Exception)
    def explain(error):
        if isinstance(error, EXPECTED_ERRORS):
            return jsonify(error=str(error)), 409
        if hasattr(error, "code"):
            return jsonify(error=error.description), error.code
        app.logger.exception("Unexpected error")
        return jsonify(error="Something went wrong. The terminal running pqshift has the details."), 500

    @app.get("/")
    def page():
        return render_template("index.html", token=app.config["TOKEN"], project=project.root.name)

    @app.get("/favicon.ico")
    def no_icon():
        return "", 204

    @app.get("/api/state")
    def state():
        items, listed = [], set()
        for item in ranking.rank(project, scanner.scan(project)):
            listed.add(item.site.path)
            items.append(_item(item, reviews.latest(item.site.path)))
        for path, asset in project.assets.items():
            latest = None if path in listed else reviews.latest(path)
            if latest and latest["status"] == review.APPROVED:
                items.append(_clean_item(asset, latest))
        entries, intact = reviews.history()
        return jsonify(items=items, log=entries[::-1], log_intact=intact, jobs=jobs)

    @app.get("/api/jobs")
    def job_list():
        return jsonify(jobs)

    @app.post("/api/draft")
    def draft():
        path = _field("path")
        with jobs_lock:
            if jobs.get(path, {}).get("running"):
                raise review.ReviewError(f"A draft for {path} is already being written.")
            jobs[path] = {"running": True, "message": "Starting", "error": ""}
        try:
            site = find_site(project, path)
        except Exception:
            jobs.pop(path)
            raise
        threading.Thread(target=_draft, args=(site,), daemon=True).start()
        return jsonify(jobs[path]), 202

    def _draft(site):
        job = jobs[site.path]
        try:
            before = review.read_source(project, site.path)
            name, ask = drafter.choose_source(ai)
            last = reviews.latest(site.path)
            reason = last["reason"] if last and last["status"] == review.REJECTED else ""
            result = drafter.write_draft(
                project, site, before, ask, name, reason, progress=lambda m: job.update(message=m)
            )
            reviews.save(site, before, result)
        except EXPECTED_ERRORS as error:
            job["error"] = str(error)
        except Exception:
            app.logger.exception("Drafting failed")
            job["error"] = "Drafting failed. The terminal running pqshift has the details."
        finally:
            job["running"] = False

    @app.post("/api/approve")
    def approve():
        reviews.approve(_field("draft"), _field("reviewer"), _field("sha256"))
        return jsonify(ok=True)

    @app.post("/api/reject")
    def reject():
        reviews.reject(_field("draft"), _field("reviewer"), _field("reason"))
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
    return {k: record[k] for k in keep if k in record} | {"diff": review.diff(record)}


def _item(item: ranking.Ranked, latest: dict | None) -> dict:
    site, asset = item.site, item.asset
    return {
        "path": site.path, "score": item.score, "band": "Upgraded" if site.legacy_only else item.band,
        "data": asset.data, "owner": asset.owner, "algorithms": site.algorithms, "roles": site.roles,
        "draftable": site.draftable, "upgraded": site.legacy_only,
        "parts": [vars(part) for part in item.parts],
        "findings": [
            {"line": f.line, "message": f.message, "snippet": f.snippet} for f in site.findings
        ],
        "draft": _draft_view(latest),
    }


def _clean_item(asset, latest: dict) -> dict:
    """An upgraded file the scanner has nothing left to say about."""
    return {
        "path": asset.path, "score": 0, "band": "Upgraded", "data": asset.data, "owner": asset.owner,
        "algorithms": [], "roles": latest["roles"], "draftable": False, "upgraded": True,
        "parts": [], "findings": [], "draft": _draft_view(latest),
    }


def serve(project: Project, port: int, ai: str) -> None:
    print(f"Review page: http://127.0.0.1:{port}  (Ctrl+C to stop)")
    create_app(project, ai).run(host="127.0.0.1", port=port, threaded=True)
