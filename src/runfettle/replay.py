import json

from .contracts import Invalid, digest, dump
from .control import get_run

TERMINAL = {"succeeded", "denied", "cancelled", "failed", "expired", "uncertain"}


def export(conn, run_id):
    run = get_run(conn, run_id)
    entries = conn.execute("SELECT seq,kind,data,at FROM trace WHERE run=? ORDER BY seq", (run_id,))
    events = [
        {"seq": row["seq"], "kind": row["kind"], "data": json.loads(row["data"]), "at": row["at"]}
        for row in entries
    ]
    body = {"run": run_id, "version": run["version"], "model": run["model"], "events": events}
    return body | {"digest": digest(body)}


def replay(trace):
    try:
        body = {key: trace[key] for key in ("run", "version", "model", "events")}
        if trace["digest"] != digest(body):
            raise Invalid("trace digest differs from its contents")
        position = 0
        evidence = None
        proposal = None
        approval = None
        receipt = None
        outcome = None
        for entry in body["events"]:
            seq, kind, data = entry["seq"], entry["kind"], entry["data"]
            if seq <= position:
                raise Invalid("trace sequence is out of order")
            position = seq
            if outcome is not None and kind != "user_retry":
                raise Invalid("trace advanced after terminal status")
            if kind == "evidence":
                evidence = data["record"]
                proposal = None
            elif kind == "prediction":
                if evidence is None or dump(data["evidence"]) != dump(
                    {
                        "key": evidence["key"],
                        "revision": evidence["revision"],
                    }
                ):
                    raise Invalid("prediction does not cite the preceding evidence")
                proposal = data
            elif kind == "approval_requested":
                action = {"key": data["key"], "label": data["label"], "revision": data["revision"]}
                if (
                    proposal is None
                    or dump(action) != dump(proposal["evidence"] | {"label": proposal["label"]})
                    or data["effect_id"] != digest([body["run"], action])
                ):
                    raise Invalid("approval does not match the recorded proposal")
                approval = {"effect": data["effect_id"], "allowed": False}
            elif kind == "reviewed":
                if approval is None or approval["effect"] != data["effect"]:
                    raise Invalid("review does not match the requested effect")
                approval["allowed"] = data["decision"] == "allow"
                if not approval["allowed"]:
                    outcome = "denied"
            elif kind == "effect_receipt":
                if (
                    approval is None
                    or not approval["allowed"]
                    or approval["effect"] != data["effect_id"]
                ):
                    raise Invalid("effect appears without approval")
                receipt = data
            elif kind == "user_retry":
                if outcome != "failed":
                    raise Invalid("retry does not follow a failed run")
                outcome = None
            elif kind in TERMINAL:
                outcome = kind
        if not position or body["events"][0]["kind"] != "enqueued":
            raise Invalid("trace lacks an enqueue event")
    except (KeyError, TypeError) as exc:
        raise Invalid("trace object does not match the replay contract") from exc
    return {
        "run": body["run"],
        "version": body["version"],
        "terminal": outcome,
        "prediction": proposal,
        "receipt": receipt,
        "events": len(body["events"]),
    }
