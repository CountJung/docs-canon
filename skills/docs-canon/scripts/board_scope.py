"""Project-only browsing and explicit, step-specific sharing for the board."""
import hashlib
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import time

IMAGE = runpy.run_path(str(Path(__file__).with_name("board_images.py")))
PURPOSES = ("reference", "original", "current", "error")
GUIDANCE = {
    "plan": "Identify the task ID, goal, dependencies, allowed changes, approval boundaries, acceptance criteria and required evidence. Give a concrete ordered plan. If context or authorization is missing, stop with blocked or needs-user.",
    "work": "Implement only the assigned task. Preserve existing work and report required checks and documentation changes.",
    "review": "Check the assigned scope against requirements, permissions and evidence. Identify omissions and actionable rework.",
    "verify": "Check acceptance criteria against actual evidence. Distinguish simulations from production evidence. Block if evidence is missing.",
    "report": "Summarize completed work, verification evidence, gaps, next action and owner. Do not mark unverified work done."
}


# A role-specific Humanize adapter. Never transmit local writing samples or change the response schema.
WRITING = ("Humanize document prose only. Respect requests for verbatim output. Write in the reader's "
           "language and register. Lead with the decision or request. Use concrete verbs and remove "
           "stock phrasing. Preserve uncertainty, negation, dates, units, amounts, citations, obligations, "
           "medical terms and named entities exactly. Never invent details, experiences or evidence. "
           "Do not rewrite quotes, clauses, source records, code, formulas, tables, identifiers or required "
           "formats. Recheck the draft against the inputs. Keep the required JSON response.")


def guidance(node):
    return ("docs-canon · "+node["kind"]+" only. No skill acquisition, initialization, board launch, command, "
            "delegation, commit or approval. "+GUIDANCE[node["kind"]])


