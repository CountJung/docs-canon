"""Optional local Claude Code statusLine adapter. Never contact a provider."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

FILE = "claude-usage.json"
PERIODS = (("five_hour", 300), ("seven_day", 10080))


def windows(raw):
    """Project only documented fields, both on capture and on subsequent reads."""
    result = {}
    for name, _ in PERIODS:
        value = raw.get(name)
        if not isinstance(value, dict):
            continue
        used = value.get("used_percentage")
        if type(used) not in (int, float) or not 0 <= used <= 100:
            continue
        reset = value.get("resets_at")
        if "resets_at" in value and (type(reset) is not int or not 0 < reset < 10**11):
            continue
        result[name] = {"used_percentage": used}
        if reset:
            result[name]["resets_at"] = reset
    return result


def read_snapshot(directory):
    path = directory / FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2048:
            return None
        with path.open("rb") as stream:
            data = json.loads(stream.read(2049))
        at = data["at"]
        if type(at) is int and 0 < at <= int(time.time()*1000):
            limits = windows(data["rate_limits"])
            if limits:
                return {"at": at, "rate_limits": limits}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return None


def capture(raw, directory):
    limits = windows(json.loads(raw).get("rate_limits") or {})
    if not limits:
        return
    at = int(time.time()*1000)
    previous = read_snapshot(directory)
    if previous and previous["rate_limits"] == limits and at - previous["at"] < 30000:
        return
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # No transcript, identity, model, path, cost, or raw statusLine input on disk.
    fd, name = tempfile.mkstemp(dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"at": at, "rate_limits": limits}, stream, allow_nan=False)
        os.replace(name, directory / FILE)
    finally:
        Path(name).unlink(missing_ok=True)


def forward(raw, original):
    # Only the administrator-configured absolute path becomes a command. Input stays on stdin.
    path = Path(original)
    if not path.is_absolute() or not path.is_file():
        return 1
    args = [str(path)]
    if os.name == "nt" and path.suffix.lower() in (".bat", ".cmd"):
        if any(c in str(path) for c in '%"\r\n'):
            return 1
        # /s removes the outer pair of quotes, retaining the quoted executable path.
        shell = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
        args = f'"{shell}" /d /v:off /s /c ""{path}""'
    return subprocess.run(args, input=raw, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


def main():
    raw = sys.stdin.buffer.read()
    try:
        profile = os.getenv("CLAUDE_CONFIG_DIR")
        if (not profile or Path(profile) == Path.home() / ".claude") and len(raw) <= 1048576:
            capture(raw, Path.home() / ".docs-canon" / "chat")
    except Exception:
        # Malformed or absent quota and local storage failures cannot suppress the original line.
        pass
    return forward(raw, sys.argv[1])


if __name__ == "__main__":
    sys.exit(main())
