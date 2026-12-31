"""Completion gate against real temporary repositories. No agent, provider or remote service."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import check_docs as check

GATE = check.gate_module()
OPEN = "| 상태 | ID | 작업 | 선행 ID | 담당 |\n|---|---|---|---|---|\n"
FAKE_TOKEN = "ghp_" + "a1B2" * 10


@unittest.skipIf(not shutil.which("git"), "Git")
class GateTests(unittest.TestCase):
    template = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root, home = base / "repo", base / "home"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   DOCS_CANON_NO_BOARD="1")
        for item in (patch.dict(os.environ, env, clear=True), patch.object(check, "korean_console", return_value=True)):
            item.start()
            self.addCleanup(item.stop)
        # Every test starts from its own copy of one small repository.
        if GateTests.template is None:
            folder = tempfile.TemporaryDirectory()
            self.root = Path(folder.name).resolve() / "repo"
            self.root.mkdir()
            self.create()
            GateTests.template = folder
        self.root = base / "repo"
        shutil.copytree(Path(GateTests.template.name).resolve() / "repo", self.root)

    @classmethod
    def tearDownClass(cls):
        if GateTests.template:
            GateTests.template.cleanup()
            GateTests.template = None

    def create(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.write("AGENTS.md", "[index](docs/README.md)\n")
        self.write("docs/README.md", "# Docs\n[tasks](TODO.md) [history](HISTORY.md)\n")
        self.write("docs/HISTORY.md", "# 완료 이력\n")
        self.write("app.py", "value = 1\n")
        self.write("check.py", "import sys, app\nsys.exit(app.value != 1)\n")
        self.config()
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n")
        self.commit("start")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes keep LF on Windows.
        path.write_bytes(text.encode("utf8"))

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                              encoding="utf8").stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def config(self, **extra):
        data = {"checks": [{"name": "unit", "command": ["python", "-B", "check.py"], "minutes": 1}], "review": False, **extra}
        self.write("docs/gate.json", json.dumps(data))

    def todo(self, rows):
        self.write("docs/TODO.md", "# TODO\n\n" + (OPEN + rows if rows else "열린 작업 없음\n"))

    def finish(self, *keys):
        self.todo("")
        old = (self.root / "docs/HISTORY.md").read_text(encoding="utf8")
        self.write("docs/HISTORY.md", old + "".join(
            f"\n### {key} — 기능 · 2026-12-24 (완료)\n\n- 검증 · {key} 단위 시험 통과\n" for key in keys))

    def gate(self, *args, stdin=""):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out), \
                patch.object(sys, "stdin", io.StringIO(stdin)):
            code = check.main([str(self.root), "--gate", *args])
        return code, out.getvalue()

    def hook(self, vendor, event):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(GATE["hook"](vendor, vars(check), io.BytesIO(
                event if isinstance(event, bytes) else json.dumps(event).encode())), 0)
        return json.loads(out.getvalue())

    def stop(self, **extra):
        return self.hook("claude", dict(cwd=str(self.root), hook_event_name="Stop", session_id="s", **extra))

    def test_direct_baseline_is_narrow_and_requires_actual_reverification(self):
        def card(accept, evidence="first", nxt="continue"):
            self.write("docs/TODO.md", "# TODO\n\n| 상태 | ID | 작업 | 담당 | 완료 조건 | 근거 | 다음 행동 | 진행 |\n"
                       "|---|---|---|---|---|---|---|---|\n"
                       f"| 진행 중 | JOB-1 | 기능 | 개발자 | {accept} | {evidence} | {nxt} | running |\n")
        card("A and B")
        self.config(review=True)
        self.write("check.py", "open('../count','a').write('x')\n")
        self.commit("contract")
        self.write("app.py", "value = 1  # change\n")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check.main([str(self.root),"--working-id","JOB-1"]),0)
        baseline=out.getvalue().strip().removeprefix("baseline: ")
        self.assertRegex(baseline,r"^[0-9a-f]{32}$")
        self.assertFalse(check.closure_evidence("baseline: "+baseline,"JOB-1"))
        self.assertEqual(self.gate("run","JOB-1")[0],0)
        def review(token):
            return self.gate("record","JOB-1","review","--result","pass","--by","Independent",
                             "--evidence","Actual fixture review","--baseline",token)
        self.assertEqual(review(baseline)[0],0)
        self.assertEqual(self.gate("check","JOB-1")[0],0)
        card("A and B","new validation receipt","next first action")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.main([str(self.root),"--work-progress","JOB-1"]),0)
        self.assertEqual(self.gate("check","JOB-1")[0],0)
        self.assertIn(baseline,self.gate("baseline","JOB-1")[1])
        card("A")
        self.assertEqual(self.gate("check","JOB-1")[0],1)
        self.assertEqual(self.gate("run","JOB-1")[0],1)
        self.assertEqual(review(baseline)[0],1)
        self.assertEqual(self.gate("baseline","JOB-1")[0],1)
        self.assertEqual((self.root.parent/"count").read_text(),"x")
        changed=self.gate("rebaseline","JOB-1","--reason","User changed acceptance","--approval","Approved fixture decision")
        self.assertEqual(changed[0],0)
        latest=changed[1].strip().removeprefix("baseline: ")
        self.assertNotEqual(latest,baseline)
        self.assertEqual(self.gate("check","JOB-1")[0],1)
        self.assertEqual(review(baseline)[0],1)
        self.assertEqual(self.gate("run","JOB-1")[0],0)
        self.assertEqual((self.root.parent/"count").read_text(),"xx")
        self.assertEqual(self.gate("check","JOB-1")[0],1) # independent review must run again
        self.assertEqual(review(latest)[0],0)
        self.assertEqual(self.gate("check","JOB-1")[0],0)
        self.finish("JOB-1")
        self.assertEqual(self.gate("check")[0],1) # absent baseline receipt
        history=self.root/"docs/HISTORY.md"
        self.write("docs/HISTORY.md",history.read_text(encoding="utf8")+"- baseline: "+latest+"\n")
        self.assertEqual(self.gate("check")[0],0)
        rows=GATE["Gate"](self.root,vars(check)).records()
        self.assertEqual([r["run"] for r in rows if r["kind"]=="baseline"],[baseline,latest])

    def test_working_id_pins_todo_while_another_scope_is_pending(self):
        todo = ("# TODO\n\n| 상태 | ID | 작업 | 담당 | 완료 조건 |\n|---|---|---|---|---|\n"
                "| 진행 중 | JOB-1 | 로컬 | 개발자 | 로컬 검사 통과 |\n\n### JOB-1\n범위키: local\n")
        pending = "# PENDING\n\n### JOB-1\n범위키: site\n담당: 현장\n재개 조건: 장비 확보\n완료 조건: 현장 확인\n"
        self.write("docs/TODO.md", todo)
        self.write("docs/PENDING.md", pending)
        tip = self.commit("split local and site work")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check.main([str(self.root), "--working-id", "JOB-1"]), 0)
        token = out.getvalue().strip().removeprefix("baseline: ")
        self.assertRegex(token, r"^[0-9a-f]{32}$")
        self.assertEqual(check.main([str(self.root), "--work-end", "JOB-1"]), 0)
        self.write("docs/PENDING.md", pending.replace("현장 확인", "현장 재확인"))
        self.write("docs/TODO.md", todo.replace("진행 중", "검토"))
        self.git("add", "docs")
        self.assertIn(token, self.gate("baseline", "JOB-1")[1])
        self.assertEqual(self.gate("run", "JOB-1")[0], 0)
        review = ("record", "JOB-1", "review", "--result", "pass", "--by", "Independent",
                  "--evidence", "Checked local scope", "--baseline", token)
        self.assertEqual(self.gate(*review)[0], 0)
        self.write("docs/TODO.md", todo.replace("로컬 검사 통과", "기준 변경"))
        gate = GATE["Gate"](self.root, vars(check))
        self.assertTrue(gate.baseline_ok("JOB-1", tip))
        self.assertTrue(gate.baseline_ok("JOB-1", "index"))
        self.assertFalse(gate.baseline_ok("JOB-1"))
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)
        self.assertEqual(self.gate(*review)[0], 1)
        self.finish("JOB-1")
        state = GATE["Gate"](self.root, vars(check)).state("worktree")
        self.assertEqual(state["open"]["JOB-1"]["source"], "pending")
        self.assertNotIn("JOB-1", state["done"])
        self.assertEqual(self.gate("baseline", "JOB-1")[0], 1)

    def test_baseline_requires_one_todo_even_with_matching_criteria(self):
        header = "# TODO\n\n| 상태 | ID | 완료 조건 |\n|---|---|---|\n"
        row = "| 진행 중 | JOB-1 | 검사 통과 |\n"
        self.write("docs/TODO.md", header + row)
        self.assertEqual(self.gate("baseline", "JOB-1")[0], 0)
        self.write("docs/TODO.md", header + row + row.replace("진행 중", "검토"))
        self.assertEqual(self.gate("baseline", "JOB-1")[0], 1)
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)
        self.todo("")
        self.write("docs/PENDING.md", header.replace("TODO", "PENDING") + row.replace("진행 중", "대기"))
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)

    def test_baseline_archive_receipt_follows_exact_source_and_task(self):
        self.write("docs/TODO.md","# TODO\n\n| ID | 상태 | 작업 | 완료 조건 |\n|---|---|---|---|\n| JOB-1 | 진행 중 | 기능 | Criterion A |\n")
        self.commit("criteria")
        code, output = self.gate("baseline","JOB-1")
        self.assertEqual(code,0)
        token = output.strip().removeprefix("baseline: ")
        file = "docs/history/2025.md"
        other = "### JOB-2 — 기능 · 2026-12-24 (완료)\n\n- baseline: "+token+"\n"
        own = "### JOB-1 — 기능 · 2026-12-24 (완료)\n\n- JOB-1 시험 통과\n"
        self.write(file,own+"\n"+other)
        self.git("add","docs")
        (self.root/"docs/TODO.md").write_text("열린 작업 없음\n",encoding="utf8")
        self.git("add","docs/TODO.md")
        gate = GATE["Gate"](self.root,vars(check))
        self.assertFalse(gate.baseline_ok("JOB-1","index"))
        self.assertEqual(self.gate("check")[0],1)
        self.write(file,own+"- baseline: "+token+"\n")
        gate = GATE["Gate"](self.root,vars(check))
        self.assertTrue(gate.baseline_ok("JOB-1","worktree"))
        self.assertFalse(gate.baseline_ok("JOB-1","index"))
        # Archive files remain part of the existing product hash. Verify the exact archive
        # while the card is still open, then close it through TODO only.
        self.write("docs/TODO.md","# TODO\n\n| ID | 상태 | 작업 | 완료 조건 |\n|---|---|---|---|\n| JOB-1 | 진행 중 | 기능 | Criterion A |\n")
        self.assertEqual(self.gate("run","JOB-1")[0],0)
        self.todo("")
        gate=GATE["Gate"](self.root,vars(check))
        self.assertEqual(gate.closing(gate.commit("HEAD"),"worktree"),{"JOB-1":[]})
        self.git("add","docs")
        self.assertTrue(GATE["Gate"](self.root,vars(check)).baseline_ok("JOB-1","index"))
        tip=self.commit("archive")
        self.assertTrue(GATE["Gate"](self.root,vars(check)).baseline_ok("JOB-1",tip))

    def test_required_check_removal_is_not_a_silent_baseline_pass(self):
        self.write("docs/TODO.md","# TODO\n\n| ID | 상태 | 작업 | 완료 조건 |\n|---|---|---|---|\n| JOB-1 | 진행 중 | 기능 | Both checks pass |\n")
        self.config(checks=[{"name":"first","command":["python","-B","check.py"]},{"name":"second","command":["python","-B","check.py"]}])
        self.assertEqual(self.gate("baseline","JOB-1")[0],0)
        self.assertEqual(self.gate("run","JOB-1")[0],0)
        self.config(checks=[{"name":"first","command":["python","-B","check.py"]}])
        self.assertEqual(self.gate("check","JOB-1")[0],1)
        self.assertEqual(self.gate("run","JOB-1")[0],1)

    def test_finished_task_needs_a_result_for_the_same_files(self):
        self.write("app.py", "value = 1  # new\n")
        self.finish("JOB-1")
        code, text = self.gate("check")
        self.assertEqual(code, 1)
        self.assertIn("JOB-1: 필수 검사 · 검증 기록 없음", text)
        self.assertIn("run JOB-1", text)
        self.assertEqual(self.gate("run", "JOB-1")[0], 0)
        self.assertEqual(self.gate("check"), (0, "PASS\n"))
        # Closing documents may change after the check. Product files may not.
        self.write("docs/HISTORY.md", (self.root / "docs/HISTORY.md").read_text(encoding="utf8") + "- 추가 근거\n")
        self.assertEqual(self.gate("check")[0], 0)
        self.write("app.py", "value = 1  # changed again\n")
        code, text = self.gate("check")
        self.assertEqual(code, 1)
        self.assertIn("검증 뒤 파일이 바뀜", text)
        self.write("extra.py", "")
        self.assertEqual(self.gate("check", "JOB-1")[0], 1)

    def test_one_run_covers_tasks_finished_together(self):
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n| 진행 중 | JOB-2 | 화면 | - | 개발자 |\n")
        self.commit("two")
        self.write("count.py", "open('../count','a').write('x')\n")
        self.config(checks=[{"name": "count", "command": ["python", "count.py"]}])
        self.finish("JOB-1", "JOB-2")
        self.assertEqual(self.gate("run", "JOB-1", "JOB-2", "JOB-9")[0], 1)
        self.assertFalse((self.root.parent / "count").exists())
        self.assertEqual(self.gate("run", "JOB-1", "job-2", "JOB-1")[0], 0)
        self.assertEqual((self.root.parent / "count").read_text(), "x")
        self.assertEqual(self.gate("check"), (0, "PASS\n"))

    def test_open_or_blocked_work_can_always_stop(self):
        self.write("app.py", "value = 2\n")
        self.assertEqual(self.stop(), {})
        self.todo("| 차단 | JOB-1 | 기능 | - | 개발자 |\n")
        self.assertEqual(self.stop(), {})
        self.assertEqual(self.gate("check")[0], 0)

    def test_failure_timeout_missing_tool_and_moving_files_never_pass(self):
        self.write("app.py", "value = 2\n")
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)
        self.assertIn("FAIL", self.gate("check", "JOB-1")[1])
        self.config(checks=[{"name": "gone", "command": ["docs-canon-no-such-tool"]}])
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)
        self.config(checks=[{"name": "touch", "command": ["python", "-c", "open('made.txt','w').write('x')"]}])
        self.assertEqual(self.gate("run", "JOB-1")[0], 1)
        self.assertIn("UNVERIFIED", self.gate("check", "JOB-1")[1])
        item = dict(name="slow", command=["python", "-c", "import time; time.sleep(60)"], minutes=0.01)
        self.assertEqual(GATE["execute"](item, self.root, dict(os.environ)), "timeout")

    def test_interrupted_run_and_other_environment_do_not_count(self):
        self.assertEqual(self.gate("run", "JOB-1")[0], 0)
        gate = GATE["Gate"](self.root, vars(check))
        with patch.dict(GATE["Gate"].result.__globals__, environment=lambda: "Other-cpu"):
            self.assertEqual(gate.result("JOB-1", "checks", {gate.tree("worktree")})[0], "UNVERIFIED")
        self.assertEqual(gate.result("JOB-2", "checks", {gate.tree("worktree")})[0], "UNVERIFIED")
        gate.save(gate.row("JOB-1", "checks", "running"))
        self.assertIn("중단", self.gate("check", "JOB-1")[1])

    def test_ui_and_review_are_required_again_after_a_fix(self):
        self.config(ui=["*.html"], review=True)
        self.commit("config")
        self.write("page.html", "<p>one</p>")
        self.finish("JOB-1")
        self.gate("run", "JOB-1")
        text = self.gate("check")[1]
        self.assertIn("UI 점검 · 검증 기록 없음", text)
        self.assertIn("독립 최종 리뷰 · 검증 기록 없음", text)
        for kind in ("ui", "review"):
            self.assertEqual(self.gate("record", "JOB-1", kind, "--result", "pass", "--by", "reviewer", "--evidence", "shot")[0], 0)
        self.assertEqual(self.gate("check")[0], 0)
        self.write("page.html", "<p>fixed</p>")
        self.gate("run", "JOB-1")
        self.assertIn("독립 최종 리뷰 · 검증 뒤 파일이 바뀜", self.gate("check")[1])
        self.assertEqual(self.gate("record", "JOB-1", "ui", "--result", "pass", "--by", " ", "--evidence", "x")[0], 1)
        # Documents alone need no code review.
        self.config(wiki=True)
        self.assertEqual(GATE["Gate"](self.root, vars(check)).needs(["README.md"]), ["checks"])
        self.config(ui=["*.html"], review=True)
        gate = GATE["Gate"](self.root, vars(check))
        self.assertEqual(gate.needs(["README.md"]), ["checks"])
        self.assertEqual(gate.needs(["requirements.txt"]), ["checks", "review"])

    def test_wiki_decision_is_optional_and_keeps_the_verified_files(self):
        self.config(wiki=True)
        self.commit("config")
        self.write("app.py", "value = 1  # changed\n")
        self.finish("JOB-1")
        self.gate("run", "JOB-1")
        self.assertIn("Wiki 갱신 판단 · 검증 기록 없음", self.gate("check")[1])
        record = lambda text: self.gate("record", "JOB-1", "wiki", "--result", "pass", "--by", "agent", "--evidence", text)[0]
        self.assertEqual(record("docs/wiki/value.md"), 1)
        # Writing the page does not undo the checks that already passed.
        self.write("docs/README.md", "# Docs\n[tasks](TODO.md) [history](HISTORY.md)\n")
        self.write("docs/HISTORY.md", check.read(self.root / "docs/HISTORY.md") + "\n[wiki](wiki/INDEX.md)\n")
        self.write("docs/wiki/INDEX.md", "# Wiki\n[value](value.md)\n")
        self.write("docs/wiki/value.md", "# Value\n- 갱신일: 2026-12-24\n\n## 근거\n[이력](../HISTORY.md)\n")
        self.assertEqual(record("docs/wiki/value.md"), 0)
        self.assertEqual(self.gate("check", "JOB-1"), (0, "JOB-1 · PASS\n"))

    def test_answered_question_moved_to_the_answer_table_is_not_lost(self):
        rows = lambda status: f"| {status} | JOB-1 | 기능 | - | 개발자 |\n"
        ask = "\n| ID | 상태 | 질문 |\n|---|---|---|\n| ASK-1 | 🙋 사용자 답 필요 | 지울까요? |\n"
        self.todo(rows("진행 중") + ask)
        self.commit("question")
        filed = "\n| ID | 질문 | 답 | 기록 |\n|---|---|---|---|\n| ASK-1 | 지울까요? | 지운다 | {} |\n"
        self.todo(rows("진행 중") + filed.format("JOB-1"))
        self.assertEqual(self.gate("check"), (0, "PASS\n"))
        # Work recorded only by a commit still needs its finished entry and the checks.
        for body in ("", filed.format("1234567"), filed.format("ASK-1 이력")):
            self.todo(rows("진행 중") + body)
            self.assertIn("ASK-1: TODO·PENDING에서 빠졌지만", self.gate("check")[1], body)
        self.finish("ASK-1")
        self.todo(rows("진행 중") + filed.format("[이력](HISTORY.md)"))
        self.assertIn("ASK-1: 필수 검사 · 검증 기록 없음", self.gate("check")[1])
        self.gate("run", "ASK-1")
        self.assertEqual(self.gate("check"), (0, "PASS\n"))
        self.todo(rows("진행 중") + filed.format("[이력](HISTORY.md)") + "\n#### ASK-1\n\n- 지금: 남은 상세\n")
        # The checker runs in the system language, so match the task only.
        self.assertIn("ASK-1 — ", self.gate("check")[1])
        # With no open task the table of answered questions is the first one in the document.
        self.write("docs/HISTORY.md", check.read(self.root / "docs/HISTORY.md")
                   + "\n### JOB-1 — 기능 · 2026-12-24 (완료)\n\n- 검증 · JOB-1 단위 시험 통과\n")
        self.gate("run", "JOB-1")
        self.write("docs/TODO.md", "# TODO\n\n열린 작업 없음\n" + filed.format("[이력](HISTORY.md)"))
        self.assertEqual(self.gate("check"), (0, "PASS\n"))
        self.commit("closed")
        self.write("docs/TODO.md", check.read(self.root / "docs/TODO.md") + "\n메모\n")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check.main([str(self.root), "--changed"]), 0, out.getvalue())
        self.assertNotIn("ASK-1 — ", out.getvalue())

    def test_wiki_of_a_top_level_todo_is_not_a_source_folder(self):
        (self.root / "docs/TODO.md").replace(self.root / "TODO.md")
        tree = lambda: GATE["Gate"](self.root, vars(check)).tree("worktree")
        before = tree()
        self.write("docs/wiki/INDEX.md", "# Wiki\n")
        self.assertEqual(tree(), before)
        self.write("wiki/render.py", "value = 1\n")
        self.assertNotEqual(tree(), before)

    def test_unfinished_prerequisite_lost_task_and_bad_link_block(self):
        self.todo("| 진행 중 | JOB-1 | 기능 | JOB-0 | 개발자 |\n| 진행 중 | JOB-0 | 준비 | - | 개발자 |\n")
        self.commit("deps")
        self.finish("JOB-1")
        self.todo("| 진행 중 | JOB-0 | 준비 | - | 개발자 |\n")
        self.gate("run", "JOB-1")
        self.assertIn("선행 작업 미완료 · JOB-0", self.gate("check")[1])
        self.todo("")
        self.assertIn("JOB-0: TODO·PENDING에서 빠졌지만", self.gate("check")[1])
        self.write("docs/README.md", "# Docs\n[tasks](TODO.md) [history](HISTORY.md) [bad](missing.md)\n")
        self.assertIn("missing.md", self.gate("check")[1])

    def test_stop_replies_differ_by_application_and_never_loop(self):
        self.finish("JOB-1")
        first = self.stop()
        self.assertEqual(first["decision"], "block")
        self.assertIn("JOB-1", first["reason"])
        again = self.stop(stop_hook_active=True)
        self.assertNotIn("decision", again)
        self.assertIn("JOB-1", again["systemMessage"])
        event = dict(cwd=str(self.root), hook_event_name="Stop", session_id="s")
        self.assertEqual(self.hook("codex", event)["decision"], "block")
        self.assertEqual(self.hook("codex", dict(event, stop_hook_active=True)), {})
        agy = dict(workspacePaths=[str(self.root)], conversationId="c", hookEventName="Stop", fullyIdle=True,
                   terminationReason="NO_TOOL_CALL")
        self.assertEqual(self.hook("agy", agy)["decision"], "continue")
        for change in (dict(continuationActive=True), dict(fullyIdle=False), dict(terminationReason="ERROR"),
                       dict(rootConversationId="parent")):
            self.assertEqual(self.hook("agy", dict(agy, **change)), {})
        self.gate("run", "JOB-1")
        self.assertEqual(self.stop(), {})

    def test_broken_gate_blocks_once_and_ungated_projects_are_untouched(self):
        self.write("docs/gate.json", "{broken")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertNotIn("decision", self.stop(stop_hook_active=True))
        self.assertEqual(self.gate("check")[0], 1)
        for bad in ({}, {"checks": []}, {"checks": [{"name": "x", "command": "echo"}]},
                    {"checks": [{"name": "x", "command": ["a"], "minutes": 0}]}, {"checks": [{"name": "x", "command": ["a"]}], "skip": 1}):
            self.write("docs/gate.json", json.dumps(bad))
            self.assertEqual(self.gate("check")[0], 1, bad)
        (self.root / "docs/gate.json").unlink()
        self.assertEqual(self.stop(), {})
        self.assertEqual(self.gate("pre-commit")[0], 0)
        self.assertEqual(self.hook("claude", b"not json"), {})

    def test_risky_commands_need_a_person(self):
        risky = GATE["risky"]
        for command in ("git push --force", "git push -f origin main", "cd x && git push origin +main", "git reset --hard HEAD~1",
                        "git clean -fd", "git commit --no-verify -m x", "git commit -nm x", "git commit -m x -n",
                        "git -C repo push --force-with-lease=main", "git -c core.hooksPath=/dev/null commit -m x",
                        "git push origin :old", "A=1 git push --delete origin x", "git config core.hooksPath none",
                        "(git push -f)", "sleep 1 & git push -f", "if true; then git push --force; fi", "git status\ngit reset --hard",
                        "cd D:\\repo\\; git push --force", "git push \\\n  --force", "git push `\n  --force", "cd ..\\repo\\ && git reset --hard",
                        "cd D:\\repo\\\ngit push --force", "cd ..\\repo\\\ngit push --force",
                        "git config --unset core.hooksPath", 'git commit -m "$(cat <<\'EOF\'\ntext\nEOF\n)" && git push -f'):
            self.assertTrue(risky(command), command)
        for command in ("git push -u origin main", "git commit -m 'no --no-verify here'", "git commit -am note", "git status",
                        "git reset --soft HEAD~1", "echo git push --force", "git clean -n", "git log --oneline", "",
                        'git commit -m "docs: explain x; git push --force is blocked"', "git commit -uno -m x", "git push 2>&1 | tail -3",
                        "git commit -F - <<'EOF'\ngit reset --hard\nEOF", "git commit -m @'\ngit push -f\n'@", "git config --get core.hooksPath"):
            self.assertEqual(risky(command), "", command)
        call = dict(cwd=str(self.root), hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "git push -f"})
        for vendor, decision in (("claude", "ask"), ("codex", "deny")):
            self.assertEqual(self.hook(vendor, call)["hookSpecificOutput"]["permissionDecision"], decision)
        agy = dict(cwd=str(self.root), hookEventName="PreToolUse", toolCall={"name": "run_command", "args": {"CommandLine": "git push -f"}})
        self.assertEqual(self.hook("agy", agy)["decision"], "ask")
        self.assertEqual(self.hook("claude", dict(call, tool_input={"command": "git push"})), {})

    def test_commit_uses_staged_files_and_reports_secrets_without_values(self):
        self.write("app.py", "value = 1  # staged\n")
        self.finish("JOB-1")
        self.gate("run", "JOB-1")
        self.git("add", "-A")
        self.assertEqual(self.gate("pre-commit"), (0, ""))
        # The staged file differs from the file that was verified.
        self.write("app.py", "value = 2\n")
        self.git("add", "app.py")
        self.write("app.py", "value = 1  # staged\n")
        self.assertIn("검증 뒤 파일이 바뀜", self.gate("pre-commit")[1])
        self.git("add", "app.py")
        self.write("keys.txt", "\nkey = " + FAKE_TOKEN + "\n")
        self.git("add", "keys.txt")
        code, text = self.gate("pre-commit")
        self.assertEqual(code, 1)
        self.assertIn("keys.txt:2", text)
        self.git("config", "diff.noprefix", "true")
        self.assertIn("keys.txt:2", self.gate("pre-commit")[1])
        self.assertNotIn(FAKE_TOKEN, text)
        self.write("keys.txt", "key = " + FAKE_TOKEN + "  # docs-canon: allow-secret\n")
        self.git("add", "keys.txt")
        self.assertNotIn("keys.txt:", self.gate("pre-commit")[1])

    def test_push_checks_the_pushed_revision(self):
        start, zero = self.git("rev-parse", "HEAD"), "0" * 40
        self.finish("JOB-1")
        self.write("app.py", "value = 1  # one\n")
        self.gate("run", "JOB-1")
        first = self.commit("finish")
        push = lambda tip, base: self.gate("pre-push", "origin", "url", stdin=f"refs/heads/main {tip} refs/heads/main {base}\n")
        self.assertEqual(push(first, start), (0, ""))
        self.write("app.py", "value = 2\n")
        second = self.commit("later")
        code, text = push(second, start)
        self.assertEqual(code, 1)
        self.assertIn(second[:12], text)
        # The earlier task keeps the result of its own commit.
        self.assertNotIn("JOB-1: 필수 검사", text)
        self.assertEqual(push(first, start)[0], 0)
        self.assertEqual(push(zero, start), (0, ""))
        self.git("update-ref", "refs/remotes/origin/main", start)
        self.assertEqual(push(first, zero)[0], 0)
        self.assertEqual(push(second, zero)[0], 1)

    def record_all(self, key="JOB-1"):
        self.assertEqual(self.gate("run", key)[0], 0)
        for kind in ("ui", "review"):
            self.assertEqual(self.gate("record", key, kind, "--result", "pass", "--by", "reviewer", "--evidence", "shot")[0], 0)

    def track(self):
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("config", "branch.main.remote", "origin")
        self.git("config", "branch.main.merge", "refs/heads/main")
        self.git("config", "remote.origin.url", "https://example.invalid/x")
        self.git("config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")

    def test_result_for_unfinished_work_does_not_close_the_card(self):
        self.config(review=True)
        self.commit("config")
        self.track()
        self.write("app.py", "value = 1  # two\n")
        self.record_all()
        self.commit("work in progress")
        self.write("app.py", "value = 1  # three\n")
        self.finish("JOB-1")
        self.assertIn("검증 뒤 파일이 바뀜", self.gate("check")[1])
        self.gate("run", "JOB-1")
        tip = self.commit("finish")
        text = self.gate("pre-push", stdin=f"refs/heads/main {tip} refs/heads/main {self.git('rev-parse', 'origin/main')}\n")[1]
        self.assertIn("독립 최종 리뷰 · 검증 뒤 파일이 바뀜", text)

    def test_reviews_are_required_for_work_pushed_before_closing(self):
        self.config(ui=["*.html"], review=True)
        self.commit("config")
        self.write("page.html", "<p>one</p>")
        self.commit("page")
        self.track()
        self.finish("JOB-1")
        self.gate("run", "JOB-1")
        self.git("add", "-A")
        for action in ("check", "pre-commit"):
            text = self.gate(action)[1]
            self.assertIn("UI 점검", text)
            self.assertIn("독립 최종 리뷰", text)
        self.record_all()
        self.assertEqual(self.gate("check")[0], 0)

    def test_work_finished_by_someone_else_needs_no_local_result(self):
        self.track()
        self.git("checkout", "-qb", "other")
        self.finish("JOB-1")
        done = self.commit("finished elsewhere")
        self.git("update-ref", "refs/remotes/origin/main", done)
        self.git("checkout", "-q", "main")
        self.write("mine.py", "x = 1\n")
        base = self.commit("mine")
        self.git("merge", "-q", "--no-commit", "--no-ff", "origin/main")
        self.assertEqual(self.gate("pre-commit"), (0, ""))
        merged = self.commit("merge")
        self.assertEqual(self.gate("check")[0], 0)
        text = self.gate("pre-push", stdin=f"refs/heads/feat {merged} refs/heads/feat {base}\n")[1]
        self.assertNotIn("JOB-1: ", text)
        self.assertIn(merged[:12], text)

    def test_code_committed_before_the_card_still_needs_a_review(self):
        self.config(review=True)
        self.commit("config")
        self.track()
        self.write("app.py", "value = 1  # early\n")
        self.commit("code first")
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n| 진행 중 | JOB-2 | 뒤늦은 카드 | - | 개발자 |\n")
        self.commit("card later")
        self.finish("JOB-2")
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n")
        self.gate("run", "JOB-2")
        self.assertIn("JOB-2: 독립 최종 리뷰", self.gate("check")[1])

    def test_prerequisite_of_a_card_newer_than_upstream(self):
        self.track()
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n| 진행 중 | JOB-2 | 다음 | JOB-1 | 개발자 |\n")
        self.commit("new card")
        self.finish("JOB-2")
        self.todo("| 진행 중 | JOB-1 | 기능 | - | 개발자 |\n")
        self.gate("run", "JOB-2")
        self.assertIn("선행 작업 미완료 · JOB-1", self.gate("check")[1])
        tip = self.commit("finish")
        base = self.git("rev-parse", "origin/main")
        self.assertIn("선행 작업 미완료 · JOB-1", self.gate("pre-push", stdin=f"refs/heads/main {tip} refs/heads/main {base}\n")[1])

    def test_archived_completion_is_not_lost(self):
        self.track()
        self.git("checkout", "-qb", "other")
        self.todo("")
        self.write("docs/history/2025.md", "### JOB-1 — 기능 · 2025-01-02 (완료)\n\n- 시험 통과\n")
        # Archiving your own task needs the same results as finishing it.
        self.assertIn("JOB-1: 필수 검사", self.gate("check")[1])
        self.git("update-ref", "refs/remotes/origin/main", self.commit("archived elsewhere"))
        self.git("checkout", "-q", "main")
        self.write("mine.py", "x = 1\n")
        base = self.commit("mine")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "origin/main")
        merged = self.git("rev-parse", "HEAD")
        self.assertNotIn("JOB-1", self.gate("pre-push", stdin=f"refs/heads/feat {merged} refs/heads/feat {base}\n")[1])

    def test_link_to_a_file_left_out_of_the_commit(self):
        self.write("docs/new.md", "# New\n")
        self.write("docs/README.md", "# Docs\n[tasks](TODO.md) [history](HISTORY.md) [new](new.md)\n")
        self.git("add", "docs/README.md")
        self.assertIn("docs/new.md", self.gate("pre-commit")[1])
        self.git("add", "docs/new.md")
        self.assertEqual(self.gate("pre-commit"), (0, ""))
        # Many links must not overflow the command line. A submodule keeps its own file list.
        names = [f"docs/pages/{'long-page-name-' * 4}{number}.md" for number in range(500)]
        for name in names:
            self.write(name, "# Page\n")
        self.write("vendor/README.md", "# Vendor\n")
        self.commit("pages")
        self.git("rm", "-q", "--cached", "vendor/README.md")
        self.git("update-index", "--add", "--cacheinfo", "160000," + self.git("rev-parse", "HEAD") + ",vendor")
        self.write("docs/README.md", "# Docs\n[tasks](TODO.md) [history](HISTORY.md) [new](new.md) [vendor](../vendor/README.md)\n"
                   + "".join(f"- [page]({name[5:]})\n" for name in names))
        self.git("add", "docs/README.md")
        self.assertEqual(self.gate("pre-commit"), (0, ""))

    def test_parallel_board_requests_share_no_state(self):
        from concurrent.futures import ThreadPoolExecutor
        self.gate("run", "JOB-1")
        paths = check.board_paths(self.root, types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None))
        def poll(index):
            cards = [dict(id="JOB-1", group="active")]
            GATE["board_verdicts"](self.root, vars(check), paths, cards, (str(index % 3), "main", False), False)
            return cards[0]["verdict"]
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(set(pool.map(poll, range(12))), {"PASS"})

    def test_shared_board_file_ignores_personal_results(self):
        paths = check.board_paths(self.root, types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None))
        before = check.board_document(self.root, paths)[2]
        self.gate("run", "JOB-1")
        self.assertEqual(check.board_document(self.root, paths)[2], before)
        self.assertNotIn("PASS", before)
        self.assertNotIn("UNVERIFIED", before)

    def test_commit_judges_staged_documents_only(self):
        good, bad = "# Docs\n[tasks](TODO.md) [history](HISTORY.md)\n\nNew.\n", "[bad](missing.md)\n"
        self.write("docs/README.md", good + bad)
        self.git("add", "-A")
        self.assertIn("missing.md", self.gate("pre-commit")[1])
        self.write("docs/README.md", good)
        self.assertIn("스테이징한 문서", self.gate("pre-commit")[1])
        self.git("add", "-A")
        self.write("AGENTS.md", "[index](docs/README.md)\n" + bad)
        self.assertEqual(self.gate("pre-commit"), (0, ""))

    def test_nested_gate_is_an_error_not_a_silent_pass(self):
        nested = self.root / "part"
        for name in ("docs/gate.json", "docs/TODO.md"):
            (nested / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.root / name, nested / name)
        event = dict(cwd=str(nested), hook_event_name="Stop", session_id="s")
        self.assertIn("top level", self.hook("codex", event)["reason"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check.main([str(nested), "--gate", "check"]), 1)
        self.assertIn("top level", out.getvalue())

    def test_archived_prerequisite_counts_as_finished(self):
        self.todo("| 진행 중 | JOB-1 | 기능 | JOB-0 | 개발자 |\n")
        self.commit("deps")
        self.finish("JOB-1")
        self.gate("run", "JOB-1")
        self.assertIn("JOB-0", self.gate("check")[1])
        self.write("docs/history/2025.md", "- 2025-01-02 · JOB-0 · 통과\n")
        self.gate("run", "JOB-1")
        self.assertNotIn("선행 작업 미완료", self.gate("check")[1])

    def test_stop_covers_unpushed_commits(self):
        self.track()
        self.finish("JOB-1")
        self.commit("finish without a check")
        self.assertEqual(self.stop()["decision"], "block")
        self.gate("run", "JOB-1")
        self.assertEqual(self.stop(), {})

    def test_index_and_objects_stay_untouched(self):
        self.write("new.py", "x = 1\n")
        index = (self.root / ".git/index").read_bytes()
        before = self.git("count-objects")
        self.gate("run", "JOB-1")
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(self.git("count-objects"), before)
        self.assertIn("?? new.py", self.git("status", "--short"))

    def test_real_git_hooks_from_the_printed_setup(self):
        code, text = self.gate("hooks", "git")
        self.assertEqual(code, 0)
        script = "#!/bin/sh" + text.split("#!/bin/sh")[1].split("# .git")[0]
        hook = self.root / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(script.encode("utf8"))
        hook.chmod(0o755)
        self.finish("JOB-1")
        self.git("add", "-A")
        blocked = subprocess.run(["git", "commit", "-qm", "finish"], cwd=self.root, capture_output=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn(b"JOB-1", blocked.stderr)
        self.gate("run", "JOB-1")
        self.git("commit", "-qam", "finish")
        self.assertEqual(self.git("status", "--short"), "")

    def test_printed_hooks_run_as_separate_processes(self):
        self.finish("JOB-1")
        for vendor in GATE["VENDORS"]:
            data = json.loads(self.gate("hooks", vendor)[1])
            events = data["docs-canon-gate"] if vendor == "agy" else data["hooks"]
            handler = events["Stop"][0] if vendor == "agy" else events["Stop"][0]["hooks"][0]
            event = (dict(cwd=str(self.root), conversationId="c", hookEventName="Stop", fullyIdle=True, terminationReason="NO_TOOL_CALL")
                     if vendor == "agy" else dict(cwd=str(self.root), hook_event_name="Stop", session_id="s"))
            result = subprocess.run(handler["command"], shell=True, input=json.dumps(event).encode(), capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(json.loads(result.stdout)["decision"], ("block", "continue"))
        self.assertFalse((self.root / ".claude").exists())

    def test_session_start_lists_documents_and_owners(self):
        event = dict(cwd=str(self.root), hook_event_name="SessionStart", session_id="s")
        text = self.hook("codex", event)["hookSpecificOutput"]["additionalContext"]
        for expected in ("docs/TODO.md", "JOB-1", "개발자"):
            self.assertIn(expected, text)

    def test_board_shows_state_and_reason_without_changing_the_card_stamp(self):
        paths = check.board_paths(self.root, types.SimpleNamespace(todo=None, pending=None, history=[], docs_dir=None, registry=None))
        card = lambda lang="ko": check.board_snapshot(self.root, paths, options=check.language_settings(self.root, paths, override=lang))["cards"][0]
        first = card()
        self.assertEqual(first["verdict"], "UNVERIFIED · 검증 기록 없음")
        self.assertEqual(card("en")["verdict"], "UNVERIFIED · no verification recorded")
        self.gate("run", "JOB-1")
        passed = card()
        self.assertEqual(passed["verdict"], "PASS")
        self.assertEqual(passed["chatStamp"], first["chatStamp"])
        self.write("check.py", "raise SystemExit(1)\n")
        self.gate("run", "JOB-1")
        self.assertIn("FAIL · 필수 검사", card()["verdict"])
        self.write("docs/gate.json", "{")
        self.assertIn("UNVERIFIED", card()["verdict"])
        (self.root / "docs/gate.json").unlink()
        self.assertNotIn("verdict", card())


if __name__ == "__main__":
    unittest.main()
