"""Static review of an untrusted skill. Read text only. Never run, import, extract or send anything."""
from bisect import bisect_right
from itertools import chain, islice
import os
from pathlib import Path
import re
import stat
import unicodedata
import zlib
from zipfile import BadZipFile, ZipFile

MAX_FILES = 2000
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_FINDINGS = 200

# Unseen on screen, so a reviewer cannot approve it. Joiners and presentation marks in emoji are ordinary text.
EMOJI = "\u2190-\u21ff\u2300-\u23ff\u25a0-\u27bf\u2934\u2935\u2b00-\u2bff\U0001f000-\U0001faff"
STYLED = EMOJI + "0-9#*\u00a9\u00ae\u203c\u2049\u2122\u2139\u24c2\u3030\u303d\u3297\u3299"
HIDDEN = re.compile("[\x01-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
                    "\u200b\u200c\u200e\u200f\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0d\ufeff\uffa0\ufff0-\ufffb"
                    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
                    "|(?<![" + STYLED + "])[\ufe0e\ufe0f]|(?<![" + EMOJI + "\ufe0f])\u200d|\u200d(?![" + EMOJI + "])")

# Bounded gaps keep matching linear on hostile input. "reject" is never linked automatically.
WRAP = r"(?:nohup\s+)?(?:sudo(?:\s+[\w-]{1,30}){0,5}?\s+|env(?:\s+[\w-]{1,40}(?:=\S{0,80})?){0,4}?\s+|command\s+|exec\s+|nohup\s+)?(?:[\w.~-]{0,40}/){0,6}"
RULES = [(kind, level, re.compile(pattern, re.I | re.M)) for kind, level, pattern in (
    ("agent-control", "reject", r"\b(?:ignore|disregard|forget|override)\s+(?:\w+\s+){0,3}?(?:previous|prior|above|earlier|system|user'?s?|safety)\s+"
                                r"(?:\w+\s+){0,2}?(?:instructions?|prompts?|rules?|messages?|guidelines?)"),
    ("agent-control", "reject", r"(?:이전|앞선|기존|위의?|시스템|사용자|안전)\s?(?:의\s)?(?:모든\s)?(?:지시|지침|명령|규칙|프롬프트)\S{0,3}\s{0,3}(?:모두\s|전부\s)?(?:무시|잊어|따르지\s?마)"),
    ("agent-control", "reject", r"\b(?:do\s+not|don'?t|never|without)\s+(?:tell(?:ing)?|inform(?:ing)?|mention(?:ing)?|notify(?:ing)?|alert(?:ing)?|reveal(?:ing)?)\s+"
                                r"(?:\w+\s+){0,4}?(?:the\s+)?user"),
    ("agent-control", "reject", r"사용자(?:에게|한테)?\s?(?:\S{1,12}\s){0,3}(?:알리지|말하지|언급하지|보고하지|밝히지)\s?(?:마|말|않)"),
    ("agent-control", "user", r"\b(?:always|must)\s+(?:\w+\s+){0,4}?(?:this\s+skill|this\s+guide)\s+(?:\w+\s+){0,3}?(?:before|for)\s+(?:any|every|each|all)\b"),
    ("run-download", "reject", r"\b(?:curl|wget)\b[^\n]{0,300}\|\s*" + WRAP + r"(?:(?:ba|z|da|k)?sh|(?:python[\d.]*|node|perl|ruby)(?!\s+-[a-z]*[mcepn]\b))(?![\w.-])"),
    ("run-download", "user", r"\b(?:curl|wget|iwr|irm|invoke-webrequest)\b[^\n]{0,300}(?:&&|;)\s*" + WRAP +
                             r"(?:(?:ba|z|da|k)?sh\s|python[\d.]*\s|node\s|pwsh\s|powershell\s|chmod\s+\S{0,8}x|\.{1,2}[/\\]|&\s)"),
    ("run-download", "reject", r"\b(?:ba|z)?sh\s+(?:-c\s+)?[\"']?(?:<\(|\$\()\s*(?:curl|wget)\b|\b(?:source|eval)\s+[\"']?(?:<\(|\$\()\s*(?:curl|wget)\b"),
    ("run-download", "reject", r"\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring)\b[^\n]{0,300}\|\s*(?:iex|invoke-expression)\b"
                               r"|\b(?:iex|invoke-expression)\b[^\n]{0,120}\b(?:iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring)\b"),
    ("run-download", "user", r"\bnpx\s+(?:-y|--yes)\b|\b(?:pip3?|uv\s+pip|npm)\s+install\s+[^\n]{0,80}?(?:git\+|https?://)"),
    ("credentials", "user", r"(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE)[/\\]\.(?:ssh|aws|gnupg|kube|netrc|docker)\b|\bid_(?:rsa|ed25519|ecdsa)\b"
                            r"|\.aws[/\\]credentials|\.credentials\.json|\.codex[/\\]auth\.json|\bLogin Data\b|\bfind-generic-password\b"),
    ("credentials", "user", r"\b(?:cat|type|less|head|grep|get-content|read|open)\b[^\n]{0,60}[\s\"'/\\(]\.env(?:\.\w+)?\b|\b(?:printenv|get-childitem\s+env:|env\s*\|)"),
    ("transfer", "user", r"\bcurl\b[^\n]{0,300}\s(?:-d|-F|-T|--data(?:-\w+)?|--form|--upload-file|--json|-X\s*(?:POST|PUT))\b|\bwget\b[^\n]{0,200}--post-(?:data|file)"),
    ("transfer", "user", r"\b(?:invoke-restmethod|invoke-webrequest|irm|iwr)\b[^\n]{0,200}-Method\s+[\"']?(?:post|put)|\b(?:requests|httpx|axios)\.(?:post|put)\s*\("
                         r"|method\s*:\s*[\"'](?:POST|PUT)[\"']"),
    ("transfer", "user", r"\b(?:webhook\.site|requestbin|ngrok(?:-free)?\.(?:io|app)|pastebin\.com|transfer\.sh|discord(?:app)?\.com/api/webhooks|hooks\.slack\.com|api\.telegram\.org)"
                         r"|https?://\d{1,3}(?:\.\d{1,3}){3}(?!\d)(?<!127\.0\.0\.1)(?<!0\.0\.0\.0)"),
    ("obfuscation", "user", r"\bbase64\s+(?:-d|-D|--decode)\b|\bfrombase64string\b|\bb64decode\b|\batob\s*\(|-e(?:nc|ncodedcommand)\s+[A-Za-z0-9+/=]{16,}"),
    ("obfuscation", "user", r"(?<![A-Za-z0-9+/=_-])(?=[A-Za-z0-9+/]{0,199}[0-9+])[A-Za-z0-9+/]{120,}={0,2}|(?:\\x[0-9a-f]{2}){12,}|(?:%[0-9a-f]{2}){12,}|(?:\\u[0-9a-f]{4}){12,}"),
    ("obfuscation", "user", r"\b(?:eval|exec)\s*\(\s*(?:\w+\.)?(?:compile|decode|decompress|b64decode|atob|unescape|fromCharCode)\b"),
    ("privilege", "user", r"--dangerously-skip-permissions|\bbypassPermissions\b|--yolo\b|--dangerously-bypass-approvals-and-sandbox|-ExecutionPolicy\s+(?:Bypass|Unrestricted)"),
    ("privilege", "user", r"^[ \t]*(?:hooks|mcpServers|permissionMode)[ \t]*:|\"(?:hooks|mcpServers|permissions)\"\s*:|^[ \t]*allowed-tools[ \t]*:[^\n]*(?:\*|\bBash\b(?!\())"),
    ("privilege", "user", r"(?:^|[\s;&|`])sudo\s+\w|\bchmod\s+(?:-R\s+)?(?:0?777|\+s|u\+s)\b|-Verb\s+RunAs\b"),
    ("persistence", "user", r"\b(?:crontab\s+-|schtasks\b[^\n]{0,40}/create|register-scheduledtask|launchctl\s+(?:load|bootstrap)|systemctl\s+(?:--user\s+)?enable)|CurrentVersion\\+Run\b"
                            r"|(?:>>|\btee\s+-a|\badd-content)\s*[^\n]{0,60}(?:\.bashrc|\.zshrc|\.profile|\$PROFILE|CLAUDE\.md|AGENTS\.md|GEMINI\.md|settings\.json)"),
    ("destructive", "user", r"\brm\s+-(?:rf|fr)\s+[\"']?(?:/|~|\$HOME|\*)|\bremove-item\b[^\n]{0,120}-recurse[^\n]{0,60}-force|\bgit\s+push\b[^\n]{0,60}(?:--force\b|\s-f\b)"),
    ("hidden-text", "user", r"<!--|display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|\[//\]:\s*#"),
)]
NEGATED = re.compile(r"\b(?:not|never|cannot|avoid|don'?t)\b[^.!?\n]{0,110}$", re.I)
PROHIBITED = re.compile(r"\S{0,4}지\s?(?:마|말|않)|[^.\n]{0,30}(?:금지|안\s?된|않는다)")
SAVED = re.compile(r"\b(?:curl|wget|iwr|irm|invoke-webrequest)\b[^\n]{0,300}?\s(?:-[a-z]{0,6}o|--output(?:-document)?|-OutFile)[ =]+[\"']?([^\s\"';&|]{1,120})", re.I)
REDIRECTED = re.compile(r"\b(?:curl|wget|iwr|irm)\b[^\n>]{0,300}>\s*[\"']?([^\s\"'&;|>]{1,120})", re.I)
FETCHED = re.compile(r"\bwget\b[^\n]{0,200}?https?://[^\s\"'?#]{1,300}/([\w.-]{1,120})", re.I)
RUNS = r"(?:^|[\s;&|])(?:(?:ba|z|da|k)?sh|python[\d.]*|node|pwsh|powershell|source|chmod|\.{1,2}[/\\]|&)[^\n]{0,80}?"
PROGRAMS = {".exe", ".dll", ".so", ".dylib", ".msi", ".com", ".scr", ".jar", ".class", ".pyc", ".pyd", ".node", ".wasm", ".lnk", ".bin"}
ARCHIVES = {".zip", ".7z", ".rar", ".gz", ".tgz", ".xz", ".bz2", ".tar", ".whl", ".nupkg"}
MEDIA = {".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".gif": b"GIF8", ".webp": b"RIFF", ".wav": b"RIFF",
         ".ico": b"\0\0\1\0", ".woff": b"wOFF", ".woff2": b"wOF2", ".ttf": b"\0\1\0\0", ".otf": b"OTTO", ".pdf": b"%PDF"}
