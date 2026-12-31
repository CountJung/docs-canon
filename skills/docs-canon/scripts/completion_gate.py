"""Completion gate shared by agent hooks, Git hooks and the board.

Hooks only compare recorded results. Project commands run only through an explicit --gate run.
Local hooks can be disabled or bypassed, so they are reminders and not a security boundary.
"""
import argparse
from fnmatch import fnmatch
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

CONFIG = "docs/gate.json"
VENDORS = ("claude", "codex", "agy")
KEEP = 300
HUNK = re.compile(r"^@@ -\S+ \+(\d+)")
ALLOW_SECRET = "docs-canon: allow-secret"
SECRETS = {
    "private key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})",
    "AWS access key": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "Google API key": r"\bAIza[A-Za-z0-9_-]{35}",
    "API key": r"\bsk-[A-Za-z0-9_-]{24,}",
    "Slack token": r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}",
}
TEXT = {
    "none": ("검증 기록 없음", "no verification recorded"),
    "criteria": ("착수 기준이 변경되었거나 완료 이력에 기준 확인값 없음", "acceptance baseline changed or closure receipt missing"),
    "stale": ("검증 뒤 파일이 바뀜. 다시 검증", "files changed after verification. Verify again"),
    "running": ("검증이 실행 중이거나 중단됨", "verification is running or was interrupted"),
    "changed": ("검증 중에 파일이 바뀜", "files changed during verification"),
    "failed": ("검증 실패", "verification failed"),
    "checks": ("필수 검사", "required checks"),
    "ui": ("UI 점검", "UI review"),
    "review": ("독립 최종 리뷰", "independent final review"),
    "wiki": ("Wiki 갱신 판단", "wiki decision"),
    "deps": ("선행 작업 미완료", "unfinished prerequisites"),
    "gone": ("TODO·PENDING에서 빠졌지만 완료·취소 기록이 없음", "removed without a completion or cancellation record"),
    "docs": ("문서 검사 실패", "document check failed"),
    "untracked": ("커밋에 없는 파일을 가리키는 링크", "links to files missing from the commit"),
    "staged": ("스테이징한 문서와 디스크 내용이 다름. 문서를 스테이징하거나 stash한 뒤 다시 확인",
               "staged documents differ from the files on disk. Stage or stash them and check again"),
    "tip": ("푸시할 리비전의 필수 검사 기록 없음", "no passing required checks for the pushed revision"),
    "secret": ("비밀정보로 보이는 값", "possible secret"),
}


def words(code, english=False):
    return TEXT[code][bool(english)]


def environment():
    return f"{platform.system()}-{platform.machine()}"


