"""가짜 값만 쓰는 시험. 저장소에는 secret-relay/TEST-... 항목만 만들고 지운다. Windows 와 macOS 용.

  python test_secret_relay.py           이 운영체제에서 되는 시험을 모두 돌린다.
  python test_secret_relay.py Python    한 묶음만 시험한다(Python, MacLogic, PowerShell, Both).

macOS 에서는 입력 창과 PowerShell 시험을 건너뛴다. 창은 사람이 직접 눌러 확인한다.
"""
import base64
import contextlib
import ctypes
import hashlib
import importlib.util
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from ctypes import wintypes as w
from pathlib import Path

WINDOWS = os.name == "nt"
if not WINDOWS and sys.platform != "darwin":
    sys.exit("Windows 와 macOS 전용 시험이다.")

HERE = Path(__file__).resolve().parent
PS = [os.path.expandvars(r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"),
      "-NoProfile", "-STA", "-ExecutionPolicy", "RemoteSigned", "-File"]
APP = r'''
import hashlib, json, os, pathlib, sys
here, mode = pathlib.Path(__file__).parent, sys.argv[1]
if mode == "match":
    want = json.loads((here / "expected.json").read_text())
    ok = all(hashlib.sha256(os.environ.get(k, "").encode()).hexdigest() == v for k, v in want.items())
    ok = ok and not any(k in os.environ for k in ("DB_USER", "DB_PASSWORD", "API_TOKEN") if k not in want)
    print("MATCH" if ok else "MISMATCH"); sys.exit(not ok)
if mode == "file":  # .env 를 직접 읽는 앱. 도구가 파일을 열어 두면 이름을 바꾸지 못한다.
    env = here.parent / "project/.env"
    env.rename(env.with_name("moved")); env.with_name("moved").rename(env)
    (here / "file-was-read").touch()
    sys.exit(b"FAKE-" not in env.read_bytes().split(b"DB_PASSWORD=")[1].splitlines()[0])
if mode == "edit": (here.parent / "project/.env").write_text("EDITED=1"); sys.exit(1)
if mode == "leak": print(os.environ["DB_PASSWORD"]); sys.exit(1)
if mode == "code": sys.exit(int(sys.argv[2]))
if mode == "args": print(json.dumps(sys.argv[2:]))
'''
ODD_ARGS = ["a b", 'q"x', "tail\\", "sp tail\\", 'b\\"c', "", "한글"]
if WINDOWS:
    user32 = ctypes.WinDLL("user32")
    for f in ("SendMessageW", "PostMessageW"):
        getattr(user32, f).argtypes = [w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p]
    user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]


def children(parent):
    out, proc = [], ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def add(h, _):
        c, t = ctypes.create_unicode_buffer(99), ctypes.create_unicode_buffer(99)
        user32.GetClassNameW(w.HWND(h), c, 99)
        user32.GetWindowTextW(w.HWND(h), t, 99)
        out.append((h, c.value.upper(), t.value))
        return True
    user32.EnumChildWindows(w.HWND(parent), proc(add), 0)
    return out


