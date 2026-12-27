"""키를 운영체제 저장소에 두고 승인된 앱에만 환경변수로 넣어 주는 도구.

  register 항목   값을 입력받아 저장한다.          replace 항목  있는 값을 바꾼다.
  import   항목   설정된 파일에서 옮기고 원본의 값을 비운다.
  run      앱     앱을 띄우며 그 앱에만 값을 넣는다.
  status   항목   등록 여부.   remove 항목  삭제.   traces 항목  평문 사본 확인.

항목과 앱은 relay.config.json 에 적힌 것만 쓴다. 값을 출력하는 명령은 없다.
Python 3.11 이상, 표준 라이브러리만 쓴다. 종료 코드 125 는 도구의 거절·오류이고
run 은 앱의 종료 코드를 돌려준다. 사용법과 한계는 README.md 에 있다.
"""
import base64
import ctypes
import getpass
import json
import os
import re
import struct
import subprocess
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ENV = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MAX_STORED = 2560  # Windows 자격 증명 하나의 한도(바이트)


class Reject(Exception):
    pass


# ---- 운영체제별 심: 저장소와 입력 창 -------------------------------------------------

class Windows:
    def __init__(self):
        from ctypes import wintypes as w

        class Credential(ctypes.Structure):
            _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                        ("LastWritten", w.FILETIME), ("BlobSize", w.DWORD), ("Blob", ctypes.c_void_p),
                        ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p),
                        ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]

        self.w, self.Credential = w, Credential
        self.api = ctypes.WinDLL("advapi32", use_last_error=True)
        self.api.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
        self.api.CredWriteW.argtypes = [ctypes.POINTER(Credential), w.DWORD]
        self.api.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
        self.api.CredFree.argtypes = [ctypes.c_void_p]
        self.api.CredFree.restype = None

    def read(self, service, item):
        p = ctypes.POINTER(self.Credential)()
        if not self.api.CredReadW(f"secret-relay/{service}/{item}", 1, 0, ctypes.byref(p)):
            if ctypes.get_last_error() == 1168:  # ERROR_NOT_FOUND
                return None
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(p.contents.Blob, p.contents.BlobSize).decode("ascii")
        finally:
            self.api.CredFree(p)

    def write(self, service, item, text):
        data = text.encode("ascii")
        blob = ctypes.create_string_buffer(data, len(data))
        # 사용자 이름 칸은 자격 증명 관리자 화면에 그대로 보이므로 ID 를 적지 않고 암호화되는 본문에 함께 넣는다.
        c = self.Credential(Type=1, TargetName=f"secret-relay/{service}/{item}", UserName="secret-relay",
                            Blob=ctypes.addressof(blob), BlobSize=len(data), Persist=2)
        if not self.api.CredWriteW(ctypes.byref(c), 0):
            raise ctypes.WinError(ctypes.get_last_error())

    def delete(self, service, item):
        if self.api.CredDeleteW(f"secret-relay/{service}/{item}", 1, 0):
            return True
        if ctypes.get_last_error() != 1168:
            raise ctypes.WinError(ctypes.get_last_error())
        return False

    def has_screen(self):
        """사용자가 볼 수 있는 창 스테이션인지 본다. 서비스와 SSH 는 아니다."""
        class Flags(ctypes.Structure):
            _fields_ = [("Inherit", self.w.BOOL), ("Reserved", self.w.BOOL), ("Flags", self.w.DWORD)]
        user = ctypes.WinDLL("user32")
        user.GetProcessWindowStation.restype = self.w.HANDLE
        user.GetUserObjectInformationW.argtypes = [self.w.HANDLE, ctypes.c_int, ctypes.c_void_p, self.w.DWORD, ctypes.c_void_p]
        f = Flags()
        return bool(user.GetUserObjectInformationW(user.GetProcessWindowStation(), 1, ctypes.byref(f), ctypes.sizeof(f), None)
                    and f.Flags & 1)

    def has_terminal(self):
        # NUL 도 isatty() 가 참이라 실제 콘솔인지 직접 묻는다.
        import msvcrt
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetConsoleMode.argtypes = [self.w.HANDLE, ctypes.POINTER(self.w.DWORD)]
        return bool(kernel.GetConsoleMode(msvcrt.get_osfhandle(sys.stdin.fileno()), ctypes.byref(self.w.DWORD())))

    def ask(self, title, item, pair, seconds):
        """Win32 기본 대화 상자로 ID 와 비밀값을 받는다. 취소는 None, 시간 초과는 Reject."""
        w, user = self.w, ctypes.WinDLL("user32")
        user.SetProcessDPIAware()

        def text(s):
            return s.encode("utf-16-le") + b"\0\0"

        rows = [(0x0082, 0x50000000, 0xFFFF, 10, 8, 240, 10, f"{item} 값을 입력하세요. 기록에는 남지 않습니다.")]
        y = 24
        if pair:
            rows += [(0x0082, 0x50000000, 0xFFFF, 10, y + 2, 50, 10, "ID"), (0x0081, 0x50810080, 101, 62, y, 188, 13, "")]
            y += 19
        rows += [(0x0082, 0x50000000, 0xFFFF, 10, y + 2, 50, 10, "비밀번호" if pair else "비밀값"),
                 (0x0081, 0x508100A0, 102, 62, y, 188, 13, ""),
                 (0x0080, 0x50010001, 1, 142, y + 20, 52, 15, "저장"), (0x0080, 0x50010000, 2, 198, y + 20, 52, 15, "취소")]
        # DLGTEMPLATE: 팝업·제목·글꼴·가운데·앞으로 가져오기, 항상 위
        t = struct.pack("<IIH4h", 0x80C80A40 | 0x40, 0x8, len(rows), 0, 0, 260, y + 42) + b"\0\0\0\0"
        t += text(f"비밀값 등록 ({title})") + struct.pack("<H", 9) + text("Malgun Gothic")
        for cls, style, cid, x, top, width, height, label in rows:
            t += b"\0" * (-len(t) % 4)
            t += struct.pack("<II4hH", style, 0, x, top, width, height, cid) + struct.pack("<HH", 0xFFFF, cls) + text(label) + b"\0\0"

        LRESULT = ctypes.c_ssize_t
        Proc = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        user.EndDialog.argtypes = [w.HWND, LRESULT]
        user.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p]
        user.GetDlgItemTextW.argtypes = [w.HWND, ctypes.c_int, w.LPWSTR, ctypes.c_int]
        user.SendDlgItemMessageW.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.WPARAM, w.LPARAM]
        user.DialogBoxIndirectParamW.argtypes = [w.HINSTANCE, ctypes.c_void_p, w.HWND, Proc, w.LPARAM]
        user.DialogBoxIndirectParamW.restype = LRESULT
        got = {}

        def handle(hwnd, message, wparam, _):
            if message == 0x0110:  # WM_INITDIALOG
                for cid in (101, 102):
                    user.SendDlgItemMessageW(hwnd, cid, 0x00C5, MAX_STORED, 0)  # EM_LIMITTEXT
                user.SetTimer(hwnd, 1, int(seconds * 1000), None)
                return 1
            if message == 0x0113:  # WM_TIMER
                user.EndDialog(hwnd, 3)
            elif message == 0x0111 and wparam & 0xFFFF == 2:
                user.EndDialog(hwnd, 2)
            elif message == 0x0111 and wparam & 0xFFFF == 1:
                for cid in (101, 102) if pair else (102,):
                    b = ctypes.create_unicode_buffer(MAX_STORED + 1)
                    user.GetDlgItemTextW(hwnd, cid, b, len(b))
                    got[cid] = b.value
                if all(got.values()):
                    user.EndDialog(hwnd, 1)
                else:
                    user.MessageBeep(0)
            else:
                return 0
            return 1

        buffer = ctypes.create_string_buffer(t, len(t))
        result = user.DialogBoxIndirectParamW(None, buffer, None, Proc(handle), 0)
        if result == 3:
            raise Reject("INPUT_TIMEOUT")
        if result not in (1, 2):
            raise Reject("INPUT_WINDOW_FAILED")
        return (got.get(101, ""), got[102]) if result == 1 else None


