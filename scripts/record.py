"""Record only synthetic local workflows and verify each trace before publication."""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from runfettle import control
from runfettle.accounts import add_user
from runfettle.demo import seed
from runfettle.evaluation import DATASET, evaluate
from runfettle.inference import LocalModel
from runfettle.replay import export, replay
from runfettle.settings import Settings
from runfettle.worker import step
from scripts.real_model import config


def record(s, model):
    author = {"name": "author", "role": "developer"}
    reviewer = {"name": "review", "role": "reviewer"}
    pilot = {"name": "pilot", "role": "operator"}
    s.control.migrate()
    s.connector.migrate("connector.sql")
    with s.connector.connect(write=True) as c:
        seed(c)
        c.execute(
            "INSERT INTO objects VALUES (?,?,?,?,1,NULL,NULL)",
            (
                "TCK-306",
                "ticket",
                "Delivery status",
                "The carrier has not delivered my parcel. Please check the shipment tracking.",
            ),
        )
    for actor in (author, reviewer, pilot):
        add_user(s.control, actor["name"], actor["role"], secrets.token_urlsafe(20))
    samples = []
    versions = []

    def release(kind, read_only=False):
        from runfettle.contracts import spec_from

        spec = config(kind)
        if read_only:
            spec = spec_from(spec.asdict() | {"tools": ["ticket_read"], "tool_budget": 2})
        cases = evaluate(spec, model)
        assert all(x["pass"] for x in cases)
        with s.control.connect(write=True) as c:
            v = control.create_version(c, author, kind, spec.asdict())
            ev = control.save_evaluation(c, author, v, DATASET, model.fingerprint, cases)
            control.deploy(
                c,
                reviewer,
                v,
                dataset=DATASET,
                model=model.fingerprint,
                decision="deploy",
                evaluation_id=ev,
                note="Verified synthetic regression cases.",
            )
            if kind == "ticket":
                versions.append(
                    dict(
                        version=dict(control.version(c, v)),
                        evaluation=ev,
                        cases=cases,
                        decision=dict(
                            c.execute(
                                "SELECT * FROM deployment_history WHERE version=?", (v,)
                            ).fetchone()
                        ),
                    )
                )

    def run(kind, key, title, expected, crash=False):
        with s.control.connect(write=True) as c:
            rid = control.start(c, pilot, kind, key, "", model=model.fingerprint)
        assert step(s.control, s.connector.path, model)
        if expected != "failed":
            assert step(s.control, s.connector.path, model)
        if crash:
            with s.control.connect(write=True) as c:
                state = control.get_run(c, rid)
                control.approve(
                    c,
                    reviewer,
                    rid,
                    state["effect_id"],
                    "allow",
                    "Verified the shipment tracking request.",
                    connector=s.connector,
                )
            child = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    """
import os,sys
from pathlib import Path
from runfettle.settings import Settings
from runfettle.worker import step
s=Settings(Path(sys.argv[1]))
step(s.control,s.connector.path,s.model(),after_effect=lambda:os._exit(76))
""",
                    str(s.root),
                ],
                check=False,
                timeout=20,
            )
            assert child.returncode == 76
            with s.control.connect() as c:
                until = control.get_run(c, rid)["lease_until"]
            time.sleep(max(0, until - time.time() + 0.1))
            assert step(s.control, s.connector.path, model)
            with s.connector.connect() as c:
                assert c.execute("SELECT count(*) FROM effects").fetchone()[0] == 1
                assert (
                    c.execute("SELECT revision FROM objects WHERE key=?", (key,)).fetchone()[0] == 2
                )
        with s.control.connect() as c:
            trace = export(c, rid)
            assert control.get_run(c, rid)["status"] == expected
            result = replay(trace)
            assert result["terminal"] == (None if expected == "waiting" else expected)
            if crash:
                assert result["receipt"]["revision"] == 2
            samples.append(dict(title=title, status=expected, trace=trace))

    release("ticket", True)
    run("ticket", "TCK-304", "Recommendation only", "succeeded")
    release("ticket")
    run("ticket", "TCK-304", "Routing review", "waiting")
    run("ticket", "TCK-306", "Interrupted delivery", "succeeded", True)
    release("document")
    run("document", "DOC-216", "Invoice extraction", "succeeded")
    run("document", "DOC-MISSING", "Missing document", "failed")
    release("investigation")
    run("investigation", "SIG-533", "Stock investigation", "succeeded")
    return dict(runs=samples, versions=versions, dataset=DATASET, model=model.fingerprint)


if __name__ == "__main__":
    model = LocalModel(*sys.argv[1:])
    with TemporaryDirectory() as root:
        s = Settings(Path(root))
        (s.root / "model.json").write_text(json.dumps(vars(model)))
        data = record(s, model)
    Path("src/runfettle/static/demo/records.json").write_text(json.dumps(data, indent=2) + "\n")
