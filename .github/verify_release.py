"""Exercise the release ZIP from HEAD with a disposable profile and local project."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.request import ProxyHandler, build_opener
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TREE = "HEAD:skills/docs-canon"
PYTHON = [sys.executable, "-I", "-B", "-S", "-X", "utf8"]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def isolated_env(home, temp):
    # Keep the runner's tools, without inheriting provider settings or Git overrides.
    keep = ("PATH", "LD_LIBRARY_PATH", "LANG", "LC_ALL", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), TMPDIR=str(temp), TMP=str(temp),
               TEMP=str(temp), CI="true", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    if os.name == "nt":
        # The Windows release lane must exercise all four Git formats without skips.
        env["DOCS_CANON_REQUIRE_GIT_FORMATS"] = "1"
        env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):],
                   APPDATA=str(home / "AppData/Roaming"), LOCALAPPDATA=str(home / "AppData/Local"),
                   POWERSHELL_TELEMETRY_OPTOUT="1")
    return env


def extract_release(work, env):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, env=env, timeout=30)

    archive = work / "docs-canon.zip"
    git("archive", "--format=zip", "--prefix=docs-canon/", "-o", archive, TREE)
    names = git("ls-tree", "-rz", "--name-only", TREE).decode("utf8").split("\0")[:-1]
    with ZipFile(archive) as bundle:
        files = [item.filename for item in bundle.infolist() if not item.is_dir()]
        expected = ["docs-canon/" + name for name in names]
        require(names and sorted(files) == sorted(expected), "Release ZIP file list differs from Git")
        for name in names:
            blob = git("cat-file", "blob", f"{TREE}/{name}")
            require(bundle.read("docs-canon/" + name) == blob, f"ZIP differs from Git: {name}")
        bundle.extractall(work)
    print(f"Verified {len(names)} release files against {TREE}", flush=True)
    return work / "docs-canon"


def run(env, cwd, *args):
    print("+", *args, flush=True)
    result = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, encoding="utf8", timeout=300)
    print(result.stdout, end="", flush=True)
    result.check_returncode()
    return result.stdout


def install(source, home, env):
    target = home / ".claude/skills/docs-canon"
    adapter = home / ".agents/skills/docs-canon"
    if os.name == "nt":
        # A redirected console otherwise uses the system code page, such as CP949.
        command = ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
                   "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
                   "& ./install-global.ps1 -ProfileRoot $env:USERPROFILE -EnableGlobalRules"]
    else:
        command = ["bash", "install-global.sh", "--with-rules"]

    def snapshot():
        # Both installers run the full doctor, including adapter smoke tests.
        output = run(env, source, *command)
        require("[docs-canon:ready]" in output, "Installed doctor did not complete")
        if os.name == "nt":
            pointer = (adapter / "SKILL.md").read_text(encoding="utf-8-sig")
            require(str(target / "SKILL.md") in pointer, "Wrong Windows adapter target")
        else:
            require(adapter.is_symlink() and adapter.samefile(target), "Wrong shared skill link")
        rules = [home / name for name in (".claude/CLAUDE.md", ".codex/AGENTS.md", ".gemini/GEMINI.md")]
        for path in rules:
            text = path.read_text(encoding="utf-8-sig")
            start, end = ("<!-- docs-canon:global:" + marker + " -->" for marker in ("start", "end"))
            require(text.count(start) == text.count(end) == 1 and text.index(start) < text.index(end),
                    f"Missing or duplicate instructions in {path}")
        require(not (home / ".docs-canon-backups").exists() and not any(home.rglob("*.backup-*")),
                "Unchanged install made backups")
        paths = rules + [adapter, adapter / "scripts/check_docs.py", adapter / "SKILL.md"]
        for path in source.rglob("*"):
            if path.is_file():
                installed = target / path.relative_to(source)
                require(installed.read_bytes() == path.read_bytes(), f"Installed file differs: {installed}")
                paths.append(installed)
        return {path: path.lstat().st_mtime_ns for path in paths}

    if os.name != "nt":
        # Shared dotfiles stay linked, including a target that does not exist yet.
        shared = home / "dotfiles/AGENTS.md"
        shared.parent.mkdir()
        (home / ".codex").mkdir()
        (home / ".codex/AGENTS.md").symlink_to(shared)
    first = snapshot()
    if os.name != "nt":
        require((home / ".codex/AGENTS.md").is_symlink() and shared.is_file(), "Global rules link replaced")
    cache = target / "scripts/__pycache__"
    cache.mkdir(exist_ok=True)
    (cache / "example.cpython-313.pyc").write_bytes(b"cache")
    require(snapshot() == first, "Repeat installation rewrote unchanged files")
    return target, adapter


def check_board(check, todo=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    client = build_opener(ProxyHandler({}))

    def board(action):
        return check("--board", action, "--port", str(port), "--no-open")

    def health():
        with client.open(url + "board-health", timeout=5) as response:
            state = json.load(response)
        require(state["tab"] is False and state["chatNonce"], "Expected a headless board")
        return state

    try:
        require(url in board("ensure"), "Board did not start on the requested port")
        first = health()
        require(url in board("ensure") and health() == first, "Board server was not reused")
        require(url in board("status"), "Running board missing from status")
        args=("--port",str(port),"-run","--custom","Check project documentation")
        plan=json.loads(check(*args))
        require(not plan["vendors"] and not plan["options"]["agents"], "Unrequested provider")
        result=json.loads(check(*args,"--approve",plan["key"]))
        require(result["state"]=="complete" and result["calls"]==0, "Local queue failed")
        require("Stopped" in board("stop"), "Could not stop completed board")
        require(url in board("ensure"), "Could not restart board")
        status=json.loads(check("--port",str(port),"-status"))
        require(status["id"]==result["id"] and status["state"]=="complete", "Journal not restored")
        if todo:
            held=todo.with_suffix(".held")
            todo.rename(held)
            try:
                status=json.loads(check("--port",str(port),"-status"))
                require(status["id"]==result["id"], "Queue controls required readable task documents")
            finally:
                held.rename(todo)
    finally:
        stopped = board("stop")
    require("Stopped" in stopped and "Not running" in board("status"), "Board did not stop")


def main():
    # Doctor creates stand-alone repositories, so keep its temp directory outside the checkout.
    with tempfile.TemporaryDirectory(prefix="dc-") as folder:
        work = Path(folder).resolve()
        home, temp, project = work / "home", work / "tmp", work / "project"
        for path in (home, temp, project):
            path.mkdir()
        env = isolated_env(home, temp)
        source = extract_release(work, env)
        target, adapter = install(source, home, env)
        run(env, work, *PYTHON, target / "scripts/check_docs.py", ROOT, "--strict-warnings")

        def check(*args):
            return run(env, project, *PYTHON, adapter / "scripts/check_docs.py", project, *args)

        (project / "README.md").write_text("# Example\n- [ ] CI-1 Check search\n", encoding="utf8")
        docs = project / "docs"
        docs.mkdir()
        (docs / "kanban.json").write_text('{"source":"ko","languages":["ko","en"]}', encoding="utf8")
        check("--init")
        for name in ("TODO.md", "STATUS.md", "README.md"):
            require((docs / name).is_file(), f"Initialization missed {name}")
        check("--kanban", "--strict-warnings")
        check("--translations", "--strict-warnings")
        for lang, title in (("ko", "작업 칸반"), ("en", "Task board")):
            check("--board", "check", "--lang", lang, "--strict-warnings")
            markdown = check("--board", "markdown", "--lang", lang)
            require(markdown.startswith("# " + title) and "[CI-1]" in markdown,
                    f"Missing {lang} board heading or task")
        check_board(check,docs/"TODO.md")
        print("Release verification passed.")


if __name__ == "__main__":
    main()
