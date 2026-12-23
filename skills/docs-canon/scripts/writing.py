"""Flag likely Korean/English prose mismatches without transmitting document text."""
import re

# Explicit document contracts belong in the header, never in arbitrary body text.
HEADER = re.compile(r"<!-- docs-canon:writing ([a-zA-Z0-9-]+) -->")
LITERALS = re.compile(
    r"(\x60+).*?\1|https?://\S+|<[^>]+>|“[^”]*”|\"[^\"]*\"|‘[^’]*’|"
    r"\b[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)+\b|(?<!\w)'[^']+'(?!\w)|\b[\w.-]+@[\w.-]+\b|"
    r"(?:[A-Za-z]:)?(?:[\w.-]*[/\\])+[\w./\\-]+|\b[\w-]+\.[a-zA-Z0-9.]+\b"
)
KOREAN = re.compile("[가-힣]")
WORDS = re.compile(r"\b[a-zA-Z]{2,}\b")


def mismatch(value, base):
    # A single product, ID or abbreviation is not enough to infer a language.
    if base == "en":
        return len(KOREAN.findall(value)) >= 3
    if base != "ko" or len(KOREAN.findall(value)) >= 2:
        return False
    words = WORDS.findall(value)
    return len(words) >= 2 and any(w.islower() for w in words)


def align_rows(root, name, text, touched, api):
    """Match shifted task rows by their ID and header, never by their new position."""
    def rows(lines):
        for i, names, values, field in api["board_rows"](lines):
            key = api["table_id"](field) or api["board_id"](field)
            if key:
                yield i + 1, (tuple(names), key), lines[i]

    changed = [(n, key) for n, key, _ in rows(text.splitlines()) if n in touched]
    if not changed:
        return touched
    old = {}
    for _, key, line in rows(api["git_lines"](root, "show", "HEAD:./" + name) or []):
        old[key] = None if key in old else line
    return {**touched, **{n: old.get(key) for n, key in changed}}


def warnings(root, files, touched, tag, api):
    found = []
    for path in files:
        if (not path.is_relative_to(root) or api["localized_file"](path) or api["board_view"](path)
                or path.stem.casefold() in ("license", "licence", "copying", "skillbook-license")):
            continue
        text = api["read"](path)
        name = api["rel"](path, root)
        header = HEADER.fullmatch(text.partition("\n")[0].strip())
        target = tag
        if header:
            if header[1] == "multilingual":
                continue
            try:
                target = api["language"](header[1])
            except ValueError:
                found.append(f"{name}:1 · " + api["cli"]("잘못된 작성 언어 설정", "Invalid writing language"))
                continue
        base = target.split("-")[0]
        if base not in ("ko", "en"):
            continue
        keep = touched.get(path)
        if isinstance(keep, dict):
            keep = align_rows(root, name, text, keep, api)
        front = text.startswith("---\n") and "\n---\n" in text[3:]
        for n, line in enumerate(api["visible"](text, keep_offsets=True).splitlines(), 1):
            if front:
                if n > 1 and line.strip() == "---":
                    front = False
                continue
            if keep is not None and n not in keep:
                continue
            if not line.strip() or line.lstrip().startswith(">"):
                continue
            previous = keep.get(n) if isinstance(keep, dict) else None
            if previous and "|" in previous and "|" in line:
                old, new = api["board_cells"](previous), api["board_cells"](line)
                if len(old) == len(new):
                    line = " | ".join(b for a, b in zip(old, new) if a != b)
            prose = LITERALS.sub(" ", api["board_plain"](line))
            fields = re.split(r"(?<!\\)\||(?<=[.!?])\s+| · ", prose)
            if any(mismatch(field, base) for field in fields):
                found.append(f"{name}:{n} · {target} " + api["cli"]("작성 언어 확인", "Check writing language"))
    return found
