"""Local fault injection against real, disposable control and connector stores."""

import json
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from test_control import deploy_agent, row, start

from runfettle import control
from runfettle.connector import call
from runfettle.contracts import WRITE_TOOL, Conflict, ServiceUnavailable
from runfettle.replay import export, replay
from runfettle.settings import Settings
from runfettle.worker import LEASE_SECONDS, step


def pending_ticket(scene):
    s, _, model = scene
    deploy_agent(scene, "ticket", write=True)
    run = start(scene, "ticket", "TCK-304")
    for _ in range(2):
        assert step(s.control, s.connector.path, model)
    pending = row(scene, run)
    assert pending["status"] == "waiting"
    return pending


def decide(scene, ticket, actor="review", decision="allow"):
    s, actors, _ = scene
    with s.control.connect(write=True) as conn:
        control.approve(
            conn,
            actors[actor],
            ticket["id"],
            ticket["effect_id"],
            decision,
            "Checked source and proposed change.",
        )


def revisions(s):
    with s.connector.connect() as conn:
        return tuple(
            conn.execute(
                "SELECT revision,(SELECT count(*) FROM effects) FROM objects WHERE key='TCK-304'"
            ).fetchone()
        )


def test_termination_inside_connector_transaction(scene):
    s, _, model = scene
    ticket = pending_ticket(scene)
    decide(scene, ticket)
    # Exit after both mutations, before the database context manager can commit.
    # Use the real connector in the dying process so SQLite performs rollback.
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os, sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from runfettle import worker
from runfettle.connector import call
from runfettle.db import Database
from runfettle.settings import Settings

class Interrupted(Database):
    @contextmanager
    def connect(self, *, write=False):
        with super().connect(write=write) as connection:
            yield connection
            assert write and connection.in_transaction
            assert connection.execute("SELECT count(*) FROM effects").fetchone()[0] == 1
            assert connection.execute("SELECT revision FROM objects WHERE key='TCK-304'").fetchone()[0] == 2
            os._exit(77)

def dispatch(path, name, arguments, *, timeout, allow_write):
    return call(Interrupted(path), name, arguments, allow_write=allow_write)

