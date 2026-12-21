"""Local workflows with synthetic CLI answers, never real subscriptions."""
from pathlib import Path
from unittest.mock import patch
import tempfile
import threading
import json
import unittest

import board_chat as chat
import board_flow as flow


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name).resolve()
        self.root=base/"project"
        self.root.mkdir()
        self.file=self.root/"case.py"
        self.file.write_bytes(b"\xef\xbb\xbfanswer = 0\r\n")
        self.guide=base/"guide.md"
        self.guide.write_bytes(b"Use evidence for review.")
        for mock in (patch.object(chat,"PRIVATE",base/"private"),
                     patch.object(flow,"skill_files",return_value={"docs-canon":self.guide,"ponytail-review":self.guide}),
                     patch.object(chat,"executable",side_effect=AssertionError("No CLI in tests"))):
            mock.start()
            self.addCleanup(mock.stop)
        self.chat=chat.BoardChat("a"*64)
        self.flow=self.chat.flow=flow.Workflow(self.root,{},self.chat,vars(chat))
        self.addCleanup(self.flow.shutdown)
        self.card={"id":"QA-4","group":"ready"}
        self.valid=True
        self.data=dict(card="a"*64,stamp="b"*64,session="c"*32,task="set answer",config=flow.builtin(),
                       files=[{"name":"case.py","edit":True}],includedOnly=["agy","claude","codex"],
                       creditsOff=True,confirmed=True)
        self.data["config"]["nodes"][1].update(vendor="claude",model="sonnet")
        self.calls=[]
        self.enter,self.leave=threading.Event(),threading.Event()
        self.addCleanup(self.leave.set)
        def answer(turn,prompt):
            body=json.loads(prompt.splitlines()[-1])
            self.calls.append((turn.vendor,turn.model,body))
            turn.answer=json.dumps(self.respond(body))
        mock=patch.object(chat.Turn,"run",answer)
        mock.start()
        self.addCleanup(mock.stop)

    def respond(self,body):
        kind=body["stage"]["kind"]
        if kind=="work":
            n="2" if body["feedback"] else "1"
            return dict(summary="updated",edits=[dict(path="case.py",before=body["files"]["case.py"],after="answer = "+n+"\n")])
        if kind in ("review","verify"):
            if "answer = 1" in body["files"]["case.py"]:
                return dict(summary="use two",verdict="revise")
            return dict(summary="looks good",verdict="pass")
        return dict(summary="plan")

    def call(self,action,**kw):
        return self.flow.handle(dict(self.data,action="flow-"+action,**kw),lambda k,s:self.card if self.valid else None)

    def begin(self):
        preview=self.call("preview")
        self.assertFalse(self.calls)
        result=self.call("start",key=preview["key"])["run"]
        self.data["runId"]=result["id"]

    def wait(self):
        self.flow.thread.join(timeout=6)
        self.assertFalse(self.flow.thread.is_alive())
        return self.call("state")["run"]

    def test_work_review_rework_verify_and_commit_to_disk(self):
        self.begin()
        j=self.wait()
        self.assertEqual(j["state"],"approval",j["error"])
        self.assertEqual(j["checks"],["case.py"])
        self.assertEqual(j["retries"],1)
        self.assertEqual([v[0] for v in self.calls],["codex","claude","agy","claude","agy","codex"])
        self.assertEqual(self.calls[2][2]["skill"],"Use evidence for review.")
        self.assertEqual(self.calls[3][2]["feedback"],"use two")
        self.assertIn("+answer = 2",j["diff"])
        self.assertEqual(self.file.read_text("utf-8-sig"),"answer = 0\n")
        with self.assertRaises(chat.Refused):
            self.call("apply",apply=True,diffKey="old")
        self.call("apply",apply=True,diffKey=j["diffKey"])
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 2\r\n")
        with self.assertRaises(chat.Refused):
            self.call("apply",apply=True,diffKey=j["diffKey"])

    def test_config_priority_edit_and_reset(self):
        spec=flow.builtin("solo")
        for scope in ("personal","project","card"):
            rev=self.call("config")["revs"][scope]
            view=self.call("save",scope=scope,config=spec,rev=rev)
            self.assertEqual(view["source"],scope)
            self.assertEqual(view["config"],spec)
            with self.assertRaises(chat.Refused):
                self.call("save",scope=scope,config=spec,rev=rev)
        self.assertEqual(self.call("save",scope="card",config=None,rev=view["revs"]["card"])["source"],"project")
        self.assertFalse(self.calls)

    def test_new_file_requires_explicit_grant(self):
        self.file.unlink()
        self.begin()
        j=self.wait()
        self.assertFalse(self.file.exists())
        self.call("apply",apply=True,diffKey=j["diffKey"])
        self.assertEqual(self.file.read_bytes(),b"answer = 2\n")

    def test_invalid_targets_and_permissions(self):
        for field,value in (("model","injected"),("skill","unknown"),("access","edit"),("id","n1"),("target","n4")):
            spec=flow.builtin()
            spec["nodes"][2][field]=value
            with self.assertRaises(chat.Refused):
                self.call("preview",config=spec)
        for name in (".env","../outside.py","C:/Users/test.txt","secrets.txt","a/.git/other.py","AGENTS.md","a\\b.py"):
            with self.assertRaises(chat.Refused):
                self.call("preview",files=[dict(name=name,edit=True)])
        self.file.write_bytes(b'DB_PASSWORD="example"')
        with self.assertRaisesRegex(chat.Refused,"sensitive"):
            self.call("preview")
        self.assertFalse(self.calls)

    def test_stale_and_missing_consent(self):
        key=self.call("preview")["key"]
        for opts in [dict(confirmed=False),dict(includedOnly=["claude"]),dict(creditsOff=False),dict(task="different")]:
            with self.assertRaises(chat.Refused):
                self.call("start",key=key,**opts)
        self.card["group"]="waiting"
        with self.assertRaisesRegex(chat.Refused,"gate"):
            self.call("start",key=key)
        self.valid=False
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=key)
        self.assertFalse(self.calls)

    def test_conflict_preserves_editor_changes(self):
        self.begin()
        j=self.wait()
        self.file.write_bytes(b"user change")
        with self.assertRaisesRegex(chat.Refused,"conflict"):
            self.call("apply",apply=True,diffKey=j["diffKey"])
        self.assertEqual(self.file.read_bytes(),b"user change")

    def test_pause_resume_busy_and_tab_isolation(self):
        original=self.respond
        def gated(body):
            self.enter.set()
            self.leave.wait(3)
            return original(body)
        self.respond=gated
        self.begin()
        self.assertTrue(self.enter.wait(2))
        self.assertFalse(self.call("state",session="d"*32)["run"])
        with self.assertRaises(chat.Refused):
            self.call("pause",session="d"*32)
        with self.assertRaisesRegex(chat.Refused,"busy"):
            self.call("start")
        self.call("pause")
        self.leave.set()
        self.assertEqual(self.wait()["state"],"paused")
        self.assertEqual(len(self.calls),1)
        self.call("resume")
        self.assertEqual(self.wait()["state"],"approval")
        self.call("cancel")
        self.assertEqual(self.call("state")["run"]["state"],"cancelled")
        self.assertEqual(self.file.read_text("utf-8-sig"),"answer = 0\n")

    def test_shutdown_stops_remaining_nodes(self):
        def gated(body):
            self.enter.set()
            self.leave.wait(2)
            return {"summary":"plan"}
        self.respond=gated
        self.begin()
        self.enter.wait(2)
        self.call("cancel")
        self.leave.set()
        self.flow.shutdown()
        self.assertEqual(self.flow.job["state"],"cancelled")
        self.assertEqual(len(self.calls),1)

    def test_feedback_budget_and_invalid_reply(self):
        self.data["config"]["retries"]=0
        self.begin()
        self.assertEqual(self.wait()["error"],"limit")
        self.calls.clear()
        self.respond=lambda body:dict(unexpected=True)
        self.begin()
        self.assertEqual(self.wait()["error"],"format")
        self.assertEqual(len(self.calls),1)

    def test_same_provider_plan_and_review(self):
        nodes=self.data["config"]["nodes"]
        for n in nodes:
            n.update(vendor="codex",model="default")
        self.data["includedOnly"]=["codex"]
        self.begin()
        self.assertEqual(self.wait()["state"],"approval")
        self.assertEqual(len(self.calls),6)

    def test_model_cannot_select_another_file(self):
        original=self.respond
        def other(body):
            answer=original(body)
            if "edits" in answer:
                answer["edits"][0]["path"]="outside.py"
            return answer
        self.respond=other
        self.begin()
        self.assertEqual(self.wait()["error"],"scope")
        self.assertFalse((self.root/"outside.py").exists())


    def test_settings_extensions_and_mixed_endings(self):
        for name in ["settings.json","config.yaml","Settings.local.json","config.dev.toml","secrets.xml"]:
            with self.assertRaisesRegex(chat.Refused,"path"):
                self.call("preview",files=[dict(name=name,edit=True)])
        self.file.write_bytes(b"first\r\nsecond\n")
        with self.assertRaisesRegex(chat.Refused,"eol"):
            self.call("preview")

    def test_readonly_worker_is_never_a_return_target(self):
        nodes=self.data["config"]["nodes"]
        nodes[1]["access"]="read"
        with self.assertRaisesRegex(chat.Refused,"route"):
            self.call("preview")
        nodes.insert(1,dict(nodes[1],id="editable",access="edit"))
        nodes[3]["target"]="n2"
        with self.assertRaises(chat.Refused):
            self.call("preview")
        nodes[3]["target"]=""
        original=self.respond
        self.respond=lambda b: {"summary":"read only"} if b["stage"]["id"]=="n2" else original(b)
        self.begin()
        self.assertEqual(self.wait()["state"],"approval")
        self.assertEqual(self.calls[4][2]["stage"]["id"],"editable")
        self.assertEqual(self.calls[4][2]["feedback"],"use two")

    def test_lost_owner_reload_then_expiry(self):
        self.begin()
        self.wait()
        j=self.flow.job
        j["view"]="f"*32
        self.flow.alive=lambda view:False
        self.flow.away(j["view"])
        self.assertTrue(self.call("state",session="d"*32)["busy"])
        self.flow.handle(dict(self.data,action="flow-state"),None,"a"*32)
        self.assertIsNone(j["away"])
        self.flow.away("a"*32)
        j["away"]-=15
        foreign=self.call("state",session="d"*32)
        self.assertFalse(foreign["busy"])
        self.assertFalse(foreign["run"])
        self.assertEqual(j["state"],"cancelled")
        self.assertEqual(self.file.read_text("utf-8-sig"),"answer = 0\n")

    def test_stale_last_response(self):
        original=self.respond
        def stale(body):
            if body["stage"]["kind"]=="verify":
                self.valid=False
            return original(body)
        self.respond=stale
        self.begin()
        self.assertEqual(self.wait()["error"],"stale")

    def test_repair_missing_skill_setting(self):
        rev=self.call("config")["revs"]["personal"]
        saved=self.call("save",scope="personal",rev=rev)
        del self.flow.skills["ponytail-review"]
        self.assertEqual(self.call("config")["invalid"],["personal"])
        with self.assertRaisesRegex(chat.Refused,"settings"):
            self.call("preview",config=flow.builtin("solo"))
        fresh=self.call("save",scope="personal",rev=saved["revs"]["personal"],config=None)
        self.assertFalse(fresh["invalid"])

    def two_files(self):
        self.data["files"].append(dict(name="new.py",edit=True))
        original=self.respond
        def pair(body):
            answer=original(body)
            if "edits" in answer and not body["feedback"]:
                answer["edits"].append(dict(path="new.py",before="",after="ok = 1\n"))
            return answer
        self.respond=pair
        self.begin()
        return self.wait()["diffKey"]

    def test_apply_rollback_and_retry(self):
        key=self.two_files()
        original=flow.atomic
        def fail(path,*args):
            if path.name=="new.py":
                raise OSError()
            original(path,*args)
        with patch.object(flow,"atomic",fail):
            j=self.call("apply",apply=True,diffKey=key)["run"]
        self.assertEqual(j["error"],"rolledback")
        self.assertFalse(j["applied"])
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 0\r\n")
        self.assertEqual(self.call("apply",apply=True,diffKey=key)["run"]["state"],"applied")
        self.assertEqual((self.root/"new.py").read_bytes(),b"ok = 1\n")

    def test_rollback_never_destroys_new_editor_content(self):
        key=self.two_files()
        original=flow.atomic
        def fail(path,*args):
            if path.name=="new.py":
                self.file.write_bytes(b"concurrent edit")
                raise OSError()
            original(path,*args)
        with patch.object(flow,"atomic",fail):
            j=self.call("apply",apply=True,diffKey=key)["run"]
        self.assertEqual(j["state"],"partial")
        self.assertEqual(self.file.read_bytes(),b"concurrent edit")
        self.assertEqual(j["applied"],["case.py"])

    def test_compare_actual_displaced_bytes(self):
        self.begin()
        key=self.wait()["diffKey"]
        original=Path.read_bytes
        def race(path):
            data=original(path)
            # The last read by atomic returns the old snapshot. An editor then saves.
            import sys
            if path==self.file and sys._getframe(1).f_code is flow.atomic.__code__:
                path.write_bytes(b"race")
            return data
        with patch.object(Path,"read_bytes",race):
            j=self.call("apply",apply=True,diffKey=key)["run"]
        self.assertEqual(j["state"],"partial")
        self.assertEqual(j["applied"],["case.py"])
        self.assertEqual(j["recovery"][0]["file"],"case.py")
        self.assertEqual((self.root/j["recovery"][0]["backup"]).read_bytes(),b"race")

    def test_blocked_review_precedes_syntax_rework(self):
        original=self.respond
        def respond(body):
            if body["stage"]["kind"]=="review":
                return dict(summary="evidence needed",verdict="blocked")
            answer=original(body)
            if "edits" in answer:
                answer["edits"][0]["after"]="broken = ("
            return answer
        self.respond=respond
        self.begin()
        j=self.wait()
        self.assertEqual((j["state"],j["error"],j["retries"]),("paused","gate",0))
        self.assertEqual(len(self.calls),3)

    def test_parent_git_ignore(self):
        import subprocess
        subprocess.run(["git","init","-q"],cwd=self.root.parent,check=True,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        (self.root.parent/".gitignore").write_bytes(b"project/case.py")
        with self.assertRaisesRegex(chat.Refused,"path"):
            self.call("preview")
        self.assertFalse(self.calls)

    def test_owner_stop_and_duplicate_session(self):
        original=self.respond
        def waiting(body):
            self.enter.set()
            self.leave.wait(2)
            return original(body)
        self.respond=waiting
        self.begin()
        self.assertTrue(self.enter.wait(2))
        self.flow.job["view"]="a"*32
        with self.assertRaisesRegex(chat.Refused,"busy"):
            self.flow.handle(dict(self.data,action="flow-state"),None,"b"*32)
        self.flow.stop_view("b"*32)
        self.assertEqual(self.flow.job["state"],"running")
        self.flow.stop_view("a"*32)
        self.leave.set()
        self.flow.thread.join(5)
        self.assertEqual(self.flow.job["state"],"cancelled")
        self.assertEqual(len(self.calls),1)


if __name__=="__main__":
    unittest.main()
