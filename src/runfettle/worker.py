import json
import time
import uuid
from dataclasses import dataclass

from .contracts import (
    READ_TOOLS,
    ROUTES,
    WRITE_TOOL,
    Conflict,
    Forbidden,
    Invalid,
    ServiceUnavailable,
    Spec,
    authorize_tool,
    digest,
    dump,
    fields,
    identifier,
    integer,
    spec_from,
    telemetry,
    text,
)
from .control import checked_action, event, now_seconds, version
from .extract import checked_prediction
from .mcp_client import invoke

LEASE_SECONDS = 22
MAX_STEP_SECONDS = 12


@dataclass(frozen=True)
class Claim:
    state: dict
    spec: Spec
    lease: str
    tokens: int


def _end(conn, state, status, reason, at):
    conn.execute(
        """UPDATE runs SET status=?,summary=?,updated=?,lease=NULL,lease_until=NULL
                    WHERE id=?""",
        (status, reason, at, state["id"]),
    )
    event(conn, state["id"], status, {"reason": reason, "phase": state["phase"]}, at=at)


def _claim(db, model, at):
    with db.connect(write=True) as conn:
        expired = conn.execute(
            """SELECT * FROM runs WHERE deadline<=?
            AND (status IN ('queued','waiting') OR (status='running' AND lease_until<=?))
            ORDER BY deadline LIMIT 25""",
            (at, at),
        ).fetchall()
        for pending in expired:
            uncertain = pending["phase"] == "write" and pending["attempts"] > 0
            _end(
                conn,
                pending,
                "uncertain" if uncertain else "expired",
                "Deadline passed after a ticket dispatch attempt."
                if uncertain
                else "Run deadline passed.",
                at,
            )
        state = conn.execute(
            """SELECT * FROM runs WHERE deadline>?
            AND ((status='queued' AND next_at<=?) OR (status='running' AND lease_until<=?))
            ORDER BY created,id LIMIT 1""",
            (at, at, at),
        ).fetchone()
        if state is None:
            return None
        phase = state["phase"]
        spec = spec_from(json.loads(version(conn, state["version"])["spec"]))
        headroom = spec.token_budget - state["token_reserve"]
        approval = None
        if phase == "write":
            approval = conn.execute(
                """SELECT decision FROM decisions
                WHERE run=? AND effect_id=?""",
                (state["id"], state["effect_id"]),
            ).fetchone()
        if state["model"] != model.fingerprint:
            _end(
                conn,
                state,
                "uncertain" if phase == "write" and state["attempts"] else "failed",
                "Worker model differs from the evaluated deployment.",
                at,
            )
            return None
        if phase == "write" and (approval is None or approval["decision"] != "allow"):
            _end(conn, state, "failed", "Missing authorization for the exact external effect.", at)
            return None
        uses_tool = phase in ("read", "write")
        if (
            state["attempts"] >= spec.attempts
            or (uses_tool and state["tool_calls"] >= spec.tool_budget)
            or (phase == "infer" and headroom < 16)
        ):
            _end(
                conn,
                state,
                "uncertain" if phase == "write" and state["attempts"] else "failed",
                "Execution budget exhausted.",
                at,
            )
            return None
        lease = uuid.uuid4().hex
        tokens = min(64, headroom) if phase == "infer" else 0
        conn.execute(
            """UPDATE runs SET status='running',lease=?,lease_until=?,attempts=attempts+1,
                        tool_calls=tool_calls+?,token_reserve=token_reserve+?,updated=? WHERE id=?""",
            (lease, at + LEASE_SECONDS, uses_tool, tokens, at, state["id"]),
        )
        event(
            conn,
            state["id"],
            "attempt",
            {
                "phase": phase,
                "number": state["attempts"] + 1,
                "token_reserve": tokens,
                "reclaimed": state["status"] == "running",
                "lease_until": at + LEASE_SECONDS,
            },
            at=at,
        )
        return Claim(dict(state), spec, lease, tokens)


def _validate_evidence(response, kind, key):
    fields(response, "key", "type", "title", "body", "revision", "route", "facts")
    if identifier(response["key"]) != key or response["type"] != kind:
        raise Invalid("connector result did not match requested object")
    text(response["title"], 160)
    text(response["body"], 1200)
    integer(response["revision"], 1, 2**62)
    if response["route"] is not None and response["route"] not in ROUTES["ticket"]:
        raise Invalid("invalid ticket route")
    if kind == "investigation":
        telemetry(response["facts"])
    elif response["facts"] is not None:
        raise Invalid("unexpected telemetry on connector record")
    return response


