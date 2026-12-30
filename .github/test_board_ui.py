"""Real loopback UI with synthetic files. Check read-only controls and app exchanges. No provider access."""
import json
import re
from datetime import date
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from verify_release import ROOT, PYTHON, isolated_env

SCRIPTS = ROOT / "skills/docs-canon/scripts"


def prevent_delivery(page, errors):
    def block_delivery(route):
        payload=route.request.post_data_json
        if (payload.get("action")=="usage" and payload.get("vendor")!="claude") or payload.get("action") in ("send", "relay", "flow-start", "translate-start", "queue-resume") or (
                payload.get("action")=="queue-start" and payload.get("agents") is not False):
            errors.append("Unexpected provider dispatch")
            route.abort()
        else:
            route.continue_()

    page.route(re.compile(r"/board-(chat|flow)$"), block_delivery)


def quota_footer(browser, url, locale):
    page=browser.new_page(locale=locale,viewport={"width":1280,"height":820})
    errors,manual,local=[],[],[]
    page.on("pageerror",lambda error: errors.append(str(error)))
    prevent_delivery(page, errors)

    initial=int(time.time()*1000)
    def reading(route):
        payload=route.request.post_data_json
        if payload.get("action")!="usage":
            route.fallback()
            return
        vendor=payload["vendor"]
        if vendor=="claude":
            local.append(vendor)
            left=64 if len(local)==1 else 53
        else:
            manual.append(vendor)
            left=72
        now=initial if vendor=="claude" else int(time.time()*1000)
        route.fulfill(json={"checkedAt":now,"error":"","usage":{"at":now,"windows":[{"minutes":300,"left":left}]}})

    page.route("**/board-chat",reading)
    page.goto(url)
    find=page.locator
    expect(find("#quotaRefresh")).to_be_enabled()
    find("#quotaToggle").click()
    claude=find('[data-provider="claude"] .quotaReadout')
    expect(claude).to_contain_text("64%")
    expect(claude).to_contain_text("53%",timeout=9000)
    assert len(local)>=2 and not manual
    find("#quotaToggle").click()
    find("#quotaRefresh").click()
    expect(find("#quotaReadout")).to_contain_text("72%")
    expect(find("#quotaTime")).not_to_be_empty()
    expect(find("#quotaRefresh")).to_be_disabled()
    page.reload()
    expect(find("#quotaReadout")).to_contain_text("72%")
    expect(find("#quotaRefresh")).to_be_disabled()
    find("#quotaVendor").select_option("agy")
    expect(find("#quotaReadout")).not_to_contain_text("72%")
    find("#quotaVendor").select_option("codex")
    expect(find("#quotaReadout")).to_contain_text("72%")
    # A newer local reading must repaint even if the Claude snapshot is unchanged.
    page.evaluate("""() => {
        const key='kanban-link-'+project+'-quota-codex'
        const item=JSON.parse(sessionStorage.getItem(key))
        item.checkedAt=item.at=Date.now()
        item.windows[0].left=41
        sessionStorage.setItem(key,JSON.stringify(item))
    }""")
    expect(find("#quotaReadout")).to_contain_text("41%",timeout=9000)
    page.evaluate("""() => {
        const now=Date.now()
        Date.now=()=>now+601000
        document.getElementById('quotaToggle').click()
    }""")
    expect(find("#quotaReadout")).not_to_contain_text("41%")
    expect(find("#quotaReadout")).to_contain_text(re.compile("expired|만료"))
    expect(find("#quotaTime")).not_to_be_empty()
    page.evaluate("() => load(true)")
    page.wait_for_function("() => !sessionStorage.getItem('kanban-link-'+project+'-quota-codex')")
    page.reload()
    expect(find("#quotaReadout")).not_to_contain_text("41%")
    assert manual==["codex"] and not errors,(manual,errors)
    page.close()


