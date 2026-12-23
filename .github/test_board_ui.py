"""Real loopback UI with synthetic files. Run real local checks and stop agent actions at preview. No provider access."""
import json
import re
from pathlib import Path
import runpy
import socket
import subprocess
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
    expect(find("#qOpen")).to_be_visible()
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
    assert find("#qBar").bounding_box()["width"] >= find("#lanes").bounding_box()["width"]-1
    for width in (1920,2560):
        page.set_viewport_size({"width":width,"height":1000})
        main=find("main").bounding_box()
        assert main["width"]>=width-70
        for selector in (".top","#quotaBar .quotaRow","#qBar","#summary"):
            bounds=find(selector).first.bounding_box()
            assert abs(bounds["x"]-main["x"])<=1 and abs(bounds["width"]-main["width"])<=1,selector
        find("#fileToggle").click()
        expect(find("#fileClose")).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        find("#fileClose").click()
    page.set_viewport_size({"width":1280,"height":820})
    find("#qOpen").click()
    find("#qMode").select_option("selected")
    find('#qPick input[value="UI-1"]').check()
    find("#qPreview").click()
    expect(find("#qRun")).to_be_disabled()
    expect(find("#qPlan")).to_contain_text("UI-1")
    find("#qConfirm").check()
    find("#qRun").click()
    expect(find("#qBox")).to_be_hidden()
    expect(find("#qSummary")).to_contain_text("1 / 1")
    find("#stop").click()
    expect(find("#start")).to_be_enabled()
    with urlopen(url.split("#")[0]+"board-open",data=b"",timeout=2) as wake:
        assert wake.read()==b"wait"
    expect(find("#stop")).to_be_enabled(timeout=12000)
    expect(find("#qOpen")).to_be_visible()
    # Dashboard, status filter, search and lanes share the same scope.
    total = find('.metric[data-group="all"] b')
    expect(total).to_have_text("2")
    find("#search").fill("UI-2")
    expect(total).to_have_text("1")
    expect(find(".card")).to_have_count(1)
    find("#filter").select_option("ready")
    expect(total).to_have_text("0")
    expect(find(".card")).to_have_count(0)
    find("#clear").click()
    lane = find(".lane-toggle").first
    lane.click()
    expect(lane).to_have_attribute("aria-expanded", "false")
    expect(total).to_have_text("2")
    page.reload()
    expect(lane).to_have_attribute("aria-expanded", "false")
    lane.click()
    find("#fileToggle").click()
    find("#fileQuery").fill("example.py")
    target = find('.dc-tree input[value="src/example.py"]')
    target.check()
    find(".dc-tree button").first.click()
    expect(find(".dc-preview pre")).to_contain_text("ready = True")
    find("#fileClose").click()
    find(".card").first.click()
    with page.expect_popup() as opened:
        find("#original").click()
    source = opened.value
    expect(source.locator(":target")).to_have_count(1)
    assert source.evaluate('location.hash')=="#ui-1"
    source.close()
    expect(find("#stepMiddle")).to_be_hidden()
    find(".steps-toggle").click()
    expect(find("#stepMiddle")).to_be_visible()
    expect(find("#copy")).to_have_count(0)
    find("#extra").fill("Only this card")
    find("#cardModel").select_option("claude:sonnet")
    find("#modal").evaluate("dialog => { dialog.scrollTop = dialog.scrollHeight }")
    expect(find("#task")).to_be_in_viewport(ratio=1)
    expect(find("#chatCard")).to_be_in_viewport(ratio=1)
    expect(find("#flowCard")).to_be_in_viewport(ratio=1)
    # Click during the automatic refresh. No second user action should be needed.
    find("#chatCard").evaluate("button => { load(); button.click() }")
    expect(find("#chatModel")).to_have_value("sonnet")
    expect(find("#vendor")).to_have_value("claude")
    expect(find("#message")).to_have_value(find("#preview").input_value())
    expect(find("#send")).to_be_disabled()
    find("#showRecord").click()
    expect(find("#cardRecord")).to_be_visible()
    expect(find("#compose")).to_be_hidden()
    expect(find("#recordEntries article")).to_have_count(0)
    expect(find("#recordImage")).to_be_hidden()
    sample = find("#chatScope").screenshot()
    find("#recordFile").set_input_files([])  # A cancelled selection is harmless.
    with page.expect_file_chooser() as dialog:
        find("#openShot").click()
    dialog.value.set_files({"name":"sample.png", "mimeType":"image/png", "buffer":sample})
    expect(find("#recordImage")).to_be_visible()
    assert find("#recordImage").evaluate("e=>e.decode().then(()=>e.naturalWidth)") > 0
    find("#showRecord").click()
    expect(find("#message")).to_have_value(find("#preview").input_value())
    # Click a visible part of the card behind chat. Move it by pointer and keyboard.
    title = find("#task")
    before = title.bounding_box()
    title.hover()
    page.mouse.down()
    page.mouse.move(before["x"] + before["width"]/2 + 45, before["y"] + 20, steps=5)
    page.mouse.up()
    assert title.bounding_box()["x"] > before["x"] + 25
    title.press("ArrowLeft")
    assert title.bounding_box()["x"] < before["x"] + 40
    expect(find("#chat")).to_be_visible()
    find("#windowList button").first.click()
    find("#message").fill(find("#message").input_value() + "\nMy notes")
    find("#chat .dc-min").click()
    expect(find("#chat")).to_be_hidden()
    find("#extra").fill("Only this card, amended")
    find("#chatCard").click()
    expect(find("#message")).to_have_value(find("#preview").input_value() + "\nMy notes")
    find("#chat .dc-min").click()
    find("#flowCard").click()
    expect(find('#fSteps [data-node-id="n1"] [data-field="model"]')).to_have_value("sonnet")
    expect(find("#fStart")).to_be_disabled()
    find("#fTemplate").select_option("thorough")
    expect(find('#fSteps [data-node-id="n1"] [data-field="model"]')).to_have_value("sonnet")
    toggle = find("#fMiddle")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    role = find('#fSteps [data-node-id="n1"] [data-field="kind"]')
    skill = find('#fSteps [data-node-id="n1"] [data-field="skill"]')
    expect(skill).to_have_value("docs-canon")
    role.select_option("report")
    expect(skill).to_have_value("")
    role.select_option("plan")
    expect(skill).to_have_value("docs-canon")
    expect(find('#fSteps [data-node-id="n1"] [data-field="writing"]')).to_have_count(0)
    worker = find('#fSteps [data-node-id="n2"]')
    writing = worker.locator('[data-field="writing"]')
    expect(writing).to_have_value("auto")
    if not writing.is_visible():
        worker.locator('[data-action="details"]').click()
    writing.select_option("off")
    expect(writing).to_have_value("off")
    work_skill = worker.locator('[data-field="skill"]')
    work_skill.select_option("office-reporting")
    expect(work_skill).to_have_value("office-reporting")
    work_skill.select_option("")
    writing.select_option("auto")
    find('#grants [data-recipient="n2"]').select_option("edit")
    find('#grants [data-recipient="n3"]').select_option("read")
    with page.expect_file_chooser() as picker:
        find("#imagePick").click()
    # Only synthetic content rendered by this test is used as the screenshot.
    image = find("#materials").screenshot()
    picker.value.set_files({"name": "example.png", "mimeType": "image/png", "buffer": image})
    expect(find('#grants [data-recipient="n3"]').last).to_be_disabled()
    find('#grants [data-recipient="n1"]').last.select_option("read")
    find(".dc-thumb").first.click()
    expect(find(".dc-image-edit")).to_be_visible()
    expect(find("#fPreview")).to_be_disabled()
    find(".dc-image-edit button.primary").click()
    find("#fPreview").click()
    expect(find("#fStart")).to_be_disabled()
    expect(find("#fBody")).to_contain_text("src/example.py")
    expect(find("#fBody .dc-thumb")).to_have_count(1)
    expect(find("#fBody")).not_to_contain_text("--board ensure")
    expect(find("#fBody")).to_contain_text("Sonnet")
    find("#fConsent").check()
    expect(find("#fStart")).to_be_disabled()
    find("#fCredits").check()
    if find("#fDerived").count():
        find("#fDerived").check()
    expect(find("#fStart")).to_be_enabled()
    find("#fTab-edit").click()
    expect(find("#fStart")).to_be_disabled()
    find("#fClose").click()
    find("#close").click()
    # Second card starts with a clean draft, discovers matching files locally,
    # and cannot run on the first card's approval.
    find(".card").last.click()
    expect(find("#extra")).to_have_value("")
    expect(find("#cardModel")).to_have_value("")
    find("#extra").fill("Update src/example.py")
    find("#flowCard").click()
    expect(find("#flow")).to_be_visible()
    expect(find("#fTab-edit")).to_be_visible()
    expect(find("#grants .f-unit")).to_have_count(0)
    find("#fPreview").click()
    expect(find("#fAdjust")).to_be_visible()
    expect(find("#fConsent")).not_to_be_checked()
    expect(find("#fStart")).to_be_disabled()
    find("#fAdjust").click()
    expect(find('#grants [data-recipient="n2"]')).to_have_value("edit")
    expect(find("#suggestFiles")).not_to_be_checked()
    page.keyboard.press("Escape")
    expect(find("#flow")).to_be_hidden()
    expect(find("#modal")).to_be_visible()
    find("#close").click()
    find("#windowList button").first.click()
    expect(find("#message")).to_have_value(re.compile("Only this card"))
    find("#exitChat").click()
    for index in (1, 0):
        find(".card").nth(index).click()
        find("#chatCard").click()
        find("#showRecord").click()
        if index:
            expect(find("#recordImage")).to_be_hidden()
        else:
            expect(find("#recordImage")).to_be_visible()
            find("#removeShot").click()
            expect(find("#recordImage")).to_be_hidden()
        find("#exitChat").click()
        find("#close").click()
    page.set_viewport_size({"width": 375, "height": 740})
    find("#qOpen").click()
    find("#qMode").select_option("custom")
    find("#qCustom").fill("Check the selected project")
    expect(find("#qClose")).to_be_in_viewport()
    expect(find("#qPreview")).to_be_in_viewport()
    find("#qClose").click()
    find("#fileToggle").click()
    expect(find("#fileClose")).to_be_in_viewport()
    find("#fileClose").click()
    find(".card").first.click()
    expect(find("#cardModel")).to_be_in_viewport()
    expect(find("#chatCard")).to_be_in_viewport()
    assert find("#cardModel").bounding_box()["width"] > 185
    find("#flowCard").click()
    expect(find("#fPreview")).to_be_visible()
    expect(find("#fPreview")).to_be_in_viewport()
    expect(find("#fStart")).to_be_in_viewport()
    assert not errors, errors
    page.close()


