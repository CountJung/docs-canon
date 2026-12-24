"""Topic pages under docs/wiki. Markdown stays the only source. The board and the agents read it here."""
from datetime import date
import os
from pathlib import Path
import re
from urllib.parse import quote, unquote

INDEX = "index.md"
MAX_PAGES = 300
MAX_BYTES = 256 * 1024
FIELDS = {"갱신일": "updated", "updated": "updated", "검색어": "keywords", "keywords": "keywords"}
EVIDENCE = {"근거", "evidence"}
META = re.compile(r"^[-*] ([^:·|]{1,20}?) ?[:·] ?(.+)$")
HEAD = re.compile(r"^(#{1,6}) +(.+?)(?: +#+)?$")
ITEM = re.compile(r"^ *(?:[-*+]|(\d{1,4})[.)]) +(.*)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE = re.compile(r"`([^`\n]{1,400})`|(?<!!)\[([^\[\]\n]{1,300})\]\(<?([^()<>\s]{1,1000})>?\)|\*\*([^*\n]{1,400})\*\*")


def folder(root, todo):
    return (root / "docs" if todo.parent == root else todo.parent) / "wiki"


def translated(path, api):
    """A page such as status-codes.md is a topic here. It is a translation only next to its original."""
    match = re.fullmatch(r"(.+?)[.-](" + api["TAG"] + ")", path.stem)
    return api["localized_file"](path) and (not match or path.with_name(match[1] + ".md").is_file()
                                            or b"<!-- docs-canon:translation " in path.read_bytes()[:128])


def pages(root, home, api):
    """Markdown files of this project only. Links and translations are skipped."""
    safe = api["naming"]()["safe"]
    if not safe(root, home) or not home.is_dir():
        return []
    found = [p for p in sorted(home.rglob("*")) if p.suffix.lower() == ".md" and safe(root, p) and p.is_file()
             and p.stat().st_size <= MAX_BYTES and not translated(p, api)]
    return found[:MAX_PAGES]


def plain(text):
    return INLINE.sub(lambda m: next(g for g in (m[1], m[2], m[4]) if g is not None), text).strip()


def lines_of(text):
    """Lines with a flag for fenced code. Comments outside code never reach the page."""
    fence, comment, rows = "", False, []
    for line in text.splitlines():
        mark = FENCE.match(line)
        if fence:
            closing = mark and mark[1].startswith(fence) and not line.strip().strip(fence[0])
            rows.append((None if closing else line, True))
            fence = "" if closing else fence
            continue
        shown = ""
        while line:
            before, tag, line = line.partition("-->" if comment else "<!--")
            shown += "" if comment else before
            comment = comment != bool(tag)
        mark = FENCE.match(shown)
        if mark:
            fence = mark[1]
            rows.append((None, True))
        else:
            rows.append((shown, False))
    return rows


def blocks(rows, api, inline):
    """Paragraphs, lists, tables and code. Everything else is shown as text, never as markup."""
    result, i = [], 0
    while i < len(rows):
        line, code = rows[i]
        if code:
            start = i + 1
            i = start
            while i < len(rows) and rows[i][1] and rows[i][0] is not None:
                i += 1
            result.append({"kind": "code", "text": "\n".join(r[0] for r in rows[start:i])})
        elif not line.strip():
            pass
        elif "|" in line and i + 1 < len(rows) and not rows[i + 1][1] and api["SEP"].match(rows[i + 1][0]):
            cells_of = lambda row: [c.replace("\\|", "|") for c in api["board_cells"](row)]
            head = cells_of(line)
            table = {"kind": "table", "head": [inline(c) for c in head], "rows": []}
            i += 2
            while i < len(rows) and not rows[i][1] and "|" in rows[i][0]:
                cells = cells_of(rows[i][0])[:len(head)]
                table["rows"].append([inline(c) for c in cells + [""] * (len(head) - len(cells))])
                i += 1
            result.append(table)
            continue
        elif match := HEAD.match(line):
            result.append({"kind": "head", "text": inline(match[2])})
        elif match := ITEM.match(line):
            start = int(match[1] or 0)
            last = result[-1] if result else {}
            if last.get("kind") == "list" and bool(last["start"]) == bool(start) and rows[i - 1][0]:
                last["items"].append(inline(match[2]))
            else:
                result.append({"kind": "list", "start": start, "items": [inline(match[2])]})
        elif result and result[-1]["kind"] in ("text", "list") and rows[i - 1][0] and rows[i - 1][0].strip():
            last = result[-1]
            (last["text"] if last["kind"] == "text" else last["items"][-1]).extend([{"text": " "}, *inline(line.strip())])
        else:
            result.append({"kind": "text", "text": inline(line.strip().removeprefix("> "))})
        i += 1
    return result


def link(source, target, root, names, sources):
    """Only web pages, other wiki pages and the open task documents can be opened from the board."""
    if re.match(r"^https?://", target, re.I):
        return {"href": target}
    if target.startswith("//") or re.match(r"^[A-Za-z][\w+.-]*:", target):
        return {}
    name, _, anchor = target.partition("#")
    path = Path(os.path.abspath(source.parent / unquote(name))) if name else source
    if path in names:
        return {"page": names[path]}
    if path in sources:
        return {"href": f"/source/{sources[path]}" + (f"#{quote(unquote(anchor))}" if anchor else "")}
    return {"file": path.relative_to(root).as_posix()} if path.is_relative_to(root) else {}


def load(root, paths, api):
    """Every page with its topic, evidence links, task IDs and the pages that point back to it."""
    home = folder(root, paths["todo"])
    files = pages(root, home, api)
    names = {p: p.relative_to(home).as_posix() for p in files}
    topics_only = {p for p, name in names.items() if name.lower() == INDEX}
    names_of = {p: name for p, name in names.items() if p not in topics_only}
    sources = {p: key for key, p in paths.items()}
    topics, order, found = {}, {}, []
    for path in files:
        rows = lines_of(api["read"](path))
        if path in topics_only:
            topic = ""
            for line, code in rows:
                if code or not line:
                    continue
                if (match := HEAD.match(line)) and len(match[1]) > 1:
                    topic = plain(match[2])
                for m in INLINE.finditer(line):
                    if m[3] and (name := link(path, m[3], root, names_of, sources).get("page")):
                        topics.setdefault(name, topic)
                        order.setdefault(name, len(order))
            continue
        page = dict(name=names[path], path=path.relative_to(root).as_posix(), title="", updated="", keywords="",
                    summary="", sections=[], links=[])
        links = set()
        def inline(text):
            parts, at = [], 0
            for m in INLINE.finditer(text):
                if m.start() > at:
                    parts.append({"text": text[at:m.start()]})
                if m[3]:
                    target = link(path, m[3], root, names_of, sources)
                    links.add(target.get("page"))
                    parts.append({"text": m[2].strip("`"), **target})
                else:
                    parts.append({"text": m[1] or m[4], "style": "code" if m[1] else "strong"})
                at = m.end()
            return parts + ([{"text": text[at:]}] if text[at:] else [])
        section, body = "", []
        def close():
            rest = blocks(body, api, inline)
            if section or rest:
                page["sections"].append({"title": section, "blocks": rest})
        for line, code in rows:
            match = None if code or not line else HEAD.match(line)
            if match and len(match[1]) == 1 and not page["title"]:
                page["title"] = plain(match[2])
            elif match and len(match[1]) == 2:
                close()
                section, body = plain(match[2]), []
            elif (not section and not code and line and (m := META.match(line))
                    and (field := FIELDS.get(m[1].strip().lower()))):
                page[field] = plain(m[2])
            else:
                body.append((line, code))
                if not section and not code and line.strip() and not page["summary"]:
                    page["summary"] = plain(line)
        close()
        text = "\n".join(line for line, _ in rows if line is not None)
        page.update(title=page["title"] or path.stem, tasks=list(dict.fromkeys(api["task_ids"](text))),
                    links=sorted(links - {None, page["name"]}), text=plain(text).lower())
        found.append(page)
    for page in found:
        page["topic"] = topics.get(page["name"], "")
        page["listed"] = page["name"] in topics
        back = {p["name"] for p in found if page["name"] in p["links"]}
        page["related"] = sorted((back | set(page["links"])) & {p["name"] for p in found} - {page["name"]})
    found.sort(key=lambda p: (order.get(p["name"], len(order)), p["name"]))
    return {"folder": home.relative_to(root).as_posix(), "index": bool(topics_only),
            "pages": found}


