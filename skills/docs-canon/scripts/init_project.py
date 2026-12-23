"""One-time, local, create-only inventory. No project commands, models or credentials."""
from collections import Counter
from datetime import date
import os
from pathlib import Path
import re
import runpy
import subprocess
from urllib.parse import quote

MARK = "<!-- docs-canon:init-v1 -->"
NAMING = runpy.run_path(str(Path(__file__).resolve().with_name("document_names.py")))
LEDGERS = NAMING["LEDGERS"]
EXCLUDE = {"vendor", "coverage", "out", "venv", "env", "packages-cache", "artifacts", "logs", "secrets"}
EXT = {".cs", ".csproj", ".vbproj", ".fsproj", ".sln", ".slnx", ".xaml", ".razor", ".py", ".rs", ".go", ".ts", ".tsx",
       ".js", ".jsx", ".vue", ".java", ".kt", ".c", ".cpp", ".h", ".swift", ".html", ".css", ".php",
       ".rb", ".dart", ".sql", ".ps1", ".sh", ".md", ".txt", ".ipynb", ".docx", ".xlsx", ".pdf"}
MANIFESTS = {"package.json", "pyproject.toml", "cargo.toml", "go.mod", "pom.xml", "makefile"}
PRIVATE = re.compile(r"(?i)secret|credential|password|passwd|api[-_ ]?key|access[-_ ]?key|token|bearer|"
                     r"private[-_ ]?key|비밀번호|인증정보|연결문자열|authorization|connectionstring|"
                     r"(?:sk-|ghp_|AIza|github_pat_)|[A-Za-z0-9+/=_-]{26,}|://|@")
COMMENT = re.compile(r"^\s*(?://+|#|--|/\*+|\*)\s*(TODO|FIXME)\b[\s:：-]*(.+?)\s*(?:\*/)?$", re.I)
BOX = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+\[ \]\s+(.+)")
SKIP = {"CI", "SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY", "DOCS_CANON_NO_BOARD", "DOCS_CANON_NO_INIT"}


def eligible(path):
    return path.suffix.lower() in EXT or path.name.lower() in MANIFESTS


def project_marker(root):
    if (root/".git").is_dir() or any((root/p).is_file() for p in
            ("README.md","docs/README.md","TODO.md","docs/TODO.md","AGENTS.md","CLAUDE.md","GEMINI.md")):
        return True
    if (root/".git").is_file() and any((root/n).is_dir() for n in ("src","docs","tests")):
        return True
    return any((p.name.lower() in MANIFESTS or p.suffix.lower() in {".csproj",".sln",".slnx",".fsproj",".vbproj"})
               and p.is_file() and not linked(p) for p in root.iterdir())


def boundary(root):
    if root == Path.home() or root == root.parent or str(root).startswith(("//", "\\\\")):
        raise ValueError("Use a local project root.")
    for p in (root, *root.parents):
        if (p / ".git").exists():
            if p != root:
                raise ValueError("Run initialization at the repository root.")
            break


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)() or (
        os.name == "nt" and path.exists() and bool(path.lstat().st_file_attributes & 1024))


def included(root, path, skip):
    if not path.is_relative_to(root):
        return False
    rel = path.relative_to(root)
    if any(n.startswith(".") or n.lower() in skip or not n.isprintable() for n in rel.parts):
        return False
    if PRIVATE.search(rel.as_posix()) or linked(path) or not path.is_file():
        return False
    for folder in path.parents:
        if folder == root:
            break
        if linked(folder) or (folder/".git").exists():
            return False
    return path.resolve().is_relative_to(root)