def relay_and_archive(browser, url, locale, project):
    (project/"docs/PENDING.md").write_text(
        "| ID | Task | Updated | Status |\n| --- | --- | --- | --- |\n"
        "| HOLD-7 | Long wait | 2000-01-02 | Deferred |\n"
        "| HOLD-8 | Unknown | | Blocked |\n", encoding="utf8")
    (project/"docs/HISTORY.md").write_text(
        "### 2000-01-01 — PAST-7 / Previous (Done)\n\nVerified.\n", encoding="utf8")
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
        find("#close").click()
        find("#clear").click()
        expect(total).to_have_text("5")
    find("#chatProject").click()
    find("#autoRelay").check()
    find("#relayGreeting").click()
    steps = find("#relayList .relayStep")
    expect(steps).to_have_count(3)
    expect(find("#seedOnly")).to_be_checked()
    expect(find("#chatModel")).to_have_value("gpt-6.2-sol")
    for index, model in enumerate(("haiku", "gemini-4-neon-low", "gpt-6.2-sol")):
        expect(steps.nth(index).locator("select").last).to_have_value(model)
    find("#consent").check()
    expect(find("#send")).to_be_disabled()
    find("#creditsOff").check()
    expect(find("#send")).to_be_enabled()
    steps.first.locator("button").nth(1).click()
    expect(steps.first.locator("select").first).to_have_value("agy")
    expect(find("#consent")).not_to_be_checked()
    expect(find("#creditsOff")).not_to_be_checked()
    expect(find("#send")).to_be_disabled()
    steps.first.locator("button").last.click()
    expect(steps).to_have_count(2)
    find("#relayAdd").click()
    expect(steps).to_have_count(3)
    page.set_viewport_size({"width": 390, "height": 820})
    find("#send").scroll_into_view_if_needed()
    expect(find("#send")).to_be_in_viewport()
    for selector in ("#chat", "#relayList"):
        assert find(selector).evaluate("e => e.scrollWidth <= e.clientWidth + 1"), selector
    find("#autoPair").check()
    expect(find("#autoRelay")).not_to_be_checked()
    expect(steps).to_have_count(0)
    # Serve progressive responses entirely in the test. One request must replace
    # the visible partial answer instead of appending a copy at each poll.
    page.set_viewport_size({"width": 1280, "height": 820})
    find("#message").fill("")
    find("#autoRelay").check()
    find("#relayGreeting").click()
    find("#creditsOff").check()
    find("#consent").check()
    requests = []
    finish = False

    def respond(route):
        body = route.request.post_data_json
        if body["action"] not in ("relay", "state"):
            route.fallback()
            return
        if body["action"] == "relay":
            requests.append(body)
        spec = requests[0]
        done = finish and body["action"] == "state"
        parts = [dict(step, reply=text, reported="") for step, text in
                 zip(spec["steps"], ("Seed", "Hello", "Hi", "Welcome"))]
        parts[1]["reported"] = "claude-haiku-4-5"
        history = dict(user=spec["message"], relay=parts if done else parts[:1], total=4,
                       seedOnly=True, complete=done, reply="Hello Hi Welcome" if done else "")
        route.fulfill(json=dict(rev="test", turns=[history], total=4, position=4 if done else 2,
                                busy=not done, phase="done" if done else "waiting", role="",
                                models={"gpt-6.2-sol":"GPT-6.2 Sol"}, activeVendor="codex" if done else "claude",
                                relayLimit=8, checks={"codex":{"checkedAt":int(time.time()*1000),
                                "usage":{"at":int(time.time()*1000),"windows":[{"minutes":300,"left":39}]}}}))
    page.route("**/board-chat", respond)
    find("#send").click()
    expect(find("#chatStatus")).to_contain_text("2 / 4")
    expect(find("#quotaReadout")).to_contain_text("39%")
    expect(find(".relayTrace")).to_have_count(1)
    expect(find(".relayAnswer")).to_have_count(0)
    expect(find("#pasteLast")).to_be_hidden()
    finish = True
    expect(find("#chatStatus")).to_contain_text("4 / 4")
    assert len(requests) == 1
    assert requests[0]["approved"] == ["codex", "claude", "agy", "codex"]
    assert requests[0]["seedOnly"] and requests[0]["creditsOff"]
    expect(find(".relayAnswer")).to_have_count(1)
    expect(find(".relayAnswer .messageText")).to_have_text("Hello Hi Welcome")
    expect(find(".relayTrace")).to_have_count(1)
    find(".relayTrace summary").click()
    expect(find(".relayTrace article")).to_have_count(4)
    for model in ("claude-haiku-4-5", "gemini-4-neon-low", "gpt-6.2-sol"):
        expect(find(".relayTrace")).to_contain_text(model)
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
    first = "첫 메시지" if locale=="ko-KR" else "first message"
    expect(find("#appGuide")).to_contain_text(first)
    def disabled_link(route):
        if route.request.post_data_json.get("action")=="origin":
            route.fulfill(json=dict(linked=False,disabled=True))
        else:
            route.fallback()
    page.route("**/board-chat",disabled_link)
    page.evaluate("window.syncRoom()")
    expect(find("#appGuide")).to_contain_text("꺼져" if locale=="ko-KR" else "is off")
    expect(find("#appGuide")).not_to_contain_text(first)
    page.unroute("**/board-chat",disabled_link)
    page.evaluate("window.syncRoom()")
    expect(find("#appGuide")).to_contain_text(first)
    page.set_viewport_size({"width":390,"height":800})
    assert find("#appGuide").evaluate("e=>e.scrollWidth<=e.clientWidth && e.getBoundingClientRect().right<=innerWidth")
    page.set_viewport_size({"width":1280,"height":900})
    paused=[]
    def hold_initial_state(route):
        if route.request.post_data_json.get("action")=="state" and not paused:
            paused.append(route)
        else:
            route.fallback()
    page.route("**/board-chat",hold_initial_state)
    with page.expect_request(lambda req:req.url.endswith("/board-chat") and req.post_data_json.get("action")=="state"):
        find("#chatProject").click()
    expect(find("#appHint")).to_contain_text(first)
    second = browser.new_page(locale=locale, viewport={"width":1280,"height":900})
    prevent_delivery(second,errors)
    second.goto(url+"#chat="+proof)
    second.locator("#chatProject").click()
    expect(second.locator("#chatModel")).to_be_enabled()
    second.locator("#message").fill("independent draft")
    hook("bind","")
    page.evaluate("window.syncRoom()")
    initial = paused[0].fetch().json()
    paused[0].fulfill(json=dict(initial,busy=True))
    expect(find("#talkMode")).to_be_disabled()
    page.evaluate("window.syncRoom()")
    expect(find("#chatModel")).to_be_enabled()
    page.unroute("**/board-chat",hold_initial_state)
    for view in (page,second):
        view.evaluate("window.syncRoom()")
    expect(find("#talkMode")).to_have_value("origin",timeout=10000)
    expect(find("#appHint")).to_be_hidden()
    expect(second.locator('#talkMode option[value=origin]')).to_be_enabled(timeout=10000)
    expect(second.locator("#talkMode")).to_have_value("isolated")
    expect(second.locator("#message")).to_have_value("independent draft")
    second.locator("#talkMode").select_option("origin")
    expect(second.locator("#message")).to_have_value("")
    second.locator("#talkMode").select_option("isolated")
    expect(second.locator("#message")).to_have_value("independent draft")
    expect(second.locator("#chatModel")).to_be_enabled()
    second.route("**/board-chat",disabled_link)
    second.evaluate("window.syncRoom()")
    expect(second.locator('#talkMode option[value=origin]')).to_be_disabled(timeout=10000)
    expect(second.locator("#appHint")).to_contain_text("꺼져" if locale=="ko-KR" else "is off")
    expect(second.locator("#message")).to_have_value("independent draft")
    second.close()
    expect(find("#vendor")).to_have_value("claude")
    expect(find("#sessionRef")).to_be_hidden()
    expect(find("#refLabel")).to_be_hidden()
    expect(find("#sessionStatus")).to_contain_text("세션만 연결됨" if locale=="ko-KR" else "Session linked")
    expect(find("#send")).to_be_disabled()
    expect(find("#idleConfirmed")).to_be_disabled()
    expect(find("#appGuide")).to_contain_text("Claude Code")
    expect(find("#chatLog .intro")).to_contain_text(first)
    find("#message").fill("draft only")
    expect(find("#sendReason")).to_contain_text(first)
    hook("UserPromptSubmit","Message from the app")
    find("#retryOrigin").click()
    expect(find("#chatLog .mine .messageText")).to_have_text("Message from the app",timeout=20000)
    expect(find("#appGuide")).to_be_hidden()
    expect(find("#sendReason")).not_to_contain_text(first)
    expect(find("#message")).to_have_value("draft only")
    expect(find("#idleConfirmed")).to_be_disabled()
    find("#message").fill("draft only")
    expect(find("#send")).to_be_disabled()
    find("#useIsolated").click()
    expect(find("#talkMode")).to_have_value("isolated")
    expect(find("#message")).to_have_value("draft only")
    expect(find("#chatModel")).to_be_enabled()
    find("#talkMode").select_option("origin")
    expect(find("#message")).to_have_value("draft only")
    find("#exitChat").click()
    hook("Stop","Answer from the app")
    with page.expect_response(lambda r:r.url.endswith("/board-chat") and r.request.post_data_json.get("action")=="state") as ready:
        find("#chatProject").click()
    expect(find("#chatLog .answer")).to_contain_text("Answer from the app")
    expect(find("#message")).to_have_value("draft only")
    expect(find("#send")).to_be_enabled()
    dialogs=[]
    def decline(dialog):
        dialogs.append(dialog.message)
        dialog.dismiss()
    page.once("dialog",decline)
    find("#send").click()
    assert len(dialogs)==1 and "Claude" in dialogs[0] and ref[-8:] in dialogs[0]
    expect(find("#message")).to_have_value("draft only")
    find("#creditsOff").check()
    find("#consent").check()
    find("#idleConfirmed").check()
    expect(find("#consent")).to_be_checked()
    expect(find("#send")).to_be_enabled()
    find("#message").fill("draft only")
    expect(find("#consent")).not_to_be_checked()
    expect(find("#creditsOff")).not_to_be_checked()
    expect(find("#send")).to_be_enabled()
    page.once("dialog", lambda dialog:dialog.accept())
    # Simulate a rejected preflight locally. No send request leaves the browser.
    reply=ready.value.json()
    rejected=[]
    def reject_send(route):
        if route.request.post_data_json.get("action")=="send":
            payload=route.request.post_data_json
            assert payload["idleConfirmed"] and payload["creditsOff"] and payload["confirmed"]
            assert payload["mode"]=="origin" and payload["vendor"]=="claude" and payload["origin"]
            rejected.append(True)
            route.fulfill(json=dict(reply,rev="changed",phase="error",error="stale",originIdle=False))
        else:
            route.fallback()
    page.route("**/board-chat", reject_send)
    find("#send").click()
    expect(find("#idleConfirmed")).to_be_disabled()
    assert rejected==[True]
    expect(find("#message")).to_have_value("draft only")
    expect(find("#consent")).not_to_be_checked()
    find("#exitChat").click()
    quick_child(page,project,ref,hook)
    find("#chatProject").click()
    expect(find("#chatLog .mine .messageText")).to_have_text("New session")
    expect(find("#message")).to_have_value("")
    expect(find("#consent")).not_to_be_checked()
    find("#talkMode").select_option("isolated")
    expect(find("#chatLog .mine")).to_have_count(0)
    hook("Stop","Ready for answers","f"+ref[1:])
    assert not errors, errors
    page.close()


