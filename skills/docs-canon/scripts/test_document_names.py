"""Naming resolution, collision and migration regressions on isolated documents."""
from contextlib import redirect_stdout, redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_docs as docs


class CanonicalNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.root = home/"project"
        (self.root/"docs").mkdir(parents=True)
        mock = patch.object(Path, "home", return_value=home)
        mock.start()
        self.addCleanup(mock.stop)

    def write(self, path, text):
        file = self.root/path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf8"))
        return file

    def check(self, *args, status=0):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            try:
                result = docs.main([str(self.root), *args])
            except SystemExit as error:
                result = error.code
        self.assertEqual(result, status, out.getvalue())
        return out.getvalue()

    def test_registered_custom_and_known_names(self):
        for name in ("WORK_ITEMS.md","SPRINT.md","BACKLOG.md"):
            with self.subTest(name=name):
                self.write("docs/README.md",f"[TODO]({name})\n")
                p = self.write("docs/"+name, "| 상태 | ID | 선행 ID |\n|---|---|---|\n| 대기 | CARD-102 | CARD-999 |\n")
                self.check("--init")
                self.assertFalse((p.parent/"TODO.md").exists())
                self.assertIn(name, self.check("--names"))
                self.assertIn("CARD-999", self.check("--kanban",status=1))
                self.assertIn("CARD-102", self.check("--board","markdown"))
                p.unlink()

    def test_history_collision(self):
        self.write("docs/TODO.md","- [ ] X-1 Check\n")
        for name in ("HISTORY","JOURNAL","COMPLETED"):
            self.write("docs/"+name+".md","")
        self.assertIn("history:", self.check("--strict-warnings",status=1))
        self.assertIn("Multiple history",self.check("--board","check",status=2))
        self.check("--history","docs/HISTORY.md","--board","check")
        self.check("--rename-doc","docs/HISTORY.md",status=2)

    def test_existing_case_and_task_name(self):
        self.write("docs/status.md","# Earlier")
        self.write("docs/tasks/no identifier.md","# ?")
        self.write("README.md","# Demo")
        self.check("--init")
        self.assertIn("](status.md)",docs.read(self.root/"docs/TODO.md"))
        report = self.check("--names",status=1)
        self.assertIn(docs.cli("대소문자", "check case"), report)
        self.assertIn(docs.cli("작업 ID", "task ID"), report)
        self.assertIn("JOURNAL.md",report)

    def paths(self, control=False):
        args = SimpleNamespace(docs_dir=None,todo=None,pending=None,history=[])
        return docs.board_paths(self.root,args,identify_only=control)

    def test_nested_inventory_and_control_match(self):
        self.write("other/.git/config","")
        self.write("other/TODO.md","# Other")
        self.write("secrets/TODO.md","# Hidden")
        self.write("archive/TODO.md","# Old")
        ledger = self.write("planning/TASKS.md","- [ ] X-3 Check")
        self.assertEqual(self.paths()["todo"],ledger)
        with patch.object(docs,"localized_file",side_effect=PermissionError):
            self.assertEqual(self.paths(True)["todo"],ledger)

    def test_first_journal_keeps_running_board(self):
        self.write("docs/TODO.md","- [ ] X-1 Check")
        paths = self.paths()
        before = docs.board_identity(self.root,paths)
        docs.naming()["bind_empty_history"](self.root,paths)
        self.write("docs/JOURNAL.md","# Entries")
        self.assertEqual(before,docs.board_identity(self.root,self.paths()))

    def test_registered_status_and_translation(self):
        self.write("docs/README.md","[STATUS](CURRENT.md)")
        self.write("docs/TODO.md","- [ ] X-1 Check")
        text = "## Current status\nExample\n"
        self.write("docs/CURRENT.md",text)
        self.write("docs/CURRENT-ko.md",docs.stamp("ko",text)+"\n## 현재 상태\n검증\n")
        paths = self.paths()
        for code,label in [("en","Example"),("ko","검증")]:
            options = docs.language_settings(self.root,paths,override=code)
            self.assertEqual(docs.board_snapshot(self.root,paths,options=options)["overview"],label)

    def test_multiline_links_and_code(self):
        old = self.write("docs/HISTORY.md","# Notes")
        text = "[x](\r\n  HISTORY.md#notes)\r\n"
        example = "`demo\r\n[x](HISTORY.md)`\r\n<!-- [x](HISTORY.md) -->\n~~~\n[x](HISTORY.md)\n~~~"
        result = docs.naming()["rewrite"](text+example,old,old,old.with_name("JOURNAL.md"),vars(docs))
        self.assertEqual(result,text.replace("HISTORY","JOURNAL")+example)

    def test_rename_excludes_other_projects_and_private_folders(self):
        self.plan()
        self.write("child/.git/config","")
        text = "[x](../docs/HISTORY.md)"
        other = self.write("child/notes.md",text)
        private = self.write("secrets/log.md",text)
        with patch.object(docs,"ensure_board",return_value=False):
            self.check(*self.args)
        for path in (other, private):
            self.assertEqual(docs.read(path),text)

    def test_child_serve_receives_registered_status(self):
        current = self.write("manual/CURRENT.md","## Current status\\nVisible\\n")
        self.write("manual/README.md","[STATUS](CURRENT.md)")
        self.write("manual/TODO.md","- [ ] X-1 Check")
        args = SimpleNamespace(docs_dir="manual",todo=None,pending=None,history=[])
        paths = docs.board_paths(self.root,args)
        with patch.object(docs,"serve_board",return_value=0) as serve:
            self.check("--board","serve","--todo",str(paths["todo"]),
                       "--pending",str(paths["pending"]),"--history",str(paths["history"]),
                       *docs.status_arguments(paths))
        self.assertEqual(serve.call_args.args[1]["status"],current)

    def test_git_ignored_target(self):
        subprocess.run(["git","init","-q"],cwd=self.root,check=True)
        self.plan()
        self.write(".gitignore","docs/JOURNAL.md\n")
        self.assertIn("ignored",self.check(*self.args[:2],status=2))
        self.assertIn("ignored",self.check(*self.args,status=2))
        self.assertTrue(self.old.exists())

    def plan(self):
        self.old = self.write("docs/HISTORY.md","# Notes\r\n")
        self.new = self.old.with_name("JOURNAL.md")
        self.write("docs/TODO.md","[completed](HISTORY.md)\n")
        self.entry = self.write("AGENTS.md","[history](docs/HISTORY.md#notes)\r\n")
        self.write("docs/README.md","[x]: HISTORY.md\n\n`[example](HISTORY.md)`\n")
        self.args = ["--rename-doc","docs/HISTORY.md"]
        self.token = self.check(*self.args).split("--apply-names ")[1].strip()
        self.args.extend(["--apply-names",self.token])
        self.assertTrue(self.old.is_file())
        self.assertFalse(self.new.exists())

    def test_preview_apply_preserves_settings(self):
        self.plan()
        paths = dict(todo=self.old.with_name("TODO.md"),pending=self.old.with_name("PENDING.md"),history=self.old)
        before = docs.board_identity(self.root,paths)
        with patch.object(docs,"ensure_board",return_value=True):
            self.check(*self.args,status=2)
        with patch.object(docs,"ensure_board",return_value=False):
            self.check(*self.args)
        self.assertEqual(self.new.read_bytes(),b"# Notes\r\n")
        self.assertFalse(self.old.exists())
        self.assertEqual(self.entry.read_bytes(),b"[history](docs/JOURNAL.md#notes)\r\n")
        self.assertEqual(docs.read(self.root/"docs/README.md"),"[x]: JOURNAL.md\n\n`[example](HISTORY.md)`\n")
        self.assertEqual(before,docs.board_identity(self.root,dict(paths,history=self.new)))

    def test_refuses_stale_or_translated(self):
        self.plan()
        self.write("docs/HISTORY.md","# Revised\n")
        self.check(*self.args,status=2)
        self.write("docs/HISTORY-ko.md","# Notes")
        self.check(*self.args[:2],status=2)
        self.assertTrue(self.old.exists())

    def test_rollback_after_partial_write(self):
        self.plan()
        link = os.link
        def fail_on_history(src,dst):
            if dst == self.new:
                raise OSError("simulated write error")
            return link(src,dst)
        with patch.object(docs,"ensure_board",return_value=False), patch.object(os,"link",fail_on_history):
            self.check(*self.args,status=2)
        self.assertTrue(self.old.exists())
        self.assertFalse(self.new.exists())
        self.assertEqual(self.entry.read_bytes(),b"[history](docs/HISTORY.md#notes)\r\n")


if __name__ == "__main__":
    unittest.main()