def load_config(root):
    try:
        data = json.loads((root / CONFIG).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{CONFIG}: {exc}") from None
    strings = lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    if not isinstance(data, dict) or not set(data) <= {"checks", "ui", "review", "wiki"}:
        raise ValueError(f"{CONFIG}: use only checks, ui, review and wiki")
    data = {"ui": [], "review": True, "wiki": False, **data}
    checks = data.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError(f"{CONFIG}: checks needs at least one command")
    for item in checks:
        if (not isinstance(item, dict) or not set(item) <= {"name", "command", "minutes"}
                or not isinstance(item.get("name"), str) or not item["name"]
                or not strings(item.get("command")) or not item["command"]
                or type(item.setdefault("minutes", 10)) is not int or not 1 <= item["minutes"] <= 120):
            raise ValueError(f"{CONFIG}: each check needs a name, a command array and minutes from 1 to 120")
    if len({c["name"] for c in checks}) != len(checks):
        raise ValueError(f"{CONFIG}: check names must be unique")
    if not strings(data["ui"]) or any(type(data[key]) is not bool for key in ("review", "wiki")):
        raise ValueError(f"{CONFIG}: ui is a list of patterns, review and wiki are true or false")
    return data


def find_root(folder):
    """The nearest gated project inside one repository. Projects without a config stay untouched."""
    folder = Path(folder)
    if not folder.is_absolute() or not folder.is_dir():
        return None
    folder = folder.resolve()
    for root in (folder, *folder.parents):
        if (root / CONFIG).is_file():
            return root
        if (root / ".git").exists():
            break
    return None


class Gate:
    def __init__(self, root, docs, paths=None):
        self.root, self.docs = Path(root).resolve(), docs
        # Patterns and Git hooks work from the top level. A nested gate would silently miss files.
        if not (self.root / ".git").exists():
            raise ValueError(f"{CONFIG}: use it only at the top level of a Git repository")
        self.config = load_config(self.root)
        names = argparse.Namespace(todo=None, pending=None, history=[], registry=None, docs_dir=None)
        self.paths = paths or docs["board_paths"](self.root, names)
        self.identity = docs["board_identity"](self.root, self.paths)
        self.store = Path.home() / ".docs-canon" / "gate" / (self.identity + ".json")
        self.forget()

    def forget(self):
        # Each Git process costs about 70 ms on Windows. Read every fact once per command.
        self._trees, self._states, self._commits, self._changed, self._git_paths = {}, {}, {}, {}, None

    def git(self, *args, env=None, check=True, feed=None):
        source = {"stdin": subprocess.DEVNULL} if feed is None else {"input": feed.encode("utf8")}
        try:
            result = subprocess.run(["git", "-c", "core.quotepath=false", "-c", "core.fsmonitor=false", *args],
                                    cwd=self.root, env=env, capture_output=True, **source,
                                    timeout=60, creationflags=self.docs["NO_WINDOW"])
        except subprocess.TimeoutExpired:
            raise ValueError(f"git {args[0]}: timeout") from None
        if result.returncode:
            if check:
                raise ValueError(f"git {args[0]}: " + result.stderr.decode("utf8", "replace").strip()[-300:])
            return None
        return result.stdout if feed is not None else result.stdout.decode("utf8", "replace")

    def commit(self, name):
        if name not in self._commits:
            self._commits[name] = (self.git("rev-parse", "--verify", "-q", name + "^{commit}", check=False) or "").strip()
        return self._commits[name]

    def base(self):
        """Unpushed work is still being completed, including commits made before the agent stops."""
        head = self.commit("HEAD")
        if head and self.commit("@{upstream}"):
            return (self.git("merge-base", "@{upstream}", head, check=False) or "").strip() or head
        return head

    def tree(self, source):
        """Content id of the worktree, the index or a commit, without the task documents.

        Closing a card edits those documents. Any other change needs a new verification.
        The user's index and object database are never written.
        """
        if source in self._trees:
            return self._trees[source]
        with tempfile.TemporaryDirectory(prefix="dc-gate-") as folder:
            folder = Path(folder)
            (folder / "objects").mkdir()
            if self._git_paths is None:
                found = self.git("rev-parse", "--git-path", "index", "--git-path", "objects").splitlines()
                self._git_paths = [(self.root / name).resolve() for name in found]
            env = dict(os.environ, GIT_INDEX_FILE=str(folder / "index"), GIT_OBJECT_DIRECTORY=str(folder / "objects"),
                       GIT_ALTERNATE_OBJECT_DIRECTORIES=str(self._git_paths[1]))
            if source in ("worktree", "index"):
                # git commit -a and partial commits hand the hook a separate index.
                custom = os.environ.get("GIT_INDEX_FILE")
                index = (self.root / custom).resolve() if custom else self._git_paths[0]
                if index.is_file():
                    shutil.copy2(index, folder / "index")
                if source == "worktree":
                    self.git("add", "-A", "--", ":/", env=env)
            else:
                self.git("read-tree", source, env=env)
            ledgers = {self.docs["rel"](path, self.root) for path in self.paths.values()}
            folder_name = self.docs["rel"](self.paths["todo"].parent, self.root)
            wiki = self.docs["wiki_module"]()["folder"](self.root, self.paths["todo"])
            ledgers |= {folder_name + "/KANBAN.md", folder_name + "/tasks", self.docs["rel"](wiki, self.root)}
            self.git("rm", "-r", "-f", "-q", "--cached", "--ignore-unmatch", "--", *sorted(ledgers), env=env)
            self._trees[source] = self.git("write-tree", env=env).strip()
        return self._trees[source]

    def state(self, source):
        """Open, finished and withdrawn task ids of one revision."""
        if source not in self._states:
            keys, texts = ("todo", "pending", "history"), {}
            if source == "worktree":
                texts = {key: self.docs["read"](self.paths[key]) if self.paths[key].is_file() else "" for key in keys}
            else:
                revision = "" if source == "index" else source
                # One process reads all three files. A missing file has no size in the reply.
                data = self.git("cat-file", "--batch", feed="".join(f"{revision}:{self.ledger(key)}\n" for key in keys))
                for key in keys:
                    header, _, data = data.partition(b"\n")
                    fields = header.split()
                    size = int(fields[2]) if len(fields) == 3 and fields[1] == b"blob" else None
                    texts[key] = "" if size is None else data[:size].decode("utf-8-sig", "replace")
                    data = data if size is None else data[size + 1:]
            cancelled = set()
            cards, _, done = self.docs["snapshot_cards"](texts, [], cancelled=cancelled)
            # A separate PENDING scope keeps the ID open but cannot supply the TODO contract.
            opened, ambiguous = {}, set()
            for card in cards:
                if card["group"] == "done":
                    continue
                key = card["id"]
                if key in opened and opened[key]["source"] == "todo":
                    if card["source"] == "todo":
                        ambiguous.add(key)
                    continue
                opened[key] = card
            self._states[source] = dict(open=opened, done={c["id"] for c in done} - set(opened),
                                        ambiguous=ambiguous,
                                        cancelled=cancelled, history=texts["history"], finished={c["id"]:c for c in done})
        return self._states[source]

    def changed(self, base, target):
        if (base, target) in self._changed:
            return self._changed[base, target]
        diff = ["diff", "--name-only", "--no-renames", "-z"]
        # No base means the card is as old as the repository.
        start = base or self.git("hash-object", "-t", "tree", "--stdin").strip()
        if target == "worktree":
            names = self.git(*diff, start)
            names += self.git("ls-files", "-z", "-o", "--exclude-standard", "--full-name", "--", ":/")
        else:
            names = self.git(*diff, *(["--cached"] if target == "index" else []), start,
                             *([] if target == "index" else [target]))
        self._changed[base, target] = sorted(set(filter(None, names.split("\0"))))
        return self._changed[base, target]

    def needs(self, changed):
        kinds = ["checks"]
        if any(fnmatch(name, pattern) for name in changed for pattern in self.config["ui"]):
            kinds.append("ui")
        if any(not name.lower().endswith(".md") for name in changed):
            kinds += [kind for kind in ("review", "wiki") if self.config[kind]]
        return kinds

    def records(self):
        try:
            if self.store.is_symlink():
                raise ValueError("Unsafe gate record.")
            rows = json.loads(self.store.read_text(encoding="utf8"))
        except FileNotFoundError:
            return []
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("Invalid gate record.")
        return rows

    def save(self, row, expected_baseline=None):
        """Keep baseline history as well as the bounded recent execution results."""
        with self.docs["board_locks"]()["hold"](self.identity, "gate", 10):
            rows = [r for r in self.records() if r.get("run") != row["run"]]
            if row["kind"] == "baseline":
                current = self.baseline(row["id"], rows)
                if (current and current["run"] or "") != expected_baseline:
                    raise ValueError("Acceptance baseline changed concurrently. Check the latest record.")
            rows.append(row)
            self.store.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            retained = [r for r in rows if r.get("kind") != "baseline"][-KEEP:]
            # Preserve explicit baseline changes; progress updates do not create baseline records.
            kept = [r for r in rows if r.get("kind") == "baseline" or r in retained]
            with tempfile.NamedTemporaryFile(dir=self.store.parent, delete=False, mode="w", encoding="utf8") as stream:
                json.dump(kept, stream, ensure_ascii=False)
            try:
                os.replace(stream.name, self.store)
            finally:
                Path(stream.name).unlink(missing_ok=True)

    def baseline(self, key, rows=None):
        return next((r for r in reversed(self.records() if rows is None else rows)
                     if r.get("id") == key and r.get("kind") == "baseline"), None)

    def contract(self, card):
        # The card's explicit acceptance field and independently labelled detail criteria,
        # not its progress, owner, date, general prose, checklist marks or product tree.
        criteria = [card.get("accept", "")]
        for line in card.get("detail", "").splitlines():
            fields = {}
            self.docs["board_fields"]([line], fields)
            if fields.get("accept"):
                criteria.append(fields["accept"])
        return dict(criteria=criteria,
                    checks=self.config["checks"], ui=self.config["ui"],
                    review=self.config["review"], wiki=self.config["wiki"])

    def pin_baseline(self, key, reason=None, approval=None):
        tasks = self.state("worktree")
        card = tasks["open"].get(key)
        if key in tasks["ambiguous"]:
            raise ValueError(f"{key}: baseline requires one unambiguous TODO card")
        if not card or card["group"] not in ("active", "review"):
            raise ValueError(f"{key}: baseline requires an open In Progress or Review card")
        contract = self.contract(card)
        if not any(self.docs["actionable"](v) for v in contract["criteria"]):
            raise ValueError(f"{key}: write the acceptance criteria before recording the baseline")
        prior = self.baseline(key)
        if prior and prior["contract"] == contract:
            return prior
        if prior and not (reason and approval):
            raise ValueError(f"{key}: acceptance baseline changed; record the approved reason with --gate rebaseline")
        if not prior and reason:
            raise ValueError(f"{key}: record the initial baseline first")
        row = dict(id=key, kind="baseline", run=os.urandom(16).hex(), state="recorded", time=time.time(), contract=contract,
                   previous=prior["run"] if prior else None, reason=reason or "", approval=approval or "")
        self.save(row, prior["run"] if prior else "")
        return row

    def baseline_ok(self, key, source="worktree"):
        baseline = self.baseline(key)
        if not baseline:
            return True
        tasks = self.state(source)
        if card := tasks["open"].get(key):
            return (card["source"] == "todo" and key not in tasks["ambiguous"]
                    and self.contract(card) == baseline["contract"])
        # Closing removes the acceptance text from TODO. Require an explicit receipt in
        # the same completion record, and retain the verification of that baseline.
        card = tasks["finished"].get(key)
        cards = [card] if card else []
        if not card:
            for history in self.archives(source):
                _, _, done = self.docs["snapshot_cards"]({"todo":"","pending":"","history":history}, [])
                cards.extend(c for c in done if c["id"] == key)
        marker = r"(?<!\w)baseline: " + baseline["run"] + r"(?![0-9a-fA-F])"
        config = {k:v for k,v in baseline["contract"].items() if k != "criteria"}
        return bool(len(cards) == 1 and config == self.config and
                    re.search(marker, cards[0].get("detail", "") + "\n" + cards[0].get("evidence", "")))

    def require_baseline(self, key):
        if self.baseline(key) and (key not in self.state("worktree")["open"] or not self.baseline_ok(key)):
            raise ValueError(f"{key}: {words('criteria', self.english)}; review the baseline before verification")

    def row(self, key, kind, state, **extra):
        baseline = self.baseline(key)
        return dict(run=os.urandom(8).hex(), id=key, kind=kind, state=state, tree=self.tree("worktree"),
                    baseline=baseline["run"] if baseline else None,
                    revision=self.commit("HEAD")[:12], env=environment(), python=platform.python_version(),
                    time=time.time(), **extra)

    def result(self, key, kind, trees):
        """Newest result for exactly this content and environment. Older passes never count."""
        rows = [r for r in self.records() if (key is None or r.get("id") == key) and r.get("kind") == kind]
        baseline = self.baseline(key) if key is not None else None
        current = [r for r in rows if r.get("tree") in trees and r.get("env") == environment()
                   and (key is None or r.get("baseline") == (baseline["run"] if baseline else None))]
        if not current:
            return "UNVERIFIED", "stale" if rows else "none"
        state = current[-1].get("state")
        return {"pass": ("PASS", ""), "fail": ("FAIL", "failed")}.get(
            state, ("UNVERIFIED", state if state in TEXT else "none"))

    def current(self, key, english=False):
        """Whether this task could be finished with the files as they are now."""
        base = self.base()
        return self.verdict(key, {self.tree("worktree")}, self.scope(key, base, "worktree", "HEAD"), english)

    def verdict(self, key, trees, changed, english=False, source="worktree"):
        if not self.baseline_ok(key, source):
            return "FAIL", [words("criteria", english)]
        found, reasons = {"PASS"}, []
        for kind in self.needs(changed):
            state, reason = self.result(key, kind, trees)
            found.add(state)
            if state != "PASS":
                reasons.append(f"{words(kind, english)} · {words(reason, english)}")
        return next(s for s in ("FAIL", "UNVERIFIED", "PASS") if s in found), reasons

    def ledger(self, key):
        return self.docs["rel"](self.paths[key], self.root)

    def shared(self, tip):
        """Newest commits of this history that a remote already has."""
        found = []
        for name in (tip, "MERGE_HEAD") if tip == "HEAD" else (tip,):
            if commit := self.commit(name):
                edge = self.git("rev-list", "--boundary", commit, "--not", "--remotes").split()
                found += [c[1:] for c in edge if c.startswith("-")] if edge else [commit]
        return found[:20]

    def moves(self, key, tip):
        """Newest commits that added this card to the open documents or removed it."""
        return (self.git("log", "-n", "20", "--format=%H", "-S" + key, self.commit(tip) or tip, "--",
                         self.ledger("todo"), self.ledger("pending"), check=False) or "").split()

    def scope(self, key, base, target, tip):
        """Files changed since the card was opened, plus everything not shared yet.

        Work pushed before closing and work committed before registering the card both count.
        """
        names = set(self.changed(base, target))
        for commit in self.moves(key, tip):
            parent = self.commit(commit + "^")
            if key in self.state(commit)["open"] and not (parent and key in self.state(parent)["open"]):
                names |= set(self.changed(parent, target))
                break
        return sorted(names)

    def prerequisites(self, key, base, tip):
        """Dependencies from the last version of the card, even if it is newer than the base."""
        places = [base, self.commit(tip)]
        places += [c for commit in self.moves(key, tip) for c in (self.commit(commit + "^"), commit)]
        for commit in filter(None, places[1:] + places[:1]):
            if card := self.state(commit)["open"].get(key):
                return self.docs["dependency_ids"](card.get("deps", ""))
        return []

    def archives(self, source="worktree"):
        """Old completion records may live in files such as docs/history/2025.md."""
        def archive(path):
            return path != self.ledger("history") and path.lower().endswith(".md") and any(
                part.lower().startswith(self.docs["HISTORY_NAMES"]) for part in Path(path).parts)
        if source == "worktree":
            return [self.docs["read"](path) for path in self.docs["markdown_files"](self.root)
                    if archive(self.docs["rel"](path, self.root))]
        names = self.git("ls-files", "--cached", "-z") if source == "index" else self.git("ls-tree", "-r", "--name-only", "-z",source)
        revision = "" if source == "index" else source
        return [self.git("show", f"{revision}:{name}") for name in names.split("\0") if archive(name)]

    def recorded(self, key, history):
        return any(self.docs["mentions"](text, key) for text in [history, *self.archives()])

    def closing(self, base, target):
        """Tasks this change finishes, with the reasons they cannot be finished yet."""
        now = self.state(target)
        if not base:
            return {}
        before = self.state(base)
        gone = before["open"].keys() - now["open"].keys() - now["done"] - now["cancelled"]
        finished = now["done"] - before["done"]
        tip = "HEAD" if target in ("worktree", "index") else target
        if finished or gone:
            # Work already shared by someone else was checked where it was finished.
            for commit in self.shared(tip):
                finished -= self.state(commit)["done"]
                gone = {key for key in gone if key in self.state(commit)["open"] or not self.moves(key, commit)}
        if gone:
            # A task archived in the same change is finished, not lost, and needs the same results.
            filed = set().union(*(self.docs["records"](text, history=True) for text in self.archives(target)))
            finished |= gone & filed
            gone = gone - filed
        problems = {key: [words("gone", self.english)] for key in gone}
        if not finished:
            return problems
        # Several cards may finish in separate commits before one push. A commit counts only for
        # the cards it already shows as done. A result for unfinished work never closes a card.
        commits = (self.git("rev-list", "-n", "50", tip, "^" + base, "--", self.ledger("history"), check=False) or "").split()
        for key in sorted(finished):
            trees = {self.tree(target)} | {self.tree(c) for c in commits if key in self.state(c)["done"]}
            problems[key] = self.verdict(key, trees, self.scope(key, base, target, tip), self.english, target)[1]
            waiting = [d for d in self.prerequisites(key, base, tip)
                       if d in now["open"] or not self.recorded(d, now["history"])]
            if waiting:
                problems[key].append(f"{words('deps', self.english)} · " + ", ".join(waiting))
        return problems

    @property
    def english(self):
        return not self.docs["korean_console"]()

    def documents(self, base, target):
        """Errors in changed links, tables and task transitions. Style warnings never block."""
        if not any(name.lower().endswith(".md") for name in self.changed(self.commit("HEAD"), target)):
            return []
        head, other = self.commit("HEAD"), set()
        if target == "index":
            # The checker reads files on disk. Judge only documents that match the commit.
            other = set(filter(None, (self.git("diff", "--name-only", "-z", "--", "*.md")
                                      + self.git("ls-files", "-z", "-o", "--exclude-standard", "--", "*.md")).split("\0")))
            staged = [name for name in self.changed(head, target) if name.lower().endswith(".md")]
            if mixed := sorted(other & set(staged)):
                return [f"{words('staged', self.english)} · " + ", ".join(mixed[:4])]
            links = set()
            for path in filter(Path.is_file, (self.root / name for name in staged)):
                for destination in self.docs["destinations"](path):
                    linked = self.docs["local_target"](path, destination)
                    if linked and linked.is_file() and linked.resolve().is_relative_to(self.root):
                        links.add(linked.resolve().relative_to(self.root).as_posix())
            if links:
                # A file on this disk does not help anyone who checks out the commit.
                # Compare here, because long lists do not fit on a Windows command line.
                rows = [row.partition("\t") for row in self.git("ls-files", "-s", "-z").split("\0") if row]
                kept = {name for _, _, name in rows}
                modules = tuple(name + "/" for mode, _, name in rows if mode.startswith("160000"))
                if missing := sorted(name for name in links - kept if not name.startswith(modules)):
                    return [f"{words('untracked', self.english)} · " + ", ".join(missing[:4])]
        closed = self.state(target)["done"] - (self.state(head)["done"] if head else set())
        args = [part for key in sorted(closed) for part in ("--closed-id", key)] if head else []
        try:
            result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", self.docs["__file__"],
                                     str(self.root), "--changed", *args], capture_output=True, encoding="utf8",
                                    errors="replace", stdin=subprocess.DEVNULL, timeout=60,
                                    creationflags=self.docs["NO_WINDOW"])
        except subprocess.TimeoutExpired:
            return [words("docs", self.english) + " · timeout"]
        if not result.returncode:
            return []
        found = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.startswith("    ")]
        lines = [line for line in found if line.partition(":")[0] not in other]
        if found and not lines:
            return []
        return [words("docs", self.english) + " · " + " / ".join(lines[:4])]

    def advice(self, key):
        run = " ".join(shell(part) for part in checker_command(self.docs, str(self.root), "--gate"))
        return self.docs["cli"](
            f"검증 실행: {run} run {key}\n검증을 마칠 수 없으면 카드를 검토로 두고, 외부 조건이나 승인을 기다리면 PENDING에 보류로 옮긴 뒤 종료하세요.",
            f"Verify with: {run} run {key}\nIf you cannot verify it, keep the card in Review. If it needs approval or an unavailable environment, move it to Blocked and stop.")

    def report(self, base, target):
        problems = {k: v for k, v in self.closing(base, target).items() if v}
        lines = [f"{key}: {reason}" for key, reasons in sorted(problems.items()) for reason in reasons]
        lines += self.documents(base, target)
        if problems:
            lines.append(self.advice(sorted(problems)[0]))
        return lines

    def run(self, keys):
        """Run the checks once and record the same result for every task finished together."""
        tasks, results = self.state("worktree"), []
        for key in keys:
            if key not in tasks["open"] and key not in tasks["done"]:
                raise ValueError(f"{key}: " + self.docs["cli"]("작업 문서에 없는 ID", "not in the task documents"))
        for key in keys:
            self.require_baseline(key)
        rows = [self.row(key, "checks", "running", results=results) for key in dict.fromkeys(keys)]
        for row in rows:
            self.save(row)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(DOCS_CANON_TASK_ID=" ".join(dict.fromkeys(keys)), DOCS_CANON_NO_BOARD="1", GIT_TERMINAL_PROMPT="0")
        passed = True
        for item in self.config["checks"]:
            print(f"[gate] {item['name']}", flush=True)
            start, code = time.monotonic(), execute(item, self.root, env)
            results.append(dict(name=item["name"], code=code, seconds=round(time.monotonic() - start, 1)))
            print(f"[gate] {item['name']} · {'PASS' if code == 0 else 'FAIL'} ({code})", flush=True)
            if code != 0:
                passed = False
                break
        self.forget()
        self.config = load_config(self.root)
        moved = self.tree("worktree") != rows[0]["tree"] or any(
            not self.baseline_ok(row["id"]) or row["baseline"] != ((self.baseline(row["id"]) or {}).get("run"))
            for row in rows)
        state = "fail" if not passed else "changed" if moved else "pass"
        for row in rows:
            row.update(state=state, time=time.time())
            self.save(row)
        if passed and moved:
            print(f"[gate] {words('changed', self.english)}")
        return 0 if state == "pass" else 1

    def secrets(self):
        found, name, line = [], "", 0
        diff = self.git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--no-renames",
                        "--src-prefix=a/", "--dst-prefix=b/")
        for text in diff.splitlines():
            if text.startswith("+++ "):
                name = text[6:] if text.startswith("+++ b/") else ""
            elif match := HUNK.match(text):
                line = int(match[1])
            elif text.startswith("+"):
                if ALLOW_SECRET not in text:
                    # Report only the place and the kind, never the value.
                    found += [f"{name}:{line} · {words('secret', self.english)} ({kind})"
                              for kind, pattern in SECRETS.items() if re.search(pattern, text)]
                line += 1
        return found

    def pre_commit(self):
        return self.secrets() + self.report(self.commit("HEAD"), "index")

    def pre_push(self, updates):
        lines = []
        for update in updates:
            fields = update.split()
            if len(fields) != 4 or not fields[1].strip("0"):
                continue
            tip = self.commit(fields[1])
            if not tip or self.git("cat-file", "-e", f"{tip}:./{CONFIG}", check=False) is None:
                continue
            base = self.commit(fields[3]) if fields[3].strip("0") else ""
            if not base:
                base = next(iter(self.shared(tip)), "")
            problems = {k: v for k, v in self.closing(base, tip).items() if v}
            lines += [f"{key}: {reason}" for key, reasons in sorted(problems.items()) for reason in reasons]
            state, _ = self.result(None, "checks", {self.tree(tip)})
            if tip != base and state != "PASS":
                lines.append(f"{tip[:12]}: {words('tip', self.english)} ({state})")
                lines.append(self.advice(next(iter(sorted(problems)), "<ID>")))
        return lines