def exercise(browser, url, locale):
    page = browser.new_page(locale=locale, viewport={"width": 1280, "height": 820})
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    prevent_delivery(page, errors)
    page.goto(url)
    find = page.locator
    expect(find("#appGuide")).to_contain_text("읽기 전용" if locale=="ko-KR" else "Read-only")
    expect(find("#qOpen,#flowCard,#chatCard,#cardModel,#translateStart,.quick-task")).to_have_count(0)
    tips = find("#boardTips")
    summary = tips.locator("summary")
    expect(summary).to_contain_text("팁" if locale=="ko-KR" else "Tips")
    summary.press("Enter")
    expect(tips).to_contain_text("자동 전송하지" if locale=="ko-KR" else "never sends")
    page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>window.tipCopy=t}})")
    for example in tips.locator("section").all():
        example.get_by_role("button").press("Enter")
        expect(example.get_by_role("status")).to_contain_text("복사했습니다" if locale=="ko-KR" else "Copied")
        assert page.evaluate("window.tipCopy") == example.locator("p").inner_text()
    expect(tips.get_by_role("button")).to_have_count(3)
    summary.press("Space")
    expect(tips.locator("section").first).to_be_hidden()
    expect(find(".card").first).to_be_visible()
    expect(find("#automatic")).to_be_checked()
    find("#automatic").uncheck()
    expect(find("#automatic")).to_be_enabled()
    expect(find("#automatic")).not_to_be_checked()
    expect(find("#coverage")).to_contain_text(page.evaluate("data.language.writing"))
    find("#automatic").check()
    expect(find("#automatic")).to_be_enabled()
    page.evaluate("data.running=data.cards[0].chatKey;paint()")
    active = find(".card.is-running")
    expect(active).to_have_count(1)
    expect(active).to_have_attribute("aria-busy","true")
    expect(active.locator(".live-badge")).to_be_visible()
    assert active.evaluate('b=>getComputedStyle(b,"::after").animationName')=="dc-spin"
    page.emulate_media(reduced_motion="reduce")
    assert active.evaluate('b=>getComputedStyle(b,"::after").animationName')=="none"
    page.emulate_media(reduced_motion="no-preference")
    page.evaluate("markOffline()")
    expect(active).to_have_count(0)
    page.evaluate("() => load(true)")
    expect(find("#error")).to_be_empty()
    for width in (1920,2560):
        page.set_viewport_size({"width":width,"height":1000})
        main=find("main").bounding_box()
        assert main["width"]>=width-70
        for selector in (".top","#quotaBar .quotaRow","#summary"):
            bounds=find(selector).first.bounding_box()
            assert abs(bounds["x"]-main["x"])<=1 and abs(bounds["width"]-main["width"])<=1,selector
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.set_viewport_size({"width":360,"height":800})
    find(".card").first.click()
    expect(find("#copyTask")).to_be_visible()
    expect(find("#preview")).to_have_value(re.compile("UI-1"))
    expect(find("#original")).to_have_attribute("href", re.compile("^/source/todo#"))
    expect(find("#preview")).to_be_editable()
    expect(find("#resetDraft")).to_be_hidden()
    original = find("#preview").input_value()
    page.set_viewport_size({"width":320, "height":568})
    summary = find("#handover summary")
    summary.press("Enter")
    expect(find("#handoverText")).to_contain_text("Tester")
    expect(find("#handoverText")).to_contain_text("실행 승인이 아닙니다" if locale=="ko-KR" else "Not a session resume")
    tab = "Alt+Tab" if sys.platform == "darwin" and browser.browser_type.name == "webkit" else "Tab"
    page.keyboard.press(tab)
    page.keyboard.press(tab)
    expect(find("#copyHandover")).to_be_focused()
    assert find("#copyHandover").evaluate("""b=>{
        const r=b.getBoundingClientRect();
        return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b;
    }""")
    page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>window.copied=t}})")
    page.keyboard.press("Enter")
    expect(find("#handoverNote")).to_contain_text("복사했습니다" if locale=="ko-KR" else "Handoff copied")
    assert page.evaluate("window.copied===document.querySelector('#handoverText').textContent")
    assert find("#modal").evaluate("e=>e.scrollWidth<=e.clientWidth")
    expect(find("#preview")).to_have_value(original)
    page.set_viewport_size({"width":360,"height":800})
    summary.press("Enter")
    find("#preview").fill(original + "\nLocal draft")
    find("#close").click()
    find(".card").first.click()
    expect(find("#preview")).to_have_value(re.compile("Local draft"))
    find("#resetDraft").click()
    expect(find("#preview")).to_have_value(original)
    summary.click()
    # Hold a clipboard acknowledgement across a running-signal change.
    page.evaluate("""() => {
        window.started=new Promise(start=>navigator.clipboard.writeText=t=>new Promise(resolve=>{
            window.releaseCopy=resolve; start(t);
        }));
    }""")
    find("#copyHandover").click()
    requested=page.evaluate("""() => Promise.race([window.started,
        new Promise((_,reject)=>setTimeout(()=>reject(Error('clipboard not invoked')),4000))])""")
    assert requested==find("#handoverText").text_content()
    snapshot=page.evaluate("() => data")
    snapshot["running"]=page.evaluate("() => selected.chatKey")
    page.route("**/board.json",lambda route:route.fulfill(json=snapshot))
    page.evaluate("async()=>{if(loading)await loading.finished;await load(true)}")
    assert find("#handoverText").text_content()!=requested
    page.evaluate("() => window.releaseCopy()")
    expect(find("#handoverNote")).to_be_empty()
    page.evaluate("() => {navigator.clipboard.writeText=async t=>window.copied=t}")
    find("#copyHandover").click()
    expect(find("#handoverNote")).not_to_be_empty()
    snapshot["build"]="replacement"
    page.evaluate("async()=>{if(loading)await loading.finished;await load(true)}")
    expect(find("#copyHandover")).to_be_disabled()
    expect(find("#handoverNote")).to_be_empty()
    expect(find("#handoverText")).to_be_empty()
    expect(find("#preview")).to_have_value(original)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    find("#close").click()
    assert not errors, errors
    page.close()


