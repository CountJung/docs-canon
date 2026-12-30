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
        return dict(summary="plan",verdict="pass")

    def call(self,action,**kw):
        data=dict(self.data,action="flow-"+action,**kw)
        data["files"]=[dict(row,access=row.get("access",{n["id"]:"edit" if row["edit"] and n["access"]=="edit" else "read"
                                                        for n in (data["config"] or self.data["config"])["nodes"]})) for row in data["files"]]
        return self.flow.handle(data,lambda k,s:self.card if self.valid else None)

    def begin(self):
        preview=self.call("preview")
        self.assertFalse(self.calls)
        result=self.call("start",key=preview["key"])["run"]
        self.data["runId"]=result["id"]

    def wait(self):
        self.flow.thread.join(timeout=6)
        self.assertFalse(self.flow.thread.is_alive())
        return self.call("state")["run"]

    def test_context_is_opt_in_and_bound_to_the_preview(self):
        node=self.data["config"]["nodes"][1]
        self.chat.writing="ko-KR"
        node["memory"]="card"
        node["role"]="Temporary custom worker"
        key=self.call("preview")["key"]
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=key)
        self.chat.memory.save(node["vendor"],"@note","new","project note")
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=key,shareContext=True)
        self.data["shareContext"]=True
        self.begin()
        self.assertEqual("approval",self.wait()["state"])
        for _,_,body in self.calls:
            if body["stage"]["id"]==node["id"]:
                self.assertEqual("project note",body["savedBackground"]["note"])
            else:
                self.assertNotIn("savedBackground",body)
        self.assertTrue(self.flow.job["context"][node["id"]]["steps"])
        self.assertIn("ko-KR",self.flow.prompt(self.flow.job,node))
        query=dict(action="activity",session=self.data["session"],vendor="codex",card=self.data["card"])
        rows=self.chat.handle(query,lambda *_:True)["activity"]
        self.assertEqual(["updated","updated"],[row["summary"] for row in rows])
        self.assertFalse(self.flow.activity("e"*64))
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.chat.handle(query,lambda *_:False)
        self.flow.check_context(self.flow.job)
        rev,_=self.chat.memory.read(node["vendor"],"@note")
        self.chat.memory.save(node["vendor"],"@note",rev,"")
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.flow.check_context(self.flow.job)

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

    def test_planner_stops_before_work(self):
        for verdict,code in (("needs-user","needs-user"),("blocked","gate"),(None,"format")):
            self.respond=lambda b: dict(summary="Missing context",**({"verdict":verdict} if verdict else {}))
            self.calls.clear()
            self.begin()
            j=self.wait()
            self.assertEqual((j["state"],j["error"],j["retries"],len(self.calls)),("paused",code,0,1))
            self.assertNotIn("--board",self.calls[0][2]["skill"])
            if verdict:
                self.assertEqual(j["log"][0]["summary"],"Missing context")
            self.call("cancel")

    def test_rights_bind_preview_and_limit_worker_edits(self):
        a=dict(name="case.py",edit=True,access={"n2":"edit","n3":"read"})
        b=dict(name="other.py",edit=True,access={"worker":"edit"})
        nodes=self.data["config"]["nodes"]
        nodes.insert(2,dict(nodes[1],id="worker"))
        self.data["files"]=[a,b]
        key=self.call("preview")["key"]
        a["access"]["n4"]="read"
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=key)
        original=self.respond
        def attempt(body):
            if body["stage"]["id"]=="n2":
                return dict(summary="outside",edits=[dict(path="other.py",before="",after="blocked")])
            return original(body)
        self.respond=attempt
        self.begin()
        self.assertEqual(self.wait()["error"],"scope")
        self.assertFalse((self.root/"other.py").exists())
        self.assertEqual(self.calls[0][2]["files"],{})
        self.assertEqual(self.calls[1][2]["writable"],["case.py"])

    def test_scoped_diff_summary_and_targeted_rework(self):
        nodes=self.data["config"]["nodes"]
        nodes.insert(2,dict(nodes[1],id="second"))
        nodes[3]["target"]="n2"
        self.data["files"]=[dict(name="case.py",edit=True,access={"n2":"edit","n3":"read"}),
                            dict(name="other.py",edit=True,access={"second":"edit","n4":"read"})]
        original=self.respond
        def reply(body):
            if body["stage"]["id"]=="second":
                return dict(summary="SECOND-ONLY",edits=[] if body["files"]["other.py"] else
                            [dict(path="other.py",before="",after="flag = True\n")])
            if body["stage"]["id"]=="n4":
                return dict(summary="ok",verdict="pass")
            return original(body)
        self.respond=reply
        self.begin()
        self.assertEqual(self.wait()["state"],"approval")
        for _,_,body in self.calls:
            who=body["stage"]["id"]
            text=json.dumps(body)
            if who not in ("second","n4"):
                self.assertNotIn("SECOND-ONLY",text)
                self.assertNotIn("other.py",text)
            else:
                self.assertNotIn("case.py",text)
                self.assertNotIn("use two",text)
        self.assertEqual(self.calls[4][2]["feedback"],"use two")

    def test_rework_summary_is_not_broadcast_to_equally_privileged_workers(self):
        nodes=self.data["config"]["nodes"]
        nodes.insert(2,dict(nodes[1],id="second"))
        nodes[3]["target"]="n2"
        original=self.respond
        self.respond=lambda b: dict(summary="second",edits=[]) if b["stage"]["id"]=="second" else original(b)
        self.begin()
        self.assertEqual(self.wait()["state"],"approval")
        recipients=[b["stage"]["id"] for _,_,b in self.calls if "use two" in json.dumps(b)]
        self.assertEqual(recipients,["n2"])

    def test_feedback_cannot_cross_restricted_scope(self):
        (self.root/"note.md").write_bytes(b"private evidence")
        self.data["files"].append(dict(name="note.md",edit=False,access={"n3":"read"}))
        self.begin()
        j=self.wait()
        self.assertEqual((j["state"],j["error"],len(self.calls)),("paused","restricted",3))

    def test_derived_output_requires_specific_consent(self):
        (self.root/"reference.md").write_bytes(b"private evidence")
        self.data["files"].append(dict(name="reference.md",edit=False,access={"n2":"read"}))
        view=self.call("preview")
        self.assertEqual([x["target"] for x in view["derived"]],["n1","n3","n4"])
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=view["key"])

    def test_images_only_reach_selected_steps(self):
        from test_board_images import data_url,png
        token=self.call("upload",data=data_url(png()))["token"]
        image=dict(token=token,purpose="original",nodes=["n3"])
        self.data["images"]=[image]
        with self.assertRaisesRegex(chat.Refused,"vision"):
            self.call("preview")
        image["nodes"]=["n1"]
        with self.assertRaisesRegex(chat.Refused,"expired"):
            self.call("preview",session="d"*32)
        media=[]
        original=chat.Turn.run
        def record(turn,prompt,images=()):
            media.append(images)
            return original(turn,prompt)
        with patch.object(chat.Turn,"run",record):
            self.begin()
            j=self.wait()
        self.assertEqual(j["state"],"approval")
        self.assertEqual(media[0],[png()])
        self.assertFalse(any(media[1:]))
        self.assertNotIn(token,json.dumps(j))
        self.assertFalse(self.flow.uploads or self.flow.job["assets"])

    def test_explorer_filters_before_listing_and_reading(self):
        import subprocess
        subprocess.run(["git","init","-q"],cwd=self.root,check=True,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        (self.root/".gitignore").write_bytes(b"skip/\nignored.py\n")
        for path in ("skip/no.py","ignored.py","secrets.json","lib/util.py","docs/lock.md"):
            file=self.root/path
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(b"hello")
        self.flow.paths={"todo":self.root/"docs/lock.md"}
        items=self.call("browse")["items"]
        self.assertEqual([x["name"] for x in items],["docs","lib","case.py"])
        self.assertEqual(self.call("browse",query="UTil")["items"],[dict(name="lib/util.py",folder=False)])
        self.assertEqual(self.call("read",name="lib/util.py")["text"],"hello")
        for name in ("../other.py","skip/no.py","ignored.py","secrets.json","docs/lock.md"):
            with self.assertRaises(chat.Refused):
                self.call("read",name=name)
        for name in ("..",".git","skip"):
            with self.assertRaises(chat.Refused):
                self.call("browse",folder=name)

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


    def test_active_worker_defers_codex_snapshot_but_still_verifies_before_send(self):
        event=dict(vendor="codex",id="01234567-1234-1234-1234-0123456789ab")
        with patch.object(chat,"codex_snapshot",return_value=([dict(user="earlier",reply="done")],True,None)) as read:
            self.chat.connect(event,self.root)
            link=self.chat.origin
            link.checked=0
            data=dict(vendor="codex",origin=link.key,action="state")
            turn=chat.Turn("codex")
            self.chat.attach_origin(turn,link)
            read.reset_mock()
            with patch.object(self.flow,"active",return_value=True):
                self.chat.refresh_origin(data)
                self.chat.connect(event,self.root)
                read.assert_not_called()
                turn.verify_origin(turn)
                read.assert_called_once()
            link.checked=0
            self.chat.refresh_origin(data)
            self.assertEqual(read.call_count,2)

    def test_quick_child_bound_to_idle_app_and_same_preview(self):
        ref="01234567-1234-1234-1234-0123456789ab"
        event=dict(vendor="claude",id=ref)
        spec=flow.builtin("solo")
        spec["nodes"][0].update(vendor="claude",model="default")
        self.card.update(quickRun=True,id="QA-4-01",parentId="QA-4")
        self.chat.connect(event,self.root)
        link=self.chat.origin
        self.data.update(task="QA-4-01 Update case.py",files=[],quick=True,auto=True,config=spec,
                         includedOnly=["claude"],origin=link.key,vendor="claude")
        with self.assertRaisesRegex(chat.Refused,"not-idle"):
            self.call("preview")
        link.update([dict(user="earlier",reply="done")],True)
        with self.assertRaisesRegex(chat.Refused,"scope"):
            self.call("preview",quick=False)
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("preview",origin=ref)
        key=self.call("preview")["key"]
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=key)
        self.data["idleConfirmed"]=True
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=key,creditsOff=False)
        self.chat.origin_enabled=lambda:False
        with self.assertRaisesRegex(chat.Refused,"session"):
            self.call("start",key=key)
        self.chat.origin_enabled=lambda:True
        link.update([dict(user="changed",reply="done")],True)
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=key)
        self.assertFalse(self.calls)
        answer=chat.Turn.run
        def resume(turn,prompt):
            self.assertEqual(turn.external,ref)
            self.assertEqual(turn.resume_dir,self.root)
            turn.verify_origin(turn)
            turn.session_matched=True
            answer(turn,prompt)
            history,_=chat.ORIGIN["transcript"]([dict(items=[
                dict(type="userMessage",content=[dict(type="text",text=prompt)]),
                dict(type="agentMessage",phase="final_answer",text=turn.answer)])],chat.guarded_text)
            self.assertEqual(history,[dict(user=self.data["task"],reply="updated")])
        with patch.object(chat.Turn,"run",resume):
            self.begin()
            job=self.wait()
        self.assertEqual(job["state"],"approval")
        self.assertEqual(job["label"],"QA-4-01")
        self.assertNotIn(ref,str(job))
        self.assertNotIn(link.key,str(job))
        self.assertEqual(len(self.calls),1)
        self.assertEqual(link.turns[-1]["reply"],"updated")
        self.assertIn(b"answer = 0",self.file.read_bytes())

    def test_quick_run_checks_card_and_runs_only_selected_worker(self):
        spec=flow.builtin("solo")
        spec["nodes"][0].update(vendor="claude",model="sonnet")
        self.data.update(task="Update case.py",files=[],quick=True,auto=True,config=spec,includedOnly=["claude"])
        with self.assertRaisesRegex(chat.Refused,"gate"):
            self.call("preview")
        self.card["quickRun"]=True
        with self.assertRaisesRegex(chat.Refused,"scope"):
            self.call("preview",config=flow.builtin())
        key=self.call("preview")["key"]
        self.card["group"]="waiting"
        with self.assertRaisesRegex(chat.Refused,"gate"):
            self.call("start",key=key)
        self.card["group"]="ready"
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=key,creditsOff=False)
        self.valid=False
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=key)
        self.valid=True
        self.begin()
        job=self.wait()
        self.assertEqual(job["state"],"approval")
        self.assertEqual([(v,m,b["stage"]["kind"]) for v,m,b in self.calls],[("claude","sonnet","work")])
        self.assertIn(b"answer = 0", self.file.read_bytes())
        with self.assertRaisesRegex(chat.Refused,"busy"):
            self.call("start",key=key)

    def test_automatic_scope_review_rework_and_apply(self):
        self.data.update(task="Update case.py",files=[])
        preview=self.call("preview")
        self.assertEqual(preview["editable"],["case.py"])
        self.assertEqual(preview["rights"]["n3"]["writable"],[])
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",key=preview["key"],confirmed=False)
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=preview["key"],auto=False)
        self.begin()
        job=self.wait()
        self.assertEqual((job["state"],job["retries"]),("approval",1))
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 0\r\n")
        self.call("apply",diffKey=job["diffKey"],apply=True)
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 2\r\n")

    def test_automatic_scope_preserves_exclusions_and_explicit_reference(self):
        for name in ("settings.json","secret.md","other.py","bad.py","note.md"):
            (self.root/name).write_text("password=example" if name=="bad.py" else "safe",encoding="utf8")
        self.data.update(auto=True,task="Check settings.json secret.md other.py bad.py note.md case.py",
                         files=[dict(name="case.py",edit=False,access={"n3":"read"})])
        first=self.call("preview")
        self.assertEqual(set(first["editable"]),{"note.md","other.py"})
        self.assertNotIn("case.py",first["rights"]["n2"]["files"])
        self.assertIn("case.py",first["rights"]["n3"]["files"])
        (self.root/"other.py").write_text("changed",encoding="utf8")
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.call("start",key=first["key"])
        self.assertFalse(self.calls)

    def test_automatic_scope_no_match_proposes_without_writes(self):
        self.data.update(files=[],task="Recommend a layout")
        self.assertEqual(self.call("preview")["inputs"],{})
        self.respond=lambda b: (dict(summary="propose a path",edits=[]) if b["stage"]["kind"]=="work"
                                else dict(summary="ok",verdict="pass"))
        self.begin()
        self.assertEqual(self.wait()["state"],"complete")
        self.assertFalse(self.calls[1][2]["writable"])

    def test_automatic_scope_cannot_expand_explicit_edits(self):
        with self.assertRaisesRegex(chat.Refused,"scope"):
            self.call("preview",auto=True)
        self.assertFalse(self.calls)

    def test_stop_during_discovery_prevents_late_dispatch_even_after_restart(self):
        self.data.update(files=[],task="Update case.py")
        preview=self.call("preview")
        original=self.flow.suggest
        def interrupted(data):
            self.flow.stop_view("")
            self.flow.resume_view("")
            return original(data)
        with patch.object(self.flow,"suggest",side_effect=interrupted):
            with self.assertRaisesRegex(chat.Refused,"offline"):
                self.call("start",key=preview["key"])
        self.assertFalse(self.calls)
        self.assertIsNone(self.flow.job)
        self.flow.stop_view("")
        with self.assertRaisesRegex(chat.Refused,"offline"):
            self.call("start",key=preview["key"])
        self.flow.resume_view("")
        self.assertEqual(self.call("preview")["key"],preview["key"])

    def test_automatic_scope_new_path_is_only_a_draft(self):
        self.data.update(files=[],task="Create result.py.\nReview prior.py")
        self.assertEqual(self.call("preview")["editable"],["result.py"])
        self.assertFalse((self.root/"result.py").exists())
        self.assertEqual(self.call("preview",auto=False)["editable"],[])
        self.assertFalse(self.calls)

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

    def test_default_review_fallback(self):
        def review():
            return next(n for n in self.call("config")["config"]["nodes"] if n["kind"]=="review")
        self.assertEqual(review()["skill"],"ponytail-review")
        self.flow.skills["ponytail"]=self.flow.skills.pop("ponytail-review")
        self.assertEqual(review()["skill"],"ponytail")
        del self.flow.skills["ponytail"]
        self.assertEqual((review()["skill"],review()["access"]),("","read"))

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
