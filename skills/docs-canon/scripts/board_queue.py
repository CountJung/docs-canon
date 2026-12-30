"""Sequential, consent-bound card workflows. SQLite is private to this user and project."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import sqlite3
import subprocess
import sys
import threading
import time

STORE = runpy.run_path(str(Path(__file__).with_name("queue_store.py")))
TERMINAL = ("complete", "discarded", "stopped")
RUNNING = ("running", "pausing", "stopping")
LIMIT = 100
CHECK = [sys.executable, "-I", "-B", "-S", "-X", "utf8",
         str(Path(__file__).with_name("check_docs.py")), ".", "--strict-warnings"]
CHECKPOINT = ("index","calls","retries","feedback","feedbackTarget","log","checks")
AMBIGUOUS = ("applying", "finishing", "partial")


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def pending_call(row):
    # Older journals persisted the step before dispatch, but no receipt flag.
    return row.get("pendingCall", row.get("phase")=="nodes" and bool(row.get("step")))


def stamp(card):
    # Moving rows, unrelated dirty flags and translations are not authority.
    return digest([card.get(k,"") for k in ("id","source","original","title","detail","scope",
                                         "next","owner","accept","deps","gate","priority","evidence")])


def select(cards, mode, ids, need):
    ordered=[c["id"] for c in cards if c["group"]!="done"]
    need(isinstance(ids,list) and all(isinstance(i,str) and i for i in ids),"range")
    need(len(ids)==len(set(ids)),"range")
    if mode=="ready":
        ids=[c["id"] for c in cards if c["group"] in ("active","ready","review")]
    elif mode=="all":
        ids=ordered
    elif mode in ("until","range"):
        need(len(ids)==(1 if mode=="until" else 2) and all(i in ordered for i in ids),"range")
        start=0 if mode=="until" else ordered.index(ids[0])
        ids=ordered[start:ordered.index(ids[-1])+1]
    else:
        need(mode in ("selected","single") and (mode!="single" or len(ids)==1),"range")
    need(0<len(ids)<=LIMIT and all(ordered.count(i)==1 for i in ids),"range")
    return ids


class Queue:
    def __init__(self, flow, snapshot, task_ids, git_state=lambda:("","")):
        self.f=flow
        self.need=flow.need
        self.snapshot=snapshot
        self.task_ids=lambda raw:task_ids(raw.upper())
        self.git_state=git_state
        self.lock=flow.chat.lock
        self.base=flow.chat.private/"queues"/flow.chat.project
        self.db=STORE["Journal"](self.base/"queue.sqlite3")
        self.q=self.job=self.thread=self.proc=None
        self.view=""
        self.signal=""
        self.until=0
        self.tick=0
        self.init=False

    def target(self):
        head,branch=self.git_state()
        self.need(head or branch or not (self.f.root/".git").exists(),"branch")
        return dict(project=self.f.chat.project,head=head,branch=branch)

    def verify_target(self):
        self.need(self.target()==self.q["target"],"branch")

    def check_applied(self,row):
        for name,expected in row.get("hashes",{}).items():
            _,body=self.f.file(name)
            self.need(body is not None and hashlib.sha256(body).hexdigest()==expected,"conflict")

    def busy(self):
        return self.thread is not None

    def load(self):
        if self.busy():
            return
        if not self.init:
            self.db.prepare()
            self.init=True
        self.q=self.db.load()
        if self.q and self.q["state"] in RUNNING:
            # Only the lease holder may convert an orphaned run to a recovery point.
            with self.f.lock_project():
                self.q=self.db.load()
                if self.q["state"] in RUNNING:
                    for row in self.q["items"]:
                        if row["state"]=="running":
                            row["state"]="paused"
                        if row["phase"]=="approved" and not self.q["options"]["apply"]:
                            row["phase"]="approval"
                    uncertain=any(pending_call(r) for r in self.q["items"])
                    self.q.update(state="paused",reason="reconcile" if uncertain else "interrupted")
                    self.save()

    def save(self):
        self.q["updated"]=int(time.time())
        self.db.save(self.q)

    def profile(self):
        path=self.base/"checks.json"
        self.need(path.resolve()==path and not path.is_symlink(),"profile")
        if not path.exists():
            return dict(checks=[CHECK],finish=[],autoApply=False,paths=[])
        self.need(path.is_file() and path.stat().st_size<=16000,"profile")
        p=json.loads(path.read_text(encoding="utf-8-sig"))
        self.need(isinstance(p,dict) and set(p)<={"checks","finish","autoApply","paths"},"profile")
        for key in ("checks","finish"):
            rows=p.setdefault(key,[])
            self.need(isinstance(rows,list) and len(rows)<=12,"profile")
            for argv in rows:
                self.need(isinstance(argv,list) and argv and all(isinstance(a,str) and a and "\0" not in a for a in argv),"profile")
                self.need(Path(argv[0]).is_absolute() and Path(argv[0]).is_file(),"profile")
                self.need(not Path(argv[0]).resolve().is_relative_to(self.f.root),"profile")
                for arg in argv:
                    self.f.guard(arg,2000)
        self.need(p["checks"] and type(p.setdefault("autoApply",False)) is bool,"profile")
        self.need(isinstance(p.setdefault("paths",[]),list) and all(isinstance(v,str) for v in p["paths"]),"profile")
        return p

    def card(self, key, custom=""):
        if custom:
            return dict(id="CUSTOM",group="ready",title=custom,chatKey=digest(["custom",custom]),source="custom")
        rows=[c for c in self.snapshot()["cards"] if c["id"]==key]
        self.need(len(rows)==1,"stale")
        return rows[0]

    def packet(self, c, opts):
        f=self.f
        settings=f.settings(c["chatKey"],c.get("scope",""))
        spec=copy.deepcopy(settings["config"])
        spec["retries"]=min(opts["retries"],spec["retries"])
        task="\n".join(str(c.get(k,"")) for k in ("id","title","scope","next","accept","detail")).strip()
        data=dict(config=spec,card=c["chatKey"],stamp=stamp(c),task=task,files=[],auto=True)
        self.need(all(n.get("memory","off")=="off" for n in spec["nodes"]),"scope")
        packet=f.packet(data,lambda *_:c,f.suggest(data))
        self.need(packet["editable"] or all(n["access"]!="edit" for n in spec["nodes"]),"files")
        return packet

    def options(self, data):
        opts={}
        for key,default,high in (("minutes",60,1440),("calls",24,500),("retries",2,5)):
            value=data.get(key,default)
            self.need(type(value) is int and (0 if key=="retries" else 1)<=value<=high)
            opts[key]=value
        for key in ("agents","skip","apply","finish"):
            value=data.get(key,False)
            self.need(type(value) is bool)
            opts[key]=value
        self.need(opts["agents"] or not (opts["apply"] or opts["finish"]),"scope")
        return opts

    def eligible(self,c):
        if c["group"] not in ("active","ready","review") and not (c["group"]=="waiting" and c.get("dependencyOnly")):
            return False
        return c.get("gate","").strip().casefold() in ("","-","—","없음","해당 없음","none","n/a")

    def blocked(self,c,done):
        return not self.eligible(c) or bool(set(self.task_ids(c.get("deps","")))-done)

    def plan(self,data,resume=False):
        q=self.q if resume else None
        if resume:
            self.need(q and q["state"]=="paused" and data.get("id")==q["id"],"stale")
            opts=q["options"]
            custom=q["custom"]
        else:
            self.need(not self.q or self.q["state"] in TERMINAL,"busy")
            opts=self.options(data)
            custom=self.f.guard(data.get("custom"),3000) if data.get("mode")=="custom" else ""
        profile=self.profile()
        self.need(not opts["apply"] or profile["autoApply"],"profile")
        self.need(not opts["finish"] or profile["finish"],"profile")
        target=self.target()
        if resume:
            self.need(target==q.get("target"),"branch")
        snap=self.snapshot()
        cards=snap["cards"]
        ids=([r["id"] for r in q["items"]] if q else ["CUSTOM"] if custom else
             select(cards,data.get("mode"),data.get("ids",[]),self.need))
        entries=[]
        vendors=set()
        for ix,key in enumerate(ids):
            old=q["items"][ix] if q else {}
            if old.get("state")=="done":
                entries.append(dict(old))
                continue
            matches=[c for c in cards if c["id"]==key] if not custom else [self.card(key,custom)]
            self.need(len(matches)==1,"range")
            c=matches[0]
            done=set(snap.get("verifiedDependencies",[]))
            blocked=self.blocked(c,done)
            row=dict(id=key,title=c["title"],state="waiting" if blocked else "ready",
                     deps=self.task_ids(c.get("deps","")),stamp=stamp(c),key="",nodes=[],files=[])
            if opts["agents"] and self.eligible(c) and old.get("phase") not in ("checks","finish","finishing"):
                p=self.packet(dict(c,group="ready") if c.get("dependencyOnly") else c,opts)
                row.update(key=p["key"],nodes=p["spec"]["nodes"],files=p["files"],task=p["task"],
                           guides=p["guides"],derived=p["derived"],inputs=p["original"])
                vendors.update(n["vendor"] for n in row["nodes"])
            if pending_call(old) or old.get("phase") in AMBIGUOUS or (old.get("phase")=="finish" and old.get("passed")):
                self.need(False,"reconcile")
            self.check_applied(old)
            if old and opts["agents"]:
                self.need(row["stamp"]==old["stamp"],"stale")
                if old.get("step") and old["phase"]=="nodes":
                    self.need(row["key"]==old["key"],"conflict")
            if old.get("checkpoint"):
                self.need(row["key"]==old["key"],"conflict")
            entries.append(row)
        self.need(sum(len(json.dumps(x,ensure_ascii=False)) for x in entries)<=1800000,"size")
        result=dict(items=entries,target=target,options=opts,custom=custom,profile=profile,vendors=sorted(vendors),
                    previous=q["revision"] if q else None)
        result["key"]=digest(result)
        return result

    def compact(self,plan,resume):
        rows=[]
        for ix,row in enumerate(plan["items"]):
            old=self.q["items"][ix] if resume else {}
            if old.get("state")=="done":
                rows.append(old)
                continue
            r={k:row[k] for k in ("id","title","stamp","key","deps","state")}
            r.update(phase="nodes" if plan["options"]["agents"] else "checks",passed=0)
            if plan["options"]["agents"]:
                r["pendingCall"]=False  # plan() already rejected unknown receipts.
            for k in ("phase","passed","checkpoint","applied","hashes","step","summary","checks","history"):
                if k in old:
                    r[k]=old[k]
            if r["phase"] in ("checks","finish"):
                r.update(phase="checks",passed=0)
            rows.append(r)
        return rows

    def status(self):
        if not self.q:
            return dict(state="idle",items=[])
        q=self.q
        out={k:v for k,v in q.items() if k not in ("items","custom","profileKey")}
        out["items"]=[{k:v for k,v in r.items() if k not in ("checkpoint","key","stamp")}
                      for r in q["items"]]
        for row in out["items"]:
            if pending_call(row):
                row["pendingCall"]=True
        return out

    def launch(self,plan,data,view,resume):
        f=self.f
        self.need(not f.active() and not f.chat.busy() and
                  not (f.job and f.job["state"] in ("paused","approval")),"busy")
        self.need(data.get("confirmed") is True and data.get("key")==plan["key"],"consent")
        self.need(data.get("includedOnly")==plan["vendors"],"consent")
        for row in plan["items"]:
            if row.get("nodes"):
                f.confirm(dict(data,includedOnly=sorted({n["vendor"] for n in row["nodes"]})),
                          dict(spec=dict(nodes=row["nodes"]),derived=row["derived"]))
        if resume:
            self.need(self.q["elapsed"]<plan["options"]["minutes"]*60,"budget")
            row=self.q["items"][self.q["index"]]
            if row["phase"]=="approval":
                self.need(data.get("approveEdits") is True,"consent")
        f.chat.prioritize_work()
        lease=f.lock_project()
        try:
            rows=self.compact(plan,resume)
            if not resume:
                self.q=dict(id=secrets.token_hex(16),options=plan["options"],custom=plan["custom"],
                            index=0,calls=0,elapsed=0)
            elif rows[self.q["index"]]["phase"]=="approval":
                rows[self.q["index"]]["phase"]="approved"
            self.q.update(items=rows,target=plan["target"],state="running",reason="",profileKey=digest(plan["profile"]))
            self.save()
            self.view=view
            self.signal=""
            self.tick=time.monotonic()
            self.until=self.tick+plan["options"]["minutes"]*60-self.q["elapsed"]
            self.thread=threading.Thread(target=self.run,args=(lease,),daemon=True)
            self.thread.start()
        except Exception:
            lease.close()
            self.thread=None
            raise

    def interrupt(self,action):
        if self.signal=="stop":
            return
        if self.signal=="now" and action!="stop":
            return
        self.signal=action
        self.q["state"]="stopping" if action=="stop" else "pausing"
        if action in ("stop","now"):
            if self.job:
                self.job["pause"]=True
                self.job["cancel"]=True
                if self.job.get("turn"):
                    self.job["turn"].cancel()
            if self.proc:
                self.f.api["stop_process"](self.proc)

    def handle(self,data,view):
        action=data["action"][6:]
        with self.lock:
            self.need(not self.f.closed and self.f.alive(view) and self.f.view_epochs.get(view,0) is not None,"offline")
            self.load()
            if action=="status":
                return self.status()
            if action in ("pause","now","stop","after","discard"):
                self.need(self.q and self.q["id"]==data.get("id"),"stale")
                if self.busy():
                    self.need(action!="discard","busy")
                    self.interrupt(action)
                else:
                    self.need(action in ("stop","discard") and self.q["state"] in ("paused","stopped"),"stale")
                    if action=="discard":
                        for r in self.q["items"]:
                            r.pop("checkpoint",None)
                        self.q["custom"]=""
                    self.q.update(state="discarded" if action=="discard" else "stopped",reason=action)
                self.save()
                return self.status()
            self.need(action in ("preview","start","resume") and not self.busy(),"busy")
            resume=action=="resume" or (action=="preview" and bool(data.get("id")))
            plan=self.plan(data,resume)
            if resume:
                row=self.q["items"][self.q["index"]]
                if row["phase"]=="approval":
                    j=self.restore(row)
                    plan["diff"]=self.f.diff(j)
                    plan["key"]=digest([plan["key"],plan["diff"]])
            if action=="preview":
                return plan
            self.launch(plan,data,view,resume)
            return self.status()

    def boundary(self):
        self.need(not self.f.closed and self.f.alive(self.view),"offline")
        self.need(self.signal in ("","after"),"pause")
        now=time.monotonic()
        self.q["elapsed"]+=now-self.tick
        self.tick=now
        self.need(now<self.until,"budget")

    def restore(self,row):
        c=self.card(row["id"],self.q["custom"])
        self.need(stamp(c)==row["stamp"],"stale")
        if c.get("dependencyOnly"):
            c=dict(c,group="ready")
        j=self.packet(c,self.q["options"])
        self.need(j["key"]==row["key"],"conflict")
        def current(key,expected):
            latest=self.card(row["id"],self.q["custom"])
            self.verify_target()
            return stamp(latest)==expected and not self.blocked(latest,self.eligible_done())
        j.update(current=current,state="running",cancel=False,pause=False,view="",index=0,calls=0,
                 retries=0,turn=None,usage={},feedback="",log=[],checks=[],recovery=[],applied=[])
        cp=copy.deepcopy(row.get("checkpoint",{}))
        for k in CHECKPOINT:
            if k in cp:
                j[k]=cp[k]
        for path,value in cp.get("changed",{}).items():
            self.need(path in j["editable"],"scope")
            j["work"][path]=self.f.guard(value,32000)
        return j

    def eligible_done(self):
        # Check-only runs never satisfy implementation prerequisites.
        snap=self.snapshot()
        cards=snap["cards"]
        done=set(snap.get("verifiedDependencies",[]))
        for row in self.q["items"]:
            if row["state"]!="done" or not row.get("applied"):
                continue
            if any(row["id"] in item["deps"] for item in self.q["items"] if item["state"]!="done"):
                self.check_applied(row)
            if any(c["id"]==row["id"] and stamp(c)==row["stamp"] and
                   (c["group"] in ("active","ready","review") or c.get("dependencyOnly")) for c in cards):
                done.add(row["id"])
        return done

    def workflow(self,row):
        f=self.f
        j=self.restore(row)
        while row["phase"]=="nodes":
            with self.lock:
                self.boundary()
                f.check_files(j)
                self.need(self.q["calls"]<self.q["options"]["calls"],"budget")
                node=j["spec"]["nodes"][j["index"]]
                self.need(time.monotonic()>=f.chat.retry_at.get(node["vendor"],0),"cooldown")
                self.q["calls"]+=1
                row["step"]=node["kind"]+" · "+node["vendor"]+" / "+node["model"]
                self.job=j
                # A lost process cannot tell whether a provider already accepted the request.
                row["pendingCall"]=True
                self.save()
            try:
                result=f.step(j,node)
            except f.deny as exc:
                with self.lock:
                    if str(exc) in ("quota","login","cooldown"):
                        row["pendingCall"]=False
                    if len(j["log"])>len(row.get("history",[])) and not j["cancel"]:
                        row.update(history=copy.deepcopy(j["log"]),summary=j["log"][-1]["summary"])
                if str(exc) in ("quota","timeout","login","failed"):
                    f.chat.retry_at[node["vendor"]]=time.monotonic()+60
                raise
            with self.lock:
                self.job=None
                if result=="paused":  # step exited before starting the turn
                    row["pendingCall"]=False
                    raise f.deny("pause")
                cp={k:copy.deepcopy(j[k]) for k in CHECKPOINT if k in j}
                cp["changed"]={p:j["work"][p] for p in j["editable"] if j["work"][p]!=j["original"][p]}
                row.update(checkpoint=cp,summary=j["log"][-1]["summary"],history=cp["log"])
                row["pendingCall"]=False
                if result=="approval":
                    row["phase"]="approved" if self.q["options"]["apply"] else "approval"
                elif result=="complete":
                    row.pop("checkpoint",None)
                    row["phase"]="checks"
                self.save()
        if row["phase"]=="approval":
            raise f.deny("approval")
        if row["phase"]=="approved":
            with self.lock:
                self.boundary()
                profile=self.profile()
                self.need(digest(profile)==self.q["profileKey"],"profile")
                if self.q["options"]["apply"]:
                    self.need(set(row["checkpoint"]["changed"])<=set(profile["paths"]),"scope")
                row["phase"]="applying"
                self.save()
                j["state"]="approval"
                f.apply(j,dict(apply=True,diffKey=digest(f.diff(j))),leased=True)
                if j["state"]!="applied":
                    row.update(applied=list(j["applied"]),recovery=list(j["recovery"]))
                    row["phase"]="partial" if j["state"]=="partial" else "approval"
                    raise f.deny(j["error"] or "apply")
                row["hashes"]=j["hashes"]
                self.check_applied(row)
                # Advance the shared file guard only across a verified, approved write.
                for earlier in self.q["items"]:
                    if earlier["state"]!="done":
                        continue
                    guard=earlier.get("hashes",{})
                    for path in guard.keys() & row["hashes"].keys():
                        before=j["raw"][path]
                        if before is not None and hashlib.sha256(before).hexdigest()==guard[path]:
                            guard[path]=row["hashes"][path]
                row.update(applied=list(j["applied"]),phase="checks")
                row.pop("checkpoint",None)
                self.save()

    def commands(self,row,kind):
        profile=self.profile()
        self.need(digest(profile)==self.q["profileKey"],"profile")
        commands=profile[kind]
        for ix,argv in enumerate(commands):
            if ix<row["passed"]:
                continue
            with self.lock:
                self.boundary()
                self.verify_target()
                self.check_applied(row)
                card=self.card(row["id"],self.q["custom"])
                self.need(stamp(card)==row["stamp"],"stale")
                self.need(not self.blocked(card,self.eligible_done()),"gate")
                self.need(digest(self.profile())==self.q["profileKey"],"profile")
                row.update(step=kind+" "+str(ix+1),phase="finishing" if kind=="finish" else "checks")
                self.save()
                env={k:v for k,v in os.environ.items() if k.upper() in
                     ("PATH","HOME","USERPROFILE","SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","PATHEXT","COMSPEC",
                      "APPDATA","LOCALAPPDATA","PROGRAMFILES","PROGRAMDATA","LANG","LC_ALL","LD_LIBRARY_PATH")}
                env.update(DOCS_CANON_TASK_ID=row["id"],DOCS_CANON_RUN=self.q["id"],DOCS_CANON_NO_BOARD="1",
                           GIT_TERMINAL_PROMPT="0",GCM_INTERACTIVE="Never",CI="true")
                self.proc=subprocess.Popen(argv,cwd=self.f.root,shell=False,env=env,
                        start_new_session=os.name!="nt",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            code=self.proc.wait()
            with self.lock:
                self.proc=None
                row.setdefault("checks",[]).append([kind,ix+1,code])
                row["checks"]=row["checks"][-100:]
                self.need(code==0,"verification" if kind=="checks" else "reconcile")
                self.check_applied(row)
                if kind=="finish":
                    # A reviewed finalizer may commit on this branch.
                    current=self.target()
                    self.need(current["branch"]==self.q["target"]["branch"],"branch")
                    self.q["target"]=current
                else:
                    self.verify_target()
                row["passed"]=ix+1
                row["phase"]=kind
                if kind=="finish" and ix+1==len(commands):
                    row.update(state="done",phase="done",step="")
                    row.pop("checkpoint",None)
                self.save()

    def execute(self,row):
        self.need(digest(self.profile())==self.q["profileKey"],"profile")
        self.verify_target()
        if row["phase"] in ("nodes","approval","approved"):
            self.workflow(row)
        if row["phase"]=="checks":
            self.commands(row,"checks")
            if self.q["options"]["finish"]:
                with self.lock:
                    row.update(phase="finish",passed=0)
                    self.save()
        if row["phase"]=="finish":
            self.commands(row,"finish")
            return
        with self.lock:
            self.boundary()
            row.update(state="done",phase="done",step="")
            row.pop("checkpoint",None)
            self.save()

    def run(self,lease):
        state="paused"
        reason="storage"
        timer=threading.Timer(max(.01,self.until-time.monotonic()),self.timeout)
        timer.daemon=True
        timer.start()
        try:
            while True:
                with self.lock:
                    if all(r["state"]=="done" for r in self.q["items"]):
                        state,reason="complete",""
                        break
                    self.boundary()
                    if self.signal=="after" and self.q["items"][self.q["index"]]["state"]=="done":
                        reason="after"
                        break
                    done=self.eligible_done()
                    for ix,r in enumerate(self.q["items"]):
                        if r["state"]=="done":
                            continue
                        self.q["index"]=ix
                        c=self.card(r["id"],self.q["custom"])
                        self.need(stamp(c)==r["stamp"],"stale")
                        if self.blocked(c,done):
                            r["state"]="waiting"
                            self.need(self.q["options"]["skip"],"gate")
                            continue
                        row=r
                        row["state"]="running"
                        self.save()
                        break
                    else:
                        raise self.f.deny("gate")
                self.execute(row)
        except self.f.deny as exc:
            reason=str(exc)
            if not self.f.retryable(reason) and reason not in ("stale","conflict"):
                state="stopped"
        except (OSError,ValueError,sqlite3.Error,STORE["JournalError"],KeyError,IndexError):
            reason="storage"
        finally:
            timer.cancel()
            with self.lock:
                self.q["elapsed"]+=time.monotonic()-self.tick
                if self.signal=="stop":
                    state,reason="stopped","stop"
                elif self.signal=="now":
                    state="paused"
                    reason="budget" if time.monotonic()>=self.until else "now"
                row=self.q["items"][self.q["index"]]
                if row["state"]=="running":
                    row["state"]="stopped" if state=="stopped" else "paused"
                if row["phase"]=="approved" and not self.q["options"]["apply"]:
                    row["phase"]="approval"
                self.q.update(state=state,reason=reason)
                try:
                    self.save()
                finally:
                    self.job=self.proc=self.thread=None
                    lease.close()

    def timeout(self):
        with self.lock:
            if self.busy() and self.until<=time.monotonic():
                self.interrupt("now")

    def away(self,view):
        if self.view==view and self.busy() and self.signal!="stop":
            self.interrupt("now")

    def shutdown(self):
        with self.lock:
            thread=self.thread
            if thread:
                self.interrupt("now")
        if thread:
            thread.join(timeout=5)