class Base:
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="secret-relay-test-"))
        self.tool, self.project = self.root / "tool", self.root / "project"
        self.tool.mkdir(), self.project.mkdir(), (self.root / "appdata").mkdir()
        for f in ("secret_relay.py", "secret_relay.ps1", "relay.cmd"):
            shutil.copy(HERE / f, self.tool)
        (self.tool / "app.py").write_text(APP, "utf-8")
        self.user, self.secret, self.token = (f"FAKE-{secrets.token_hex(8)}{x}" for x in ("@사용자", " =\\+$'비번", ""))
        self.env_file, self.log = self.project / ".env", []
        app = lambda *a, items=(): {"file": sys.executable, "args": ["-I", "app.py", *a], "items": list(items)}
        self.config = {
            "service": f"TEST-{secrets.token_hex(4)}", "title": "시험", "inputTimeoutSeconds": 30,
            "items": {"db": {"user": "DB_USER", "secret": "DB_PASSWORD", "source": "../project/.env", "check": "check"},
                      "api": {"secret": "API_TOKEN", "source": "../project/.env"}},
            "apps": {"check": app("match", items=["db"]), "leak": app("leak", items=["db"]), "file": app("file", items=["db"]), "edit": app("edit", items=["db"]), "code": app("code", "7"),
                     "crash": app("code", "-1073741819"), "args": app("args", *ODD_ARGS), "both": app("match", items=["db", "api"]),
                     "rogue": app("match", items=["other"]), "gone": {"file": "none.exe", "items": []}}}
        self.save_config()
        self.expect(DB_USER=self.user, DB_PASSWORD=self.secret)
        self.env = {k: v for k, v in os.environ.items() if k != "SSH_CONNECTION" and not k.startswith("OneDrive")}
        self.env["APPDATA"] = str(self.root / "appdata")

    def tearDown(self):
        for item in ("db", "api"):
            self.run_tool("remove", item)
        for f in self.root.rglob("*"):  # Git 객체는 읽기 전용이라 그대로는 지워지지 않는다.
            os.chmod(f, 0o777)
        shutil.rmtree(self.root)
        for value in (self.user, self.secret, self.token):
            self.assertFalse(any(value in line for line in self.log), "출력에 값이 있음")
        self.assertFalse({"DB_USER", "DB_PASSWORD", "API_TOKEN"} & set(os.environ), "부모에 환경변수가 남음")

    def save_config(self):
        (self.tool / "relay.config.json").write_text(json.dumps(self.config, ensure_ascii=False), "utf-8")

    def expect(self, **values):
        (self.tool / "expected.json").write_text(json.dumps({k: hashlib.sha256(v.encode()).hexdigest() for k, v in values.items()}))

    def write_env(self, extra="", eol="\r\n"):
        lines = ["# 설명", "OTHER=keep me", f"DB_USER={self.user}", f"export DB_PASSWORD='{self.secret}'" if "'" not in self.secret
                 else f"export DB_PASSWORD={self.secret}", f"API_TOKEN={self.token}", *([extra] if extra else []), "LAST=끝"]
        self.env_file.write_bytes(eol.join(lines).encode("utf-8"))
        return self.env_file.read_bytes()

    def command(self, *args):
        if self.engine == "ps":
            return [*PS, str(self.tool / "secret_relay.ps1"), *args]
        return [sys.executable, "-I", "-B", "-X", "utf8", str(self.tool / "secret_relay.py"), *args]

    def run_tool(self, *args, env=None, command=None):
        r = subprocess.run(command or self.command(*args), capture_output=True, stdin=subprocess.DEVNULL, env=env or self.env, timeout=60)
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.log.append(out)
        return r.returncode, out.split("\n")[0].strip() if out.count("\n") < 2 else [x.strip() for x in out.strip().split("\n")]

    def assertPassed(self, result):
        self.assertEqual(result[0], 0, result[1])

    def load(self):
        spec = importlib.util.spec_from_file_location("relay_under_test", self.tool / "secret_relay.py")
        relay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(relay)
        return relay

    def window(self, command, button, *texts):
        p = subprocess.Popen(self.command(command, "db" if len(texts) != 1 else "api"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=self.env)
        try:
            hwnd, end = None, time.time() + 25
            while not hwnd and time.time() < end:
                time.sleep(0.05)
                h, pid = None, w.DWORD()
                while h := user32.FindWindowExW(None, w.HWND(h), None, "비밀값 등록 (시험)"):
                    user32.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(pid))
                    if pid.value == p.pid and user32.IsWindowVisible(w.HWND(h)):
                        hwnd = h
            self.assertTrue(hwnd, "입력 창이 뜨지 않음")
            time.sleep(0.2)
            parts = children(hwnd)
            edits = sorted((h for h, c, _ in parts if "EDIT" in c), key=lambda h: self.top(h))
            if texts:
                self.assertEqual(len(edits), len(texts))
            self.assertTrue(user32.GetWindowLongW(edits[-1], -16) & 0x20 or user32.SendMessageW(edits[-1], 0x00D2, 0, None), "비밀값이 가려지지 않음")
            for h, t in zip(edits, texts):
                b = ctypes.create_unicode_buffer(t)
                user32.SendMessageW(h, 0x000C, 0, ctypes.cast(b, ctypes.c_void_p))
            if button:
                user32.PostMessageW(next(h for h, _, t in parts if t == button), 0x00F5, 0, None)
            out = p.communicate(timeout=40)[0].decode("utf-8", "replace")
        finally:
            p.kill()
        self.log.append(out)
        return p.returncode, [x.strip() for x in out.strip().split("\n")]

    @staticmethod
    def top(h):
        r = w.RECT()
        user32.GetWindowRect(w.HWND(h), ctypes.byref(r))
        return r.top