def inventory(root, skip, office=False):
    # Do not read ignored, hidden or linked trees. Never invoke a repo fsmonitor.
    git = (root / ".git").exists()
    def query(*args):
        out = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
                             cwd=root, capture_output=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode:
            raise ValueError("Cannot verify the local Git inventory.")
        return {os.fsdecode(x) for x in out.stdout.split(b"\0") if x}
    files = []
    if git:
        try:
            names = query("ls-files", "-coz", "--exclude-standard")
            removed = query("ls-files", "--deleted", "-z") | query("diff", "--cached", "--name-only", "--diff-filter=D", "-z")
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Cannot verify the local Git inventory.") from exc
        if any(Path(n).name.lower() in LEDGERS or n.casefold() in {"docs/status.md", "docs/readme.md"} for n in removed):
            raise ValueError("Pending document deletion. Check the repository before initialization.")
        if len(names) > 100000:
            raise ValueError("Large project. Select the existing --todo explicitly.")
        paths = (root/n for n in sorted(names))
    else:
        def walk():
            for base, dirs, names in os.walk(root):
                folders = Path(base)
                dirs[:] = sorted(n for n in dirs if not n.startswith(".") and n.lower() not in skip
                                 and not linked(folders/n) and not (folders/n/".git").exists())
                for n in sorted(names):
                    yield folders/n
        paths = walk()
    for path in paths:
        extra=office and path.suffix.lower() in {".csv",".tsv",".pptx",".odt",".ods",".rtf",".hwp",".hwpx",".xls",".doc"}
        if not (eligible(path) or extra) or not included(root,path,skip):
            continue
        files.append(path)
        if len(files) > 30000:
            raise ValueError("Large project. Check the task document location.")
    return files


def existing(root, files):
    candidates = [p for p in files if p.name.lower() in LEDGERS and not
                  any(x.lower() in NAMING["EXCLUDED"] for x in p.relative_to(root).parts)]
    if len(candidates) > 1:
        raise ValueError("Multiple task documents. Select the canonical --todo path.")
    return candidates[0] if candidates else None


def summary(text):
    if PRIVATE.search(text) or any(x in text for x in ("=", "<", ">", "\\", "|", "`", "[", "]")):
        return ""
    return text.strip()[:96].rstrip()


def inspect(root, files, api, ko):
    def tr(a,b):
        return a if ko else b
    findings, reserved, docs = [], set(), []
    seen_ids, protected = set(), set()
    tested = False
    budget = 4*1024*1024
    scanned = 0
    for p in sorted(files, key=lambda p: (p.suffix.lower() != ".md", len(p.parts), p.as_posix())):
        rel = p.relative_to(root).as_posix()
        tested |= bool(re.search(r"(?i)(^|[./_-])(?:tests?|specs?)(?:[./_-]|$)|tests?\.cs$", rel))
        md = p.suffix.lower() == ".md"
        if md and p.is_relative_to(root/"docs") and not api["localized_file"](p):
            docs.append(p)
        if not md and (p.suffix.lower() not in EXT or p.suffix.lower() in {".docx",".pdf",".xlsx",".ipynb",".txt"}):
            continue
        if p.name.lower() in {"agents.md","claude.md","gemini.md","skill.md"} or api["localized_file"](p):
            continue
        size = p.stat().st_size
        if size > min(budget, 262144) or scanned >= 400:
            continue
        budget -= size
        scanned += 1
        with p.open("rb") as stream:
            text = stream.read(size).decode("utf-8-sig", "replace")
        if "\0" in text:
            continue
        if md:
            text = api["visible"](text)
            reserved.update(api["task_ids"](text))
        if md and (p.stem.lower() in ("status","pending","history","journal","completed","decisions") or
                   any(n.lower() in ("archive","history","samples","templates","examples") for n in p.relative_to(root).parts)):
            protected.update(api["task_ids"](text))
            continue
        if len(findings) >= 30:
            continue
        for num, line in enumerate(text.splitlines(),1):
            match = BOX.match(line) if md else COMMENT.match(line)
            if not match:
                continue
            kind = tr("미완료 항목","Open item") if md else match[1].upper()
            body = match[1] if md else match[2]
            key = api["board_id"](body) if md else ""
            if key and key in seen_ids:
                continue
            if key:
                seen_ids.add(key)
                body = re.sub(r"^[\s*_`]*"+re.escape(key)+r"[\s*_`:·-]*","",body,flags=re.I)
            title = summary(body) or tr("원문에서 내용 확인","Review at source")
            findings.append((kind, title, rel, num, key))
            if len(findings) >= 30:
                break
    return [row for row in findings if row[-1] not in protected], reserved, docs, tested, scanned