def quick_child(page,project,reference,hook):
    todo=project/"docs/TODO.md"
    original=todo.read_bytes()
    starts=[]
    def intercept(route):
        payload=route.request.post_data_json
        if payload.get("action")=="flow-start":
            starts.append(payload)
            hook("UserPromptSubmit","Active just before starting")
            route.fulfill(json={"refused":"not-idle"})
        else:
            route.fallback()
    page.route("**/board-flow",intercept)
    try:
        todo.write_text("""| Order | Status | ID | Task | Next | Acceptance |
| --- | --- | --- | --- | --- | --- |
| 1 | In progress | RUN-4 | Parent | Inspect | Tests pass |
| ↳ 1.1 | In progress | RUN-4-1 | Branch | Inspect | Tests pass |
| ↳ 1.1.1 | Ready | RUN-4-1-01 | Child | Inspect | Tests pass |
| ↳ 1.1.2 | Waiting | RUN-4-1-02 | Waiting | Inspect | Tests pass |
| 2 | Ready | RUN-5 | Independent | Inspect | Tests pass |
""",encoding="utf8")
        page.evaluate("() => load(true)")
        zone=page.locator("#cards-active .quick-task")
        expect(zone).to_have_count(1)
        page.locator('#cards-active .fold-toggle[id$="-RUN-4-1"]').click()
        expect(zone.locator(".task-row")).to_contain_text("RUN-4-1-01")
        picker=zone.locator("select")
        option=picker.locator('option[value^="origin:"]')
        expect(option).to_contain_text(reference[-8:])
        expect(picker.locator("optgroup")).to_have_count(0)
        expect(picker.locator("option").first).to_contain_text("Claude Code")
        session=option.get_attribute("value")
        checks=zone.locator("input")
        run=zone.locator(".quick-line button")
        hook("UserPromptSubmit","Working in the app")
        picker.select_option(session)
        expect(zone.locator('[role="status"]')).to_contain_text(
            re.compile("기다리고|Waiting for"),timeout=12000)
        expect(picker).to_have_value(session)
        expect(run).to_be_disabled()
        expect(checks).to_have_count(0)
        expect(zone.locator('[role="status"] button')).to_be_visible()
        hook("Stop","Ready again")
        page.evaluate("window.syncRoom()")
        expect(checks).to_have_count(2,timeout=12000)
        expect(picker).to_have_value(session)
        checks.first.check()
        expect(run).to_be_disabled()
        checks.last.check()
        expect(run).to_be_enabled()
        ready=page.locator("#cards-ready .quick-task")
        other=ready.filter(has_text="RUN-4-1-01").locator(".quick-line select")
        other.select_option("models")
        other.select_option("codex:default")
        expect(run).to_be_disabled()
        expect(checks).to_have_count(0)
        other.select_option("sessions")
        expect(other.locator("optgroup")).to_have_count(0)
        other.select_option(session)
        picker.select_option(session)
        expect(other).to_have_value("")
        expect(run).to_be_disabled()
        checks.first.check()
        checks.last.check()
        expect(run).to_be_enabled()
        assert not starts
        page.set_viewport_size({"width":360,"height":820})
        assert zone.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        run.click()
        expect(zone.locator('[role="status"] button')).to_be_visible(timeout=12000)
        expect(picker).to_have_value(session)
        expect(run).to_be_disabled()
        expect(checks).to_have_count(0)
        payload,=starts
        assert reference not in str(payload) and payload["origin"] and payload["vendor"]=="claude"
        assert payload["creditsOff"] and payload["idleConfirmed"] and payload["quick"]
        assert payload["card"]==zone.locator(".task-row").get_attribute("data-flow")
        assert "RUN-4-1-01" in payload["task"] and payload["includedOnly"]==["claude"]
        assert payload["config"]["nodes"][0]["model"]=="default"
        zone.locator('[role="status"] button').click()
        expect(zone.locator('[role="status"] button')).to_be_visible(timeout=12000)
        hook("Stop","Ready after starting")
        page.evaluate("window.syncRoom()")
        expect(checks).to_have_count(2,timeout=12000)
        expect(checks.first).not_to_be_checked()
        expect(checks.last).not_to_be_checked()
        another=ready.filter(has_text="RUN-5")
        independent=another.locator(".quick-line select")
        independent.select_option("models")
        independent.select_option("claude:sonnet")
        another.locator(".quick-info input").check()
        checks.first.check()
        checks.last.check()
        expect(run).to_be_enabled()
        hook("UserPromptSubmit","New session","f"+reference[1:])
        page.evaluate("window.syncRoom()")
        expect(picker).to_have_value("",timeout=12000)
        expect(independent).to_have_value("claude:sonnet")
        expect(another.locator(".quick-info input")).to_be_checked()
        expect(checks).to_have_count(0)
        expect(run).to_be_disabled()
        assert len(starts)==1
    finally:
        page.unroute("**/board-flow",intercept)
        page.set_viewport_size({"width":1280,"height":900})
        todo.write_bytes(original)
        page.evaluate("() => load(true)")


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
                     "- 고를 것: 전체 표시 / 제목만 표시\n- 답:\n")
    page = browser.new_page(locale=locale, viewport={"width": 1366, "height": 860})
    errors, sent = [], []
    reopened, held = False, []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prevent_delivery(page, errors)
    def capture(route):
        body = route.request.post_data_json
        if body.get("action") == "send":
            sent.append(body)
            if len(sent) == 1:
                route.fulfill(json={"refused": "consent"})
            elif len(sent) == 2:
                route.fulfill(json=dict(reply, busy=True, phase="waiting"))
            else:
                route.fulfill(json=dict(reply, rev="accepted", busy=False, phase="done"))
        elif body.get("action") == "state" and len(sent)==2:
            if reopened and not held:
                held.append(route)
            else:
                route.fulfill(json=dict(reply, busy=True, phase="waiting"))
        elif body.get("action") == "state" and len(sent)==3 and body.get("card")==sent[-1]["card"]:
            route.fulfill(json=dict(reply, rev="accepted", busy=False, phase="done",
                                    turns=[dict(user=sent[-1]["message"], reply="Received", model=model)]))
        else:
            route.fallback()
    page.route("**/board-chat", capture)
    page.goto(url)
    find = page.locator
    choice = find("#lanes .card-proposals button").filter(has_text="제목만 표시")
    expect(choice).to_be_visible()
    page.set_viewport_size({"width":360,"height":800})
    run=choice.locator(".answer-run")
    expect(run).to_have_text("실행" if locale=="ko-KR" else "Run")
    assert run.evaluate("el=>el.getBoundingClientRect().left>=el.previousElementSibling.getBoundingClientRect().right && el.getBoundingClientRect().right<=innerWidth")
    run.click()
    expect(find("#chatModel")).to_be_enabled()
    expect(find("#chatHeading")).to_have_text("제안 메시지 확인" if locale=="ko-KR" else "Review suggestion")
    draft = find("#message")
    text = draft.input_value()
    assert "ASK-7" in text and "제목만 표시" in text and "전체 표시" not in text
    expect(find("#talkMode")).to_be_visible()
    expect(find("#talkMode")).to_have_value("origin")
    expect(find("#vendor")).to_have_value("claude")
    expect(find("#send")).to_be_enabled()
    find("#talkMode").select_option("isolated")
    expect(draft).to_have_value(text)
    find("#talkMode").select_option("origin")
    expect(draft).to_have_value(text)
    expect(find("#send")).to_be_enabled()
    page.once("dialog",lambda dialog:dialog.dismiss())
    find("#send").click()
    find("#exitChat").click()
    assert not sent
    page.set_viewport_size({"width":1366,"height":860})
    find(".card").filter(has_text="ASK-7").click()
    with page.expect_response(lambda r:r.url.endswith("/board-chat") and
                              r.request.post_data_json.get("action")=="state" and
                              r.request.post_data_json.get("mode")=="origin") as app_state:
        find("#proposalChoices .answer-run").first.click()
    connected=app_state.value.json()
    expect(draft).to_be_visible()
    expect(draft).to_have_value(re.compile("전체 표시"))
    expect(find("#talkMode")).to_have_value("origin")
    expect(find("#send")).to_be_enabled()
    deliveries=[]
    def capture_answer(route):
        payload=route.request.post_data_json
        if payload.get("action")=="send":
            deliveries.append(payload)
            if len(deliveries)==1:
                route.fulfill(json=dict(connected, busy=True, phase="checking"))
            else:
                route.fulfill(json={"refused":"session"})
        elif len(deliveries)==1 and payload.get("action")=="state":
            route.fulfill(json={"refused":"stale"})
        else:
            route.fallback()
    page.route("**/board-chat",capture_answer)
    draft.fill(draft.input_value()+" OK")
    page.once("dialog",lambda dialog:dialog.accept())
    find("#send").click()
    expect(find("#sessionStatus")).to_contain_text("바뀌" if locale=="ko-KR" else "changed")
    expect(find("#send")).to_be_disabled()
    assert len(deliveries)==1
    answer=deliveries[0]
    assert answer["mode"]=="origin" and answer["card"]=="board" and answer["proposalCard"] and answer["stamp"]
    assert answer["vendor"]=="claude" and answer["origin"] and answer["idleConfirmed"] and answer["creditsOff"]
    assert "전체 표시" in answer["message"] and "제목만 표시" not in answer["message"]
    expect(draft).to_have_value(answer["message"])
    page.unroute("**/board-chat",capture_answer)
    find("#exitChat").click()
    find("#proposalChoices .answer-run").last.click()
    expect(find("#previousProposal")).to_be_visible()
    expect(find("#previousProposal pre")).to_have_text(answer["message"])
    expect(draft).to_have_value(re.compile("제목만 표시"))
    assert " OK" not in draft.input_value()
    expect(find("#send")).to_be_enabled()
    page.route("**/board-chat",capture_answer)
    draft.fill(draft.input_value()+" Second draft")
    page.once("dialog",lambda dialog:dialog.accept())
    find("#send").click()
    expect(find("#sessionStatus")).to_contain_text("바뀌" if locale=="ko-KR" else "changed")
    assert len(deliveries)==2
    page.unroute("**/board-chat",capture_answer)
    find("#exitChat").click()
    find("#proposalChoices .answer-run").first.click()
    expect(find("#previousProposal pre")).to_have_text(deliveries[1]["message"])
    expect(draft).to_have_value(re.compile("전체 표시"))
    assert "Second draft" not in draft.input_value()
    find("#exitChat").click()
    find("#close").click()
    find(".card").filter(has_text="UI-1").click()
    find("#chatCard").click()
    find("#chatModel").select_option("gpt-6.2-sol")
    find("#chatRole").select_option("custom")
    find("#customRole").fill("Assistant")
    draft.fill("Unrelated draft")
    find("#exitChat").click()
    find("#cardModel").select_option("claude:default")
    find("#extra").fill("위치만 수정")
    find("#proposalChoices button").click()
    expect(find("#vendor")).to_have_value("claude")
    expect(find("#chatModel")).to_be_enabled()
    assert "메뉴 위치 변경" in draft.input_value() and "위치만 수정" in draft.input_value()
    expect(find("#creditsOff")).to_be_visible()
    edited = draft.input_value() + "\nReview only"
    draft.fill(edited)
    with page.expect_response(lambda r: r.url.endswith("/board-chat") and r.request.post_data_json.get("action")=="state") as ready:
        find("#vendor").select_option("codex")
    reply = ready.value.json()
    expect(find("#chatModel")).to_be_enabled()
    expect(draft).to_have_value(edited)
    find("#consent").check()
    draft.fill(edited + ".")
    expect(find("#consent")).not_to_be_checked()
    find("#consent").check()
    model = find("#chatModel").input_value()
    assert not sent
    find("#send").click()
    expect(find("#consent")).not_to_be_checked()
    assert len(sent)==1 and sent[0]["message"]==edited+"." and sent[0]["vendor"]=="codex"
    assert sent[0]["model"]==model and sent[0]["mode"]=="isolated" and sent[0]["role"]==""
    expect(draft).to_have_value(edited+".")
    # Accept locally then let the unchanged room revision simulate a delayed refusal.
    find("#consent").check()
    find("#send").click()
    expect(draft).to_have_value("")
    find("#exitChat").click()
    find("#cardModel").select_option("")
    reopened = True
    with page.expect_request(lambda r: r.url.endswith("/board-chat") and r.post_data_json.get("action")=="state"):
        find("#proposalChoices button").click()
    expect(draft).not_to_be_editable()
    held[0].fulfill(json=reply)
    expect(draft).to_be_editable()
    expect(draft).to_have_value(edited+".")
    expect(find("#consent")).not_to_be_checked()
    assert len(sent)==2
    find("#consent").check()
    find("#send").click()
    expect(find("#chatLog .answer .messageText")).to_have_text("Received")
    expect(find("#chatLog .mine .messageText")).to_have_text(edited+".")
    expect(draft).to_have_value("Unrelated draft")
    expect(find("#chatModel")).to_have_value("gpt-6.2-sol")
    expect(find("#chatRole")).to_have_value("custom")
    expect(find("#customRole")).to_have_value("Assistant")
    assert "Review only" not in draft.input_value()
    find("#exitChat").click()
    find("#close").click()
    find("#lanes .card-proposals button").filter(has_text="메뉴 위치 변경").click()
    expect(draft).to_have_value(re.compile("위치만 수정"))
    find("#exitChat").click()
    choice.click()
    expect(find("#chatModel")).to_be_enabled()
    find("#consent").check()
    expect(find("#send")).to_be_enabled()
    with todo.open("a", encoding="utf8") as stream:
        stream.write("- 답: 전체 표시\n")
    page.evaluate("() => load(true)")
    expect(find("#send")).to_be_disabled()
    expect(choice).to_have_count(0)
    assert len(sent)==3 and not errors, errors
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
        assert not errors, errors
    finally:
        page.close()
        subprocess.run([*command,"--work-end","EMS-W70-50-03"],env=env,check=True)
        todo.write_bytes(original)
        journal.unlink()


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


