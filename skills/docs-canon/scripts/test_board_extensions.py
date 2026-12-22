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

    def test_signal_expires_and_cannot_outlive_its_card(self):
        with self.assertRaises(ValueError):
            docs.work_signal(self.project, self.cards, "QA-7")
        docs.work_signal(self.project, self.cards, "QA-1")
        self.assertEqual("1"*64, self.running())
        self.cards[0]["group"] = "review"
        self.assertEqual("", self.running())
        docs.work_signal(self.project, self.cards, "QA-2")
        docs.work_signal(self.project, [], end="QA-1")
        self.assertEqual("2"*64, self.running())
        with patch.object(time, "time", return_value=time.time()+601):
            self.assertEqual("", self.running())
        docs.work_signal(self.project, [], end="QA-2")
        self.assertEqual("", self.running())

    def test_auto_disabled_even_after_board_stops(self):
        root = self.home
        paths = {name:root/name for name in ("todo","pending","history")}
        identity = docs.board_identity(root, paths)
        docs.board_option(identity, "no-auto", True)
        with patch("subprocess.Popen", side_effect=AssertionError("disabled")):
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