class Mac:
    """값은 인자로 넘기지 않고 표준 입출력으로만 주고받는다."""

    def read(self, service, item):
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", f"secret-relay/{service}", "-a", item, "-w"],
                           capture_output=True, text=True)
        if r.returncode == 44:
            return None
        if r.returncode:
            raise Reject("STORE_UNAVAILABLE")
        return r.stdout.strip()

    def write(self, service, item, text):
        # 저장 형식은 영문·숫자와 + / = . : 뿐이라 따옴표 처리가 필요 없다. 성공은 다시 읽어 확인한다.
        r = subprocess.run(["/usr/bin/security", "-i"], capture_output=True,
                           input=f"add-generic-password -U -s secret-relay/{service} -a {item} -w {text}\n".encode("ascii"))
        # 화면 없는 세션에서는 키체인이 -25308(사용자 상호작용 불가)로 막힌다.
        # security -i 의 종료 코드만으로 판단하지 않고, 오류로 보이면 실제로 저장됐는지 읽어 본다.
        if (r.returncode or r.stderr) and self.read(service, item) != text:
            raise Reject("STORE_UNAVAILABLE")

    def delete(self, service, item):
        r = subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", f"secret-relay/{service}", "-a", item],
                           capture_output=True)
        if r.returncode not in (0, 44):
            raise Reject("STORE_UNAVAILABLE")
        return r.returncode == 0

    def has_screen(self):
        r = subprocess.run(["/bin/launchctl", "managername"], capture_output=True, text=True)
        return r.stdout.strip() == "Aqua"

    def has_terminal(self):
        return True

    @staticmethod
    def script(hidden, seconds):
        # result 는 다음 문장이 지우므로 창의 응답을 변수에 담는다.
        return ["on run a", 'set r to display dialog (item 2 of a) with title (item 1 of a) default answer ""'
                + (" with hidden answer" if hidden else "") + f" giving up after {int(seconds)}",
                'if gave up of r then return "T"', 'return "V" & text returned of r', "end run"]

    def ask(self, title, item, pair, seconds):
        def one(label, hidden):
            args = [x for line in self.script(hidden, seconds) for x in ("-e", line)]
            r = subprocess.run(["/usr/bin/osascript", *args, f"비밀값 등록 ({title})", f"{item} {label}"], capture_output=True)
            out = r.stdout.decode("utf-8").removesuffix("\n")
            if r.returncode:
                if b"(-128)" in r.stderr:  # 사용자가 취소를 눌렀다.
                    return None
                raise Reject("INPUT_WINDOW_FAILED")
            if out == "T":
                raise Reject("INPUT_TIMEOUT")
            return out[1:]
        user = one("ID", False) if pair else ""
        secret = None if user is None else one("비밀번호" if pair else "비밀값", True)
        return None if secret is None else (user, secret)


