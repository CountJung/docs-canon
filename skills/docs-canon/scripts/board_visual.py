"""Recommendation and visual aids for one card. Text from task documents is data, never markup."""
import hashlib
import re

RECOMMENDED = ("추천", "추천 답변", "추천 답변(정리안)", "추천(정리안)", "정리안", "권장안", "recommendation", "recommendations")
FIRST_CHOICE = ("제안 답변", "제안", "제안 사항", "제안사항", "suggested answer", "suggested answers",
                "suggestion", "suggestions", "proposal", "proposals")
UNDECIDED = re.compile(r"^(?:없음|none|n/a)(?=$|[\s·—,.:(-])|추천할 수 없|추천하지 않|cannot recommend|no recommendation", re.I)
MARK = re.compile(r"\((?:추천|권장|recommended)\)|^(?:추천|권장|recommended)\s*[:·]", re.I)
FLOW = re.compile(r"^(?:흐름|flow)\s*(?:\(([^()]{1,60})\))?\s*[:：]\s*(.+)$", re.I)
IMAGE = re.compile(r"!\[([^\]\n]*)\]\(\s*<?([^()<>\s]+?\.(?:png|jpe?g))>?(?:\s+['\"][^)\n]*)?\s*\)", re.I)
NUMBER = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*(\D{0,12})$")
SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
MAX_ROWS, MAX_COLUMNS, MAX_STEPS, MAX_IMAGES = 12, 8, 8, 4


def recommended(proposals, labelled):
    """The answer the agent already recommends in the document. Never invent one."""
    explicit = next((value for label, value in labelled if label in RECOMMENDED), "")
    if explicit in proposals and not UNDECIDED.match(explicit):
        return explicit
    if explicit:
        # Only a reason may follow the option or its short name, as in "가 — reason".
        # "가 대신 나" names two options, so the written text stays as it is.
        names = lambda text: re.match(re.escape(text) + r"\s*(?:$|[—–(:.])", explicit)
        short = [p for p in proposals if len(p.split()[0]) <= 3 and names(p.split()[0])]
        whole = [p for p in proposals if names(p)]
        if whole or len(short) == 1:
            return max(whole or short, key=len)
        return "" if UNDECIDED.search(explicit) else explicit
    marked = next((p for p in proposals if MARK.search(p)), "")
    return marked or next((value for label, value in labelled if label in FIRST_CHOICE and value in proposals), "")


def _table(lines, docs):
    rows = [[docs["board_text"](cell) for cell in docs["board_cells"](line)] for line in (lines[0], *lines[2:])]
    width = len(rows[0])
    if len(rows) < 2 or not 2 <= width <= MAX_COLUMNS:
        return None
    # Markdown allows short rows.
    rows = [(row + [""] * width)[:width] for row in rows]
    head, body = rows[0], rows[1:MAX_ROWS + 1]
    bars = []
    for column in range(width):
        found = [NUMBER.match(row[column]) for row in body]
        values = [float(m[1].replace(",", "")) if m else None for m in found]
        # Bars compare one unit from zero. Mixed units, single rows and row names stay plain text.
        same = column and len(body) > 1 and None not in values and len({m[2].strip().casefold() for m in found}) == 1 and max(values) > 0
        bars.append([round(v / max(values) * 100, 1) for v in values] if same else None)
    return dict(kind="table", head=head, rows=body, bars=bars, more=max(0, len(rows) - 1 - MAX_ROWS))


def visuals(card, folder, root, docs):
    """Comparison tables, step flows and local screenshots written in the card's own detail."""
    lines, found, files = card["detail"].splitlines(), [], {}
    index = 0
    while index < len(lines):
        line = lines[index]
        if "|" in line and index + 1 < len(lines) and SEPARATOR.match(lines[index + 1]) and "|" in lines[index + 1]:
            end = index + 2
            while end < len(lines) and "|" in lines[end]:
                end += 1
            if table := _table(lines[index:end], docs):
                found.append(table)
            index = end
            continue
        text = re.sub(r"^[-*•\s]+", "", docs["board_text"](line))
        if match := FLOW.match(text):
            steps = [step.strip() for step in re.split(r"\s*(?:→|->|⇒)\s*", match[2]) if step.strip()]
            if 2 <= len(steps) <= MAX_STEPS:
                found.append(dict(kind="flow", name=match[1] or "", steps=steps))
        for alt, target in IMAGE.findall(line):
            name = docs["link_path"](target)
            # Resolving a network path can contact another computer. Accept only relative names.
            if not name or re.match(r"[\\/]|[A-Za-z]:", name):
                continue
            path = (folder / name).resolve()
            if path and path.is_relative_to(root) and path.is_file() and len(files) < MAX_IMAGES:
                name = hashlib.sha256(path.relative_to(root).as_posix().encode()).hexdigest()[:32]
                files[name] = path
                found.append(dict(kind="image", alt=alt or path.name, src="/visual/" + name))
        index += 1
    return found, files


def image(path, docs):
    """Decoded and stripped PNG or JPEG only. SVG can carry scripts and is not served."""
    import runpy
    from pathlib import Path
    module = runpy.run_path(str(Path(docs["__file__"]).resolve().with_name("board_images.py")))
    with path.open("rb") as stream:
        raw = stream.read(module["MAX_BYTES"] + 1)
    return module["_sanitize"](raw)