def problems(wiki, cli):
    """What makes a page hard to find or to trust. Broken links are reported by the document check."""
    found = []
    if wiki["pages"] and not wiki["index"]:
        found.append(cli(f"{wiki['folder']}/INDEX.md: 색인 없음", f"{wiki['folder']}/INDEX.md: Index not found"))
    for page in wiki["pages"]:
        name = page["path"]
        if wiki["index"] and not page["listed"]:
            found.append(cli(f"{name}: INDEX.md에 없음", f"{name}: Not listed in INDEX.md"))
        try:
            date.fromisoformat(page["updated"])
        except ValueError:
            found.append(cli(f"{name}: 갱신일 확인 (YYYY-MM-DD)", f"{name}: Check the updated date (YYYY-MM-DD)"))
        proof = [part for s in page["sections"] if s["title"].lower() in EVIDENCE for part in parts(s["blocks"])]
        if not any(p.keys() & {"href", "page"} or p.get("file", "").rpartition("/")[2].lower() not in ("", INDEX) for p in proof):
            found.append(cli(f"{name}: 근거 절에 링크 없음", f"{name}: No link in the evidence section"))
    return found


def parts(items):
    for block in items:
        rows = {"list": lambda: block["items"], "table": lambda: [c for r in block["rows"] for c in r],
                "code": lambda: []}.get(block["kind"], lambda: [block["text"]])()
        for row in rows:
            yield from row


def matches(wiki, query):
    """All words must occur. Pages that match in the title or keywords come first."""
    need = query.lower().split()
    found = [p for p in wiki["pages"] if all(w in p["text"] or w in p["title"].lower() for w in need)]
    return sorted(found, key=lambda p: not all(w in (p["title"] + " " + p["keywords"]).lower() for w in need))


def report(wiki, query, cli):
    found = matches(wiki, query)
    rows = [f"{p['path']} · {p['title']} · {p['updated'] or '-'}\n    {p['summary'][:200]}" for p in found[:20]]
    if len(found) > 20:
        rows.append(cli(f"... 외 {len(found)-20}건. 검색어를 더 넣으세요.", f"... {len(found)-20} more. Add a search word."))
    return "\n".join(rows) or cli("일치하는 Wiki 문서가 없습니다.", "No matching wiki pages.")


def decision(text, wiki, cli):
    """A completion record names the updated page or says why the wiki did not need one."""
    skipped = re.match(r"^(?:해당 없음|not needed)\s*[:·—-]\s*\S.+", text.strip(), re.I)
    named = [p for p in wiki["pages"] if p["path"] in text]
    if not skipped and not named:
        raise ValueError(cli(f"근거에 {wiki['folder']}의 문서 경로나 '해당 없음: 이유'를 적으세요.",
                             f"Name a page in {wiki['folder']} or write 'Not needed: reason'."))
    if named and (found := problems(dict(wiki, pages=named), cli)):
        raise ValueError(" / ".join(found[:4]))