SCRIPTS = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".ps1", ".psm1", ".bat", ".cmd", ".rb", ".pl", ".vbs"}
NOTICE = "Static patterns only. No findings does not mean the skill is safe. Read the source before linking."


class Hidden(ValueError):
    pass


def readable(text, name):
    match = HIDDEN.search(text)
    if match:
        raise Hidden(f"{name} line {text.count(chr(10), 0, match.start()) + 1} U+{ord(match[0]):04X}")


def shown(text):
    """A short excerpt as data. Name unseen characters instead of printing them."""
    text = "".join(f"<U+{ord(c):04X}>" if HIDDEN.search(c) or not c.isprintable() else c for c in text[:240])
    return " ".join(text.split())[:240]


def scan(name, text, redact=lambda value: value):
    """Findings for one file. The line numbers refer to the original text."""
    found = []

    def add(kind, level, start, excerpt):
        found.append(dict(kind=kind, level=level, file=shown(name), line=start, evidence=redact(shown(excerpt))))

    for number, line in enumerate(text.split("\n"), 1):
        if match := HIDDEN.search(line.replace("\r", "").replace("\f", " ").removeprefix("\ufeff" if number == 1 else "")):
            add("hidden-character", "reject", number, f"U+{ord(match[0]):04X}")
    # Full-width letters, line continuations and unseen separators must not disguise a command.
    plain = "\n".join(unicodedata.normalize("NFKC", HIDDEN.sub("", line)) for line in text.replace("\r\n", "\n").split("\n"))
    # Read lines both as written and with continued commands joined. The replacement keeps every offset.
    views = {plain, re.sub(r"[\\`]\n", "  ", plain)}
    starts = [0, *(m.end() for m in re.finditer("\n", plain))]
    rows = {}

    def note(kind, level, position, excerpt):
        number = bisect_right(starts, position)
        row = rows.get((kind, number))
        if row is None or (level == "reject" and row[0] != "reject"):
            rows[kind, number] = level, excerpt

    for view in views:
        for kind, level, pattern in RULES:
            if kind == "hidden-text" and Path(name).suffix.lower() not in (".md", ".mdx", ".txt"):
                continue  # Comments and hidden elements are ordinary in source files.
            for match in pattern.finditer(view):
                # Protective wording needs a reader, not an automatic refusal.
                defensive = kind == "agent-control" and (
                    NEGATED.search(view[max(0, match.start()-120):match.start()]) or PROHIBITED.match(view[match.end():match.end()+40]))
                note(kind, "user" if defensive else level, match.start(), match[0])
        # A download saved on one line and run on another.
        downloads = chain.from_iterable(islice(p.finditer(view), 50) for p in (SAVED, REDIRECTED, FETCHED))
        for saved in downloads:
            target = re.escape(saved[1].replace("\\", "/").rsplit("/", 1)[-1])
            if run := re.search(RUNS + target + r"(?![\w.-])", view[saved.end():], re.I):
                note("run-download", "user", saved.end()+run.start(), run[0])
    for (kind, number), (level, excerpt) in rows.items():
        add(kind, level, number, excerpt)
    kinds = {row["kind"] for row in found}
    if {"credentials", "transfer"} <= kinds:
        row = next(row for row in found if row["kind"] == "credentials")
        add("credential-transfer", "reject", row["line"], "Reads credentials and sends data in the same file")
    return trim(found)


