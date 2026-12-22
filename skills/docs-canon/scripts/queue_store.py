"""Private, per-project queue journal. Schema numbers are independent of releases."""
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3

APP = 0x44435131
SCHEMA = 2
FORMAT = 1


class JournalError(Exception):
    pass


def check(db):
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise JournalError("corrupt")


def migrate(db, old):
    if old < 1:
        db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY NOT NULL, body TEXT NOT NULL)")
        db.execute("PRAGMA application_id=%d" % APP)
        db.execute("PRAGMA user_version=1")
    if old < 2:
        db.execute("ALTER TABLE runs ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
        db.execute("PRAGMA user_version=2")


class Journal:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        folder = self.path.parent
        if folder.resolve() != folder or self.path.is_symlink():
            raise JournalError("storage")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.exists():
            if not self.path.is_file() or self.path.stat().st_nlink != 1:
                raise JournalError("storage")
        else:
            with self.path.open("ab"):
                pass
        if os.name != "nt":
            self.path.chmod(0o600)
        db = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        db.execute("PRAGMA trusted_schema=OFF")
        return db

    def prepare(self):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("PRAGMA user_version").fetchone()[0]
                app = db.execute("PRAGMA application_id").fetchone()[0]
                if old > SCHEMA:
                    raise JournalError("newer")
                if old < 0 or (old and app != APP) or (not old and (
                        app or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone())):
                    raise JournalError("foreign")
                check(db)
                if 0 < old < SCHEMA:
                    for key,body in db.execute("SELECT id,body FROM runs"):
                        self.decode(key,body)
                    # Keep the writer reservation while a second reader takes a consistent copy.
                    backup = self.path.with_suffix(".v%d-%s.bak" % (old, secrets.token_hex(6)))
                    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    os.close(fd)
                    with closing(self.connect()) as source, closing(sqlite3.connect(backup)) as dest:
                        source.backup(dest)
                        check(dest)
                if old < SCHEMA:
                    migrate(db, old)
                db.execute("SELECT id,body,revision FROM runs LIMIT 0")
                check(db)
                db.commit()
            except Exception:
                db.rollback()
                raise

    @staticmethod
    def decode(key,body):
        value=json.loads(body)
        if not isinstance(value,dict) or value.get("format")!=FORMAT or value.get("id")!=key:
            raise JournalError("format")
        return value

    @staticmethod
    def current(db):
        if (db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA or
                db.execute("PRAGMA application_id").fetchone()[0] != APP):
            raise JournalError("schema")
        row = db.execute("SELECT rowid,id,revision,body FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
        if not row:
            return None
        value = Journal.decode(row[1],row[3])
        value["revision"] = row[2]
        return value

    def load(self):
        with closing(self.connect()) as db:
            return self.current(db)

    def save(self, state):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self.current(db)
            revision = state.get("revision", 0)
            body = json.dumps(dict(state, format=FORMAT), ensure_ascii=False, allow_nan=False)
            if revision:
                if not previous or (previous["id"],previous["revision"]) != (state["id"],revision):
                    raise JournalError("changed")
                db.execute("UPDATE runs SET body=?,revision=revision+1 WHERE id=?", (body,state["id"]))
            else:
                if previous and previous["state"] not in ("complete","stopped","discarded"):
                    raise JournalError("busy")
                db.execute("INSERT INTO runs (id,body) VALUES (?,?)", (state["id"],body))
                db.execute("DELETE FROM runs WHERE rowid NOT IN (SELECT rowid FROM runs ORDER BY rowid DESC LIMIT 20)")
            db.commit()
            state["revision"] = revision+1