def archive(browser, url, locale, project):
    (project/"docs/PENDING.md").write_text(
        "| ID | Task | Updated | Status |\n| --- | --- | --- | --- |\n"
        "| HOLD-7 | Long wait | 2000-01-02 | Deferred |\n"
        "| HOLD-8 | Unknown | | Blocked |\n", encoding="utf8")
    past = "### 2000-01-01 — PAST-7 / Previous (Done)"
    extra = "[Earlier](history/2000-01.md#r2)"
    (project/"docs/HISTORY.md").write_text(
        past + '\n\n[Details](history/2000-01.md#r1)\n\n- <a id="first"></a>' + extra + "\n", encoding="utf8")
    journal = project/"docs/history/2000-01.md"
    journal.parent.mkdir(exist_ok=True)
    journal.write_text('<a id="r1"></a>\n\n' + past + "\n\nVerified. 한글 결과\n"
                       '<a id="r2"></a>\n### PAST-8 Separate (Done)\nUnrelated.\n', encoding="utf8")
    page = browser.new_page(locale=locale, viewport={"width": 1280, "height": 820})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prevent_delivery(page, errors)
    page.goto(url)
    find = page.locator
    expect(find("html")).to_have_attribute("lang", locale.split("-")[0])
    expect(find("#lane-earlier-waiting")).to_contain_text("장기 대기·보류" if locale == "ko-KR" else "Long-term holds")
    total = find('.metric[data-group="all"] b')
    expect(total).to_have_text("5")
    expect(find("#lanes .card")).to_have_count(3)
    expect(find("#lanes")).to_contain_text("HOLD-8")
    for group, task in (("waiting", "HOLD-7"), ("done", "PAST-7")):
        toggle = find("#lane-earlier-" + group)
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.click()
        expect(find("#cards-earlier-" + group + " .card")).to_contain_text(task)
        toggle.click()
        find("#search").fill(task)
        expect(total).to_have_text("1")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        find("#earlier .card").click()
        expect(find("#task")).to_contain_text(task)
        if task == "PAST-7":
            find("#body summary").click()
            expect(find("#detail")).to_be_visible()
            expect(find("#detail")).to_have_text("Verified. 한글 결과\n\n- " + extra)
            assert "한글 결과" not in find("#preview").input_value()
        find("#close").click()
        find("#clear").click()
        expect(total).to_have_text("5")
    assert not errors, errors
    page.close()


def linked_conversation(browser, url, locale, link, info, proof, project):
    from urllib.request import build_opener, ProxyHandler
    origin = runpy.run_path(str(SCRIPTS / "board_origin.py"))
    opener = build_opener(ProxyHandler({}))
    ref = "01234567-1234-1234-1234-0123456789ab"
    def hook(kind,text,reference=ref):
        event = dict(vendor="claude",id=reference,kind=kind,text=text)
        assert origin["notify"](opener,url,info["project"],info["chatNonce"],link,event)
    page = browser.new_page(locale=locale, viewport={"width":1280,"height":900})
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    prevent_delivery(page,errors)
    page.goto(url+"#chat="+proof)
    find=page.locator
    expect(find(".card").first).to_be_visible()
    find("#chatProject").click()
    expect(find("#chatScope")).to_contain_text("연결된 대화가 없습니다" if locale=="ko-KR" else "No linked chat")
    hook("bind","")
    find("#reload").click()
    expect(find("#chatScope")).to_contain_text("Claude Code")
    expect(find("#chatScope")).to_contain_text(ref[-8:])
    expect(find("#send,#compose,#flowCard,#message,#talkMode")).to_have_count(0)
    hook("UserPromptSubmit","Message from the app")
    find("#reload").click()
    expect(find("#chatLog .mine")).to_contain_text("Message from the app")
    hook("Stop","Answer from the app")
    find("#reload").click()
    expect(find("#chatLog .answer")).to_contain_text("Answer from the app")
    expect(find("#chat button:not(.dc-min)")).to_have_count(1)
    hook("bind","","21234567-1234-1234-1234-0123456789cd")
    find("#reload").click()
    expect(find("#chatScope")).to_contain_text("456789cd")
    expect(find("#chatLog")).to_be_empty()
    find("#exitChat").click()
    assert not errors, errors
    page.close()