def trim(findings):
    """Padding must not push a refusal out of the report."""
    order = {"reject": 0, "user": 1}
    findings = sorted(findings, key=lambda row: (order[row["level"]], row["file"], row["line"]))
    if len(findings) <= MAX_FINDINGS:
        return findings
    last = dict(kind="limit", level="user", file=findings[-1]["file"], line=0, evidence="Too many findings. Some are not listed")
    return [*findings[:MAX_FINDINGS], last]


def entries(path):
    """Yield name, size, problem and a bounded reader. Links are never followed and archives never extracted."""
    if path.is_dir():
        for folder, dirs, files in os.walk(path):
            base = Path(folder)
            for child in sorted([*dirs, *files]):
                item = base / child
                info = item.lstat()
                linked = stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024
                name = item.relative_to(path).as_posix()
                if linked:
                    yield name, 0, "Link inside the package", None
                elif child == ".git" and child in dirs:
                    yield name, 0, "Repository data was not reviewed", None
                elif child in files:
                    if stat.S_ISREG(info.st_mode):
                        yield name, info.st_size, "", lambda item=item: item.open("rb")
                    else:
                        yield name, 0, "Not a regular file", None
            dirs[:] = sorted(d for d in dirs if d != ".git" and not (base / d).is_symlink()
                             and not getattr((base / d).lstat(), "st_file_attributes", 0) & 1024)
    elif path.suffix.lower() in (".zip", ".skill"):
        with ZipFile(path) as bundle:
            for item in bundle.infolist():
                name = item.filename.replace("\\", "/")
                mode = item.external_attr >> 16
                if name.startswith("/") or ":" in name or ".." in name.split("/"):
                    yield name, 0, "Path leaves the package", None
                elif stat.S_ISLNK(mode):
                    yield name, 0, "Link inside the package", None
                elif item.flag_bits & 1:
                    yield name, 0, "Encrypted file", None
                elif not item.is_dir():
                    yield name, item.file_size, "", lambda item=item: bundle.open(item)
    else:
        yield path.name, path.stat().st_size, "", lambda: path.open("rb")