def quick_actions(browser, url, locale):
    page=browser.new_page(locale=locale,viewport={"width":1280,"height":820})
    errors,starts,sends=[],[],[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    prevent_delivery(page,errors)

    def intercept(route):
        payload=route.request.post_data_json
        if payload["action"]=="flow-start":
            starts.append(payload)
            route.fulfill(json={"refused":"busy"})
        elif payload["action"]=="send":
            sends.append(payload)
            route.fulfill(json={"refused":"consent"})
        else:
            route.fallback()

    page.route(re.compile(r"/board-(chat|flow)$"),intercept)
    try:
        page.goto(url)
        find=page.locator
        agent=find(".quick-line select")
        run=find(".quick-line button")
        expect(agent).to_have_count(1)
        expect(run).to_be_disabled()
        agent.select_option("claude:sonnet")
        expect(find(".quick-info input")).to_be_visible()
        expect(run).to_be_disabled()
        find(".quick-info input").check()
        expect(run).to_be_enabled()
        agent.select_option("agy:gemini-4-neon-low")
        expect(run).to_be_enabled()
        page.evaluate("render()")
        expect(run).to_be_enabled()
        expect(agent).to_have_value("agy:gemini-4-neon-low")
        page.set_viewport_size({"width":360,"height":760})
        expect(find(".quick-info")).to_contain_text("UI-1")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not starts
        run.evaluate("b=>{b.click();b.click()}")
        expect(agent).to_be_enabled()
        assert len(starts)==1
        payload=starts[0]
        worker,=payload["config"]["nodes"]
        assert (worker["kind"],worker["vendor"],worker["model"])==("work","agy","gemini-4-neon-low")
        assert payload["quick"] and payload["key"] and payload["includedOnly"]==["agy"] and payload["confirmed"]
        assert "UI-1" in payload["task"] and not payload["files"]
        agent.select_option("claude:sonnet")
        find(".quick-info input").check()
        assert run.evaluate("""b=>{b.click();return b.closest('.quick-task').querySelector('input').disabled}""")
        expect(agent).to_have_value("")
        expect(run).to_be_disabled()
        assert len(starts)==2 and starts[-1]["creditsOff"]
        page.set_viewport_size({"width":1280,"height":820})
        find("#chatProject").click()
        expect(find("#chatModel")).to_be_enabled()
        draft=find("#message")
        draft.fill("hello")
        send=find("#send")
        expect(send).to_be_enabled()
        draft.press("Control+Enter")
        expect(send).to_be_focused()
        assert not sends
        find("#consent").check()
        draft.fill("hello again")
        expect(find("#consent")).to_be_checked()
        page.evaluate("markOffline();syncRoom()")
        expect(send).to_be_disabled()
        page.evaluate("() => load(true)")
        expect(send).to_be_enabled()
        find("#consent").uncheck()
        send.click()
        expect(draft).to_have_value("hello again")
        expect(send).to_be_enabled()
        assert len(sends)==1 and sends[0]["confirmed"] and sends[0]["message"]=="hello again"
        assert not errors,errors
    finally:
        page.close()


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
        with subprocess.Popen(command, cwd=project, env=isolated_env(home, root)) as server:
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
                policy=home/".docs-canon/chat/queues"/info["project"]/"checks.json"
                policy.parent.mkdir(parents=True,exist_ok=True)
                policy.write_text(json.dumps({"checks":[[str(PYTHON[0]),"-I","-c",
                    "import pathlib;assert pathlib.Path('src/example.py').is_file()"]]}),encoding="utf8")
                browser = engine.launch()
                try:
                    exercise(browser, url + "#chat=" + proof, locale)
                    quick_actions(browser, url + "#chat=" + proof, locale)
                    task_tree(browser,url,locale,project,isolated_env(home,root))
                    quota_footer(browser, url + "#chat=" + proof, locale)
                    relay_and_archive(browser, url + "#chat=" + proof, locale, project)
                    linked_conversation(browser,url,locale,link,info,proof,project)
                    suggested_replies(browser, url + "#chat=" + proof, locale, project)
                    empty_board(browser,url,locale,project)
                    language_controls(browser,url,locale)
                    print(engine.name, "board checks passed", flush=True)
                finally:
                    browser.close()
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    main()