class NoStore:
    """저장소를 지원하지 않는 운영체제. 환경이 넣어 준 값으로 run 만 된다."""

    def read(self, service, item):
        return None

    def write(self, service, item, text):
        raise Reject("OS_NOT_SUPPORTED")

    def delete(self, service, item):
        raise Reject("OS_NOT_SUPPORTED")

    def has_screen(self):
        return False

    def has_terminal(self):
        return True


# ---- 저장 형식과 입력 ---------------------------------------------------------------

def pack(user, secret):
    text = "v1:" + ":".join(base64.b64encode(x.encode("utf-8")).decode("ascii") for x in (user, secret))
    if len(text) > MAX_STORED:
        raise Reject("VALUE_TOO_LONG")
    return text


def unpack(text):
    try:
        version, user, secret = text.split(":")
        if version != "v1":
            raise ValueError
        return tuple(base64.b64decode(x, validate=True).decode("utf-8") for x in (user, secret))
    except ValueError:
        raise Reject("STORED_VALUE_INVALID") from None


def input_method(shim):
    if not os.environ.get("SSH_CONNECTION") and shim.has_screen():
        return "window"
    terminal = sys.stdin is not None and sys.stdin.isatty() and shim.has_terminal()
    return "terminal" if terminal else "environment"


def from_environment(spec):
    values = tuple(os.environ.get(spec[k], "") if k in spec else "" for k in ("user", "secret"))
    return values if values[1] and (values[0] or "user" not in spec) else None