def language_controls(browser, url, locale):
    page = browser.new_page(locale=locale, viewport={"width":1440,"height":900})
    page.goto(url)
    pick = page.locator("#locale")
    writing = page.locator("#writing")
    expect(pick).to_be_visible()
    regional = writing.locator('option[value="locale"]')
    if regional.count():
        tag = regional.inner_text().split(" · ")[-1]
        writing.select_option(value="locale")
        with page.expect_navigation():
            page.locator("#apply").click()
        expect(writing).to_have_value("locale")
        expect(page.locator("#coverage")).to_contain_text(tag)
    pick.select_option(value="")
    page.locator("#custom").fill("../x")
    page.locator("#apply").click()
    expect(page.locator("#saveError")).not_to_be_empty()
    page.locator("#custom").fill("pt_br")
    writing.select_option(value="new")
    page.locator("#manage").check()
    with page.expect_navigation():
        page.locator("#apply").click()
    expect(pick).to_have_value("pt-BR")
    expect(writing).to_have_value("pt-BR")
    expect(page.locator("#manage")).to_be_checked()
    page.set_viewport_size({"width":390,"height":844})
    for selector in ("#writing","#locale","#apply","#forgetLanguage"):
        box = page.locator(selector).bounding_box()
        assert box and 0 <= box["x"] and box["x"] + box["width"] <= 391, (selector,box)
    with page.expect_navigation():
        page.locator("#forgetLanguage").click()
    expect(writing).to_have_value("system")
    expect(pick.locator('[value="pt-BR"]')).to_have_count(0)
    page.close()


def main():
    with sync_playwright() as pw:
        for engine in (pw.chromium, pw.firefox, pw.webkit):
            trial(engine, "ko-KR" if engine == pw.firefox else "en-US")


def suggested_replies(browser, url, locale, project):
    todo = project / "docs/TODO.md"
    with todo.open("a", encoding="utf8") as stream:
        stream.write("\n- 제안: 메뉴 위치 변경\n\n### ASK-7 표시할 항목은?\n"
                     "- 고를 것: 전체 표시 / 제목만 표시\n- 답:\n"
                     "\n### ASK-8 조회 방식은?\n\n| 방식 | 시간 |\n|---|---|\n| 가 | 300 ms |\n| 나 | 100 ms |\n\n"
                     "- 흐름(나): 열기 → 색인 → 표시\n- 고를 것: 가 나눠 읽기 / 나 색인\n- 추천: 나\n- 답:\n")
    page = browser.new_page(locale=locale, viewport={"width": 1366, "height": 860})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prevent_delivery(page, errors)
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{
        value:{writeText:async text=>{window.copied=text}}})""")
    page.goto(url)
    find = page.locator
    choice = find("#lanes .card-proposals button").filter(has_text="제목만 표시")
    expect(choice).to_be_visible()
    for width in (1366,360):
        page.set_viewport_size({"width":width,"height":820})
        expect(choice.locator(".answer-run")).to_have_text("미리보기" if locale=="ko-KR" else "Preview")
        choice.focus()
        choice.press("Enter")
        expect(find("#preview")).to_have_value(re.compile("제목만 표시"))
        expect(find("#copyTask")).to_be_enabled()
        find("#copyTask").click()
        expect(find("#notice")).to_contain_text("복사했습니다" if locale=="ko-KR" else "Copied")
        assert page.evaluate("window.copied") == find("#preview").input_value()
        assert "전체 표시" not in page.evaluate("window.copied")
        assert "ASK-7" in page.evaluate("window.copied")
        page.evaluate("window.copied=null")
        assert find("#modal").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        find("#close").click()
        # The recommendation is ready to copy, and the comparison is drawn from the document.
        find('.card[data-key*="ASK-8"]').click()
        expect(find("#preview")).to_have_value(re.compile("나 색인"))
        expect(find("#copyTask")).to_be_enabled()
        expect(find("#visuals .visual-table tr.best th")).to_contain_text("나")
        # Another option replaces only the answer. A typed condition stays, and a bare label cannot be copied.
        draft = find("#preview").input_value()
        find("#preview").fill(draft.replace("나 색인", "나 색인, 1월부터"))
        find("#proposalChoices button").first.click()
        expect(find("#preview")).to_have_value(re.compile("가 나눠 읽기\\n나 색인, 1월부터"))
        find("#preview").fill(draft.replace("나 색인", ""))
        expect(find("#copyTask")).to_be_disabled()
        find("#preview").fill(draft.replace("나 색인", "\n직접 쓴 답"))
        expect(find("#copyTask")).to_be_enabled()
        find("#resetDraft").click()
        expect(find("#visuals .bar")).to_have_count(2)
        expect(find("#visuals .visual-flow li")).to_have_count(3)
        assert find("#modal").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        find("#close").click()
    assert not errors, errors
    page.close()


def task_tree(browser, url, locale, project, env):
    todo, journal = project/"docs/TODO.md", project/"docs/HISTORY.md"
    original = todo.read_bytes()
    todo.write_text("""| Order | Status | ID | Task |
