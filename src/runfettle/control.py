import json
import time
import uuid

from .contracts import Conflict, Forbidden, Invalid, digest, dump, identifier, spec_from, text

ACTIVE = ("queued", "running", "waiting")
VERSION_ROLES = {"developer", "admin"}
RUN_ROLES = {"operator", "admin"}
REVIEW_ROLES = {"reviewer", "admin"}


def now_seconds():
    return int(time.time())


def require(actor, roles):
    if actor is None or actor["role"] not in roles:
        raise Forbidden("this role cannot perform the operation")


def event(conn, run_id, kind, data, *, at=None):
    conn.execute(
        "INSERT INTO trace(run,kind,data,at) VALUES (?,?,?,?)",
        (run_id, kind, dump(data), now_seconds() if at is None else at),
    )


def version(conn, version_id):
    row = conn.execute("SELECT * FROM versions WHERE id=?", (version_id,)).fetchone()
    if row is None:
        raise Invalid("agent version is unavailable")
    if digest(json.loads(row["spec"])) != row["config_hash"]:
        raise Conflict("version configuration has changed")
    return row


def create_version(conn, actor, agent_name, raw_config):
    require(actor, VERSION_ROLES)
    agent = identifier(agent_name)
    spec = spec_from(raw_config)
    conn.execute("INSERT OR IGNORE INTO agents VALUES (?)", (agent,))
    prior = conn.execute("SELECT MAX(revision) FROM versions WHERE agent=?", (agent,)).fetchone()[0]
    return conn.execute(
        """INSERT INTO versions(agent,revision,actor,created,spec,config_hash)
        VALUES (?,?,?,?,?,?)""",
        (
            agent,
            (prior or 0) + 1,
            actor["name"],
            now_seconds(),
            dump(spec.asdict()),
            digest(spec.asdict()),
        ),
    ).lastrowid


def save_evaluation(conn, actor, version_id, dataset, model, results):
    require(actor, VERSION_ROLES)
    version(conn, version_id)
    green = bool(results) and all(result["pass"] for result in results)
    return conn.execute(
        """INSERT INTO evaluations(version,actor,dataset,model,passed,results,at)
        VALUES (?,?,?,?,?,?,?)""",
        (version_id, actor["name"], dataset, model, green, dump(results), now_seconds()),
    ).lastrowid


def deploy(conn, actor, version_id, *, dataset, model, decision, note, evaluation_id=None):
    require(actor, REVIEW_ROLES)
    note = text(note, 500)
    candidate = version(conn, version_id)
    if candidate["actor"] == actor["name"]:
        raise Forbidden("a different reviewer must approve this version")
    evaluation = conn.execute(
        """SELECT * FROM evaluations WHERE version=?
        ORDER BY id DESC LIMIT 1""",
        (version_id,),
    ).fetchone()
    if (
        evaluation is None
        or (evaluation_id is not None and evaluation["id"] != evaluation_id)
        or (decision != "reject" and not evaluation["passed"])
        or conn.execute(
            "SELECT 1 FROM rejections WHERE evaluation=?", (evaluation["id"],)
        ).fetchone()
        or evaluation["dataset"] != dataset
        or evaluation["model"] != model
    ):
        raise Conflict("the most recent evaluation must pass on the configured model and dataset")
    if evaluation["actor"] == actor["name"]:
        raise Forbidden("the evaluator cannot review this deployment")
    current = conn.execute(
        "SELECT version,evaluation FROM deployments WHERE agent=?", (candidate["agent"],)
    ).fetchone()
    previous = current["version"] if current else None
    if previous == version_id and current["evaluation"] == evaluation["id"]:
        raise Conflict("this version and evaluation are already active")
    if decision == "reject":
        conn.execute(
            "INSERT INTO rejections VALUES (?,?,?,?)",
            (evaluation["id"], actor["name"], note, now_seconds()),
        )
        return
    if decision == "rollback":
        former = conn.execute(
            "SELECT 1 FROM deployment_history WHERE agent=? AND version=? LIMIT 1",
            (candidate["agent"], version_id),
        ).fetchone()
        if current is None or previous == version_id or not former:
            raise Conflict("rollback requires a previously approved version of the same agent")
    elif decision != "deploy":
        raise Invalid("unknown deployment decision")
    conn.execute(
        """INSERT INTO deployments VALUES (?,?,?,?)
        ON CONFLICT(agent) DO UPDATE SET version=excluded.version,model=excluded.model,
        evaluation=excluded.evaluation""",
        (candidate["agent"], version_id, model, evaluation["id"]),
    )
    conn.execute(
        """INSERT INTO deployment_history(agent,version,previous,evaluation,actor,decision,note,at)
        VALUES (?,?,?,?,?,?,?,?)""",
        (
            candidate["agent"],
            version_id,
            previous,
            evaluation["id"],
            actor["name"],
            decision,
            note,
            now_seconds(),
        ),
    )


