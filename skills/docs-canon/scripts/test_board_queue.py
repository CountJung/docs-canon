"""No subscription calls. Exercise the real journal, subprocesses and workflow engine."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import board_queue as batch
import board_chat as chat
import check_docs as docs
import queue_store as store
import test_board_flow as fixtures


class Migrations(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.file=Path(t.name).resolve()/"queue.sqlite3"
        self.j=store.Journal(self.file)

    def seed(self):
        with closing(self.j.connect()) as db:
            db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY NOT NULL, body TEXT NOT NULL)")
            db.execute("PRAGMA application_id=%d"%store.APP)
            db.execute("PRAGMA user_version=1")
            db.execute("INSERT INTO runs VALUES ('r',?)",(json.dumps(dict(id="r",format=1,state="paused")),))

    def test_upgrade_backup_and_writer_revision(self):
        self.seed()
        self.j.prepare()
        self.j.prepare()
        backups=list(self.file.parent.glob("*.bak"))
        self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as old:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0],1)
            self.assertEqual(old.execute("SELECT id FROM runs").fetchone()[0],"r")
        state=self.j.load()
        self.assertEqual(state["state"],"paused")
        self.j.save(dict(state))
        with self.assertRaises(store.JournalError):
            self.j.save(state)
        with closing(self.j.connect()) as db:
            db.execute("PRAGMA user_version=321")
        before=self.file.read_bytes()
        with self.assertRaisesRegex(store.JournalError,"newer"):
            self.j.prepare()
        with self.assertRaises(store.JournalError):
            self.j.save(state)
        self.assertEqual(self.file.read_bytes(),before)

    def test_rollback_and_reject_other_databases(self):
        self.seed()
        def fail(db,old):
            db.execute("ALTER TABLE runs ADD COLUMN wrong TEXT")
            raise ValueError()
        with patch.object(store,"migrate",fail), self.assertRaises(ValueError):
            self.j.prepare()
        with closing(self.j.connect()) as db:
            self.assertEqual(len(db.execute("PRAGMA table_info(runs)").fetchall()),2)
            db.execute("PRAGMA application_id=0")
        with self.assertRaisesRegex(store.JournalError,"foreign"):
            self.j.prepare()
        self.file.write_bytes(b"not a database"*100)
        with self.assertRaises(sqlite3.DatabaseError):
            self.j.prepare()

    def test_new_format_rejected_before_schema_change(self):
        self.seed()
        with closing(self.j.connect()) as db:
            db.execute("UPDATE runs SET body=?", (json.dumps(dict(id="r",format=2)),))
        before=self.file.read_bytes()
        with self.assertRaisesRegex(store.JournalError,"format"):
            self.j.prepare()
        self.assertEqual(before,self.file.read_bytes())

    def test_retention_and_unknown_format(self):
        self.j.prepare()
        for i in range(25):
            self.j.save(dict(id=str(i),state="complete"))
        with closing(self.j.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runs").fetchone()[0],20)
            db.execute("UPDATE runs SET body='{}'")
        with self.assertRaisesRegex(store.JournalError,"format"):
            self.j.load()


class Batches(unittest.TestCase):
    setUpFlow=fixtures.WorkflowTests.setUp
    respond=fixtures.WorkflowTests.respond

    def setUp(self):
        self.setUpFlow()
        self.rows=[dict(id="QA-"+str(i),chatKey=str(i)*64,title="Update case.py",group="ready",deps="")
                   for i in (1,2,3)]
        self.view="c"*32
        self.new_queue()
        self.q.base.mkdir(parents=True)
        self.profile("pass")

    def new_queue(self):
        self.q=self.flow.queue=batch.Queue(self.flow,lambda:dict(cards=self.rows,verifiedDependencies=[c["id"] for c in self.rows if c["group"]=="done" and c.get("evidence")=="passed"]),docs.dependency_ids)
        self.addCleanup(self.q.shutdown)

    def test_extended_ids_require_verified_dependencies(self):
        card = dict(group="ready", deps="TASK-MOD, TASK-W17")
        self.assertTrue(self.q.blocked(card, {"TASK-W17"}))
        self.assertFalse(self.q.blocked(card, {"TASK-W17", "TASK-MOD"}))
        self.assertTrue(self.q.blocked(dict(card, deps="invalid"), set()))
        self.assertFalse(self.q.blocked(dict(card, deps="N/A"), set()))

    def profile(self,code,**extra):
        cfg=dict(checks=[[sys.executable,"-I","-c",code]],**extra)
        (self.q.base/"checks.json").write_bytes(json.dumps(cfg).encode())

    def call(self,action,**fields):
        if self.q.q and action in ("pause","after","now","stop","discard"):
            fields["id"]=self.q.q["id"]
        return self.q.handle(dict(action="queue-"+action,**fields),self.view)

    def run_plan(self,resume=False,**fields):
        fields=dict(id=self.q.q["id"]) if resume else dict({"mode":"single","ids":["QA-1"]},**fields)
        p=self.call("preview",**fields)
        return self.call("resume" if resume else "start",key=p["key"],includedOnly=p["vendors"],
                         confirmed=True,creditsOff=True,approveEdits=True,allowDerived=True,**fields)

    def wait(self):
        thread=self.q.thread
        if thread:
            thread.join(timeout=10)
        self.assertFalse(self.q.busy())
        return self.call("status")

    def working(self, phase=None):
        deadline = time.monotonic() + 20
        while self.q.busy() and time.monotonic() < deadline:
            if self.q.proc and (phase is None or self.q.q["items"][0]["phase"] == phase):
                return
            time.sleep(.01)
        self.fail(str(self.q.status()))

    # Keep the real child alive until the test changes the card or pauses the batch.
    wait_for_signal = """import time