def ask(shim, config, item, spec):
    pair, method = "user" in spec, input_method(shim)
    if method == "window":
        values = shim.ask(config["title"], item, pair, config.get("inputTimeoutSeconds", 300))
        if values is None:
            raise Reject("CANCELLED")
    elif method == "terminal":
        try:
            values = (getpass.getpass(f"{item} ID: ") if pair else "", getpass.getpass(f"{item} secret: "))
        except (KeyboardInterrupt, EOFError):
            raise Reject("CANCELLED") from None
    else:
        values = from_environment(spec)
        if values is None:
            raise Reject("NO_INPUT_METHOD")
    if not values[1] or pair and not values[0]:
        raise Reject("VALUE_EMPTY")
    return values


# ---- 평문 파일 ----------------------------------------------------------------------

def find_value(data, name):
    """.env 바이트에서 name 의 값 구간과 값을 찾는다. 해석이 갈리는 표기는 추측하지 않고 거절한다."""
    found = list(re.finditer(rb"(?m)^(?:\xef\xbb\xbf)?[ \t]*(?:export[ \t]+)?" + re.escape(name.encode()) + rb"[ \t]*=([^\r\n]*)", data))
    if len(found) != 1:
        raise Reject("ITEM_NOT_UNIQUE")
    raw = found[0][1].strip(b" \t")
    if len(raw) >= 2 and raw[:1] == raw[-1:] and raw[:1] in b"\"'":
        value = raw[1:-1]
        if raw[:1] in value or raw[:1] == b'"' and (b"\\" in value or b"$" in value):
            raise Reject("VALUE_AMBIGUOUS")
    elif raw[:1] in (b'"', b"'", b"`") or re.search(rb"[ \t]#|\$\{", raw):
        raise Reject("VALUE_AMBIGUOUS")
    else:
        value = raw
    if not value:
        raise Reject("VALUE_EMPTY")
    try:
        return found[0].span(1), value.decode("utf-8")
    except UnicodeDecodeError:
        raise Reject("SOURCE_NOT_UTF8") from None


def rewrite(source, old, new):
    """접근 권한이 유지되도록 같은 파일에 덮어쓴다. 그사이 바뀐 파일은 건드리지 않는다."""
    with open(source, "r+b") as f:
        if f.read() != old:
            raise Reject("SOURCE_CHANGED")
        f.seek(0)
        f.write(new)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    if source.read_bytes() != new:
        raise Reject("SOURCE_CHECK_FAILED")


