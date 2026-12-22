"""Search installed guides and public upstream directories. Never send the query."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import tempfile
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

HERE=Path(__file__).resolve().parent
FLOW=runpy.run_path(str(HERE/"board_flow.py"))
CHAT=runpy.run_path(str(HERE/"board_chat.py"))
REVIEW=runpy.run_path(str(HERE/"skill_review.py"))
OFFICIAL=("anthropics/knowledge-work-plugins","anthropics/skills","openai/skills")
SOURCES=OFFICIAL+("github/awesome-copilot",)
# Explicit verification only. These catalogs never participate in discovery.
BOOKS=("https://skillbook.count-sungjin.chatgpt.site","https://web.countjung.synology.me")
UUID=r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
BOOK_PATH=re.compile(r"/api/download\?id=("+UUID+r")&versionId=("+UUID+r")")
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


def redact(text):
    """Do not repeat something that looks like a credential in a report."""
    try:
        return CHAT["guarded_text"](text,400)
    except CHAT["Refused"]:
        return "[redacted]"


class Undecided(ValueError):
    pass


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
                hits.append((rank(path[:-9]),dict(ref=ref,candidateOnly=repo not in OFFICIAL,url=f"https://github.com/{repo}/blob/{commit}/{path}")))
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
    REVIEW["readable"](text,"SKILL.md")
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
    # Older license texts can start with a BOM or contain page breaks.
    REVIEW["readable"](license_text.removeprefix("\ufeff").replace("\f"," "),licenses[0])
    check=REVIEW["summary"](REVIEW["scan"]("SKILL.md",text,redact))
    receipt=dict(ref=ref,name=name,review=dict(verdict=check["verdict"],findings=len(check["findings"])),licensePath=licenses[0],guideSha256=sha(text.encode()),
                 licenseSha256=sha(license_text.encode()))
    result=dict(receipt=receipt,review=check,untrustedGuide=text,license=license_text,
                candidateOnly=repo not in OFFICIAL)
    if repo in OFFICIAL and check["verdict"]!="reject":
        result["approval"]=FLOW["digest"]([str(root),receipt])
    return result


def verify_book(url,archive):
    """Check a selected release against its public record. No extraction or approval."""
    site=next((base for base in BOOKS if url.startswith(base+"/")),None)
    require(site)
    match=BOOK_PATH.fullmatch(url[len(site):])
    require(match)
    # Reject network and device names before probing the filesystem.
    require(not str(archive).replace("\\","/").startswith("//"))
    path=Path(archive).absolute()
    if sys.platform=="win32":
        import ctypes
        require(re.fullmatch(r"[A-Za-z]:",path.drive) and ":" not in str(path)[2:])
        require(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2,3,5,6))
    for part in [*reversed(path.parents),path]:
        info=part.lstat()
        require(not stat.S_ISLNK(info.st_mode))
        if sys.platform=="win32":
            require(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(stat.S_ISREG(info.st_mode) and info.st_size>0)
    # Hash the checked file before any network wait. Never reopen it by name.
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        current=os.fstat(stream.fileno())
        require(os.path.samestat(info,current) and stat.S_ISREG(current.st_mode))
        for chunk in iter(lambda:stream.read(131072),b""):
            digest.update(chunk)
        require(stream.tell()==current.st_size)
    catalog=json.loads(download(site+"/api/catalog",16_000_000))
    row,=[r for r in catalog["skills"] if (r["id"],r["versionId"])==match.groups()]
    require(row["publishedAt"] and row["version"] and row["author"] and row["license"])
    require(row["sizeBytes"]==current.st_size and digest.hexdigest()==row["sha256"])
    return dict(url=url,version=row["version"],author=row["author"],license=row["license"],
                sha256=digest.hexdigest(),state="checksum-matched",reviewRequired=True)


def link(root,proposal,approval,accepted=False):
    receipt=proposal["receipt"]
    verdict=receipt["review"]["verdict"]
    if verdict=="reject" or (verdict!="no-findings" and not accepted):
        raise Undecided()
    require(receipt["ref"].partition("@")[0] in OFFICIAL)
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
            require(not FLOW["linked"](p) and p.is_file() and p.stat().st_nlink==1 and p.stat().st_size<=80000)
            body=p.read_bytes()
            if filename=="source.json":
                # Review rules change between versions. The source and its hashes identify the guide.
                body,expected=({k:v for k,v in json.loads(raw).items() if k!="review"} for raw in (body,expected))
            require(body==expected)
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
    parser.add_argument("action",choices=["find","inspect","link","review","verify-book"])
    parser.add_argument("target",help="Keywords, exact public ref, local path to review or pinned SkillBook download URL")
    sources=parser.add_mutually_exclusive_group()
    sources.add_argument("--online",action="store_true",help="Search the public upstream directories")
    sources.add_argument("--repo",choices=SOURCES,help="Search just one public directory")
    parser.add_argument("--archive",help="Local file to check against a specific published SkillBook version")
    parser.add_argument("--approve",help="Reviewed digest for this project and source")
    parser.add_argument("--accept-findings",action="store_true",help="Link after the user decided on the listed findings")
    a=parser.parse_args(args)
    try:
        root=Path(root).resolve()
        require(root.is_dir() and (a.action=="link")==bool(a.approve))
        require((a.action=="verify-book")==bool(a.archive))
        require(a.action=="link" or not a.accept_findings)
        if a.action=="review":
            # Opening a network path could send this account's credentials.
            require(not a.repo and not a.online and not a.target.replace("\\","/").startswith("//"))
            result=REVIEW["review"](a.target,redact)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0 if result["verdict"]=="no-findings" else 2
        if a.action=="verify-book":
            require(not a.repo and not a.online)
            result=verify_book(a.target,a.archive)
        elif a.action=="find":
            result=find(root,a.target,[a.repo] if a.repo else SOURCES if a.online else [])
        else:
            require(not a.repo and not a.online)
            if a.action=="link":
                require(a.target.partition("@")[0] in OFFICIAL)
            result=inspect(root,a.target)
            if a.action=="link":
                result=link(root,result,a.approve,a.accept_findings)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except Undecided:
        print("Skill intake stopped. Show the review findings to the user. Rejected guides cannot be linked. "
              "For other findings, add --accept-findings only after the user approves them.",file=sys.stderr)
        return 1
    except REVIEW["Hidden"] as exc:
        print("Skill intake stopped. Hidden character in",exc,file=sys.stderr)
        return 1
    except (ValueError,KeyError,IndexError,TypeError,OSError,RuntimeError,CHAT["Refused"]):
        print("Skill intake stopped. Check the official source, published checksum, standalone guide, license, approval and name conflicts.",file=sys.stderr)
        return 1