| --- | --- | --- | --- |
| 1 | In progress | EMS-W70 | Parent |
| ↳ 1.1 | In progress | EMS-W70-50 | Branch |
| ↳ 1.1.1 | In progress | EMS-W70-50-03 | Running grandchild |
| ↳ 1.1.2 | Ready | EMS-W70-50-04 | Different lane |
| ↳ 1.2 | Ready | EMS-W70-51 | Ready sibling |
| ↳ 1.2.1 | Ready | EMS-W70-51-01 | UniqueNeedleVeryLongTaskNameWithoutSpacesForWrapping |
""",encoding="utf8")
    journal.write_text("| 날짜 | 작업과 이유 | 확인 방법·결과 |\n|---|---|---|\n| 2000-01-01 | EMS-W70-48 earlier | Passed |\n",encoding="utf8")
    page=browser.new_page(locale=locale,viewport={"width":1280,"height":820})
    errors=[]
    page.on("pageerror",lambda error: errors.append(str(error)))
    prevent_delivery(page,errors)
    command=[*PYTHON,SCRIPTS/"check_docs.py",project]
    try:
        subprocess.run([*command,"--working-id","EMS-W70-50-03"],env=env,check=True)
        page.goto(url)
        find=page.locator
        total=find('.metric[data-group="all"] b')
        expect(total).to_have_text("7")
        expect(find("#cards-active .card")).to_have_count(1)
        expect(find("#cards-ready .card")).to_have_count(2)
        expect(find("#lane-active .count")).to_have_text("3")
        root=find('#cards-active .fold-toggle[id$="-EMS-W70"]')
        branch=find('#cards-active .fold-toggle[id$="-EMS-W70-50"]')
        other=find('#cards-active .fold-toggle[id$="-EMS-W70-51"]')
        expect(root).to_contain_text("1 / 6")
        expect(find("#lanes .key").filter(has_text="EMS-W70-48")).to_have_count(0)
        expect(root).to_have_attribute("aria-expanded","true")
        expect(branch).to_have_attribute("aria-expanded","true")
        expect(other).to_have_attribute("aria-expanded","false")
        expect(find(".is-running")).to_have_count(1)
        expect(find(".task-row.is-running")).to_contain_text("Running grandchild")
        expect(find(".task-family.has-running")).to_have_count(1)
        page.evaluate("markOffline(true)")
        assert page.evaluate("()=>{const t=activityTimeout;markOffline(true);return activityTimeout===t}")
        badge=find(".task-row.is-running .live-badge")
        expect(badge).to_have_text("실행 재확인 중" if locale=="ko-KR" else "Rechecking activity")
        page.evaluate("() => load(true)")
        expect(badge).to_have_text("실행 중" if locale=="ko-KR" else "Running")
        expect(badge).to_have_attribute("title",re.compile("직접 작업 시작|Direct work started"))
        subprocess.run([*command,"--work-end","EMS-W70-50-03"],env=env,check=True)
        expect(find(".is-running")).to_have_count(0,timeout=13000)
        subprocess.run([*command,"--working-id","EMS-W70-50-03"],env=env,check=True)
        expect(badge).to_be_visible(timeout=13000)
        branch.press("Space")
        expect(branch).to_have_attribute("aria-expanded","false")
        page.reload()
        expect(branch).to_have_attribute("aria-expanded","false")
        branch.press("Enter")
        find(".task-row.is-running").click()
        expect(find("#task")).to_contain_text("EMS-W70-50-03")
        find("#close").click()
        expect(find(".task-row.is-running")).to_be_focused()
        find("#search").fill("UniqueNeedle")
        expect(total).to_have_text("1")
        expect(other).to_have_attribute("aria-expanded","true")
        expect(find("#cards-active .task-row").filter(has_text="UniqueNeedle")).to_be_visible()
        find("#clear").click()
        expect(other).to_have_attribute("aria-expanded","false")
        find("#filter").select_option("ready")
        expect(other).to_have_attribute("aria-expanded","true")
        expect(total).to_have_text("3")
        path=find(".parent-path").filter(has_text="EMS-W70 › 50 › 04")
        path.click()
        expect(find('#cards-active .task-row[id$="-EMS-W70-50"]')).to_be_focused()
        find("#lane-earlier-done").click()
        find("#earlier .card").click()
        with page.expect_popup() as opened:
            find("#original").click()
        source = opened.value
        expect(source.locator(":target")).to_contain_text("EMS-W70-48 earlier")
        assert source.evaluate("location.hash") == "#line-3"
        source.close()
        find("#close").click()
        find("#earlier .parent-path").click()
        expect(find("#cards-active .card")).to_be_focused()
        other.click()
        page.set_viewport_size({"width":360,"height":800})
        assert find(".task-family").evaluate_all("""els=>els.every(e=>e.scrollWidth<=e.clientWidth+1 &&
            e.getBoundingClientRect().right<=innerWidth)""")
        # A second representation must not double-count or hide the live marker.
        page.evaluate("""()=>{
            const task=id=>data.cards.find(c=>c.id===id);
            task("EMS-W70-50-03").group="ready";
            task("EMS-W70-51").group=task("EMS-W70-51-01").group="done";
            data.earlier.push(task("EMS-W70-51").chatStamp);
            paint();
        }""")
        expect(find("#lane-earlier-done .count")).to_have_text("2")
        expect(find("#lane-done .count")).to_have_text("1")
        expect(find("#cards-active .task-row.is-running")).to_have_count(1)
        branch.click()
        expect(find("#cards-ready .card.is-running")).to_have_count(1)
        expect(find(".is-running")).to_have_count(1)
        page.evaluate("""()=>{
            const c=data.cards.find(c=>c.chatKey===data.running);
            delete c.parentId;
            data.cards.push({...c,group:"active",anchor:"other"});
            paint();
        }""")
        expect(find(".is-running")).to_have_count(1)
        expect(find("#cards-active .card.is-running")).to_have_count(1)

        # Split a family in each direction at the ten most recent completions.
        # Equal dates keep the order of entries in the history document.
        ids = ["CUT-1-01", *(f"CUT-{i}" for i in range(2, 11)), "CUT-1", "CUT-2-01"]
        journal.write_text("".join(f"### {task} — Example · {date.today()} (Done)\n\n"
                                   for task in ids), encoding="utf8")
        page.reload()
        expect(find("#lane-done .count")).to_have_text("10")
        expect(find("#lane-earlier-done .count")).to_have_text("2")
        expect(find('.metric[data-group="done"] b')).to_have_text("12")
        expect(find("#cards-done .key")).to_have_count(10)
        find("#cards-done .parent-path").click()
        expect(find('#cards-earlier-done .card[id$="-CUT-1"]')).to_be_focused()
        expect(find("#cards-earlier-done .key")).to_have_count(2)
        find("#cards-earlier-done .parent-path").click()
        expect(find('#cards-done .card[id$="-CUT-2"]')).to_be_focused()
        progress = ("하위 완료" if locale.startswith("ko") else "Subtasks done") + " 1 / 1"
        for parent in ("CUT-1", "CUT-2"):
            expect(find(f'.card[id$="-{parent}"]')).to_contain_text(progress)
        for task, section, opposite in (("CUT-2-01", "#earlier", "#lanes"),
                                        ("CUT-1-01", "#lanes", "#earlier")):
            find("#search").fill(task)
            expect(total).to_have_text("1")
            expect(find(section + " .key")).to_have_text(task)
            expect(find(opposite + " .lane")).to_have_count(0)
        find("#clear").click()
        expect(find(".is-running")).to_have_count(1)
        assert not errors, errors
    finally:
        page.close()
        subprocess.run([*command,"--work-end","EMS-W70-50-03"],env=env,check=True)
        todo.write_bytes(original)
        journal.unlink()


def wiki_pages(browser, url, locale, project):
    ko = locale.startswith("ko")
    folder = project/"docs/wiki"
    page = browser.new_page(locale=locale, viewport={"width": 1280, "height": 820})
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prevent_delivery(page, errors)
    find = page.locator
    try:
        page.goto(url)
        find("#tabWiki").click()
        expect(find("#boardView")).to_be_hidden()
        expect(find(".wiki-page")).to_contain_text("INDEX.md")
        folder.mkdir()
        (folder/"INDEX.md").write_text("# Wiki\n\n## Fixes\n- [Search](search.md)\n\n## Operations\n- [Release](release.md)\n", encoding="utf8")
        (folder/"search.md").write_text(
            "# Search focus\n- Updated: 2026-12-24\n\nFocus left the field. UI-1\n\n## Decision\n\nSee [Release](release.md).\n\n"
            "<img src=x onerror=alert(1)>\n\n## Evidence\n\n[Task](../TODO.md#ui-1) and [run](https://example.com/run)\n\n"
            "## Changes\n\n| Date | Before | After |\n| --- | --- | --- |\n| 2026-12-24 | Lost | Kept |\n", encoding="utf8")
        (folder/"release.md").write_text("# Release steps\n- Updated: 2026-12-23\n\nTag the tested commit.\n", encoding="utf8")
        page.evaluate("() => load(true)")
        expect(find(".wiki-list button")).to_have_count(2, timeout=9000)
        expect(find(".wiki-list h3")).to_have_text(["Fixes", "Operations"])
        expect(find("#wikiView .warn")).to_contain_text("release.md")
        expect(find(".wiki-page h2")).to_have_text("Search focus")
        expect(find(".wiki-page")).to_contain_text("<img src=x")
        expect(find(".wiki-page img")).to_have_count(0)
        expect(find(".wiki-page td")).to_have_text(["2026-12-24", "Lost", "Kept"])
        expect(find(".wiki-page a").first).to_have_attribute("href", "/source/todo#ui-1")
        expect(find(".wiki-page a").last).to_have_attribute("rel", "noopener noreferrer")
        find("#wikiSearch").fill("tested tag")
        expect(find(".wiki-list button")).to_have_count(1)
        expect(find(".wiki-page h2")).to_have_text("Release steps")
        find("#wikiSearch").fill("nothing like this")
        expect(find(".wiki-page")).to_have_text("일치하는 문서가 없습니다." if ko else "No matching pages.")
        find("#wikiSearch").fill("")
        find(".wiki-list button").first.click()
        find(".wiki-page .wiki-link").click()
        expect(find(".wiki-page h2")).to_have_text("Release steps")
        find(".wiki-more button").click()
        expect(find(".wiki-page h2")).to_have_text("Search focus")
        # A page opens its card, and the card leads back to the page.
        find("#wikiCards button").click()
        expect(find("#task")).to_contain_text("UI-1")
        find("#close").click()
        expect(find("#wikiCards button")).to_be_focused()
        page.set_viewport_size({"width": 360, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # The page is below the list on a narrow screen, so choosing one must bring it into view.
        find(".wiki-list button").last.click()
        expect(find(".wiki-page h2")).to_be_in_viewport()
        find(".wiki-list button").first.click()
        page.reload()
        expect(find("#tabWiki")).to_be_visible()
        expect(find(".wiki-page h2")).to_have_text("Search focus")
        find("#tabWiki").press("ArrowLeft")
        expect(find("#tabBoard")).to_be_focused()
        expect(find("#wikiView")).to_be_hidden()
        # Pages added while the board is shown appear on the next task change.
        (folder/"release.md").write_text("# Release steps\n- Updated: 2026-12-23\n\nTag it. UI-2\n", encoding="utf8")
        page.evaluate("() => {prior='';return load(true)}")
        page.wait_for_function("() => cardWiki({id:'UI-2'})")
        find(".card").filter(has_text="UI-1").first.click()
        find("#fields .wiki-link").click()
        expect(find("#modal")).to_be_hidden()
        expect(find(".wiki-page h2")).to_have_text("Search focus")
        assert not errors, errors
    finally:
        page.close()
        # The trial's temporary directory owns the Wiki until the server stops.


def empty_board(browser, url, locale, project):
    todo, waiting, journal = (project/"docs"/name for name in ("TODO.md", "PENDING.md", "HISTORY.md"))
    saved = {p: p.read_bytes() if p.exists() else None for p in (todo, waiting, journal)}
    page=browser.new_page(locale=locale)
    errors=[]
    page.on("pageerror",lambda error: errors.append(str(error)))
    prevent_delivery(page,errors)
    notice=page.locator("#lanes > p.muted")
    try:
        todo.write_text("# Tasks\n\n| ID | Status | Task |\n| --- | --- | --- |\n",encoding="utf8")
        waiting.unlink(missing_ok=True)
        journal.write_text("### UI-1 — Example · 2026-01-02 (완료)\n",encoding="utf8")
        page.goto(url)
        expect(notice).to_have_text(re.compile("^(No open tasks|표시할 열린 작업이 없습니다)"))
        expect(page.locator("#warnings p")).to_have_count(0)
        page.locator("#search").fill("UI-1")
        expect(notice).to_have_count(0)
        page.locator("#search").fill("")
        todo.write_text("# Tasks\n\n- Fix sign-in\n",encoding="utf8")
        page.evaluate("() => load(true)")
        expect(page.locator("#warnings p")).to_have_text(re.compile("^TODO 3"))
        expect(notice).to_have_count(0)
        assert not errors, errors
    finally:
        page.close()
        for path, content in saved.items():
            path.unlink(missing_ok=True) if content is None else path.write_bytes(content)


def trial(engine, locale):
    with tempfile.TemporaryDirectory() as base:
        root = Path(base).resolve()
        home = root / "home"
        project = root / "project"
        home.mkdir()
        (project / "docs").mkdir(parents=True)
        (project / "docs/kanban.json").write_text(
            json.dumps({"default":locale.split("-")[0]}), encoding="utf8")
        (project / "src").mkdir()
        (project / "src/example.py").write_bytes(b"ready = True\n")
        (project / "docs/TODO.md").write_text(
            "# Tasks\n\n| Status | ID | Task | Next | Owner | Acceptance | Evidence |\n"
            "| --- | --- | --- | --- | --- | --- | --- |\n"
            "| Ready | [UI-1](#ui-1) | Example | Inspect | Tester | Works | Pending |\n"
            "| Backlog | [UI-2](#ui-2) | Layout | Inspect | Tester | Works | Pending |\n\n"
            "### UI-2\n\nInspect the layout.\n\n"
            "### UI-1\n\n" + "".join(f"- [ ] Check example number {i}\n" for i in range(9)),
            encoding="utf8")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        command = [*PYTHON, SCRIPTS / "check_docs.py", project, "--port", str(port), "--board", "serve"]
        env = isolated_env(home, root)
        with subprocess.Popen(command, cwd=project, env=env) as server:
            try:
                for _ in range(80):
                    try:
                        with urlopen(url + "board-health", timeout=1) as response:
                            info = json.load(response)
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("Board not ready")
                link = runpy.run_path(str(SCRIPTS / "board_chat.py"))["link_key"]
                link.__globals__["PRIVATE"] = home / ".docs-canon/chat"
                proof = link(info["project"], info["chatNonce"])
                browser = engine.launch()
                try:
                    exercise(browser, url + "#chat=" + proof, locale)
                    task_tree(browser,url,locale,project,isolated_env(home,root))
                    quota_footer(browser, url + "#chat=" + proof, locale)
                    archive(browser, url + "#chat=" + proof, locale, project)
                    linked_conversation(browser,url,locale,link,info,proof,project)
                    suggested_replies(browser, url + "#chat=" + proof, locale, project)
                    empty_board(browser,url,locale,project)
                    wiki_pages(browser, url + "#chat=" + proof, locale, project)
                    language_controls(browser,url,locale)
                finally:
                    browser.close()
            finally:
                # On Windows terminating a virtualenv launcher can leave its server holding the lock.
                if server.poll() is None:
                    try:
                        subprocess.run([*command[:-1], "stop"], cwd=project, env=env, check=True, timeout=15)
                        server.wait(timeout=10)
                    finally:
                        if server.poll() is None:
                            server.terminate()
                            server.wait(timeout=10)
    print(engine.name, "board checks passed", flush=True)


if __name__ == "__main__":
    main()
