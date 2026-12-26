import argparse
import json
import sys
from pathlib import Path

from .contracts import (
    DIGEST,
    READ_TOOLS,
    ROUTES,
    WRITE_TOOL,
    Conflict,
    Forbidden,
    Invalid,
    dump,
    fields,
    identifier,
    integer,
    read_json,
)
from .db import Database

PROTOCOL = "2025-11-25"
FRAME_LIMIT = 24_576
KEY_SCHEMA = {"type": "string", "maxLength": 60, "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"}


def tool_list(allow_write):
    tools = [
        {
            "name": name,
            "description": f"Read a {kind} object by key.",
            "inputSchema": {
                "type": "object",
                "properties": {"key": KEY_SCHEMA},
                "required": ["key"],
                "additionalProperties": False,
            },
        }
        for kind, name in READ_TOOLS.items()
    ]
    if allow_write:
        tools.append(
            {
                "name": WRITE_TOOL,
                "description": "Route a ticket by exact approved effect ID.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "key": KEY_SCHEMA,
                        "label": {"type": "string", "enum": list(ROUTES["ticket"])},
                        "revision": {"type": "integer", "minimum": 1},
                        "effect_id": {"type": "string", "pattern": r"^[a-f0-9]{64}$"},
                    },
                    "required": ["key", "label", "revision", "effect_id"],
                    "additionalProperties": False,
                },
            }
        )
    return tools


def call(db: Database, name, arguments, *, allow_write=False):
    read_kind = next((kind for kind, tool in READ_TOOLS.items() if tool == name), None)
    if read_kind:
        key = identifier(fields(arguments, "key")["key"])
        with db.connect() as conn:
            item = conn.execute(
                "SELECT * FROM objects WHERE key=? AND type=?", (key, read_kind)
            ).fetchone()
        if not item:
            raise Invalid("connector object is unavailable")
        return dict(item) | {"facts": json.loads(item["facts"] or "null")}
    if name != WRITE_TOOL or not allow_write:
        raise Forbidden("connector write is unavailable in this session")
    payload = fields(arguments, "key", "label", "revision", "effect_id")
    key = identifier(payload["key"])
    revision = integer(payload["revision"], 1, 2**62)
    label, effect_id = payload["label"], payload["effect_id"]
    if (
        not isinstance(label, str)
        or label not in ROUTES["ticket"]
        or not isinstance(effect_id, str)
        or not DIGEST.fullmatch(effect_id)
    ):
        raise Invalid("ticket effect payload is invalid")
    with db.connect(write=True) as conn:
        previous = conn.execute(
            "SELECT payload,receipt FROM effects WHERE id=?", (effect_id,)
        ).fetchone()
        if previous:
            if previous["payload"] != dump(payload):
                raise Conflict("effect ID already belongs to a different request")
            return json.loads(previous["receipt"])
        current = conn.execute(
            "SELECT route,revision FROM objects WHERE key=? AND type='ticket'", (key,)
        ).fetchone()
        if current is None or current["revision"] != revision:
            raise Conflict("ticket changed since evidence was read")
        changed = current["route"] != label
        if changed:
            conn.execute("UPDATE objects SET route=?,revision=revision+1 WHERE key=?", (label, key))
        receipt = {
            "key": key,
            "label": label,
            "from_revision": revision,
            "revision": revision + changed,
            "effect_id": effect_id,
            "changed": changed,
        }
        conn.execute(
            "INSERT INTO effects VALUES (?,?,?)", (effect_id, dump(payload), dump(receipt))
        )
    return receipt


def _send(response):
    sys.stdout.write(dump(response) + "\n")
    sys.stdout.flush()


def serve(db, *, allow_write=False):
    initialized = False
    ready = False
    stream = sys.stdin.buffer
    while raw := stream.readline(FRAME_LIMIT + 1):
        if len(raw) > FRAME_LIMIT or not raw.endswith(b"\n"):
            return
        try:
            message = read_json(raw)
        except Invalid:
            _send(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            )
            continue
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request"},
                }
            )
            continue
        method = message.get("method")
        if "id" not in message:
            if initialized and method == "notifications/initialized":
                ready = True
            continue
        request_id = message["id"]
        if type(request_id) not in (int, str):
            _send(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid ID"}}
            )
            continue
        params = message.get("params", {})
        reply = {"jsonrpc": "2.0", "id": request_id}
        try:
            if method == "initialize" and not initialized:
                if not isinstance(params, dict) or not isinstance(
                    params.get("protocolVersion"), str
                ):
                    raise Invalid("protocol version is required")
                initialized = True
                result = {
                    "protocolVersion": PROTOCOL,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "runfettle-connector", "version": "1.0.0"},
                }
            elif method == "ping":
                result = {}
            elif ready and method == "tools/list":
                result = {"tools": tool_list(allow_write)}
            elif ready and method == "tools/call" and isinstance(params, dict):
                try:
                    value = call(
                        db, params.get("name"), params.get("arguments"), allow_write=allow_write
                    )
                    result = {
                        "isError": False,
                        "structuredContent": value,
                        "content": [{"type": "text", "text": dump(value)}],
                    }
                except (Invalid, Conflict, Forbidden) as exc:
                    result = {
                        "isError": True,
                        "content": [{"type": "text", "text": str(exc)}],
                        "structuredContent": {"code": type(exc).__name__},
                    }
            else:
                reply["error"] = {"code": -32601, "message": "Method unavailable"}
                _send(reply)
                continue
            reply["result"] = result
        except Invalid:
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        _send(reply)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("connector", type=Path)
    parser.add_argument("--approval-channel", action="store_true")
    args = parser.parse_args()
    if not args.connector.is_file():
        parser.error("connector database is unavailable")
    serve(Database(args.connector), allow_write=args.approval_channel)


if __name__ == "__main__":
    main()
