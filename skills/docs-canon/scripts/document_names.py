"""One set of canonical filenames for initialization, checks, and the local board."""
from pathlib import Path
import hashlib
import os
import re
import tempfile
import subprocess
from urllib.parse import unquote

# First name is the creation target. Existing alternatives stay in place.
NAMES = {
    "index": ("README.md",),
    "plan": ("MASTER_PLAN.md", "master-plan.md"),
    "status": ("STATUS.md",),
    "todo": ("TODO.md", "TASKS.md", "BACKLOG.md", "WORK_ITEMS.md", "WORK-ITEMS.md", "할일.md", "할 일.md"),
    "pending": ("PENDING.md",),
    "history": ("JOURNAL.md", "HISTORY.md", "COMPLETED.md"),
    "decisions": ("DECISIONS.md",),
    "architecture": ("ARCHITECTURE.md",),
    "project": ("PROJECT_MAP.md", "project-map.md"),
    "harness": ("HARNESS_MAP.md", "harness-map.md"),
    "release": ("RELEASING.md",),
}
BY_NAME = {name.casefold():role for role,names in NAMES.items() for name in names}
LEDGERS = {name for name, role in BY_NAME.items() if role=="todo"}
BOARD = ("todo", "pending", "history")
EXCLUDED = {"samples", "examples", "templates", "assets", "archive", "history", "reference"}
LABELS = {Path(name).stem:role for name,role in BY_NAME.items() if role != "index"}
LABELS.update({"작업목록":"todo", "완료이력":"history"})
INDEX_LINK = re.compile(r"(?<!!)\[([^\]\n]+)\]\(\s*<?([^#?>\s)]+\.md)(?:[>#?\s)]|$)", re.I)


def linked(p):
    import stat
    return p.is_symlink() or (p.exists() and bool(getattr(p.lstat(), "st_file_attributes", 0)
                                                 & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 1024)))


def safe(root, path):
    if not path.is_relative_to(root) or ".." in path.relative_to(root).parts:
        return False
    return all(not linked(p) for p in [path, *path.parents] if p.is_relative_to(root)) and path.resolve().is_relative_to(root)


def registered(root, directory, api, registry, control):
    indexes = [root/"AGENTS.md", directory/"README.md", root/"README.md"]
    if registry:
        indexes.insert(0,root/registry)
    for index in dict.fromkeys(indexes):
        if not safe(root, index) or not index.is_file():
            continue
        try:
            content = api["markdown_links"](api["read"](index))
        except OSError:
            if control:
                continue
            raise
        for label, target in INDEX_LINK.findall(content):
            role = LABELS.get(re.sub(r"[\s*"+chr(96)+r"]", "", label).lower())
            name = unquote(target)
            named = index == root/"AGENTS.md" and label.strip().strip(chr(96)) == name
            if named:
                role = BY_NAME.get(Path(name).name.casefold())
            if not role or ":" in name or name.startswith(("/", "\\")):
                continue
            path = Path(os.path.abspath(index.parent/name))
            if role not in BOARD and path.parent != directory:
                continue
            if (path.parent in (directory, root) and safe(root, path) and path.is_file()
                    and (control or not api["localized_file"](path))):
                yield role, path, named


def resolve(root, args, api, *, files=None, control=False, report=None, warnings=None, active=None):
    directory = root/(args.docs_dir or "docs")
    if not safe(root, directory):
        raise ValueError("Unsafe documentation directory.")
    choices = {k:[] for k in NAMES}
    explicit = {"todo":args.todo, "pending":args.pending,
                "history":args.history[0] if args.history else None}
    for folder in (directory, root):
        if not folder.is_dir():
            continue
        for p in folder.iterdir():
            if p.suffix.lower() != ".md":
                continue
            key = BY_NAME.get(p.name.casefold())
            if key and (folder == directory or key in BOARD) and p.is_file():
                choices[key].append(p)
    declared = set()
    for role, path, named in registered(root, directory, api, getattr(args,"registry",None), control):
        choices[role].append(path)
        if named:
            declared.add((role,path))
    if not choices["todo"] and not explicit["todo"] and not args.docs_dir:
        # The same inventory boundaries apply even when stopping a queue with a locked ledger.
        init = api["project_init"]()
        skip = {x.lower() for x in api["SKIP_DIRS"]} | init["EXCLUDE"] | EXCLUDED
        candidates = files if files is not None else api["markdown_files"](root)
        choices["todo"].extend(p for p in candidates if p.name.casefold() in LEDGERS
                               and init["included"](root,p,skip))
    result = {}
    for key, names in NAMES.items():
        paths = sorted(set(choices[key]), key=lambda p:p.as_posix())
        if explicit.get(key):
            path = root/explicit[key]
            if not safe(root,path) or path.suffix.lower()!=".md":
                raise ValueError("Select a Markdown file inside this project.")
            result[key] = path
            continue
        if len(paths)>1 and (not active or active(*paths)):
            issue = f"{key}: " + ", ".join(p.relative_to(root).as_posix() for p in paths)
            if report is not None:
                report.append(api["cli"]("같은 역할의 문서가 여러 개입니다. ", "Duplicate document roles. ")+issue)
            elif key in BOARD:
                raise ValueError(f"Multiple {key} documents. Select --{key} explicitly. "+issue)
        path = paths[0] if paths else directory/names[0]
        if not safe(root,path):
            raise ValueError("Linked document targets are not supported.")
        result[key] = path
        if (paths and warnings is not None and (not active or active(path)) and (key,path) not in declared
                and path.name.casefold()==names[0].casefold() and path.name!=names[0]):
            warnings.append(f"{path.relative_to(root)} → {names[0]} " + api["cli"]("(대소문자 확인)", "(check case)"))
    return result


