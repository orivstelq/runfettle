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
        first = body["events"][0]["data"]
        if (
            first.get("model", body["model"]) != body["model"]
            or first.get("version_id", body["version"]) != body["version"]
        ):
            raise Invalid("trace version or model differs from enqueue")
        if "config" in first and digest(first["config"]) != first["config_hash"]:
            raise Invalid("trace configuration changed")
        position = 0
        evidence = None
        proposal = None
        approval = None
        receipt = None
        outcome = None
        for entry in body["events"]:
            seq, kind, data = entry["seq"], entry["kind"], entry["data"]
            if type(seq) is not int or seq <= position or not isinstance(data, dict):
                raise Invalid("trace sequence is out of order")
            position = seq
            if outcome is not None and kind != "user_retry":
                raise Invalid("trace advanced after terminal status")
            if kind == "enqueued" and entry is not body["events"][0]:
                raise Invalid("duplicate enqueue")
            if receipt and kind != "succeeded":
                raise Invalid("invalid event after receipt")
            if kind == "evidence":
                if evidence is not None or data["record"]["key"] != first.get(
                    "object", data["record"]["key"]
                ):
                    raise Invalid("invalid evidence identity")
                evidence = data["record"]
                proposal = None
            elif kind == "prediction":
                if (
                    proposal is not None
                    or evidence is None
                    or dump(data["evidence"])
                    != dump(
                        {
                            "key": evidence["key"],
                            "revision": evidence["revision"],
                        }
                    )
                ):
                    raise Invalid("prediction does not cite the preceding evidence")
                proposal = data
            elif kind == "approval_requested":
                action = {"key": data["key"], "label": data["label"], "revision": data["revision"]}
                if (
                    proposal is None
                    or approval is not None
                    or proposal.get("abstained")
                    or ("config" in first and "ticket_route" not in first["config"]["tools"])
                    or dump(action) != dump(proposal["evidence"] | {"label": proposal["label"]})
                    or data["effect_id"] != digest([body["run"], action])
                ):
                    raise Invalid("approval does not match the recorded proposal")
                approval = {"effect": data["effect_id"], "allowed": False}
            elif kind == "reviewed":
                if (
                    approval is None
                    or approval["allowed"]
                    or approval["effect"] != data["effect"]
                    or data["decision"] not in ("allow", "deny")
                    or data["actor"] == first.get("actor")
                    or ("deadline" in first and entry["at"] >= first["deadline"])
                ):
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
                changed = data["changed"]
                if type(changed) is not bool or dump(data) != dump(
                    {
                        "effect_id": approval["effect"],
                        "key": proposal["evidence"]["key"],
                        "label": proposal["label"],
                        "from_revision": proposal["evidence"]["revision"],
                        "revision": proposal["evidence"]["revision"] + changed,
                        "changed": changed,
                    }
                ):
                    raise Invalid("receipt differs from the approved change")
                receipt = data
            elif kind == "user_retry":
                if outcome != "failed":
                    raise Invalid("retry does not follow a failed run")
                outcome = None
            elif kind in TERMINAL:
                if kind == "succeeded" and (
                    not proposal
                    or (approval and not receipt)
                    or (
                        "ticket_route" in first.get("config", {}).get("tools", [])
                        and not proposal.get("abstained")
                        and not receipt
                    )
                ):
                    raise Invalid("success lacks supporting evidence")
                if kind == "denied":
                    raise Invalid("denial requires a recorded reviewer")
                outcome = kind
            elif kind not in ("enqueued", "attempt", "stage_finished", "retry_scheduled"):
                raise Invalid("unknown trace event")
        if not position or body["events"][0]["kind"] != "enqueued":
            raise Invalid("trace lacks an enqueue event")
    except (KeyError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        raise Invalid("trace object does not match the replay contract") from exc
    return {
        "run": body["run"],
        "version": body["version"],
        "terminal": outcome,
        "prediction": proposal,
        "receipt": receipt,
        "events": len(body["events"]),
    }