def _run_stage(claim, connector, model, budget, hook):
    state, spec = claim.state, claim.spec
    phase = state["phase"]
    if phase == "read":
        tool = READ_TOOLS[spec.workflow]
        authorize_tool(spec, tool)
        response = invoke(connector, tool, {"key": state["object_key"]}, timeout=budget)
        return _validate_evidence(response, spec.workflow, state["object_key"])
    if phase == "infer":
        evidence = json.loads(state["evidence"])
        prediction = model.predict(
            spec, evidence, state["request_note"], maximum=claim.tokens, timeout=budget
        )
        if (
            prediction.label not in ROUTES[spec.workflow]
            or not 1 <= prediction.tokens <= claim.tokens
        ):
            raise Invalid("prediction violated the configured schema or output budget")
        return checked_prediction(spec.workflow, prediction.label, evidence) | {
            "request": prediction.request,
            "prompt_tokens": prediction.prompt_tokens,
            "tokens": prediction.tokens,
            "evidence": {"key": evidence["key"], "revision": evidence["revision"]},
        }
    authorize_tool(spec, WRITE_TOOL, approved=True)
    action = checked_action(state)
    saved = state["effect_id"]
    if digest([state["id"], action]) != saved:
        raise Forbidden("action no longer matches the approved value")
    receipt = invoke(
        connector, WRITE_TOOL, action | {"effect_id": saved}, timeout=budget, allow_write=True
    )
    changed = receipt.get("changed")
    if type(changed) is not bool:
        raise ServiceUnavailable("connector did not report whether the ticket changed")
    expected = {
        "key": action["key"],
        "label": action["label"],
        "from_revision": action["revision"],
        "revision": action["revision"] + changed,
        "changed": changed,
        "effect_id": saved,
    }
    if dump(receipt) != dump(expected):
        raise ServiceUnavailable("connector returned an inconsistent effect receipt")
    if hook:
        hook()
    return receipt


def _finish(conn, claim, state, value, at):
    run_id, phase = state["id"], state["phase"]
    if phase == "read":
        conn.execute(
            """UPDATE runs SET phase='infer',status='queued',evidence=?,updated=?,next_at=?,
                        attempts=0,lease=NULL,lease_until=NULL,summary=NULL WHERE id=?""",
            (dump(value), at, at, run_id),
        )
        event(
            conn,
            run_id,
            "evidence",
            {"tool": READ_TOOLS[claim.spec.workflow], "record": value},
            at=at,
        )
        return
    if phase == "infer":
        event(conn, run_id, "prediction", value, at=at)
        if WRITE_TOOL in claim.spec.tools and not value["abstained"]:
            evidence = json.loads(state["evidence"])
            effect = {
                "key": evidence["key"],
                "label": value["label"],
                "revision": evidence["revision"],
            }
            effect_id = digest([run_id, effect])
            conn.execute(
                """UPDATE runs SET phase='write',status='waiting',result=?,action=?,
                            effect_id=?,updated=?,attempts=0,lease=NULL,lease_until=NULL,summary=NULL
                            WHERE id=?""",
                (dump(value), dump(effect), effect_id, at, run_id),
            )
            event(conn, run_id, "approval_requested", effect | {"effect_id": effect_id}, at=at)
        else:
            conn.execute("UPDATE runs SET result=? WHERE id=?", (dump(value), run_id))
            _end(
                conn,
                state,
                "succeeded",
                "Review required. No action proposed."
                if value["abstained"]
                else "Evidence and classification recorded.",
                at,
            )
        return
    event(conn, run_id, "effect_receipt", value, at=at)
    _end(conn, state, "succeeded", "The approved routing update was recorded.", at)


def step(db, connector, model, *, clock=now_seconds, after_effect=None):
    claim = _claim(db, model, clock())
    if claim is None:
        return False
    started = time.monotonic()
    failure = None
    value = None
    try:
        remaining = claim.state["deadline"] - clock()
        if remaining <= 0:
            raise ServiceUnavailable("run deadline reached before dispatch")
        value = _run_stage(claim, connector, model, min(MAX_STEP_SECONDS, remaining), after_effect)
    except (ServiceUnavailable, Conflict, Invalid, Forbidden) as exc:
        failure = exc
    at = clock()
    with db.connect(write=True) as conn:
        state = conn.execute(
            "SELECT * FROM runs WHERE id=? AND lease=? AND status='running'",
            (claim.state["id"], claim.lease),
        ).fetchone()
        if state is None:
            return True
        elapsed = round((time.monotonic() - started) * 1000, 3)
        event(
            conn,
            state["id"],
            "stage_finished",
            {
                "phase": state["phase"],
                "attempt": state["attempts"],
                "elapsed_ms": elapsed,
                "error": str(failure) if failure else None,
            },
            at=at,
        )
        if at >= state["deadline"] and state["phase"] != "write":
            _end(conn, state, "expired", "Deadline elapsed during stage.", at)
        elif failure is None:
            _finish(conn, claim, state, value, at)
        elif isinstance(failure, ServiceUnavailable):
            limit = state["attempts"] >= claim.spec.attempts or at >= state["deadline"]
            if limit:
                _end(
                    conn,
                    state,
                    "uncertain" if state["phase"] == "write" else "failed",
                    str(failure),
                    at,
                )
            else:
                conn.execute(
                    """UPDATE runs SET status='queued',lease=NULL,lease_until=NULL,
                                next_at=?,updated=?,summary=? WHERE id=?""",
                    (at + 2 ** (state["attempts"] - 1), at, str(failure), state["id"]),
                )
                event(
                    conn,
                    state["id"],
                    "retry_scheduled",
                    {"reason": str(failure), "next_at": at + 2 ** (state["attempts"] - 1)},
                    at=at,
                )
        else:
            _end(conn, state, "failed", str(failure), at)
    return True