def diagnostics(root, directory, files, active, cli):
    """Report nonstandard task names, respecting a project's declared task pattern."""
    issues = []
    tasks = directory/"tasks"
    index = tasks/"README.md"
    local = safe(root, index) and index.is_file() and "TASK-<TODO-ID>-<slug>" in index.read_text(encoding="utf-8-sig")
    for p in files:
        if p.parent == tasks and p.name not in ("README.md","TASK_TEMPLATE.md"):
            pattern = r"TASK-[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*-.+" if local else r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*"
            if (not re.fullmatch(pattern, p.stem) or not re.search(r"\d",p.stem)) and active(p):
                issues.append(f"{p.relative_to(root)}: " + cli("작업 ID 파일명 확인", "Check the task ID in the filename"))
    return issues


def sibling(directory, role):
    names = {name.casefold() for name in NAMES[role]}
    found = [p for p in directory.iterdir() if p.name.casefold() in names and p.is_file()]
    if len(found) > 1:
        raise ValueError(f"Multiple {role} documents. Select the canonical document.")
    if found and linked(found[0]):
        raise ValueError("Linked documents are not supported.")
    return found[0] if found else directory/NAMES[role][0]


def raw_identity(root, paths):
    parts = [root, *(paths[name].resolve() for name in BOARD)]
    return hashlib.sha256(os.fsencode("\0".join(os.path.normcase(str(p)) for p in parts))).hexdigest()


def alias_file(identity):
    return Path.home()/".docs-canon"/"boards"/(identity+".previous")


def identity(root, paths):
    key = raw_identity(root, paths)
    marker = alias_file(key)
    if marker.is_file() and not linked(marker):
        saved = marker.read_text(encoding="ascii")
        if re.fullmatch("[a-f0-9]{64}", saved):
            return saved
    # Before JOURNAL became the default, a board without a ledger used HISTORY.
    if paths["history"].name=="JOURNAL.md":
        previous = raw_identity(root, dict(paths, history=paths["history"].with_name("HISTORY.md")))
        if not paths["history"].is_file() or (
                not marker.with_suffix(".json").exists() and alias_file(previous).with_suffix(".json").exists()
                and not paths["history"].with_name("HISTORY.md").exists()):
            return previous
    return key


def bind_empty_history(root, paths):
    # The first journal can appear while a legacy board is open, before any preferences exist.
    if paths["history"].name != NAMES["history"][0] or paths["history"].exists():
        return
    marker = alias_file(raw_identity(root,paths))
    if marker.exists():
        return
    marker.parent.mkdir(parents=True,exist_ok=True)
    try:
        with marker.open("x",encoding="ascii") as handle:
            handle.write(identity(root,paths))
    except FileExistsError:
        pass


