"""Recommendations, comparison visuals and local images of decision cards."""
import json
from pathlib import Path
import struct
import tempfile
import types
import unittest
from unittest.mock import patch
import zlib
import check_docs as check

VISUAL = check.visual_module()


def png(width=8, height=4):
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x30\x80\xc0" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"Comment\0private note") + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class VisualTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        (self.root / "docs").mkdir(parents=True)
        (self.root / "README.md").write_text("[tasks](docs/TODO.md)", encoding="utf8")
        language = patch.object(check, "system_language", return_value="ko-KR")
        language.start()
        self.addCleanup(language.stop)

    def cards(self, text, **options):
        (self.root / "docs/TODO.md").write_text("# TODO\n\n" + text, encoding="utf8")
        paths = check.board_paths(self.root, types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None))
        return {c["id"]: c for c in check.board_snapshot(self.root, paths, ("", "", False), **options)["cards"]}

    def test_recommendation_comes_from_the_document(self):
        cards = self.cards(
            "### ASK-1 이름 붙은 추천\n- 고를 것: 가 전체 표시 / 나 제목만 표시\n- 추천: 나 — 짧다\n- 답:\n\n"
            "### ASK-2 표시된 추천\n- 고를 것: 전체 표시 / 제목만 표시 (추천)\n- 답:\n\n"
            "### ASK-3 제안 답변\n- 제안 답변: 먼저 적은 답\n- 제안 답변: 다른 답\n- 답:\n\n"
            "### ASK-4 추천 없음\n- 고를 것: 하나 / 둘\n- 답:\n\n"
            "- [ ] JOB-1 일반 작업\n  - 상태: 진행 중\n  - 제안: 검색창을 위로\n")
        self.assertEqual({k: c.get("recommended") for k, c in cards.items()},
                         {"ASK-1": "나 제목만 표시", "ASK-2": "제목만 표시 (추천)", "ASK-3": "먼저 적은 답",
                          "ASK-4": "", "JOB-1": "검색창을 위로"})

    def test_recommendation_is_never_reversed_shortened_or_invented(self):
        ask = lambda body: self.cards("### ASK-1 질문\n" + body + "- 답:\n")["ASK-1"].get("recommended", "")
        for body, expected in (
                ("- 고를 것: 사용 안 함 / 사용 함\n- 추천: 사용 함\n", "사용 함"),
                ("- 고를 것: 사용 안 함 / 사용 함\n- 추천: 사용 함 — 빠르다\n", "사용 함"),
                ("- 고를 것: 새 서버로 이전 / 새 서버 없이 유지\n- 추천: 새 서버 없이 유지\n", "새 서버 없이 유지"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 없음 — 근거 부족\n", ""),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 근거가 부족해 추천할 수 없음\n", ""),
                ("- 고를 것: 가 하나 / 나 둘\n- 제안: 셋\n", ""),
                ("- 고를 것: 하나만 가능\n", ""),
                ("- 고를 것: 전체 / 제목만\n- 추천: 전체 대신 제목만\n", "전체 대신 제목만"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 가 대신 나\n", "가 대신 나"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 가, 나 함께\n", "가, 나 함께"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 나 (빠르다)\n", "나 둘"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천: 나 — 가는 추천하지 않음\n", "나 둘"),
                ("- 제안 답변: A안\n- 제안 답변: B안\n- 추천: 없음\n", ""),
                ("- 제안 답변: A안\n- 제안 답변: B안\n- 추천:\n", "A안"),
                ("- 추천: 검색창을 목록 위로 옮기고\n  기존 단축키는 유지\n", "검색창을 목록 위로 옮기고 기존 단축키는 유지"),
                ("- 고를 것: 가 하나 / 나 둘\n- 추천：나\n", "나 둘"),
                ("- 제안 답변:\n  - 첫 답\n  - 둘째 답\n", "첫 답")):
            self.assertEqual(ask(body), expected, body)

    def test_tables_compare_one_unit_and_keep_the_text(self):
        table = lambda rows: "### ASK-1 비교\n\n| 안 | 시간 | 위험 |\n|---|---|---|\n" + rows + "\n- 고를 것: 가 / 나\n- 답:\n"
        shown = self.cards(table("| 가 | 1,000 ms | 낮음 |\n| 나 | 250 ms | 높음 |\n"))["ASK-1"]["visuals"]
        self.assertEqual(shown, [dict(kind="table", head=["안", "시간", "위험"], more=0, bars=[None, [100.0, 25.0], None],
                                      rows=[["가", "1,000 ms", "낮음"], ["나", "250 ms", "높음"]])])
        # Different units, a missing value or one row cannot share a scale.
        for rows in ("| 가 | 3 ms | x |\n| 나 | 2 s | y |\n", "| 가 | 3 | x |\n| 나 | 모름 | y |\n", "| 가 | 3 | x |\n",
                     "| 가 | 0 | x |\n| 나 | 0 | y |\n", "| 가 | , | x |\n| 나 | 3 | y |\n", "| 가 | -3 | x |\n| 나 | 2 | y |\n"):
            self.assertEqual(self.cards(table(rows))["ASK-1"]["visuals"][0]["bars"], [None, None, None], rows)
        short = self.cards(table("| 가 | 3 |\n| 나 | 6 | y |\n"))["ASK-1"]["visuals"][0]
        self.assertEqual((short["rows"][0], short["bars"][1]), (["가", "3", ""], [50.0, 100.0]))
        many = self.cards(table("".join(f"| 안{n} | {n} | x |\n" for n in range(1, 16))))["ASK-1"]["visuals"][0]
        self.assertEqual((len(many["rows"]), many["more"]), (12, 3))

    def test_flows_and_only_decisions(self):
        body = "- 흐름(가): 저장 → 검증 -> 배포\n- 흐름: 하나\n- 답:\n"
        cards = self.cards("### ASK-1 순서\n" + body + "\n- [ ] JOB-1 작업\n  - 상태: 진행 중\n  - 흐름: 저장 → 배포\n")
        self.assertEqual(cards["ASK-1"]["visuals"], [dict(kind="flow", name="가", steps=["저장", "검증", "배포"])])
        self.assertNotIn("visuals", cards["JOB-1"])

    def test_images_stay_inside_the_project_and_lose_metadata(self):
        (self.root / "docs/shot.png").write_bytes(png())
        (self.root / "docs/fake.png").write_text("<script>", encoding="utf8")
        (self.root.parent / "outside.png").write_bytes(png())
        images = {}
        card = self.cards("### ASK-1 화면\n- ![지금 화면](shot.png)\n- ![가짜](fake.png)\n- ![밖](../../outside.png)\n"
                          "- ![원격](https://example.invalid/a.png)\n- ![벡터](a.svg)\n- 답:\n", images=images)["ASK-1"]
        # A network path must be refused before it is resolved, because resolving can contact that computer.
        real = Path.resolve
        def guarded(path, *args, **kwargs):
            self.assertNotIn("example.invalid", str(path))
            return real(path, *args, **kwargs)
        for target in ("\\\\example.invalid/s/a.png", "%2F%2Fexample.invalid/s/a.png", "%5C%5Cexample.invalid/s/a.png", "C:/example.invalid/a.png"):
            with patch.object(Path, "resolve", guarded):
                found, _ = VISUAL["visuals"](dict(detail=f"![x]({target})"), self.root / "docs", self.root, vars(check))
            self.assertEqual(found, [], target)
        self.assertEqual([v["alt"] for v in card["visuals"]], ["지금 화면", "가짜"])
        self.assertNotIn("shot.png", json.dumps(card["visuals"]))
        good, bad = (images[v["src"].removeprefix("/visual/")] for v in card["visuals"])
        mime, data = VISUAL["image"](good, vars(check))
        self.assertEqual(mime, "image/png")
        self.assertNotIn(b"private note", data)
        with self.assertRaises(ValueError):
            VISUAL["image"](bad, vars(check))

    def test_page_starts_from_an_editable_draft_without_boilerplate(self):
        self.cards("### ASK-1 질문\n- 답:\n")
        paths = check.board_paths(self.root, types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None))
        for tag, answer in (("ko", "내 답변: "), ("en", "My answer: ")):
            page = check.board_page(self.root, check.language_settings(self.root, paths, override=tag))
            self.assertIn(f'answerLabel="{answer}"', page)
            self.assertNotIn('id="extra"', page)
            self.assertNotRegex(page, r'id="preview"[^>]*readonly')
            draft = page.split("function draftFor")[1].split("function setLine")[0]
            self.assertNotIn("명시적 승인", draft)
            self.assertNotIn("explicit authorization", draft)


if __name__ == "__main__":
    unittest.main()
