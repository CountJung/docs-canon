"""In-memory link to one app session. No global session search or provider requests."""
import hmac
import json
import os
from pathlib import Path
import secrets
import runpy
import threading
import time

TASK_NAMES = runpy.run_path(str(Path(__file__).resolve().with_name("document_names.py")))["LEDGERS"]


def signature(key, body):
    return hmac.digest(key.encode(), body, "sha256").hex()


def notify(opener, url, project, nonce, key_fn, event):
    """Authenticate the loopback listener before passing any private data."""
    from urllib.request import Request
    key = key_fn("origin:" + project, nonce)
    challenge = secrets.token_hex(16).encode()
    with opener.open(Request(url+"board-origin", data=challenge), timeout=2) as response:
        if not hmac.compare_digest(response.read(65), signature(key, b"server:"+challenge).encode()):
            return False
    body = json.dumps(event, ensure_ascii=False).encode()
    headers = {"X-Origin-Proof": signature(key, b"bind:"+body)}
    with opener.open(Request(url+"board-origin", data=body, headers=headers), timeout=10) as response:
        return response.read(4) == b"ok"


def visible(text, check):
    # Hide the entire message if it looks sensitive. Never show tool or file payloads.
    if not isinstance(text, str) or not text.strip():
        return ""
    try:
        return check(text, 16000)
    except Exception:
        return "[…]"


def transcript(rows, check):
    """Codex paginated summaries, newest first. Ignore commands, reasoning and media."""
    turns = []
    for row in reversed(rows[:12]):
        questions, answer = [], ""
        for item in row.get("items", []):
            if item.get("type") == "userMessage":
                questions.extend(part["text"] for part in item.get("content", [])
                                 if part.get("type") == "text" and isinstance(part.get("text"), str))
            if item.get("type") == "agentMessage" and item.get("phase") == "final_answer":
                answer = item.get("text", "")
        if not questions:
            continue
        message = "\n".join(questions)
        # A resumed worker packet includes source files. Only display its task and summary.
        if message.startswith("Continue this Kanban card in the linked session.\n"):
            try:
                task = json.loads(message.splitlines()[-1]).get("task")
                summary = json.loads(answer).get("summary") if answer else ""
                message, answer = task, summary
            except (AttributeError, ValueError, TypeError):
                message, answer = "[…]", "[…]"
        elif message.startswith(("You are in an isolated Kanban text conversation.",
                               "Continue this app session from Kanban.", "Default to ")):
            try:
                envelope = json.loads(message.splitlines()[-1])
                if envelope.get("previous") == [] and isinstance(envelope.get("user"), str):
                    message = envelope["user"]
            except (AttributeError, ValueError):
                pass
        turns.append(dict(user=visible(message, check), reply=visible(answer, check)))
    # A different app-server process can report an active local turn as interrupted.
    idle = bool(rows and rows[0].get("completedAt") and rows[0].get("status") == "completed")
    return turns, idle


def revision_hint(path):
    # Only test for changes at the path returned by the app. Never parse local transcripts.
    if not path:
        return None
    if os.name == "nt" and path.startswith("\\\\?\\"):
        path = path[4:]
    p = Path(path)
    if not p.is_absolute() or str(p).startswith(("//", "\\\\")) or p.suffix != ".jsonl":
        return None
    try:
        p = p.resolve(strict=True)
        if p.is_relative_to((Path.home()/".codex/sessions").resolve()):
            stat = p.stat()
            return str(p), stat.st_mtime_ns, stat.st_size
    except (OSError, RuntimeError):
        pass
    return None


ROUTE_TTL = 8 * 3600