def find_traces(source, secret):
    """원본과 같은 파일의 평문 사본이 남았을 곳을 찾는다. 찾기만 하고 지우지 않는다."""
    found, needle = [], secret.encode("utf-8")

    def git(*args, **kw):
        r = subprocess.run(["git", "-C", str(source.parent), *args], capture_output=True, **kw)
        if r.returncode:
            raise ValueError("git")
        return r
    try:
        if any((p / ".git").exists() for p in source.parents):
            inside = git("rev-parse", "--show-prefix")
            path = inside.stdout.decode("utf-8").rstrip("\n") + source.name
            # --full-history 가 없으면 병합된 곁가지에만 있던 커밋이 빠진다.
            commits = git("rev-list", "--all", "--reflog", "--full-history", "--", source.name).stdout.decode().split()
            refs = [f"{c}:{path}" for c in commits] + [f":{path}"]
            out, hits, at = git("cat-file", "--batch", input="\n".join(refs).encode("utf-8") + b"\n").stdout, [], 0
            for ref in refs:
                end = out.index(b"\n", at)
                head = out[at:end].split(b" ")
                at = end + 1
                if head[-1].isdigit():
                    size = int(head[-1])
                    if needle in out[at:at + size]:
                        hits.append(ref)
                    at += size + 1
            if any(not h.startswith(":") for h in hits):
                found.append(f"TRACE GIT_HISTORY {sum(not h.startswith(':') for h in hits)}")
            if any(h.startswith(":") for h in hits):
                found.append("TRACE GIT_STAGED")
    except (OSError, ValueError):
        found.append("NOTE GIT_NOT_CHECKED")

    roots = [os.environ[k] for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k)]
    synced = any(source.is_relative_to(Path(r).resolve()) for r in roots) or any(
        re.match(r"(?i)(onedrive|dropbox|google ?drive|googledrive-|icloud ?drive|mobile documents|my drive$|내 드라이브$)", p)
        for p in source.parts)
    if synced:
        found.append("TRACE SYNC_FOLDER")

    base = Path(os.environ.get("APPDATA", "")) if os.name == "nt" else Path.home() / "Library/Application Support"
    copies = 0
    for entries in base.glob("Code*/User/History/*/entries.json"):
        try:
            uri = urllib.parse.urlsplit(json.loads(entries.read_text("utf-8"))["resource"])
            path = urllib.parse.unquote(uri.path)  # Windows 에서는 /d%3A/폴더 꼴로 적힌다.
            path = f"//{uri.netloc}{path}" if uri.netloc else path.lstrip("/") if os.name == "nt" else path
            if uri.scheme != "file" or os.path.normcase(Path(path).resolve()) != os.path.normcase(source):
                continue
            copies += sum(needle in f.read_bytes() for f in entries.parent.iterdir() if f != entries)
        except (OSError, ValueError, KeyError):
            continue
    if copies:
        found.append(f"TRACE VSCODE_HISTORY {copies}")
    return found


# ---- 명령 --------------------------------------------------------------------------

def load_config():
    config = json.loads((HERE / "relay.config.json").read_text("utf-8-sig"))
    names = [config["service"], *config["items"], *config["apps"]]
    envs = [s[k] for s in config["items"].values() for k in ("user", "secret") if k in s]
    if not all(NAME.fullmatch(n) for n in names) or not all(ENV.fullmatch(e) for e in envs) \
            or not all("secret" in s for s in config["items"].values()):
        raise Reject("CONFIG_INVALID")
    return config


def launch(shim, config, app, quiet=False):
    if app not in config["apps"]:
        raise Reject("APP_NOT_APPROVED")
    spec = config["apps"][app]
    file = (HERE / spec["file"]).resolve()
    if not file.is_file():
        raise Reject("APP_MISSING")
    env = dict(os.environ)
    for item in spec["items"]:
        if item not in config["items"]:
            raise Reject("ITEM_NOT_APPROVED")
        keys, stored, failure = config["items"][item], None, None
        try:
            stored = shim.read(config["service"], item)
        except (Reject, OSError) as e:
            failure = e
        if stored is not None:
            values = unpack(stored)
        else:
            values = from_environment(keys) if input_method(shim) == "environment" else None
            if values is None:
                raise failure or Reject(f"NOT_REGISTERED {item}")
            if failure:  # 앱의 표준 출력과 섞이지 않게 표준 오류로 알린다.
                print(f"NOTE STORE_UNAVAILABLE USING_ENVIRONMENT {item}", file=sys.stderr, flush=True)
        env[keys["secret"]] = values[1]
        if "user" in keys:
            env[keys["user"]] = values[0]
    command, cwd = [str(file), *spec.get("args", [])], (HERE / spec.get("cwd", ".")).resolve()
    if quiet:  # 확인 명령의 출력에는 값이 섞일 수 있어 버린다.
        try:
            return subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=60).returncode
        except subprocess.TimeoutExpired:
            return 1
    sys.stdout.flush()
    process = subprocess.Popen(command, cwd=cwd, env=env)
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:  # Ctrl+C 는 앱도 받는다. 앱이 끝나기를 기다린다.
            continue


def save(shim, config, item, values):
    text = pack(*values)
    shim.write(config["service"], item, text)
    if shim.read(config["service"], item) != text:
        raise Reject("STORE_CHECK_FAILED")


