"""Owner-operated loopback services and health checks."""

import json
import signal
import threading
import time
import uuid
from importlib.resources import files

from flask import Flask, send_from_directory
from waitress import create_server

from .contracts import Invalid, ServiceUnavailable
from .control import now_seconds
from .worker import step


def heartbeat(conn, model):
    stamp = conn.execute(
        "SELECT max(at) FROM heartbeat WHERE model=?", (model.fingerprint,)
    ).fetchone()[0]
    return {"last": stamp, "online": stamp is not None and 0 <= now_seconds() - stamp <= 30}


def work(settings, model, stop, once=False):
    key = uuid.uuid4().hex
    refreshed = 0
    try:
        while not stop.is_set():
            if time.monotonic() >= refreshed:
                with settings.control.connect(write=True) as conn:
                    conn.execute("DELETE FROM heartbeat WHERE at<?", (now_seconds() - 3600,))
                    conn.execute(
                        "INSERT OR REPLACE INTO heartbeat VALUES (?,?,?)",
                        (key, model.fingerprint, now_seconds()),
                    )
                refreshed = time.monotonic() + 5
            done = step(settings.control, settings.connector.path, model)
            if once:
                break
            if not done:
                stop.wait(0.5)
    finally:
        with settings.control.connect(write=True) as conn:
            conn.execute("DELETE FROM heartbeat WHERE worker=?", (key,))


def doctor(settings):
    report = {}
    for name, db, expected in (
        ("control", settings.control, 2),
        ("connector", settings.connector, 1),
    ):
        with db.connect() as conn:
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
            good = conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            report[name] = {
                "schema": schema,
                "ready": schema == expected and good and not db.path.stat().st_mode & 0o077,
            }
    try:
        model = settings.model()
        report["fingerprint"] = model.fingerprint
        if report["control"]["ready"]:
            with settings.control.connect() as conn:
                report["worker"] = heartbeat(conn, model)
        model.check()
        report["model"] = "ready"
    except (OSError, ValueError, TypeError):
        report["model"] = "Check model.json, numeric loopback endpoint and loaded alias"
    print(json.dumps(report, indent=2))
    return int(
        not all(report[n]["ready"] for n in ("control", "connector"))
        or report["model"] != "ready"
        or not report.get("worker", {}).get("online")
    )


def recording():
    app = Flask("recording", static_folder=None)
    app.config.update(TRUSTED_HOSTS=["127.0.0.1"])
    folder = files("runfettle").joinpath("static", "demo")

    @app.get("/")
    @app.get("/<name>")
    def serve_record(name="index.html"):
        response = send_from_directory(str(folder), name)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app


def launch(app, port, settings=None, model=None):
    if not 1024 <= port <= 65535:
        raise Invalid("port must be between 1024 and 65535")
    stop = threading.Event()
    server = create_server(
        app,
        host="127.0.0.1",
        port=port,
        threads=5,
        connection_limit=64,
        channel_timeout=30,
        clear_untrusted_proxy_headers=True,
        max_request_body_size=8192,
        max_request_header_size=16384,
        expose_tracebacks=False,
    )

    def interrupt(*_):
        raise KeyboardInterrupt

    prior = signal.signal(signal.SIGTERM, interrupt)
    failures = []

    def managed():
        try:
            work(settings, model, stop)
        except Exception as exc:
            failures.append(type(exc).__name__)
            import _thread

            _thread.interrupt_main()

    thread = threading.Thread(target=managed) if settings else None
    try:
        if thread:
            thread.start()
        print(f"Listening on http://127.0.0.1:{port}/   Ctrl-C to stop", flush=True)
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, prior)
        stop.set()
        server.close()
        if thread:
            thread.join()
    if failures:
        raise ServiceUnavailable("worker stopped: " + failures[0])
