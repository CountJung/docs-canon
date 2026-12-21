"""Project-only browsing and explicit, step-specific sharing for the board."""
import hashlib
import os
from pathlib import Path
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


def guidance(node):
    return ("docs-canon · "+node["kind"]+" only. No initialization, board launch, command, "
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

    def browse(self,data):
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
        while queue and inspected<10000 and len(results)<=offset+120:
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
                if query and batch[key]:
                    queue.append(self.root/key)
                if not query or query in key.casefold():
                    results.append(dict(name=key,folder=batch[key]))
        return dict(items=results[offset:offset+120],more=len(results)>offset+120,
                    limited=inspected>=10000)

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
        for k,n in nodes.items():
            self.need(n["access"]!="edit" or writers[k],"scope")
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