from pathlib import Path
deadline = time.monotonic() + 15
while not Path("continue-check").exists():
    if time.monotonic() >= deadline:
        raise SystemExit(1)
    time.sleep(.01)
"""

    def test_select_ranges_and_reject_changed_consent(self):
        for mode,ids,count in (("ready",[],3),("all",[],3),("range",["QA-2","QA-3"],2),
                              ("until",["QA-2"],2),("selected",["QA-1","QA-3"],2)):
            self.assertEqual(len(self.call("preview",mode=mode,ids=ids)["items"]),count)
        for ids in (["QA-3","QA-1"],["QA-2"]*2,["QA-1","QA-9"]):
            with self.assertRaises(chat.Refused):
                self.call("preview",mode="range",ids=ids)
        p=self.call("preview",mode="ready")
        self.rows[0]["title"]="Changed"
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",mode="ready",key=p["key"],confirmed=True,includedOnly=[])
        self.assertFalse(self.calls)

    def test_wait_and_independent_progress(self):
        self.rows[0].update(deps="QA-2",group="waiting",dependencyOnly=True)
        self.run_plan(mode="all",skip=True)
        status=self.wait()
        self.assertEqual(status["reason"],"gate")
        self.assertEqual([r["state"] for r in status["items"]],["waiting","done","done"])
        self.rows[1].update(group="done",status="Done",evidence="passed")
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["state"],"complete")
        self.assertFalse(self.calls)

    def test_after_card_resume_and_orphan_recovery(self):
        self.profile("import time;time.sleep(.35)")
        self.run_plan(mode="until",ids=["QA-2"])
        self.working()
        self.call("after")
        self.assertEqual(self.wait()["reason"],"after")
        # Recreate an earlier schema with a real recoverable checkpoint.
        with closing(self.q.db.connect()) as db:
            db.execute("CREATE TABLE legacy (id TEXT PRIMARY KEY NOT NULL, body TEXT NOT NULL)")
            db.execute("INSERT INTO legacy SELECT id,body FROM runs")
            db.execute("DROP TABLE runs")
            db.execute("ALTER TABLE legacy RENAME TO runs")
            db.execute("PRAGMA user_version=1")
        self.new_queue()
        self.assertEqual(self.call("status")["state"],"paused")
        self.q.q.update(state="running")
        self.q.save()
        self.new_queue()
        self.assertEqual(self.call("status")["reason"],"interrupted")
        self.run_plan(resume=True)
        result=self.wait()
        self.assertEqual(result["state"],"complete")
        self.assertEqual(len(result["items"][0]["checks"]),1)

    def test_cancel_process_suspend_and_discard(self):
        self.profile("import time;time.sleep(25)")
        self.run_plan(mode="custom",custom="Check tests")
        self.working()
        proc=self.q.proc
        self.flow.stop_view(self.view)
        self.flow.resume_view(self.view)
        self.assertEqual(self.wait()["reason"],"now")
        self.assertIsNotNone(proc.poll())
        self.run_plan(resume=True)
        self.working()
        self.call("stop")
        self.assertEqual(self.wait()["state"],"stopped")
        self.assertEqual(self.call("discard")["state"],"discarded")

    def test_failed_check_and_policy(self):
        self.profile("raise SystemExit(4)")
        self.run_plan()
        result=self.wait()
        self.assertEqual(result["reason"],"verification")
        self.assertEqual(result["items"][0]["checks"],[["checks",1,4]])
        self.profile("pass")
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["state"],"complete")
        with self.assertRaisesRegex(chat.Refused,"profile"):
            self.run_plan(apply=True,agents=True)

    def test_review_rework_apply_after_restart(self):
        self.run_plan(agents=True)
        first=self.wait()
        self.assertEqual(first["reason"],"approval",first)
        self.assertEqual(len(self.calls),6)
        self.new_queue()
        q=self.call("status")
        p=self.call("preview",id=q["id"])
        self.assertIn("+answer = 2",p["diff"])
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("resume",id=q["id"],key=p["key"],confirmed=True,creditsOff=True,includedOnly=p["vendors"])
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["state"],"complete")
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 2\r\n")
        self.assertEqual(len(self.calls),6)

    def test_limited_calls_and_protected_auto_apply(self):
        self.run_plan(agents=True,calls=1)
        self.assertEqual(self.wait()["reason"],"budget")
        self.assertEqual(len(self.calls),1)
        self.call("discard")
        self.profile("pass",autoApply=True,paths=["case.py"],
                     finish=[[sys.executable,"-I","-c","open('done','w').close()"]])
        self.run_plan(agents=True,apply=True,finish=True)
        result=self.wait()
        self.assertEqual(result["state"],"complete",result)
        self.assertEqual(result["items"][0]["applied"],["case.py"])
        self.assertTrue((self.root/"done").is_file())

    def test_pause_at_node_resume_and_recheck_scope(self):
        answer=self.respond
        def blocking(body):
            self.enter.set()
            self.leave.wait(4)
            return answer(body)
        self.respond=blocking
        self.run_plan(agents=True)
        self.assertTrue(self.enter.wait(4))
        self.call("pause")
        self.leave.set()
        self.assertEqual(self.wait()["reason"],"pause")
        self.assertEqual(len(self.calls),1)
        self.file.write_bytes(b"answer = 12\n")
        with self.assertRaisesRegex(chat.Refused,"conflict"):
            self.run_plan(resume=True)
        self.file.write_bytes(b"\xef\xbb\xbfanswer = 0\r\n")
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["reason"],"approval")
        self.assertEqual(len(self.calls),6)

    def test_uncertain_finalizer_never_replays(self):
        self.profile("pass",autoApply=True,paths=["case.py"],
                     finish=[[sys.executable,"-I","-c","raise SystemExit(3)"]])
        self.run_plan(agents=True,apply=True,finish=True)
        self.assertEqual(self.wait()["reason"],"reconcile")
        self.new_queue()
        self.call("status")
        with self.assertRaisesRegex(chat.Refused,"reconcile"):
            self.run_plan(resume=True)
        self.assertEqual(len(self.calls),6)

    def test_legacy_work_timeout_requires_reconciliation(self):
        answer=self.respond
        def timeout(body):
            if len(self.calls)==2:
                raise chat.Refused("timeout")
            return answer(body)
        self.respond=timeout
        self.run_plan(agents=True)
        self.assertEqual(self.wait()["reason"],"timeout")
        row=self.q.q["items"][0]
        self.assertEqual(row["checkpoint"]["index"],1)
        self.assertTrue(row["step"].startswith("work"))
        row.pop("pendingCall")  # Pre-upgrade journal had no receipt flag.
        self.q.save()
        self.new_queue()
        status=self.call("status")
        self.assertTrue(status["items"][0]["pendingCall"])
        with self.assertRaisesRegex(chat.Refused,"reconcile"):
            self.call("preview",id=status["id"])
        with self.assertRaisesRegex(chat.Refused,"reconcile"):
            self.call("resume",id=status["id"],confirmed=True)
        self.assertEqual(len(self.calls),2)

    def test_unknown_receipt_never_replays_after_reload(self):
        def timeout(body):
            raise chat.Refused("timeout")
        self.respond=timeout
        self.run_plan(agents=True)
        self.assertTrue(self.wait()["items"][0]["pendingCall"])
        self.q.q["state"]="running"
        self.q.save()
        self.new_queue()
        self.assertEqual(self.call("status")["reason"],"reconcile")
        with self.assertRaisesRegex(chat.Refused,"reconcile"):
            self.run_plan(resume=True)
        self.assertEqual(len(self.calls),1)

    def test_quota_does_not_switch_vendor(self):
        def limit(body):
            raise chat.Refused("quota")
        self.respond=limit
        self.run_plan(agents=True)
        self.assertEqual(self.wait()["reason"],"quota")
        with self.assertRaisesRegex(chat.Refused,"cooldown"):
            self.run_plan(resume=True)
        self.flow.chat.retry_at.clear()
        self.rows[0]["owner"]="new operator"
        with self.assertRaisesRegex(chat.Refused,"stale"):
            self.run_plan(resume=True)
        self.assertEqual(len(self.calls),1)

    def test_hold_and_missing_file_do_not_dispatch(self):
        self.rows[0]["gate"]="Needs approval"
        self.run_plan(agents=True)
        self.assertEqual(self.wait()["reason"],"gate")
        self.call("stop")
        self.rows[0].update(title="No matching filename",gate="")
        with self.assertRaisesRegex(chat.Refused,"files"):
            self.run_plan(agents=True)
        self.assertFalse(self.calls)

    def test_branch_scope_and_modified_output_before_finish(self):
        self.q.git_state=lambda: ("aaaa","main")
        plan=self.call("preview",mode="ready")
        self.q.git_state=lambda: ("aaaa","other")
        with self.assertRaisesRegex(chat.Refused,"consent"):
            self.call("start",mode="ready",confirmed=True,key=plan["key"],includedOnly=[])
        self.profile("open('case.py','w').write('changed')",autoApply=True,paths=["case.py"],
                     finish=[[sys.executable,"-I","-c","open('published','w').close()"]])
        self.run_plan(agents=True,apply=True,finish=True)
        self.assertEqual(self.wait()["reason"],"conflict")
        self.assertFalse((self.root/"published").exists())
        with self.assertRaisesRegex(chat.Refused,"conflict"):
            self.run_plan(resume=True)
        self.q.git_state=lambda: ("bbbb","other")
        with self.assertRaisesRegex(chat.Refused,"branch"):
            self.run_plan(resume=True)

    def test_stop_policy_and_recovery_information(self):
        self.run_plan(agents=True,retries=0)
        state=self.wait()
        self.assertEqual((state["state"],state["reason"]),("stopped","limit"))
        self.assertEqual(state["items"][0]["summary"],"use two")
        self.profile("pass",autoApply=True,paths=["case.py"])
        def partial(j,data,leased):
            j.update(state="partial",error="partial",applied=["case.py"],
                     recovery=[dict(file="case.py",backup="case.py.bak")])
        with patch.object(self.flow,"apply",partial):
            self.run_plan(agents=True,apply=True)
            self.assertEqual(self.wait()["reason"],"partial")
        self.new_queue()
        row=self.call("status")["items"][0]
        self.assertEqual(row["recovery"][0]["backup"],"case.py.bak")

    def test_prior_single_job_stays_complete(self):
        self.flow.job=dict(view=self.view,state="complete")
        self.profile("import time;time.sleep(20)")
        self.run_plan()
        self.working()
        self.flow.stop_view(self.view)
        self.flow.resume_view(self.view)
        self.assertEqual(self.wait()["reason"],"now")
        self.assertEqual(self.flow.job["state"],"complete")
        self.assertFalse(self.flow.active())

    def test_shared_dependency_evidence_and_chain(self):
        paths={k:self.root/(k+".md") for k in ("todo","pending","history")}
        paths["todo"].write_bytes(b"| Status | ID | Task | Depends on |\n|---|---|---|---|\n"
            b"| Ready | QA-1 | Update case.py | qa-0 |\n| Ready | QA-2 | Update case.py | QA-1 |\n"
            b"| Ready | QA-3 | Update case.py | QA-2 |\n")
        paths["history"].write_bytes(b"### QA-0 (Done)\n- Evidence: FAIL\n")
        self.q.snapshot=lambda:docs.board_snapshot(self.root,paths,("","",False))
        self.run_plan()
        self.assertEqual(self.wait()["reason"],"gate")
        self.call("discard")
        paths["history"].write_bytes(b"### QA-0\n- Evidence: passed 12 tests\n")
        self.assertIn("QA-0",self.q.snapshot()["verifiedDependencies"])
        self.profile("pass",autoApply=True,paths=["case.py"])
        for index in range(3):
            row=self.q.snapshot()["cards"][index]
            self.assertFalse(self.q.blocked(row,self.q.eligible_done()),row)
            self.q.q["items"].append(dict(id=row["id"],stamp=batch.stamp(row),state="done",applied=["case.py"]))


    def test_approved_successor_updates_shared_file_guard(self):
        self.profile("pass",autoApply=True,paths=["case.py"])
        self.rows[1].update(deps="QA-1",group="waiting",dependencyOnly=True)
        for gate in ("-", "없음", "N/A"):
            self.rows[1]["gate"]=gate
            plan=self.q.plan(dict(mode="until",ids=["QA-2"],agents=True,apply=True))
            self.assertTrue(plan["items"][1]["key"])
        self.run_plan(mode="until",ids=["QA-2"],agents=True,apply=True)
        self.assertEqual(self.wait()["reason"],"conflict")  # B needs a fresh preview after A.
        original=self.respond
        def update(body):
            result=original(body)
            if body["stage"]["kind"]=="work":
                result["edits"][0]["after"]="answer = 3\n"
            return result
        self.respond=update
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["state"],"complete")
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfanswer = 3\r\n")
        self.q.check_applied(self.q.q["items"][0])

    def test_revoked_card_prevents_finalization(self):
        self.profile(self.wait_for_signal,autoApply=True,paths=["case.py"],
                     finish=[[sys.executable,"-I","-c","open('published','w').close()"]])
        self.run_plan(agents=True,apply=True,finish=True)
        self.working()
        self.rows[0]["group"]="decision"
        (self.root/"continue-check").touch()
        self.assertEqual(self.wait()["reason"],"gate")
        self.assertFalse((self.root/"published").exists())

    def test_pause_in_last_finalizer_keeps_completed_card_and_rechecks_output(self):
        self.rows[1].update(deps="qa-1",group="review")
        self.profile("pass",autoApply=True,paths=["case.py"],
                     finish=[[sys.executable,"-I","-c",self.wait_for_signal]])
        self.run_plan(mode="until",ids=["QA-2"],agents=True,apply=True,finish=True)
        self.working("finishing")
        self.call("pause")
        (self.root/"continue-check").touch()
        state=self.wait()
        self.assertEqual(state["items"][0]["phase"],"done")
        self.assertEqual(state["state"],"paused")
        self.assertTrue(self.q.q["items"][1]["key"])
        self.file.write_bytes(b"answer = 0")
        self.run_plan(resume=True)
        self.assertEqual(self.wait()["reason"],"conflict")
        self.assertEqual(len(self.calls),6)


class LocalSkill(unittest.TestCase):
    def test_discover_new_skill_without_shadowing_home(self):
        with tempfile.TemporaryDirectory() as base:
            root=Path(base).resolve()
            home=root/"home"
            name="project-db-check"
            entry=root/".agents/skills"/name/"SKILL.md"
            with patch.object(Path,"home",return_value=home):
                self.assertNotIn(name,fixtures.flow.skill_files(root))
                entry.parent.mkdir(parents=True)
                entry.write_bytes(b"check")
                self.assertEqual(fixtures.flow.skill_files(root)[name],entry)
                shared=home/".claude/skills"/name/"SKILL.md"
                shared.parent.mkdir(parents=True)
                shared.write_bytes(b"shared")
                self.assertEqual(fixtures.flow.skill_files(root)[name],shared)


if __name__ == "__main__":
    unittest.main()