class Common(Base):
    @unittest.skipUnless(WINDOWS, "입력 창은 사람이 확인한다")
    def test_window(self):
        self.assertEqual(self.window("register", "취소"), (125, ["REJECTED CANCELLED"]))
        self.assertEqual(self.run_tool("status", "db"), (0, "NOT_REGISTERED db"))
        self.assertEqual(self.window("register", "저장", self.user, self.secret), (0, ["REGISTERED db", "CHECK PASSED"]))
        self.assertEqual(self.run_tool("register", "db"), (125, "REJECTED ALREADY_REGISTERED"))
        self.assertEqual(self.window("replace", "저장", self.user, "wrong"), (1, ["REGISTERED db", "CHECK FAILED"]))
        long = "FAKE-" + "t" * 1700
        self.token = long
        self.expect(DB_USER=self.user, DB_PASSWORD="wrong", API_TOKEN=long)
        self.assertEqual(self.window("register", "저장", long), (0, ["REGISTERED api"]))
        self.assertEqual(self.run_tool("run", "both"), (0, "MATCH"))

    @unittest.skipUnless(WINDOWS, "입력 창은 사람이 확인한다")
    def test_window_timeout(self):
        self.config["inputTimeoutSeconds"] = 1
        self.save_config()
        self.assertEqual(self.window("register", None), (125, ["REJECTED INPUT_TIMEOUT"]))

    def test_terminal(self):
        env = {**self.env, "SSH_CONNECTION": "test"}
        code, screen = self.console(env, f"{self.user}\r{self.secret}\r")
        self.assertEqual(code, 0, screen)
        self.assertIn("REGISTERED db", screen)
        self.assertEqual(self.run_tool("run", "check"), (0, "MATCH"))
        self.run_tool("remove", "db")
        code, screen = self.console(env, "\r\r")
        self.assertEqual((code, "REJECTED VALUE_EMPTY" in screen), (125, True), screen)

    def console(self, env, keys):
        if not WINDOWS:
            out = drive_pty(self.command("register", "db"), env, keys)
            self.log.append(out[1])
            return out
        spec = json.dumps({"command": self.command("register", "db"), "keys": keys, "env": env})
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", __file__, "--console"], input=spec.encode("utf-8"), capture_output=True, timeout=60)
        out = json.loads(r.stdout) if r.stdout else [None, r.stderr.decode("utf-8", "replace")]
        self.log.append(out[1])
        return out

    def test_no_screen_no_terminal(self):
        env = {**self.env, "SSH_CONNECTION": "test"}
        self.assertEqual(self.run_tool("register", "db", env=env), (125, "REJECTED NO_INPUT_METHOD"))
        self.assertEqual(self.run_tool("register", "db", env={**env, "DB_PASSWORD": self.secret}), (125, "REJECTED NO_INPUT_METHOD"))
        self.assertEqual(self.run_tool("run", "check", env=env), (125, "REJECTED NOT_REGISTERED db"))
        given = {**env, "DB_USER": self.user, "DB_PASSWORD": self.secret}
        self.assertEqual(self.run_tool("run", "check", env=given), (0, "MATCH"))
        self.assertEqual(self.run_tool("status", "db"), (0, "NOT_REGISTERED db"))
        self.assertEqual(self.run_tool("register", "db", env=given), (0, ["REGISTERED db", "CHECK PASSED"]))
        self.assertEqual(self.run_tool("run", "check"), (0, "MATCH"))

    def test_store_unavailable_without_screen(self):
        self.break_store()
        env = {**self.env, "SSH_CONNECTION": "test"}
        given = {"DB_USER": self.user, "DB_PASSWORD": self.secret}
        self.assertEqual(self.run_tool("run", "check", env={**env, **given}), (0, ["MATCH", "NOTE STORE_UNAVAILABLE USING_ENVIRONMENT db"]))
        code, out = self.run_tool("run", "check", env=env)
        self.assertEqual((code, out.split()[0]), (125, "FAILED"))
        if self.engine == "py":  # macOS 키체인이 막히면 도구의 거절로 올라온다.
            relay = self.tool / "secret_relay.py"
            relay.write_bytes(relay.read_bytes().replace(b"raise PermissionError(5, 'x')", b"raise Reject('STORE_UNAVAILABLE')"))
            self.assertEqual(self.run_tool("run", "check", env={**env, **given}), (0, ["MATCH", "NOTE STORE_UNAVAILABLE USING_ENVIRONMENT db"]))
            self.assertEqual(self.run_tool("run", "check", env=env), (125, "REJECTED STORE_UNAVAILABLE"))
        self.assertEqual(self.run_tool("register", "db", env={**env, **given})[0], 125)
        if WINDOWS:  # 화면이 있으면 환경의 값으로 넘어가지 않는다.
            self.assertEqual(self.run_tool("run", "check", env={**self.env, **given})[0], 125)

    def break_store(self):
        """도구 사본의 저장소 읽기가 항상 실패하게 바꾼다."""
        name, old, new = ("secret_relay.ps1", "        IntPtr p;\n", "        if (DateTime.Now.Year > 0) throw new Win32Exception(5);\n        IntPtr p;\n") \
            if self.engine == "ps" else ("secret_relay.py", "    def read(self, service, item):\n", "    def read(self, service, item):\n        raise PermissionError(5, 'x')\n")
        text = (self.tool / name).read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertIn(old, text)
        (self.tool / name).write_bytes(text.replace(old, new).encode("utf-8"))

    def test_import(self):
        for eol in ("\r\n", "\n"):
            before = self.write_env(eol=eol)
            code, out = self.run_tool("import", "db")
            self.assertEqual((code, out[:3]), (0, ["REGISTERED db", "CHECK PASSED", "SOURCE_CLEARED"]))
            self.assertEqual(out[-1], "NOTE ROTATE_RECOMMENDED")
            want = before.replace(self.user.encode(), b"").replace(self.secret.encode(), b"")
            self.assertEqual(self.env_file.read_bytes(), want)
        self.assertPassed(self.run_tool("import", "api"))
        self.assertEqual(self.run_tool("run", "check"), (0, "MATCH"))  # 등록된 api 는 check 에 들어가지 않는다.
        self.expect(DB_USER=self.user, DB_PASSWORD=self.secret, API_TOKEN=self.token)
        self.assertEqual(self.run_tool("run", "both"), (0, "MATCH"))
        self.assertEqual(self.run_tool("import", "db"), (125, "REJECTED VALUE_EMPTY"))

    def test_import_keeps_source_when_unsure(self):
        before = self.write_env()
        self.expect(DB_USER="other")
        self.assertEqual(self.run_tool("import", "db"), (1, ["REGISTERED db", "CHECK FAILED", "NOTE SOURCE_UNCHANGED"]))
        self.assertEqual(self.env_file.read_bytes(), before)
        self.env_file.write_bytes(before.replace(self.secret.encode(), b"different"))
        self.assertEqual(self.run_tool("import", "db"), (125, "REJECTED STORED_VALUE_DIFFERS"))
        self.run_tool("remove", "db")
        for line, code in ((f"DB_PASSWORD=x", "ITEM_NOT_UNIQUE"),):
            now = self.write_env(line)
            self.assertEqual(self.run_tool("import", "db"), (125, f"REJECTED {code}"))
            self.assertEqual(self.env_file.read_bytes(), now)
        for value, code in ((b'"a\\nb"', "VALUE_AMBIGUOUS"), (b"abc # note", "VALUE_AMBIGUOUS"), (b'"open', "VALUE_AMBIGUOUS"), (b"${BASE}", "VALUE_AMBIGUOUS"), (b"`abc`", "VALUE_AMBIGUOUS"),
                            (b"\xff\xfe", "SOURCE_NOT_UTF8"), (b"x" * 2600, "VALUE_TOO_LONG")):
            now = b"DB_USER=u\nDB_PASSWORD=" + value + b"\n"
            self.env_file.write_bytes(now)
            self.assertEqual(self.run_tool("import", "db"), (125, f"REJECTED {code}"))
            self.assertEqual(self.env_file.read_bytes(), now)
        before = self.write_env()
        os.chmod(self.env_file, 0o444)
        self.assertEqual(self.run_tool("import", "db")[0], 125)
        os.chmod(self.env_file, 0o666)
        self.assertEqual(self.env_file.read_bytes(), before)
        self.assertEqual(self.run_tool("status", "db"), (0, "NOT_REGISTERED db"))
        self.env_file.unlink()
        self.assertEqual(self.run_tool("import", "db"), (125, "REJECTED SOURCE_MISSING"))

    def test_app_that_needs_the_file_restores_it(self):
        self.config["items"]["db"]["check"] = "file"
        self.save_config()
        before = self.write_env()
        self.assertEqual(self.run_tool("import", "db"), (1, ["REGISTERED db", "CHECK FAILED", "NOTE SOURCE_UNCHANGED"]))
        self.assertTrue((self.tool / "file-was-read").exists())
        self.assertEqual(self.env_file.read_bytes(), before)

    def test_source_edited_during_check_is_reported(self):
        self.config["items"]["db"]["check"] = "edit"
        self.save_config()
        self.write_env()
        self.assertEqual(self.run_tool("import", "db"), (1, ["REGISTERED db", "CHECK FAILED", "NOTE SOURCE_LEFT_CLEARED"]))
        self.assertEqual(self.env_file.read_bytes(), b"EDITED=1")
        self.assertEqual(self.run_tool("status", "db"), (0, "REGISTERED db"))

    def test_rest_of_file_still_has_secret(self):
        self.write_env(f"# old {self.secret}")
        self.assertIn("TRACE SOURCE_OTHER_LINE", self.run_tool("import", "db")[1])

    def test_rejections_and_run(self):
        for args, code in ((("register", "nope"), "ITEM_NOT_APPROVED"), (("run", "nope"), "APP_NOT_APPROVED"), (("run", "rogue"), "ITEM_NOT_APPROVED"),
                           (("run", "gone"), "APP_MISSING"), (("run", "check"), "NOT_REGISTERED db"), (("run",), "USAGE"), (("show", "db"), "USAGE")):
            self.assertEqual(self.run_tool(*args), (125, f"REJECTED {code}"))
        self.assertEqual(self.run_tool("run", "code")[0], 7)
        if WINDOWS:
            self.assertEqual(self.run_tool("run", "crash")[0], 0xC0000005)
        self.assertEqual(json.loads(self.run_tool("run", "args")[1]), ODD_ARGS)
        self.config["service"] = "bad name"
        self.save_config()
        self.assertEqual(self.run_tool("status", "db"), (125, "REJECTED CONFIG_INVALID"))
        self.config["service"] = "TEST-unused"

    def test_store_hides_user_and_leaves_no_files(self):
        self.write_env()
        self.run_tool("import", "db")
        if WINDOWS:
            listing = subprocess.run(["cmdkey", "/list"], capture_output=True).stdout.decode("mbcs", "replace")
        else:
            listing = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", f"secret-relay/{self.config['service']}"],
                                     capture_output=True).stdout.decode("utf-8", "replace")
        self.assertIn(self.config["service"], listing)
        self.assertNotIn(self.user, listing)
        data = b"".join(f.read_bytes() for f in self.root.rglob("*") if f.is_file())
        for v in (self.user, self.secret):
            for form in (v.encode(), v.encode("utf-16-le"), base64.b64encode(v.encode())):
                self.assertNotIn(form, data)
        self.assertIn(self.token.encode(), data)  # 옮기지 않은 값은 찾아지므로 검색이 동작한다.