def execute(item, root, env):
    command = [sys.executable if item["command"][0] == "python" else item["command"][0], *item["command"][1:]]
    command[0] = shutil.which(command[0]) or command[0]
    try:
        process = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                   start_new_session=os.name != "nt")
    except OSError as exc:
        print(exc, file=sys.stderr)
        return "missing"
    try:
        return process.wait(item["minutes"] * 60)
    except BaseException as exc:
        # Stop the whole build, not only its launcher.
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()
        if isinstance(exc, subprocess.TimeoutExpired):
            return "timeout"
        raise


def shell(part):
    return f'"{part}"' if re.search(r"[\s()&]", part) else part


def checker_command(docs, *args):
    return [Path(sys.executable).as_posix(), "-I", "-B", "-S", "-X", "utf8",
            Path(docs["__file__"]).resolve().as_posix(), *args]


# Only commands that discard work, rewrite shared history or skip these checks.
def segments(command):
    """Simple commands without quoted text and here-document bodies."""
    # A continuation has a space before the backslash. In "cd D:\repo\" it is part of the path.
    command = re.sub(r"(?:(?<=\s)\\|`)\r?\n", " ", command)
    command = re.sub(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(?:.*?\n)??[ \t]*\2[ \t]*(?=\n|$)", r"\3", command, flags=re.S)
    command = re.sub(r"@(['\"])\r?\n.*?\n\1@", "text", command, flags=re.S)
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace, lexer.commenters, lexer.whitespace_split = " \t\r", "", True
    if re.search(r"[A-Za-z]:\\|\\\s*[;&|\n]", command):
        # In a Windows path the backslash is a separator and must not hide the next command.
        lexer.escape = ""
    try:
        words_ = list(lexer)
    except ValueError:
        return [part.split() for part in re.split(r"[;|&()\n]+", command)]
    found = [[]]
    for word in words_:
        if word and not word.strip("();<>|&\n"):
            found.append([])
        else:
            found[-1].append(word)
    return found


def risky(command):
    for parts in segments(command):
        while parts and (re.fullmatch(r"\w+=.*", parts[0]) or parts[0] in
                         ("sudo", "env", "command", "exec", "time", "if", "then", "else", "elif", "while", "until", "do", "!", "{")):
            parts.pop(0)
        if not parts or re.split(r"[\\/]", parts[0])[-1].lower() not in ("git", "git.exe"):
            continue
        parts.pop(0)
        while parts and parts[0].startswith("-"):
            option = parts.pop(0)
            if option in ("-C", "-c", "--git-dir", "--work-tree") and parts:
                if option == "-c" and parts[0].lower().startswith("core.hookspath"):
                    return "git -c core.hooksPath"
                parts.pop(0)
        if not parts:
            continue
        verb, rest = parts[0], parts[1:]
        # Letters after an option that takes a value belong to the value, as in "-nm text" or "-uno".
        short = "".join(re.split("[mFCcuSt]" if verb == "commit" else "o", p[1:])[0] for p in rest if re.fullmatch(r"-[A-Za-z]+", p))
        flag = lambda *names: any(p.split("=")[0] in names for p in rest)
        if verb in ("commit", "push", "merge") and (flag("--no-verify") or verb == "commit" and "n" in short):
            return f"git {verb} --no-verify"
        if verb == "push" and (flag("--force", "--force-with-lease", "--delete", "--mirror", "--prune")
                               or set("fd") & set(short) or any(p.startswith(("+", ":")) and len(p) > 1 for p in rest)):
            return "git push --force/--delete"
        if verb == "reset" and flag("--hard"):
            return "git reset --hard"
        if verb == "clean" and (flag("--force") or "f" in short):
            return "git clean --force"
        # Reading the setting is harmless.
        if (verb == "config" and any(p.lower() == "core.hookspath" for p in rest)
                and (flag("--unset", "--unset-all") or "unset" in rest or len([p for p in rest if not p.startswith("-") and p != "get"]) > 1)):
            return "git config core.hooksPath"
    return ""


def hook_event(vendor, data):
    """One neutral shape for three applications."""
    if not isinstance(data, dict):
        raise ValueError("Invalid hook event.")
    if vendor == "agy":
        call = data.get("toolCall") or {}
        folders = [data.get("cwd"), *(data.get("workspacePaths") or [])]
        # Interrupted, failed or child conversations are not a completion claim.
        final = (data.get("fullyIdle") and data.get("terminationReason") == "NO_TOOL_CALL"
                 and data.get("rootConversationId") in (None, "", data.get("conversationId")))
        return dict(kind=data.get("hookEventName"), folders=folders, again=bool(data.get("continuationActive")),
                    command=(call.get("args") or {}).get("CommandLine"), final=bool(final), session="")
    return dict(kind=data.get("hook_event_name"), folders=[data.get("cwd")], again=bool(data.get("stop_hook_active")),
                command=(data.get("tool_input") or {}).get("command"), final=not data.get("agent_id"),
                session=data.get("session_id") if vendor == "claude" else "")


def hook_root(event, docs):
    for folder in event["folders"]:
        if isinstance(folder, str) and folder and (root := find_root(folder)):
            return root
    if event["session"]:
        # A Claude session started above the repository is linked by --board ensure.
        origin = runpy.run_path(str(Path(docs["__file__"]).resolve().with_name("board_origin.py")))
        target = origin["claude_project"](event["session"])
        return find_root(target) if target else None
    return None


def hook_reply(vendor, kind, action, reason):
    if kind == "Stop":
        if action == "block":
            return {"decision": "continue" if vendor == "agy" else "block", "reason": reason}
        return {"systemMessage": reason} if reason and vendor == "claude" else {}
    if kind == "PreToolUse":
        if vendor == "agy":
            return {"decision": "ask", "reason": reason}
        # Codex accepts deny but not ask. The person can still run the command.
        return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecisionReason": reason,
                                       "permissionDecision": "ask" if vendor == "claude" else "deny"}}
    return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": reason}} if vendor != "agy" else {}


