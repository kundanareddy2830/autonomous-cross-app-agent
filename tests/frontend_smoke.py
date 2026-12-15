"""Opt-in Edge acceptance for the loopback UI. Does not use hosted providers."""

import argparse
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

SERVER = """
from pathlib import Path
import json
import sys

from backend.llm.planning_model import ModelReply
from backend.product.operator_tools import BrowserTool
from backend.product.server import serve

class Fixture:
    name = "local-test-fixture"
    disclosure_destination = "fixture"
    def generate(self, prompt, *, timeout):
        objective = json.loads(prompt.user)
        if "message" in objective:
            if "workflow" in objective["message"].lower():
                plan = {"kind":"workflow","text":"I can prepare a local notes file.","objective":"Save the selected notes in a text file."}
            elif "escape fixture" in objective["message"]:
                plan = {"kind":"answer","text":"<script>fixtureMarker()</script>"}
            else:
                plan = {"kind":"answer","text":"A useful checklist turns notes into clear actions. Start with one action per line, then add an owner or due date where needed."}
        elif "observation" in objective:
            plan = {"tool":"browser-workflow","recipe":{"steps":[
                {"action":"navigate","url":"https://example.com/"},
                {"action":"submit","selector":"#next"},{"action":"inspect"}],
                "request":{"method":"POST","url":"https://example.com/fixture", "content_type":"application/json",
                           "body":'{"note":"Synthetic preview only"}'}, "expect_text":"Fixture confirmation"}}
        elif "fixed" in objective:
            plan = {"tasks":objective["tasks"],"unsupported":[]}
        elif "gmail" in objective["objective"].lower():
            plan = {"tasks":[],"unsupported":["Gmail is not connected in this workspace."]}
        elif "original native fixture" in objective["objective"].lower():
            plan = {"tasks":[{"id":"native-fixture", "tool":"write-docx", "title":"A Native Fixture",
                "inputs":[], "arguments":"Verified content from the model fixture.", "filename":"Native_Fixture.docx"}], "unsupported":[]}
        elif "what is a fixture" in objective["objective"].lower():
            plan = {"kind":"answer", "text":"A fixture is a test input."}
        else:
            plan = {"tasks":[{"id":"notes","tool":"write-txt","title":"Save the selected notes",
                "inputs":["input:sample-notes.txt.text"]}], "unsupported":[]}
        return ModelReply(json.dumps(plan))

browser = BrowserTool(["https://example.com"])
browser.run = lambda *args: json.dumps({"observations":[{
    "url":"https://example.com/","text":"Synthetic observation for disclosure review.","sha256":"5"*64,
    "controls":[{"id":"next","tag":"A","label":"Next"}]}]})
initial = Path(sys.argv[1]) / "managed"
initial.mkdir()
(initial / "brief.txt").write_text("Synthetic workspace brief", encoding="utf-8")
serve(Path(sys.argv[1]), int(sys.argv[2]), model=Fixture(), browser=browser, managed=True, dynamic_workspace=True)
"""


def screenshot(page, directory, name):
    if directory:
        page.screenshot(path=directory / name, animations="disabled")


def conversation(page, text):
    page.get_by_role("textbox", name="Message or objective").fill(text)
    page.get_by_role("button", name="Review message").click()
    expect(page.get_by_role("dialog")).to_contain_text(text)
    page.get_by_role("button", name="Send message", exact=True).click()