class Python(Common, unittest.TestCase):
    engine = "py"

    def test_traces(self):
        git = lambda *a: subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                         "-c", "core.autocrlf=false", *a], check=True, capture_output=True)
        git("init", "-q")
        for n in range(3):
            self.write_env(f"N={n}")
            git("add", ".env")
            git("commit", "-qm", str(n))
        # 곁가지에만 있던 커밋: 주석에 값을 넣었다가 지운 뒤 병합한다. 결과는 본줄기와 같다.
        git("checkout", "-qb", "side")
        kept = self.env_file.read_bytes()
        self.env_file.write_bytes(b"DB_PASSWORD=other\n# old " + self.secret.encode())
        git("commit", "-qam", "side secret")
        self.env_file.write_bytes(kept)
        git("commit", "-qam", "side clean")
        git("checkout", "-q", "-")
        git("commit", "-q", "--allow-empty", "-m", "main")
        git("merge", "-q", "--no-ff", "-m", "merge", "side")
        git("branch", "-qd", "side")
        shutil.rmtree(self.project / ".git/logs")
        for folder, resource in (("a", self.env_file), ("b", self.project / "unrelated")):
            d = self.root / "appdata/Code/User/History" / folder
            d.mkdir(parents=True)
            (d / "entries.json").write_text(json.dumps({"resource": resource.as_uri().replace(":/", "%3A/").replace("file%3A", "file:")}))
            shutil.copy(self.env_file, d / "x1.env")
        self.env["OneDrive"] = str(self.root)
        code, out = self.run_tool("import", "db")
        # macOS 는 VS Code 기록 자리를 바꾸려면 HOME 을 바꿔야 하는데 그러면 키체인을 찾지 못해 보지 않는다.
        want = ["TRACE GIT_HISTORY 5", "TRACE GIT_STAGED", "TRACE SYNC_FOLDER"] + ["TRACE VSCODE_HISTORY 1"] * WINDOWS
        self.assertEqual((code, out[:len(want)]), (0, want))
        self.assertTrue((self.root / "appdata/Code/User/History/a/x1.env").exists())
        self.assertEqual(self.run_tool("traces", "db"), (0, want))
        del self.env["OneDrive"]
        self.config["items"]["db"]["source"] = "../other/.env"
        self.save_config()
        (self.root / "other").mkdir()
        (self.root / "other/.env").write_text("x")
        self.assertEqual(self.run_tool("traces", "db"), (0, "NO_TRACE_FOUND"))
        (self.root / "other/.git").mkdir()  # 읽을 수 없는 저장소는 깨끗하다고 하지 않는다.
        self.assertEqual(self.run_tool("traces", "db"), (0, "NOTE GIT_NOT_CHECKED"))

    def test_store_readback_mismatch_keeps_source(self):
        before = self.write_env()
        relay = self.load()
        shim = relay.Windows if WINDOWS else relay.Mac
        real, calls = shim.read, []
        shim.read = lambda s, *a: calls.append(1) or (None if len(calls) == 1 else (real(s, *a) or "") + "x")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(relay.Reject, "STORE_CHECK_FAILED"):
            relay.main(["import", "db"])
        self.assertEqual(self.env_file.read_bytes(), before)