def start(conn, actor, agent, key, note, *, model):
    from .evaluation import DATASET

    require(actor, RUN_ROLES)
    identifier(agent)
    identifier(key)
    note = text(note, 160, optional=True)
    deployment = conn.execute("SELECT * FROM deployments WHERE agent=?", (agent,)).fetchone()
    if deployment is None or deployment["model"] != model:
        raise Conflict("no active version for this agent and model")
    chosen = version(conn, deployment["version"])
    latest = conn.execute(
        """SELECT id,passed,dataset,model FROM evaluations
        WHERE version=? ORDER BY id DESC LIMIT 1""",
        (chosen["id"],),
    ).fetchone()
    if (
        not latest
        or not latest["passed"]
        or latest["id"] != deployment["evaluation"]
        or latest["dataset"] != DATASET
        or latest["model"] != model
    ):
        raise Conflict("the active agent version needs a new deployment decision after evaluation")
    spec = spec_from(json.loads(chosen["spec"]))
    timestamp = now_seconds()
    pending = conn.execute(
        "SELECT COUNT(*) FROM runs WHERE status IN ('queued','waiting','running')"
    ).fetchone()[0]
    if pending >= 160:
        raise Conflict("the active run queue has reached its capacity")
    run_id = uuid.uuid4().hex
    conn.execute(
        """INSERT INTO runs
        (id,version,model,requester,object_key,request_note,created,deadline,updated,next_at,status,phase)
        VALUES (?,?,?,?,?,?,?,?,?,?,'queued','read')""",
        (
            run_id,
            chosen["id"],
            model,
            actor["name"],
            key,
            note,
            timestamp,
            timestamp + spec.deadline_seconds,
            timestamp,
            timestamp,
        ),
    )
    event(
        conn,
        run_id,
        "enqueued",
        {
            "version": chosen["revision"],
            "object": key,
            "actor": actor["name"],
            "model": model,
            "agent": agent,
            "version_id": chosen["id"],
            "evaluation": latest["id"],
            "dataset": latest["dataset"],
            "config_hash": chosen["config_hash"],
            "config": spec.asdict(),
            "deadline": timestamp + spec.deadline_seconds,
        },
        at=timestamp,
    )
    return run_id


def get_run(conn, run_id):
    row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise Invalid("run is unavailable")
    return row


def checked_action(state):
    action = json.loads(state["action"])
    record = json.loads(state["evidence"])
    result = json.loads(state["result"])
    expected = {
        "key": state["object_key"],
        "revision": record["revision"],
        "label": result["label"],
    }
    if (
        record["key"] != state["object_key"]
        or record["type"] != "ticket"
        or result.get("abstained")
        or dump(action) != dump(expected)
        or dump(result["evidence"] | {"label": result["label"]}) != dump(expected)
        or digest([state["id"], action]) != state["effect_id"]
    ):
        raise Conflict("the proposed effect no longer matches the recorded prediction")
    return action


def approve(conn, actor, run_id, effect_id, decision, note, *, connector=None):
    require(actor, REVIEW_ROLES)
    state = get_run(conn, run_id)
    if state["requester"] == actor["name"]:
        raise Forbidden("a different reviewer must decide the requested action")
    at = now_seconds()
    if state["status"] != "waiting" or state["effect_id"] != effect_id or state["deadline"] <= at:
        raise Conflict("approval request changed, expired, or was already decided")
    action = checked_action(state)
    if decision == "allow" and connector is None:
        from pathlib import Path

        from .db import Database

        path = Path(conn.execute("PRAGMA database_list").fetchone()["file"]).with_name(
            "connector.sqlite"
        )
        if not path.is_file():
            raise Conflict("connector unavailable for approval")
        connector = Database(path)
    if decision == "allow":
        with connector.connect() as source:
            current = source.execute(
                "SELECT revision FROM objects WHERE key=? AND type='ticket'", (action["key"],)
            ).fetchone()
            if not current or current["revision"] != action["revision"]:
                raise Conflict("ticket revision changed, queue a new run")
    if decision not in ("allow", "deny"):
        raise Invalid("invalid approval decision")
    note = text(note, 500)
    conn.execute(
        "INSERT INTO decisions VALUES (?,?,?,?,?,?)",
        (run_id, effect_id, actor["name"], decision, note, at),
    )
    conn.execute(
        "UPDATE runs SET status=?,updated=?,next_at=? WHERE id=?",
        ("queued" if decision == "allow" else "denied", at, at, run_id),
    )
    event(
        conn,
        run_id,
        "reviewed",
        {"decision": decision, "actor": actor["name"], "effect": effect_id, "note": note},
        at=at,
    )


def cancel(conn, actor, run_id):
    require(actor, RUN_ROLES)
    state = get_run(conn, run_id)
    if state["requester"] != actor["name"] and actor["role"] != "admin":
        raise Forbidden("only the requester or an administrator can cancel a run")
    if state["status"] not in ACTIVE or (state["phase"] == "write" and state["attempts"]):
        raise Conflict("this run cannot be cancelled after effect dispatch or terminal completion")
    at = now_seconds()
    conn.execute(
        """UPDATE runs SET status='cancelled',updated=?,lease=NULL,lease_until=NULL
                    WHERE id=?""",
        (at, run_id),
    )
    event(conn, run_id, "cancelled", {"actor": actor["name"]}, at=at)


def retry(conn, actor, run_id):
    require(actor, RUN_ROLES)
    state = get_run(conn, run_id)
    if state["requester"] != actor["name"] and actor["role"] != "admin":
        raise Forbidden("only the requester or an administrator can retry a run")
    spec = spec_from(json.loads(version(conn, state["version"])["spec"]))
    at = now_seconds()
    if (
        state["status"] != "failed"
        or state["phase"] == "write"
        or state["deadline"] <= at
        or state["attempts"] >= spec.attempts
        or (state["phase"] == "read" and state["tool_calls"] >= spec.tool_budget)
        or (state["phase"] == "infer" and spec.token_budget - state["token_reserve"] < 16)
    ):
        raise Conflict("this run has no safe retry remaining")
    conn.execute(
        "UPDATE runs SET status='queued',next_at=?,updated=?,summary=NULL WHERE id=?",
        (at, at, run_id),
    )
    event(conn, run_id, "user_retry", {"actor": actor["name"]}, at=at)