def hook(vendor, docs, stream=None):
    """Always exit 0 with JSON. An internal error never counts as a passed verification."""
    reply, event, root = {}, {}, None
    cli = docs["cli"]
    try:
        raw = (stream or sys.stdin.buffer).read(4 * 1024 * 1024)
        event = hook_event(vendor, json.loads(raw.decode("utf-8-sig")))
        kind, root = event["kind"], hook_root(event, docs)
        if root and kind == "PreToolUse" and isinstance(event["command"], str):
            if risk := risky(event["command"]):
                reply = hook_reply(vendor, kind, "ask", cli(
                    f"{risk} — 작업이나 공유 이력을 지우거나 검사를 건너뛸 수 있습니다. 사용자가 이 명령을 직접 승인해야 합니다.",
                    f"{risk} — This can discard work, rewrite shared history or skip checks. The user must approve it."))
        elif root and kind == "SessionStart":
            gate = Gate(root, docs)
            tasks = [f"{c['id']} ({c['status']}, {c['owner'] or '-'})" for c in gate.state("worktree")["open"].values()
                     if c["group"] in ("active", "review")]
            names = ", ".join(docs["rel"](p, root) for p in gate.paths.values() if p.is_file())
            reply = hook_reply(vendor, kind, "", f"docs-canon gate: {root.as_posix()} · {names} · open: {', '.join(tasks[:10]) or '-'}")
        elif root and kind == "Stop" and event["final"]:
            gate = Gate(root, docs)
            if lines := gate.report(gate.base(), "worktree"):
                # One continuation per turn. After that the Git hooks still hold the change.
                reply = hook_reply(vendor, kind, "allow" if event["again"] else "block",
                                   cli("완료 게이트 미통과\n", "Completion gate not passed\n") + "\n".join(lines[:12]))
    except Exception as exc:  # A crash must not look like a pass in any of the three applications.
        # Projects without a gate are never held, even if the application sends an odd event.
        if root and event.get("kind") == "Stop" and event.get("final") and not event.get("again"):
            reply = hook_reply(vendor, "Stop", "block", cli("완료 게이트를 확인하지 못했습니다. ",
                                                            "Could not check the completion gate. ") + str(exc)[:300])
    print(json.dumps(reply))
    return 0