def render(root, files, api, ko):
    def tr(a,b):
        return a if ko else b
    today = date.today().isoformat()
    facts, reserved, docs, tested, scanned = inspect(root,files,api,ko)
    counts = Counter(p.suffix.lower() or p.name for p in files)
    types = ", ".join(f"{ext} ({count})" for ext,count in counts.most_common(8))
    status = [MARK, tr("# 프로젝트 상태","# Project status"), "", tr("## 현재 상태","## Current status"),
              tr(f"- {today} 초기 조사. 대상 파일 {len(files)}개, 내용 점검 {scanned}개.",
                 f"- Initial inventory on {today}. {len(files)} eligible files, {scanned} inspected."),
              "- "+types,
              tr("- 빌드·테스트·운영 상태는 미검증. 작업 후보는 원문과 대조해야 합니다.",
                 "- Build, tests and deployment unverified. Confirm candidates at source."), "",
              "[TODO](TODO.md)", ""]
    out = [MARK,tr("# 작업 후보","# Work candidates"),"", "[STATUS](STATUS.md)", "",
           tr("초기 정적 조사 결과입니다. 원문과 현재 구현을 확인한 뒤 상태를 정합니다.",
              "Initial static findings. Check the sources and current implementation before scheduling."), ""]
    entries = []
    for kind, title, path, n, source_id in facts:
        ref = quote(path, safe="/-_.")
        evidence = f"{ref} (L{n})"
        if (ko and not re.search("[가-힣]",title)) or (not ko and re.search("[가-힣]",title)):
            # Preserve a sanitized excerpt as evidence. The agent names the task after reviewing it.
            evidence += f" · {chr(96)}{title}{chr(96)}"
            title = tr(f"{path.rsplit('/',1)[-1]} {n}행 미완료 항목 확인",
                       f"Review open item in {path.rsplit('/',1)[-1]} at line {n}")
        else:
            title = " ".join(title.replace("*", "").split()) or tr("원문에서 내용 확인","Review at source")
        entries.append((f"{kind} · {title}",evidence,
                        tr("현재 구현과 원문을 대조해 남은 범위를 정한다.","Compare the source with the current implementation."),
                        tr("남은 범위와 검증 방법 또는 이미 해결된 근거를 기록한다.",
                           "Record the remaining scope and verification, or evidence of prior resolution."),source_id))
    if any(p.suffix.lower() in EXT- {".pdf",".docx",".xlsx",".md",".txt"} for p in files) and not tested:
        entries.append((tr("기존 테스트와 실행 방법 확인","Locate tests and their entry point"),
                        tr("조사한 경로에 일반적인 test·spec 이름이 없음","No conventional test or spec names in the inventory"),
                        tr("빌드 문서와 외부 시험 경로를 확인한다.","Check build documentation and external test locations."),
                        tr("재현 방법을 남기거나 검증 공백을 명시한다.","Document a repeatable check or identify the gap."),""))
    if not any(p.parent==root and p.stem.lower()=="readme" for p in files):
        entries.append((tr("프로젝트 시작 안내 위치 확인","Locate project setup instructions"),
                        tr("루트 README 미발견","No root README in inventory"),
                        tr("기존 문서의 시작 절차를 찾는다.","Locate the existing setup instructions."),
                        tr("시작 절차의 위치 또는 누락 근거를 기록한다.","Record where to start or what guidance is missing."),""))
    if entries:
        out.extend([tr("| ID | 작업 | 상태 | 담당 | 다음 행동 | 완료 기준 | 근거 | 갱신일 |",
                       "| ID | Task | Status | Owner | Next | Acceptance | Evidence | Updated |"),
                    "|---|---|---|---|---|---|---|---|"])
    else:
        out.append(tr("열린 작업 없음. 조사 범위에서 후보를 찾지 못했습니다.","No open tasks found in the scanned scope."))
    detail = []
    i = 0
    for title, ref, nxt, accept, key in entries:
        if not key:
            i += 1
            while f"INIT-{i}" in reserved:
                i += 1
            key = f"INIT-{i}"
        out.append(f"| [{key}](#{key.lower()}) | {title} | {tr('예정','Backlog')} | {tr('에이전트','Agent')} | {nxt} | {accept} | {ref} | {today} |")
        detail.extend(["",f"## {key}","",tr(f"초기 근거 · {ref}",f"Initial evidence · {ref}")])
    index = [MARK,tr("# 프로젝트 문서","# Project documents"),"", "- [STATUS](STATUS.md)","- [TODO](TODO.md)"]
    index += [f"- [{quote(p.relative_to(root/'docs').as_posix())}]({quote(p.relative_to(root/'docs').as_posix())})"
              for p in docs if p.name.lower() not in {"status.md","todo.md","readme.md"} or p.parent!=root/"docs"]
    if (root/"docs/README.md").is_file():
        detail.extend(["","[README](README.md)"])
    return {"STATUS.md":"\n".join(status), "README.md":"\n".join(index)+"\n",
            "TODO.md":"\n".join(out+detail)+"\n"},len(entries)

