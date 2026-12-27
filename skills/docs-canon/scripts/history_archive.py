"""Read referenced history sections without turning archive text into new decisions."""
import re

TARGET = re.compile(r"(history/[\w-]+\.md)#([\w-]+)")


def sections(text, api):
    """Index one document, including consecutive aliases directly above a heading."""
    raw = text.splitlines()
    lines = api["visible"](text, keep_offsets=True).splitlines()
    points = api["anchor_locations"](lines)
    aliases = {}
    for mark, places in points.items():
        if len(places) == 1:
            aliases.setdefault(places[0], []).append(mark)
    opened, found = [], []
    start = 0
    for i, line in enumerate(lines):
        if match := api["HEADING"].match(line):
            depth = len(line.lstrip()) - len(line.lstrip().lstrip("#"))
            while opened and opened[-1][0] >= depth:
                opened.pop()[1]["end"] = start
            row = dict(title=match[1], begin=i, end=len(lines),
                       marks=[key for n in range(start, i+1) for key in aliases.get(n, ())])
            found.append(row)
            opened.append((depth, row))
        elif not raw[i].strip() or api["EMPTY_ANCHORS"].fullmatch(raw[i].strip()):
            continue
        start = i + 1
    for row in found:
        i, end = row["begin"], row["end"]
        row["raw"] = "\n".join(raw[i:end]).rstrip("\n")
        detail = []
        for line in lines[i+1:end]:
            if api["HEADING"].match(line):
                break
            detail.append(line)
        row["body"] = "\n".join(detail).strip()
    return found


def linked(root, journal, links, api, files=None):
    """Only direct Markdown files in the journal's history folder. Never follow a second link."""
    pages = {}
    for url in links:
        match = TARGET.fullmatch(url)
        if not match:
            continue
        path = journal.parent / match[1]
        if files is not None and path not in files:
            continue
        if path not in pages:
            pages[path] = {}
            try:
                if not api["naming"]()["safe"](root, path) or not path.is_file():
                    continue
                text = api["read"](path)
                rows = sections(text, api)
                if files is not None:
                    definitions = api["reference_definitions"](api["markdown_links"](text))
                    for row in rows:
                        row["definitions"] = definitions
            except (OSError, ValueError):
                continue
            pages[path] = {key: row for row in rows for key in row["marks"]}
        row = pages[path].get(match[2].casefold())
        if row:
            yield url, path, row


def preview(root, journal, cards, api):
    """Enrich only the browser response, after instructions and stamps have been built."""
    requests = {}
    for card in cards:
        if card["source"] != "history" or card["group"] != "done" or not card["detail"]:
            continue
        line = card["detail"].splitlines()[0]
        if line.startswith("[") and (match := api["LINK"].fullmatch(line)):
            requests.setdefault(match[1], []).append(card)
    for url, _, row in linked(root, journal, requests, api):
        for card in requests[url]:
            if (row["body"] and card["title"] == row["title"]
                    and api["heading_ids"](row["title"]) == [card["id"]]):
                # Only replace the first pointer. A grouped index can have more links.
                _, newline, rest = card["detail"].partition("\n")
                suffix = (newline + api["EMPTY_ANCHORS"].sub("", rest)).rstrip()
                card["archiveDetail"] = row["body"] + suffix


def prefix_for(url, name):
    if url.startswith("#"):
        return "../" + name
    if url.startswith(("/", "\\")) or re.match(r"^[a-zA-Z][\w+.-]*:", url):
        return ""
    return "../"


def relocated(text, name, api):
    """The only accepted edit is the path prefix required to move one level down."""
    result, pos = [], 0
    visible = api["markdown_links"](text)
    starts = {m.start(1): m[1] for m in api["LINK"].finditer(visible)}
    starts.update({m.start(2): m[2] for m in api["REF"].finditer(visible)})
    for offset, url in sorted(starts.items()):
        if url.startswith("<"):
            url = url[1:-1]
            offset += 1
        result.extend((text[pos:offset], prefix_for(url, name)))
        pos = offset
    return "".join(result) + text[pos:]


def index_links(text, api):
    """Associate links with their heading or the old title's anchor in a grouped index."""
    refs = {}
    heading = ""
    for line, source in zip(api["markdown_links"](text).splitlines(), api["visible"](text).splitlines()):
        if title := api["HEADING"].match(source):
            heading = title[1]
        for link in api["LINK"].finditer(line):
            if not link[0].startswith("[") or not TARGET.fullmatch(link[1]):
                continue
            labels = refs.setdefault(link[1], set())
            labels.add(heading)
            labels.update(m[1] for m in api["HTML_ID"].finditer(line[:link.start()]))
    return refs


def changed_sources(root, journal, text, changed, api):
    """Only check losses in directly referenced files. Do not import their outcomes."""
    for name in {url.split("#", 1)[0] for url in index_links(text, api)}:
        path = journal.parent / name
        if path in changed and api["naming"]()["safe"](root, path):
            yield path


def record_references(text, api):
    """A reference definition can be under a different heading from its use."""
    visible = api["markdown_links"](text)
    definitions = api["reference_definitions"](visible)
    if not definitions:
        return {}
    return {key: set(api["used_references"]("\n".join(lines), definitions))
            for key, lines in api["records"](visible, history=True).items()}


def transfers(root, histories, files, api):
    """Match complete sections with HEAD. Never add a pass to the closure evidence."""
    evidence, unchanged, copies = {}, {}, {}
    for journal in histories:
        if journal not in files or not journal.is_file():
            continue
        text = api["read"](journal)
        refs = index_links(text, api)
        if not refs:
            continue
        old = api["git_lines"](root, "show", "HEAD:./" + api["rel"](journal, root))
        if not old:
            continue
        old_text = "\n".join(old)
        definitions = api["reference_definitions"](api["markdown_links"](old_text))
        expected = {key: prefix_for(url, journal.name) + url for key, url in definitions.items()}
        blocks = {relocated(r["raw"], journal.name, api): r["raw"]
                  for r in sections(old_text, api) if r["raw"] not in text}
        for url, path, row in linked(root, journal, refs, api, files):
            if row["title"] not in refs[url] and api["slug"](row["title"]) not in refs[url]:
                continue
            original = blocks.get(row["raw"])
            if not original:
                continue
            if expected or row["definitions"]:
                visible = api["markdown_links"](original)
                uses = api["used_references"]
                if set(uses(visible, expected)) != set(uses(visible, row["definitions"])):
                    continue
            for key, lines in api["records"](original, history=True).items():
                evidence.setdefault(key, set()).update(api["evidence"](lines))
            if path in histories:
                for key, lines in api["records"](row["raw"], history=True).items():
                    copies.setdefault(key, set()).update(api["evidence"](lines))
            unchanged.setdefault(path, set()).update(range(row["begin"]+1, row["end"]+1))
    return evidence, unchanged, copies