class Sharing:
    def ignored(self,names):
        if not names or not any((p/".git").exists() for p in (self.root,*self.root.parents)):
            return set()
        result=subprocess.run(["git","--no-optional-locks","-c","core.fsmonitor=false","check-ignore",
                               "--no-index","-z","--stdin"],cwd=self.root,input=os.fsencode("\0".join(names)+"\0"),
                              capture_output=True,timeout=5,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self.need(result.returncode in (0,1),"path")
        return {os.fsdecode(v) for v in result.stdout.split(b"\0") if v}

    def browse(self,data,*,rank=None):
        name=data.get("folder","")
        self.need(isinstance(name,str),"path")
        folder=self.safe_path(name,folder=True) if name else self.root
        self.need(folder.is_dir() and not self.ignored([name] if name else []),"path")
        query=self.text(data.get("query",""),120).strip().casefold()
        offset=data.get("offset",0)
        self.need(type(offset) is int and 0<=offset<=10000)
        results=[]
        queue=[folder]
        inspected=0
        while queue and inspected<10000 and (rank or len(results)<=offset+120):
            # Filter a whole breadth of directories per Git invocation. Do not
            # descend into ignored subtrees or spawn one process per folder.
            batch={}
            level,queue=queue,[]
            for base in level:
                if inspected>=10000:
                    break
                if base!=self.root:
                    self.safe_path(base.relative_to(self.root).as_posix(),folder=True)
                try:
                    entries=os.scandir(base)
                except (FileNotFoundError,PermissionError):
                    if base==folder:
                        raise self.deny("path") from None
                    continue
                with entries:
                    for entry in entries:
                        if inspected>=10000:
                            break
                        inspected+=1
                        child=Path(entry.path)
                        rel=child.relative_to(self.root).as_posix()
                        try:
                            is_dir=entry.is_dir(follow_symlinks=False)
                            if not is_dir and not entry.is_file(follow_symlinks=False):
                                continue
                            self.safe_path(rel,folder=is_dir)
                            if not is_dir and child.lstat().st_nlink!=1:
                                continue
                            batch[rel]=is_dir
                        except (self.deny,OSError,ValueError):
                            continue
            skip=self.ignored(list(batch))
            for key in sorted(batch,key=lambda k:(not batch[k],k.casefold())):
                if key in skip:
                    continue
                if (query or rank) and batch[key]:
                    queue.append(self.root/key)
                if rank:
                    if not batch[key]:
                        score=rank(key)
                        if score:
                            results.append((-score,key))
                elif not query or query in key.casefold():
                    results.append(dict(name=key,folder=batch[key]))
        if rank:
            return [key for _,key in sorted(results)]
        return dict(items=results[offset:offset+120],more=len(results)>offset+120,
                    limited=inspected>=10000)

    def candidates(self,task,listed,spec,limit,budget):
        """Rank names locally. Never grant extra rights on a user-selected path."""
        remaining=limit-len(listed)
        if remaining<=0:
            return []
        reserved={r["name"].casefold() for r in listed}
        query=task.casefold().replace("\\","/")
        words=set(re.findall(r"[^\W_]{3,}",query))
        words-=set(("the and for this with you task tasks project docs src test tests todo status history readme "
                    "board user work file files code main index data next ready owner evidence updated scope "
                    "review current document changes local branch instructions approval source pending action").split())
        def rank(name):
            if name.casefold() in reserved:
                return 0
            path=Path(name.casefold())
            if name.casefold() in query:
                return 100
            if path.name in query:
                return 80
            tokens=set(re.findall(r"[^\W_]{3,}",path.stem))
            return len(tokens & words)
        candidates=self.browse({},rank=rank)
        # A specific new path in the request can be prepared as an empty draft.
        # No directory creation, guessing a target, or writing during preview.
        for clause in re.split(r"[\n,;!?]|[.](?=\s|$)",task.replace("\\","/"))[:120]:
            if not re.search(r"(?i)\b(?:add|create|new)\b|생성|추가|새 파일",clause):
                continue
            paths=re.findall(r"(?<![\w./:-])(?:[\w-]+/)*[\w.-]+\.\w+(?![\w./-])",clause)
            # Multiple names in one clause are ambiguous (e.g. create X from Y).
            if len(paths)!=1:
                continue
            name=paths[0]
            if (name.casefold() not in reserved and name not in candidates
                    and not any(Path(k).name.casefold()==name.casefold() for k in candidates)):
                candidates.append(name)
        access={n["id"]:n["access"] for n in spec["nodes"]}
        edit="edit" in access.values()
        extra=[]
        for name in candidates[:24]:
            if name.casefold() in reserved:
                continue
            row=dict(name=name,edit=edit,access=access)
            try:
                _,text,_=self.inventory([row])
            except (self.deny,OSError,UnicodeError):
                continue
            size=len(text[name])
            if size>budget:
                continue
            budget-=size
            reserved.add(name.casefold())
            extra.append(row)
            if len(extra)>=min(remaining,6):
                break
        return extra

    def upload(self,session,data):
        now=time.monotonic()
        self.uploads={k:v for k,v in self.uploads.items() if now-v[0]<600}
        session_items=[k for k,v in self.uploads.items() if v[1]==session]
        self.need(isinstance(data.get("data"),str),"image")
        try:
            raw=IMAGE["decode"](data["data"])
        except ValueError:
            raise self.deny("image") from None
        key=hashlib.sha256(raw).hexdigest()
        encoded=data["data"].partition(",")[2]
        byte_count=len(encoded)//4*3-(len(encoded)-len(encoded.rstrip("=")))
        for token in session_items:
            if self.uploads[token][2]==key:
                self.uploads[token]=(now,session,key,raw,byte_count)
                return dict(token=token)
        while len(session_items)>=4:
            del self.uploads[session_items.pop(0)]
        self.need(len(self.uploads)<16,"size")
        token=secrets.token_hex(24)
        self.uploads[token]=(now,session,key,raw,byte_count)
        return dict(token=token)

    def grants(self,data,spec):
        nodes={n["id"]:n for n in spec["nodes"]}
        readers={k:[] for k in nodes}
        writers={k:[] for k in nodes}
        media={k:[] for k in nodes}
        for row in data["files"]:
            access=row.get("access")
            self.need(isinstance(access,dict) and access and set(access)<=nodes.keys(),"scope")
            self.need(row["edit"]==("edit" in access.values()),"scope")
            for k,right in access.items():
                self.need(right in ("read","edit"),"scope")
                readers[k].append(row["name"])
                if right=="edit":
                    self.need(nodes[k]["access"]=="edit","scope")
                    writers[k].append(row["name"])
        images=data.get("images",[])
        self.need(isinstance(images,list) and len(images)<=4,"image")
        assets={}
        byte_count=0
        for img in images:
            self.need(isinstance(img,dict) and set(img)=={"token","purpose","nodes"},"image")
            ids=img["nodes"]
            self.need(isinstance(ids,list) and ids and all(isinstance(x,str) for x in ids)
                      and len(set(ids))==len(ids) and set(ids)<=nodes.keys(),"scope")
            self.need(img["purpose"] in PURPOSES and isinstance(img["token"],str),"image")
            item=self.uploads.get(img["token"])
            self.need(item and item[1]==data["session"] and time.monotonic()-item[0]<600,"expired")
            key=item[2]
            self.need(key not in assets,"image")
            assets[key]=item[3]
            byte_count+=item[4]
            for k in ids:
                self.need(IMAGE["supports"](nodes[k]["vendor"],nodes[k]["model"]),"vision")
                media[k].append(dict(key=key,purpose=img["purpose"]))
        self.need(byte_count<=5*1024*1024,"size")
        rights={k:dict(files=readers[k],writable=writers[k],images=media[k]) for k in nodes}
        return rights,assets

    @staticmethod
    def audience(j,source,target):
        a,b=j["rights"][source],j["rights"][target]
        return set(a["files"])<=set(b["files"]) and {x["key"] for x in a["images"]}<={x["key"] for x in b["images"]}
