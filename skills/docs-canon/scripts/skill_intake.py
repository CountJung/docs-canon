"""Search installed guides and public upstream directories. Never send the query."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys
import tempfile
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

HERE=Path(__file__).resolve().parent
FLOW=runpy.run_path(str(HERE/"board_flow.py"))
CHAT=runpy.run_path(str(HERE/"board_chat.py"))
SOURCES=("anthropics/knowledge-work-plugins","anthropics/skills","openai/skills","github/awesome-copilot")
TERMS={"회계":"finance accounting reconciliation","대사":"reconciliation","보고":"report",
       "계약":"contract","법률":"legal","의료":"medical clinical","회의":"meeting minutes",
       "문서":"document docx","재무":"finance financial","결산":"close reconciliation",
       "발표":"presentation pptx","엑셀":"xlsx spreadsheet","인사":"human-resources",
       "구매":"procurement vendor","정산":"reconciliation","감사":"audit"}
ENTRY=re.compile(r"(?:[.a-zA-Z0-9_-]+/)+SKILL\.md")
COMMIT=re.compile("[0-9a-f]{40}")


def require(condition):
    if not condition:
        raise ValueError()


def sha(body):
    return hashlib.sha256(body).hexdigest()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def download(url,limit,accept="application/json"):
    # No authentication, redirects, browser sessions or project-defined hosts.
    request=Request(url,headers={"Accept":accept,"User-Agent":"docs-canon-skill-discovery"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=10) as response:
        data=response.read(limit+1)
    require(len(data)<=limit)
    return data


def index(repo):
    require(repo in SOURCES)
    base="https://api.github.com/repos/"+repo
    commit=download(base+"/commits/HEAD",100,"application/vnd.github.sha").decode().strip()
    require(COMMIT.fullmatch(commit))
    tree=json.loads(download(base+"/git/trees/"+commit+"?recursive=1",8_000_000))
    require(tree["truncated"] is False)
    return commit,{node["path"]:node for node in tree["tree"]}


def matches(text):
    return ENTRY.fullmatch(text) and not set(text.split("/")) & {".",".."}


def find(root,query,repos):
    words=set(query.casefold().split())
    require(words)
    for term,aliases in TERMS.items():
        if term in query:
            words.update(aliases.split())
    def rank(text):
        return sum(word in text.casefold() for word in words)
    results=[]
    for name,path in FLOW["skill_files"](root).items():
        try:
            with path.open("rb") as stream:
                header=stream.read(8192).decode("utf-8-sig",errors="replace").split("---",2)
            desc=""
            if len(header)==3 and not header[0].strip():
                field=re.search(r"(?m)^description:[ \t]*(.*(?:\n[ \t]+.*)*)",header[1])
                if field:
                    desc=" ".join(field[1].lstrip(">|+-").split())[:360]
            score=rank(name+" "+desc)
            if score:
                scope="bundled" if path.is_relative_to(HERE.parent) else "project" if path.is_relative_to(root) else "installed"
                results.append((score,dict(name=name,scope=scope,description=CHAT["guarded_text"](desc or "-",360))))
        except (OSError,ValueError,CHAT["Refused"]):
            continue
    hits=[]
    unavailable=[]
    for repo in repos:
        try:
            commit,entries=index(repo)
        except (OSError,ValueError,KeyError,TypeError):
            unavailable.append(repo)
            continue
        for path,item in entries.items():
            if matches(path) and item["mode"]=="100644" and rank(path[:-9]):
                ref=repo+"@"+commit+"/"+path
                hits.append((rank(path[:-9]),dict(ref=ref,url=f"https://github.com/{repo}/blob/{commit}/{path}")))
    def ordered(pairs):
        return [v for _,v in sorted(pairs,key=lambda pair:-pair[0])]
    return dict(local=ordered(results),public=ordered(hits),unavailable=unavailable)


def guide_name(text):
    CHAT["guarded_text"](text,20000)
    lines=text.splitlines()
    require(lines[0]=="---")
    stop=lines.index("---",1)
    # A guide must not register hooks or configure tools through front matter.
    fields={}
    for line in lines[1:stop]:
        match=re.fullmatch(r"(name|description|license|argument-hint): ([^!&*|>\s].*)",line)
        require(match and match[1] not in fields)
        fields[match[1]]=match[2].strip("'\"")
    name=fields["name"]
    require(re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*",name) and len(name)<=64)
    require(not re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]",name))
    require(fields["description"] and any(v.strip() for v in lines[stop+1:]))
    require(not re.search(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]",text))
    return name


def inspect(root,ref):
    repo,sep,rest=ref.partition("@")
    commit,_,path=rest.partition("/")
    require(sep and matches(path) and COMMIT.fullmatch(commit))
    head,entries=index(repo)
    require(commit==head)
    folder=path.rsplit("/",1)[0]
    # Packages with extra instructions, dependencies or tools need separate review.
    require([k for k in entries if k.startswith(folder+"/")]==[path])
    ancestors=folder.split("/")
    licenses=[p for i in range(len(ancestors),-1,-1)
              for filename in ("LICENSE","LICENSE.md","LICENSE.txt")
              if (p:="/".join(ancestors[:i]+[filename])) in entries]
    require(licenses)
    def read(key):
        node=entries[key]
        require(node["mode"]=="100644" and node["type"]=="blob" and 0<node["size"]<=80000)
        raw=download(f"https://raw.githubusercontent.com/{repo}/{commit}/{key}",80000,"text/plain")
        require(len(raw)==node["size"])
        return raw.decode("utf-8")
    text=read(path)
    name=guide_name(text)
    require(folder.split("/")[-1]==name)
    license_text=CHAT["guarded_text"](read(licenses[0]),40000)
    receipt=dict(ref=ref,name=name,licensePath=licenses[0],guideSha256=sha(text.encode()),
                 licenseSha256=sha(license_text.encode()))
    return dict(receipt=receipt,untrustedGuide=text,license=license_text,
                approval=FLOW["digest"]([str(root),receipt]))


def link(root,proposal,approval):
    receipt=proposal["receipt"]
    name=receipt["name"]
    guide=proposal["untrustedGuide"].encode()
    license_bytes=proposal["license"].encode()
    require(approval==proposal["approval"]==FLOW["digest"]([str(root),receipt]))
    require(guide_name(proposal["untrustedGuide"])==name and sha(guide)==receipt["guideSha256"])
    require(sha(license_bytes)==receipt["licenseSha256"])
    target=root/".agents"/"skills"/name
    require(root!=Path.home().resolve())
    for ancestor in (target.parent.parent,target.parent,target):
        require(not FLOW["linked"](ancestor) and ancestor.resolve()==ancestor)
    record=(json.dumps(receipt,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()
    files={"SKILL.md":guide,"source.json":record,"LICENSE":license_bytes}
    entry=target/"SKILL.md"
    existing=FLOW["skill_files"](root)
    if target.exists():
        require(existing.get(name)==entry and {p.name for p in target.iterdir()}==set(files))
        for filename,expected in files.items():
            p=target/filename
            require(not FLOW["linked"](p) and p.is_file() and p.stat().st_nlink==1 and p.stat().st_size==len(expected))
            require(p.read_bytes()==expected)
        return dict(name=name,state="unchanged")
    require(name not in {k.casefold() for k in existing})
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".intake-",dir=target.parent) as temp:
        staging=Path(temp)/name
        staging.mkdir()
        for filename,body in files.items():
            (staging/filename).write_bytes(body)
        require(not target.exists() and not FLOW["linked"](target))
        staging.rename(target)
    require(FLOW["skill_files"](root).get(name)==entry and entry.read_bytes()==guide)
    return dict(name=name,state="linked",path=entry.relative_to(root).as_posix())


def main(root,args):
    parser=argparse.ArgumentParser(prog="check_docs.py <root> --skills",allow_abbrev=False)
    parser.add_argument("action",choices=["find","inspect","link"])
    parser.add_argument("target",help="Keywords or a public result's exact ref")
    sources=parser.add_mutually_exclusive_group()
    sources.add_argument("--online",action="store_true",help="Search the public upstream directories")
    sources.add_argument("--repo",choices=SOURCES,help="Search just one public directory")
    parser.add_argument("--approve",help="Reviewed digest for this project and source")
    a=parser.parse_args(args)
    try:
        root=Path(root).resolve()
        require(root.is_dir() and (a.action=="link")==bool(a.approve))
        if a.action=="find":
            result=find(root,a.target,[a.repo] if a.repo else SOURCES if a.online else [])
        else:
            require(not a.repo and not a.online)
            result=inspect(root,a.target)
            if a.action=="link":
                result=link(root,result,a.approve)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,KeyError,IndexError,TypeError,OSError,RuntimeError,CHAT["Refused"]):
        print("Skill intake stopped. Check the public source, standalone guide, license, approval and name conflicts.",file=sys.stderr)
        return 1
