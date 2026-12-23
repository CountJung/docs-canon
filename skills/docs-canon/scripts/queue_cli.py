"""Use the same paired loopback board and approval checks as the browser."""
import contextlib
import io
import json
import re
import secrets
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


def arguments(parser):
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--queue", choices=["run","resume","pause","stop","status","discard","profile"])
    for verb in ("run","resume","pause","stop","status"):
        group.add_argument("-"+verb,dest="queue",action="store_const",const=verb)
    select=parser.add_mutually_exclusive_group()
    select.add_argument("--ids",nargs="+")
    select.add_argument("--until")
    select.add_argument("--ready",action="store_true")
    select.add_argument("--all",action="store_true")
    select.add_argument("--custom")
    parser.add_argument("--from",dest="first")
    when=parser.add_mutually_exclusive_group()
    when.add_argument("--now",action="store_true")
    when.add_argument("--after",action="store_true")
    for switch in ("agents","skip-blocked","apply","finish","approve-edits","credits-off","allow-derived"):
        parser.add_argument("--"+switch,action="store_true")
    parser.add_argument("--approve")
    parser.add_argument("--calls",type=int,default=24)
    parser.add_argument("--minutes",type=int,default=60)
    parser.add_argument("--retries",type=int,default=2)


def selection(a):
    if a.first and not a.until:
        raise ValueError("--from requires --until")
    if a.ids:
        ids=[v for item in a.ids for v in item.split(",")]
        mode="selected"
    elif a.until:
        ids=[a.first,a.until] if a.first else [a.until]
        mode="range" if a.first else "until"
    else:
        ids=[]
        mode="all" if a.all else "custom" if a.custom else "ready" if a.ready else ""
    if not mode:
        raise ValueError("Choose --ids, --until, --custom, --ready or --all.")
    return dict(mode=mode,ids=ids,custom=a.custom or "",calls=a.calls,minutes=a.minutes,
                retries=a.retries,agents=a.agents,apply=a.apply,finish=a.finish,skip=a.skip_blocked)


class Local(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def cli(a,root,paths,api):
    project=api["board_identity"](root,paths)
    chat=api["chat_module"]()
    if a.queue=="profile":
        print(chat["PRIVATE"]/"queues"/project/"checks.json")
        return 0
    stream=io.StringIO()
    with contextlib.redirect_stdout(stream):
        api["ensure_board"](root,paths,a.port,show=False,action="status")
    match=re.search(r"http://127\.0\.0\.1:\d+/$",stream.getvalue().strip())
    if not match:
        raise ValueError("Run --board ensure for this project first.")
    url=match[0]
    opener=build_opener(ProxyHandler({}),Local())
    headers={"X-Board-Client":"terminal","X-Board-Project":project,"X-Board-View":secrets.token_hex(16)}

    def request(route,body=None):
        req=Request(url+route,headers=headers,data=body)
        try:
            with opener.open(req,timeout=60) as response:
                return response.read(16000000)
        except OSError:
            raise ValueError("Board connection failed at /"+route) from None

    health=json.loads(request("board-health"))
    if (health.get("project")!=project or health.get("version")!=api["BOARD_VERSION"]
            or not health.get("chatNonce")):
        raise ValueError("Restart and pair this project's board.")
    control=re.search(rb'name="board-control" content="([a-zA-Z0-9_-]+)"',request(""))
    if not control:
        raise ValueError("Board unavailable.")
    headers.update({"Origin":url.rstrip("/"),"X-Board-Control":control[1].decode("ascii"),
                    "Content-Type":"application/json",
                    "X-Board-Terminal":chat["link_key"]("terminal:"+project,health["chatNonce"]),
                    "X-Chat-Link":chat["link_key"](project,health["chatNonce"])})
    def call(action,**fields):
        data=dict(fields,action="queue-"+action)
        value=json.loads(request("board-flow",json.dumps(data).encode()))
        if "refused" in value:
            raise ValueError("Queue refused: "+value["refused"])
        return value

    def output(value):
        print(json.dumps(value,indent=2,ensure_ascii=False),flush=True)
    request("board-alive",b"")
    try:
        current=call("status")
        if a.queue=="status":
            output(current)
            return 0
        if a.queue in ("pause","stop","discard"):
            action="now" if a.now else "after" if a.after else a.queue
            output(call(action,id=current.get("id")))
            return 0
        resume=a.queue=="resume"
        fields=dict(id=current.get("id")) if resume else selection(a)
        if resume and current["state"]!="paused":
            raise ValueError("No paused queue.")
        preview=call("preview",**fields)
        if not a.approve:
            output(preview)
            return 0
        if a.approve!=preview["key"]:
            raise ValueError("Plan changed. Review it again.")
        current=call("resume" if resume else "start",**fields,key=a.approve,confirmed=True,
                     includedOnly=preview["vendors"],approveEdits=a.approve_edits,
                     creditsOff=a.credits_off,allowDerived=a.allow_derived)
        run=current["id"]
        try:
            while current["state"] in ("running","pausing","stopping"):
                time.sleep(.5)
                request("board-alive",b"")
                current=call("status")
                if current.get("id")!=run:
                    raise ValueError("Queue changed.")
        except KeyboardInterrupt:
            current=call("now",id=run)
        output(current)
        return 0 if current["state"]=="complete" else 2
    finally:
        with contextlib.suppress(OSError):
            request("board-away",b"")
