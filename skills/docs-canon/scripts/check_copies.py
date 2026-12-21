#!/usr/bin/env python3
"""원본 docs-canon과 claude.ai 계정에서 내려받은 복제본을 해시로 비교한다.
Codex 어댑터는 원본을 읽기만 하므로 비교하지 않는다. --zip 은 계정에 다시 올릴 묶음을 만든다."""
from __future__ import annotations
import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ORIGIN = Path(__file__).resolve().parent.parent
SKILL_NAME = "docs-canon"
LEGACY_NAMES = ("canon", "canonical")
SKIP = {"__pycache__"}

def digests(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*"))
            if p.is_file() and not SKIP.intersection(p.relative_to(folder).parts)}

def copies(synced):
    return sorted(p for name in (SKILL_NAME, *LEGACY_NAMES)
                  for p in synced.glob(f"*/{name}") if p.is_dir())

def compare(origin, copy):
    a, b = digests(origin), digests(copy)
    return ([f"다름: {n}" for n in sorted(a.keys() & b.keys()) if a[n] != b[n]]
            + [f"사본에 없음: {n}" for n in sorted(a.keys() - b.keys())]
            + [f"원본에 없음: {n}" for n in sorted(b.keys() - a.keys())])

def pack(origin, target):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name in digests(origin):
            z.write(origin/name, f"{SKILL_NAME}/{name}")

def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--synced", default=str(Path.home()/".claude/skills/synced"))
    ap.add_argument("--zip", help=f"계정에 올릴 zip 경로(최상위가 {SKILL_NAME}/)")
    a = ap.parse_args(argv)
    found = copies(Path(a.synced))
    if not found:
        patterns = ", ".join(f"*/{name}" for name in (SKILL_NAME, *LEGACY_NAMES))
        print(f"복제본 없음: {a.synced} 아래 {patterns}을 찾지 못했다.")
    differs = 0
    for copy in found:
        issues = compare(ORIGIN, copy)
        differs += bool(issues)
        print(f"- {copy}: {'일치' if not issues else f'{len(issues)}건 어긋남'}")
        for line in issues[:20]:
            print(f"    {line}")
    if a.zip:
        pack(ORIGIN, Path(a.zip))
        print(f"묶음 생성: {a.zip} (올리기는 사람이 claude.ai 설정 → Skills 에서 한다)")
    return 1 if differs else 0

if __name__ == "__main__":
    sys.exit(main())