def check_ui(page, url, capture):
    errors = []
    offsite = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: offsite.append(request.url) if not request.url.startswith(url) else None)
    page.goto(url)
    expect(page.get_by_role("heading", name="What would you like to get done?")).to_be_visible()
    expect(page.get_by_text("Local workspace", exact=True)).to_be_visible()
    screenshot(page, capture, "workspace-desktop.png")

    conversation(page, "How do I write a useful checklist?")
    expect(page.get_by_text("A useful checklist turns notes", exact=False)).to_be_visible()
    page.get_by_role("button", name="New conversation").click()
    expect(page.get_by_role("heading", name="What would you like to get done?")).to_be_visible()
    page.get_by_role("button", name="How do I write a useful checklist?", exact=True).click()
    expect(page.get_by_text("A useful checklist turns notes", exact=False)).to_be_visible()
    conversation(page, "Prepare a workflow, please.")
    expect(page.get_by_role("button", name="Review workflow request")).to_be_visible()

    page.locator("#file-input").set_input_files({"name": "Sample Notes.txt", "mimeType": "text/plain",
                                               "buffer": b"Check figures before release."})
    expect(page.get_by_role("button", name="Deselect sample-notes.txt")).to_be_visible()
    page.get_by_role("button", name="Review workflow request").click()
    expect(page.get_by_role("dialog")).to_contain_text("sample-notes.txt")
    page.get_by_role("button", name="Prepare plan").click()
    expect(page.get_by_role("heading", name="Review before running")).to_be_visible()
    assert page.locator("#approval-actions").inner_text().count("{") == 0
    screenshot(page, capture, "workspace-approval.png")
    page.get_by_role("button", name="Approve and run").click()
    expect(page.get_by_text("1 of 1 tasks verified")).to_be_visible()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download", exact=True).click()
    assert b"Check figures before release." in Path(download.value.path()).read_bytes()
    screenshot(page, capture, "workspace-complete.png")
    expect(page.get_by_role("button", name="Save the selected notes in a text file.")).to_be_visible()
    page.reload()
    expect(page.get_by_text("1 of 1 tasks verified")).to_be_visible()
    expect(page.get_by_text("How do I write a useful checklist?", exact=True).last).to_be_visible()

    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Manage workspace files").click()
    page.get_by_label("Action", exact=True).select_option("mkdir")
    page.get_by_label("Relative path").fill("test-folder")
    page.get_by_role("button", name="Review file action").click()
    approve = page.get_by_role("button", name="Approve and run")
    expect(approve).to_be_disabled()
    page.get_by_text("I approve the displayed tool actions and destinations.").click()
    approve.click()
    expect(page.get_by_text("1 of 1 tasks verified")).to_be_visible()
    expect(page.get_by_role("link", name="Download", exact=True)).to_be_hidden()
    page.get_by_role("button", name="View receipt").click()
    expect(page.get_by_role("dialog")).to_contain_text("test-folder")
    page.get_by_role("button", name="Close dialog").click()

    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Manage workspace files").click()
    page.get_by_label("Action", exact=True).select_option("read")
    page.get_by_label("Relative path").fill("brief.txt")
    page.get_by_role("button", name="Review file action").click()
    page.get_by_text("I approve the displayed tool actions and destinations.").click()
    approve.click()
    page.get_by_role("button", name="View receipt").click()
    expect(page.get_by_role("dialog")).to_contain_text("Synthetic workspace brief")
    page.get_by_label("New relative path").fill("test-folder/brief-copy.txt")
    page.get_by_role("button", name="Review file change").click()
    expect(page.locator("#approval-actions")).to_contain_text("test-folder/brief-copy.txt")
    page.get_by_text("I approve the displayed tool actions and destinations.").click()
    approve.click()
    expect(page.get_by_text("1 of 1 tasks verified")).to_be_visible()

    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Inspect a page in Edge").click()
    page.get_by_label("Website URL").fill("https://example.com/")
    page.get_by_role("button", name="Review browser action").click()
    page.get_by_text("I approve the displayed tool actions and destinations.").click()
    approve.click()
    expect(page.get_by_text("1 of 1 tasks verified")).to_be_visible()
    page.get_by_role("button", name="Plan next step").click()
    page.get_by_label("What should happen next?").fill("Open the observed next link")
    page.get_by_role("button", name="Review what will be shared").click()
    expect(page.get_by_role("dialog")).to_contain_text("Synthetic observation for disclosure review.")
    assert "5" * 64 not in page.get_by_role("dialog").inner_text()
    page.get_by_role("button", name="Share and plan").click()
    expect(page.get_by_role("heading", name="Review before running")).to_be_visible()
    expect(approve).to_be_disabled()
    expect(page.locator("#approval-actions")).to_contain_text("#next")
    expect(page.locator("#approval-actions")).to_contain_text("Synthetic preview only")
    expect(page.get_by_text('{"note":"Synthetic preview only"}', exact=True)).to_be_hidden()
    page.get_by_text("I approve the displayed tool actions and destinations.").click()
    expect(approve).to_be_disabled()
    page.get_by_text("I approve the displayed browser submission.").click()
    expect(approve).to_be_enabled()
    # Consequential action preview only. The test does not dispatch this stage.

    page.get_by_role("button", name="Apps", exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("Google Workspace isn’t configured")
    page.get_by_role("button", name="Close dialog").click()
    page.get_by_label("Message mode").select_option("chat")
    conversation(page, "Please show the escape fixture.")
    expect(page.get_by_text("<script>fixtureMarker()</script>", exact=True)).to_be_visible()
    assert page.locator("#messages script").count() == 0

    page.get_by_label("Message mode").select_option("plan")
    page.get_by_role("textbox", name="Message or objective").fill("Send a Gmail message")
    page.get_by_role("button", name="Review plan request").click()
    page.get_by_role("button", name="Prepare plan").click()
    expect(page.get_by_text("No actions available", exact=True)).to_be_visible()
    expect(page.get_by_text("Gmail is not connected in this workspace.", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Approve and run")).to_be_hidden()
    expect(page.get_by_text("In progress", exact=True)).to_be_hidden()
    screenshot(page, capture, "workspace-unsupported.png")
    page.get_by_role("button", name="Evaluation", exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("32 developer-authored workflows")
    expect(page.get_by_role("dialog")).to_contain_text("17/32 (53.1%)")
    expect(page.get_by_role("dialog").locator("meter")).to_have_count(20)
    page.get_by_role("button", name="Close dialog").click()
    page.get_by_role("textbox", name="Message or objective").fill("Create the original native fixture")
    page.get_by_role("button", name="Review plan request").click()
    page.get_by_role("button", name="Prepare plan").click()
    expect(page.locator("#approval-actions")).to_contain_text("Verified content from the model fixture.")
    page.get_by_role("button", name="Approve and run").click()
    page.get_by_role("button", name="Preview text").click()
    expect(page.get_by_role("dialog")).to_contain_text("A Native Fixture")
    expect(page.get_by_role("dialog")).to_contain_text("Verified content from the model fixture.")
    page.get_by_role("button", name="Close dialog").click()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download", exact=True).click()
    assert download.value.suggested_filename == "Native_Fixture.docx"
    assert Path(download.value.path()).read_bytes().startswith(b"PK")
    page.get_by_role("textbox", name="Message or objective").fill("What is a fixture?")
    page.get_by_role("button", name="Review plan request").click()
    page.get_by_role("button", name="Prepare plan").click()
    expect(page.locator("#messages")).to_contain_text("A fixture is a test input.")
    expect(page.locator("#run")).to_be_hidden()
    assert not errors, errors
    assert not offsite, offsite


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--channel", default="msedge", choices=("msedge", "chrome"))
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="ppae-frontend-") as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen([sys.executable, "-c", SERVER, tmp, str(port)], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
        try:
            assert server.stdout.readline().strip() == f"Workspace Agent at {url}"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=args.channel)
                desktop = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
                desktop.set_default_timeout(8000)
                check_ui(desktop, url, args.screenshots)
                mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                mobile.goto(url)
                expect(mobile.get_by_role("button", name="Toggle history")).to_be_visible()
                expect(mobile.get_by_text("Local workspace", exact=True)).to_be_hidden()
                mobile.get_by_role("button", name="Toggle history").click()
                expect(mobile.get_by_role("button", name="New conversation")).to_be_visible()
                expect(mobile.get_by_role("button", name="How do I write a useful checklist?", exact=True)).to_be_visible()
                mobile.get_by_role("button", name="Close history").click()
                expect(mobile.get_by_role("heading", name="What would you like to get done?")).to_be_visible()
                assert mobile.evaluate("document.documentElement.scrollWidth === innerWidth")
                screenshot(mobile, args.screenshots, "workspace-mobile.png")
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    print(f"{args.channel} frontend smoke passed using the real loopback API and non-network fixtures.")


if __name__ == "__main__":
    main()
