"""Real loopback UI with synthetic files. Stop at preview. No provider access."""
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


def exercise(browser, url, locale):
    page = browser.new_page(locale=locale, viewport={"width": 1280, "height": 820})
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def block_delivery(route):
        if route.request.post_data_json.get("action") in ("send", "flow-start"):
            errors.append("Unexpected provider dispatch")
            route.abort()
        else:
            route.continue_()

    page.route(re.compile(r"/board-(chat|flow)$"), block_delivery)
    page.goto(url)
    find = page.locator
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
    find("#chatCard").click()
    expect(find("#chatModel")).to_have_value("sonnet")
    expect(find("#vendor")).to_have_value("claude")
    expect(find("#message")).to_have_value(find("#preview").input_value())
    expect(find("#send")).to_be_disabled()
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
    page.set_viewport_size({"width": 375, "height": 740})
    find("#fileToggle").click()
    expect(find("#fileClose")).to_be_in_viewport()
    find("#fileClose").click()
    find(".card").first.click()
    expect(find("#cardModel")).to_be_in_viewport()
    expect(find("#chatCard")).to_be_in_viewport()
    assert find("#cardModel").bounding_box()["width"] > 185
    find("#flowCard").click()
    expect(find("#fPreview")).to_be_in_viewport()
    expect(find("#fStart")).to_be_in_viewport()
    assert not errors, errors
    page.close()


def main():
    with tempfile.TemporaryDirectory() as base:
        root = Path(base).resolve()
        home = root / "home"
        project = root / "project"
        home.mkdir()
        (project / "docs").mkdir(parents=True)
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
                with sync_playwright() as pw:
                    for engine in (pw.chromium, pw.firefox, pw.webkit):
                        browser = engine.launch()
                        try:
                            exercise(browser, url + "#chat=" + proof, "ko-KR" if engine == pw.firefox else "en-US")
                            print(engine.name, "board checks passed", flush=True)
                        finally:
                            browser.close()
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    main()