class MacLogic(Base, unittest.TestCase):
    """Mac 심이 security 와 osascript 의 결과를 해석하는 부분. 명령을 흉내 내므로 Windows 에서도 돈다."""
    engine = "py"

    def answer(self, relay, code, out=b"", err=b"", then=None):
        results = [(code, out, err)] + ([then] if then else [])
        relay.subprocess = types.SimpleNamespace(run=lambda *a, **k: subprocess.CompletedProcess(
            a, *(results.pop(0) if len(results) > 1 else results[0])))

    def test_blocked_keychain_is_named(self):
        relay = self.load()
        for code, err, then in ((36, b"", (36, "", "")), (0, b"User interaction is not allowed.", (44, "", "")), (1, b"", (0, "v1:old:\n", ""))):
            self.answer(relay, code, err=err, then=then)
            with self.assertRaisesRegex(relay.Reject, "^STORE_UNAVAILABLE$"):
                relay.Mac().write("s", "i", "v1::")
        self.answer(relay, 0)
        relay.Mac().write("s", "i", "v1::")
        self.answer(relay, 1, err=b"warning", then=(0, "v1::\n", ""))  # 오류처럼 보여도 저장됐으면 성공이다.
        relay.Mac().write("s", "i", "v1::")
        self.answer(relay, 36)
        with self.assertRaisesRegex(relay.Reject, "^STORE_UNAVAILABLE$"):
            relay.Mac().read("s", "i")

    def test_cancel_differs_from_failed_window(self):
        relay = self.load()
        self.answer(relay, 1, err="실행 오류: 사용자가 취소했습니다. (-128)".encode())
        self.assertIsNone(relay.Mac().ask("t", "i", True, 1))
        self.answer(relay, 1, err=b"execution error: No user interaction allowed. (-1713)")
        with self.assertRaisesRegex(relay.Reject, "^INPUT_WINDOW_FAILED$"):
            relay.Mac().ask("t", "i", True, 1)
        self.answer(relay, 0, b"T\n")
        with self.assertRaisesRegex(relay.Reject, "^INPUT_TIMEOUT$"):
            relay.Mac().ask("t", "i", False, 1)
        self.answer(relay, 0, b"VT\n")
        self.assertEqual(relay.Mac().ask("t", "i", True, 1), ("T", "T"))

    @unittest.skipIf(WINDOWS, "osascript 가 필요하다")
    def test_dialog_script_reads_the_answer(self):
        """창을 띄우는 문장만 같은 모양의 응답으로 바꾸고 나머지 AppleScript 를 실제로 실행한다."""
        for hidden in (False, True):
            for gave_up, want in (("false", "Va b"), ("true", "T")):
                lines = self.load().Mac.script(hidden, 5)
                self.assertTrue(lines[1].startswith("set r to display dialog "))
                lines[1] = f'set r to {{button returned:"OK", text returned:"a b", gave up:{gave_up}}}'
                r = subprocess.run(["/usr/bin/osascript", *(x for line in lines for x in ("-e", line)), "t", "i"], capture_output=True, text=True, timeout=30)
                self.assertEqual((r.returncode, r.stdout.rstrip("\n")), (0, want), r.stderr)


