"""Offline project inventory and calling-agent round trip."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check_docs as check
import board_chat as chat


class InitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.object(os,"environ",{k:v for k,v in os.environ.items() if k not in check.project_init()["SKIP"]})
        env.start()
        self.addCleanup(env.stop)

    def write(self, path, text):
        p = self.root/path
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(text, encoding="utf8")
        return p

    def invoke(self,*args):
        out = io.StringIO()
        with redirect_stdout(out),redirect_stderr(out):
            self.assertEqual(check.main([str(self.root),*args]),0, out.getvalue())
        return out.getvalue()

    def test_writing_language_is_independent_of_source_and_menu(self):
        for system,source,writing,heading,title in (
                ("ko-KR","en",None,"# 프로젝트 상태","미완료 항목 확인"),
                ("en-US","ko",None,"# Project status","Review open item"),
                ("ko-KR","ko","en","# Project status","Review open item")):
            with self.subTest(system=system,source=source,writing=writing), \
                    tempfile.TemporaryDirectory() as folder, patch.object(check,"system_language",return_value=system):
                root=Path(folder).resolve()
                docs=root/"docs"
                docs.mkdir()
                config=dict(source=source,default=source)
                if writing:
                    config["writing"]=writing
                (docs/"kanban.json").write_text(json.dumps(config),encoding="utf8")
                original="Check the new report" if system=="ko-KR" and not writing else "새 보고서 확인"
                (root/"README.md").write_text("- [ ] LANG-8 "+original,encoding="utf8")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(check.main([str(root),"--init"]),0)
                self.assertIn(heading,check.read(docs/"STATUS.md"))
                row=next(l for l in check.read(docs/"TODO.md").splitlines() if "| [LANG-8]" in l)
                self.assertIn(title,row.split("|")[2])
                self.assertNotIn(original,row.split("|")[2])
                self.assertIn(original,row.split("|")[7])

    @patch.object(check,"system_language",return_value="en-US")
    def test_quoted_source_does_not_override_generated_language(self,_system):
        self.write("docs/kanban.json", '{"languages":["en"]}')
        self.write("README.md","- [ ] LANG-8 새 보고서  a*b 확인")
        self.invoke("--init")
        self.assertIn(chr(96)+"새 보고서  a*b 확인"+chr(96),check.read(self.root/"docs/TODO.md"))
        self.assertIn("en-US",self.invoke("--translations","--strict-warnings"))

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_implicit_source_can_differ_from_menu_language(self,_system):
        self.write("README.md","- [ ] LANG-9 Check the generated report")
        self.write("docs/kanban.json", '{"languages":["en"]}')
        self.invoke("--init")
        self.assertIn("# 작업 후보",check.read(self.root/"docs/TODO.md"))
        self.assertIn("ko-KR",self.invoke("--translations","--strict-warnings"))
        self.invoke("--board","check","--lang","en")
        self.invoke("--board","file")
        self.assertIn("# 작업 칸반",check.read(self.root/"docs/KANBAN.md"))

    def test_create_only(self):
        src = self.write("README.md","# Work\n- [ ] GUI-23 Improve contrast\n- [x] done\n"
                         "~~~\n- [ ] demo\n~~~\n- [ ] password=hidden-value\n- [ ] GUI-23 duplicate")
        self.write("controller.py","# FIXME: empty input\n")
        self.write("bin/temp.cs","// TODO: generated output")
        self.write("secrets.md","- [ ] ignored")
        old = self.write("docs/STATUS.md", "Do not replace me")
        preview = self.invoke("-init","--dry-run")
        self.assertFalse((self.root/"docs/TODO.md").exists())
        self.assertIn("Improve contrast",preview)
        for item in ("hidden-value","ignored","demo","duplicate","generated output","done"):
            self.assertNotIn(item,preview)
        self.invoke("--init")
        tasks = self.root/"docs/TODO.md"
        text = tasks.read_text(encoding="utf8")
        self.assertEqual(text.count("| [GUI-23]"),1)
        self.assertIn("empty input",text)
        self.assertIn("controller.py (L1)",text)
        self.assertEqual(old.read_text(),"Do not replace me")
        self.assertIn("duplicate",src.read_text())
        self.invoke("--board","check","--strict-warnings")
        self.invoke("--kanban","--strict-warnings")
        before = [(p,p.stat().st_mtime_ns,p.read_bytes()) for p in tasks.parent.iterdir()]
        self.invoke("--init")
        for p,ts,data in before:
            self.assertEqual((ts,data),(p.stat().st_mtime_ns,p.read_bytes()))

    def test_no_invented_tasks(self):
        self.write("README.md","Current documentation")
        self.invoke("--init")
        self.assertNotIn("INIT-",(self.root/"docs/TODO.md").read_text(encoding="utf8"))
        self.invoke("--board","check","--strict-warnings")

    def test_root_and_legacy(self):
        legacy = self.write("TODO.md","- [ ] Send the invite\n- [ ] BUG-8 Repair\n")
        with patch.object(check,"ensure_board",return_value=0) as ensure:
            self.invoke("--board","ensure")
            self.assertEqual(ensure.call_args.args[1]["todo"],legacy)
        self.assertIn("Send the invite",self.invoke("--board","markdown"))
        self.assertFalse((self.root/"docs").exists())
        self.write("docs/backlog.md","# more work")
        with self.assertRaises(SystemExit):
            self.invoke("--init")
        self.assertFalse((self.root/"docs/TODO.md").exists())

    @patch.object(check,"system_language",return_value="ko-KR")
    def test_automatic_preflight(self,_system):
        self.write("package.json","{}")
        self.write("src/index.ts","// TODO: restore focus\n")
        with patch.object(check,"ensure_board",return_value=0) as ensure:
            self.invoke("--board","status")
            self.invoke("--board","stop")
            self.assertFalse((self.root/"docs").exists())
            for key in ("CI","SSH_CONNECTION","DOCS_CANON_NO_BOARD","DOCS_CANON_NO_INIT"):
                with patch.dict(os.environ,{key:"1"}),self.assertRaises(SystemExit):
                    self.invoke("--board","ensure")
            self.assertFalse((self.root/"docs").exists())
            self.invoke("--board","ensure","--no-open")
            self.assertTrue(ensure.call_args.args[1]["todo"].is_file())
            self.assertFalse(ensure.call_args.args[3])
            preview = self.invoke("--board","markdown")
            self.assertIn("index.ts 1행 미완료 항목 확인",preview)
            self.assertNotIn("restore focus",preview)
            self.assertIn("restore focus",check.read(self.root/"docs/TODO.md"))

    def test_git(self):
        def git(*args):
            subprocess.run(["git",*args],cwd=self.root,check=True,capture_output=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        git("init","-q")
        self.write(".gitignore","private.py\n")
        self.write("private.py","# TODO: ignored")
        p=self.write("src/README.md","- [ ] pending work")
        self.assertEqual(check.board_project({"cwd":str(p.parent)},{"DISPLAY":":0"}),self.root)
        with self.assertRaises(ValueError):
            check.project_init()["boundary"](p.parent)
        self.invoke("--init")
        tasks=self.root/"docs/TODO.md"
        self.assertNotIn("ignored",tasks.read_text(encoding="utf8"))
        git("add","docs/TODO.md")
        tasks.unlink()
        with self.assertRaises(SystemExit):
            self.invoke("--init")
        self.assertFalse(tasks.exists())

    def test_unrelated_folder_needs_explicit_init(self):
        self.write("notes.pdf","")
        self.assertIsNone(check.board_project({"cwd":str(self.root)},{"DISPLAY":":0"}))
        with self.assertRaises(SystemExit):
            self.invoke("--board","ensure")
        self.assertFalse((self.root/"docs").exists())
        self.invoke("--init")
        self.assertTrue((self.root/"docs/TODO.md").exists())

    def test_lock_and_no_project(self):
        with self.assertRaises(SystemExit):
            self.invoke("--init")
        self.write("code.cs","// TODO: pending")
        lock = self.write("docs/.docs-canon-init.lock","")
        with self.assertRaises(SystemExit):
            self.invoke("--init")
        self.assertTrue(lock.exists())
        self.assertFalse((self.root/"docs/TODO.md").exists())


class HandoffTests(unittest.TestCase):
    def handoff(self,body):
        out=io.StringIO()
        with patch.object(check,"chat_module",return_value=vars(chat)), \
             patch.object(check.sys,"stdin",io.TextIOWrapper(io.BytesIO(json.dumps(body).encode()))), \
             redirect_stdout(out),redirect_stderr(out):
            rc=check.main(["--handoff","--from-agent","codex","--to-agent","agy","--role","검토자",
                           "--model","gemini-4-neon-low","--included-only"])
        return rc,out.getvalue()

    def test_feedback_returns_to_caller(self):
        calls=[]
        def reply(job,prompt):
            calls.append((job.vendor,json.loads(prompt.splitlines()[-1])))
            job.answer="Add missing input tests"
        with patch.object(chat.Turn,"run",reply):
            rc,out=self.handoff({"task":"Check parsing","deliverable":"Input validation, 7 tests passed"})
            self.assertEqual(rc,0,out)
            self.assertEqual(json.loads(out)["feedback"],"Add missing input tests")
            self.assertEqual(calls[0][0],"agy")
            self.assertEqual(calls[0][1]["source"],"codex")
            self.assertEqual(self.handoff({"task":"review","deliverable":"password=example"})[0],1)
            self.assertEqual(self.handoff({"task":"review","deliverable":"code","file":"forbidden"})[0],1)
            self.assertEqual(len(calls),1)


if __name__ == "__main__":
    unittest.main()