s = Settings(Path(sys.argv[1]))
worker.invoke = dispatch
worker.step(s.control, s.connector.path, SimpleNamespace(fingerprint=sys.argv[2]))
""",
            str(s.root),
            model.fingerprint,
        ],
        timeout=10,
        check=False,
    )
    assert child.returncode == 77
    lease = row(scene, ticket["id"])
    assert lease["status"] == "running" and lease["attempts"] == 1
    assert revisions(s) == (1, 0)
    assert not step(s.control, s.connector.path, model, clock=lambda: lease["lease_until"] - 1)
    assert step(s.control, s.connector.path, model, clock=lambda: lease["lease_until"])
    assert revisions(s) == (2, 1)
    assert row(scene, ticket["id"])["status"] == "succeeded"


def test_racing_reviewers(scene):
    s, _, model = scene
    ticket = pending_ticket(scene)
    ready = threading.Barrier(2, timeout=5)

    def race(actor, decision):
        ready.wait()
        try:
            decide(scene, ticket, actor, decision)
        except Conflict:
            return "conflict"
        return decision

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(race, ["review", "super"], ["allow", "deny"]))
    assert outcomes.count("conflict") == 1
    allowed = "allow" in outcomes
    assert step(s.control, s.connector.path, model) is allowed
    assert revisions(s) == ((2, 1) if allowed else (1, 0))
    with s.control.connect() as conn:
        assert conn.execute("SELECT count(*) FROM decisions").fetchone()[0] == 1
        result = replay(export(conn, ticket["id"]))
    assert result["terminal"] == ("succeeded" if allowed else "denied")


def test_duplicate_delivery_and_paired_restore(scene, tmp_path):
    s, _, model = scene
    ticket = pending_ticket(scene)
    decide(scene, ticket)
    payload = json.loads(ticket["action"]) | {"effect_id": ticket["effect_id"]}
    barrier = threading.Barrier(4, timeout=5)

    def deliver(_):
        barrier.wait()
        return call(s.connector, WRITE_TOOL, payload, allow_write=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(deliver, range(4)))
    assert all(receipt == receipts[0] for receipt in receipts)
    assert receipts[0]["changed"] is True and revisions(s) == (2, 1)
    with pytest.raises(Conflict):
        call(s.connector, WRITE_TOOL, payload | {"label": "access"}, allow_write=True)

    # Quiesced stores. Restore with a committed effect and no control acknowledgement.
    restored = Settings(tmp_path / "restored")
    restored.root.mkdir(mode=0o700)

    for source, target in ((s.control, restored.control), (s.connector, restored.connector)):
        target.path.touch(mode=0o600)
        with source.connect() as origin, closing(sqlite3.connect(target.path)) as copy:
            origin.backup(copy)
            assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not copy.execute("PRAGMA foreign_key_check").fetchall()
    restored.control.migrate()
    restored.connector.migrate("connector.sql")
    assert step(restored.control, restored.connector.path, model)
    assert revisions(restored) == (2, 1)
    with restored.control.connect() as conn:
        result = replay(export(conn, ticket["id"]))
        assert result["terminal"] == "succeeded" and result["receipt"] == receipts[0]
    assert row(scene, ticket["id"])["status"] == "queued"


def test_unavailable_dispatch_exhausts_retries_without_receipt(scene, monkeypatch):
    s, _, model = scene
    ticket = pending_ticket(scene)
    decide(scene, ticket)
    dispatched = []

    def timeout(path, name, arguments, **kwargs):
        dispatched.append(arguments)
        raise ServiceUnavailable("Unconfirmed connector response")

    monkeypatch.setattr("runfettle.worker.invoke", timeout)
    for _ in range(3):
        at = row(scene, ticket["id"])["next_at"]
        assert step(s.control, s.connector.path, model, clock=lambda at=at: at)
        assert not step(s.control, s.connector.path, model, clock=lambda at=at: at)
    state = row(scene, ticket["id"])
    assert state["status"] == "uncertain"
    assert state["attempts"] == 3 and state["tool_calls"] == 4
    assert len(dispatched) == 3 and all(x == dispatched[0] for x in dispatched)
    assert revisions(s) == (1, 0)
    with s.control.connect(write=True) as conn, pytest.raises(Conflict):
        control.retry(conn, scene[1]["pilot"], ticket["id"])


def test_concurrent_workers_do_not_finish_displaced_claims(scene, monkeypatch):
    s, _, model = scene
    deploy_agent(scene, "document")
    run = start(scene, "document", "DOC-216")
    at = row(scene, run)["created"]
    waiting = threading.Event()
    release = threading.Event()

    def delayed(*args, **kwargs):
        waiting.set()
        assert release.wait(timeout=5)
        return call(s.connector, "document_read", {"key": "DOC-216"}) | {"title": "Stale"}

    with ThreadPoolExecutor(max_workers=1) as pool:
        with monkeypatch.context() as patch:
            patch.setattr("runfettle.worker.invoke", delayed)
            prior = pool.submit(step, s.control, s.connector.path, model, clock=lambda: at)
            assert waiting.wait(timeout=5)
        try:
            assert not step(s.control, s.connector.path, model, clock=lambda: at + 1)
            assert step(s.control, s.connector.path, model, clock=lambda: at + LEASE_SECONDS)
        finally:
            release.set()
        assert prior.result()
    state = row(scene, run)
    assert json.loads(state["evidence"])["title"] != "Stale"
    assert state["phase"] == "infer" and state["tool_calls"] == 2
    with s.control.connect() as conn:
        trace = export(conn, run)
    assert [e["kind"] for e in trace["events"]].count("evidence") == 1