def hook_setup(kind, docs):
    """Print a configuration for review. Nothing is installed or enabled here."""
    if kind == "git":
        base = " ".join(shell(p) for p in checker_command(docs))
        return "\n".join(f"# .git/hooks/{name}\n#!/bin/sh\nexec {base} \"$(git rev-parse --show-toplevel)\" --gate {name}\n"
                         for name in ("pre-commit", "pre-push"))
    command = " ".join(shell(p) for p in checker_command(docs, "--gate-hook", kind))
    handler = {"type": "command", "command": command, "timeout": 90}
    tool = {"matcher": {"claude": "Bash|PowerShell", "codex": "Bash", "agy": "run_command"}[kind], "hooks": [handler]}
    if kind == "agy":
        return json.dumps({"docs-canon-gate": {"PreToolUse": [tool], "Stop": [handler]}}, indent=2)
    return json.dumps({"hooks": {"SessionStart": [{"hooks": [handler]}], "PreToolUse": [tool],
                                 "Stop": [{"hooks": [handler]}]}}, indent=2)


_board = {}


def board_verdicts(root, docs, paths, cards, git_state, english):
    """PASS, FAIL or UNVERIFIED for work in progress. An unreadable gate is never a pass."""
    live = [c for c in cards if c["group"] in ("active", "review")]
    if not live:
        return
    try:
        gate = Gate(root, docs, paths)
        rows = gate.records()
        known = {r.get("id") for r in rows}
        if len(_board) > 500:
            for old in list(_board):
                _board.pop(old, None)
        # A dirty worktree is hashed at most every 30 seconds while the board polls.
        stamp = (str(root), git_state, int(time.time() / 30) if git_state[2] else 0, len(rows), rows[-1:] and rows[-1]["run"],
                 rows[-1:] and rows[-1]["state"], (root / CONFIG).stat().st_mtime_ns)
        for card in live:
            state, reasons = "UNVERIFIED", [words("none", english)]
            if card["id"] in known:
                # Board requests run in parallel. Each one keeps its own value under its own stamp.
                key = stamp, card["id"], tuple(gate.contract(card)["criteria"]), english
                value = _board.get(key) or gate.current(card["id"], english)
                _board[key] = value
                state, reasons = value
            card["verdict"] = " · ".join([state, *reasons])
    except (ValueError, OSError) as exc:
        for card in live:
            card["verdict"] = "UNVERIFIED · " + str(exc)[:200]


