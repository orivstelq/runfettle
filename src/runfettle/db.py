import os
import sqlite3
from contextlib import closing, contextmanager
from importlib.resources import files
from pathlib import Path


class Database:
    def __init__(self, path: Path):
        self.path = path.resolve()

    @contextmanager
    def connect(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=4, isolation_level=None)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA synchronous = FULL")
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def migrate(self, package="schema.sql"):
        os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        sql = files("runfettle").joinpath(package).read_text()
        with self.connect(write=True) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            target = 2 if package == "schema.sql" else 1
            if not 0 <= version <= target:
                raise ValueError("unsupported database schema")
            if not version:
                for statement in sql.split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute("PRAGMA user_version=1")
            if target == 2 and version < 2:
                for statement in files("runfettle").joinpath("upgrade.sql").read_text().split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute("PRAGMA user_version=2")
        with closing(sqlite3.connect(self.path, timeout=4)) as conn:
            if conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise ValueError("database must be on a local filesystem supporting WAL")
