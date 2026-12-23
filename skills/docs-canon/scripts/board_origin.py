"""In-memory link to one app session. No global session search or provider requests."""
import hmac
import json
import os
from pathlib import Path
import secrets
import threading
import time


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
        # Unwrap only our text-only request, never re-execute it.
        if message.startswith(("You are in an isolated Kanban text conversation.",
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


def project_boundary(cwd):
    roots = (cwd, *cwd.parents)
    boundary = next((p for p in roots if (p/".git").exists()), None)
    if boundary is None:
        # In a non-Git project docs/TODO.md still belongs to the parent project.
        for candidate in roots:
            if candidate == Path.home() or candidate == candidate.parent:
                break
            if (candidate/"docs/TODO.md").is_file() and any(
                    (candidate/p).is_file() for p in ("AGENTS.md","README.md","CLAUDE.md","GEMINI.md")):
                boundary = candidate
                break
    return boundary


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
