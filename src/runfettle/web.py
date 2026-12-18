import hmac
import json
import secrets
import sqlite3
import threading
import time
from datetime import UTC, datetime

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException, SecurityError

from . import accounts, control
from .accounts import COOKIE, SESSION_SECONDS
from .connector import tool_list
from .contracts import Conflict, Forbidden, Invalid, ServiceUnavailable, read_json, spec_from
from .evaluation import DATASET, evaluate
from .replay import export, replay

LOGIN_COOKIE = "runfettle_login"
PAGE_SIZE = 30
STATUSES = (
    "queued",
    "running",
    "waiting",
    "succeeded",
    "failed",
    "denied",
    "cancelled",
    "expired",
    "uncertain",
)


def app_for(db, model, *, secure=False, hosts=("127.0.0.1",)):
    app = Flask(__name__)
    app.config.update(
        TRUSTED_HOSTS=list(hosts),
        MAX_CONTENT_LENGTH=8192,
        MAX_FORM_MEMORY_SIZE=8192,
        MAX_FORM_PARTS=12,
    )
    guard = threading.Lock()
    recent_logins = []
    evaluation_slot = threading.Lock()

    @app.template_filter()
    def time_display(value):
        return datetime.fromtimestamp(value, UTC).strftime("%b %d, %H:%M:%S UTC")

    @app.template_filter()
    def time_iso(value):
        return datetime.fromtimestamp(value, UTC).isoformat()

    def authorize_at(conn):
        actor = accounts.principal(conn, request.cookies.get(COOKIE, ""))
        if actor is None or actor["csrf"] != g.user["csrf"]:
            abort(403, "Your session changed. Sign in again.")
        return actor

    def token_match(value, expected):
        return value.isascii() and expected.isascii() and hmac.compare_digest(value, expected)

    def page_number():
        value = request.args.get("page", "1")
        if not value.isascii() or not value.isdecimal() or len(value) > 5 or not int(value):
            abort(400, "Invalid page number.")
        return int(value)

    @app.before_request
    def session():
        if request.endpoint in (None, "static", "sign_in"):
            return
        with db.connect() as conn:
            g.user = accounts.principal(conn, request.cookies.get(COOKIE, ""))
        if not g.user:
            if request.path.endswith("/trace.json"):
                abort(401, "Sign in to view the execution record.")
            return redirect(url_for("sign_in"), code=303)
        if request.method == "POST" and not token_match(
            request.form.get("csrf", ""), g.user["csrf"]
        ):
            abort(403, "Reopen the form to refresh its session token.")

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; "
            "base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.errorhandler(SecurityError)
    def host_error(_error):
        return app.response_class("Invalid request host.\n", status=400, mimetype="text/plain")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return render_template("error.html", title=error.name, detail=error.description), error.code

    @app.errorhandler(ValueError)
    def domain_error(error):
        status = {Forbidden: 403, Conflict: 409, ServiceUnavailable: 503, Invalid: 400}.get(
            type(error), 400
        )
        return render_template(
            "error.html", title="Operation unavailable", detail=str(error)
        ), status

    @app.errorhandler(sqlite3.OperationalError)
    def data_error(error):
        app.logger.error("SQLite operation failed: %s", error.sqlite_errorname)
        return render_template(
            "error.html",
            title="State temporarily unavailable",
            detail="Reload to retry the operation.",
        ), 503

    @app.route("/signin", methods=["GET", "POST"])
    def sign_in():
        if request.method == "GET":
            nonce = secrets.token_urlsafe(32)
            response = app.make_response(
                render_template("signin.html", title="Sign in", csrf=nonce)
            )
            response.set_cookie(
                LOGIN_COOKIE, nonce, max_age=600, httponly=True, secure=secure, samesite="Strict"
            )
            return response
        nonce = request.cookies.get(LOGIN_COOKIE, "")
        if len(nonce) != 43 or not token_match(request.form.get("csrf", ""), nonce):
            abort(403, "Reload the sign-in form before retrying.")
        timestamp = time.monotonic()
        with guard:
            recent_logins[:] = [entry for entry in recent_logins if timestamp - entry < 60]
            if len(recent_logins) >= 30:
                abort(429, "Too many sign-in attempts. Try again in a minute.")
            recent_logins.append(timestamp)
        token = accounts.login(db, request.form.get("name", ""), request.form.get("password", ""))
        if not token:
            return render_template(
                "signin.html",
                title="Sign in",
                csrf=nonce,
                error="Sign-in details were not accepted.",
            ), 401
        with db.connect(write=True) as conn:
            previous = request.cookies.get(COOKIE, "")
            if len(previous) == 43 and previous.isascii():
                conn.execute(
                    "DELETE FROM sessions WHERE digest=?", (accounts.token_hash(previous),)
                )
        response = redirect(url_for("runs"), code=303)
        response.set_cookie(
            COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=secure, samesite="Strict"
        )
        response.delete_cookie(LOGIN_COOKIE, secure=secure, samesite="Strict")
        return response

    @app.post("/signout")
    def sign_out():
        with db.connect(write=True) as conn:
            conn.execute(
                "DELETE FROM sessions WHERE digest=?",
                (accounts.token_hash(request.cookies[COOKIE]),),
            )
        response = redirect(url_for("sign_in"), code=303)
        response.delete_cookie(COOKIE, secure=secure, samesite="Strict")
        return response

    @app.get("/")
    def runs():
        status = request.args.get("status", "")
        if status and status not in STATUSES:
            abort(400, "Unknown execution state.")
        page = page_number()
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT runs.*, versions.agent,versions.revision
                FROM runs JOIN versions ON runs.version=versions.id
                WHERE (?='' OR runs.status=?) ORDER BY runs.created DESC,runs.id DESC LIMIT ? OFFSET ?""",
                (status, status, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
            ).fetchall()
            states = {
                x["status"]: x["n"]
                for x in conn.execute("SELECT status,COUNT(*) AS n FROM runs GROUP BY status")
            }
            eligible = conn.execute(
                """SELECT d.agent,v.revision FROM deployments d JOIN versions v
                ON d.version=v.id WHERE d.model=? ORDER BY d.agent""",
                (model.fingerprint,),
            ).fetchall()
        return render_template(
            "runs.html",
            title="Executions",
            runs=rows[:PAGE_SIZE],
            states=states,
            model=model,
            page=page,
            status=status,
            more=len(rows) > PAGE_SIZE,
            statuses=STATUSES,
            agents=eligible,
            may_start=g.user["role"] in control.RUN_ROLES,
        )

    @app.post("/runs")
    def start():
        with db.connect(write=True) as conn:
            run_id = control.start(
                conn,
                authorize_at(conn),
                request.form.get("agent", ""),
                request.form.get("object_key", ""),
                request.form.get("note", ""),
                model=model.fingerprint,
            )
        return redirect(url_for("run_detail", run_id=run_id), code=303)

    @app.get("/runs/<run_id>")
    def run_detail(run_id):
        with db.connect() as conn:
            data = control.get_run(conn, run_id)
            ver = control.version(conn, data["version"])
            record = export(conn, run_id)
            review = conn.execute("SELECT * FROM decisions WHERE run=?", (run_id,)).fetchone()
        mine = data["requester"] == g.user["name"]
        can_review = (
            not mine and g.user["role"] in control.REVIEW_ROLES and data["status"] == "waiting"
        )
        owns = mine or g.user["role"] == "admin"
        can_cancel = (
            owns
            and data["status"] in control.ACTIVE
            and not (data["phase"] == "write" and data["attempts"])
        )
        configuration = spec_from(json.loads(ver["spec"]))
        can_retry = (
            owns
            and data["status"] == "failed"
            and data["phase"] != "write"
            and configuration.attempts > data["attempts"]
            and data["deadline"] > control.now_seconds()
            and (data["phase"] != "read" or data["tool_calls"] < configuration.tool_budget)
            and (
                data["phase"] != "infer" or configuration.token_budget - data["token_reserve"] >= 16
            )
        )
        return render_template(
            "run.html",
            title=f"Execution {run_id[:8]}",
            run=data,
            ver=ver,
            record=record,
            review=review,
            can_review=can_review,
            can_cancel=can_cancel,
            can_retry=can_retry,
            evidence=json.loads(data["evidence"] or "null"),
            result=json.loads(data["result"] or "null"),
            action=json.loads(data["action"] or "null"),
            config=configuration,
        )

    @app.post("/runs/<run_id>")
    def intervene(run_id):
        action = request.form.get("action")
        with db.connect(write=True) as conn:
            actor = authorize_at(conn)
            if action in ("allow", "deny"):
                control.approve(
                    conn,
                    actor,
                    run_id,
                    request.form.get("effect", ""),
                    action,
                    request.form.get("note", ""),
                )
            elif action == "cancel":
                control.cancel(conn, actor, run_id)
            elif action == "retry":
                control.retry(conn, actor, run_id)
            else:
                abort(400, "Unknown intervention.")
        return redirect(url_for("run_detail", run_id=run_id), code=303)

    @app.get("/runs/<run_id>/trace.json")
    def trace(run_id):
        with db.connect() as conn:
            return jsonify(export(conn, run_id))

    @app.get("/runs/<run_id>/replay")
    def replay_view(run_id):
        with db.connect() as conn:
            receipt = replay(export(conn, run_id))
        return render_template("replay.html", title="Execution replay", receipt=receipt)

    @app.get("/agents")
    def agents():
        page = page_number()
        with db.connect() as conn:
            versions = conn.execute(
                """SELECT v.*, d.version AS current,
                         (SELECT e.passed FROM evaluations e WHERE e.version=v.id ORDER BY e.id DESC LIMIT 1) AS passed
                         FROM versions v LEFT JOIN deployments d ON v.agent=d.agent
                         ORDER BY v.agent,v.revision DESC LIMIT ? OFFSET ?""",
                (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
            ).fetchall()
        return render_template(
            "agents.html",
            title="Agent versions",
            versions=versions[:PAGE_SIZE],
            can_create=g.user["role"] in control.VERSION_ROLES,
            page=page,
            more=len(versions) > PAGE_SIZE,
        )

    @app.post("/agents")
    def create_version():
        config = read_json(request.form.get("spec", ""))
        with db.connect(write=True) as conn:
            version_id = control.create_version(
                conn, authorize_at(conn), request.form.get("agent", ""), config
            )
        return redirect(url_for("version_detail", version_id=version_id), code=303)

    @app.get("/agents/<int:version_id>")
    def version_detail(version_id):
        if version_id > 2**63 - 1:
            abort(404)
        with db.connect() as conn:
            ver = control.version(conn, version_id)
            assessments = conn.execute(
                """SELECT * FROM evaluations WHERE version=?
                                       ORDER BY id DESC LIMIT 12""",
                (version_id,),
            ).fetchall()
            history = conn.execute(
                """SELECT * FROM deployment_history WHERE agent=?
                                    ORDER BY id DESC LIMIT 12""",
                (ver["agent"],),
            ).fetchall()
            active = conn.execute(
                "SELECT version,evaluation FROM deployments WHERE agent=?", (ver["agent"],)
            ).fetchone()
        latest = assessments[0] if assessments else None
        return render_template(
            "version.html",
            title=f"{ver['agent']} · v{ver['revision']}",
            ver=ver,
            config=spec_from(json.loads(ver["spec"])),
            latest=latest,
            assessments=assessments,
            cases=json.loads(latest["results"]) if latest else [],
            history=history,
            active=active,
            dataset=DATASET,
            may_eval=g.user["role"] in control.VERSION_ROLES,
            may_deploy=(g.user["role"] in control.REVIEW_ROLES and g.user["name"] != ver["actor"]),
            previously_active=any(item["version"] == version_id for item in history),
        )

    @app.post("/agents/<int:version_id>/evaluate")
    def test_version(version_id):
        if version_id > 2**63 - 1:
            abort(404)
        control.require(g.user, control.VERSION_ROLES)
        if not evaluation_slot.acquire(blocking=False):
            raise Conflict("another evaluation is already running")
        try:
            with db.connect() as conn:
                ver = control.version(conn, version_id)
            results = evaluate(spec_from(json.loads(ver["spec"])), model)
            with db.connect(write=True) as conn:
                control.save_evaluation(
                    conn, authorize_at(conn), version_id, DATASET, model.fingerprint, results
                )
        finally:
            evaluation_slot.release()
        return redirect(url_for("version_detail", version_id=version_id), code=303)

    @app.post("/agents/<int:version_id>/deploy")
    def deployment(version_id):
        if version_id > 2**63 - 1:
            abort(404)
        with db.connect(write=True) as conn:
            control.deploy(
                conn,
                authorize_at(conn),
                version_id,
                dataset=DATASET,
                model=model.fingerprint,
                decision=request.form.get("action", ""),
                note=request.form.get("note", ""),
            )
        return redirect(url_for("version_detail", version_id=version_id), code=303)

    @app.get("/tools")
    def tools():
        return render_template("tools.html", title="Registered tools", tools=tool_list(True))

    return app
