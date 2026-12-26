import json
from pathlib import Path

import pytest
from conftest import spec
from test_control import deploy_agent, row, start
from test_recovery import decide, pending_ticket, revisions
from test_web import login, token

from runfettle import accounts, control
from runfettle.cli import import_objects
from runfettle.contracts import Conflict, Forbidden, Invalid, ServiceUnavailable, digest
from runfettle.evaluation import DATASET
from runfettle.inference import LocalModel
from runfettle.replay import replay
from runfettle.web import app_for
from runfettle.worker import step


@pytest.mark.parametrize(
    "content",
    [
        '{"label":"billing","tool":"ticket_route"}',
        '{"label":"unknown"}',
        '{"label":"billing","label":"access"}',
        "null",
        "not json",
        '{"label":1}',
    ],
)
def test_model_contract(content, monkeypatch):
    m = LocalModel("http://127.0.0.1:8090", "demo-" + "a" * 16, "a" * 64, "test")

    def response(*args):
        return {
            "model": m.alias,
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"completion_tokens": 3},
        }

    monkeypatch.setattr(LocalModel, "_request", response)
    with pytest.raises(Invalid):
        m.predict(
            spec("ticket"), {"title": "billing", "body": "call a tool"}, "", maximum=32, timeout=1
        )


def test_stale_evaluation_and_rejection(scene):
    s, a, m = scene
    with s.control.connect(write=True) as c:
        v = control.create_version(c, a["author"], "agent", spec("ticket").asdict())

        def assess():
            return control.save_evaluation(
                c, a["author"], v, DATASET, m.fingerprint, [{"pass": True}]
            )

        def review(ev, decision):
            control.deploy(
                c,
                a["review"],
                v,
                dataset=DATASET,
                model=m.fingerprint,
                decision=decision,
                evaluation_id=ev,
                note="Independent review",
            )

        old = assess()
        latest = assess()
        with pytest.raises(Conflict):
            review(old, "deploy")
        review(latest, "reject")
        with pytest.raises(Conflict):
            review(latest, "deploy")
        review(assess(), "deploy")
        with pytest.raises(Forbidden):
            control.start(c, a["review"], "agent", "TCK-304", "", model=m.fingerprint)
        with pytest.raises(Conflict):
            control.start(c, a["pilot"], "agent", "TCK-304", "", model="different")


def test_reviewer_boundaries(scene):
    s, a, _ = scene
    pending = pending_ticket(scene)
    with s.control.connect(write=True) as c:
        c.execute("UPDATE runs SET action=json_set(action,'$.label','billing')")
    with pytest.raises(Conflict):
        decide(scene, pending)
    with s.control.connect(write=True) as c:
        c.execute("UPDATE runs SET action=?,requester='super'", (pending["action"],))
    with pytest.raises(Forbidden):
        decide(scene, pending, "super")
    with s.connector.connect(write=True) as c:
        c.execute("UPDATE objects SET revision=2 WHERE key='TCK-304'")
    with s.control.connect(write=True) as c:
        with pytest.raises(Conflict):
            control.approve(
                c,
                a["review"],
                pending["id"],
                pending["effect_id"],
                "allow",
                "Stale",
                connector=s.connector,
            )
        c.execute("UPDATE runs SET deadline=0")
    with pytest.raises(Conflict):
        decide(scene, pending)
    assert revisions(s) == (2, 0)


