import argparse
import getpass
import json
import signal
import sqlite3
import sys
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

from .accounts import add_user, disable_user
from .connector import serve as serve_connector
from .contracts import ROLES, ROUTES, Invalid, dump, fields, identifier, read_json, telemetry, text
from .control import get_run
from .demo import seed
from .inference import LocalModel
from .replay import replay
from .services import doctor, launch, recording, work
from .settings import Settings
from .web import app_for


def import_objects(db, file_path, *, dry_run=False):
    with file_path.open("rb") as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000:
        raise Invalid("import exceeds the byte limit")
    data = read_json(raw)
    if not isinstance(data, list) or not 1 <= len(data) <= 300:
        raise Invalid("import must have 1 to 300 records")
    assembled = {}
    for number, obj in enumerate(data, 1):
        try:
            fields(obj, "key", "type", "title", "body", "facts")
            key, kind = identifier(obj["key"]), identifier(obj["type"])
            if key in assembled or kind not in ROUTES:
                raise Invalid("invalid type or duplicate identity in import batch")
            facts = obj["facts"]
            if kind == "investigation":
                facts = dump(telemetry(facts))
            elif facts is not None:
                raise Invalid("only investigation records accept telemetry")
            assembled[key] = (kind, text(obj["title"], 160), text(obj["body"], 1200), facts)
        except Invalid as exc:
            raise Invalid(f"record {number}: {exc}") from exc
    with db.connect(write=True) as conn:
        for key, values in assembled.items():
            current = conn.execute(
                "SELECT type,title,body,facts FROM objects WHERE key=?", (key,)
            ).fetchone()
            if dry_run and (current is None or values[0] == current["type"]):
                continue
            if current is None:
                conn.execute("INSERT INTO objects VALUES (?,?,?,?,1,NULL,?)", (key, *values))
            elif values[0] != current["type"]:
                raise Invalid(f"record {key}: object type cannot change under the same key")
            elif tuple(current) != values:
                conn.execute(
                    "UPDATE objects SET title=?,body=?,facts=?,revision=revision+1 WHERE key=?",
                    (*values[1:], key),
                )
    return len(assembled)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="runfettle")
    parser.add_argument("--state", type=Path, default=Path("runfettle-state"))
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--sample", action="store_true")
    model = sub.add_parser("model-config")
    for arg in ("endpoint", "alias", "weights", "runtime"):
        model.add_argument(arg)
    user = sub.add_parser("user-add")
    user.add_argument("name")
    user.add_argument("role", choices=sorted(ROLES))
    disable = sub.add_parser("user-disable")
    disable.add_argument("name")
    load = sub.add_parser("import-objects")
    load.add_argument("path", type=Path)
    load.add_argument("--check", action="store_true")
    sub.add_parser("doctor")
    sub.add_parser("setup")
    for command in ("up", "demo"):
        sub.add_parser(command).add_argument("--port", type=int, default=8034)
    worker = sub.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    web = sub.add_parser("serve")
    web.add_argument("--port", type=int, default=8034)
    web.add_argument("--secure-cookie", action="store_true")
    web.add_argument("--host-header", action="append", default=[])
    sub.add_parser("mcp-stdio")
    effect = sub.add_parser("effect-status")
    effect.add_argument("run_id")
    recorded = sub.add_parser("replay")
    recorded.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    settings = Settings(args.state.resolve())
    try:
        if args.command == "demo":
            print("Recorded synthetic examples only. No workspace or live model.")
            launch(recording(), args.port)
            return 0
        if args.command == "replay":
            with args.path.open("rb") as stream:
                data = stream.read(200_001)
            if len(data) > 200_000:
                raise Invalid("replay file exceeds its byte limit")
            print(json.dumps(replay(read_json(data)), indent=2))
            return 0
        if args.command == "setup":
            if not sys.stdin.isatty() or settings.root.exists():
                raise Invalid("setup needs a terminal and a new --state directory")
            print("New sample workspace. Create three separate local accounts.")
            actors = []
            for role in ("developer", "operator", "reviewer"):
                name = identifier(input(f"{role} username: "))
                password = getpass.getpass("New password (12 to 256 characters): ")
                if (
                    any(name == n or password == p for n, _, p in actors)
                    or not 12 <= len(password) <= 256
                    or password != getpass.getpass("Confirm password: ")
                ):
                    raise Invalid("use distinct names and passwords and confirm each password")
                actors.append((name, role, password))
            settings.root.mkdir(mode=0o700, parents=True)
            settings.control.migrate()
            settings.connector.migrate("connector.sql")
            with settings.connector.connect(write=True) as conn:
                seed(conn)
            for actor in actors:
                add_user(settings.control, *actor)
            print(
                "Sample ready. Configure llama.cpp with model-config, then run up with the same --state."
            )
            return 0
        if args.command == "init":
            settings.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            settings.control.migrate()
            settings.connector.migrate("connector.sql")
            if args.sample:
                with settings.connector.connect(write=True) as conn:
                    seed(conn)
            return 0
        if not settings.control.path.is_file() or not settings.connector.path.is_file():
            raise Invalid("initialize the state directory first")
        if args.command == "doctor":
            return doctor(settings)
        if args.command == "model-config":
            cfg = {key: getattr(args, key) for key in ("endpoint", "alias", "weights", "runtime")}
            LocalModel(**cfg).check()
            output = settings.root / "model.json"
            with NamedTemporaryFile(
                dir=settings.root, mode="w", prefix=".model-", delete=False
            ) as pending:
                scratch = Path(pending.name)
                try:
                    pending.write(dump(cfg) + "\n")
                    pending.flush()
                    scratch.replace(output)
                finally:
                    scratch.unlink(missing_ok=True)
        elif args.command == "user-add":
            if not sys.stdin.isatty():
                raise Invalid("run account setup in a terminal")
            password = getpass.getpass("New password: ")
            if password != getpass.getpass("Confirm password: "):
                raise Invalid("passwords differ")
            add_user(settings.control, args.name, args.role, password)
        elif args.command == "user-disable":
            disable_user(settings.control, args.name)
        elif args.command == "import-objects":
            count = import_objects(settings.connector, args.path, dry_run=args.check)
            print(("Validated" if args.check else "Imported") + f" {count} connector records.")
        elif args.command == "effect-status":
            with settings.control.connect() as conn:
                record = get_run(conn, identifier(args.run_id))
                receipt_id = record["effect_id"]
            with settings.connector.connect() as conn:
                row = conn.execute(
                    "SELECT receipt FROM effects WHERE id=?", (receipt_id,)
                ).fetchone()
            print(
                json.dumps(
                    {
                        "run": args.run_id,
                        "state": record["status"],
                        "effect": receipt_id,
                        "receipt": json.loads(row["receipt"]) if row else None,
                    },
                    indent=2,
                )
            )
        elif args.command == "mcp-stdio":
            serve_connector(settings.connector)
        elif args.command == "worker":
            model = settings.model()
            stop = threading.Event()
            signal.signal(signal.SIGTERM, lambda *_: stop.set())
            work(settings, model, stop, args.once)
        elif args.command in ("serve", "up"):
            hosts = tuple(getattr(args, "host_header", [])) or ("127.0.0.1",)
            model = settings.model()
            if args.command == "up":
                model.check()
            launch(
                app_for(
                    settings.control,
                    model,
                    secure=getattr(args, "secure_cookie", False),
                    hosts=hosts,
                ),
                args.port,
                settings if args.command == "up" else None,
                model,
            )
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, sqlite3.Error) as exc:
        if isinstance(exc, sqlite3.Error):
            print(
                f"Database error: {getattr(exc, 'sqlite_errorname', type(exc).__name__)}",
                file=sys.stderr,
            )
        elif isinstance(exc, OSError):
            print(
                f"Filesystem or service error: {exc.strerror or type(exc).__name__}",
                file=sys.stderr,
            )
        else:
            print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