@unittest.skipUnless(WINDOWS, "Windows 전용")
class PowerShell(Common, unittest.TestCase):
    engine = "ps"

    def test_missing_feature_is_reported(self):
        self.write_env()
        self.assertIn("NOTE TRACES_NOT_CHECKED", self.run_tool("import", "db")[1])
        self.assertEqual(self.run_tool("traces", "db"), (125, "REJECTED PYTHON_REQUIRED"))


@unittest.skipUnless(WINDOWS, "Windows 전용")
class Both(Base, unittest.TestCase):
    engine = "py"

    def test_each_reads_the_other(self):
        for writer, reader in (("py", "ps"), ("ps", "py")):
            self.write_env()
            self.engine = writer
            self.assertPassed(self.run_tool("import", "db"))
            self.engine = reader
            self.assertEqual(self.run_tool("run", "check"), (0, "MATCH"))
            self.assertEqual(self.run_tool("remove", "db"), (0, "REMOVED db"))

    def test_launcher_picks_engine(self):
        launch = lambda path, *a: self.run_tool(command=[str(self.tool / "relay.cmd"), *a], env={**self.env, "PATH": path})
        system = os.path.expandvars(r"%SystemRoot%\System32")
        old = self.root / "old"
        old.mkdir()
        (old / "python.cmd").write_text("@exit /b 1\n")
        is_python, is_ps = (125, "REJECTED NOT_REGISTERED db"), (125, "REJECTED PYTHON_REQUIRED")
        self.assertEqual(launch(os.environ["PATH"], "traces", "db"), is_python)
        self.assertEqual(launch(system, "traces", "db"), is_ps)
        self.assertEqual(launch(f"{old};{system}", "traces", "db"), is_ps)
        (old / "python3.cmd").write_text(f'@"{sys.executable}" %*\n')  # 앞의 python 이 낡아도 새 python3 을 찾는다.
        self.assertEqual(launch(f"{old};{system}", "traces", "db"), is_python)
        for path in (os.environ["PATH"], system):
            self.write_env()
            self.assertPassed(launch(path, "import", "db"))
            self.assertEqual(launch(path, "run", "check"), (0, "MATCH"))
            self.assertEqual(launch(path, "run", "code")[0], 7)
            self.assertEqual(launch(path, "remove", "db"), (0, "REMOVED db"))


