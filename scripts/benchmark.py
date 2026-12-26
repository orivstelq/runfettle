"""Local SQLite workloads. Run with uv run --locked python -m scripts.benchmark."""

import json
import platform
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import SimpleNamespace

from runfettle import control
from runfettle.accounts import add_user
from runfettle.connector import call
from runfettle.demo import seed
from runfettle.evaluation import DATASET
from runfettle.mcp_client import invoke
from runfettle.replay import export, replay
from runfettle.settings import Settings
from runfettle.worker import _claim

from .real_model import config

HISTORY = 10_000
BATCH = 120
MODEL = SimpleNamespace(fingerprint="synthetic-scheduling-only")
PILOT = {"name": "pilot", "role": "operator"}


def elapsed_ms(start):
    return (perf_counter_ns() - start) / 1e6


def sample(fn, count=50):
    fn()
    timings = []
    for _ in range(count):
        start = perf_counter_ns()
        fn()
        timings.append(elapsed_ms(start))
    return round(median(timings), 4)


def setup(s):
    s.control.migrate()
    s.connector.migrate("connector.sql")
    with s.connector.connect(write=True) as conn:
        seed(conn)
    author = {"name": "author", "role": "developer"}
    reviewer = {"name": "review", "role": "reviewer"}
    for actor in (author, reviewer, PILOT):
        add_user(s.control, actor["name"], actor["role"], secrets.token_urlsafe(24))
    with s.control.connect(write=True) as conn:
        v = control.create_version(conn, author, "bench", config("document").asdict())
        control.save_evaluation(conn, author, v, DATASET, MODEL.fingerprint, [{"pass": True}])
        control.deploy(
            conn,
            reviewer,
            v,
            model=MODEL.fingerprint,
            dataset=DATASET,
            decision="deploy",
            note="Isolated scheduling workload",
        )
        for _ in range(HISTORY):
            key = enqueue(conn)
            control.cancel(conn, PILOT, key)
    return key


def enqueue(conn):
    return control.start(conn, PILOT, "bench", "DOC-216", "", model=MODEL.fingerprint)


def workload(root, workers):
    s = Settings(root)
    key = setup(s)

    def history():
        with s.control.connect() as conn:
            rows = conn.execute(
                """SELECT runs.*,versions.agent,versions.revision
                FROM runs JOIN versions ON runs.version=versions.id
                WHERE (?='' OR runs.status=?) ORDER BY runs.created DESC,runs.id DESC LIMIT ? OFFSET ?""",
                ("cancelled", "cancelled", 31, 0),
            ).fetchall()
            assert len(rows) == 31

    def trace():
        with s.control.connect() as conn:
            assert replay(export(conn, key))["terminal"] == "cancelled"

    def read():
        assert call(s.connector, "document_read", {"key": "DOC-216"})["revision"] == 1

    def mcp():
        assert (
            invoke(s.connector.path, "document_read", {"key": "DOC-216"}, timeout=5)["revision"]
            == 1
        )

    report = {
        "workers": workers,
        "history_db_bytes": s.control.path.stat().st_size,
        "history_ms": sample(history),
        "trace_ms": sample(trace),
        "direct_read_ms": sample(read),
        "mcp_read_ms": sample(mcp, 10),
    }
    start = perf_counter_ns()
    queued = set()
    for _ in range(BATCH):
        with s.control.connect(write=True) as conn:
            queued.add(enqueue(conn))
    report["enqueue_per_s"] = round(BATCH * 1000 / elapsed_ms(start), 1)
    at = control.now_seconds()

    def claim(_):
        return _claim(s.control, MODEL, at).state["id"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = perf_counter_ns()
        claimed = list(pool.map(claim, range(BATCH)))
        report["claims_per_s"] = round(BATCH * 1000 / elapsed_ms(start), 1)
    assert set(claimed) == queued and len(queued) == BATCH
    return report


if __name__ == "__main__":
    runs = []
    for _ in range(3):
        for n in (1, 4):
            with TemporaryDirectory(prefix="runfettle-bench-") as folder:
                runs.append(workload(Path(folder), n))
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "sqlite": sqlite3.sqlite_version,
                "python": platform.python_version(),
                "runs": runs,
            },
            indent=2,
        )
    )