def check_destination(root, new):
    if not (root/".git").exists():
        return
    try:
        result = subprocess.run(["git","--no-optional-locks","-c","core.fsmonitor=false",
                                 "check-ignore","--no-index","--",new.relative_to(root).as_posix()],
                                cwd=root,capture_output=True,timeout=5,
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Cannot verify Git exclusions.") from exc
    if result.returncode != 1:
        raise ValueError("Destination is ignored or Git exclusions could not be verified.")


def rewrite(text, source, old, new, api):
    """Edit only actual relative Markdown destinations, retaining anchors and labels."""
    masked = api["markdown_links"](text)
    edits = []
    for regex, group in [(api["LINK"], 1), (api["REF"], 2)]:
        for m in regex.finditer(masked):
            dest = m[group].strip("<>")
            if api["local_target"](source, dest) != old:
                continue
            raw = re.split(r"[?#]",dest,1)[0]
            start = m.start(group) + int(m[group].startswith("<"))
            if text[start:start+len(raw)] != raw:
                raise ValueError("Cannot safely locate a Markdown destination.")
            edits.append((start + max(raw.rfind("/"),raw.rfind("\\"))+1, start+len(raw)))
    for start,end in sorted(set(edits),reverse=True):
        text = text[:start]+new.name+text[end:]
    return text


def migration(root, args, api, roles, files):
    """Plan one local rename. Applying requires an exact preview digest and an idle checkout."""
    old = root/args.rename_doc
    directory = root/(args.docs_dir or "docs")
    if not safe(root,old) or old.parent!=directory or not old.is_file() or old.name not in os.listdir(directory):
        raise ValueError("Select one existing document directly under the documentation folder.")
    matches = [k for k,p in roles.items() if p==old]
    if len(matches)!=1 or old not in files or api["localized_file"](old):
        raise ValueError("Select one unambiguous, original document.")
    key = matches[0]
    new = old.with_name(NAMES[key][0])
    if old.name==new.name:
        raise ValueError("Already using the standard name.")
    check_destination(root,new)
    if linked(new) or (new.exists() and not new.samefile(old)):
        raise ValueError("Destination already exists.")
    if any(p.name!=old.name and p.name.casefold()==new.name.casefold() for p in directory.iterdir()):
        raise ValueError("Destination conflicts with an existing name.")
    for p in directory.iterdir():
        if p!=old and p.suffix.lower()==".md" and p.stem.startswith((old.stem+"-", old.stem+".")):
            if api["localized_file"](p):
                raise ValueError("Review translated companions before renaming this document.")
    init = api["project_init"]()
    skip = {x.lower() for x in api["SKIP_DIRS"]} | init["EXCLUDE"]
    if not init["included"](root,old,skip):
        raise ValueError("Cannot rename a document outside the project inventory.")
    changes = {}
    digest = hashlib.sha256(os.fsencode(str(old)+"\0"+str(new)))
    for p in sorted(files):
        if not init["included"](root,p,skip):
            continue
        if not safe(root, p):
            raise ValueError("Unsafe document link.")
        before = p.read_bytes()
        after = rewrite(before.decode("utf8"),p,old,new,api).encode("utf8")
        if p==old or before!=after:
            if p.stat().st_nlink!=1:
                raise ValueError("A linked document cannot be rewritten.")
            changes[p]=(before,after)
            digest.update(os.fsencode(str(p))+b"\0"+hashlib.sha256(before).digest()+hashlib.sha256(after).digest())
    token = digest.hexdigest()
    print(f"{old.relative_to(root)} -> {new.relative_to(root)}")
    for p in changes:
        if p != old:
            print("link", p.relative_to(root))
    if not args.apply_names:
        print("--apply-names",token)
        return
    if token != args.apply_names:
        raise ValueError("Documents changed. Preview the rename again.")
    if key in BOARD and api["ensure_board"](root,{k:roles[k] for k in BOARD},args.port,
                                             show=False,action="probe"):
        raise ValueError("Close the board before renaming its documents.")
    marker = None
    if key in BOARD:
        prior = identity(root,roles)
        target = raw_identity(root,dict(roles,**{key:new}))
        if target!=prior:
            marker = alias_file(target)
            if marker.exists():
                if marker.read_text(encoding="ascii")!=prior:
                    raise ValueError("Board identity already exists.")
                marker = None
            elif marker.with_suffix(".json").exists():
                raise ValueError("Destination board has its own settings.")
    # Stage every file alongside its original. Keep originals for rollback.
    staged, backups = {}, {}
    marked = False
    try:
        for p,(before,after) in changes.items():
            with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as out:
                staged[p]=Path(out.name)
                out.write(after)
            os.chmod(staged[p],p.stat().st_mode)
        if marker:
            marker.parent.mkdir(parents=True,exist_ok=True)
            with marker.open("x",encoding="ascii") as handle:
                marked = True
                handle.write(prior)
        check_destination(root,new)
        for p,(before,after) in changes.items():
            if not safe(root,p) or p.read_bytes()!=before:
                raise ValueError("Document changed during migration.")
            dest = new if p==old else p
            backup = staged[p].with_suffix(".original")
            if backup.exists():
                raise ValueError("Temporary path conflict.")
            os.replace(p,backup)
            backups[p]=(backup,dest)
            if dest.exists() or linked(dest):
                raise ValueError("Destination changed.")
            # Exclusive creation also covers case-only renames on insensitive filesystems.
            os.link(staged[p],dest)
        for p,(backup,dest) in backups.items():
            if dest.read_bytes()!=changes[p][1]:
                raise ValueError("Could not confirm migrated documents.")
    except BaseException:
        for p,(backup,dest) in reversed(list(backups.items())):
            if dest.exists() and dest.samefile(staged[p]):
                dest.unlink()
            if not p.exists() and not linked(p):
                os.replace(backup,p)
        if marked:
            marker.unlink()
        raise
    else:
        for backup,_ in backups.values():
            backup.unlink()
    finally:
        for p in staged.values():
            p.unlink(missing_ok=True)
    print("Applied.")