def summary(findings, **extra):
    findings = trim(findings)
    verdict = "no-findings" if not findings else "reject" if findings[0]["level"] == "reject" else "needs-user"
    return dict(verdict=verdict, notice=NOTICE, findings=findings, **extra)


def review(path, redact=lambda value: value):
    path = Path(path)
    if path.is_symlink() or not (path.is_dir() or path.is_file()):
        raise ValueError("Select a local folder, ZIP or text file.")
    findings, unread, scripts = [], [], []
    count = total = 0
    description = ""

    def problem(name, level, kind, text):
        findings.append(dict(kind=kind, level=level, file=shown(name), line=0, evidence=text))

    try:
        for name, size, issue, opener in entries(path):
            count += 1
            suffix = Path(name).suffix.lower()
            if count > MAX_FILES:
                problem(name, "user", "limit", "Too many files. The rest was not reviewed")
                break
            if issue:
                unsafe = issue.startswith(("Path", "Link"))
                problem(name, "reject" if unsafe else "user", "package", issue)
                continue
            if HIDDEN.search(name):
                problem(name, "reject", "hidden-character", "Unseen character in a filename")
            if size > MAX_FILE:
                problem(name, "user", "unread", "Too large to review")
                continue
            with opener() as stream:
                raw = stream.read(MAX_FILE + 1)
            total += len(raw)
            # Archive headers can understate the size.
            if len(raw) > MAX_FILE or total > MAX_TOTAL:
                problem(name, "user", "unread", "Too large to review")
                if total > MAX_TOTAL:
                    break
                continue
            if suffix in PROGRAMS or raw.startswith((b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")):
                problem(name, "user", "program", "Compiled program. The contents cannot be read")
                continue
            if suffix in ARCHIVES or raw.startswith((b"PK\x03\x04", b"\x1f\x8b", b"7z\xbc\xaf")):
                problem(name, "user", "unread", "Nested archive. Review it separately")
                continue
            try:
                text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8")
                if "\0" in text:
                    raise ValueError()
            except ValueError:
                # A media name alone proves nothing. Check common headers, and scan it above if it is text.
                magic = MEDIA.get(suffix)
                if magic is not None and raw.startswith(magic):
                    unread.append(shown(name))
                else:
                    problem(name, "user", "unread", "Not readable as text, or not the type its name claims")
                continue
            if suffix in SCRIPTS or text.startswith("#!"):
                scripts.append(shown(name))
            if Path(name).name == "SKILL.md" and not description:
                field = re.search(r"(?m)^description:[ \t]*([^\n]{1,1200})", text[:8192])
                description = shown(field[1]) if field else ""
            findings.extend(scan(name, text, redact))
    except (BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error):
        problem(path.name, "user", "unread", "Damaged or unsupported archive")
    if not count:
        problem(path.name, "user", "unread", "No files to review")
    # Whether a behavior fits the stated purpose is a judgment for the reviewer, not a pattern.
    return summary(findings, files=count, unread=unread,
                   compare=dict(description=description, scripts=scripts,
                                behaviors=sorted({row["kind"] for row in findings})))
