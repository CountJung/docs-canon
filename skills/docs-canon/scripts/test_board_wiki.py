"""Topic pages: reading, links, search, checks, the board endpoint and the completion gate."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

import check_docs as check

WIKI = check.wiki_module()
PAGE = """# MCP 등록 검증
- 갱신일: 2026-12-24
- 검색어: 체크박스, 제출 실패

검증 클라이언트를 넣으면 제출이 실패한다. JOB-7

## 결정

- **검증 상태**일 때만 `체크박스`를 켠다
  이어지는 줄
- [배포](ops/deploy.md)와 함께 본다

## 근거

[이력](../HISTORY.md#job-7) · [변경](https://example.com/c/1) · [코드](../../src/app.py) · [위험](javascript:alert)

## 변경 이력

| 날짜 | 이전 | 개선 |
|---|---|---|
| 2026-12-24 | 늘 켬 | a\\|b |

```sh
# not a heading
[no](link.md) <!-- kept -->
```
<!-- hidden JOB-9 -->
"""
INDEX = "# Wiki\n\n## 문제 해결\n- [MCP](mcp.md)\n\n## 운영\n- [배포](ops/deploy.md)\n"
DEPLOY = "# 배포 절차\n- 갱신일: 2026-12-23\n\n같은 커밋을 검사한다.\n\n## 근거\n- [절차](../../TODO.md)\n"


class WikiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        self.write("README.md", "# Demo\n[tasks](docs/TODO.md) [history](docs/HISTORY.md) [wiki](docs/wiki/INDEX.md)\n")
        self.write("docs/TODO.md", "| ID | 상태 | 작업 |\n|---|---|---|\n| JOB-7 | 진행 중 | 등록 |\n")
        self.write("docs/HISTORY.md", "# 완료 이력\n\n<a id=\"job-7\"></a>\n")
        self.write("src/app.py", "")
        self.write("docs/wiki/INDEX.md", INDEX)
        self.write("docs/wiki/mcp.md", PAGE)
        self.write("docs/wiki/ops/deploy.md", DEPLOY)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf8"))

    def load(self):
        names = types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None)
        return WIKI["load"](self.root, check.board_paths(self.root, names), vars(check))

    def problems(self):
        return WIKI["problems"](self.load(), lambda ko, en: en)

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check.main([str(self.root), *args])
        return code, out.getvalue()

    def test_page_structure_links_and_relations(self):
        self.write("docs/wiki/mcp.md", PAGE.replace("(javascript:alert)", "(javascript:alert) · [밖](../../../secret.md)"))
        wiki = self.load()
        self.assertEqual([(p["name"], p["topic"], p["updated"]) for p in wiki["pages"]],
                         [("mcp.md", "문제 해결", "2026-12-24"), ("ops/deploy.md", "운영", "2026-12-23")])
        page, deploy = wiki["pages"]
        self.assertEqual((page["title"], page["summary"]), ("MCP 등록 검증", "검증 클라이언트를 넣으면 제출이 실패한다. JOB-7"))
        self.assertEqual(page["tasks"], ["JOB-7"])   # A hidden comment is not content.
        self.assertEqual((page["related"], deploy["related"]), (["ops/deploy.md"], ["mcp.md"]))
        sections = {s["title"]: s["blocks"] for s in page["sections"]}
        self.assertEqual(list(sections), ["", "결정", "근거", "변경 이력"])
        items = sections["결정"][0]["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual("".join(p["text"] for p in items[0]), "검증 상태일 때만 체크박스를 켠다 이어지는 줄")
        proof = {p["text"]: p for p in sections["근거"][0]["text"] if p["text"].strip(" ·")}
        self.assertEqual(proof["이력"]["href"], "/source/history#job-7")
        self.assertEqual(proof["변경"]["href"], "https://example.com/c/1")
        self.assertEqual(proof["코드"]["file"], "src/app.py")
        for name in ("위험", "밖"):
            self.assertEqual(proof[name], {"text": name})
        table, code = sections["변경 이력"]
        self.assertEqual(table["rows"][0][2], [{"text": "a|b"}])
        self.assertEqual(code, {"kind": "code", "text": "# not a heading\n[no](link.md) <!-- kept -->"})

    def test_missing_index_date_and_evidence_are_reported(self):
        self.assertEqual(self.problems(), [])
        self.write("docs/wiki/loose.md", "# Loose\n- Updated: soon\n\n## Evidence\nSeen once.\n")
        self.assertEqual(self.problems(), [
            "docs/wiki/loose.md: Not listed in INDEX.md", "docs/wiki/loose.md: Check the updated date (YYYY-MM-DD)",
            "docs/wiki/loose.md: No link in the evidence section"])
        code, text = self.run_main("--strict-warnings")
        self.assertEqual(code, 1)
        self.assertIn("docs/wiki/loose.md", text)
        (self.root / "docs/wiki/loose.md").unlink()
        self.assertEqual(self.run_main("--strict-warnings")[0], 0, self.run_main("--strict-warnings")[1])
        self.write("docs/wiki/mcp.md", "# MCP\n- 갱신일: 2026-12-24\n\n## 근거\n[목록](INDEX.md)\n\n1. 하나\n2. 둘\n- 셋\n")
        page = self.load()["pages"][0]
        self.assertEqual(page["sections"][-1]["blocks"][0]["text"], [{"text": "목록", "file": "docs/wiki/INDEX.md"}])
        self.assertEqual([(b["start"], len(b["items"])) for b in page["sections"][-1]["blocks"][1:]], [(1, 2), (0, 1)])
        self.assertEqual(self.problems(), ["docs/wiki/mcp.md: No link in the evidence section"])
        (self.root / "docs/wiki/INDEX.md").unlink()
        # An older folder without an index does not start to fail strict checks.
        self.write("README.md", "[tasks](docs/TODO.md) [history](docs/HISTORY.md) [mcp](docs/wiki/mcp.md) [ops](docs/wiki/ops/deploy.md)\n")
        self.write("docs/wiki/mcp.md", "# MCP\n")
        self.assertEqual(self.run_main("--strict-warnings")[0], 0)
        self.assertIn("docs/wiki/INDEX.md: Index not found", self.problems())

    def test_projects_without_a_wiki_stay_unchanged(self):
        import shutil
        shutil.rmtree(self.root / "docs/wiki")
        self.write("README.md", "[tasks](docs/TODO.md) [history](docs/HISTORY.md)\n")
        self.assertEqual((self.load()["pages"], self.problems()), ([], []))
        self.assertEqual(self.run_main("--strict-warnings")[0], 0)

    def test_search_reads_all_words_and_lists_titles_first(self):
        self.write("docs/wiki/ops/deploy.md", DEPLOY + "\nMCP 등록 뒤에 배포한다.\n")
        found = lambda query: [p["name"] for p in WIKI["matches"](self.load(), query)]
        self.assertEqual(found("mcp 등록"), ["mcp.md", "ops/deploy.md"])
        self.assertEqual(found("배포"), ["ops/deploy.md", "mcp.md"])
        self.assertEqual(found("job-7 체크박스"), ["mcp.md"])
        self.assertEqual(found("없는말"), [])
        code, text = self.run_main("--wiki", "제출 실패")
        self.assertEqual(code, 0)
        self.assertIn("docs/wiki/mcp.md · MCP 등록 검증 · 2026-12-24", text)
        self.assertNotIn("deploy", text)

    def test_linked_files_and_translations_are_not_pages(self):
        outside = self.root.parent / "private.md"
        outside.write_text("# Private\n", encoding="utf8")
        try:
            (self.root / "docs/wiki/leak.md").symlink_to(outside)
        except OSError:
            self.skipTest("Symlink privilege")
        self.assertNotIn("leak.md", [p["name"] for p in self.load()["pages"]])

    def test_topic_names_are_not_mistaken_for_translations(self):
        for name in ("status-codes.md", "history-and-wiki.md", "mcp-en.md"):
            self.write("docs/wiki/" + name, "# Page\n")
        self.write("docs/wiki/setup-ko.md", "<!-- docs-canon:translation source=x -->\n# Page\n")
        self.assertEqual({p["name"] for p in self.load()["pages"]},
                         {"mcp.md", "ops/deploy.md", "status-codes.md", "history-and-wiki.md"})

    def test_unclosed_markup_finishes_quickly(self):
        import time
        self.write("docs/wiki/mcp.md", PAGE + "\n" + "[a](" * 20000 + "\n" + "`" + "x" * 60000 + "\n" + "**" * 20000 + "\n<!-- open")
        start = time.process_time()
        self.load()
        self.assertLess(time.process_time() - start, 8)

    def test_completion_decision_names_a_page_or_a_reason(self):
        cli = lambda ko, en: en
        for text in ("Not needed: one-line fix", "해당 없음: 오타", "docs/wiki/mcp.md 갱신"):
            WIKI["decision"](text, self.load(), cli)
        for text in ("done", "Not needed:", "docs/wiki/none.md"):
            with self.assertRaises(ValueError, msg=text):
                WIKI["decision"](text, self.load(), cli)
        self.write("docs/wiki/mcp.md", "# MCP\n")
        with self.assertRaisesRegex(ValueError, "evidence"):
            WIKI["decision"]("docs/wiki/mcp.md", self.load(), cli)

    def test_page_text_is_data_in_the_browser(self):
        html = Path(check.__file__).with_name("board_wiki.html").read_text(encoding="utf8")
        self.assertNotIn("innerHTML", html)
        self.write("docs/wiki/mcp.md", PAGE + "\n<img src=x onerror=alert(1)>\n")
        self.assertIn("<img src=x", json.dumps(self.load()))


if __name__ == "__main__":
    unittest.main()