def claude_project(reference, *, bind=None, receiver=None):
    """Read a validated route, or atomically replace it and return its previous destination."""
    import sqlite3
    from contextlib import closing
    from uuid import UUID

    if not isinstance(reference, str) or str(UUID(reference)) != reference.lower():
        raise ValueError("Invalid session")
    folder = Path.home()/".docs-canon"/"boards"
    db = folder/"app-routes.sqlite3"
    if db.is_symlink():
        raise ValueError("Invalid route storage")
    if bind is None and not db.exists():
        return None
    if bind is not None:
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        if bind.resolve(strict=True) != bind or project_boundary(bind) != bind:
            raise ValueError("Invalid project")
    key = ("claude", reference.lower())
    now = time.time()
    try:
        with closing(sqlite3.connect(db, timeout=2)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS routes (vendor TEXT, session TEXT, project TEXT, "
                         "updated REAL, PRIMARY KEY(vendor,session))")
            if bind is not None:
                conn.execute("DELETE FROM routes WHERE updated <= ? OR updated > ?", (now-ROUTE_TTL, now))
                prior = conn.execute("SELECT project FROM routes WHERE vendor=? AND session=?", key).fetchone()
                # One board accepts one explicitly selected Claude session at a time.
                conn.execute("DELETE FROM routes WHERE vendor=? AND project=?", (key[0], str(bind)))
                conn.execute("INSERT OR REPLACE INTO routes VALUES(?,?,?,?)", (*key, str(bind), now))
                return Path(prior[0]) if prior else None
            if receiver is not None and conn.execute(
                    "SELECT 1 FROM routes WHERE vendor=? AND project=? AND session<>? AND updated>? AND updated<=?",
                    (key[0], str(receiver), key[1], now-ROUTE_TTL, now)).fetchone():
                raise ValueError("Another session is linked")
            row = conn.execute("SELECT project,updated FROM routes WHERE vendor=? AND session=?", key).fetchone()
            if not row:
                return None
            path, at = row
            if not 0 <= now-at < ROUTE_TTL:
                conn.execute("DELETE FROM routes WHERE vendor=? AND session=? AND updated=?", (*key, at))
                return None
    except sqlite3.Error as exc:
        raise ValueError("Unavailable session routing") from exc
    if not isinstance(path, str) or path.startswith(("//", "\\\\")) or not Path(path).is_absolute():
        raise ValueError("Invalid route")
    root = Path(path)
    if root.resolve(strict=True) != root or project_boundary(root) != root:
        raise ValueError("Project moved")
    return root


def task_project(folder):
    return (folder/"docs/TODO.md").is_file() and any(
        (folder/p).is_file() for p in ("AGENTS.md","README.md","CLAUDE.md","GEMINI.md"))


def owns_tasks(top):
    """The top level keeps its own task list under any supported name."""
    return any(p.name.casefold() in TASK_NAMES and p.is_file()
               for folder in (top, top/"docs") if folder.is_dir() for p in folder.iterdir())


def project_boundary(cwd):
    """The Git top level, unless only a folder between it and cwd keeps the task list."""
    roots = (cwd, *cwd.parents)
    top = next((p for p in roots if (p/".git").exists()), None)
    if top is not None and owns_tasks(top):
        return top
    # In a non-Git project docs/TODO.md still belongs to the parent project.
    for candidate in roots:
        if candidate in (top, Path.home(), candidate.parent):
            break
        if task_project(candidate):
            return candidate
    return top


def read_codex(rpc, reference, root, check):
    info = rpc(2, "thread/read", {"threadId": reference, "includeTurns": False})["thread"]
    cwd = Path(info["cwd"])
    if (info.get("id") != reference or info.get("agentRole") or info.get("agentNickname")
            or isinstance(info.get("source"), dict) or not cwd.is_absolute()
            or str(cwd).startswith(("//", "\\\\")) or not cwd.resolve().is_relative_to(root)):
        raise ValueError("Wrong app session")
    boundary = project_boundary(cwd.resolve())
    if boundary and boundary != root:
        raise ValueError("Different project")
    hint = revision_hint(info.get("path"))
    result = rpc(3, "thread/turns/list", dict(threadId=reference, limit=12,
                                              sortDirection="desc", itemsView="summary"))
    turns, idle = transcript(result["data"], check)
    status = info.get("status")
    # A separate reader often sees notLoaded. A known active thread always wins
    # over a lagging list whose most recent visible turn has already completed.
    if status is not None:
        state = status.get("type") if isinstance(status, dict) else status
        idle = idle and state in ("notLoaded", "idle")
    return turns, idle, hint


class Origin:
    def __init__(self, vendor, reference):
        self.vendor = vendor
        self.reference = reference
        self.key = secrets.token_hex(16)
        self.rev = secrets.token_hex(16)
        self.turns = []
        self.idle = False
        self.checked = 0
        self.created = time.monotonic()
        self.refresh = threading.Lock()
        self.hint = None
        self.routed = False

    def update(self, turns, idle, hint=None):
        self.hint = hint
        if (self.turns, self.idle) != (turns, idle):
            self.turns, self.idle = turns[-12:], idle
            self.rev = secrets.token_hex(16)
        self.checked = time.monotonic()

    def hook(self, event, text, check):
        value = visible(text, check)
        if not value:
            if event in ("UserPromptSubmit", "BeforeAgent"):
                self.update(self.turns, False)
            raise ValueError("No visible message")
        if event in ("UserPromptSubmit", "BeforeAgent"):
            if self.idle or not self.turns or self.turns[-1]["user"] != value:
                self.update(self.turns+[dict(user=value, reply="")], False)
        elif event in ("Stop", "AfterAgent") and self.turns and not self.idle:
            self.update(self.turns[:-1]+[dict(user=self.turns[-1]["user"], reply=value)], True)