def check(shim, config, item):
    app = config["items"][item].get("check")
    if not app:
        return True
    try:
        ok = launch(shim, config, app, quiet=True) == 0
    except Reject as e:
        print(f"CHECK {e}")
        return False
    print("CHECK PASSED" if ok else "CHECK FAILED")
    return ok


def source_of(spec):
    if not spec.get("source"):
        raise Reject("SOURCE_MISSING")
    source = (HERE / spec["source"]).resolve()
    if not source.is_file():
        raise Reject("SOURCE_MISSING")
    return source


def import_item(shim, config, item, spec):
    source = source_of(spec)
    keys = [spec[k] for k in ("user", "secret") if k in spec]
    data = source.read_bytes()
    found = [find_value(data, k) for k in keys]
    values = (found[0][1] if len(found) == 2 else "", found[-1][1])
    stored = shim.read(config["service"], item)
    if stored is not None and unpack(stored) != values:
        raise Reject("STORED_VALUE_DIFFERS")
    with open(source, "r+b"):  # 비울 수 없는 파일이면 저장하기 전에 멈춘다.
        pass
    for line in find_traces(source, values[1]):
        print(line)
    save(shim, config, item, values)
    print(f"REGISTERED {item}")
    cleared = data
    for (start, end), _ in sorted(found, reverse=True):
        cleared = cleared[:start] + cleared[end:]
    # 파일에서 값을 읽는 앱이 통과하지 않도록 비운 상태로 확인하고, 실패하거나 중단되면 되돌린다.
    rewrite(source, data, cleared)
    passed = False
    try:
        passed = check(shim, config, item)
    finally:
        if not passed:
            try:
                rewrite(source, cleared, data)
                print("NOTE SOURCE_UNCHANGED")
            except (Reject, OSError):
                print("NOTE SOURCE_LEFT_CLEARED")
    if not passed:
        return 1
    print("SOURCE_CLEARED")
    if values[1].encode("utf-8") in cleared:
        print("TRACE SOURCE_OTHER_LINE")
    print("NOTE ROTATE_RECOMMENDED")
    return 0


def main(args):
    if len(args) != 2 or args[0] not in ("register", "replace", "import", "run", "status", "remove", "traces"):
        raise Reject("USAGE")
    command, name = args
    config = load_config()
    shim = Windows() if os.name == "nt" else Mac() if sys.platform == "darwin" else NoStore()
    if command == "run":
        code = launch(shim, config, name)
        return code - 2 ** 32 if code >= 2 ** 31 else code
    if name not in config["items"]:
        raise Reject("ITEM_NOT_APPROVED")
    spec, service = config["items"][name], config["service"]
    if command == "status":
        print(f"{'NOT_REGISTERED' if shim.read(service, name) is None else 'REGISTERED'} {name}")
    elif command == "remove":
        print(f"{'REMOVED' if shim.delete(service, name) else 'NOT_REGISTERED'} {name}")
    elif command == "import":
        return import_item(shim, config, name, spec)
    elif command == "traces":
        stored = shim.read(service, name)
        if stored is None:
            raise Reject(f"NOT_REGISTERED {name}")
        lines = find_traces(source_of(spec), unpack(stored)[1])
        print("\n".join(lines or ["NO_TRACE_FOUND"]))
    else:
        if command == "register" and shim.read(service, name) is not None:
            raise Reject("ALREADY_REGISTERED")
        save(shim, config, name, ask(shim, config, name, spec))
        print(f"REGISTERED {name}")
        return 0 if check(shim, config, name) else 1
    return 0


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        print("REJECTED PYTHON_3_11_REQUIRED")
        sys.exit(125)
    try:
        code = main(sys.argv[1:])
    except Reject as e:
        print(f"REJECTED {e}")
        code = 125
    except Exception as e:  # 오류 원문에는 경로나 값이 섞일 수 있어 종류만 내보낸다.
        print(f"FAILED {type(e).__name__} {getattr(e, 'winerror', None) or ''}".rstrip())
        code = 125
    sys.stdout.flush()
    sys.exit(code)
