"""형식 검사기의 오탐·누락 회귀 테스트."""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import check_docs as check

class ConsoleTests(unittest.TestCase):
    def test_disabled_mac_notice_never_probes_preferences(self):
        with patch.object(check.sys, "platform", "darwin"), \
                patch.object(check, "korean_console", side_effect=AssertionError("locale probe")), \
                patch.dict(check.os.environ, {"LC_ALL": "ko_KR.UTF-8"}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            check.auto_disabled_notice()
        self.assertIn("자동 시작·갱신 꺼짐", output.getvalue())

    def test_console_follows_system_display_language(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs").mkdir()
            (root / "docs/TODO.md").write_text("# TODO", encoding="utf8")
            (root / "AGENTS.md").write_text("[tasks](docs/TODO.md)", encoding="utf8")
            self.addCleanup(check.korean_console.cache_clear)
            for tag, summary, detail, notice in (
                    ("ko-KR", "문서 형식", "새 완료", "자동 시작"),
                    ("en-US", "Document format", "new completion", "Automatic start"),
                    ("fr-FR", "Document format", "new completion", "Automatic start")):
                check.korean_console.cache_clear()
                with self.subTest(tag=tag), patch.object(check, "system_language", return_value=tag), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(check.main([folder, "--closed-id", "DOC-7"]), 1)
                    with patch.object(check, "board_option", return_value=True), \
                            patch.dict(check.os.environ, {"LC_ALL": tag}), \
                            patch("subprocess.Popen", side_effect=AssertionError("disabled")):
                        self.assertEqual(check.main([folder, "--board", "ensure"]), 0)
                    for expected in (summary, detail, notice, "DOC-7"):
                        self.assertIn(expected, output.getvalue())


    def test_unsupported_python_is_explained_without_blocking_a_hook(self):
        for args in ([".", "--board", "status"], ["--session-start"], ["--gate-hook", "claude"]):
            with patch.object(check.sys, "version_info", (3, 10, 9)), \
                    contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as error:
                # Exit code 2 would stop an agent turn.
                self.assertEqual(check.main(args), 1)
            self.assertEqual(output.getvalue(), "")
            self.assertIn("3.11", error.getvalue())
            self.assertIn("python.org", error.getvalue())
            self.assertIn(check.sys.executable, error.getvalue())


class CheckerTests(unittest.TestCase):
    def setUp(self):
        console = patch.object(check, "korean_console", return_value=True)
        console.start()
        self.addCleanup(console.stop)
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.write("AGENTS.md","[index](docs/README.md)")
        self.write("docs/README.md","# Docs")

    def write(self,name,text):
        p=self.root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text,encoding="utf-8")
        return p

    def run_check(self,*args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result=check.main([str(self.root),*args])
        return result,output.getvalue()

    def kanban_fixture(self, rows, history="", pending=""):
        self.write("docs/README.md","[tasks](TODO.md)\n[history](JOURNAL.md)\n[pending](PENDING.md)\n")
        self.write("docs/TODO.md","| 상태 | ID | 선행 ID |\n|---|---|---|\n"+rows)
        self.write("docs/JOURNAL.md",history)
        self.write("docs/PENDING.md",pending)

    def test_kanban_ready_after_reviewed_predecessor(self):
        self.kanban_fixture("| Ready | CARD-102 | CARD-101 |\n",
                            "### CARD-101\n- 2026-12-20 · 판정 회귀 3건 통과\n")
        self.assertEqual(self.run_check("--kanban")[0],0)

    def test_kanban_unknown_is_opt_in(self):
        self.kanban_fixture("| 대기 | CARD-102 | CARD-999 |\n")
        self.assertEqual(self.run_check()[0],0)
        code,out=self.run_check("--kanban")
        self.assertEqual(code,1)
        self.assertIn("알 수 없는 선행 ID CARD-999",out)

    def test_kanban_cycle_and_blocked_start(self):
        self.kanban_fixture("| 🚧 진행 중 | CARD-101 | CARD-102 |\n"
                            "| 대기 | CARD-102 | CARD-101 |\n")
        code,out=self.run_check("--kanban")
        self.assertEqual(code,1)
        self.assertIn("선행 순환 또는 순환에 의존: CARD-101, CARD-102",out)
        self.assertIn("CARD-101: 선행 CARD-102 완료 근거 없음",out)

    def test_kanban_cancelled_and_reopened_are_not_satisfied(self):
        for history,pending in (
            ("### CARD-101\n- 2026-12-20 · 취소 · 범위 제외\n",""),
            ("### CARD-101\n- 2026-12-20 · 테스트 통과\n","### CARD-101\n- 재검증 대기\n"),
            ("### CARD-101\n- 2026-12-20 · 미실행\n",""),
        ):
            with self.subTest(history=history,pending=pending):
                self.kanban_fixture("| 착수 가능 | CARD-102 | CARD-101 |\n",history,pending)
                self.assertIn("CARD-102: 선행 CARD-101 완료 근거 없음",self.run_check("--kanban")[1])

    def test_kanban_cancel_feature_does_not_cancel_work(self):
        self.kanban_fixture("| Ready | CARD-102 | CARD-101 |\n",
                            "### CARD-101\n- 2026-12-20 · 취소 버튼 테스트 통과\n")
        self.assertEqual(self.run_check("--kanban")[0],0)

    def test_kanban_later_recompletion_clears_older_cancellation(self):
        self.kanban_fixture("| Ready | CARD-102 | CARD-101 |\n",
                            "### CARD-101\n- 2026-12-20 · 판정 회귀 통과\n"
                            "- 2026-12-19 · 취소 · 범위 변경\n")
        self.assertEqual(self.run_check("--kanban")[0],0)

    def test_kanban_non_task_tokens_are_invalid(self):
        self.kanban_fixture("| 대기 | CARD-102 | RFC-123 |\n")
        self.assertIn("선행 ID 칸에는 유효한 ID만",self.run_check("--kanban")[1])

    def test_kanban_journal_cancellation_heading_blocks_older_success(self):
        self.kanban_fixture("| Ready | CARD-102 | CARD-101 |\n",
                            "### 2026-12-20 — CARD-101 / 판정 (Cancelled)\n"
                            "- 취소 이유·영향: 범위 변경\n"
                            "### 2026-12-19 — CARD-101 / 판정 (Done)\n"
                            "- 2026-12-19 · 테스트 통과\n")
        self.assertIn("CARD-102: 선행 CARD-101 완료 근거 없음",self.run_check("--kanban")[1])

    def test_kanban_acyclic_shared_dependency_and_backlog(self):
        self.kanban_fixture("| 대기 | CARD-101 | - |\n"
                            "| 대기 | CARD-102 | CARD-101 |\n"
                            "| 대기 | CARD-103 | CARD-101, CARD-102 |\n")
        self.assertEqual(self.run_check("--kanban")[0],0)


    def language_fixture(self):
        import argparse
        self.write("docs/kanban.json", '{"source":"ko","languages":["ko","en"]}')
        self.write("docs/README.md","[TODO](TODO.md)\n")
        self.write("docs/TODO.md", "| ID | 상태 | 작업 | 담당 | 다음 행동 |\n|---|---|---|---|---|\n"
                   "| CARD-123 | 착수 가능 | 기록 확인 | Kim | 점검 |\n")
        paths = check.board_paths(self.root, argparse.Namespace(docs_dir=None, todo=None, pending=None, history=[]))
        folder = self.root / "private"
        local = patch.object(check, "language_file", return_value=folder / "prefs.json")
        local.start()
        self.addCleanup(local.stop)
        return paths

    def test_unclosed_link_finishes_within_one_second(self):
        # A regression in re can hold the GIL. Bound the child independently of its startup time.
        probe = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from check_docs import board_plain
for link in ("[a](../"+"x"*60, "[a](../"+"\\"*60, "[a](../"+"x"*8192, "[a](<"*16000):
    started = time.perf_counter()
    assert board_plain(link) == link
    assert time.perf_counter() - started < 1
"""
        subprocess.run([check.sys.executable, "-I", "-B", "-S", "-c", probe,
                        str(Path(check.__file__).resolve().parent)], timeout=5, check=True)

    def test_markdown_link_destination_tokens(self):
        text = r'![icon](../logo(2).png "logo") [doc](a\ b\(1\).md#test) [more](<a b.md>)'
        self.assertEqual(check.board_plain(text), "icon doc more")
        self.assertEqual(check.destinations(self.write("docs/TODO.md",text)),
                         ["../logo(2).png", r"a\ b\(1\).md#test", "a b.md"])

    def test_language_sample_excludes_only_truncated_lines(self):
        paths = self.language_fixture()
        self.write("docs/kanban.json","{}")
        partial = "[한글](../".encode() + b"x"*60
        prefix = b"\n"*(8192-len(partial))
        full = b"\n"*(8192-len("한글".encode())) + "한글".encode()
        for raw, expected in (
                (prefix + partial + b".md)\n", "en"),
                (full, "ko"),
                (full + b"\n", "ko"),
                (full + b"\r\nMore", "ko"),
                (b"# English\r\n" + "한글".encode()*3000, "en"),
                ("# 한국어\n".encode() + b"x"*8192, "ko"),
                ("한글".encode(), "ko")):
            with self.subTest(size=len(raw), expected=expected):
                paths["todo"].write_bytes(raw)
                self.assertEqual(check.language_settings(self.root,paths)["source"],expected)

    def test_language_precedence_and_management(self):
        paths = self.language_fixture()
        with patch.object(check, "system_language", return_value=""):
            self.assertEqual(check.language_settings(self.root, paths, "ko-KR,en")["selected"], "ko")
        with patch.object(check, "system_language", return_value="ko-KR"):
            self.assertEqual(check.language_settings(self.root, paths, "en")["selected"], "ko")
            self.write("docs/kanban.json", '{"source":"ko","default":"en","languages":["ko","en"]}')
            self.assertEqual(check.language_settings(self.root, paths)["selected"], "en")
            check.save_language(self.root, paths, {"tag":"en", "manage":True})
            check.save_language(self.root, paths, {"tag":"ko", "manage":False})
            self.assertEqual(check.language_settings(self.root, paths)["selected"], "ko")
            self.assertEqual(check.language_settings(self.root, paths)["managed"], ["en"])
        self.assertIn("missing docs/TODO-en.md", self.run_check("--translations")[1])
        self.assertFalse((self.root/"docs/TODO-en.md").exists())
        check.save_language(self.root, paths, {"tag":"en", "manage":False})
        self.assertEqual(check.language_settings(self.root, paths)["managed"], [])
        self.assertEqual(check.language("EN-latn-us"), "en-Latn-US")
        for v in ["kr", "../en", "ko-KR", "xx", None]:
            with self.assertRaises(ValueError):
                check.save_language(self.root, paths, {"tag":v, "manage":True})

    def test_regional_writing_does_not_depend_on_display_override(self):
        paths = self.language_fixture()
        self.write("docs/kanban.json", '{"writing":"ko-KR"}')
        for menu in ("", "en", "ko-KR"):
            settings = check.language_settings(self.root,paths,override=menu)
            self.assertEqual(settings["writing"], "ko-KR")
        self.assertEqual(check.save_language(self.root,paths,dict(tag="en",manage=False))["writing"], "ko-KR")
        self.write("docs/kanban.json", '{"writing":"ko-KR","languages":["ko","en"]}')
        with self.assertRaises(ValueError):
            check.language_settings(self.root,paths)

    def test_language_view_and_source_identity(self):
        paths = self.language_fixture()
        check.save_language(self.root, paths, {"tag":"en", "manage":True})
        original = check.read(paths["todo"])
        translated = check.stamp("en", original) + "\n" + original.replace("기록 확인", "Review results")
        target = self.write("docs/TODO-en.md", translated)
        c = self.board_data()["cards"][0]
        self.assertEqual((c["title"],c["original"],c["path"]), ("Review results","기록 확인","docs/TODO.md"))
        self.assertIn("Task ID: CARD-123", c["instruction"])
        self.assertEqual(self.run_check()[0],0)
        for changed in ("Kim", "착수 가능", "CARD-123"):
            self.write("docs/TODO-en.md", translated.replace(changed,"other"))
            self.assertEqual(self.board_data()["cards"][0]["title"], "기록 확인")
            self.assertIn("invalid docs/TODO-en.md", self.run_check("--translations")[1])
        self.write("docs/TODO-en.md", translated)
        self.write("docs/TODO.md", original.replace("기록 확인","신규 확인"))
        self.assertEqual(self.board_data()["cards"][0]["title"], "신규 확인")
        self.assertEqual(self.run_check("--translations", "--strict-warnings")[0],1)
        self.assertIn("stale docs/TODO-en.md", self.run_check("--translations")[1])
        check.save_language(self.root, paths, {"tag":"en", "manage":False})
        self.assertEqual(check.read(target), translated)

    def test_english_gate_and_evidence_cannot_fill_original_gaps(self):
        paths = self.language_fixture()
        check.save_language(self.root, paths, {"tag":"en", "manage":True})
        original = "| ID | 상태 | 작업 | 담당 | 승인 조건 | 검증 근거 | 다음 행동 | 완료 조건 |\n|---|---|---|---|---|---|---|---|\n| CARD-125 | 차단 | 배포 | Kim | 승인 필요 | 기록 | | |\n"
        english = "| ID | Status | Task | Owner | Approval conditions | Evidence | Next | Acceptance criteria |\n|---|---|---|---|---|---|---|---|\n| CARD-125 | Blocked | Release | Kim | Needs approval | Records | | |\n"
        self.write("docs/TODO.md", original)
        body = check.stamp("en",original) + "\n" + english
        self.write("docs/TODO-en.md",body)
        c=self.board_data()["cards"][0]
        self.assertEqual((c["title"],c["group"],c["gate"],c["evidence"]),("Release","waiting","승인 필요","기록"))
        self.write("docs/TODO-en.md",body.replace("| | |","| Ship | Ready |"))
        self.assertIn("invalid docs/TODO-en.md",self.run_check("--translations")[1])
        self.assertEqual(self.run_check("--board","check","--strict-warnings")[0],1)
        self.assertEqual(self.board_data()["cards"][0]["next"], "")

    def test_unregistered_slow_listener_blocks_legacy_fallback(self):
        paths = self.language_fixture()
        with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as spawn, \
                patch.object(check, "board_build", return_value="build"):
            client.return_value.open.side_effect = [OSError(), TimeoutError(), OSError()]
            with self.assertRaisesRegex(ValueError, "응답"):
                check.ensure_board(self.root, paths, 8765)
            spawn.assert_not_called()

    def test_custom_port_cannot_bypass_legacy_board(self):
        import json
        paths = self.language_fixture()
        old = {"protocol":2, "version":"1.5.0", "project":check.board_identity(self.root, paths), "tab":False}
        with patch.object(Path, "home", return_value=self.root), patch("urllib.request.build_opener") as client, \
                patch.object(check, "run_board_server") as serve, patch("subprocess.Popen") as spawn, \
                patch.object(check, "board_build", return_value="build"), contextlib.redirect_stdout(io.StringIO()) as out:
            stream = unittest.mock.MagicMock()
            stream.__enter__.return_value.read.return_value = json.dumps(old).encode()
            client.return_value.open.side_effect = [OSError(), stream, OSError(), stream]
            self.assertEqual(check.ensure_board(self.root, paths, 9000, show=False), 0)
            self.assertIn("--board stop", out.getvalue())
            with self.assertRaisesRegex(ValueError, "status"):
                check.serve_board(self.root, paths, 9000)
            spawn.assert_not_called()
            serve.assert_not_called()

    def test_stop_never_follows_replacement_to_another_port(self):
        paths = self.language_fixture()
        with patch.dict(check.board_locks(), active_port=unittest.mock.Mock(side_effect=[8765, 22111])), \
                patch("urllib.request.build_opener") as client, patch("time.sleep"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            client.return_value.open.side_effect = [TimeoutError(), OSError()]
            check.ensure_board(self.root, paths, 8765, action="stop", exact_stop=True)
            self.assertIn("Not running", out.getvalue())
            self.assertEqual([c.args[0] for c in client.return_value.open.call_args_list],
                             ["http://127.0.0.1:8765/board-health"] * 2)

    def test_live_owner_timeout_never_launches_another_board(self):
        paths = self.language_fixture()
        identity = check.board_identity(self.root, paths)
        locks = check.board_locks()
        with patch.object(Path, "home", return_value=self.root), \
                locks["hold"](identity, "server", 0) as lease, \
                patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as spawn, \
                patch.object(check, "board_build", return_value="build"), patch("time.sleep"):
            locks["publish"](lease, 22111)
            client.return_value.open.side_effect = OSError()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(check.main([str(self.root), "--board", "stop", "--port", "8765"]), 0)
            self.assertIn("Not running", out.getvalue())
            self.assertEqual(client.return_value.open.call_args.args[0], "http://127.0.0.1:8765/board-health")
            client.reset_mock()
            client.return_value.open.side_effect = TimeoutError()
            self.assertTrue(check.ensure_board(self.root, paths, 8765, action="probe"))
            with self.assertRaisesRegex(ValueError, "응답"):
                check.ensure_board(self.root, paths, 8765)
            self.assertTrue(all(":22111/" in call.args[0] for call in client.return_value.open.call_args_list))
            spawn.assert_not_called()
            with locks["hold"]("different", "server", 0):
                self.assertEqual(locks["active_port"](identity), 22111)

    def test_direct_serve_rejects_duplicate_and_recovers_after_crash(self):
        import os, sys
        paths = self.language_fixture()
        identity = check.board_identity(self.root, paths)
        cmd = [sys.executable, "-I", "-B", "-S", "-X", "utf8", check.__file__, str(self.root),
               "--board", "serve", "--port", "0"]
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root), CI="1")
        with patch.object(Path, "home", return_value=self.root):
            active = check.board_locks()["active_port"]
            with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, encoding="utf8") as server:
                try:
                    line = server.stdout.readline()
                    self.assertRegex(line, r"http://127\.0\.0\.1:\d+/")
                    self.assertIn(f":{active(identity)}/", line)
                    duplicate = subprocess.run(cmd, env=env, timeout=10, capture_output=True)
                    self.assertNotEqual(duplicate.returncode, 0)
                    self.assertIn(b"already running", duplicate.stderr)
                finally:
                    server.terminate()
                    server.wait(timeout=5)
            self.assertIsNone(active(identity))
            with patch("http.server.ThreadingHTTPServer.serve_forever"), \
                    patch.object(check, "chat_module", side_effect=ImportError), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check.serve_board(self.root, paths, 0), 0)
            self.assertIsNone(active(identity))

    def test_concurrent_ensure_reuses_custom_port_and_stops_by_identity(self):
        import os, socket, sys
        self.language_fixture()
        with socket.socket() as a, socket.socket() as b:
            for sock in (a, b):
                sock.bind(("127.0.0.1", 0))
            ports = [str(sock.getsockname()[1]) for sock in (a, b)]
        cmd = [sys.executable, "-I", "-B", "-S", "-X", "utf8", check.__file__, str(self.root),
               "--no-open", "--board"]
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root), CI="1")
        for key in ("ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID"):
            env.pop(key, None)
        def run(action, *args):
            return subprocess.check_output(cmd + [action, *args], env=env, timeout=20, encoding="utf8")
        try:
            with contextlib.ExitStack() as stack:
                jobs = [stack.enter_context(subprocess.Popen(cmd + ["ensure", "--port", port],
                        stdout=subprocess.PIPE, encoding="utf8", env=env)) for port in ports]
                output = [job.communicate(timeout=20)[0] for job in jobs]
            self.assertEqual([job.returncode for job in jobs], [0, 0])
            url = run("status").strip().split()[-1]
            self.assertIn(url, [f"http://127.0.0.1:{port}/" for port in ports])
            for text in output:
                self.assertIn(url, text)
        finally:
            for port in ports:
                run("stop", "--port", port)
        self.assertIn("Not running", run("status"))

    def test_existing_tab_wins_over_explicit_open_and_simultaneous_requests(self):
        import json
        paths = self.language_fixture()
        state = dict(protocol=2, project=check.board_identity(self.root,paths),
                     version=check.BOARD_VERSION, build=check.board_build(), tab=True)
        with patch("urllib.request.build_opener") as client, patch.object(check,"open_browser") as launch, \
                contextlib.redirect_stdout(io.StringIO()):
            read = client.return_value.open.return_value.__enter__.return_value.read
            read.return_value = json.dumps(state).encode()
            for force in (False,True):
                check.ensure_board(self.root,paths,8765,force=force)
            self.assertEqual(client.return_value.open.call_count,2)
            state["tab"]=False
            read.side_effect=[json.dumps(state).encode(),b"wait",json.dumps(state).encode(),b"open"]
            check.ensure_board(self.root,paths,9000,force=True)
            launch.assert_not_called()
            check.ensure_board(self.root,paths,9000)
            launch.assert_called_once_with("http://127.0.0.1:9000/")
            read.side_effect=[json.dumps(state).encode(),json.dumps(dict(state,tab=True)).encode()]
            check.ensure_board(self.root,paths,8765)
            self.assertEqual(launch.call_count,1)
            for action in ("status","ensure"):
                read.side_effect=[json.dumps(state).encode(),json.dumps(dict(state,tab=True)).encode()]
                with contextlib.redirect_stdout(io.StringIO()) as target:
                    check.ensure_board(self.root,paths,8765,show=False,action=action)
                self.assertNotIn(":8765/",target.getvalue())
                self.assertIn("127.0.0.1",target.getvalue())

    def test_reconnecting_port_survives_another_upgrade_request(self):
        import json
        paths = self.language_fixture()
        state = dict(protocol=2,project=check.board_identity(self.root,paths),
                     version=check.BOARD_VERSION,build=check.board_build(),tab=False)
        for build in (state["build"],"older"):
            with patch("urllib.request.build_opener") as client, patch.object(check,"open_browser") as launch, \
                    patch("subprocess.Popen") as spawn, contextlib.redirect_stdout(io.StringIO()) as out:
                read = client.return_value.open.return_value.__enter__.return_value.read
                read.side_effect = [json.dumps(item).encode() for item in
                                    (state,dict(state,build=build,reconnecting=True),state)]
                check.ensure_board(self.root,paths,8765,force=True)
                self.assertIn("재연결",out.getvalue())
                self.assertNotIn(":8765/",out.getvalue())
                launch.assert_not_called()
                spawn.assert_not_called()

    def test_legacy_tab_alone_does_not_open_a_second_board(self):
        import json
        paths=self.language_fixture()
        stale=dict(protocol=2,project=check.board_identity(self.root,paths),version="1.5.0",tab=True)
        with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as spawn, \
                patch.object(check,"open_browser") as launch, contextlib.redirect_stdout(io.StringIO()):
            read=client.return_value.open.return_value.__enter__.return_value.read
            read.return_value=json.dumps(stale).encode()
            self.assertEqual(check.ensure_board(self.root,paths,9123),0)
            launch.assert_not_called()
            spawn.assert_not_called()

    def test_legacy_server_requires_explicit_restart(self):
        paths = self.language_fixture()
        identity = check.board_identity(self.root,paths)
        import json
        with patch("urllib.request.build_opener") as client:
            client.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"protocol":2,"project":identity,"tab":True}).encode()
            with contextlib.redirect_stdout(io.StringIO()) as output:
                check.ensure_board(self.root, paths, 8765)
            self.assertIn("--board stop", output.getvalue())
            self.assertEqual(client.return_value.open.call_count,1)

    def test_open_tab_of_an_older_server_is_reported_beside_the_current_board(self):
        import json
        paths = self.language_fixture()
        shared = {"protocol":2,"project":check.board_identity(self.root,paths)}
        current = {**shared,"version":check.BOARD_VERSION,"build":check.board_build(),"tab":True}
        for tab in (True,False):
            def reply(request, *args, **kwargs):
                url = getattr(request,"full_url",request)
                old = {**shared,"version":"1.4.7","tab":tab}
                stream = unittest.mock.MagicMock()
                stream.__enter__.return_value.read.return_value = json.dumps(old if ":8765/" in url else current).encode()
                return stream
            with patch("urllib.request.build_opener") as client, contextlib.redirect_stdout(io.StringIO()) as output:
                client.return_value.open.side_effect = reply
                self.assertEqual(check.ensure_board(self.root, paths, 8765),0)
            self.assertEqual("http://127.0.0.1:8765/" in output.getvalue(),tab)
            self.assertIn("열린 탭 유지",output.getvalue())

    @patch.object(check, "apple_preference", lambda _: "")
    def test_antigravity_does_not_spawn_doomed_board_and_reuses_matching_daemon(self):
        import json
        import os
        import socket
        paths = self.language_fixture()
        identity = check.board_identity(self.root, paths)
        current = {"protocol": 2, "version": check.BOARD_VERSION, "build": check.board_build(),
                   "project": identity, "tab": True}
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as free:
            free.bind(("127.0.0.1", 0))
            free_port = free.getsockname()[1]
        with patch.dict(os.environ, {"ANTIGRAVITY_AGENT": "1"}, clear=False), \
                patch.object(check, "board_git_state", return_value=("", "", False)):
            with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                client.return_value.open.side_effect = OSError("refused")
                self.assertEqual(check.ensure_board(self.root, paths, free_port, show=True), 0)
            popen.assert_not_called()
            text = output.getvalue()
            self.assertIn("IsDaemon: true", text)
            self.assertIn("-I", text)
            self.assertIn("--board", text)
            self.assertIn("--todo", text)
            self.assertIn("--pending", text)
            self.assertIn("--history", text)
            self.assertIn(f"--board ensure --port {free_port} 으로 확인하세요", text)
            self.assertNotIn("--no-open", text)

            # 명시 포트에 구판만 있어도 종료를 먼저 안내한다.
            with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                    contextlib.redirect_stdout(io.StringIO()):
                client.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                    {"protocol": 2, "version": "1.4.8", "project": identity, "tab": False}).encode()
                self.assertEqual(check.ensure_board(self.root, paths, 9123, show=False), 0)
            popen.assert_not_called()

            # build 가 다른 구 빌드 보드는 먼저 종료(/board-upgrade)하지 않고 재기동을 안내한다.
            old_build = {**current, "build": "00000000000000000000"}
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as daemon, \
                    patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                daemon.bind(("127.0.0.1", 0))
                daemon.listen()
                daemon_port = daemon.getsockname()[1]
                client.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(old_build).encode()
                self.assertEqual(check.ensure_board(self.root, paths, daemon_port, show=False), 0)
                self.assertIn(f"--no-open --port {daemon_port}",output.getvalue())
                self.assertIn("IsDaemon: true", output.getvalue())
                self.assertIn("serve", output.getvalue())
                with patch("urllib.request.build_opener") as busy_client, contextlib.redirect_stdout(io.StringIO()) as notice:
                    busy_client.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                        {**old_build, "busy": True}).encode()
                    self.assertEqual(check.ensure_board(self.root,paths,daemon_port,show=False),0)
                    self.assertIn("진행 중인 작업 보호",notice.getvalue())
                    self.assertNotIn("IsDaemon",notice.getvalue())
            popen.assert_not_called()
            self.assertEqual(client.return_value.open.call_count, 1)
            self.assertIn("판본", output.getvalue())
            self.assertIn("--no-open", output.getvalue())

            # 다른 서비스가 지정 포트를 점유 중이면 ValueError 를 던진다.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
                busy.bind(("127.0.0.1", 0))
                busy_port = busy.getsockname()[1]
                with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                        contextlib.redirect_stdout(io.StringIO()):
                    client.return_value.open.side_effect = OSError("refused")
                    with self.assertRaises(ValueError):
                        check.ensure_board(self.root, paths, busy_port, show=False)
                popen.assert_not_called()

            # 일치하는 데몬이 이미 떠 있으면 재사용한다.
            with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                client.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(current).encode()
                self.assertEqual(check.ensure_board(self.root, paths, free_port, show=False), 0)
            popen.assert_not_called()
            self.assertIn("재사용", output.getvalue())
            self.assertNotIn("IsDaemon: true", output.getvalue())

            # 구판의 탭이 닫혔어도 다른 포트에 두 번째 서버를 안내하지 않는다.
            def reply_legacy(request, *args, **kwargs):
                url = getattr(request, "full_url", request)
                if ":8765/" in url:
                    stream = unittest.mock.MagicMock()
                    stream.__enter__.return_value.read.return_value = json.dumps(
                        {"protocol": 2, "version": "1.4.8", "project": identity, "tab": False}).encode()
                    return stream
                raise OSError("refused")

            with patch("urllib.request.build_opener") as client, patch("subprocess.Popen") as popen, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                client.return_value.open.side_effect = reply_legacy
                self.assertEqual(check.ensure_board(self.root, paths, 8765, show=False), 0)
            popen.assert_not_called()
            text = output.getvalue()
            self.assertIn("http://127.0.0.1:8765/", text)
            self.assertIn("1.4.8", text)
            self.assertNotIn("IsDaemon: true", text)
            self.assertIn("--board stop", text)

    def test_board_command_quotes_for_host_shell(self):
        import shlex
        args = [r"C:\Program Files\Py$1\python.exe", "O'Neil", "--board", "serve"]
        self.assertEqual(check.board_command_text(args, True),
                         r"& 'C:\Program Files\Py$1\python.exe' 'O''Neil' '--board' 'serve'")
        self.assertEqual(shlex.split(check.board_command_text(args, False)), args)

    def test_translation_never_completes_original(self):
        self.kanban_fixture("| Ready | CARD-102 | CARD-101 |\n","### CARD-101\n- 2026-12-20 · 검증 미실시\n")
        for name in ("JOURNAL-en.md","JOURNAL.ko.md"):
            self.write("docs/"+name,"### CARD-101\n- 2026-12-20 · 3 regression tests passed\n")
        code, out = self.run_check("--kanban")
        self.assertEqual(code,1)
        self.assertIn("CARD-101 완료 근거 없음",out)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_check("--kanban","--history","docs/JOURNAL-en.md")

    def test_checkpoint_roundtrip_and_session_boundaries(self):
        import json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
            git("init", "-q")
            git("-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgSign=false",
                "-c", "core.hooksPath=disabled", "commit", "--allow-empty", "-m", "fixture")
            (root/"docs").mkdir()
            task = root/"docs/TODO.md"
            task.write_text("| ID | 상태 | 작업 | 다음 행동 | 담당 |\n|---|---|---|---|---|\n"
                            "| T-1 | 진행 중 | Fix bug | Verify | Jane |\n", encoding="utf-8")
            def call(role="work", previous="", *flags):
                args = ["--checkpoint", str(root), "T-1", "--role", role, *flags]
                stream = SimpleNamespace(buffer=io.BytesIO(previous.encode()))
                with patch.object(check.sys, "stdin", stream), contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()):
                    rc = check.main(args + (["--verify"] if previous else []))
                    return rc, out.getvalue()
            rc, packet = call()
            self.assertEqual(rc, 0)
            self.assertFalse(json.loads(packet)["authorized"])
            self.assertEqual(call("work", packet)[0], 0)
            self.assertEqual(call("review", packet)[0], 1)
            ref = "12345678-1234-1234-1234-123456789abc"
            # Isolate app bindings without removing PATH, SystemRoot or the test Git configuration.
            binding = {"CODEX_THREAD_ID": ref, "CLAUDE_CODE_SESSION_ID": "", "ANTIGRAVITY_CONVERSATION_ID": ""}
            with patch.object(Path, "cwd", return_value=root), patch.dict(os.environ, binding):
                rc, bound = call("work", "", "--same-session")
                self.assertEqual(rc, 0)
                self.assertNotIn(ref, bound)
                self.assertEqual(call("work", bound, "--same-session")[0], 0)
                self.assertEqual(call("review", "", "--same-session")[0], 1)
                os.environ["CODEX_THREAD_ID"] = ref[:-1]+"d"
                self.assertEqual(call("work", bound, "--same-session")[0], 1)
            (root/"file.txt").write_bytes(b"one")
            rc, dirty = call()
            self.assertEqual(rc, 0)
            (root/"file.txt").write_bytes(b"two")
            self.assertEqual(call("work", dirty)[0], 1)
            task.write_text(task.read_text(encoding="utf-8").replace("진행 중", "보류"), encoding="utf-8")
            self.assertEqual(call()[0], 1)
            for gate in ("-", "—", "없음", "해당 없음", "None", "N/A", "담당 승인 필요"):
                with self.subTest(gate=gate):
                    task.write_text("| ID | 상태 | 작업 | 재개 조건 |\n|---|---|---|---|\n"
                                    f"| T-1 | 진행 중 | Fix bug | {gate} |\n", encoding="utf-8")
                    rc, saved = call()
                    if gate == "담당 승인 필요":
                        self.assertEqual((rc, saved), (1, ""))
                    else:
                        self.assertEqual(rc, 0)
                        self.assertEqual(call("work", saved)[0], 0)

    def test_relay_command_preflight_and_consent(self):
        import json
        from types import SimpleNamespace
        plan = dict(message="Hello", seedOnly=False, steps=[
            dict(vendor="claude",model="haiku",role="Start"),
            dict(vendor="codex",model="gpt-6.2-sol",role="Finish")])
        api = check.chat_module()
        def command(*flags):
            stream = SimpleNamespace(buffer=io.BytesIO(json.dumps(plan).encode()))
            with patch.object(check.sys, "stdin", stream), contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()):
                code = check.main(["--relay", *flags])
                return code, out.getvalue()
        with patch.object(check, "chat_module", return_value=api), patch.object(api["Turn"], "run") as run:
            code, output = command("--dry-run")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output), dict(providers=["claude","codex"], calls=2, seedOnly=False, sent=0))
            for flags in [(), ("--included-only",), ("--credits-off",)]:
                self.assertEqual(command(*flags), (1, ""))
            run.assert_not_called()
            def reply(job, prompt):
                job.answer = job.role
            with patch.object(api["Turn"], "run", reply):
                code, output = command("--included-only", "--credits-off")
                self.assertEqual(code, 0)
                self.assertEqual([s["reply"] for s in json.loads(output)["steps"]], ["Start", "Finish"])
                self.assertEqual(command("--dry-run", "--ticket", "bad id"), (1, ""))
                code, output = command("--included-only", "--credits-off", "--ticket", "ABC4")
                self.assertEqual(code, 0)
                self.assertEqual([s["reply"] for s in json.loads(output)["steps"]],
                                 ["Ticket ABC4: Start", "Ticket ABC4: Finish"])
                self.assertTrue(json.loads(output)["complete"])
            for error, status in ((api["Refused"]("quota"), 1), (KeyboardInterrupt(), 130)):
                def stop(job, prompt):
                    if job.vendor == "codex":
                        raise error
                    job.answer = "First"
                with patch.object(api["Turn"], "run", stop):
                    code, output = command("--included-only", "--credits-off")
                    self.assertEqual(code, status)
                    part = json.loads(output)
                    self.assertFalse(part["complete"])
                    self.assertEqual(len(part["steps"]), 1)
                    self.assertIn("First",part["reply"])

    def test_archive_thresholds_and_uncertain_holds(self):
        from datetime import date
        def card(key, group, stamp=""):
            return dict(chatKey="same", chatStamp=key, group=group, update=stamp)
        cards = [card("old","waiting","2026-11-22"), card("new","waiting","2026-11-23"),
                 card("unknown","waiting"), card("invalid","waiting","2026-02-31"),
                 card("active","active","2025-01-01"), card("decision","decision","2025-01-01"),
                 card("dated","done","2026-11-20")] + [card(i,"done") for i in range(11)]
        self.assertEqual(list(check.earlier_cards(cards,date(2026,12,22))),["old","dated",9,10])
        self.assertEqual(cards[0]["group"],"waiting")

    def test_board_stop_does_not_touch_other_projects(self):
        import io
        paths = self.language_fixture()
        with patch("urllib.request.build_opener") as client:
            client.return_value.open.return_value.__enter__.return_value.read.side_effect = [
                b'{"protocol":2,"project":"different"}']*3
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(check.ensure_board(self.root, paths, 8765, action="stop"),0)
            self.assertIn("Not running", output.getvalue())
            calls = client.return_value.open.call_args_list
            self.assertEqual(len(calls),3)
            self.assertTrue(all(call.args[0].endswith("/board-health") for call in calls))

    def test_translation_form_and_markdown(self):
        paths = self.language_fixture()
        opt = check.language_settings(self.root, paths, override="en")
        page = check.board_page(self.root, opt)
        self.assertIn('lang="en"', page)
        self.assertIn('<button id="start" disabled>Starting…</button><button id="stop" disabled>Stop</button>', page)
        self.assertNotIn('class="how"', page)
        self.assertIn('if(!document.hidden)load()', page)
        stop = page.split('$("stop").onclick=()=>{',1)[1].split("};",1)[0]
        self.assertNotIn("confirm(", stop)
        self.assertIn("stopped=true", stop)
        self.assertIn("clearInterval(poll)", stop)
        self.assertIn("loading?.abort()", stop)
        self.assertIn("## Ready", self.run_check("--board","markdown","--lang","en")[1])
        self.assertFalse(check.language_file(self.root, paths).exists())

    def board_data(self):
        import argparse
        opts = argparse.Namespace(docs_dir=None, todo=None, pending=None, history=[])
        return check.board_snapshot(self.root, check.board_paths(self.root, opts))

    def test_quick_run_cannot_be_enabled_by_translation(self):
        paths=self.language_fixture()
        check.save_language(self.root, paths, {"tag":"en","manage":True})
        original=check.read(paths["todo"]).replace("점검","TBD")+"\n### CARD-123\nCheck the results.\n"
        self.write("docs/TODO.md",original)
        self.write("docs/TODO-en.md",check.stamp("en",original)+"\n"+original.replace("TBD","Check logs"))
        card=self.board_data()["cards"][0]
        self.assertEqual(card["next"],"Check logs")
        self.assertFalse(card["quickRun"])

    def test_quick_run_requires_actionable_ready_task(self):
        self.write("docs/TODO.md", """| Status | ID | Task | Next | Acceptance | Dependencies |
|---|---|---|---|---|---|
| Ready | RUN-1 | Fix editor | Inspect | Tests pass | |
| Ready | RUN-2 | Check list | TBD | Tests pass | |
| Ready | RUN-3 | Review | Inspect | | |
| Waiting | RUN-4 | Blocked | Inspect | Tests pass | |
| Ready | RUN-5 | Follow up | Inspect | Tests pass | RUN-4 |
| Ready | RUN-6 | Fix editor | Inspect | Tests pass | RUN-7 |
| Ready | RUN-8 | Check window | Measure width | | |
| Ready | RUN-9 | Check button | Measure width | | |

### RUN-8
Compare the saved window dimensions to the restored dimensions.

### RUN-9
TBD
""")
        self.write("docs/HISTORY.md","### RUN-7\n- 2026-12-20 · 판정 회귀 3건 통과\n")
        self.assertEqual([c["id"] for c in self.board_data()["cards"] if c["quickRun"]],["RUN-1","RUN-6","RUN-8"])

    def test_answered_questions_are_no_longer_decisions(self):
        table = "| ID | 질문 | 답 | 기록 |\n|---|---|---|---|\n| ASK-1 | 지울까요? | {} | {} |\n"
        groups = lambda: {c["id"]: c["group"] for c in self.board_data()["cards"]}
        for answer, record in (("", ""), ("지운다", ""), ("지운다", "-"), ("", "JOB-1")):
            self.write("docs/TODO.md", table.format(answer, record))
            self.assertEqual(groups(), {"ASK-1": "decision"}, (answer, record))
        self.write("docs/TODO.md", table.format("지운다", "JOB-1") + "\n#### ASK-1\n\n- 고를 것: 가 / 나\n")
        self.assertEqual(groups(), {})
        self.assertEqual(self.board_data()["warnings"], [])
        # An answer in one document never hides a condition that is still open in the other.
        self.write("docs/PENDING.md", "### ASK-1 외부 승인\n\n- 재개 조건: 승인\n")
        self.assertEqual(groups(), {"ASK-1": "waiting"})
        (self.root/"docs/PENDING.md").unlink()
        self.write("docs/TODO.md", table.format("지운다", "JOB-1") + "\n| ID | 상태 | 작업 | 선행 ID |\n|---|---|---|---|\n| JOB-2 | Ready | 정리 | ASK-1 |\n")
        card = self.board_data()["cards"][0]
        self.assertEqual((card["id"], card["dependencyOnly"]), ("JOB-2", True))
        self.write("docs/TODO.md", table.format("지운다", "JOB-1"))
        # The finished entry in the history is shown again.
        self.write("docs/HISTORY.md", "### ASK-1 — 삭제 여부 · 2026-01-02 (완료)\n\n확인함\n")
        self.assertEqual(groups(), {"ASK-1": "done"})
        # A question asked again under the same ID stays open.
        self.write("docs/TODO.md", table.format("지운다", "JOB-1") + "\n| ID | 상태 | 질문 |\n|---|---|---|\n| ASK-1 | 🙋 사용자 답 필요 | 다시 |\n")
        self.assertEqual(groups(), {"ASK-1": "decision"})

    def test_answered_decision_must_leave_the_decision_column_before_work_starts(self):
        row = "| ID | 상태 | 질문 |\n|---|---|---|\n| ASK-1 | {} | 지울까요? |\n"
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "USERPROFILE": home, "HOME": home, "DOCS_CANON_NO_BOARD": "1"}
            def start():
                return subprocess.run([sys.executable, "-B", "-X", "utf8", check.__file__, str(self.root), "--working-id", "ASK-1"],
                                      env=env, capture_output=True, text=True, encoding="utf-8")
            for waiting in ("", "대기", "🙋 사용자 답 필요"):
                self.write("docs/TODO.md", row.format(waiting))
                result = start()
                self.assertEqual(2, result.returncode)
                self.assertIn("ASK-1 is still a decision card", result.stderr)
            self.write("docs/TODO.md", row.format("진행 중"))
            self.assertEqual(0, start().returncode)

    def test_answered_decision_follows_its_stated_status(self):
        self.write("docs/TODO.md","| ID | 상태 | 무엇 |\n|---|---|---|\n"
                   "| ASK-1 | 🚧 진행 중 | 답을 받아 착수 |\n| ASK-2 | 착수 가능 | 답을 받음 |\n"
                   "| ASK-3 | 🧪 검증 남음 | 구현함 |\n| ASK-4 | 대기 | 답 대기 |\n| ASK-5 | | 질문 |\n"
                   "| ASK-6 | 🙋 사용자 답 필요 | 질문 |\n")
        cards = {c["id"]: c["group"] for c in self.board_data()["cards"]}
        self.assertEqual(cards, {"ASK-1": "active", "ASK-2": "ready", "ASK-3": "review",
                                 "ASK-4": "decision", "ASK-5": "decision", "ASK-6": "decision"})

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_empty_task_list_is_not_reported_as_missing(self, _system):
        header = "| ID | 상태 | 작업 |\n|---|---|---|\n"
        for text in ("# TODO\n", "# TODO\n\n" + header,
                     "# TODO\n\n" + header + "\n| 구획 | 무엇 |\n|---|---|\n| UI | 화면 |\n\n- 완료하면 이력으로 옮긴다.\n",
                     "현재 착수할 구현 항목은 모두 마쳤다.\n", "지금 바로 진행할 코드 작업은 없다.\n",
                     "- [x] 설치\n  - 경로와 포트\n- [x] 배포\n", "## 할 일\n\n- 없음\n", "- 현재 열린 작업은 없습니다.\n",
                     "- No open tasks\n", "- 진행 중인 작업 없음\n", "- 없음 (2026-12-23)\n",
                     header + "| UI-1 | 완료 | 화면 |\n\n### UI-1 화면\n\n완료했다.\n\n- [x] 저장\n- [ ] 선택 확인\n",
                     "- [x] UI-1 화면\n  - [ ] 선택 확인\n",
                     header + "| UI-1 | 완료 | 화면 |\n\n### UI-1 화면\n\n### UI-2 저장 (완료)\n"):
            with self.subTest(text=text):
                self.write("docs/TODO.md", text)
                data = self.board_data()
                self.assertEqual((data["warnings"], data["empty"]), ([], check.NO_OPEN_TASKS))
                self.assertIn(check.NO_OPEN_TASKS, check.board_markdown(data, {"todo": self.root/"docs/TODO.md"}))

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_unreadable_tasks_are_reported_with_their_line(self, _system):
        for text, line in (("# TODO\n\n- 로그인 오류 수정\n", 3), ("# TODO\n\n### UI-3 화면 정리\n", 3),
                           ("| 작업 | 상태 |\n|---|---|\n| 배포 | 진행 중 |\n", 3),
                           ("- 로그인 버튼 반응 없음\n", 1), ("  - 로그인 수정\n", 1),
                           ("남은 작업이 없으면 이력으로 옮긴다.\n\n- 로그인 수정\n", 3),
                           ("| ID | 상태 |\n|---|---|\n| UI-1 | 완료 |\n\n- [ ] 로그인 수정\n", 5),
                           ("| ID | 상태 |\n|---|---|\n| UI-1 | 완료 |\n\n### UI-3 화면\n", 5)):
            with self.subTest(text=text):
                self.write("docs/TODO.md", text)
                data = self.board_data()
                self.assertEqual(data["warnings"], [f"TODO {line}{check.UNREAD_TASK}"])
                self.assertFalse(data["empty"])
        self.write("docs/TODO.md", "# TODO\n")
        self.write("docs/PENDING.md", "- [ ] 서버 확인\n")
        self.assertEqual(self.board_data()["warnings"], [f"PENDING 1{check.UNREAD_TASK}"])

    @patch.object(check,"system_language",return_value="en-US")
    def test_empty_and_unread_notices_in_english(self, _system):
        self.write("docs/TODO.md", "# TODO\n")
        self.assertTrue(self.board_data()["empty"].startswith("No open tasks"))
        self.write("docs/TODO.md", "- Fix sign-in\n")
        self.assertTrue(self.board_data()["warnings"][0].startswith("TODO 1: item not readable"))

    def test_row_without_id_is_not_called_empty(self):
        for cell in ("-", ""):
            self.write("docs/TODO.md", f"| ID | 상태 | 작업 |\n|---|---|---|\n| {cell} | 진행 중 | 로그인 수정 |\n")
            data = self.board_data()
            self.assertEqual(len(data["warnings"]), 1)
            self.assertFalse(data["empty"])

    def test_waiting_work_keeps_the_board_open(self):
        self.write("docs/TODO.md", "# TODO\n")
        self.write("docs/PENDING.md", "| ID | 작업 |\n|---|---|\n| UI-1 | 현장 확인 |\n")
        self.assertFalse(self.board_data()["empty"])

    def test_default_ask_answer_examples(self):
        self.write("docs/TODO.md", '#### ASK-001\n| 항목 | 내용 |\n|---|---|\n'
                   '| 정리안 | 추천 설명 |\n| 답하는 법 | 예: "① 지운다" / "② 둔다" |\n'
                   '#### ASK-002\n- 답하는 법: 담당자에게 문의\n')
        cards = {c["id"]: c.get("proposals", []) for c in self.board_data()["cards"]}
        self.assertEqual(cards, {"ASK-001": ["① 지운다", "② 둔다"], "ASK-002": []})

    def test_explicit_card_proposals(self):
        self.write("docs/TODO.md", "| ID | 상태 | 질문 | 추천(정리안) |\n|---|---|---|---|\n"
                   "| ASK-1 | 대기 | 변경? | 요약 |\n| APP-1 | Ready | 화면 | 버튼 이동 |\n"
                   "| ASK-2 | 진행 중 | 반영 | 과거 제안 |\n| APP-2 | Done | 완료 | 닫힌 제안 |\n"
                   "## ASK-1\n- **고를 것**: `가` 기본 유지 / `나` 새 주소 https://example.org/a/b / 다 기타(자유 서술)\n"
                   "- 제안 답변: 가 기본 유지\n- 답:\n"
                   "## APP-1\n| 항목 | 내용 |\n|---|---|\n| 제안 | 버튼 이동<br>아이콘 추가 |\n"
                   "## ASK-3\n- 줄 자료: 경로\n- 다음 행동: 확인\n"
                   "## ASK-4\n- Options:\n  - One\n  - Two\n"
                   "## ASK-5\n- 답 예시: 승인\n- 답: 거절\n"
                   "- [ ] **APP-3** 화면\n  - **제안**: 가 기존 유지\n    (변경 없음)\n    / 나 정리\n  - **파일**: 문서\n"
                   "## ASK-6\n```\n- 제안: 숨김\n```\n")
        cards = {c["id"]: c.get("proposals", []) for c in self.board_data()["cards"]}
        self.assertEqual(cards["ASK-1"], ["가 기본 유지", "나 새 주소 https://example.org/a/b"])
        self.assertEqual(cards["APP-1"], ["버튼 이동", "아이콘 추가"])
        self.assertEqual(cards["ASK-4"], ["One", "Two"])
        self.assertEqual(cards["APP-3"], ["가 기존 유지 (변경 없음)", "나 정리"])
        for key in ("ASK-2", "APP-2", "ASK-3", "ASK-5", "ASK-6"):
            self.assertFalse(cards[key], key)

    def test_checklist_decision_and_target(self):
        self.write("docs/TODO.md","- [ ] **CARD-201** 전환\n  - **다음 단계**: 자료 확인\n"
                   "  - **완료 기준**: 검증 완료\n- [ ] **ASK-21** 자료 → 대상 CARD-201\n"
                   "  - **줄 자료**: 제품 목록\n  - **왜 묻나**: 제품 선택\n"
                   "- [x] ASK-20 이전 결정\n")
        cards=self.board_data()["cards"]
        self.assertEqual([c["group"] for c in cards], ["waiting","decision","done"])
        self.assertIn("ASK-21",cards[0]["instruction"])
        self.assertEqual(cards[0]["accept"],"검증 완료")
        self.assertEqual(cards[1]["choice"],"제품 목록")
        self.assertEqual(cards[1]["owner"],"사용자")
        self.assertIn("제품 선택",cards[1]["instruction"])

    def test_all_tables_and_distinct_pending_scopes(self):
        self.write("docs/TODO.md", "| ID · 우선순위 | 남은 일 | 완료 조건 |\n|---|---|---|\n"
                   "| CARD-201 · P1 | 수신 | 완료 |\n\n| ID | 작업 | 상태 |\n|---|---|---|\n"
                   "| CARD-202 | 자료 | Ready |\n")
        self.write("docs/PENDING.md","| ID | 재개 조건 | 사용자 첫 행동 → 완료 근거 |\n"
                   "|---|---|---|\n| CARD-202 (NAS) | NAS 준비 | 사용자 — 검증 |\n"
                   "| CARD-202 (웹) | 웹 준비 | 에이전트 — 점검 |\n")
        cards=self.board_data()["cards"]
        self.assertEqual([c["group"] for c in cards],["backlog","waiting","waiting","waiting"])
        self.assertEqual(cards[0]["priority"],"P1")
        self.assertEqual(cards[2]["owner"],"사용자")
        self.assertNotEqual(cards[2]["anchor"],cards[3]["anchor"])
        self.assertIn("웹 준비",cards[3]["instruction"])

    @patch.object(check, "system_language", return_value="ko-KR")
    def test_board_reads_marker_only_status_and_letter_columns(self, _language):
        example = re.search(r"```md\n(\| 순서 .*?)```",
                            (Path(check.__file__).parent.parent/"references/formats.md").read_text(encoding="utf-8"), re.S)[1]
        # The documented example must land where its markers say, with or without the words.
        for text in (example, re.sub(r"(🚧|⏳|🧪|🔎) [가-힣 ]+(?= \|)", r"\1", example)):
            self.write("docs/TODO.md", text)
            data = self.board_data()
            cards = {c["id"]: c for c in data["cards"]}
            self.assertEqual({k: c["group"] for k, c in cards.items()},
                             {"UI-10": "active", "UI-10-02": "ready", "UI-11": "waiting",
                              "NET-4": "review", "UI-12": "ready", "SEC-9": "backlog"})
            self.assertEqual(data["warnings"], [])
            self.assertEqual(cards["UI-10"]["priority"], "P1")
            self.assertEqual(cards["UI-10"]["status"], "🚧 진행 중")
            self.assertIn("c 코드: 진행 중 — 걸음 ④", cards["UI-10"]["scope"])
            self.assertIn("v 로컬 검증: 완료", cards["NET-4"]["scope"])
            self.assertIn("s 시험 서버: 미착수", cards["UI-10"]["scope"])
            self.assertEqual(cards["UI-10-02"]["priority"], "")
            self.assertTrue(cards["UI-10-02"]["accept"].startswith("행 선택"))

    @patch.object(check, "system_language", return_value="ko-KR")
    def test_board_reads_dated_status_and_common_column_names(self, _language):
        self.write("docs/TODO.md", "| 상태 | ID | 할 일 | 다음 행동·주체 |\n|---|---|---|---|\n"
                   "| 진행 중 · 2026-12-14 | CARD-101 | 수신 정리 | 에이전트 |\n"
                   "| 🚧 · 2026-12-14 | CARD-107 | 표식과 날짜 | |\n"
                   "| 보류(2026-12-01) | CARD-102 | 자료 | 사용자 — 준비 |\n"
                   "| ⬜ | CARD-103 | 시험 | |\n"
                   "| 🙋 | CARD-104 | 결정 | |\n"
                   "| 🔎 확인 필요 | CARD-105 | 판정 | |\n"
                   "| 진행 중 아님 | CARD-106 | 낯선 글 | |\n")
        data = self.board_data()
        cards = data["cards"]
        self.assertEqual([c["group"] for c in cards],
                         ["active", "active", "waiting", "backlog", "decision", "backlog", "backlog"])
        self.assertEqual(cards[0]["title"], "수신 정리")
        self.assertEqual([c["owner"] for c in (cards[0], cards[2])], ["에이전트", "사용자"])
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("진행 중 아님", data["warnings"][0])

    def test_kanban_every_started_status_needs_finished_prerequisite(self):
        for status in ("🚧", "🧪 · 2026-12-14", "진행", "검증 중"):
            with self.subTest(status=status):
                self.kanban_fixture(f"| {status} | CARD-101 | CARD-102 |\n| ⏳ | CARD-102 | |\n")
                self.assertIn("CARD-101: 선행 CARD-102 완료 근거 없음", self.run_check("--kanban")[1])

    def test_done_items_flags_completed_list_sections(self):
        todo = self.root / "docs" / "TODO.md"
        todo.parent.mkdir(parents=True, exist_ok=True)
        todo.write_text("# TODO\n\n## 끝낸 항목\n\nCARD-101(2026-10-28), CARD-102 — 근거는 이력.\n\n"
                        "## Completed tasks\n\nTASK-101\n\n## 완료\n\nTASK-102\n", encoding="utf-8")
        self.assertEqual(check.done_items(self.root, [todo], todo), ["docs/TODO.md:3", "docs/TODO.md:7", "docs/TODO.md:11"])
        todo.write_text("# TODO\n\n## 공통 완료 기준\n\nTASK-101 은 시험 통과.\n\n## 완료일\n\nTASK-103\n\n"
                        "## 끝난 항목\n\n[이력](JOURNAL.md)에서 찾는다.\n\n## 열린 작업\n\nTASK-102\n", encoding="utf-8")
        self.assertEqual(check.done_items(self.root, [todo], todo), [])

    def test_done_row_warning_reads_marker_and_date(self):
        self.write("docs/TODO.md", "| 상태 | ID |\n|---|---|\n| ✅ | CARD-101 |\n| 완료 2026-12-14 | CARD-102 |\n"
                   "| 완료됨 | CARD-103 |\n| 취소 | CARD-104 |\n| 🚧 | CARD-105 |\n")
        todo = self.root/"docs/TODO.md"
        self.assertEqual(check.done_items(self.root, [todo], todo), [f"docs/TODO.md:{n}" for n in (3, 4, 5, 6)])

    def test_marked_status_survives_translation_and_english_ui(self):
        row = "| {} | ID |\n|---|---|\n| 🚧 {} | CARD-101 |\n"
        self.assertEqual(check.task_signature(row.format("상태", "진행 중"), "todo"),
                         check.task_signature(row.format("Status", "In progress"), "todo"))
        self.assertNotEqual(check.task_signature(row.format("상태", "진행 중"), "todo"),
                            check.task_signature(row.format("Status", "Ready"), "todo"))
        paths = self.language_fixture()
        self.write("docs/TODO.md", "| 상태 | ID |\n|---|---|\n| 🚧 | CARD-101 |\n| 🧪 검증 남음 | CARD-102 |\n")
        data = check.board_snapshot(self.root, paths, options=check.language_settings(self.root, paths, override="en"))
        self.assertEqual([c["status"] for c in data["cards"]], ["🚧 In progress", "🧪 Verification left"])

    def test_board_real_status_only_and_nested_steps(self):
        self.write("docs/TODO.md","- [ ] CARD-201 작업\n  - [x] 준비\n  - [ ] 검사\n")
        self.write("docs/STATUS.md","## 현재 상태\n- 1단계\n## 지난 이력\n- 이전 자료\n")
        data=self.board_data()
        self.assertEqual([s["done"] for s in data["cards"][0]["steps"]],[True,False])
        self.assertIn("1단계",data["overview"])
        self.assertNotIn("이전 자료",data["overview"])

    def test_board_status_uses_one_windowless_command(self):
        expected = subprocess.CREATE_NO_WINDOW if check.os.name == "nt" else 0
        with patch.object(check.subprocess,"run") as run:
            run.return_value.stdout = (b"# branch.oid " + b"a"*40 +
                b"\n# branch.head topic/example\n# branch.ab +? -?\n? file.txt\n")
            self.assertEqual(check.board_git_state(self.root),("a"*12,"topic/example",True))
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs["creationflags"],expected)
            self.assertIn("--no-optional-locks",run.call_args.args[0])
            self.assertIn("--no-ahead-behind",run.call_args.args[0])
            run.return_value.stdout = b"# branch.oid (initial)\n# branch.head main\n"
            self.assertEqual(check.board_git_state(self.root),("","main",False))
            run.return_value.stdout = b"# branch.oid " + b"b"*64 + b"\n# branch.head (detached)\n"
            self.assertEqual(check.board_git_state(self.root),("b"*12,"",False))

    def test_git_sha1_files(self):
        self.check_git_format("sha1", "files")

    def test_git_sha1_reftable(self):
        self.check_git_format("sha1", "reftable")

    def test_git_sha256_files(self):
        self.check_git_format("sha256", "files")

    def test_git_sha256_reftable(self):
        self.check_git_format("sha256", "reftable")

    def check_git_format(self, algorithm, refs):
        # Keep the calling repository, templates and hooks out of the temporary repository.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
        with patch.dict(os.environ, env, clear=True):
            required = os.environ.get("DOCS_CANON_REQUIRE_GIT_FORMATS") == "1"
            if not shutil.which("git"):
                if required:
                    self.fail("Git is required")
                self.skipTest("Git")
            help_text = subprocess.run(["git", "init", "-h"], cwd=self.root, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT).stdout
            self.assertIn(b"git init", help_text)
            ref_flag = "--ref-storage-format" if b"ref-storage-format" in help_text else "--ref-format"
            supports_refs = ref_flag[2:].encode() in help_text
            if b"object-format" not in help_text or (refs == "reftable" and not supports_refs):
                reason = f"Git lacks init options for {algorithm}/{refs}"
                if required:
                    self.fail(reason)
                self.skipTest(reason)
            flags = [f"{ref_flag}={refs}"] if supports_refs else []
            self.git("init", "-q", "-b", "topic/docs", "--object-format=" + algorithm, *flags)
            self.assertEqual(self.git("rev-parse", "--show-object-format"), algorithm)
            if supports_refs:
                self.assertEqual(self.git("rev-parse", "--show-" + ref_flag[2:]), refs)
            self.assertEqual(check.board_git_state(self.root), ("", "topic/docs", True))

            self.lifecycle(self.active)
            self.git("add", ".")
            self.assertIn(self.root/"docs/TODO.md", check.changed_paths(self.root))
            self.git("commit", "-qm", "base")
            oid = self.git("rev-parse", "HEAD")
            self.assertEqual(len(oid), {"sha1": 40, "sha256": 64}[algorithm])
            with check.board_git_reader(self.root) as state:
                self.assertEqual(state(), (oid[:12], "topic/docs", False))
                # A ref-only change must also invalidate the Windows board cache.
                self.git("commit", "--allow-empty", "-qm", "advance")
                head = self.git("rev-parse", "HEAD")
                self.assertNotEqual(head, oid)
                self.assertEqual(state(), (head[:12], "topic/docs", False))
                self.git("checkout", "-q", "--detach", oid)
                self.assertEqual(state(), (oid[:12], "", False))

            self.write("docs/TODO.md", self.active.replace("검증 남음", "진행 중"))
            self.assertEqual(check.changed_paths(self.root), {self.root/"docs/TODO.md"})
            self.assertTrue(check.board_git_state(self.root)[2])
            code, output = self.run_check("--changed", "--auto-ids")
            self.assertEqual(code, 0, output)
            self.assertIn("자동 감지한 갱신 ID: DOC-12", output)
            self.lifecycle(history="### DOC-12\n\n- " + oid + "\n")
            code, output = self.run_check("--changed", "--closed-id", "DOC-12", "--strict-warnings")
            self.assertEqual(code, 0, output)

    def test_commit_evidence_requires_a_complete_hex_token(self):
        for size in (7, 12, 40, 48, 64):
            line = "- " + "b"*size
            self.assertEqual(check.evidence([line]), {line})
            self.assertTrue(check.closure_evidence(line, "DOC-12"))
        self.assertFalse(check.evidence(["b"*65]))
        for value in ("a"*6, "b"*65, "z" + "a"*64, "a"*64 + "x", "미검증 " + "a"*64):
            self.assertFalse(check.closure_evidence(value, "DOC-12"))

    def test_artifact_checksums_do_not_close_tasks(self):
        for label in ("ZIP SHA-256: ", "File SHA256=", "체크섬 ", "checksum: ", "sha256sum: "):
            for size in (12, 40, 64):
                line = "- " + label + "a"*size
                self.assertFalse(check.closure_evidence(line, "DOC-12"), label)
                self.assertTrue(check.closure_evidence(line + " · commit " + "b"*64, "DOC-12"))
        self.assertTrue(check.closure_evidence("커밋 SHA-256: " + "c"*64, "DOC-12"))

    def test_session_child_has_no_console(self):
        import json, types
        data = json.dumps({"cwd":str(self.root)}).encode()
        with patch.object(check,"board_project",return_value=self.root), \
             patch.object(check.sys,"stdin",types.SimpleNamespace(buffer=io.BytesIO(data))), \
             patch.object(check.subprocess,"run") as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.board_session_start(),0)
            run.assert_called_once()
            expected = subprocess.CREATE_NO_WINDOW if check.os.name == "nt" else 0
            self.assertEqual(run.call_args.kwargs["creationflags"],expected)
            self.assertEqual(run.call_args.args[0][-2:],["--board","ensure"])

    @unittest.skipIf(not shutil.which("git"),"Git")
    def test_board_status_tracks_real_worktree(self):
        self.write("docs/TODO.md","- [ ] CARD-101 준비\n")
        self.commit_all()
        initial=check.board_git_state(self.root)
        self.assertTrue(initial[0])
        self.assertFalse(initial[2])
        self.write("docs/TODO.md","- [ ] CARD-101 재검토 필요\n")
        self.assertTrue(check.board_git_state(self.root)[2])
        self.git("commit","-qam","update")
        final=check.board_git_state(self.root)
        self.assertNotEqual(initial[0],final[0])
        self.assertFalse(final[2])

    @unittest.skipUnless(check.os.name=="nt","Windows")
    def test_visible_idle_windows_board_reuses_git_until_changes(self):
        # Keep Git's own post-commit file changes out of this notification test.
        import time
        (self.root/".git").mkdir()
        self.write("docs/TODO.md","before")
        def state_of_file(root):
            return "123abc","main",(root/"docs/TODO.md").read_text()=="after"
        with patch.object(check,"board_git_state",side_effect=state_of_file) as git, \
             check.board_git_reader(self.root) as state:
            initial=state()
            self.assertFalse(initial[2])
            for _ in range(4):
                self.assertEqual(state(),initial)
            self.assertEqual(git.call_count,1)
            self.write("docs/TODO.md","after")
            deadline=time.monotonic()+2
            while not state()[2] and time.monotonic()<deadline:
                time.sleep(.02)
            self.assertTrue(state()[2])
            before=git.call_count
            self.assertTrue(state(True)[2])
            self.assertEqual(git.call_count,before+1)

    @unittest.skipUnless(check.os.name=="nt","Windows")
    def test_git_watch_outlives_requests_after_edit(self):
        from concurrent.futures import ThreadPoolExecutor
        (self.root/".git").mkdir()
        self.write("docs/TODO.md","first")
        def request():
            # Like the web server, end the thread after each request.
            with ThreadPoolExecutor(max_workers=1) as connection:
                return connection.submit(read_state).result()
        with patch.object(check, "board_git_state", return_value=("abc","main",False)) as git, \
             check.board_git_reader(self.root) as read_state:
            request()
            self.write("docs/TODO.md","changed")
            for _ in range(3):
                request()
            settled = git.call_count
            self.assertGreater(settled, 1)
            for _ in range(5):
                request()
            self.assertEqual(git.call_count, settled)

    def test_failed_git_refresh_is_not_cached(self):
        (self.root/".git").mkdir()
        ok=("aaabbb","main",False)
        with patch.object(check,"board_git_state",side_effect=[ok, ("","",False), ok]), \
             check.board_git_reader(self.root) as state:
            self.assertEqual(state(),ok)
            self.assertEqual(state(True),("","",False))
            self.assertEqual(state(),ok)

    def test_session_note_covers_repository_folders_and_compacted_conversations(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        event = {"cwd":folder.name,"hook_event_name":"SessionStart","source":"startup"}
        env = {"DISPLAY":":1"}
        self.assertEqual(check.session_note(event,env),"")
        for name in ("one","two"):
            (Path(folder.name)/name/".git").mkdir(parents=True)
        note = check.session_note(event,env)
        self.assertIn("several repositories",note)
        self.assertIn('"<repository>" --board ensure',note)
        python = Path(check.sys.executable).as_posix()
        self.assertIn(f'`"{python}" -I' if " " in python else f"`{python} -I",note)   # Without quotes it runs in PowerShell as is
        self.assertIn("Replace <repository>",check.session_note({**event,"source":"compact"},env))
        self.assertEqual(check.session_note({**event,"cwd":"//server/share"},env),"")
        self.write("docs/TODO.md","- [ ] CARD-201 work\n")
        self.write("README.md","project")
        event["cwd"] = str(self.root)
        self.assertEqual(check.session_note(event,env),"")   # The board itself opened.
        for source in ("compact","clear","resume"):
            note = check.session_note({**event,"source":source},env)
            self.assertIn((Path(check.__file__).resolve().parents[1]/"SKILL.md").as_posix(),note)
            self.assertIn(f'"{self.root.resolve().as_posix()}" --board ensure',note)
        # A board opens as before on resume, never on compact.
        self.assertIsNone(check.board_project({**event,"source":"compact"},env))
        for change in ({"hook_event_name":"UserPromptSubmit"},{"agent_id":"sub"},{"read_only":True},{"source":"subagent"}):
            self.assertEqual(check.session_note({**event,"source":"compact",**change},env),"")
        self.assertEqual(check.session_note({**event,"source":"compact"},{**env,"DOCS_CANON_NO_BOARD":"1"}),"")

    def test_session_hook_returns_the_note_as_agent_context(self):
        import json, os, sys
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("one","two"):
            (Path(folder.name)/name/".git").mkdir(parents=True)
        env = {k:v for k,v in os.environ.items() if not k.startswith(("SSH_","DOCS_CANON_")) and k!="CI"}
        result = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(Path(check.__file__).resolve()),"--session-start"],
                                env={**env,"DISPLAY":":1"},
                                input=json.dumps({"cwd":folder.name,"hook_event_name":"SessionStart","source":"startup"}),
                                capture_output=True,encoding="utf8",timeout=10)
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"],"SessionStart")
        self.assertIn("--board ensure",output["additionalContext"])

    def test_session_start_silent_when_disabled(self):
        import sys, json, os
        result = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(Path(check.__file__).resolve()),"--session-start"],
                                env={**os.environ,"DOCS_CANON_NO_BOARD":"1"},
                                input=json.dumps({"cwd":str(self.root),"hook_event_name":"SessionStart"}),
                                capture_output=True,encoding="utf8",timeout=5)
        self.assertEqual((result.returncode,result.stdout.strip(),result.stderr),(0,"{}",""))

    def test_work_hook_respects_opt_out_and_does_not_forward_prompts(self):
        import io, json, os
        self.write("docs/TODO.md","- [ ] CARD-201 work\n")
        self.write("README.md","project")
        for name in ("SessionStart","UserPromptSubmit","BeforeAgent"):
            for flags,expected in (({},1),({"read_only":True},0),({"agent_id":"sub"},0)):
                payload=dict(cwd=str(self.root),hook_event_name=name,prompt="UNSHARED",**flags)
                with patch.dict(os.environ,{"DISPLAY":":0","USERPROFILE":str(Path.home()),"HOME":str(Path.home())},clear=True), patch("sys.stdin") as stream, \
                     patch("subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()):
                    stream.buffer=io.BytesIO(json.dumps(payload).encode())
                    check.main(["--agent-work"])
                    self.assertEqual(run.call_count,expected)
                    if expected:
                        self.assertEqual(run.call_args.args[0][-3:],[str(self.root),"--board","ensure"])

    def test_board_session_boundary(self):
        self.write("docs/TODO.md","- [ ] CARD-201 작업\n")
        self.write("README.md","project")
        data={"cwd":str(self.root / "docs"),"hook_event_name":"SessionStart"}
        env={"DISPLAY":":0"}
        self.assertEqual(check.board_project(data,env),self.root)
        for k in ("SSH_CONNECTION","CI","DOCS_CANON_NO_BOARD"):
            self.assertIsNone(check.board_project(data,{**env,k:"1"}))
        self.assertIsNone(check.board_project({**data,"agent_id":"sub"},env))
        self.assertIsNone(check.board_project({**data,"cwd":"../relative"},env))
        self.write("nested/.git","gitdir: unrelated")
        self.assertIsNone(check.board_project({"cwd":str(self.root/"nested")},env))


    def test_second_table_and_checklist_dependencies(self):
        self.write("docs/TODO.md", "| ID | 상태 |\n|---|---|\n| CARD-301 | 진행 중 |\n\n"
                   "| ID | 상태 | 선행 ID |\n|---|---|---|\n| CARD-302 | Ready | CARD-301 |\n\n"
                   "- [ ] CARD-303 설치\n  - 상태: 진행 중\n"
                   "- [ ] CARD-304 대조\n  - 상태: Ready\n  - 선행 ID: CARD-303\n")
        for lang, warning in (("ko-KR", "CARD-301 완료 근거 없음"),
                              ("en-US", "CARD-301 has no evidence of completion")):
            with self.subTest(lang=lang), patch.object(check, "system_language", return_value=lang):
                data=self.board_data()
                self.assertEqual([c["group"] for c in data["cards"]],["active","waiting","active","waiting"])
                self.assertIn(warning, data["cards"][1]["instruction"])

    def test_scoped_links_preserve_correct_details(self):
        self.write("docs/TODO.md","열린 작업 없음")
        self.write("docs/PENDING.md","| ID | 작업 |\n|---|---|\n"
                   "| [CARD-201](#card-201-nas) | NAS |\n| [CARD-201](#card-201-web) | 웹 |\n\n"
                   "### CARD-201 NAS\n- 재개 조건: 서버 허용\n### CARD-201 Web\n- 재개 조건: 브라우저 허용\n")
        cards=self.board_data()["cards"]
        self.assertEqual([c["gate"] for c in cards],["서버 허용","브라우저 허용"])
        self.assertNotIn("서버 허용",cards[1]["instruction"])
        self.assertEqual(cards[1]["anchor"],"card-201-web")

    def test_blank_line_between_anchor_and_heading_matches_card_detail(self):
        self.write("docs/TODO.md", "열린 작업 없음")
        self.write("docs/PENDING.md",
                   "| ID | 작업 |\n|---|---|\n"
                   "| [EU-01-T01](#eu-01-t01) | 빈 줄 허용 |\n"
                   "| [EU-02-T01](#eu-02-t01) | 중간 내용 경고 |\n\n"
                   "<a id=\"eu-01-t01\"></a>\n\n"
                   "### EU-01-T01 · 0% · 대기\n- 재개 조건: 환경 확정\n\n"
                   "<a id=\"eu-02-t01\"></a>\n"
                   "다른 문단\n"
                   "### EU-02-T01 · 0% · 대기\n- 재개 조건: 별도 확인\n")
        data = self.board_data()
        # The board text follows the system language, so match the task and line only.
        warnings = [w for w in data["warnings"] if w.startswith("EU-")]
        self.assertEqual(len(warnings), 1, warnings)
        self.assertRegex(warnings[0], r"^EU-02-T01: .*4")
        first = next(c for c in data["cards"] if c["id"] == "EU-01-T01")
        self.assertEqual(first["anchor"], "eu-01-t01")
        self.assertEqual(first["gate"], "환경 확정")

    def test_current_app_binding_supports_top_level_antigravity_only(self):
        conv = "6d478899-1ce0-4841-939d-cf7aa3c1d3ce"
        other_conv = "11111111-1111-1111-1111-111111111111"
        other_root = self.root.parent / (self.root.name + "_other")
        other_root.mkdir(exist_ok=True)
        try:
            with patch("pathlib.Path.cwd", return_value=self.root), \
                    patch.object(check, "board_project", side_effect=lambda ev, env: Path(ev["cwd"]).resolve()):
                self.assertEqual(
                    check.current_app_binding(self.root.resolve(), None, {"ANTIGRAVITY_CONVERSATION_ID": conv}),
                    {"vendor": "agy", "id": conv})
                self.assertEqual(
                    check.current_app_binding(
                        self.root.resolve(), None,
                        {"ANTIGRAVITY_CONVERSATION_ID": conv, "ANTIGRAVITY_ROOT_CONVERSATION_ID": conv}),
                    {"vendor": "agy", "id": conv})
                self.assertIsNone(check.current_app_binding(
                    self.root.resolve(), None,
                    {"ANTIGRAVITY_CONVERSATION_ID": conv, "ANTIGRAVITY_ROOT_CONVERSATION_ID": other_conv}))
                self.assertIsNone(check.current_app_binding(
                    self.root.resolve(), str(self.root),
                    {"ANTIGRAVITY_CONVERSATION_ID": conv}))
                self.assertIsNone(check.current_app_binding(
                    self.root.resolve(), None,
                    {"ANTIGRAVITY_CONVERSATION_ID": conv, "CODEX_THREAD_ID": other_conv}))
            with patch("pathlib.Path.cwd", return_value=other_root), \
                    patch.object(check, "board_project", side_effect=lambda ev, env: Path(ev["cwd"]).resolve()):
                self.assertIsNone(check.current_app_binding(
                    self.root.resolve(), None, {"ANTIGRAVITY_CONVERSATION_ID": conv}))
        finally:
            other_root.rmdir()

    def test_chat_identity_survives_unanchored_scope_reordering(self):
        self.write("docs/TODO.md","# TODO\n")
        def keys(first, second):
            self.write("docs/PENDING.md","| ID | 작업 | scope |\n|---|---|---|\n"
                       f"| CARD-201 | 게시 | {first} |\n| CARD-201 | 게시 | {second} |\n")
            return {c["scope"]:c["chatKey"] for c in self.board_data()["cards"]}
        original=keys("NAS","Web")
        self.assertEqual(len(set(original.values())),2)
        self.assertEqual(keys("Web","NAS"),original)

    def test_chat_identity_preserves_parenthesized_scope_in_id(self):
        self.write("docs/TODO.md","# TODO\n")
        def keys(scopes, task="CARD-202"):
            self.write("docs/PENDING.md","| ID | 작업 | 재개 조건 |\n|---|---|---|\n" +
                       "".join(f"| {task} ({scope}) | 게시 | 승인 |\n" for scope in scopes))
            return [c["chatKey"] for c in self.board_data()["cards"]]
        both=keys(["NAS","웹"])
        self.assertEqual(len(set(both)),2)
        self.assertEqual(keys(["웹","NAS"]),list(reversed(both)))
        self.assertEqual(keys(["NAS"])+keys(["웹"]),both)
        self.assertEqual(keys(["NAS","웹"], "card-202"),both)
        self.assertEqual(keys(["웹","NAS"], "Card-202"),list(reversed(both)))

    def test_board_start_does_not_wait_for_reverse_dns(self):
        from http.server import ThreadingHTTPServer
        paths = self.language_fixture()
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")), \
             patch.object(ThreadingHTTPServer, "serve_forever", autospec=True) as serve, \
             patch.object(check, "chat_module", side_effect=ImportError), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.serve_board(self.root, paths, 0), 0)
        server = serve.call_args.args[0]
        self.assertEqual(server.server_name, "127.0.0.1")
        self.assertGreater(server.server_port, 0)

    def test_board_without_private_key_rejects_browser_shutdown(self):
        import json, os, re, sys
        from urllib.request import build_opener, ProxyHandler, Request
        from urllib.error import HTTPError
        self.write("docs/TODO.md", "- [ ] CARD-101 준비\n")
        self.write(".docs-canon/chat/browser.key", "invalid")
        with subprocess.Popen([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(Path(check.__file__).resolve()),
                               str(self.root), "--board", "serve", "--port", "0"],
                              env=dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root)),
                              stdout=subprocess.PIPE, encoding="utf8") as server:
            try:
                url = server.stdout.readline().strip().split()[-1]
                client = build_opener(ProxyHandler({}))
                with client.open(url + "board-health", timeout=4) as res:
                    health = json.load(res)
                self.assertFalse(health["chatNonce"])
                with client.open(url, timeout=4) as res:
                    token = re.search('name="board-control" content="([^"]+)"', res.read().decode())[1]
                headers = {"Origin": url.rstrip("/"), "X-Board-Control": token, "X-Board-Project": health["project"]}
                for route in ("board-stop", "board-upgrade"):
                    with self.assertRaises(HTTPError) as denied:
                        client.open(Request(url + route, headers=headers, data=b""), timeout=4)
                    self.assertEqual(denied.exception.code, 403)
            finally:
                server.terminate()

    def test_protocol_tabs_and_project_guard(self):
        import sys, json, re, os
        from urllib.request import build_opener, ProxyHandler, Request
        from urllib.error import HTTPError
        self.write("docs/TODO.md","- [ ] CARD-101 준비\n")
        import argparse, hashlib
        paths = check.board_paths(self.root, argparse.Namespace(docs_dir=None, todo=None, pending=None, history=[]))
        inherited = check.board_identity(self.root,paths) + ":" + hashlib.sha256(b"retired").hexdigest()
        with subprocess.Popen([sys.executable,"-I","-B","-S","-X","utf8",str(Path(check.__file__).resolve()),
                               str(self.root),"--board","serve","--port","0"],
                              env=dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root),
                                       DOCS_CANON_TAB_HANDOVER=inherited),
                              stdout=subprocess.PIPE,encoding="utf8") as server:
            try:
                url=server.stdout.readline().strip().split()[-1]
                self.assertRegex(url,r"^http://127\.0\.0\.1:\d+/$")
                client=build_opener(ProxyHandler({}))
                def read(route="",headers=None,post=False):
                    req=Request(url+route,headers=headers or {},data=b"" if post else None)
                    with client.open(req,timeout=4) as res:
                        return res.read().decode("utf8")
                with self.assertRaises(HTTPError) as denied:
                    read("board-stop",post=True)
                self.assertEqual(denied.exception.code,403)
                with self.assertRaises(HTTPError) as wrong:
                    read("board.json",{"X-Board-Project":"wrong"})
                self.assertEqual(wrong.exception.code,409)
                with self.assertRaises(HTTPError) as stale:
                    read("board.json")
                self.assertEqual(stale.exception.code,409)
                project=json.loads(read("board-health"))["project"]
                page=read()
                token=re.search('name="board-control" content="([^"]+)"',page)[1]
                headers={"Origin":url.rstrip("/"),"X-Board-Control":token}
                with self.assertRaises(HTTPError) as forged:
                    read("board-alive",{"X-Board-View":"a"*32},True)
                self.assertEqual(forged.exception.code,403)
                self.assertFalse(json.loads(read("board-health"))["tab"])
                terminal={**headers,"X-Board-View":"e"*32,"X-Board-Client":"terminal"}
                read("board-alive",terminal,True)
                read("board-away",terminal,True)
                self.assertEqual(read("board-open",post=True),"wait")
                def close_browser(view):
                    h={**headers,"X-Board-View":view*32}
                    read("board-alive",h,True)
                    read("board-away",h,True)
                close_browser("f")
                previous={**headers,"X-Board-View":"1"*32,"X-Board-Control":"retired"}
                with self.assertRaises(HTTPError) as reconnect:
                    read("board-alive",previous,True)
                self.assertEqual((reconnect.exception.code,reconnect.exception.read()),(403,b"wake"))
                with self.assertRaises(HTTPError) as retired:
                    read("board-stop",previous,True)
                self.assertEqual(retired.exception.code,403)
                self.assertFalse(json.loads(read("board-health"))["tab"])
                self.assertEqual(read("board-open",post=True),"wait")
                self.assertTrue(json.loads(read("board-health"))["reconnecting"])
                close_browser("1")
                self.assertFalse(json.loads(read("board-health"))["reconnecting"])
                terminal["X-Board-View"]="2"*32
                self.assertEqual(read("board-open",post=True),"open")
                read("board-alive",terminal,True)
                read("board-away",terminal,True)
                self.assertEqual(read("board-open",post=True),"wait")
                hidden={**headers,"X-Board-View":"c"*32}
                self.assertEqual(read("board-alive",hidden,True),"ok")
                # A second launcher can race with the first tab registering.
                self.assertEqual(read("board-open",post=True),"wait")
                self.assertEqual(read("board-suspend",hidden,True),"ok")
                self.assertEqual(read("board-open",post=True),"wait")
                self.assertEqual(read("board-alive",hidden,True),"wake")
                read("board.json",{**hidden,"X-Board-Project":project,"X-Board-Restart":"1"})
                self.assertTrue(json.loads(read("board-health"))["tab"])
                with self.assertRaises(HTTPError) as untrusted:
                    read("board-release", {"X-Board-View":"a"*32}, True)
                self.assertEqual(untrusted.exception.code,403)
                import board_chat
                with patch.object(board_chat, "PRIVATE", self.root/".docs-canon"/"chat"):
                    nonce = json.loads(read("board-health"))["chatNonce"]
                    proof = board_chat.link_key(project, nonce)
                    terminal_proof = board_chat.link_key("terminal:" + project, nonce)
                paired={**hidden,"X-Chat-Link":proof,"X-Board-Project":project,"Content-Type":"application/json"}
                def chat_state(extra):
                    req=Request(url+"board-chat",headers={**paired,**extra},data=json.dumps(
                        dict(action="state",vendor="codex",session="d"*32,card="board")).encode())
                    with client.open(req,timeout=4) as response:
                        return json.loads(response.read())
                self.assertEqual(chat_state({})["turns"], [])
                self.assertTrue(json.loads(read("board-health"))["readOnly"])
                self.assertEqual(json.loads(read("board.json", paired))["delivery"],
                                 {"mode":"manual", "verifiedTargets":[]})
                for action in ("live-send", "session-resume", "steer"):
                    req = Request(url+"board-chat",headers=paired,data=json.dumps(dict(
                        action=action, vendor="codex", confirmed=True, delivered=True, verified=True)).encode())
                    with client.open(req, timeout=4) as response:
                        self.assertEqual(json.loads(response.read()), {"refused":"unverified-session", "mode":"manual"})
                self.assertEqual(chat_state({})["turns"], [])
                # Even a paired old tab with a valid view and a forged terminal label is a viewer.
                for route, actions in (
                        ("board-chat", ("send", "relay", "note", "new", "cancel", "unknown")),
                        ("board-flow", ("flow-preview", "flow-start", "flow-apply", "flow-resume",
                                        "flow-save", "queue-start", "queue-resume", "translate-start",
                                        "translate-apply", "state")),
                        ("board-attachment", ("flow-upload",))):
                    for action in actions:
                        req = Request(url+route, headers={**paired, "X-Board-Client":"terminal",
                                      "X-Board-Terminal":proof}, data=json.dumps(dict(action=action,
                                      mode="origin", confirmed=True, idleConfirmed=True)).encode())
                        with client.open(req, timeout=4) as response:
                            self.assertEqual(json.loads(response.read()), {"refused":"read-only"}, action)
                for changed in ({"X-Chat-Link":"wrong"}, {"X-Board-View":"f"*32},
                                {"X-Board-Project":"wrong"}, {"Origin":"https://example.invalid"}):
                    with self.assertRaises(HTTPError) as denied:
                        chat_state(changed)
                    self.assertEqual(denied.exception.code,403)
                read("board-away",hidden,True)
                with self.assertRaises(HTTPError) as departed:
                    chat_state({})
                self.assertEqual(departed.exception.code,403)
                with self.assertRaises(HTTPError) as late:
                    read("board.json",{"X-Board-View":"c"*32,"X-Board-Project":project})
                self.assertEqual(late.exception.code,410)
                read("board-alive",hidden,True)
                self.assertFalse(json.loads(read("board-health"))["tab"])
                for tab in ("a"*32,"b"*32):
                    read("board.json",{"X-Board-View":tab,"X-Board-Project":project})
                for tab,visible in (("a"*32,True),("b"*32,False)):
                    read("board-release" if visible else "board-away",{**headers,"X-Board-View":tab},True)
                    self.assertEqual(json.loads(read("board-health"))["tab"],visible)
                (self.root/".git").mkdir()
                # A closed view must be refused before an unavailable Git refresh.
                with self.assertRaises(HTTPError) as late:
                    read("board.json",{"X-Board-View":"a"*32,"X-Board-Project":project,"X-Board-Refresh":"1"})
                self.assertEqual(late.exception.code,410)
                with self.assertRaises(HTTPError) as unavailable:
                    read("board.json",{"X-Board-View":"d"*32,"X-Board-Project":project,"X-Board-Refresh":"1"})
                self.assertEqual(unavailable.exception.code,503)
                for route in ("board-stop", "board-upgrade"):
                    with self.assertRaises(HTTPError) as denied:
                        read(route, {**paired, "X-Board-Terminal":proof}, True)
                    self.assertEqual(denied.exception.code,403)
                    self.assertTrue(json.loads(read("board-health"))["readOnly"])
                read("board-stop",{**headers,"X-Board-Project":project,"X-Board-Terminal":terminal_proof},True)
                self.assertEqual(server.wait(timeout=4),0)
            finally:
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=5)

    def test_board_maps_durable_sources_without_inventing_ready(self):
        import argparse
        self.write("docs/TODO.md","| 상태 | ID | 무엇 | 담당 | 다음 |\n|---|---|---|---|---|\n"
                   "| 🚧 진행 중 | [CARD-101](#card-101) | LINQ | Reviewer | [판정 확인](#card-101) |\n"
                   "| 낯선 상태 | CARD-102 | 대기 | | |\n\n### CARD-101\n")
        self.write("docs/PENDING.md","### CARD-103\n- 승인 대기\n")
        self.write("docs/HISTORY.md","### 2026-12-20 — CARD-104 / 시험 (Done)\n")
        paths=check.board_paths(self.root,argparse.Namespace(docs_dir=None,todo=None,pending=None,history=[]))
        for lang, prefix in (("ko-KR", "작업 ID"), ("en-US", "Task ID")):
            with self.subTest(lang=lang), patch.object(check, "system_language", return_value=lang):
                data=check.board_snapshot(self.root,paths)
                self.assertEqual({c["id"]:c["group"] for c in data["cards"]},
                                 {"CARD-101":"active","CARD-102":"backlog","CARD-103":"waiting","CARD-104":"done"})
                md=check.board_markdown(data,paths)
                self.assertIn("[CARD-101](TODO.md#card-101) **LINQ** · Reviewer · 판정 확인",md)
                warning = "CARD-102: '낯선 상태'" if lang == "ko-KR" else "does not indicate readiness"
                self.assertIn(warning,md)
                self.assertIn(prefix + ": CARD-101",data["cards"][0]["instruction"])

    def test_board_legacy_work_index(self):
        self.kanban_fixture("| 진행 중 | DEV-7 | |\n| Ready | DEV-7-2 | |\n",
                            """| 날짜 | 작업과 이유 | 확인 방법·결과 | 상세 정본 |
|---|---|---|---|
| 2024-01-03 | [DEV-7-1](#details) 저장 | 취소 확인 · DEV-99 | details |
| 2024-01-02 | DEV-7-1 과거 | 통과 | details |
| 2024-01-01 | DEV-7-2 재작업 | 통과 | details |
| 2024-01-01 | DEV-7-3 검증 | 통과 | details |
| 2024-01-01 | DEV-7-4 미완료 | 통과 | details |
| 2024-01-01 | DEV-7-5 근거 없음 | — | details |
| 2024-01-01 | DEV-7-6 취소 | 취소 | details |
| 2024-02-30 | DEV-7-7 날짜 오류 | 통과 | details |
| 2024-01-01 | 참고 DEV-7-8 | 통과 | details |
| 2024-01-01 | DEV-7-9 | 보류 | details |
| 2024-01-01 | DEV-7-12 | 실패 | details |
| 2024-01-01 | DEV-7-13 | Failed | details |
| 2024-01-01 | DEV-7-10/DEV-7-11 | 통과 | details |

| ID | Codex 검증 결과 |
|---|---|
| DEV-88 | Pass |
""", "| ID | 상태 |\n|---|---|\n| DEV-7-3 | 대기 |\n")
        cards = {c["id"]:c for c in self.board_data()["cards"]}
        self.assertEqual(set(cards), {"DEV-7", "DEV-7-1", "DEV-7-2", "DEV-7-3"})
        self.assertEqual(cards["DEV-7-1"]["anchor"], "line-3")
        self.assertEqual(cards["DEV-7-1"]["update"], "2024-01-03")
        self.assertIn("취소 확인", cards["DEV-7-1"]["evidence"])
        self.assertEqual(cards["DEV-7"]["childDone"], 1)
        self.assertEqual(cards["DEV-7-3"]["source"], "pending")

    def test_reopened_index_blocks_old_prerequisite_until_fresh_proof(self):
        for columns, row in (("상태 | 날짜", "진행 중 | 2025-01-02"),
                             ("Status | Date", "Reopened | 2025-01-02"),
                             ("닫은 날 · 근거", "2025-01-02 · 재개"),
                             ("닫은 날 · 근거", "2025-01-02 · 취소 · 사유 기록")):
            with self.subTest(row=row):
                sep = "|---" * (2 + columns.count("|")) + "|"
                history = ("### A-1 first (Done)\n- 2025-01-01 · 통과\n\n"
                           f"| ID | {columns} |\n{sep}\n| A-1 | {row} |\n")
                self.kanban_fixture("| Ready | A-2 | A-1 |\n", history)
                board = self.board_data()
                self.assertEqual(board["verifiedDependencies"], [])
                self.assertEqual([(c["id"], c["group"]) for c in board["cards"]], [("A-2", "waiting")])
                self.write("docs/JOURNAL.md", history + "\n### 2025-01-03 — A-1 (Done)\n- 2025-01-03 · 통과\n")
                self.assertEqual(self.board_data()["verifiedDependencies"], ["A-1"])

    def test_history_alias_does_not_complete_the_previous_task(self):
        anchor = '<a id="2026-12-24-verified-PASS"></a>'
        self.assertFalse(check.evidence([anchor]))
        self.assertFalse(check.closure_evidence(anchor, "BEFORE-1"))
        self.assertTrue(check.closure_evidence(anchor + " 7 tests passed", "BEFORE-1"))
        pointer = "[근거](history/2026-11.md#other-2) 통과"
        self.assertFalse(check.closure_evidence(pointer, "SITE-1"))
        self.assertTrue(check.closure_evidence(pointer + " · SITE-1 재검증 통과", "SITE-1"))
        self.assertFalse(check.closure_evidence("[검증 통과]: ../TODO.md", "SITE-1"))

    def test_history_archive_is_display_only(self):
        title = "### 2026-01-01 ARCH-1 first (Done)"
        link = "[Details](history/2026-01.md#r1)"
        self.kanban_fixture("| Ready | ARCH-2 | ARCH-1 |\n", f"{title}\n\n{link}\n")
        page = self.write("docs/history/2026-01.md", '<a id="r1"></a>\n\n<a id="alias"></a>\n'
                          f'{title}\n\nPassed. 한글 결과\n<!-- 숨김 -->\n\n<a id="r2"></a>\n'
                          '### ARCH-8 separate (Done)\nDifferent result\n')
        data = self.board_data()
        card = next(c for c in data["cards"] if c["id"] == "ARCH-1")
        self.assertEqual(data["verifiedDependencies"], [])
        for label in ("시험 결과", "검증 통과", "Tests passed"):
            pointer = link.replace("Details", label)
            self.write("docs/JOURNAL.md", f"{title}\n\n{pointer}\n")
            self.assertEqual(self.board_data()["verifiedDependencies"], [])
        self.write("docs/JOURNAL.md", f"{title}\n\n{link}\n")
        original = card.copy()
        check.history_archive()["preview"](self.root, self.root/"docs/JOURNAL.md", data["cards"], vars(check))
        self.assertEqual(card.pop("archiveDetail"), "Passed. 한글 결과")
        self.assertEqual(card, original)
        extra = "[Earlier](history/2026-01.md#r2)"
        grouped = dict(card, detail=link + '\n\n- <a id="first"></a>' + extra + '\n\n<a id="next"></a>')
        check.history_archive()["preview"](self.root, self.root/"docs/JOURNAL.md", [grouped], vars(check))
        self.assertEqual(grouped["archiveDetail"], "Passed. 한글 결과\n\n- " + extra)
        self.assertEqual(len(data["cards"]), 2)
        with patch.dict(check.naming(), {"safe": lambda *a: False}), \
                patch.object(check, "read", side_effect=AssertionError("unsafe path")):
            check.history_archive()["preview"](self.root, self.root/"docs/JOURNAL.md", [card], vars(check))
            self.assertEqual(card, original)
        for bad in [link.replace("r1)", "r2)"), link.replace("history/", "../history/"),
                    link.replace("history/", "https://example.org/history/"), link.replace("r1)", "absent)")]:
            item = dict(card, detail=bad)
            check.history_archive()["preview"](self.root, self.root/"docs/JOURNAL.md", [item], vars(check))
            self.assertNotIn("archiveDetail", item)
        for content in [check.read(page) + '\n<a id="r1"></a>', check.read(page).replace("first", "other"),
                        check.read(page).replace("ARCH-1", "ARCH-2")]:
            page.write_text(content, encoding="utf8")
            check.history_archive()["preview"](self.root, self.root/"docs/JOURNAL.md", [card], vars(check))
            self.assertEqual(card, original)

    def test_history_transfer_checks_the_original_result_and_link_destination(self):
        title = "## 2025-05-10 SITE-1 결과 (완료)"
        body = "\n- SITE-1 검증 통과. [자료](README.md#docs)\n- earlier verification notes\n"
        self.kanban_fixture("", title + body)
        self.write("docs/README.md", "# Docs\n\n" + check.read(self.root/"docs/README.md"))
        self.commit_all()
        self.write("docs/JOURNAL.md", title+"\n[상세](history/may.md#r1)\n")
        page = '<a id="r1"></a>\n\n'+title+body.replace("README.md","../README.md")
        self.write("docs/history/may.md", page)
        self.git("add","docs")
        with patch.object(check,"initial_language",return_value="ko-KR"):
            strict = ("--changed", "--auto-ids", "--strict-warnings")
            result, out = self.run_check(*strict)
            self.assertEqual(result, 0, out)
            self.assertNotEqual(self.run_check(*strict, "--closed-id", "SITE-1")[0], 0)
            both = ("--history", "docs/JOURNAL.md", "--history", "docs/history/may.md")
            for options in (strict, ("--strict-warnings",)):
                result, out = self.run_check(*options, *both, "--closed-id", "SITE-1")
                self.assertNotEqual(result, 0, out)
                self.assertIn("새 완료", out)
            index = check.read(self.root/"docs/JOURNAL.md")
            self.write("docs/JOURNAL.md", index + "SITE-1 재검증 4건 통과.\n")
            result, out = self.run_check(*strict, *both, "--closed-id", "SITE-1")
            self.assertEqual(result, 0, out)
            self.write("docs/JOURNAL.md", index)
            for modified in (page.replace("통과", "실패"), page.replace("SITE-1", "SITE-2"),
                             page.replace("#docs", ""), page.replace("../README.md", "../AGENTS.md"),
                             page.replace("earlier verification notes", "unrelated foreign words"),
                             page.replace("r1", "r2"), page + '\n<a id="r1"></a>\n'):
                self.write("docs/history/may.md", modified)
                result, out = self.run_check(*strict)
                self.assertNotEqual(result, 0, out)
                self.assertIn("이전 근거", out)
            self.write("docs/history/may.md", page+"\n## 지정 외 추가\n\nnew unrelated wording\n")
            result, out = self.run_check(*strict)
            self.assertNotEqual(result, 0, out)
            self.assertIn("작성 언어 확인: 1", out)

    def test_history_move_preserves_angle_and_reference_destinations(self):
        source = ("[a](<README.md#docs>) [b](<#local>) [c](<https://example.org/>)\n"
                  "[d]: README.md#docs\n[e]: <other doc.md#here>\n"
                  "[f]: <C:/local/archive.md>\n[g]: https://example.org/archive.md")
        result = check.history_archive()["relocated"](source, "JOURNAL.md", vars(check))
        self.assertEqual(result, source.replace("README.md", "../README.md")
                                      .replace("<#local", "<../JOURNAL.md#local")
                                      .replace("<other", "<../other"))

    def test_history_archive_only_change_checks_losses_without_adding_closure(self):
        self.write("docs/kanban.json", '{"writing":"ko-KR"}')
        title = "## 2025-05-10 SITE-1 결과 (완료)\n"
        self.kanban_fixture("", title + "[상세](history/may.md#r1)\n")
        page = '<a id="r1"></a>\n\n' + title + 'SITE-1 검증 통과.\n'
        self.write("docs/history/may.md", page)
        self.commit_all()
        options = ("--changed", "--strict-warnings")
        self.write("docs/history/may.md", page.replace("통과", "실패"))
        result, out = self.run_check(*options)
        self.assertNotEqual(result, 0, out)
        self.assertIn("이전 근거", out)
        self.write("docs/history/may.md", page + "SITE-1 재시험 2건 통과.\n")
        result, out = self.run_check(*options)
        self.assertEqual(result, 0, out)
        result, out = self.run_check(*options, "--closed-id", "SITE-1")
        self.assertNotEqual(result, 0, out)
        self.assertIn("새 완료", out)

    def test_history_transfer_must_still_link_each_record_to_its_own_title(self):
        a = "## 2026-01-01 OLD-1 첫 결과 (완료)\n"
        b = "## 2026-01-02 OLD-2 둘째 (완료)\n"
        source = self.write("docs/JOURNAL.md", a + "시험 3건 통과\n" + b + "검증 2건 통과\n")
        self.commit_all()
        page = self.write("docs/history/jan.md", check.read(source))
        link = lambda title: "[상세](history/jan.md#" + check.slug(title[3:].strip()) + ")\n"
        def transferred():
            return check.history_archive()["transfers"](self.root, [source], {source, page}, vars(check))[0]
        self.write("docs/JOURNAL.md", a + link(b) + b + link(a))
        self.assertFalse(transferred())
        self.write("docs/JOURNAL.md", a + link(a) + b + link(b))
        self.assertEqual(set(transferred()), {"OLD-1", "OLD-2"})
        self.write("docs/JOURNAL.md", a + link(a) + b + "<!-- " + link(b).strip() + " -->\n")
        self.assertEqual(set(transferred()), {"OLD-1"})

    def test_history_reference_definitions_are_checked_on_move_and_later_edits(self):
        self.write("docs/kanban.json", '{"writing":"ko-KR"}')
        title = "## 2025-05-10 SITE-1 결과 (완료)\n"
        body = "SITE-1 검증 통과. [자료][d]\n\n## 링크\n\n[d]: "
        self.kanban_fixture("", title + body + "README.md\n")
        self.commit_all()
        self.write("docs/JOURNAL.md", title + "[상세](history/may.md#r1)\n")
        page = '<a id="r1"></a>\n\n' + title + body
        def check_page(path, *extra):
            self.write("docs/history/may.md", page + path + "\n")
            return self.run_check("--changed", "--strict-warnings", *extra)
        both = ("--history", "docs/JOURNAL.md", "--history", "docs/history/may.md")
        for options in ((), both):
            result, out = check_page("../TODO.md", *options)
            self.assertNotEqual(result, 0, out)
            self.assertIn("이전 근거", out)
            result, out = check_page("../README.md", *options)
            self.assertEqual(result, 0, out)
        self.commit_all()
        for options in ((), both):
            result, out = check_page("../TODO.md", *options)
            self.assertNotEqual(result, 0, out)
            self.assertIn("이전 근거의 참조 링크", out)

    def test_history_reopening_and_combined_evidence(self):
        self.kanban_fixture("", """### 2025-01-01 — A-1 first (Done)
### 2025-01-01 — A-2 first (Done)
### 2025-01-01 — A-3 first (Done)

| ID | Status | Date |
|---|---|---|
| A-1 | 진행 중 | 2025-01-02 |
| A-2 | Reopened | 2025-01-02 |

| ID | 닫은 날 · 근거 |
|---|---|
| A-3 | 2025-01-02 · 취소 |
| A-4 | 2025-01-02 |
| A-5 | 2025-01-02 · 검증 실패 |
| A-6 | 2025-01-02 · 미검증 |
| A-7 | 2025-01-02 · 실패 0건, 통과 |
""")
        self.assertEqual([c["id"] for c in self.board_data()["cards"]], ["A-7"])

    def test_dependency_flags_are_independent_of_console(self):
        self.kanban_fixture("| Ready | T-1 | |\n| Ready | T-2 | T-1 |\n"
                            "| Ready | T-3 | T-4 |\n| Ready | T-4 | T-3 |\n")
        for ko in (False, True):
            with patch.object(check, "korean_console", return_value=ko):
                cards = {c["id"]: c for c in self.board_data()["cards"]}
                self.assertTrue(cards["T-2"]["dependencyOnly"])
                self.assertEqual(cards["T-3"]["group"], "waiting")
                self.assertIn("선행 순환" if ko else "Cycle or dependency", self.run_check("--kanban")[1])
                self.write("docs/STATUS.md", "x"*1100)
                self.assertIn("현재 요약" if ko else "current summary", self.run_check("--status-kb","1")[1])

    def test_board_index_section_dates(self):
        history = """## 2025-12-01

| 작업 및 검증 근거 | 결과 | 커밋 |
|---|---|---|
| [ABC-1](task.md) | Passed | 1234567 |

## 2025-12-31 ~ 2026-01-04

| 날짜 | 작업 및 검증 근거 | 결과 |
|---|---|---|
| 01-02 | ABC-2 | Passed |
| 12-30 | ABC-3 | Passed |

## Notes

| 날짜 | 작업 및 검증 근거 | 결과 |
|---|---|---|
| 01-02 | ABC-4 | Passed |
"""
        self.assertEqual([(key, date) for key, date, *_ in check.history_table_entries(history.splitlines())],
                         [("ABC-1", "2025-12-01"), ("ABC-2", "2026-01-02")])

    def test_history_table_keeps_the_owner_of_a_finished_card(self):
        self.write("docs/TODO.md", "열린 작업 없음\n")
        self.write("docs/HISTORY.md", "| ID | 작업 | 상태 | 완료일 | 담당 | 결과 |\n|---|---|---|---|---|---|\n"
                   "| ABC-1 | 하나 | 완료 | 2026-01-02 | Codex | 통과 |\n| ABC-2 | 둘 | 완료 | - | - | 통과 |\n")
        self.assertEqual({c["id"]: (c["owner"], c["update"]) for c in self.board_data()["cards"]},
                         {"ABC-1": ("Codex", "2026-01-02"), "ABC-2": ("", "")})

    def test_board_terminal_table_and_heading_precedence(self):
        history = """| ID | Status | Title | Date |
|---|---|---|---|
| A-1 | Done | Duplicate | 2026-01-02 |
| A-2 | Cancelled | Withdrawn | 2026-01-02 |
| A-3 | ✅ | Delivered | 2026-01-02 |
| A-4 | Completed | Task | 2026-01-02 |
| A-5 | Active | Open | 2026-01-02 |
| A-6 | Done | Task | 2026-01-02 |

### 2026-01-02 — A-1 detail (Done)
### 2026-01-01 — A-2 detail (Done)
### 2026-01-01 — A-3 detail (Cancelled)
### A-4 detail (Cancelled)
### 2026-01-02 — A-6 detail (Cancelled)
"""
        self.kanban_fixture("", history)
        cards = {c["id"]:c for c in self.board_data()["cards"]}
        self.assertEqual(set(cards), {"A-1","A-3"})
        self.assertIn("detail", cards["A-1"]["title"])
        self.assertEqual(cards["A-3"]["title"], "Delivered")
        self.assertNotEqual(check.task_signature(history,"history"),
                            check.task_signature(history.replace("A-3 | ✅","A-3 | Active"),"history"))

    def test_board_tree_history_and_markdown(self):
        self.write("docs/TODO.md", """| 순서 | 상태 | ID | 할 일 |
|---|---|---|---|
| 1 | 진행 중 | EMS-W70 | Parent |
| ↳ 1.1 | 진행 중 | EMS-W70-50 | Child |
| ↳ 1.1.1 | 진행 중 | [EMS-W70-50-03](#ems-w70-50-03) | Grandchild |
| ↳ 1.2 | Ready | EMS-W70-51 | Sibling |

### EMS-W70-50-03
- [x] One step
""")
        self.write("docs/HISTORY.md", """## EMS-W70-50-01 first (Done)
## EMS-W70-50-01 duplicate (완료)
## EMS-W70-50-03 reopened (완료)
## EMS-W70-50-02 removed (Cancelled)
## EMS-W70-49-01 earlier (완료)
- EMS-W70-99 mentioned only
""")
        data=self.board_data()
        cards={c["id"]:c for c in data["cards"]}
        self.assertEqual(len(cards),6)
        self.assertEqual(cards["EMS-W70-51"]["parentId"],"EMS-W70")
        self.assertEqual(cards["EMS-W70-49-01"]["parentId"],"EMS-W70")
        self.assertEqual(cards["EMS-W70-50-03"]["parentId"],"EMS-W70-50")
        self.assertEqual(len(cards["EMS-W70-50-03"]["steps"]),1)
        for key,counts in [("EMS-W70",(2,5)),("EMS-W70-50",(1,2))]:
            self.assertEqual((cards[key]["childDone"],cards[key]["childCount"]),counts)
        md=check.board_markdown(data,{src:self.root/name for src,name in
                                    [("todo","TODO.md"),("history","HISTORY.md")]})
        self.assertIn("\n    - [EMS-W70-50]",md)
        self.assertIn("\n        - [EMS-W70-50-03](TODO.md#ems-w70-50-03",md)
        self.assertEqual(md.count("[EMS-W70-50-03]"),1)
        self.assertEqual(md.count("[EMS-W70-51]"),2)
        self.assertIn("EMS-W70 › 51",md)
        self.assertIn("2 / 5",md)

    def test_board_tree_never_guesses_open_parent(self):
        header="| 순서 | ID | 상태 |\n|---|---|---|\n"
        self.write("docs/TODO.md",header+
                   "| 1 | DOC-12 | Ready |\n| ↳ 1.1 | DOC-12.C02 | Ready |\n"
                   "| 2 | DOC-13 | Ready |\n| ↳ 2.1 | DOC-12-1 | Ready |\n"
                   "| 3 | DOC-14 | Ready |\n| ↳ 4.1 | DOC-14-1 | Ready |\n"
                   "| 5 | DOC-15 | Ready |\n| 6 | DOC-15-1 | Ready |\n"
                   "| 7 | DOC-17 | Ready |\n| ↳ 8 | DOC-17-1 | Ready |\n"
                   "| 9 | DOC-16 | Ready |\n\n"+header+"| ↳ | DOC-16-1 | Ready |\n")
        data=self.board_data()
        self.assertEqual([(c["id"],c["parentId"]) for c in data["cards"] if "parentId" in c],
                         [("DOC-12.C02","DOC-12")])
        for key in ("DOC-12-1","DOC-14-1","DOC-16-1","DOC-17-1"):
            self.assertTrue(any(key in w and "↳" in w for w in data["warnings"]))

    def test_board_tree_id_marker_and_duplicate_scope(self):
        self.write("docs/TODO.md","| ID | Status |\n|---|---|\n"
                   "| P-1 | Ready |\n| ↳ P-1-1 | Ready |\n| ↳ P-1-2 | Ready |\n")
        self.write("docs/PENDING.md","### P-1-2 blocked\n")
        data=self.board_data()
        self.assertEqual([c["id"] for c in data["cards"] if "parentId" in c],["P-1-1"])
        self.assertTrue(any("P-1-2" in w and "↳" in w for w in data["warnings"]))

    def test_board_keeps_pending_heading_separate_from_ready_todo(self):
        import argparse
        args = argparse.Namespace(docs_dir=None, todo=None, pending=None, history=[])
        self.write("docs/TODO.md", "| 상태 | ID |\n|---|---|\n| Ready | CARD-101 |\n")
        for title in ("CARD-101", "CARD-101 현장 확인"):
            with self.subTest(title=title):
                self.write("docs/PENDING.md", f"### {title}\n범위키: site\n")
                paths = check.board_paths(self.root, args)
                data = check.board_snapshot(self.root, paths)
                self.assertEqual([(c["source"], c["group"]) for c in data["cards"]],
                                 [("todo", "waiting"), ("pending", "waiting")])
                self.assertEqual(data["cards"][1]["anchor"], check.slug(title))
                self.assertEqual(len(data["warnings"]), 1)
                self.assertIn("PENDING.md#", check.board_markdown(data, paths))

    def test_board_prefers_pending_table_and_ignores_reference_headings(self):
        import argparse
        args = argparse.Namespace(docs_dir=None, todo=None, pending=None, history=[])
        self.write("docs/TODO.md", "| 상태 | ID |\n|---|---|\n| Ready | CARD-101 |\n")
        self.write("docs/PENDING.md", "| ID | 무엇 |\n|---|---|\n| CARD-101 | 현장 검증 |\n\n"
                   "### CARD-101\n### CARD-101 현장 확인\n### 참고 CARD-202\n")
        data = check.board_snapshot(self.root, check.board_paths(self.root, args))
        self.assertEqual([(c["source"], c["id"]) for c in data["cards"]],
                         [("todo", "CARD-101"), ("pending", "CARD-101")])
        self.assertEqual(data["cards"][1]["title"], "현장 검증")
        self.assertEqual(len(data["warnings"]), 1)

    def test_board_rejects_false_ready_and_cancelled_history(self):
        import argparse
        self.write("docs/TODO.md","| 상태 | ID | 무엇 | 선행 ID |\n|---|---|---|---|\n"
                   "| Ready | CARD-101 | LINQ | CARD-102 |\n")
        self.write("docs/HISTORY.md","### 2026-12-19 — CARD-102 / 초기 (Done)\n"
                   "- 2026-12-19 · 테스트 통과\n"
                   "### 2026-12-20 — CARD-102 / 취소 (Cancelled)\n")
        paths=check.board_paths(self.root,argparse.Namespace(docs_dir=None,todo=None,pending=None,history=[]))
        data=check.board_snapshot(self.root,paths)
        self.assertEqual([(c["id"],c["group"]) for c in data["cards"]],[("CARD-101","waiting")])

    def test_queue_controls_can_identify_locked_documents(self):
        self.write("docs/TODO.md","# Locked")
        with patch.object(check,"localized_file",side_effect=PermissionError) as read, \
             patch.object(check,"ensure_board") as connect, contextlib.redirect_stderr(io.StringIO()):
            for flag in ("-status","-pause","-stop"):
                self.assertEqual(self.run_check("--todo","docs/TODO.md",flag)[0],1)
            read.assert_not_called()
            self.assertEqual(connect.call_count,3)

    def test_board_identity_separates_document_sets(self):
        import argparse
        paths=check.board_paths(self.root,argparse.Namespace(docs_dir=None,todo=None,pending=None,history=[]))
        other={**paths,"todo":self.root/"docs/OTHER.md"}
        self.assertNotEqual(check.board_identity(self.root,paths),check.board_identity(self.root,other))

    def test_board_rejects_paths_outside_repo(self):
        import argparse
        with self.assertRaises(ValueError):
            check.board_paths(self.root,argparse.Namespace(docs_dir=None,todo="../TODO.md",pending=None,history=[]))

    def test_nested_index_encoded_space_reference(self):
        self.write("docs/README.md",'[x](<nested/file name.md> "title")\n[y][ref]\n[ref]: nested/한글.md')
        self.write("docs/nested/file name.md","[y](%ED%95%9C%EA%B8%80.md)")
        self.write("docs/nested/한글.md","# Child")
        self.assertEqual(self.run_check()[0],0)

    def test_missing_registry_is_error(self):
        self.assertEqual(self.run_check("--registry","missing.md")[0],1)

    def test_missing_docs_is_error(self):
        self.assertEqual(self.run_check("--docs-dir","missing")[0],1)

    def test_nested_orphan(self):
        self.write("docs/deep/orphan.md","# Unlinked")
        self.assertIn("docs/deep/orphan.md",self.run_check()[1])
        self.assertEqual(self.run_check()[0],1)

    def test_code_and_comments_not_links_or_tables(self):
        self.write("docs/README.md",'~~~md\n[x](missing.md)\n|a|b|\n|---|---|\n|x|\n~~~\n'
                   '<!-- [x](missing.md) -->\n'+chr(96)+'[x](missing.md)'+chr(96)+'\n    [x](missing.md)\n')
        self.assertEqual(self.run_check()[0],0)

    def test_file_missing_but_anchor_not_claimed(self):
        self.write("docs/README.md","[anchor](#unknown)\n[x](gone.md)")
        self.assertEqual(len(check.broken_links(self.root,check.markdown_files(self.root))),1)

    def test_table_needs_header_separator(self):
        self.write("docs/README.md","|not a table|\n|text|two|\n\n|a|b|\n|---|---|\n|one|\n")
        self.assertEqual(len(check.column_mismatch(self.root,check.markdown_files(self.root))),1)

    def test_table_escaped_pipe(self):
        self.assertEqual(check.cells(r"| a\|b | c |"),2)

    def test_warning_not_error(self):
        self.write("docs/README.md","x"*1600)
        self.assertEqual(self.run_check()[0],0)
        self.assertEqual(self.run_check("--strict-warnings")[0],1)

    def test_changed_still_checks_all_links(self):
        self.write("docs/README.md","[x](missing.md)")
        self.assertEqual(self.run_check("--changed")[0],1)

    def test_git_unicode_dedup_changed_scope(self):
        subprocess.run(["git","init","-q",str(self.root)],check=True)
        self.write("docs/한글.md","# Child")
        self.write("docs/README.md","[x](한글.md)")
        subprocess.run(["git","-C",str(self.root),"add","."],check=True,capture_output=True)
        paths=check.markdown_files(self.root)
        self.assertEqual(len(paths),len(set(paths)))
        self.assertIn(self.root/"docs/한글.md",paths)
        self.assertEqual(self.run_check("--changed")[0],0)

    def test_build_trees_pruned(self):
        self.write("target/generated/bad.md","[x](missing.md)")
        self.assertEqual(self.run_check()[0],0)

    def test_changed_staged_before_first_commit(self):
        subprocess.run(["git","init","-q",str(self.root)],check=True)
        self.write("docs/README.md","|a|b|\n|---|---|\n|one|\n")
        subprocess.run(["git","-C",str(self.root),"add","."],check=True,capture_output=True)
        self.assertEqual(self.run_check("--changed")[0],1)

    def test_custom_docs_directory_registry_detection(self):
        self.write("manual/index.md","# Index")
        self.write("README.md","[index](manual/index.md)")
        self.assertEqual(self.run_check("--docs-dir","manual")[0],0)

    def test_nested_list_broken_and_valid_links(self):
        self.write("docs/README.md","- Parent\n    - [child](nested/child.md)")
        self.write("docs/nested/child.md","# Child")
        self.assertEqual(self.run_check()[0],0)
        self.write("docs/README.md","- Parent\n    - [child](missing.md)")
        self.assertIn("missing.md",self.run_check()[1])
        self.assertEqual(self.run_check()[0],1)

    def test_empty_table_cells(self):
        for row in ("| x ||","|| x |","|||"):
            self.assertEqual(check.cells(row),2)
        self.write("docs/README.md","|a|b|\n|---|---|\n| x ||\n|| x |\n|||\n")
        self.assertEqual(self.run_check()[0],0)

    def test_nongit_changed_falls_back(self):
        self.write("docs/README.md","|a|b|\n|---|---|\n|one|\n")
        self.assertEqual(self.run_check("--changed")[0],1)
        with patch.object(check,"git_lines",return_value=None):
            self.assertEqual(self.run_check("--changed")[0],1)

    def test_multiline_code_span_and_escaped_bracket(self):
        tick=chr(96)
        self.write("docs/README.md",tick+"hello\n[x](missing.md)\n"+tick+r"\[x](missing.md)")
        self.assertEqual(self.run_check()[0],0)

    def test_custom_docs_index_without_root_entry(self):
        self.write("manual/README.md","# Manual")
        (self.root/"AGENTS.md").unlink()
        self.assertEqual(self.run_check("--docs-dir","manual")[0],0)

    def git(self,*args):
        result = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t",
                                 "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
        return result.stdout.decode("utf8").strip()

    def commit_all(self):
        self.git("init","-q")
        self.git("add",".")
        self.git("commit","-qm","base")

    def test_no_docs_folder_skips_reachability(self):
        shutil.rmtree(self.root/"docs")
        self.write("AGENTS.md","# Agents")
        result,out=self.run_check()
        self.assertEqual(result,0)
        self.assertIn("건너뜀",out)

    def test_changed_reports_only_related_errors(self):
        self.write("docs/README.md","[x](missing.md)\n[n](new.md)")
        self.write("docs/new.md","# New")
        self.commit_all()
        result,out=self.run_check("--changed")
        self.assertEqual(result,0)
        self.assertIn("기존 오류: 1",out)
        self.write("docs/new.md","[y](gone.md)")
        result,out=self.run_check("--changed")
        self.assertEqual(result,1)
        self.assertIn("gone.md",out)
        self.assertNotIn("missing.md",out)
        self.assertEqual(self.run_check()[0],1)

    def test_blocked_board_prints_the_same_cards(self):
        self.write("docs/TODO.md","| ID | Status | Task |\n|---|---|---|\n| CARD-7 | Ready | Portable board |\n")
        for error in (ValueError("no port"),PermissionError("no home")):
            with self.subTest(error=error),patch.object(check,"ensure_board",side_effect=error), \
                    contextlib.redirect_stderr(io.StringIO()) as notes:
                code,out=self.run_check("--board","ensure","--no-open")
                self.assertEqual(code,1)
                self.assertIn("[CARD-7](TODO.md) **Portable board**",out)
                self.assertIn(str(error),notes.getvalue())
        with patch.object(check,"ensure_board",side_effect=ValueError("busy")), \
                contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            self.run_check("--board","stop")

    def test_board_document_follows_the_task_list(self):
        rows="| ID | 상태 | 작업 |\n|---|---|---|\n| [CARD-7](#card-7) | {} | 이식 |\n\n## CARD-7\n\n내용\n"
        self.write("docs/README.md","[tasks](TODO.md)\n[history](JOURNAL.md)")
        self.write("docs/TODO.md",rows.format("착수 가능"))
        self.write("docs/JOURNAL.md","".join(f"### OLD-{n} · 2026-12-{n:02} (완료)\n\n통과\n\n" for n in range(1,13)))
        self.assertEqual(self.run_check("--board","file")[0],0)
        view=self.root/"docs/KANBAN.md"
        first=view.read_bytes()
        text=first.decode()
        self.assertIn("## 착수 가능\n\n- [CARD-7](TODO.md#card-7)",text)
        self.assertEqual(text.count("[OLD-"),10)
        self.assertNotIn("[OLD-2]",text)
        # Another user's display language and repeated runs leave the shared file alone.
        with patch.object(check,"system_language",return_value="en-US"):
            self.assertIn("변경 없음",self.run_check("--board","file")[1])
        self.assertEqual(view.read_bytes(),first)
        self.assertEqual(self.run_check("--strict-warnings")[0],0)
        self.write("docs/README.md","[tasks](TODO.md)\n[history](JOURNAL.md)\n[archive](archive-2025.md)")
        self.write("docs/archive-2025.md","### PAST-1 · 2025-01-01 (완료)\n\n통과\n")
        self.assertEqual(self.run_check("--history","docs/archive-2025.md","--strict-warnings")[0],0)
        self.write("docs/TODO.md",rows.format("진행 중"))
        code,out=self.run_check("--strict-warnings")
        self.assertEqual(code,1)
        self.assertIn("docs/KANBAN.md: 작업 문서와 다름",out)
        self.assertEqual(self.run_check("--board","file")[0],0)
        self.assertIn("## 진행 중\n\n- [CARD-7]",view.read_text("utf8"))
        self.assertEqual(self.run_check("--strict-warnings")[0],0)

    def test_board_document_keeps_manual_edits(self):
        self.write("docs/TODO.md","| ID | 상태 | 작업 |\n|---|---|---|\n| CARD-7 | 착수 가능 | 이식 |\n")
        self.run_check("--board","file")
        view=self.root/"docs/KANBAN.md"
        for text in (view.read_text("utf8")+"- 메모\n","# 내 칸반\n"):
            view.write_text(text,"utf8")
            with self.subTest(text=text[-6:]),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                self.run_check("--board","file")
            self.assertEqual(view.read_text("utf8"),text)

    def test_browser_requires_a_desktop(self):
        for platform,env,opened in (("linux",{},0),("linux",{"DISPLAY":":0"},1),("darwin",{},1)):
            with self.subTest(platform=platform,env=env),patch("webbrowser.open",return_value=True) as browser, \
                    patch.dict(check.os.environ,env,clear=True),patch.object(check.os,"name","posix"), \
                    patch.object(check.sys,"platform",platform):
                if opened:
                    check.open_browser("http://127.0.0.1:1/")
                else:
                    with self.assertRaises(OSError):
                        check.open_browser("http://127.0.0.1:1/")
                self.assertEqual(browser.call_count,opened)

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_language_gate_checks_changed_prose_and_board(self,_system):
        self.write("docs/README.md","[작업](TODO.md)")
        old = "# Old tasks from another team\n"
        self.write("docs/TODO.md",old)
        self.commit_all()
        self.write("docs/TODO.md",old + "| 작업 | 다음 행동 |\n|---|---|\n| 작업 확인 | Check the new results |\n")
        for args in (("--changed",), (), ("--board","check")):
            result,out=self.run_check(*args,"--strict-warnings")
            self.assertEqual(result,1,out)
            self.assertIn("docs/TODO.md:4 · ko-KR",out)
            self.assertNotIn("docs/TODO.md:1 ·",out)
        self.assertIn("docs/TODO.md:1 ·",self.run_check("--check-language")[1])
        self.write("docs/TODO.md",old+"## 작업 확인\n")
        self.assertEqual(self.run_check("--changed","--strict-warnings")[0],0)
        self.write("docs/new.md","# Review the report\n")
        self.assertIn("docs/new.md:1 · ko-KR", self.run_check("--changed")[1])

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_language_checks_only_changed_cells(self,_system):
        self.write("docs/README.md","[작업](TODO.md)")
        table="| 작업 | 확인일 |\n|---|---|\n| Review old report | 2026-10-01 |\n"
        self.write("docs/TODO.md",table)
        self.commit_all()
        self.write("docs/TODO.md",table.replace("10-01","10-02")+"\nVisual Studio Code\n")
        result,out=self.run_check("--changed","--strict-warnings")
        self.assertEqual(result,0,out)
        self.write("docs/TODO.md",table.replace("old report","new report 한"))
        self.assertIn("docs/TODO.md:3 · ko-KR",self.run_check("--changed")[1])

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_moved_row_uses_id_when_inserting_another_task(self,_system):
        self.write("docs/README.md","[작업](TODO.md)")
        head="| ID | 작업 | 갱신일 |\n|---|---|---|\n"
        row="| LANG-12 | Check older items | 2026-10-01 |\n| DOC-12.C02 | Verify older items | 2026-10-01 |\n"
        self.write("docs/TODO.md",head+row)
        self.commit_all()
        inserted="| LANG-13 | Check new items | 2026-10-02 |\n"
        self.write("docs/TODO.md",head+inserted+row.replace("10-01","10-02"))
        out=self.run_check("--changed")[1]
        self.assertIn("docs/TODO.md:3 · ko-KR",out)
        self.assertNotIn("docs/TODO.md:4 · ko-KR",out)
        self.assertNotIn("docs/TODO.md:5 · ko-KR",out)

    def test_language_exceptions_and_explicit_target(self):
        path=self.write("docs/notes.md", "# Windows SDK · UTF-8 · office-legal\n"
                        "> An exact quote from the source\n"
                        "~~~sh\nrun a command\n~~~\n"
                        "본문 · [docs-canon](https://example.org) · `git status --short`\n"
                        "<!-- preserve this original statement -->\n"
                        "## Check the results\n")
        other=self.write("docs/notes-en.md","Keep this translation unchanged")
        multi=self.write("README.md","<!-- docs-canon:writing multilingual -->\nAn English guide")
        explicit=self.write("docs/guide.md","<!-- docs-canon:writing en -->\n# English guide\n한국어로 쓴 문장")
        found=check.writing_checks()["warnings"](self.root,[path,other,multi,explicit],{},"ko",vars(check))
        self.assertEqual(found,["docs/notes.md:8 · ko 작성 언어 확인","docs/guide.md:3 · en 작성 언어 확인"])

    def test_changed_in_repository_subfolder(self):
        table="| 상태 | ID |\n|---|---|\n| 진행 중 | [SUB-1](#sub-1) |\n{}\n## SUB-1\n"
        self.write("app/README.md","[tasks](docs/TODO.md)\n[history](docs/JOURNAL.md)\n[shared](../shared.md)")
        shared=self.write("shared.md","# Shared")
        self.write("app/docs/TODO.md",table.format(""))
        self.write("app/docs/JOURNAL.md","### OLD-1\n- 2026-12-20 · 회귀 통과\n")
        self.commit_all()
        self.git("config","diff.relative","true")
        self.write("outside.md","[x](unrelated.md)")
        self.root=self.root/"app"
        self.assertEqual(self.run_check("--changed","--strict-warnings")[0],0)
        self.write("docs/TODO.md",table.format("| 진행 중 | SUB-2 |\n")+"[x](missing.md)\n")
        self.write("docs/JOURNAL.md","# History\nReview the new results.\n")
        with patch.object(check,"system_language",return_value="ko-KR"):
            result,out=self.run_check("--changed","--auto-ids")
        self.assertIn("docs/JOURNAL.md:2 · ko-KR",out)
        self.assertEqual(result,1)
        self.assertIn("docs/TODO.md: missing.md",out)
        self.assertIn("자동 감지한 갱신 ID: SUB-2\n",out)
        self.assertIn("OLD-1 — 이전 이력 항목 소실",out)
        self.assertIn("사라진 ID 1개 OLD-1",out)
        shared.unlink()
        self.assertIn("    README.md: ../shared.md\n",self.run_check("--changed")[1])

    def test_changed_rename_breaks_unchanged_source(self):
        self.write("docs/README.md","[a](a.md)")
        self.write("docs/a.md","# A")
        self.commit_all()
        self.git("mv","docs/a.md","docs/b.md")
        result,out=self.run_check("--changed")
        self.assertEqual(result,1)
        self.assertIn("docs/README.md: a.md",out)

    def test_link_case_mismatch_is_error(self):
        # Windows 에서는 파일이 "있다"고 나오지만 Linux CI 에서는 깨지는 링크.
        self.write("docs/README.md","[x](Nested/Child.MD)")
        self.write("docs/nested/child.md","# Child")
        result,out=self.run_check()
        self.assertEqual(result,1)
        self.assertIn("Nested/Child.MD",out)
        self.write("docs/README.md","[x](nested/child.md)")
        self.assertEqual(self.run_check()[0],0)

    def test_dotnet_trees_pruned(self):
        for folder in (".vs","TestResults"):
            self.write(f"{folder}/bad.md","[x](missing.md)")
        self.assertEqual(self.run_check()[0],0)

    def test_anchor_warning(self):
        self.write("docs/README.md","# 시작 하기\n## API `v2` 설명\n## 같은\n## 같은\n"
                   "[a](#시작-하기)\n[b](guide.md#api-v2-설명)\n[c](#같은-1)\n[d](#ID-x)\n<a id=\"id-x\"></a>\n")
        self.write("docs/guide.md","# Guide\n\n## API `v2` 설명\n[back](README.md)")
        result,out=self.run_check("--strict-warnings")
        self.assertEqual(result,0,out)
        self.write("docs/README.md","# 시작\n[a](#없는-제목)\n[g](guide.md)")
        result,out=self.run_check()
        self.assertEqual(result,0)
        self.assertIn("앵커 미일치 경고 (GitHub 제목 규칙): 1",out)

    def test_done_item_in_todo_warns(self):
        self.write("docs/README.md","[t](TODO.md)")
        self.write("docs/TODO.md","- [ ] A\n- [x] B\n```\n- [x] C\n```\n")
        result,out=self.run_check()
        self.assertEqual(result,0)
        self.assertIn("docs/TODO.md:2",out)
        self.assertNotIn("docs/TODO.md:4",out)
        self.assertEqual(self.run_check("--strict-warnings")[0],1)

    def test_done_task_table_warns_without_flagging_completed_subscope(self):
        self.write("docs/README.md", "[TODO](TODO.md)\n[History](HISTORY.md)")
        table = ("| ID | 상태 | 코드 | 다음 행동 |\n|---|---|---|---|\n"
                 "| TASK-1 | **완료** | 완료 | — |\n"
                 "| TASK-2 | 검증 남음 | 완료 | 시험 서버 검증 실행 |\n"
                 "| TASK-3 | `Cancelled` | 해당 없음 | — |\n\n"
                 "| ID | Status |\n|---|---|\n| TASK-4 | Done |\n")
        todo = self.write("docs/TODO.md", table)
        history = self.write("docs/HISTORY.md", table)
        self.assertEqual(check.done_items(self.root, [todo, history]),
                         ["docs/TODO.md:3", "docs/TODO.md:5", "docs/TODO.md:9"])

    def write_updated_todo(self, rows, details, name="docs/TODO.md"):
        self.write("docs/README.md", f"[TODO]({Path(name).name})")
        self.write(name, "# TODO\n\n| ID | 상태 |\n|---|---|\n" + "\n".join(rows)
                   + "\n\n## 상세\n\n" + details)

    def test_updated_todo_checks_requested_order(self):
        self.write_updated_todo(
            ["| [TASK-12](#task-12) | 진행 중 |",
             "| [TASK-1](#task-1--후속) | 진행 중 |",
             "| TASK-8 | 착수 가능 |"],
            '<a id="task-12"></a>\n### TASK-12 개요\n\n### TASK-1 — 후속\n',
        )
        result, out = self.run_check("--updated-id", "TASK-12", "--updated-id", "TASK-1")
        self.assertEqual(result, 0, out)
        result, out = self.run_check("--updated-id", "TASK-1", "--updated-id", "TASK-12")
        self.assertEqual(result, 1, out)
        self.assertIn("갱신 업무 상단 배치·하단 링크: 2", out)

    def test_updated_todo_requires_same_id_and_lower_target(self):
        self.write_updated_todo(
            ['| <a id="task-3"></a> [TASK-3](#task-3) | 진행 중 |',
             "| [TASK-1](#task-10) | 진행 중 |",
             "| TASK-2 | 진행 중 |"],
            "### TASK-10\n\n### TASK-2\n",
            name="docs/WORK.md",
        )
        result, out = self.run_check("--todo", "docs/WORK.md", "--updated-id", "TASK-3",
                                     "--updated-id", "TASK-1", "--updated-id", "TASK-2")
        self.assertEqual(result, 1, out)
        self.assertIn("갱신 업무 상단 배치·하단 링크: 3", out)

    def test_updated_todo_detects_duplicate_or_hidden_anchor(self):
        self.write_updated_todo(
            ["| [TASK-1](#task-1) | 진행 중 |",
             "| [TASK-2](#task-2) | 진행 중 |"],
            '<a id="task-1"></a>\n### TASK-1\n\n<!-- <a id="task-2"></a> -->\n',
        )
        result, out = self.run_check("--updated-id", "TASK-1", "--updated-id", "TASK-2")
        self.assertEqual(result, 1, out)
        self.assertIn("갱신 업무 상단 배치·하단 링크: 2", out)

    def test_changed_todo_prompts_for_updated_ids(self):
        self.commit_all()
        self.write_updated_todo(["| [TASK-1](#task-1) | 진행 중 |"], "### TASK-1\n")
        result, out = self.run_check("--changed")
        self.assertEqual(result, 0, out)
        self.assertIn("TODO 변경 감지", out)
        result, out = self.run_check("--changed", "--updated-id", "TASK-1")
        self.assertEqual(result, 0, out)
        self.assertNotIn("TODO 변경 감지", out)

    def write_history(self, text):
        self.write("docs/README.md", "[이력](HISTORY.md)")
        return self.write("docs/HISTORY.md", text)

    def test_history_compaction_signals_are_warnings(self):
        verify = "- 검증: Debug·Release Rebuild 오류 0·경고 3, Run-Tests 두 구성 12묶음 통과\n"
        rounds = "".join(f"## 2026-11-0{n} — UI-10 단계 {n}\n{verify}" for n in range(1, 4))
        self.write_history("# 이력\n## 현재 상태 (2026-10-28)\n" + rounds + "x" * 2048)
        result, out = self.run_check("--history-kb", "1")
        self.assertEqual(result, 0, out)
        self.assertIn("이력 압축 후보", out)
        self.assertIn("KB > 1KB", out)
        self.assertIn("UI-10×3", out)
        self.assertIn("현재 상태 제목 1곳", out)
        self.assertIn("같은 꼴 줄 1종 3줄", out)
        self.assertEqual(self.run_check("--strict-warnings", "--history-kb", "1")[0], 1)

    def test_history_signals_ignore_other_docs_and_non_task_ids(self):
        self.write("docs/README.md", "## UTF-8 a\n## UTF-8 b\n## UTF-8 c\n## A-1\n## A-1\n## A-1\n[이력](HISTORY.md)")
        self.write("docs/HISTORY.md", "## UTF-8 a\n## UTF-8 b\n## UTF-8 c\n")
        out = self.run_check()[1]
        self.assertIn("이력 압축 후보 (rules.md 「이력 압축」): 0", out)

    def test_history_lost_ids_against_head(self):
        self.write_history("# 이력\n- 2026-11-01 IOTGW-MOD-01 끝\n- 2026-11-02 UI-6-04 끝\n")
        self.commit_all()
        self.write("docs/HISTORY.md", "# 이력\n- 2026-11-02 UI-6-04 끝\n")
        result, out = self.run_check("--changed")
        self.assertEqual(result, 0, out)
        self.assertIn("HEAD 대비 사라진 ID 1개 IOTGW-MOD-01", out)


    def lifecycle(self, todo="", pending="", history="", history_name="COMPLETED.md"):
        self.write("docs/README.md", f"[작업](TODO.md) [대기](PENDING.md) [이력]({history_name})")
        # This fixture models a project whose records are always written in Korean.
        self.write("docs/kanban.json", '{"writing":"ko"}')
        self.write("docs/TODO.md", todo or "현재 착수할 작업이 없다.")
        self.write("docs/PENDING.md", "# 대기\n" + pending)
        self.write("docs/" + history_name, "# 이력\n" + history)

    active = ("| 순서 | 상태 | ID | 다음 |\n|---|---|---|---|\n"
              "| 1 | 검증 남음 | [DOC-12](#doc-12) | 담당자가 두 버전 확인 |\n\n"
              "### DOC-12\n\n환경 변경으로 재점검. 두 파일명 일치 시 완료.\n")
    past = "### DOC-12\n\n- 2026-10-02 버전 1 파일명 검증 통과\n"

    def test_multiple_reopens_and_new_closure_evidence(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        self.lifecycle(self.active, history=self.past)
        opts = ("--changed", "--updated-id", "DOC-12", "--strict-warnings")
        rc, out = self.run_check(*opts)
        self.assertEqual(rc, 0, out)
        self.commit_all()
        self.lifecycle(history=self.past)
        rc, out = self.run_check("--changed", "--closed-id", "DOC-12")
        self.assertEqual(rc, 1, out)
        self.assertIn("새 완료", out)
        revised = self.past + "- 2026-11-01 버전 2 재검증 통과\n"
        self.lifecycle(history=revised)
        rc, out = self.run_check("--changed", "--closed-id", "DOC-12", "--strict-warnings")
        self.assertEqual(rc, 0, out)
        self.commit_all()
        self.lifecycle(self.active, history=revised)
        self.assertEqual(self.run_check(*opts)[0], 0)

    def test_completed_id_loss_and_rewritten_evidence(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        self.lifecycle(history="### DOC-12\n- 2026-11-10 완료\n")
        self.assertIn("이전 근거", self.run_check("--changed")[1])
        self.lifecycle()
        rc, out = self.run_check("--changed", "--strict-warnings")
        self.assertEqual(rc, 1, out)
        self.assertIn("HEAD 대비 사라진 ID 1개 DOC-12", out)

    def test_pending_return_or_disappearance(self):
        self.lifecycle(pending="### DOC-12\n승인 대기\n", history=self.past)
        self.commit_all()
        self.lifecycle(history=self.past)
        rc, out = self.run_check("--changed", "--strict-warnings")
        self.assertEqual(rc, 1, out)
        self.assertIn("복귀 또는 이관", out)
        self.lifecycle(self.active, history=self.past)
        rc, out = self.run_check("--changed", "--updated-id", "DOC-12", "--strict-warnings")
        self.assertEqual(rc, 0, out)

    def test_partial_wait_only_for_distinct_scopes(self):
        self.lifecycle(self.active, "### DOC-12\n장비 배정 대기\n")
        self.assertIn("TODO와 PENDING", self.run_check()[1])
        self.lifecycle(self.active+"범위키: local\n", "### DOC-12\n범위키: site\n")
        self.assertNotIn("TODO와 PENDING", self.run_check()[1])
        self.lifecycle(self.active+"범위키: site\n", "### DOC-12\n범위키: site\n")
        self.assertIn("TODO와 PENDING", self.run_check()[1])

    def test_child_only_and_nested_ids(self):
        for child in ("DOC-12-01", "DOC-12.C02", "DOC-12-C01", "DOC-12-A"):
            with self.subTest(child=child):
                rows = ["| [DOC-12](#doc-12) | 진행 중 |", f"| ↳ [{child}](#{child.lower().replace('.', '')}) | 검증 남음 |"]
                self.write_updated_todo(rows, f"### DOC-12\n부모\n### {child}\n재확인\n")
                rc, out = self.run_check("--updated-id", child, "--strict-warnings")
                self.assertEqual(rc, 0, out)
                if "." in child:
                    wrong = [rows[0], rows[1].replace("#doc-12c02", "#doc-12.c02")]
                    self.write_updated_todo(wrong, f"### DOC-12\n### {child}\n")
                    self.assertEqual(self.run_check("--updated-id", child)[0], 1)
                self.write_updated_todo(rows[1:], f"### {child}\n검증\n")
                self.assertEqual(self.run_check("--updated-id", "DOC-12")[0], 1)
                self.assertEqual(self.run_check("--updated-id", child)[0], 1)

    def test_duplicate_or_reference_in_another_column(self):
        row = "| [DOC-12](#doc-12) | 진행 중 |"
        self.write_updated_todo([row, row], "### DOC-12\n")
        self.assertIn("열린 ID 중복", self.run_check()[1])
        self.write_updated_todo(["| DOC-13 | [DOC-12](#doc-12) 참조 |"], "### DOC-12\n")
        self.assertEqual(self.run_check("--updated-id", "DOC-12")[0], 1)

    def test_custom_history_and_same_round_closure(self):
        self.lifecycle(history=self.past, history_name="LOG.md")
        self.commit_all()
        opts = ("--changed", "--history", "docs/LOG.md", "--closed-id", "DOC-12")
        self.assertEqual(self.run_check(*opts)[0], 1)
        self.lifecycle(history=self.past+"- 2026-11-11 재검증 통과\n", history_name="LOG.md")
        self.assertEqual(self.run_check(*opts)[0], 0)

    def test_reclose_rejects_stale_detail_and_missing_check(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        opts = ("--changed", "--closed-id", "DOC-12")
        for result in ("검증 실패", "미검증", "통과 예정", "FAIL", "NOT RUN", "완료", "재점검 요청"):
            self.lifecycle(history=self.past + "- 2026-11-11 " + result)
            self.assertEqual(self.run_check(*opts)[0], 1, result)
        self.lifecycle("### DOC-12\n재개 중", history=self.past + "- 2026-11-11 검증 통과")
        self.assertEqual(self.run_check(*opts)[0], 1)


    def test_review_closure_proof_belongs_to_current_item(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        opts = ("--changed", "--closed-id", "DOC-12")
        for result, expected in [("검증 미통과", 1), ("취소 버튼 검증 실패", 1),
                                 ("[DOC-13 검증](README.md)", 1), ("실패 1건", 1),
                                 ("20건 통과, 실패 0건", 0), ("사용자 요청으로 작업 취소", 0)]:
            self.lifecycle(history=self.past + "- 2026-11-11 " + result)
            rc, out = self.run_check(*opts)
            self.assertEqual(rc, expected, result + out)

    def test_waiting_child_and_parent_closure(self):
        pending = ("| ID · 상세 | 상태 |\n|---|---|\n"
                   "| [DOC-12.C02](#doc-12c02) | 대기 |\n\n### DOC-12.C02\n장비 대기")
        self.lifecycle(self.active, pending)
        self.commit_all()
        rc, out = self.run_check("--todo", "docs/PENDING.md", "--updated-id", "DOC-12.C02", "--strict-warnings")
        self.assertEqual(rc, 0, out)
        self.lifecycle(pending=pending, history=self.past)
        rc, out = self.run_check("--changed", "--closed-id", "DOC-12")
        self.assertEqual(rc, 1, out)
        self.assertIn("열린 하위 작업 DOC-12.C02", out)

    def test_missing_record_not_replaced_by_reference(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        self.lifecycle(history="### DOC-13\n선행 작업 DOC-12 참고")
        rc, out = self.run_check("--changed", "--strict-warnings")
        self.assertEqual(rc, 1, out)
        self.assertIn("이전 이력 항목 소실", out)

    def test_disappearing_waiting_scope(self):
        local = self.active + "범위키: local\n"
        self.lifecycle(local, "### DOC-12\n범위키: site\n")
        self.commit_all()
        opts = ("--changed", "--strict-warnings")
        self.lifecycle(local)
        rc, out = self.run_check(*opts)
        self.assertEqual(rc, 1, out)
        self.assertIn("범위키 site", out)
        self.lifecycle(local + "범위키: site\n")
        self.assertEqual(self.run_check(*opts)[0], 0)
        self.lifecycle(local, history=self.past + "- 2026-11-11 범위키: site 장비 검증 통과")
        self.assertEqual(self.run_check(*opts)[0], 0)

    def test_closed_id_requires_each_scope(self):
        self.lifecycle(self.active + "범위키: local\n", "### DOC-12\n범위키: site\n")
        self.commit_all()
        opts = ("--changed", "--closed-id", "DOC-12", "--strict-warnings")
        local = self.past + "- 2026-11-11 범위키: local 검증 통과\n"
        self.lifecycle(history=local)
        rc, out = self.run_check(*opts)
        self.assertEqual(rc, 1, out)
        self.assertIn("범위키 site", out)
        self.lifecycle(history=local + "- 2026-11-11 범위키: site 두 파일명 검증 통과\n")
        self.assertEqual(self.run_check(*opts)[0], 0)

    def test_past_pass_and_current_proof_with_reference(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        for body, expected in [("이전 버전 검증 통과 기록 참조", 1),
                               ("세 에이전트 진입점 모두 정본과 칸반 주소 일치 검사를 통과했다.", 0),
                               ("이전 에이전트 시험 통과", 1),
                               ("에이전트 이전 버전 검증 통과", 1),
                               ("이번 버전 검증 통과 · 선행 [DOC-11](README.md)", 0),
                               ("이전 결과 참조, 이번 장비 재검증 통과", 0)]:
            self.lifecycle(history=self.past + "- 2026-11-11 " + body)
            rc, out = self.run_check("--changed", "--closed-id", "DOC-12")
            self.assertEqual(rc, expected, out)

    def test_summary_alone_not_reopen_detail(self):
        self.lifecycle(history=self.past)
        self.commit_all()
        self.lifecycle(self.active.split("###")[0].replace("검증 남음", "재점검") + "### DOC-12\n", history=self.past)
        rc, out = self.run_check("--changed", "--strict-warnings", "--updated-id", "DOC-12")
        self.assertEqual(rc, 1, out)
        self.assertIn("재개 사유", out)

    def test_pending_table_and_remaining_detail(self):
        self.lifecycle(self.active)
        self.commit_all()
        self.lifecycle("### DOC-12\n재점검", "| ID | 상태 |\n|---|---|\n| DOC-12 | 대기 |")
        rc, out = self.run_check("--changed", "--strict-warnings")
        self.assertEqual(rc, 1, out)
        self.assertIn("하단 상세", out)
        self.assertNotIn("새 완료", out)

    def test_auto_ids_detects_changed_rows_in_table_order(self):
        self.write_updated_todo(
            ["| [TASK-1](#task-1) | 진행 중 |",
             "| [TASK-2](#task-2) | 착수 가능 |"],
            "### TASK-1\n\n### TASK-2\n",
        )
        self.commit_all()
        self.write_updated_todo(
            ["| [TASK-3](#task-3) | 진행 중 |",
             "| [TASK-1](#task-1) | 🧪 검증 남음 |",
             "| [TASK-2](#task-2) | 착수 가능 |"],
            "### TASK-1\n\n### TASK-2\n\n### TASK-3\n",
        )
        result, out = self.run_check("--changed", "--auto-ids")
        self.assertEqual(result, 0, out)
        self.assertIn("자동 감지한 갱신 ID: TASK-3, TASK-1", out)

    def test_auto_ids_flags_changed_row_left_below(self):
        self.write_updated_todo(
            ["| [TASK-1](#task-1) | 진행 중 |",
             "| [TASK-2](#task-2) | 착수 가능 |"],
            "### TASK-1\n\n### TASK-2\n",
        )
        self.commit_all()
        self.write_updated_todo(
            ["| [TASK-1](#task-1) | 진행 중 |",
             "| [TASK-2](#task-2) | 🚧 진행 중 |"],
            "### TASK-1\n\n### TASK-2\n",
        )
        result, out = self.run_check("--changed", "--auto-ids")
        self.assertEqual(result, 1, out)
        self.assertIn("자동 감지한 갱신 ID: TASK-2", out)

    def test_status_size_and_id_headings_warn(self):
        self.write("docs/README.md", "[STATUS](STATUS.md)")
        self.write("docs/STATUS.md", "# 상태\n\n" + "".join(f"## TASK-{i} 완료\n내용\n\n" for i in range(12)))
        result, out = self.run_check()
        self.assertEqual(result, 0, out)
        self.assertIn("ID 제목 12개", out)
        self.write("docs/STATUS.md", "# 상태\n\n" + "x" * 900 + "\n")
        result, out = self.run_check("--status-kb", "0")
        self.assertIn("STATUS 요약 크기 (rules.md 「이력 압축」): 1", out)
        self.assertEqual(self.run_check("--status-kb", "0", "--strict-warnings")[0], 1)

    def test_priority_bands_and_children_keep_detail_targets(self):
        self.write("docs/README.md","[tasks](TODO.md)")

        def write(rows):
            body = "| ID | Priority | Status |\n|---|---|---|\n"
            for key, rank in rows:
                body += f"| [{key}](#{key.lower()}) | {rank} | Ready |\n"
            self.write("docs/TODO.md",body + "\n" + "".join(f"### {key}\n" for key,_ in rows))
        rows=[("TASK-W17","P0"),("TASK-W17-1",""),("TASK-2","P2"),("TASK-3","P2"),("TASK-4","")]
        write(rows)
        self.assertEqual(check.child_parent("TASK-W17-1"), "TASK-W17")
        for key in ("TASK-W17-1","TASK-2","TASK-4"):
            code,out=self.run_check("--updated-id",key)
            self.assertEqual(code,0,out)
        self.assertEqual(self.run_check("--updated-id","TASK-3")[0],1)
        self.assertEqual(self.run_check("--updated-id","TASK-W17","--updated-id","TASK-2")[0],0)
        write(rows[2:] + rows[:2])
        self.assertIn("우선순위 순서",self.run_check("--updated-id","TASK-2")[1])

    def test_declared_id_completion_cycle_and_gate(self):
        self.kanban_fixture("| Ready | TASK-W17 | TASK-MOD |\n",
                            "### TASK-MOD · verified (Done)\n- 2026-12-20 PASS\n")
        self.assertEqual(self.run_check("--kanban")[0],0)
        data=self.board_data()
        self.assertEqual(data["verifiedDependencies"],["TASK-MOD"])
        self.assertEqual([c["group"] for c in data["cards"]],["ready","done"])
        self.kanban_fixture("| Ready | TASK-W17 | TASK-MOD |\n| Ready | TASK-MOD | TASK-W17 |\n")
        self.assertIn("선행 순환", self.run_check("--kanban")[1])
        self.assertEqual([c["group"] for c in self.board_data()["cards"]],["waiting","waiting"])
        self.write("docs/TODO.md","| Status | ID | Task |\n|---|---|---|\n"
                   "| Ready | TASK-MOD | Review |\n| Ready | TASK-MOD-ALT | Read |\n"
                   "| Pending | ASK-2 | TASK-MOD approval |\n")
        result={c["id"]:c["group"] for c in self.board_data()["cards"]}
        self.assertEqual(result,{"TASK-MOD":"waiting","TASK-MOD-ALT":"ready","ASK-2":"decision"})

    def test_extended_prerequisite_does_not_borrow_another_tasks_link(self):
        for proof in ("근거 [TASK-OTHER](report.md)", "검증 [결과](#task-other)", "TASK-OTHER PASS",
                      "[TASK-OTHER](#task-other) PASS", "[TASK-OTHER](report.md) 통과"):
            with self.subTest(proof=proof):
                self.kanban_fixture("| Ready | TASK-W17 | TASK-MOD |\n| Backlog | TASK-OTHER | |\n",
                                    "### TASK-MOD (Done)\n- 2026-12-20 "+proof+"\n")
                self.assertIn("선행 TASK-MOD 완료 근거 없음", self.run_check("--kanban")[1])
        self.assertTrue(check.closure_evidence("검증 [TASK-MOD](#task-mod)", "TASK-MOD"))
        self.assertFalse(check.closure_evidence("[근거](#unit-tests) PASS", "UNIT-MOD", {"UNIT-TESTS"}))
        for key in ("TASK-1", "TASK-MOD", "UNIT-MOD"):
            self.assertTrue(check.closure_evidence("검증 [결과](#unit-tests)", key))
            self.assertFalse(check.closure_evidence("[결과](#other-step) PASS", key, {"OTHER-STEP"}))

    def test_arrows_in_gates_and_dependencies_are_not_formatting(self):
        self.write("docs/TODO.md", "| 순서 | ID | 상태 | 승인 조건 | 선행 ID |\n|---|---|---|---|---|\n"
                   "| ↳ | TASK-W17 | Ready | ↳ | |\n| ↳ | TASK-MOD | Ready | | ↳ |\n")
        cards=self.board_data()["cards"]
        self.assertEqual([c["group"] for c in cards],["waiting","waiting"])
        self.assertEqual((cards[0]["gate"], cards[1]["deps"]), ("↳","↳"))

    def test_named_dotted_ids_keep_their_full_path_and_nearest_declared_parent(self):
        keys = ["JOB-01.THEME", "JOB-01.THEME.APP-04.LIGHT",
                "JOB-01.THEME.APP-04.LIGHT.USERS", "JOB-01.THEME.APP-04.LIGHT.DATA"]
        header = "| 순서 | 상태 | ID | 작업 |\n|---|---|---|---|\n"
        rows = [f"| {marker} | 진행 중 | [{key}](#{key.lower().replace('.', '')}) | Name |\n"
                for marker, key in zip(("1", "↳", "↳ ↳", "↳ ↳"), keys)]
        text = header + "".join(rows) + "\n" + "".join(f"### {key}\nDetails\n" for key in keys)
        path = self.write("docs/TODO.md", text)
        cards, warnings = {}, []
        check.collect_cards("todo", text, cards, warnings)
        self.assertEqual(warnings, [])
        self.assertEqual(list(cards), keys)
        self.assertEqual([c.get("parentId") for c in cards.values()],
                         [None, keys[0], keys[1], keys[1]])
        self.assertEqual(check.updated_todo_issues(self.root, path, [keys[2]]), [])
        self.assertEqual(set(check.records(text)), set(keys))
        self.assertEqual(check.task_ids("JOB-12.QUERY.V2.LOAD · JOB-12.QUERY"),
                         ["JOB-12.QUERY.V2.LOAD", "JOB-12.QUERY"])
        self.assertEqual(check.task_ids("JOB-01..BAD UTF-8 SHA-256 AES-256-CBC API-KEY"), [])

    def test_named_paths_do_not_hide_wrong_parents_or_duplicate_waits(self):
        header = "| 순서 | ID | 상태 |\n|---|---|---|\n"
        cards, warnings = {}, []
        check.collect_cards("todo", header + "| 1 | JOB-01.SITE | Ready |\n"
                            "| ↳ | JOB-01.SITES.FORM | Ready |\n", cards, warnings)
        self.assertNotIn("parentId", cards["JOB-01.SITES.FORM"])
        self.assertTrue(any("↳" in warning for warning in warnings))
        waiting = header + "| 1 | JOB-02.SAVE.NEW | 대기 |\n| 2 | JOB-02.SAVE.NEW | 대기 |\n"
        check.collect_cards("pending", waiting, cards, warnings)
        self.assertEqual(sum(c["id"] == "JOB-02.SAVE.NEW" for c in cards.values()), 2)
        self.assertTrue(any("JOB-02.SAVE.NEW" in warning for warning in warnings))

    def test_named_paths_keep_immediate_numbered_parents_and_ignore_link_files(self):
        self.assertEqual(check.child_parent("JOB-01.SITE-02-01", {"JOB-01.SITE"}), "JOB-01.SITE-02")
        self.assertEqual(check.child_parent("JOB-01.SITE.2.1", {"JOB-01.SITE"}), "JOB-01.SITE.2")
        self.assertTrue(check.closure_evidence("[결과](archive-2025.md) 통과", "JOB-01.SITE"))
        self.assertTrue(check.closure_evidence("검증 [결과](archive-2025.md)", "JOB-01.SITE"))
        self.assertFalse(check.closure_evidence("[결과](archive-2025.md#job-02.site) 통과", "JOB-01.SITE"))
        self.assertFalse(check.closure_evidence("[JOB-02.SITE](archive-2025.md) 통과", "JOB-01.SITE"))
        known = {"JOB-01.SITE", "JOB-02.SITE"}
        for suffix in ("", "-results"):
            line = f"[결과](archive-2025.md#job-02site{suffix}) 통과"
            self.assertFalse(check.closure_evidence(line, "JOB-01.SITE", known))
            self.assertTrue(check.closure_evidence(line, "JOB-02.SITE", known))
        known.add("JOB-02.SITE-04")
        for prefix in ("", "2026-12-24-"):
            for suffix in ("", "-results"):
                line = f"[결과](archive-2025.md#{prefix}job-02site-04{suffix}) 통과"
                self.assertTrue(check.closure_evidence(line, "JOB-02.SITE-04", known))
                self.assertFalse(check.closure_evidence(line, "JOB-02.SITE", known))
                self.assertFalse(check.closure_evidence(line, "JOB-01.SITE", known))

    def test_alphanumeric_and_table_only_task_ids(self):
        todo = (
            "# 할 일\n\n"
            "| ID | 상태 | 무엇 |\n|---|---|---|\n"
            "| [TASK-W71](#task-w71) | 착수 가능 | 그림 전환 |\n"
            "| [TASK-MOD](#task-mod) | 착수 가능 | 작업자 현대화 |\n"
            "| [TASK-W35-LIVE](#task-w35-live) | 착수 가능 | 실서버 검증 |\n"
            "| 잘못된 행 | 착수 가능 | 경고 유지 |\n"
            "| UTF-8 | 착수 가능 | 표준 접두사 제외 |\n\n"
            "### TASK-W71\n근거: 그림.\n\n"
            "### TASK-MOD\n근거: 작업자.\n\n"
            "### TASK-W35-LIVE\n근거: 실서버.\n"
        )
        cards, warnings = {}, []
        check.collect_cards("todo", todo, cards, warnings)
        self.assertEqual(list(cards), ["TASK-W71", "TASK-MOD", "TASK-W35-LIVE"])
        self.assertTrue(all(c["detail"] for c in cards.values()))
        self.assertEqual(len(warnings), 2)
        self.assertTrue(all("업무 ID 확인 필요" in w for w in warnings))
        for non_id in ("API-KEY", "READ-ONLY", "UTF-8", "AES-256-CBC"):
            self.assertEqual(check.task_ids(non_id), [])
        self.assertEqual(check.task_ids("TASK-W70"), ["TASK-W70"])
        blocks = check.records("### TASK-W70 · 완료 (Done)\n- 2026-12-22 검증 통과\n", history=True)
        self.assertIn("TASK-W70", blocks)


if __name__=="__main__":
    unittest.main()