def main(root, argv, docs):
    ap = argparse.ArgumentParser(prog="check_docs.py <root> --gate")
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("run", help="Run the required checks once for the given tasks").add_argument("id", nargs="+")
    sub.add_parser("check", help="Check every task this change finishes, or one task").add_argument("id", nargs="?")
    sub.add_parser("baseline", help="Record the agreed acceptance baseline for an open direct task").add_argument("id")
    change = sub.add_parser("rebaseline", help="Record a user-approved acceptance change and invalidate old results")
    change.add_argument("id")
    change.add_argument("--reason", required=True)
    change.add_argument("--approval", required=True)
    note = sub.add_parser("record", help="Record a UI check, an independent review or the wiki decision")
    note.add_argument("id")
    note.add_argument("kind", choices=("ui", "review", "wiki"))
    note.add_argument("--result", choices=("pass", "fail"), required=True)
    note.add_argument("--baseline", help="Exact current baseline token for a baselined task")
    note.add_argument("--by", required=True)
    note.add_argument("--evidence", required=True)
    sub.add_parser("hooks", help="Print a hook configuration without enabling it").add_argument("app", choices=(*VENDORS, "git"))
    sub.add_parser("pre-commit")
    sub.add_parser("pre-push").add_argument("remote", nargs="*")
    a = ap.parse_args(argv)
    if a.action == "hooks":
        print(hook_setup(a.app, docs))
        return 0
    root = Path(root).resolve()
    if a.action.startswith("pre-") and not (root / CONFIG).is_file():
        return 0
    try:
        gate = Gate(root, docs)
        if a.action == "run":
            return gate.run([key.upper() for key in a.id])
        if a.action in ("baseline", "rebaseline"):
            reason, approval = getattr(a,"reason",None), getattr(a,"approval",None)
            if a.action == "rebaseline" and not all(v.strip() and len(v)<=1000 for v in (reason,approval)):
                raise ValueError("Reason and user approval evidence are required (max 1000 characters)")
            row = gate.pin_baseline(a.id.upper(), reason, approval)
            print("baseline: " + row["run"])
            return 0
        if a.action == "record":
            key = a.id.upper()
            tasks = gate.state("worktree")
            if key not in tasks["open"] and key not in tasks["done"]:
                raise ValueError(f"{key}: not in the task documents")
            gate.require_baseline(key)
            current = gate.baseline(key)
            if current and a.baseline != current["run"] or not current and a.baseline:
                raise ValueError(f"{key}: --baseline must match the current recorded baseline")
            if not a.by.strip() or not a.evidence.strip():
                raise ValueError("--by and --evidence cannot be empty")
            if a.kind == "wiki" and a.result == "pass":
                module = docs["wiki_module"]()
                module["decision"](a.evidence, module["load"](root, gate.paths, docs), docs["cli"])
            row = gate.row(key, a.kind, a.result, by=a.by[:200], evidence=a.evidence[:1000])
            if row["baseline"] != a.baseline:
                raise ValueError("Baseline changed during review recording.")
            gate.save(row)
            return 0
        if a.action == "check" and a.id:
            state, reasons = gate.current(a.id.upper(), gate.english)
            print(" · ".join([a.id.upper(), state, *reasons]))
            return int(state != "PASS")
        lines = (gate.pre_commit() if a.action == "pre-commit" else
                 gate.pre_push(sys.stdin.read().splitlines()) if a.action == "pre-push" else
                 gate.report(gate.base(), "worktree"))
    except (ValueError, OSError) as exc:
        lines = [str(exc)]
    for line in lines:
        print(line, file=sys.stderr if a.action.startswith("pre-") else sys.stdout)
    if a.action == "check" and not lines:
        print("PASS")
    return int(bool(lines))