def office_plan(kind,ko):
    """A draft workflow, without scanning business documents for tasks or personal data."""
    draft={
        "accounting":("회계 대사표와 차이 목록 작성","Prepare reconciliation and exception list"),
        "reporting":("지표와 출처를 붙여 보고서 작성","Draft report with metrics and sources"),
        "legal":("조항별 변경표와 검토 질문 작성","Draft clause comparison and review questions"),
        "medical":("기록 시계열과 미확인 목록 작성","Draft record timeline and flag discrepancies"),
        "general":("업무 양식에 맞춰 초안 작성","Prepare the requested working draft"),
    }[kind]
    def tr(a,b):
        return a if ko else b
    skill="office-"+kind
    status=tr("# 업무 상태\n\n절차만 준비했습니다. 원본 대조와 승인이 남았습니다.",
              "# Work status\n\nWorkflow prepared. Source checks and approval are pending.")
    tasks=[(tr("자료와 사용 범위 확인","Confirm inputs and scope"),
            tr("대상 기간, 원본 버전, 공유 범위와 승인자를 확인한다.","Confirm period, source version, permitted use and approver."),
            tr("대상과 권한 확인","Scope and permissions confirmed")),
           (tr(*draft),tr("허용된 작업본에 초안을 작성한다.","Draft using permitted inputs."),
            tr("출처와 예외를 표시한 초안","Draft with source references and exceptions")),
           (tr("독립 검토","Independent review"),
            tr("원문, 수치, 누락과 불확실성을 대조한다.","Cross-check facts, values, omissions and uncertainty."),
            tr("정정 내역과 미결 사항 확인","Corrections and open questions recorded")),
           (tr("담당자 승인 판단","Owner sign-off"),
            tr("검토본과 미결 사항을 확인한다. 자동 발송하지 않는다.","Review the draft and open issues. Do not send automatically."),
            tr("판단 주체와 승인 또는 반려 근거","Decision maker and evidence of acceptance or rejection"))]
    out=[MARK,tr("# 업무 절차","# Office workflow"),"","[STATUS](STATUS.md)","",
         tr("| ID | 작업 | 상태 | 담당 | 범위 칸 | 선행 ID | 다음 행동 | 완료 기준 | 근거 | 승인 조건 | 갱신일 |",
            "| ID | Task | Status | Owner | Scope | Depends on | Next | Acceptance | Evidence | Approval | Updated |"),
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i,(title,nxt,accept) in enumerate(tasks,1):
        state=tr("착수 가능","Ready") if i==1 else tr("예정","Backlog") if i<4 else tr("차단","Blocked")
        owner=tr("담당자","Owner") if i==4 else tr("검토자","Reviewer") if i==3 else tr("에이전트","Agent")
        gate=tr("사람의 판단 필요","Owner decision required") if i==4 else ""
        evidence=tr("판단 대기","Awaiting decision") if i==4 else tr("검증 전","Unverified")
        dep=f"DOC-{i-1}" if i>1 else ""
        out.append(f"| [DOC-{i}](#doc-{i}) | {title} | {state} | {owner} | {skill} | {dep} | {nxt} | {accept} | {evidence} | {gate} | {date.today().isoformat()} |")
    for i,(_,nxt,accept) in enumerate(tasks,1):
        out.extend(["",f"## DOC-{i}","",f"{skill} · {nxt} {accept}"])
    return {"TODO.md":"\n".join(out)+"\n","STATUS.md":MARK+"\n"+status+"\n\n[TODO](TODO.md)\n",
            "README.md":MARK+"\n\n[TODO](TODO.md) · [STATUS](STATUS.md)\n"},len(tasks)


def prepare(root, paths, args, api):
    explicit = args.init
    opening = args.board in ("ensure","serve")
    default = not (args.todo or args.docs_dir or args.pending or args.history)
    if not default:
        if explicit:
            raise ValueError("Initialization uses the default docs layout. Existing custom paths are read-only.")
        return
    todo = paths["todo"]
    if todo.is_file():
        if explicit:
            print("Existing TODO preserved. Reuse the current IDs and verify the project before adding findings.")
        return
    if not (explicit or opening or args.translations or args.board in ("status","stop","check","markdown")):
        return
    directory = root/"docs"
    roles = NAMING["resolve"](root, args, api)
    targets = [roles[key] for key in ("todo", "status", "index")]
    if linked(directory) or any(linked(p) for p in targets):
        raise ValueError("Linked document targets cannot be initialized.")
    if not explicit and opening and not project_marker(root):
        raise ValueError("No project marker. Use --init at the intended project root.")
    boundary(root)
    skip = {x.lower() for x in api["SKIP_DIRS"]} | EXCLUDE
    office=getattr(args,"office",None)
    files = inventory(root,skip,office)
    other = existing(root, files)
    if other:
        paths["todo"] = other
        if explicit or opening:
            print("Existing task document selected:",other.relative_to(root).as_posix())
        return
    if not explicit and (not opening or any(os.getenv(k) for k in SKIP)):
        if opening:
            raise ValueError("Automatic initialization disabled. TODO missing.")
        return
    if not any(p.name.lower() not in {"agents.md","claude.md","gemini.md","skill.md"} for p in files):
        raise ValueError("No project files found. No documents created.")
    if any(p.exists() and not p.is_file() for p in targets):
        raise ValueError("Document target is not a regular file.")
    if (root/".git").exists():
        try:
            ignored = subprocess.run(["git","--no-optional-locks","-c","core.fsmonitor=false","check-ignore",*(p.relative_to(root).as_posix() for p in targets)],
                                     cwd=root, timeout=5, capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise ValueError("Cannot check document exclusions.") from exc
        if ignored.returncode!=1:
            raise ValueError("Check ignored document paths before initialization.")
    if (directory/"kanban.json").is_file():
        config = directory/"kanban.json"
        if linked(config) or config.stat().st_size>65536:
            raise ValueError("Invalid kanban.json")
    code = api["initial_language"](root,paths)
    if office and any(p.parent in (root,directory) and p.name.lower() in
                      ("pending.md","history.md","journal.md","completed.md") for p in files):
        raise ValueError("Check existing task history before starting a new office workflow.")
    output,count=office_plan(office,code.startswith("ko")) if office else render(root,files,api,code.startswith("ko"))
    # Templates reference standard roles. Preserve names and case already present on disk.
    for role in ("todo", "status", "index"):
        canonical = NAMING["NAMES"][role][0]
        actual = roles[role].name
        if actual != canonical:
            output[actual] = output.pop(canonical)
            output = {k:v.replace("]("+canonical+")", "]("+actual+")") for k,v in output.items()}
    missing = [name for name in output if not (directory/name).exists()]
    if args.dry_run:
        print("Preview",", ".join(missing),count,"candidates")
        print(output[todo.name])
        return
    directory.mkdir(exist_ok=True)
    if linked(directory) or directory.resolve().parent != root:
        raise ValueError("Unsafe document directory.")
    lock = directory/".docs-canon-init.lock"
    try:
        handle = lock.open("xb")
    except FileExistsError as exc:
        raise ValueError("Initialization in progress. Recheck before retrying.") from exc
    created = []
    try:
        with handle:
            if todo.exists():
                return
            for name in missing:
                path = directory/name
                try:
                    with path.open("x", encoding="utf-8", newline="\n") as stream:
                        stream.write(output[name])
                    created.append(name)
                except FileExistsError:
                    if linked(path) or not path.is_file():
                        raise ValueError("Document target changed during initialization.")
    finally:
        lock.unlink(missing_ok=True)
    if code.startswith("ko"):
        print("문서 초기화 ·", ", ".join(created), f"· {count}건", "작성 전에 입력 자료를 확인하세요." if office else "작업 후보를 원문과 대조하세요.")
    else:
        print("docs-canon init:",", ".join(created),count,"office steps. Confirm inputs before drafting." if office else "Backlog. Verify candidates against project evidence.")