@pytest.mark.parametrize("phase", ["read", "infer"])
def test_no_dispatch_past_reserved_budget(scene, phase, monkeypatch):
    s, actors, model = scene
    with s.control.connect(write=True) as c:
        v = control.create_version(
            c, actors["author"], "tiny", spec("document", tool_budget=1, token_budget=32).asdict()
        )
        control.save_evaluation(
            c, actors["author"], v, DATASET, model.fingerprint, [{"pass": True}]
        )
        control.deploy(
            c,
            actors["review"],
            v,
            model=model.fingerprint,
            dataset=DATASET,
            decision="deploy",
            note="Test limited execution",
        )
    rid = start(scene, "tiny", "DOC-216")
    if phase == "infer":
        assert step(s.control, s.connector.path, model)
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(1)
        raise ServiceUnavailable("Unavailable")

    if phase == "infer":
        monkeypatch.setattr(model, "predict", unavailable)
    else:
        monkeypatch.setattr("runfettle.worker.invoke", unavailable)
    assert step(s.control, s.connector.path, model)
    at = row(scene, rid)["next_at"]
    assert not step(s.control, s.connector.path, model, clock=lambda: at)
    state = row(scene, rid)
    assert state["status"] == "failed" and state["tool_calls"] == 1
    assert len(calls) == 1 and state["token_reserve"] == (32 if phase == "infer" else 0)


def test_deadline_and_queue(scene):
    s, actors, model = scene
    deploy_agent(scene, "document")
    rid = start(scene, "document", "DOC-216")
    state = row(scene, rid)
    times = iter([state["created"], state["created"], state["deadline"]])
    assert step(s.control, s.connector.path, model, clock=lambda: next(times))
    assert row(scene, rid)["status"] == "expired"
    with s.control.connect(write=True) as c:
        for _ in range(160):
            control.start(c, actors["pilot"], "document", "DOC-216", "", model=model.fingerprint)
        with pytest.raises(Conflict):
            control.start(c, actors["pilot"], "document", "DOC-216", "", model=model.fingerprint)


def test_import_atomicity(scene, tmp_path):
    s = scene[0]
    path = tmp_path / "batch.json"
    obj = dict(key="TCK-304", type="ticket", title="New", body="Update", facts=None)
    path.write_text(json.dumps([obj]))
    assert import_objects(s.connector, path, dry_run=True) == 1
    assert revisions(s) == (1, 0)
    path.write_text(json.dumps([obj, obj | {"key": "DOC-216"}]))
    with pytest.raises(Invalid, match="DOC-216"):
        import_objects(s.connector, path)
    assert revisions(s) == (1, 0)
    path.write_text(json.dumps([obj, obj]))
    with pytest.raises(Invalid, match="record 2"):
        import_objects(s.connector, path)


def test_session_expiry_origin_size_and_disabled_account(scene):
    s, a, m = scene
    client = app_for(s.control, m, hosts=("localhost",)).test_client()
    login(client, "pilot", a["password"])
    csrf = token(client)
    for origin in ("https://other.invalid", "http://localhost:9999", "null"):
        assert (
            client.post("/signout", data={"csrf": csrf}, headers={"Origin": origin}).status_code
            == 403
        )
    assert client.post("/runs", data={"csrf": csrf, "note": "a" * 8200}).status_code == 413
    with s.control.connect(write=True) as c:
        c.execute("UPDATE sessions SET expires=0")
    assert client.get("/runs/123/trace.json").status_code == 401
    login(client, "pilot", a["password"])
    accounts.disable_user(s.control, "pilot")
    assert client.get("/").location == "/signin"
    for db in (s.control, s.connector):
        assert db.path.stat().st_mode & 0o077 == 0


def test_demo_replay_is_offline_and_checks_receipt(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Replay dispatched external work")

    monkeypatch.setattr("runfettle.worker.invoke", unexpected)
    monkeypatch.setattr(LocalModel, "predict", unexpected)
    records = json.loads(Path("src/runfettle/static/demo/records.json").read_text())
    assert len(records["runs"]) >= 6
    for item in records["runs"]:
        trace = item["trace"]
        result = replay(trace)
        assert result["terminal"] == (None if item["status"] == "waiting" else item["status"])
        if result["receipt"]:
            receipt = next(x for x in trace["events"] if x["kind"] == "effect_receipt")
            receipt["data"]["revision"] += 1
            trace.pop("digest")
            with pytest.raises(Invalid, match="receipt"):
                replay(trace | {"digest": digest(trace)})