def drive_pty(command, env, keys):
    """macOS 의 가상 터미널에서 도구를 띄우고, 안내가 나올 때마다 한 줄씩 넣는다."""
    import pty
    import select
    pid, fd = pty.fork()
    if not pid:
        os.execve(command[0], command, env)
    seen, parts, prompts, end = b"", keys.split("\r"), [b"db ID", b"db secret"], time.time() + 40
    while time.time() < end:
        if prompts and prompts[0] in seen:
            prompts.pop(0)
            os.write(fd, parts.pop(0).encode("utf-8") + b"\n")
        if select.select([fd], [], [], 0.2)[0]:
            try:
                data = os.read(fd, 4096)
            except OSError:
                data = b""
            if not data:
                break
            seen += data
    else:
        os.kill(pid, 9)
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    os.close(fd)
    return code, " ".join(seen.decode("utf-8", "replace").split())


def drive_console():
    """숨긴 새 콘솔에서 도구를 띄우고 키 입력을 넣은 뒤 화면 글자를 돌려준다."""
    spec = json.loads(sys.stdin.buffer.read())
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    p = subprocess.Popen(spec["command"], env=spec["env"], startupinfo=si, creationflags=subprocess.CREATE_NEW_CONSOLE)
    k.FreeConsole()
    while not k.AttachConsole(p.pid):
        time.sleep(0.05)
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    keys, screen = (k.CreateFileW(n, 0xC0000000, 3, None, 3, 0, None) for n in ("CONIN$", "CONOUT$"))
    k.ReadConsoleOutputCharacterW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD, ctypes.POINTER(w.DWORD)]

    class Key(ctypes.Structure):
        _fields_ = [("Type", w.WORD), ("Down", w.BOOL), ("Repeat", w.WORD), ("Vk", w.WORD), ("Scan", w.WORD), ("Char", w.WCHAR), ("State", w.DWORD)]
    k.WriteConsoleInputW.argtypes = [w.HANDLE, ctypes.POINTER(Key), w.DWORD, ctypes.POINTER(w.DWORD)]

    def text():
        b, n = ctypes.create_unicode_buffer(4001), w.DWORD()
        k.ReadConsoleOutputCharacterW(screen, b, 4000, 0, ctypes.byref(n))
        return b.value
    for part, prompt in zip(spec["keys"].split("\r"), ("db ID", "db secret")):
        end = time.time() + 20
        while prompt not in text() and time.time() < end:
            time.sleep(0.05)
        for c in part + "\r":
            for down in (True, False):
                k.WriteConsoleInputW(keys, Key(1, down, 1, 13 if c == "\r" else 0, 0, c, 0), 1, ctypes.byref(w.DWORD()))
    code = p.wait(30)
    print(json.dumps([code, " ".join(text().split())]))


if __name__ == "__main__":
    drive_console() if sys.argv[1:] == ["--console"] else unittest.main()
