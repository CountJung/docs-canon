"""Account-local, project-scoped memory. No provider credentials or granted permissions."""
from contextlib import closing
import json
import os
import re
import secrets
import sqlite3
import time

MAX_CONTEXT = 6000


def recent(turns):
    """Use only whole, visible exchanges. Do not splice a long reply into new instructions."""
    result = []
    for item in reversed(turns):
        row = {"question": item["user"], "answer": item["reply"]}
        if len(json.dumps([row, *result], ensure_ascii=False)) > MAX_CONTEXT:
            break
        result.insert(0, row)
    return result


class Memory:
    def __init__(self, home, project, error):
        self.home = home / "context"
        self.project = project
        self.error = error

    def connect(self):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        file = self.home / "context.sqlite3"
        if self.home.is_symlink() or file.is_symlink() or (file.exists() and file.stat().st_nlink != 1):
            raise self.error("storage")
        if not file.exists():
            try:
                os.close(os.open(file, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
            except FileExistsError:
                pass
        db = sqlite3.connect(file, timeout=2)
        try:
            if db.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise self.error("storage")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS context(
                project TEXT, vendor TEXT, room TEXT, revision TEXT, body TEXT, touched INTEGER,
                PRIMARY KEY(project,vendor,room))""")
            # Additive lookup only. Earlier versions can still read the same context rows.
            db.execute("""CREATE TABLE IF NOT EXISTS step_rooms(
                project TEXT, card TEXT, room TEXT, kind TEXT, PRIMARY KEY(project,card,room))""")
            db.execute("PRAGMA user_version=1")
            return db
        except Exception:
            db.close()
            raise

    def read(self, vendor, room):
        with closing(self.connect()) as db:
            row = db.execute("SELECT revision,body FROM context WHERE project=? AND vendor=? AND room=?",
                             (self.project, vendor, room)).fetchone()
        return (row[0], json.loads(row[1])) if row else ("new", [])

    def save(self, vendor, room, rev, value, *, step=None):
        key = self.project, vendor, room
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT revision FROM context WHERE project=? AND vendor=? AND room=?", key).fetchone()
            if (old[0] if old else "new") != rev:
                raise self.error("stale")
            new = secrets.token_hex(16)
            db.execute("INSERT OR REPLACE INTO context VALUES(?,?,?,?,?,?)",
                       (*key, new, json.dumps(value, ensure_ascii=False), int(time.time())))
            if step is not None:
                card, kind = step
                db.execute("INSERT OR IGNORE INTO step_rooms VALUES(?,?,?,?)",
                           (self.project, card, room, kind))
            return new

    def activity(self, card, slots):
        if not (self.home / "context.sqlite3").exists():
            return []
        entries = []
        with closing(self.connect()) as db:
            # Include custom nodes even if the current template has changed since the run.
            known = db.execute("""SELECT r.room, r.kind FROM step_rooms r JOIN context c
                ON c.project=r.project AND c.room=r.room WHERE r.project=? AND r.card=?
                ORDER BY c.touched DESC LIMIT 30""", (self.project, card))
            for room, kind in {**slots, **dict(known)}.items():
                rows = db.execute("SELECT vendor,body FROM context WHERE project=? AND room=?",
                                  (self.project, room))
                for vendor, body in rows:
                    for item in json.loads(body)[-3:]:
                        entries.append(dict(vendor=vendor,kind=kind,at=item["at"],summary=item["summary"],
                                            verdict=item["verdict"],reported=item.get("reported",""),
                                            model=item.get("model","")))
        return sorted(entries, key=lambda row: row["at"])[-30:]

    def snapshot(self, vendor, room):
        revision, turns = self.read(vendor, room)
        note_rev, note = self.read(vendor, "@note")
        return dict(rev=revision, turns=turns, noteRev=note_rev, note=note or "", prior=recent(turns))


def external_id(value, error):
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}", value):
        raise error("session")
    return value.lower()


def resume_args(vendor, args, reference):
    # Keep the same login, model, tool restrictions and stdin handling as an isolated turn.
    args = args.copy()
    if vendor == "codex":
        args.remove("--ephemeral")
        args[-1:] = ["resume", reference, "-"]
    elif vendor == "claude":
        args.remove("--no-session-persistence")
        args.extend(["--resume", reference])
    else:
        args.extend(["--conversation", reference])
    return args
