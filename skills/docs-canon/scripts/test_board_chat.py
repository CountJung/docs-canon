"""Offline policy and lifecycle checks. No provider login or model calls."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import board_chat as chat
import claude_statusline as statusline


class PolicyTests(unittest.TestCase):
    def test_desktop_helper_signature_and_version(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(chat.subprocess, "run") as verify:
            root = Path(tmp).resolve()
            for version in ("2.1.9", "other", "2.1.10"):
                helper = root / version / "build/claude.app/Contents/MacOS/claude"
                helper.parent.mkdir(parents=True)
                helper.touch(mode=0o700)
            with patch.object(chat.os, "access", return_value=True):
                self.assertEqual(chat.mac_claude(root), str(helper))
                self.assertIn("Q6L2SF6YDW", verify.call_args.args[0][-2])
                self.assertTrue(verify.call_args.kwargs["check"])
                verify.side_effect = OSError()
                with self.assertRaisesRegex(chat.Refused, "missing"):
                    chat.mac_claude(root)
                self.assertEqual(verify.call_count, 3)

    def test_codex_included_usage_only(self):
        account = {"account": {"type": "chatgpt", "planType": "plus"}}
        rate = {"primary": {"usedPercent": 20}, "credits": {"hasCredits": False}}
        limits = {"ordinaryUsageAllowed": True, "rateLimits": rate}
        chat.codex_plan(account, limits)
        for other in ({}, {"type": "apiKey"}, {"type": "chatgpt", "planType": "free"}):
            with self.assertRaisesRegex(chat.Refused, "login"):
                chat.codex_plan({"account": other}, limits)
        for extra in ({"primary": None}, {"secondary": {"usedPercent": 99}},
                      {"credits": {}}, {"credits": {"hasCredits": True}},
                      {"rateLimitReachedType": "weekly"}, {"spendControlReached": True}):
            with self.assertRaisesRegex(chat.Refused, "quota"):
                chat.codex_plan(account, {**limits, "rateLimits": {**rate, **extra}})
        with self.assertRaisesRegex(chat.Refused, "quota"):
            chat.codex_plan(account, {"rateLimits": rate})

    def test_usage_summary_is_minimal_and_does_not_assume_durations(self):
        job = chat.Turn("codex")
        account = {"account": {"type": "chatgpt", "planType": "plus", "email": "private"}}
        rate = {"primary": {"usedPercent": 22, "windowDurationMins": 10080, "private": "private"},
                "credits": {"hasCredits": False}}
        chat.codex_plan(account, {"ordinaryUsageAllowed": True, "rateLimits": rate}, job)
        self.assertEqual(set(job.usage), {"at", "windows"})
        self.assertEqual(job.usage["windows"], [{"minutes":10080, "left":78}])
        rate["primary"] = {"usedPercent": 0}
        rate["secondary"] = {"usedPercent": 100, "windowDurationMins": 300}
        with self.assertRaisesRegex(chat.Refused, "quota"):
            chat.codex_plan(account, {"ordinaryUsageAllowed": True, "rateLimits": rate}, job)
        self.assertEqual(job.usage["windows"], [{"minutes":None, "left":100},{"minutes":300,"left":0}])
        for bad in (True, -1, 110, "5", float("nan"), None):
            rate["primary"]["usedPercent"] = bad
            with self.assertRaisesRegex(chat.Refused, "quota"):
                chat.codex_plan(account, {"ordinaryUsageAllowed": True, "rateLimits": rate})

    def test_usage_buckets_and_missing_data(self):
        def plan(buckets, job):
            chat.check_plan("agy", {"status":"SUCCESS","command":{"data":{"groups":[{"buckets":buckets}]}}},job)
        job = chat.Turn("agy", "gemini-4-neon-low")
        data = [{"id":"gemini-weekly","remaining_fraction":.06},
                {"id":"third-party","remaining_fraction":.93},
                {"id":"gemini-5h","remaining_fraction":.29}]
        plan(data, job)
        self.assertEqual(job.usage["windows"], [{"minutes":300, "left":29}, {"minutes":10080, "left":6}])
        data[0]["remaining_fraction"] = .003
        with self.assertRaisesRegex(chat.Refused, "quota"):
            plan(data, job)
        self.assertEqual(job.usage["windows"][1]["left"],.3)
        missing = chat.Turn("agy")
        with self.assertRaisesRegex(chat.Refused, "quota"):
            plan(data[:2], missing)
        self.assertIsNone(missing.usage)

    def test_claude_subscription_only(self):
        status = dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty", subscriptionType="max")
        chat.check_plan("claude", status)
        for key, value in (("apiKeySource", "env"), ("authMethod", "api"), ("loggedIn", False),
                           ("subscriptionType", "unknown"), ("apiProvider", "other")):
            with self.assertRaisesRegex(chat.Refused, "login"):
                chat.check_plan("claude", {**status, key: value})

    def test_antigravity_two_gemini_windows_no_credit_fallback(self):
        def check(values):
            buckets = [dict(id=name, remaining_fraction=n) for name, n in values.items()]
            chat.check_plan("agy", {"status": "SUCCESS", "command": {"data": {"groups": [{"buckets": buckets}]}}})
        active = {"gemini-5h": 1, "gemini-weekly": .2}
        check(active)
        for values in ({"third-party": 1}, {"gemini-5h": 1}, {**active, "gemini-weekly": .01}):
            with self.assertRaisesRegex(chat.Refused, "quota"):
                check(values)
        with self.assertRaisesRegex(chat.Refused, "login"):
            chat.check_plan("agy", {"status": "ERROR"})

    def test_prompt_stdin_only_and_no_provider_overrides(self):
        keys = ("OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
                "GOOGLE_API_KEY", "OPENAI_BASE_URL", "CODEX_HOME", "NODE_OPTIONS")
        with patch.dict(os.environ, dict.fromkeys(keys, "fake")):
            self.assertFalse(set(chat.environment()) & set(keys))
        for name in chat.VENDORS:
            args, payload = chat.request_args(name, "synthetic question")
            self.assertNotIn("synthetic question", " ".join(args))
            self.assertIn("synthetic question", payload)
            self.assertFalse({"resume", "--continue", "--conversation", "--resume", "--api-key"} & set(args))
            if name == "agy":
                config = json.loads(args[args.index("--settings") + 1])
                self.assertIs(config["useG1Credits"], False)
                self.assertIn("command(*)", config["permissions"]["deny"])
            elif name == "claude":
                self.assertEqual(args[args.index("--tools")+1], "")
                self.assertIn("--no-session-persistence", args)
            else:
                self.assertIn("--ephemeral", args)
                self.assertIn("read-only", args)
                self.assertIn('forced_login_method="chatgpt"', args)

    def test_answer_only(self):
        self.assertEqual(chat.reply_event("codex", {"type":"item.completed",
                         "item":{"type":"agent_message","text":"OK"}}), ("answer","OK"))
        self.assertEqual(chat.reply_event("claude", {"type":"stream_event",
                         "event":{"delta":{"type":"text_delta","text":"OK"}}}), ("part","OK"))
        self.assertEqual(chat.reply_event("agy", {"event":"result",
                         "result":{"status":"SUCCESS","response":"OK"}}), ("done","OK"))
        for vendor, event in (("codex", {"type":"item.started","item":{"type":"command_execution"}}),
                ("agy", {"event":"step_update","step_update":{"step_type":"tool_call"}}),
                ("claude", {"type":"system","subtype":"api_retry"}),
                ("claude", {"type":"result","is_error":True,"result":"do not show"}),
                ("codex", {"type":"turn.failed"}), ("agy", {"event":"result","result":{"status":"ERROR"}})):
            with self.assertRaisesRegex(chat.Refused, "^failed$"):
                chat.reply_event(vendor, event)

    def test_rejected_status_never_sends(self):
        with patch.object(chat, "executable", return_value="mock"), \
                patch.object(chat, "run_call", side_effect=chat.Refused("quota")) as call:
            for vendor in chat.VENDORS:
                with self.assertRaisesRegex(chat.Refused, "quota"):
                    chat.Turn(vendor).run("must not be sent")
                self.assertEqual(call.call_count, 1)
                self.assertTrue(call.call_args.kwargs.get("authorize"))
                self.assertNotIn("must not be sent", repr(call.call_args))
                call.reset_mock()


class ConversationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mock in (patch.object(chat, "PRIVATE", Path(tmp.name)),
                     patch.object(chat, "executable", side_effect=AssertionError("offline tests only"))):
            mock.start()
            self.addCleanup(mock.stop)
        self.b = chat.BoardChat("f"*64)
        self.addCleanup(self.b.shutdown)
        self.data = dict(vendor="codex", card="board", session="e"*32, message="Hello",
                         confirmed=True, includedOnly="codex", rev="new")

    def request(self, action="send", **kwargs):
        return self.b.handle(dict(self.data, action=action, **kwargs), lambda key, stamp: stamp == "fresh")

    def wait(self):
        self.b.worker.join(3)
        self.assertFalse(self.b.worker.is_alive())

    def test_explicit_checks_never_send_and_cannot_repeat(self):
        def observe(job, cwd, args, payload="", authorize=False):
            self.assertTrue(authorize)
            self.assertFalse(payload)
            self.assertEqual(args, ["app-server"])
            chat.capture_usage(job, [{"minutes": 300, "left": 75}])
        with patch.object(chat, "executable", return_value="mock"), patch.object(chat, "run_call", side_effect=observe) as call:
            self.request("state")
            self.assertFalse(call.called)
            local = dict(action="usage",session="e"*32,card="board",vendor="claude")
            self.assertIsNone(self.b.handle(local,None)["usage"])
            self.assertFalse(call.called)
            for extra in ({"vendor":"claude","message":"probe"}, {"message":"do not send"}, {"card":"a"*64}):
                with self.assertRaisesRegex(chat.Refused, "invalid"):
                    self.b.handle(dict(action="usage",session="e"*32,card="board",vendor="codex")|extra,None)
            req = dict(action="usage",session="e"*32,card="board",vendor="codex")
            result = self.b.handle(req, None)
            self.assertEqual(result["usage"]["windows"][0]["left"], 75)
            self.assertEqual(result["error"], "")
            with self.assertRaisesRegex(chat.Refused, "cooldown"):
                self.b.handle(req, None)
            self.assertEqual(call.call_count, 1)
            self.assertFalse(self.b.rooms)
            self.assertIsNone(self.b.job)

    def test_antigravity_default_model_checks_every_limit(self):
        def plan(model, **extra):
            buckets = [{"id":key,"remaining_fraction":value} for key, value in
                       {"gemini-5h":1, "gemini-weekly":.5, **extra}.items()]
            job = chat.Turn("agy", model)
            chat.check_plan("agy", {"status":"SUCCESS","command":{"data":{"groups":[{"buckets":buckets}]}}}, job)
        low = {"3p-5h":1, "3p-weekly":.01}
        plan("gemini-4-neon-low", **low)
        plan("default", **{"3p-5h":1, "3p-weekly":.5})
        with self.assertRaisesRegex(chat.Refused, "quota"):
            plan("default", **low)
        for unknown in ({}, {"3p-5h":1}):  # An unknown limit must not be treated as available.
            with self.assertRaisesRegex(chat.Refused, "quota"):
                plan("default", **unknown)

    def test_usage_check_ignores_limits_of_other_models(self):
        def query(job, cwd, args, payload=None, authorize=False):
            self.assertTrue(authorize)
            chat.check_plan("agy", {"status":"SUCCESS","command":{"data":{"groups":[{"buckets":[
                {"id":"gemini-5h","remaining_fraction":1}, {"id":"gemini-weekly","remaining_fraction":.5},
                {"id":"3p-5h","remaining_fraction":1}, {"id":"3p-weekly","remaining_fraction":0}]}]}}}, job)
        with patch.object(chat, "executable", return_value="mock"), patch.object(chat, "run_call", side_effect=query):
            result = self.b.handle(dict(action="usage",session="e"*32,card="board",vendor="agy"), None)
        self.assertEqual(result["error"], "")
        self.assertEqual([w["left"] for w in result["usage"]["windows"]], [100, 50])

    def test_model_choices_reach_only_the_correct_cli(self):
        self.assertEqual(next(iter(chat.MODELS["agy"])), "default")
        for vendor, models in chat.MODELS.items():
            self.assertEqual(self.request("state",vendor=vendor)["models"],models)
            for model in models:
                args, payload = chat.request_args(vendor, "one", model)
                if model == "default":
                    self.assertNotIn("--model",args)
                else:
                    self.assertEqual(args.count("--model"),1)
                    self.assertEqual(args[args.index("--model")+1],model)
                self.assertNotIn("--fallback-model",args)
                self.assertNotIn(model,payload)
                if vendor=="agy":
                    self.assertFalse(json.loads(args[args.index("--settings")+1])["useG1Credits"])
            for bad in ([], None, "", "sonnet --version", "--model", "gpt-6.2-sol" if vendor!="codex" else "haiku"):
                with self.assertRaisesRegex(chat.Refused,"invalid"):
                    self.request(vendor=vendor, includedOnly=vendor, creditsOff=True, model=bad)
        self.assertIsNone(self.b.job)
        def mock(job,prompt):
            job.answer=job.model
        with patch.object(chat.Turn,"run",mock):
            self.request(model="sonnet",vendor="claude",includedOnly="claude",creditsOff=True)
            self.wait()
        answer=self.request("state",vendor="claude")["turns"][0]
        self.assertEqual((answer["model"],answer["reply"]),("sonnet","sonnet"))

    def test_local_statusline_only_projects_valid_official_windows(self):
        req=dict(action="usage",session="e"*32,card="board",vendor="claude")
        def get():
            with patch.object(chat.Turn,"run",side_effect=AssertionError("offline")):
                return self.b.handle(req,None)
        path=chat.PRIVATE/statusline.FILE
        with patch.object(chat.time,"time",return_value=2000):
            raw={"session_id":"private", "rate_limits":{
                "spend_limit":{"used_percentage":22}, "five_hour":{"used_percentage":100,"resets_at":2350},
                "seven_day":{"used_percentage":0,"unknown":"private"}}}
            statusline.capture(json.dumps(raw),chat.PRIVATE)
            self.assertNotIn("private",path.read_text())
            self.assertNotIn("spend",path.read_text())
            self.assertEqual(get(),{"checkedAt":2000000, "error":"", "usage":{"at":2000000,
                "windows":[{"minutes":300,"left":0,"expiresAt":2350000},{"minutes":10080,"left":100}]}})
            for bad in (True, -1, "45", None, float("nan"), 101):
                raw["rate_limits"]["five_hour"]["used_percentage"]=bad
                raw["rate_limits"]["seven_day"]["used_percentage"]=99.6
                statusline.capture(json.dumps(raw),chat.PRIVATE)
                self.assertEqual(get()["usage"]["windows"],[{"minutes":10080,"left":.4}])
            statusline.capture("{}",chat.PRIVATE)
            self.assertEqual(get()["checkedAt"],2000000)
            for text in ("bad", "0", "[]" , '{"at":2222222}', "z"*2200):
                path.write_text(text)
                self.assertIsNone(get()["usage"])
        self.assertIsNone(self.b.job)

    def test_statusline_forwards_original_even_when_capture_fails(self):
        from io import BytesIO
        from types import SimpleNamespace
        for raw in (b"bad-input", b'{"rate_limits":{"five_hour":{"used_percentage":5}}}'):
            with patch.object(statusline.sys, "stdin", SimpleNamespace(buffer=BytesIO(raw))), \
                    patch.object(statusline.sys,"argv",["wrapper","existing"]), \
                    patch.object(statusline, "capture",side_effect=OSError), \
                    patch.object(statusline, "forward",return_value=7) as forward:
                self.assertEqual(statusline.main(),7)
                forward.assert_called_once_with(raw,"existing")

    @unittest.skipUnless(os.name=="nt","Windows statusLine command")
    def test_statusline_batch_path_and_stdin_are_separate(self):
        original=chat.PRIVATE/"Mock (user) & name.cmd"
        original.touch()
        raw=b'{"label":"%PATH% & exit 9"}'
        with patch.object(statusline.subprocess,"run") as call:
            call.return_value.returncode=7
            self.assertEqual(statusline.forward(raw,str(original)),7)
        self.assertTrue(call.call_args.args[0].endswith(f'/s /c ""{original}""'))
        self.assertEqual(call.call_args.kwargs["input"],raw)
        self.assertNotIn("%PATH%",call.call_args.args[0])

    def test_message_usage_belongs_only_to_current_session(self):
        def no_quota(job, prompt):
            chat.capture_usage(job, [{"minutes":10080, "left":0}])
            raise chat.Refused("quota")
        with patch.object(chat.Turn,"run",no_quota):
            self.request()
            self.wait()
        state=self.request("state")
        self.assertEqual(state["usage"]["windows"][0]["left"],0)
        self.assertEqual(state["error"],"quota")
        self.assertFalse(state["turns"])
        self.assertIsNone(self.request("state", session="f"*32)["usage"])
        self.assertIsNone(self.request("state", vendor="agy")["usage"])

    def test_detached_usage_status_requires_original_turn_and_skips_card_reads(self):
        def respond(job, prompt):
            chat.capture_usage(job,[quota])
            job.answer = "private"
        quota = {"minutes":300, "left":75}
        with patch.object(chat.Turn, "run", respond):
            result = self.request(card="a"*64,stamp="fresh")
            self.wait()
        req=dict(action="usage-state",session="e"*32,vendor="codex",card="board",turn=result["turn"])
        def forbidden(*args):
            self.fail("unexpected card or Git read")
        view = self.b.handle(req, forbidden)
        self.assertEqual(set(view), {"checkedAt","phase","error","usage"})
        self.assertEqual(view["usage"]["windows"], [quota])
        for key in ("turn","session","vendor"):
            with self.assertRaisesRegex(chat.Refused,"stale"):
                self.b.handle({**req, key:"agy" if key=="vendor" else "b"*32}, forbidden)

    def test_confirmed_send_preempts_manual_check_but_still_checks_plan(self):
        for provider in ("codex","agy"):
            started, release = threading.Event(), threading.Event()
            result, sent = {}, []
            def hold(job, prompt):
                if prompt is None:
                    started.set()
                    release.wait(3)
                    job.check()
                else:
                    sent.append(job.vendor)
                    chat.capture_usage(job, [{"minutes":300,"left":62}])
                    job.answer = "OK"
            with patch.object(chat.Turn,"run",hold):
                thread = threading.Thread(target=lambda: result.update(self.b.query_usage(provider)))
                thread.start()
                try:
                    self.assertTrue(started.wait(2))
                    with self.assertRaisesRegex(chat.Refused, "busy"):
                        self.b.query_usage("codex")
                    session = ("b" if provider == "codex" else "a")*32
                    with self.assertRaisesRegex(chat.Refused, "consent"):
                        self.request(confirmed=False,session=session)
                    self.assertFalse(self.b.probe.error)
                    self.request(session=session)
                    self.wait()
                    self.assertEqual(sent, ["codex"])
                    self.assertEqual(self.request("state",session=session)["usage"]["windows"][0]["left"],62)
                finally:
                    release.set()
                    thread.join(3)
            self.assertIsNone(self.b.probe)
            self.assertEqual(result["error"],"superseded")
            with self.assertRaisesRegex(chat.Refused, "cooldown"):
                self.b.query_usage(provider)

    def test_proof_bound_to_board(self):
        key = chat.link_key(self.b.project, self.b.nonce)
        self.assertTrue(self.b.authorized(key))
        self.assertFalse(self.b.authorized(chat.link_key("b"*64, self.b.nonce)))
        self.assertFalse(chat.BoardChat(self.b.project).authorized(key))
        self.assertFalse(self.b.authorized(""))

    def test_actions_fail_closed(self):
        for msg, data in (("invalid", {"vendor": "other"}), ("invalid", {"session": ""}),
                          ("sensitive", {"message":"password=placeholder"}),
                          ("invalid", {"message":"x"*3201}), ("stale", {"rev":"stale"}),
                          ("consent", {"confirmed":False}), ("consent", {"includedOnly":"agy"}),
                          ("consent", {"vendor":"claude", "includedOnly":"claude"})):
            with self.assertRaisesRegex(chat.Refused, msg):
                self.request(**data)
        for action in ("send", "new", "state"):
            with self.assertRaisesRegex(chat.Refused, "stale"):
                self.request(action, card="a"*64)
        self.assertIsNone(self.b.worker)

    def pair(self, **changes):
        return dict(dict(vendor="agy",model="gemini-4-neon-low",role="UX review",
                         confirmed=True,includedOnly="agy"),**changes)

    def relay(self, **changes):
        steps = [dict(vendor=v, model=m, role=r) for v,m,r in (
            ("codex","default",""), ("claude","haiku","Hello"),
            ("agy","gemini-4-neon-low","Greet"), ("codex","gpt-6.2-sol","Finish"))]
        spec = dict(steps=steps, seedOnly=True, creditsOff=True, approved=[s["vendor"] for s in steps])
        return self.request("relay", **dict(spec, **changes))

    def test_cumulative_relay_one_submission(self):
        calls = []
        def respond(job, prompt):
            calls.append((job.vendor, job.role, json.loads(prompt.splitlines()[-1])))
            job.answer = ["안녕", "Welcome", "Hi", "Hello"][len(calls)-1]
            if job.vendor == "claude":
                job.reported = "claude-haiku-4-5"
        with patch.object(chat.Turn, "run", respond):
            self.relay()
            self.wait()
        state = self.request("state")
        result = state["turns"][0]
        self.assertEqual([v for v,_,_ in calls], ["codex","claude","agy","codex"])
        self.assertEqual([r for _,r,_ in calls], ["","Hello","Greet","Finish"])
        self.assertEqual(calls[1][2]["user"], "안녕")
        self.assertTrue(all(not payload["previous"] for _,_,payload in calls))
        self.assertEqual(calls[2][2]["user"], "claude-haiku-4-5 · Welcome")
        self.assertEqual(calls[3][2]["user"], result["reply"].rsplit("\n",1)[0])
        self.assertIn("gemini-4-neon-low", calls[3][2]["user"])
        self.assertTrue(result["reply"].endswith("[gpt-6.2-sol, requested] · Hello"))
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["relay"]),4)
        self.assertEqual((state["position"], state["phase"]), (4,"done"))
        self.assertFalse(self.request("state", session="d"*32)["turns"])
        with self.assertRaisesRegex(chat.Refused, "stale"):
            self.relay()

    def test_relay_checks_all_consent_and_steps_before_calling(self):
        step = dict(vendor="codex", model="default", role="")
        with patch.object(chat.Turn, "run") as run:
            for bad in (dict(steps=[]), dict(steps=[step]*9), dict(creditsOff=False),
                        dict(approved=["codex","agy"]), dict(partner=self.pair()),
                        dict(steps=[step,dict(step, model="bad")]), dict(steps=[step,dict(step, role="token=abc")]),
                        dict(confirmed=False),dict(seedOnly="false"),dict(role="changed")):
                with self.assertRaises(chat.Refused):
                    self.relay(**bad)
            with self.assertRaises(chat.Refused):
                self.request(steps=[step,step])
            run.assert_not_called()

    def test_relay_preserves_first_and_stops_on_sensitive_reply(self):
        calls = []
        def respond(job, prompt):
            calls.append(json.loads(prompt.splitlines()[-1])["user"])
            job.answer = "Greeting" if len(calls)==1 else "token=private"
        with patch.object(chat.Turn, "run", respond):
            self.relay(seedOnly=False)
            self.wait()
        state = self.request("state")
        self.assertEqual(state["error"], "sensitive")
        self.assertEqual(state["position"],2)
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[1], state["turns"][0]["reply"])
        self.assertNotIn("token=private", str(state))
        self.assertFalse(state["turns"][0]["complete"])
        with self.assertRaisesRegex(chat.Refused, "cooldown"):
            self.relay(rev=state["rev"])

    def test_relay_limit_stops_before_next_provider(self):
        calls = []
        def respond(job, prompt):
            calls.append(job.vendor)
            job.answer = "x"*9000
        with patch.object(chat.Turn, "run", respond):
            self.relay(seedOnly=False)
            self.wait()
        self.assertEqual(self.request("state")["error"],"overflow")
        self.assertEqual(calls,["codex","claude"])

    def test_relay_cancel_ignores_late_reply(self):
        started, release = threading.Event(), threading.Event()
        calls = []
        def respond(job,prompt):
            calls.append(job.vendor)
            job.answer = "hello"
            if job.vendor=="claude":
                started.set()
                release.wait(2)
        with patch.object(chat.Turn,"run",respond):
            first = self.relay()
            try:
                self.assertTrue(started.wait(1))
                with self.assertRaisesRegex(chat.Refused,"busy"):
                    self.relay()
                self.request("cancel", turn=first["turn"])
            finally:
                release.set()
                self.wait()
        self.assertEqual(calls,["codex","claude"])
        self.assertEqual(self.request("state")["error"],"cancelled")
        partial = self.request("state")["turns"][0]
        self.assertEqual(len(partial["relay"]),1)
        self.assertEqual(partial["relay"][0]["reply"],"hello")
        self.assertEqual(partial["reply"],"")

    def test_model_ids_come_only_from_structured_fields(self):
        for vendor, event, value in (
            ("claude", {"type":"assistant","message":{"model":"claude-haiku-4-5"}}, "claude-haiku-4-5"),
            ("agy", {"event":"result","result":{"model_id":"gemini-4-neon-low"}}, "gemini-4-neon-low"),
            ("agy", {"event":"result","result":{"model_id":"claude-sonnet-5-5-low"}}, "claude-sonnet-5-5-low"),
            ("codex", {"type":"turn.completed","model":"gpt-6.2-sol"}, "gpt-6.2-sol"),
            ("codex", {"type":"item.completed","item":{"text":"gpt-6.2-sol"}}, ""),
            ("codex", {"type":"item.completed","item":{"type":"reasoning","model":"gpt-wrong"}}, ""),
            ("agy", {"event":"step_update","step_update":{"step_type":"user_input","model":"gemini-4"}}, ""),
            ("agy", {"event":"step_update","step_update":{"step_type":"agent_response","modelId":"gemini-4"}}, "gemini-4"),
            ("agy", {"event":"result","result":{"model":"gemini-x token=unsafe"}}, ""),
            ("claude", {"type":"system","model":"claude-test"}, "")):
            self.assertEqual(chat.response_model(vendor,event),value)

    def test_automatic_single_roundtrip(self):
        calls = []
        def respond(job,prompt):
            calls.append((job.vendor,job.role,json.loads(prompt.splitlines()[-1])))
            job.answer = ["Proposal","Add a label","Revised answer"][len(calls)-1]
        with patch.object(chat.Turn,"run",respond):
            self.request(role="Developer",partner=self.pair())
            self.wait()
        state = self.request("state")
        self.assertEqual(state["stage"],"complete")
        self.assertEqual([p[0] for p in calls],["codex","agy","codex"])
        self.assertEqual(calls[1][1],"UX review")
        self.assertEqual(calls[1][2]["deliverable"],"Proposal")
        self.assertNotIn("previous",calls[1][2])
        self.assertEqual(calls[2][2]["feedback"],"Add a label")
        self.assertEqual([s["reply"] for s in state["turns"][0]["exchange"]],["Add a label","Revised answer"])
        self.assertEqual(self.request("state",vendor="agy")["turns"],[])

    def test_no_implicit_transfer(self):
        with patch.object(chat.Turn,"run") as run:
            for bad in [None,self.pair(confirmed=False),self.pair(model="bad"),self.pair(vendor="codex"),
                        self.pair(includedOnly="claude",vendor="claude",model="default"),self.pair(role="")]:
                with self.assertRaises(chat.Refused):
                    self.request(partner=bad)
            run.assert_not_called()

    def test_sensitive_reply_stops_transfer(self):
        calls = []
        def respond(job,prompt):
            calls.append(job.vendor)
            job.answer = "password=example"
        with patch.object(chat.Turn,"run",respond):
            self.request(partner=self.pair())
            self.wait()
        self.assertEqual(calls,["codex"])
        self.assertEqual(self.request("state")["error"],"sensitive")

    def test_sensitive_feedback_never_returned(self):
        calls = []
        def respond(job,prompt):
            calls.append(job.vendor)
            job.answer = 'Sample' if job.vendor=="codex" else '{"password":"mock"}'
        with patch.object(chat.Turn,"run",respond):
            with self.assertRaisesRegex(chat.Refused,"sensitive"):
                self.request(message="DB_PASSWORD=example",partner=self.pair())
            self.request(partner=self.pair())
            self.wait()
        state=self.request("state")
        self.assertEqual(calls,["codex","agy"])
        self.assertEqual(state["activeVendor"],"agy")
        self.assertEqual(state["checks"]["agy"]["error"],"sensitive")
        self.assertEqual(state["checks"]["codex"]["error"],"")
        self.assertNotIn("exchange",state["turns"][0])

    def test_cancel_review_keeps_only_completed_step(self):
        started, release = threading.Event(), threading.Event()
        calls = []
        def respond(job,prompt):
            calls.append(job.vendor)
            job.answer="Initial"
            if job.vendor=="agy":
                started.set()
                release.wait(3)
                job.check()
        with patch.object(chat.Turn,"run",respond):
            state=self.request(partner=self.pair())
            self.assertTrue(started.wait(2))
            self.request("cancel",turn=state["turn"])
            release.set()
            self.wait()
        state=self.request("state")
        self.assertEqual(calls,["codex","agy"])
        self.assertEqual(state["error"],"cancelled")
        self.assertNotIn("exchange",state["turns"][0])

    def test_role_is_explicit_and_reply_is_verbatim(self):
        prompts = []
        reply = "  quoted code\n    return value\n"
        def respond(job, prompt):
            prompts.append(json.loads(prompt.splitlines()[-1]))
            job.answer = reply
        with patch.object(chat.Turn, "run", respond):
            for vendor, role in (("claude","설계 검토자"), ("codex","보안 검토자"), ("agy","Technical editor")):
                self.request(vendor=vendor, includedOnly=vendor, creditsOff=True, role=role, message=reply)
                self.wait()
                state = self.request("state",vendor=vendor)
                self.assertEqual(state["role"],role)
                self.assertEqual(state["turns"][0]["reply"],reply)
                self.assertEqual(state["turns"][0]["role"],role)
                self.assertEqual(prompts[-1],{"previous":[],"role":role,"user":reply})
                self.assertNotIn(role,chat.request_args(vendor, "text")[0])
            self.assertEqual(len(prompts),3)

    def test_invalid_or_sensitive_roles_never_spawn(self):
        for role in ("  ", True, None, [], "a\nb", "\x00", "x"*61, "password=placeholder"):
            with self.assertRaisesRegex(chat.Refused,"sensitive" if role=="password=placeholder" else "invalid"):
                self.request(role=role)
        self.assertIsNone(self.b.worker)

    def test_local_history_never_implicitly_sent(self):
        prompts = []
        def respond(job, payload):
            prompts.append(json.loads(payload.splitlines()[-1]))
            job.answer = "Reply"
        with patch.object(chat.Turn, "run", respond):
            rev = "new"
            for index in range(13):
                self.request(message=str(index), rev=rev, context=True)
                self.wait()
                state = self.request("state")
                rev = state["rev"]
        self.assertEqual(len(state["turns"]), 12)
        self.assertEqual(prompts[-1], dict(user="12",previous=[]))
        with self.assertRaisesRegex(chat.Refused, "stale"):
            self.request()
        for route in ({"session":"a"*32}, {"card":"c"*64,"stamp":"fresh"}, {"vendor":"agy"}):
            self.assertFalse(self.request("state", **route)["turns"])
        self.assertFalse(chat.BoardChat(self.b.project).rooms)
        self.assertFalse(self.request("new", rev=rev)["turns"])
        self.assertFalse(self.request("state")["turns"])

    def test_no_duplicate_abort_by_id(self):
        pause = threading.Event()
        def waiting(job, _):
            pause.wait(2)
            job.answer = "late response"
        with patch.object(chat.Turn, "run", waiting):
            started = self.request()
            try:
                with self.assertRaisesRegex(chat.Refused, "busy"):
                    self.request()
                with self.assertRaisesRegex(chat.Refused, "stale"):
                    self.request("cancel", turn="bad")
                other = self.request("state", vendor="agy")
                self.assertEqual(other["turn"], started["turn"])
                self.assertFalse(other["question"])
                self.assertFalse(self.request("state", session="b"*32)["turn"])
                with self.assertRaisesRegex(chat.Refused, "stale"):
                    self.request("cancel", session="b"*32, turn=started["turn"])
                result = self.request("cancel", vendor="agy", card="a"*64, turn=other["turn"])
                self.assertEqual(result, {"cancelled": True})
            finally:
                pause.set()
            self.wait()
        result = self.request("state")
        self.assertEqual(result["error"], "cancelled")
        self.assertFalse(result["turns"])

    def test_no_error_text_or_automatic_retry(self):
        with patch.object(chat.Turn, "run", side_effect=RuntimeError("private value")) as call:
            self.request()
            self.wait()
            self.assertEqual(self.request("state")["error"], "failed")
            with self.assertRaisesRegex(chat.Refused, "cooldown"):
                self.request()
            self.assertEqual(call.call_count, 1)


if __name__ == "__main__":
    unittest.main()
