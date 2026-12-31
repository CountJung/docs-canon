"""Offline checks for live activity, saved context and reviewed translations."""
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import board_chat as chat
import board_context as context
import board_flow as flow
import board_translate as translate
import check_docs as docs


class BoardExtensions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        for mock in (patch.object(Path, "home", return_value=self.home),
                     patch.object(chat, "PRIVATE", self.home / "private"),
                     patch.object(chat, "executable", side_effect=AssertionError("offline only"))):
            mock.start()
            self.addCleanup(mock.stop)
        self.project = "a"*64
        self.chat = chat.BoardChat(self.project)
        self.addCleanup(self.chat.shutdown)
        self.cards = [dict(id=f"QA-{i}", chatKey=str(i)*64, group="active") for i in range(1, 7)]

    def test_regional_and_custom_languages(self):
        root = self.home / "project"
        root.mkdir()
        paths = {k:root/(k.upper()+".md") for k in ("todo","pending","history")}
        paths["todo"].write_bytes(b"- [ ] X-1 Check\n")
        project = root/"kanban.json"
        project.write_bytes(b'{"source":"en","languages":["ko","en"]}')
        translation = root/"TODO-pt-BR.md"
        translation.write_bytes(b"# Keep")
        with patch.object(docs,"system_language",return_value="en-US"), \
                patch.object(docs,"regional_language",return_value="ko-KR"):
            info = docs.language_settings(root,paths)
            self.assertEqual(("en-US","ko-KR","en-US"), (info["system"],info["regional"],info["writing"]))
            self.assertIn("ko-KR",info["options"])
            info = docs.save_language(root,paths,dict(tag="en",manage=False,writing="locale"))
            self.assertEqual("ko-KR",info["writing"])
            self.assertEqual("ko-KR",docs.initial_language(root,paths))
            self.assertIn("ko-KR",docs.board_snapshot(root,paths)["cards"][0]["instruction"])
            for tag in ("pt-br","pt-BR","fr-CA"):
                docs.save_language(root,paths,dict(tag=tag,manage=True,add=True,writing="pt-BR"))
            info = docs.save_language(root,paths,dict(tag="en",manage=False))
            self.assertEqual(["pt-BR","fr-CA"],info["added"])
            self.assertEqual("pt-BR",info["writing"])
            info = docs.save_language(root,paths,dict(tag="pt-BR",manage=False,remove=True))
            self.assertEqual(["fr-CA"],info["managed"])
            self.assertEqual("en-US",info["writing"])
            with self.assertRaises(ValueError):
                docs.save_language(root,paths,dict(tag="en",manage=False,remove=True))
            with self.assertRaises(ValueError):
                docs.save_language(root,paths,dict(tag="../x",manage=True,add=True))
            self.assertEqual(translation.read_bytes(),b"# Keep")
            self.assertEqual(project.read_bytes(),b'{"source":"en","languages":["ko","en"]}')

    def test_locale_normalization_and_fallback(self):
        self.assertEqual("pt-BR",docs.locale_tag("pt_BR.UTF-8"))
        self.assertEqual("zh-Hant-TW",docs.locale_tag("zh_hant_tw@calendar=gregorian"))
        self.assertFalse(docs.locale_tag("C.UTF-8"))
        with patch.object(docs,"system_language",return_value="ko-KR"):
            self.assertEqual("ko-KR",docs.writing_language("locale",""))

    def running(self):
        return docs.running_card(self.chat, self.cards, self.project)

    def test_system_language_is_independent_of_board_and_source(self):
        root = self.home / "project"
        root.mkdir()
        (root/"README.md").write_text("# Example", encoding="utf8")
        (root/"example.py").write_text("# TODO check sample input", encoding="utf8")
        paths = {name:root/"docs"/(name.upper()+".md") for name in ("todo","pending","history")}
        with patch.object(docs, "system_language", return_value="ko-KR"):
            self.assertEqual(0, docs.main([str(root), "--init"]))
            self.assertIn("에이전트",docs.read(paths["todo"]))
            self.assertIn("ko-KR",docs.board_snapshot(root,paths)["cards"][0]["instruction"])
            self.assertIn("예정",docs.read(paths["todo"]))
            docs.save_language(root,paths,dict(tag="en",manage=False))
            state = docs.language_settings(root,paths)
            self.assertEqual(("ko-KR","en","ko"),(state["writing"],state["selected"],state["source"]))
            paths["todo"].write_text("# Open work", encoding="utf8")
            docs.save_language(root,paths,dict(tag="ko",manage=False))
            state = docs.language_settings(root,paths)
            self.assertEqual(("ko-KR","ko","en"),(state["writing"],state["selected"],state["source"]))
            self.assertIn("ko-KR",chat.writing_rule(state["writing"]))
            self.assertEqual("# Open work",docs.read(paths["todo"]))
        with patch.object(docs, "system_language", return_value="en-US"):
            self.assertEqual("en-US",docs.document_language())
        with patch.object(docs, "system_language", return_value="C"):
            self.assertEqual("en",docs.document_language())

    def test_six_cards_one_live_row_no_lane_inference(self):
        self.assertEqual("", self.running())
        rows = [dict(id=c["id"], state="waiting") for c in self.cards]
        q = dict(state="running", items=rows, index=4)
        job = dict(card="3"*64, state="running")
        with patch.object(self.chat, "flow", SimpleNamespace(queue=SimpleNamespace(q=q), job=job)):
            self.assertEqual("", self.running())
            rows[4].update(state="running")
            self.assertEqual("5"*64, self.running())
            q.update(state="pausing")
            self.assertEqual("5"*64, self.running())
            self.chat.flow.queue.signal="now"
            self.assertEqual("", self.running())
            self.chat.flow.queue.signal=""
            q.update(state="running")
            rows[4].update(state="done")
            q.update(index=5)
            rows[5].update(state="running")
            self.assertEqual("6"*64, self.running())
            self.cards.append(dict(self.cards[-1]))
            self.assertEqual("", self.running())
            q.update(state="done")
            self.assertEqual("3"*64, self.running())
            for state in ("paused", "approval", "failed", "cancelled", "done"):
                job.update(state=state)
                self.assertEqual("", self.running())
        with patch.object(self.chat, "job", SimpleNamespace(phase="waiting")), \
                patch.object(self.chat, "room", ("session", "codex", "2"*64, "saved")):
            self.assertEqual("2"*64, self.running())

    def test_activity_follows_unique_id_through_edits_and_general_chat(self):
        docs.work_signal(self.project,self.cards,"QA-1")
        self.cards[0]["chatKey"]="a"*64
        with patch.object(self.chat,"job",SimpleNamespace(phase="waiting")), \
                patch.object(self.chat,"room",("session","codex","board","isolated")):
            self.assertEqual("a"*64,self.running())
        job=dict(state="running",card="1"*64,label="QA-1")
        with patch.object(self.chat,"flow",SimpleNamespace(queue=None,job=job)):
            self.assertEqual("a"*64,self.running())
            self.cards.append(dict(self.cards[0],chatKey="b"*64))
            self.assertEqual("",self.running())
        self.assertEqual("",self.running())

    def test_direct_work_lasts_until_explicit_end_or_status_change(self):
        with self.assertRaises(ValueError):
            docs.work_signal(self.project, self.cards, "QA-7")
        docs.work_signal(self.project, self.cards, "QA-1")
        self.assertEqual("1"*64, self.running())
        self.cards[0]["group"] = "review"
        self.assertEqual("", docs.work_signal(self.project, self.cards, observed=1))
        self.cards[0]["group"] = "active"
        self.assertEqual("1"*64, self.running())
        self.cards[0]["group"] = "review"
        self.assertEqual("", self.running())
        self.cards[0]["group"] = "active"
        self.assertEqual("", self.running())
        docs.work_signal(self.project, self.cards, "QA-2")
        docs.work_signal(self.project, [], end="QA-1")
        self.assertEqual("2"*64, self.running())
        for elapsed in (601, 86400):
            with patch.object(time, "time", return_value=time.time()+elapsed):
                self.assertEqual("2"*64, self.running())
        with patch.object(Path,"unlink",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                docs.work_signal(self.project, [], end="QA-2")
        self.assertEqual("2"*64, self.running())
        for _ in range(2):
            docs.work_signal(self.project, [], end="QA-2")
            self.assertEqual("", self.running())

    def test_explicit_checkpoint_and_direct_budget_are_hints_not_owner_transfer(self):
        import json
        card=self.cards[0]
        card.update(owner="Developer",scope="Implemented",next="Test",evidence="Initial log")
        now=time.time()
        signal=self.home/".docs-canon"/"boards"/(self.project+".working")
        with patch.object(time,"time",return_value=now):
            docs.work_signal(self.project,self.cards,"QA-1",minutes=90,reworks=2)
        raw=signal.read_bytes()
        with patch.object(time,"time",return_value=now+1801):
            board={}
            self.assertEqual("1"*64,docs.running_card(None,self.cards,self.project,board=board))
            self.assertTrue(board["directStale"])
            self.assertIsNone(board["directProgressAt"])
            self.assertFalse(board["directBudget"]["reached"])
            self.assertEqual(raw,signal.read_bytes()) # poll never creates a milestone
            docs.work_signal(self.project,self.cards,"QA-1")
            self.assertEqual(raw,signal.read_bytes()) # no start/budget reset
            with self.assertRaises(ValueError):
                docs.work_signal(self.project,self.cards,progress="QA-1")
            card["evidence"]="New verified milestone"
            docs.work_signal(self.project,self.cards,progress="QA-1")
            board={}
            self.assertEqual("1"*64,docs.running_card(None,self.cards,self.project,board=board))
            self.assertFalse(board["directStale"])
            self.assertEqual(now+1801,board["directProgressAt"])
            with self.assertRaises(ValueError):
                docs.work_signal(self.project,self.cards,progress="QA-1")
            card["evidence"]="One rework checked"
            docs.work_signal(self.project,self.cards,progress="QA-1",reworked=True)
            card["evidence"]="Second rework checked"
            docs.work_signal(self.project,self.cards,progress="QA-1",reworked=True)
            board={}
            self.assertEqual("1"*64,docs.running_card(None,self.cards,self.project,board=board))
            self.assertTrue(board["directBudget"]["reached"])
            self.assertEqual("Developer",card["owner"])
            self.assertEqual("active",card["group"])
            self.assertEqual(2,json.loads(signal.read_text())["reworks"])
            with self.assertRaises(ValueError):
                docs.work_signal(self.project,self.cards,"QA-1",minutes=100)
        with patch.object(time,"time",return_value=now+6000):
            board={}
            self.assertEqual("1"*64,docs.running_card(None,self.cards,self.project,board=board))
            self.assertTrue(board["directStale"])
            self.assertTrue(board["directBudget"]["reached"])
            self.assertEqual("Developer",card["owner"])
        docs.work_signal(self.project,self.cards,end="QA-1")
        self.assertFalse(signal.exists())

    def test_queue_does_not_hide_direct_work_status_changes(self):
        docs.work_signal(self.project, self.cards, "QA-1")
        q = dict(state="running", items=[dict(id="QA-2", state="running")], index=0)
        board = {}
        with patch.object(self.chat, "flow", SimpleNamespace(queue=SimpleNamespace(q=q))):
            self.assertEqual("2"*64, docs.running_card(self.chat, self.cards, self.project, board=board))
            self.assertNotIn("directStart", board)
            self.cards[0]["group"] = "review"
            self.assertEqual("2"*64, self.running())
        self.cards[0]["group"] = "active"
        self.assertEqual("", self.running())

    def test_cancelled_history_retires_direct_work_but_missing_row_does_not(self):
        docs.work_signal(self.project, self.cards, "QA-1")
        self.assertEqual("", docs.running_card(None, [], self.project))
        self.assertEqual("1"*64, self.running())
        paths = {name:self.home/name for name in ("todo","pending","history")}
        paths["todo"].write_text("# Work", encoding="utf8")
        paths["history"].write_text("### QA-1 — withdrawn (Cancelled)", encoding="utf8")
        cancelled = set()
        data = docs.board_snapshot(self.home, paths, ("","",False), cancelled=cancelled)
        self.assertEqual({"QA-1"}, cancelled)
        self.assertEqual([], data["cards"])
        self.assertEqual("", docs.running_card(None, data["cards"], self.project, cancelled=cancelled))
        self.assertEqual("", self.running())

    def test_failed_signal_cleanup_warns_and_retries_without_blocking_board(self):
        docs.work_signal(self.project, self.cards, "QA-1")
        self.cards[0]["group"] = "done"
        board = {"warnings":[]}
        with patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertEqual("", docs.running_card(None, self.cards, self.project, board=board))
        self.assertEqual(1, len(board["warnings"]))
        self.assertEqual("", self.running())
        self.cards[0]["group"] = "active"
        self.assertEqual("", self.running())

    def test_legacy_signal_cannot_resurrect_an_abandoned_task(self):
        import json
        signal=self.home/".docs-canon"/"boards"/(self.project+".working")
        signal.parent.mkdir(parents=True,exist_ok=True)
        signal.write_text(json.dumps(["QA-1","1"*64,time.time()]),encoding="utf8")
        self.assertEqual("1"*64, self.running())
        with patch.object(time, "time", return_value=time.time()+601):
            self.assertEqual("", self.running())
            docs.work_signal(self.project, self.cards, "QA-1")
            self.assertEqual("1"*64, self.running())

    def test_auto_disabled_even_after_board_stops(self):
        root = self.home
        paths = {name:root/name for name in ("todo","pending","history")}
        identity = docs.board_identity(root, paths)
        docs.board_option(identity, "no-auto", True)
        with patch("subprocess.Popen", side_effect=AssertionError("disabled")), \
                patch.object(docs,"board_build",side_effect=AssertionError("disabled locale probe")):
            self.assertEqual(0, docs.ensure_board(root, paths, 8765))
        docs.board_option(identity, "no-auto", False)
        self.assertFalse(docs.board_option(identity, "no-auto"))

    def test_saved_opt_in_consent_isolation_and_clear(self):
        card = self.cards[0]["chatKey"]
        self.chat.writing = "ko-KR"
        data = dict(mode="saved", card=card, vendor="codex", session="b"*32,
                    confirmed=True, includedOnly="codex", rev="new", noteRev="new", message="Question")
        def call(action, **extra):
            return self.chat.handle(dict(data, action=action, **extra), lambda *args:True)

        note = call("note", note="Remember task boundaries")
        with self.assertRaisesRegex(chat.Refused, "stale"):
            call("note", note="Stale note")
        data["noteRev"] = note["noteRev"]
        with self.assertRaises(chat.Refused):
            call("send")
        prompts = []
        def respond(turn, prompt):
            prompts.append(prompt)
            turn.answer = "Sample answer"
        with patch.object(chat.Turn, "run", respond):
            call("send", shareContext=True)
            self.chat.worker.join(3)
        self.assertIn("Remember task boundaries", prompts[0])
        self.assertIn("ko-KR",prompts[0])
        saved = call("state", session="c"*32)
        self.assertEqual("Sample answer", saved["prior"][0]["answer"])
        self.assertEqual([], call("state", mode="isolated")["turns"])
        self.assertEqual("", call("state", vendor="agy")["note"])
        other = call("state", card=self.cards[1]["chatKey"])
        self.assertEqual(note["note"], other["note"])
        self.assertFalse(other["turns"])
        self.assertFalse(context.Memory(self.chat.private, "other", chat.Refused).snapshot("codex", card)["note"])
        self.assertEqual([], call("new", rev=saved["rev"])["turns"])
        self.assertFalse(call("state")["prior"])
        self.assertEqual([], context.recent([dict(user="sample", reply="."*6100)]))

    def test_current_thread_excludes_tools_media_secrets_and_incomplete_answers(self):
        rows = [
            dict(status="interrupted", completedAt=None, items=[
                dict(type="userMessage", content=[dict(type="text",text="pending"),dict(type="image",url="private-image")]),
                dict(type="agentMessage", phase="commentary",text="private-progress")]),
            dict(status="completed", completedAt=10, items=[
                dict(type="userMessage",content=[dict(type="text",text="hello")]),
                dict(type="commandExecution",output="private-output"),
                dict(type="agentMessage",phase="final_answer",text="password=private-secret")])]
        turns, idle = chat.ORIGIN["transcript"](rows,chat.guarded_text)
        self.assertFalse(idle)
        self.assertEqual(turns,[{"user":"hello","reply":"[…]"},{"user":"pending","reply":""}])
        self.assertTrue(chat.ORIGIN["transcript"](rows[1:],chat.guarded_text)[1])
        self.assertEqual(len(chat.ORIGIN["transcript"](rows*8,chat.guarded_text)[0]),12)

    def test_thread_reader_verifies_project_and_id_before_reading_text(self):
        self.home.joinpath("nested/.git").mkdir(parents=True)
        for cwd,ref,extra in ((self.home.parent,"A",{}),(self.home/"nested","A",{}),
                              (self.home,"B",{}),(self.home,"A",{"source":{"subAgent":{}}})):
            def rpc(i,method,params):
                self.assertEqual(method,"thread/read")
                return dict(thread=dict(id=ref,cwd=str(cwd),**extra))
            with self.assertRaises(ValueError):
                chat.ORIGIN["read_codex"](rpc,"A",self.home,chat.guarded_text)

    def test_active_thread_overrides_previous_completed_turn(self):
        for status, expected in (("active",False),("systemError",False),("idle",True),("notLoaded",True)):
            def rpc(i,method,params):
                if method=="thread/read":
                    return dict(thread=dict(id="A",cwd=str(self.home),status=dict(type=status)))
                return dict(data=[dict(completedAt=10,status="completed",items=[])])
            self.assertEqual(chat.ORIGIN["read_codex"](rpc,"A",self.home,chat.guarded_text)[1],expected)

    def test_explicit_project_link_requires_current_launcher_and_current_thread(self):
        root = self.home/"target"
        source = self.home/"source"
        for project in (root, source):
            (project/".git").mkdir(parents=True)
            (project/"docs").mkdir()
            (project/"docs/TODO.md").write_text("# Work",encoding="utf8")
        ref = "01234567-1234-1234-1234-0123456789ab"
        env = dict(CODEX_THREAD_ID=ref, DISPLAY=":0")
        event = dict(vendor="codex", id=ref)
        with patch.object(Path, "cwd", return_value=root):
            bind = docs.current_app_binding(root, str(source), env)
            self.assertEqual(bind,dict(event,sourceProject=str(source)))
            self.assertEqual(docs.current_app_binding(root,None,env), event)
            for other in ({}, dict(env,CLAUDE_CODE_SESSION_ID=ref), dict(env,SSH_TTY="1")):
                self.assertIsNone(docs.current_app_binding(root,str(source),other))
            self.assertIsNone(docs.current_app_binding(source,str(source),env))
        with patch.object(chat,"codex_snapshot",return_value=([],False,None)) as read:
            for invalid in (dict(bind, vendor="claude"), dict(bind,kind="Stop"),
                            dict(bind,sourceProject=str(self.home)),dict(bind,sourceProject="relative")):
                with self.assertRaises(chat.Refused):
                    self.chat.connect(invalid,root)
            read.assert_not_called()
            self.chat.connect(bind,root)
            link = self.chat.origin
            read.assert_called_once_with(ref,source)
            self.chat.connect(event,root)
            self.assertIs(self.chat.origin,link)
            read.assert_called_with(ref,source)
            self.chat.refresh_origin(dict(action="send",vendor="codex",origin=link.key))
            read.assert_called_with(ref,source)
            link.created -= 9*3600
            self.chat.connect(event,root)
            read.assert_called_with(ref,root)
            self.assertIsNot(self.chat.origin,link)
            self.chat.connect(bind,root)
            other = "f"+ref[1:]
            self.chat.connect(dict(event,id=other),root)
            read.assert_called_with(other,root)

    def test_failed_source_change_clears_previous_link(self):
        ref = "01234567-1234-1234-1234-0123456789ab"
        event = dict(vendor="codex",id=ref)
        project = self.home/"demo"
        (project/".git").mkdir(parents=True)
        with patch.object(chat,"codex_snapshot",return_value=([],True,None)) as read:
            self.chat.connect(event,project)
            with self.assertRaises(chat.Refused):
                self.chat.connect(dict(event,sourceProject="relative"),project)
            self.assertIsNone(self.chat.origin)
            self.chat.connect(event,project)
            with self.assertRaises(chat.Refused):
                self.chat.connect(dict(event,id="invalid",sourceProject=str(project)), project)
            self.assertIsNone(self.chat.origin)
            self.chat.connect(event,project)
            self.chat.connect({"kind":"unlink"},project)
            self.assertIsNone(self.chat.origin)
            self.chat.connect(event,project)
            read.side_effect = chat.Refused("session")
            with self.assertRaises(chat.Refused):
                self.chat.connect(dict(event,sourceProject=str(project)),project)
            self.assertIsNone(self.chat.origin)

    def test_hook_cannot_override_the_source_project(self):
        import io, json, contextlib
        root = self.home/"test"
        (root/"docs").mkdir(parents=True)
        (root/"docs/TODO.md").write_text("# Work",encoding="utf8")
        with patch("sys.stdin") as stream, patch.object(docs,"ensure_board") as launch, \
                contextlib.redirect_stderr(io.StringIO()):
            stream.buffer=io.BytesIO(json.dumps({"sourceProject":str(root)}).encode())
            with self.assertRaises(SystemExit):
                docs.main([str(root),"--board","ensure","--app-input","--no-open"])
            with self.assertRaises(SystemExit):
                docs.main([str(root),"--board","ensure","--app-input","--app-source",str(root)])
            launch.assert_not_called()

    def claude_projects(self):
        parent = self.home/"Code"
        a, b = parent/"A", parent/"B"
        for root in (a,b):
            (root/".git").mkdir(parents=True)
            (root/"docs").mkdir()
            (root/"docs/TODO.md").write_text("# Tasks",encoding="utf8")
        ref = "01234567-1234-1234-1234-0123456789ab"
        env = dict(CLAUDE_CODE_SESSION_ID=ref, DISPLAY=":0")
        event = dict(cwd=str(parent),session_id=ref,hook_event_name="SessionStart")
        return a, b, env, event

    def test_claude_parent_binding_and_exclusions(self):
        a,b,env,event = self.claude_projects()
        route = lambda **kw: docs.hook_project(dict(event,**kw),env,"claude")
        self.assertEqual(route(),(None,False))
        self.assertEqual(route(cwd=str(a)),(a,False))
        with patch.object(Path,"cwd",return_value=a):
            bind = docs.current_app_binding(a,None,env)
            self.assertEqual(dict(bind,claudeCwd=str(a.parent)),docs.current_app_binding(a,str(a.parent),env))
            self.assertIsNone(docs.current_app_binding(a,str(b),env))
        self.chat.connect(bind,a)
        self.assertEqual(route(),(a,True))
        self.assertEqual(route(cwd=str(b)),(a,True))
        self.assertEqual(route(session_id="f"+event["session_id"][1:]),(None,False))
        self.assertEqual(docs.hook_project(event,env,"codex"),(None,False))
        for key in ("CI","SSH_CONNECTION","SSH_CLIENT","SSH_TTY","DOCS_CANON_NO_BOARD","DOCS_CANON_NO_CHAT"):
            self.assertEqual(docs.hook_project(event,dict(env,**{key:"1"}),"claude"),(None,False))
        for fields in (dict(read_only=True),dict(source="subagent"),dict(agent_id="other"),dict(source="clear")):
            self.assertEqual(route(**fields),(None,False))
        self.assertEqual(self.chat.origin.turns,[])
        self.assertFalse(self.chat.origin.idle)
        a.rename(a.with_name("moved"))
        with self.assertRaises(OSError):
            route()
        self.assertFalse(self.chat.current_origin(self.chat.origin))

    def nested_repository(self):
        top = self.home/"repo"
        app = top/"GUI/App"
        (top/".git").mkdir(parents=True)
        (app/"docs").mkdir(parents=True)
        (app/"Views").mkdir()
        (app/"AGENTS.md").write_text("# App",encoding="utf8")
        (app/"docs/TODO.md").write_text("- [ ] APP-1 work\n",encoding="utf8")
        ref = "01234567-1234-1234-1234-0123456789ab"
        event = dict(cwd=str(app),session_id=ref,hook_event_name="SessionStart",source="startup")
        return top, app, event, dict(DISPLAY=":0")

    def test_nested_project_is_selected_only_without_a_top_level_todo(self):
        top, app, event, env = self.nested_repository()
        for folder in (app, app/"Views", app/"docs", top/"GUI", top):
            self.assertEqual(docs.board_project(dict(cwd=str(folder)),env),app,folder)
            self.assertEqual(docs.hook_project(dict(event,cwd=str(folder)),env,"claude"),(app,False))
        self.assertIn(f'"{app.as_posix()}" --board ensure',docs.session_note(dict(event,source="compact"),env))
        # Without an entry document the folder is not a project.
        (app/"AGENTS.md").rename(app/"notes.txt")
        self.assertEqual(docs.board_project(event,env),top)
        (app/"notes.txt").rename(app/"AGENTS.md")
        # Two candidates below the top level are ambiguous there, but not inside one of them.
        other = top/"API"
        (other/"docs").mkdir(parents=True)
        (other/"README.md").write_text("# API",encoding="utf8")
        (other/"docs/TODO.md").write_text("- [ ] API-1 work\n",encoding="utf8")
        self.assertEqual(docs.board_project(dict(cwd=str(top)),env),top)
        self.assertEqual(docs.board_project(dict(cwd=str(other)),env),other)
        self.assertEqual(docs.board_project(event,env),app)
        (top/"docs").mkdir()
        for name in ("docs/TODO.md","docs/TASKS.md","TODO.md"):
            (top/name).write_text("- [ ] TOP-1 work\n",encoding="utf8")
            for folder in (app, other, top):
                self.assertEqual(docs.board_project(dict(cwd=str(folder)),env),top,name)
            (top/name).unlink()

    def test_nested_project_hooks_and_commands_share_one_board(self):
        import contextlib, io, json, os, subprocess
        top, app, event, env = self.nested_repository()
        real = subprocess.run
        def git_only(command, *args, **kwargs):
            return real(command, *args, **kwargs) if command[0]=="git" else None
        seen = []
        def launch(root, paths, *args, **kwargs):
            seen.append((root, docs.board_identity(root,paths)))
            return 0
        with patch.object(docs,"ensure_board",side_effect=launch), contextlib.redirect_stdout(io.StringIO()):
            for folder in (app, top):
                docs.main([str(folder),"--board","ensure"])
            for folder in (app, app/"Views", top):
                for args, kind in ((["--session-start"],"SessionStart"), (["--agent-work","claude"],"UserPromptSubmit"),
                                   (["--agent-work","codex"],"UserPromptSubmit")):
                    hook = dict(event,cwd=str(folder),hook_event_name=kind,prompt="hello")
                    with patch.dict(os.environ,env), patch("sys.stdin") as stream, \
                            patch("subprocess.run",side_effect=git_only) as run:
                        for key in ("CI","SSH_CONNECTION","SSH_CLIENT","SSH_TTY","DOCS_CANON_NO_BOARD"):
                            os.environ.pop(key,None)
                        stream.buffer = io.BytesIO(json.dumps(hook).encode())
                        docs.main(args)
                    command = run.call_args.args[0]
                    # A session above the project must not be linked by its own hook.
                    self.assertEqual("--app-input" in command, args[0]=="--agent-work" and folder!=top)
                    docs.main([a for a in command[7:] if a!="--app-input"])
            for vendor in ("claude","codex"):
                hook = dict(event,cwd=str(top),hook_event_name="Stop",last_assistant_message="done")
                with patch.dict(os.environ,env), patch("sys.stdin") as stream, \
                        patch("subprocess.run",side_effect=git_only) as run:
                    for key in ("CI","SSH_CONNECTION","SSH_CLIENT","SSH_TTY","DOCS_CANON_NO_BOARD"):
                        os.environ.pop(key,None)
                    stream.buffer = io.BytesIO(json.dumps(hook).encode())
                    docs.main(["--agent-work",vendor])
                # The end of a turn must not reopen a board that the user closed.
                self.assertEqual({call.args[0][0] for call in run.call_args_list},{"git"})
        self.assertEqual(len(seen),11)
        self.assertEqual({root for root,_ in seen},{app})
        self.assertEqual(len(set(seen)),1)

    def test_nested_board_shows_the_gate_of_the_top_level(self):
        top, app, event, env = self.nested_repository()
        (app/"docs/TODO.md").write_text("| ID | 상태 | 작업 |\n|---|---|---|\n| APP-1 | 진행 중 | work |\n",encoding="utf8")
        names = SimpleNamespace(todo=None,pending=None,history=[],docs_dir=None,registry=None)
        verdict = lambda: docs.board_snapshot(app,docs.board_paths(app,names))["cards"][0].get("verdict","")
        self.assertEqual(verdict(),"")
        (top/"docs").mkdir()
        (top/"docs/gate.json").write_text('{"checks":[{"name":"t","command":["python","-V"],"minutes":1}]}',encoding="utf8")
        self.assertTrue(verdict().startswith("UNVERIFIED"))
        self.assertNotIn("top level",verdict())

    def test_nested_project_links_sessions_from_inside_and_from_the_top_level(self):
        top, app, event, env = self.nested_repository()
        ref = event["session_id"]
        self.chat.connect(dict(vendor="claude",id=ref,explicit=True),app)
        self.assertEqual(docs.hook_project(event,env,"claude"),(app,True))
        self.assertEqual(docs.hook_project(dict(event,cwd=str(top)),env,"claude"),(app,True))
        with patch.object(Path,"cwd",return_value=top):
            self.assertEqual(docs.current_app_binding(app,None,dict(env,CLAUDE_CODE_SESSION_ID=ref)),
                             dict(vendor="claude",id=ref,explicit=True))
            self.assertEqual(docs.current_app_binding(app,None,dict(env,CODEX_THREAD_ID=ref)),
                             dict(vendor="codex",id=ref,sourceProject=str(top)))
        def rpc(i,method,params):
            if method=="thread/read":
                return dict(thread=dict(id=ref,cwd=str(app/"Views"),status="idle"))
            return dict(data=[])
        chat.ORIGIN["read_codex"](rpc,ref,app,chat.guarded_text)
        with self.assertRaises(ValueError):
            chat.ORIGIN["read_codex"](rpc,ref,top,chat.guarded_text)

    def test_claude_resume_uses_original_folder_only_for_authenticated_link(self):
        a,b,env,event=self.claude_projects()
        ref=event["session_id"]
        self.chat.connect(dict(vendor="claude",id=ref,explicit=True),a)
        with self.assertRaisesRegex(chat.Refused,"session"):
            self.chat.connect(dict(vendor="claude",id=ref,explicit=True,claudeCwd=str(a)),b)
        self.assertEqual(docs.hook_project(event,env,"claude"),(a,True))
        self.chat.connect(dict(vendor="claude",id=ref,explicit=True),a)
        with self.assertRaisesRegex(chat.Refused,"session"):
            self.chat.connect(dict(vendor="claude",id=ref,claudeCwd=str(b)),a)
        self.chat.connect(dict(vendor="claude",id=ref,kind="UserPromptSubmit",text="hello",
                               routed=True,claudeCwd=str(a.parent)),a)
        self.chat.connect(dict(vendor="claude",id=ref,kind="Stop",text="done"),a)
        turn=chat.Turn("claude")
        self.chat.attach_origin(turn,self.chat.origin)
        with patch.object(chat,"executable",return_value="mock"),patch.object(chat,"run_call") as run:
            turn.run("task")
            auth,send=run.call_args_list
            self.assertNotEqual(auth.args[1],a.parent)
            self.assertEqual(send.args[1],a.parent)
            self.assertEqual(send.args[2][-2:],["--resume",ref])
            self.assertIn("--strict-mcp-config",send.args[2])
            isolated=chat.Turn("claude")
            isolated.run("other")
            self.assertNotEqual(run.call_args.args[1],a.parent)
            self.assertNotIn("--resume",run.call_args.args[2])

    def test_claude_decision_rechecks_after_subscription_probe(self):
        project, _, _, event = self.claude_projects()
        for kind in ("UserPromptSubmit", "Stop"):
            self.chat.connect(dict(vendor="claude", id=event["session_id"], kind=kind, text="hello"), project)
        link = self.chat.origin
        req = dict(card="board", session="1"*32, vendor="claude", mode="origin", origin=link.key,
                   proposalCard="b"*64, stamp="original", action="send", rev=link.rev,
                   confirmed=True, idleConfirmed=True, creditsOff=True, includedOnly="claude", message="ASK-7 answer")
        with patch.object(chat, "executable", return_value="mock"), patch.object(chat, "run_call") as run:
            states = iter([True, False])
            self.chat.handle(req, lambda *_: next(states))
            self.chat.worker.join(4)
            self.assertEqual(run.call_count, 1)  # login check only
            self.assertEqual(self.chat.job.error, "stale")
            self.assertIsNone(self.chat.job.proposal_current)
            self.assertEqual(len(link.turns), 1)

    def test_claude_decision_requires_current_card_and_idle_session(self):
        project, _, _, event = self.claude_projects()
        ref = event["session_id"]
        for kind in ("UserPromptSubmit", "Stop"):
            self.chat.connect(dict(vendor="claude", id=ref, kind=kind, text="hello"), project)
        link = self.chat.origin
        req = dict(card="board", session="1"*32, vendor="claude", mode="origin", origin=link.key,
                   proposalCard="b"*64, stamp="original", action="send", rev=link.rev,
                   confirmed=True, idleConfirmed=True, creditsOff=True, includedOnly="claude", message="ASK-7 answer")
        def current(key, stamp):
            return (key, stamp) == ("b"*64, "original")
        def respond(turn, prompt):
            self.assertEqual(turn.external, ref)
            self.assertIn("ASK-7 answer", prompt)
            turn.session_matched = True
            turn.answer = "noted"
        with patch.object(chat.Turn, "run", respond):
            for reason, change in (("stale", dict(stamp="changed")), ("invalid", dict(proposalCard="board")),
                                   ("consent", dict(creditsOff=False)), ("consent", dict(idleConfirmed=False)),
                                   ("stale", dict(rev="old")), ("stale", dict(origin="other"))):
                with self.assertRaisesRegex(chat.Refused, reason):
                    self.chat.handle(dict(req, **change), current)
            self.chat.handle(req, current)
            self.chat.worker.join(3)
        self.assertEqual(link.turns[-1]["reply"], "noted")
        self.assertEqual(len(link.turns), 2)

    def test_claude_replacement_rejects_late_hooks_and_invalid_explicit_switch(self):
        a,b,env,event = self.claude_projects()
        first = dict(vendor="claude", id=event["session_id"], explicit=True)
        second = dict(first, id="f"+first["id"][1:])
        self.chat.connect(first,a)
        self.chat.connect(second,a)
        self.assertEqual(docs.hook_project(event,env,"claude"),(None,False))
        with self.assertRaises(chat.Refused):
            self.chat.connect(dict(vendor="claude",id=first["id"],kind="UserPromptSubmit",text="late"),a)
        self.assertEqual(self.chat.origin.reference,second["id"])
        restarted = chat.BoardChat(self.project)
        self.addCleanup(restarted.shutdown)
        with self.assertRaises(chat.Refused):
            restarted.connect(dict(vendor="claude",id=first["id"],kind="UserPromptSubmit",text="late"),a)
        with self.assertRaises(chat.Refused):
            self.chat.connect(dict(first,id="bad"),a)
        self.assertIsNone(self.chat.origin)
        self.chat.connect(second,a)
        with patch.dict(chat.ORIGIN, {"claude_project": unittest.mock.Mock(side_effect=ValueError("unavailable"))}):
            with self.assertRaises(ValueError):
                self.chat.connect(first,a)
        self.assertIsNone(self.chat.origin)

    def test_direct_claude_session_returns_to_original_board_without_idle_grant(self):
        a,b,env,event = self.claude_projects()
        binding = dict(vendor="claude",id=event["session_id"])
        for kind in ("UserPromptSubmit","Stop"):
            self.chat.connect(dict(binding,kind=kind,text="initial"),a)
        old = self.chat.origin
        self.assertTrue(old.idle)
        other = chat.BoardChat("b"*64)
        self.addCleanup(other.shutdown)
        other.connect(dict(binding,explicit=True),b)
        self.chat.connect(dict(binding,explicit=True),a)
        self.assertNotEqual(old.key,self.chat.origin.key)
        self.assertFalse(self.chat.origin.idle)

    def test_claude_route_only_metadata_and_expiry(self):
        import sqlite3
        from contextlib import closing
        a,b,env,event = self.claude_projects()
        ref = event["session_id"]
        self.chat.connect(dict(vendor="claude",id=ref,explicit=True),a)
        self.chat.connect(dict(vendor="claude",id=ref,kind="UserPromptSubmit",text="private"),a)
        with closing(sqlite3.connect(self.home/".docs-canon/boards/app-routes.sqlite3")) as db:
            row = db.execute("SELECT * FROM routes").fetchone()
            self.assertEqual(row[:3],("claude",ref,str(a)))
            self.assertEqual(len(row),4)
            with patch.object(time,"time",return_value=row[3]+8*3600):
                self.assertEqual(docs.hook_project(event,env,"claude"),(None,False))
            self.assertIsNone(db.execute("SELECT * FROM routes").fetchone())
        self.assertFalse(self.chat.current_origin(self.chat.origin))

    def test_claude_parent_hooks_move_and_block_previous_board(self):
        import contextlib, io, json, os
        a,b,env,event = self.claude_projects()
        other = chat.BoardChat("b"*64)
        self.addCleanup(other.shutdown)
        binding = dict(vendor="claude",id=event["session_id"],explicit=True)
        self.chat.connect(binding,a)
        def forward(kind, value, target, board):
            hook = dict(event,hook_event_name=kind,prompt=value,last_assistant_message=value)
            with patch.dict(os.environ,env,clear=True), patch("sys.stdin") as stream, \
                    patch("subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()):
                stream.buffer = io.BytesIO(json.dumps(hook).encode())
                docs.main(["--agent-work","claude"])
                self.assertIn(str(target),run.call_args.args[0])
                item = json.loads(run.call_args.kwargs["input"])
                self.assertTrue(item["routed"])
                board.connect(item,target)
                return item
        delayed = forward("UserPromptSubmit","question A",a,self.chat)
        forward("Stop","answer A",a,self.chat)
        link = self.chat.origin
        self.assertTrue(link.idle)
        req = dict(card="board",session="1"*32,vendor="claude")
        def switch(*args,**kwargs):
            other.connect(binding,b)
        with patch.object(chat,"executable",return_value="unused"), patch.object(chat,"run_call",side_effect=switch) as run:
            self.chat.handle(dict(req,action="send",mode="origin",origin=link.key,rev=link.rev,
                                  confirmed=True,idleConfirmed=True,creditsOff=True,includedOnly="claude",message="next"),None)
            self.chat.worker.join(4)
            self.assertEqual(run.call_count,1)
            self.assertEqual(self.chat.job.error,"stale")
        self.assertFalse(self.chat.handle(dict(req,action="origin"),None)["linked"])
        with self.assertRaises(chat.Refused):
            self.chat.connect(delayed,a)
        forward("UserPromptSubmit","question B",b,other)
        forward("Stop","answer B",b,other)
        self.assertEqual(link.turns,[dict(user="question A",reply="answer A")])
        self.assertEqual(other.origin.turns,[dict(user="question B",reply="answer B")])
        self.chat.connect(binding,a)
        self.assertNotEqual(self.chat.origin.key,link.key)
        self.assertFalse(self.chat.origin.idle)
        self.assertFalse(self.chat.origin.turns)
        self.assertFalse(other.current_origin(other.origin))

    def test_typed_app_hook_forwards_only_the_current_public_message(self):
        import contextlib, io, json, os
        root = self.home/"private"/"demo"
        (root/"docs").mkdir(parents=True)
        (root/"docs/TODO.md").write_text("# Work",encoding="utf8")
        (root/"README.md").write_text("# Demo",encoding="utf8")
        ref = "01234567-1234-1234-1234-0123456789ab"
        for vendor,event,text in (
            ("claude", dict(session_id=ref,hook_event_name="UserPromptSubmit",prompt="hello"), "hello"),
            ("claude", dict(session_id=ref,hook_event_name="Stop",last_assistant_message="final"), "final"),
            ("agy",dict(conversationId=ref,hookEventName="PreInvocation",lastUserInput="hello"),"hello"),
            ("agy",dict(conversationId=ref,hookEventName="Stop",fullyIdle=True),None),
            ("agy",dict(conversationId=ref,rootConversationId="other",hookEventName="PreInvocation",
                        lastUserInput="private"),None)):
            with patch.dict(os.environ,{"DISPLAY":":0"},clear=True), patch("sys.stdin") as stream, \
                    patch("subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()):
                stream.buffer=io.BytesIO(json.dumps(dict(event,cwd=str(root),tool_output="private")).encode())
                docs.main(["--agent-work",vendor])
                if text is None:
                    run.assert_not_called()
                else:
                    payload=json.loads(run.call_args.kwargs["input"])
                    kind = event.get("hook_event_name", "BeforeAgent")
                    expected = dict(vendor=vendor, id=ref, kind=kind, text=text)
                    if vendor == "claude" and kind == "UserPromptSubmit":
                        expected["claudeCwd"] = str(root)
                    self.assertEqual(payload, expected)
                    self.assertNotIn(text,run.call_args.args[0])

    def test_failed_replacement_does_not_expose_the_previous_session(self):
        ref = "01234567-1234-1234-1234-0123456789ab"
        data = dict(action="origin",vendor="codex",card="board",session="1"*32)
        self.chat.connect(dict(vendor="claude",id=ref),self.home)
        with patch.object(chat, "codex_snapshot", side_effect=chat.Refused("session")):
            with self.assertRaises(chat.Refused):
                self.chat.connect(dict(vendor="codex",id="f"+ref[1:]),self.home)
        self.assertFalse(self.chat.handle(data,None)["linked"])

        for vendor,kind in (("claude","UserPromptSubmit"),("agy","BeforeAgent")):
            self.chat.connect(dict(vendor=vendor,id=ref),self.home)
            with self.assertRaises(ValueError):
                self.chat.connect(dict(vendor=vendor,id="f"+ref[1:],kind=kind,text=""),self.home)
            self.assertFalse(self.chat.handle(data,None)["linked"])

    def test_changed_session_or_new_app_turn_during_plan_check_prevents_resume(self):
        ref = "01234567-1234-1234-1234-0123456789ab"
        for switch in (True, False):
            event = dict(vendor="codex",id=ref)
            data = dict(vendor="codex",card="board",session="1"*32)
            def check(job, cwd, args, payload="", authorize=False):
                if switch:
                    self.chat.connect(dict(vendor="claude",id=ref),self.home)
                else:
                    read.return_value=([dict(user="another question",reply="")],False,None)
            with patch.object(chat,"codex_snapshot",return_value=([dict(user="done",reply="yes")],True,None)) as read, \
                    patch.object(chat,"executable",return_value="unused"), patch.object(chat,"run_call",side_effect=check) as invoke:
                self.chat.retry_at.clear()
                self.chat.connect(event,self.home)
                link = self.chat.origin
                self.chat.handle(dict(data,action="send",mode="origin",origin=link.key,rev=link.rev,
                                      message="new",includedOnly="codex",confirmed=True,idleConfirmed=True),None)
                self.chat.worker.join(3)
                self.assertEqual(self.chat.job.error,"stale")
                self.assertEqual(invoke.call_count,1)
                self.assertTrue(invoke.call_args.kwargs["authorize"])

    def test_nested_document_project_rejected_and_opt_out_when_auto_disabled(self):
        project=self.home/"project"
        child=project/"smaller"
        for folder in (project,child):
            (folder/"docs").mkdir(parents=True)
            (folder/"docs/TODO.md").write_text("# Work",encoding="utf8")
            (folder/"README.md").write_text("# Project",encoding="utf8")
        def rpc(i,method,params):
            self.assertEqual(method,"thread/read")
            return dict(thread=dict(id="A",cwd=str(child)))
        with self.assertRaises(ValueError):
            chat.ORIGIN["read_codex"](rpc,"A",project,chat.guarded_text)
        with patch.object(docs,"board_identity",return_value=self.project):
            docs.board_option(self.project,"no-auto",True)
            self.assertEqual(docs.main([str(project),"--board","ensure","--app-link","off"]),0)
            self.assertTrue(docs.board_option(self.project,"no-origin"))

    def test_bound_session_requires_latest_idle_revision_and_same_project_room(self):
        ref = "01234567-1234-1234-1234-0123456789ab"
        data = dict(vendor="codex",card="board",session="1"*32)
        link = dict(vendor="codex",id=ref)
        def call(action, **kwargs):
            return self.chat.handle(dict(data,action=action,**kwargs),lambda *args: True)
        self.assertFalse(call("origin")["linked"])
        seen = []
        def respond(turn,prompt):
            seen.append((turn.external,prompt))
            turn.session_matched=True
            turn.answer="app answer"
        with patch.object(chat,"codex_snapshot",return_value=([dict(user="app question",reply="")],False,None)) as read:
            self.chat.connect(link,self.home)
            info = call("origin")
            self.assertFalse(info["needsFirst"])  # A question already exists.
            self.assertNotIn(ref,str(info))
            data.update(mode="origin",origin=info["origin"])
            rev = call("state")["rev"]
            with self.assertRaisesRegex(chat.Refused,"invalid"):
                call("state",card="a"*64)
            with self.assertRaisesRegex(chat.Refused,"invalid"):
                call("new")
            with self.assertRaisesRegex(chat.Refused,"stale"):
                call("state",vendor="claude")
            args = dict(rev=rev,message="board question",includedOnly="codex",confirmed=True,idleConfirmed=True)
            with self.assertRaisesRegex(chat.Refused,"consent"):
                call("send",**args)
            with self.assertRaisesRegex(chat.Refused,"session"):
                call("send",mode="desktop",reference=ref,**args)
            read.return_value=([dict(user="app question",reply="app reply")],True,None)
            with self.assertRaisesRegex(chat.Refused,"stale"):
                call("send",**args)
            args["rev"]=call("state")["rev"]
            with self.assertRaisesRegex(chat.Refused,"session"):
                call("send",mode="desktop",reference=ref,**args)
            with patch.object(chat.Turn,"run",respond):
                call("send",**args)
                self.chat.worker.join(3)
            result = call("state")
            self.assertTrue(result["matched"])
            self.assertEqual(result["turns"][-1]["reply"],"app answer")
            self.assertEqual(len(seen),1)
            self.assertEqual(seen[0][0],ref)
            self.assertNotIn("app question",seen[0][1])
            self.assertIn("Continue this app session from Kanban.",seen[0][1])
            self.assertNotIn("isolated Kanban",seen[0][1])
            turns,_ = chat.ORIGIN["transcript"]([dict(items=[dict(type="userMessage",content=[
                dict(type="text",text=seen[0][1])])])],chat.guarded_text)
            self.assertEqual(turns[0]["user"],"board question")
            self.chat.connect(dict(link,id="f"+ref[1:]),self.home)
            with self.assertRaisesRegex(chat.Refused,"stale"):
                call("state")

    def test_app_hooks_keep_one_session_and_discard_late_stop(self):
        for vendor,start,end in (("claude","UserPromptSubmit","Stop"),("agy","BeforeAgent","AfterAgent")):
            event=dict(vendor=vendor,id="01234567-1234-1234-1234-0123456789ab")
            self.chat.connect(dict(event,kind="bind"),self.home)
            probe=dict(action="origin",card="board",vendor=vendor,session="1"*32)
            before = self.chat.handle(probe,lambda *args: True)
            self.assertTrue(before["needsFirst"])
            self.chat.job = chat.Turn("codex")
            for kind,value in ((start,"test"),(start,"test"),(end,"answer"),(end,"answer")):
                self.chat.connect(dict(event,kind=kind,text=value),self.home)
            self.assertEqual(self.chat.origin.turns,[dict(user="test",reply="answer")])
            after = self.chat.handle(probe,lambda *args: True)
            self.assertFalse(after["needsFirst"])
            self.assertEqual(before["origin"],after["origin"])
            self.assertNotEqual(before["rev"],after["rev"])
            self.assertEqual(after["rev"],self.chat.origin.rev)
            with self.assertRaises(chat.Refused):
                self.chat.connect(dict(event,id="f"+event["id"][1:],kind=end,text="wrong"),self.home)
            self.assertTrue(self.chat.origin.idle)
            self.chat.job = None
            self.chat.origin.created-=9*3600
            self.assertFalse(self.chat.handle(dict(action="origin",card="board",session="1"*32,
                                                   vendor=vendor),None)["linked"])

    def test_resume_flags_and_idle_consent(self):
        ref = "01234567-1234-1234-1234-0123456789ab"
        for vendor, original, expected in (
                ("codex", ["exec", "--ephemeral", "-"], ["exec", "resume", ref, "-"]),
                ("claude", ["--no-session-persistence"], ["--resume", ref]),
                ("agy", [], ["--conversation", ref])):
            self.assertEqual(expected, context.resume_args(vendor, original, ref))
        data = dict(action="send", vendor="codex", mode="desktop", reference=ref, rev="new",
                    session="a"*32, card="board", confirmed=True, includedOnly="codex", message="Hi")
        with self.assertRaisesRegex(chat.Refused, "consent"):
            self.chat.handle(data, None)
        with self.assertRaisesRegex(chat.Refused, "session"):
            self.chat.handle(dict(data, idleConfirmed=True, reference="--latest"), None)

        room = (data["session"], "codex", "board", "desktop", ref)
        self.chat.write(room, [{"reply": "This session only"}])
        state = dict(data, action="state")
        self.assertTrue(self.chat.handle(state, None)["turns"])
        self.assertFalse(self.chat.handle(dict(state, reference="f"+ref[1:]), None)["turns"])
        job = self.chat.job = chat.Turn("codex")
        self.chat.room = room
        job.session_matched = True
        job.phase,job.error = "error","session"
        self.assertFalse(self.chat.handle(state, None)["matched"])
        job.phase,job.error,job.recorded = "done","",True
        self.assertTrue(self.chat.handle(state, None)["matched"])

    def test_translation_needs_opt_in_preview_and_current_source(self):
        root = self.home / "project"
        folder = root / "docs"
        folder.mkdir(parents=True)
        paths = {name:folder/(name.upper()+".md") for name in ("todo", "pending", "history")}
        origin = paths["todo"]
        original = "# 작업\n\n- [ ] QA-1 안내문 검토\n"
        origin.write_text(original, encoding="utf8")
        target = folder / "TODO-en.md"
        workflow = self.chat.flow = flow.Workflow(root, paths, self.chat, vars(chat))
        trans = self.chat.translator = translate.Translation(workflow, vars(docs), vars(flow))
        request = dict(tag="en", name="docs/TODO-en.md", vendor="codex", model=next(iter(chat.MODELS["codex"])))
        def call(action, **extra):
            return trans.handle(dict(request, action="translate-"+action, **extra), "tab")
        with self.assertRaisesRegex(chat.Refused, "language"):
            call("preview")
        docs.save_language(root, paths, dict(tag="en", manage=True))
        self.assertEqual(original, call("preview")["text"])
        with self.assertRaisesRegex(chat.Refused, "consent"):
            call("start", key=call("preview")["key"])
        with self.assertRaises(chat.Refused):
            call("preview", name="../somefile")
        def respond(turn, prompt):
            turn.answer = "# Tasks\n\n- [ ] QA-1 Review guide\n"
        with patch.object(chat.Turn, "run", respond):
            job = call("start", key=call("preview")["key"], confirmed=True, includedOnly="codex")
            deadline = time.monotonic()+3
            while trans.running() and time.monotonic()<deadline:
                time.sleep(.01)
        job = call("state", id=job["id"])
        self.assertEqual("review", job["state"])
        self.assertTrue(job["valid"])
        self.assertFalse(target.exists())
        with self.assertRaisesRegex(chat.Refused, "structure"):
            call("apply", id=job["id"], apply=True, body=job["body"].replace("QA-1", "QA-2"))
        origin.write_text(original+"Edit", encoding="utf8")
        with self.assertRaisesRegex(chat.Refused, "stale"):
            call("apply", id=job["id"], apply=True, body=job["body"])
        origin.write_text(original, encoding="utf8")
        call("apply", id=job["id"], apply=True, body=job["body"])
        self.assertEqual(original, docs.read(origin))
        self.assertEqual("current", docs.translation_view(root, paths, "en")[0][0]["state"])


if __name__ == "__main__":
    unittest.main()
