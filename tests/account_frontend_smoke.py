"""Real Chromium UI with two local accounts, a synthetic microphone and a fake Groq transport."""
import argparse
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from frontend_smoke import conversation, screenshot

SERVER = """
from pathlib import Path
import sys
import httpx
from backend.llm.planning_model import MockPlannerModel
from backend.product.server import serve
from backend.product.voice import Transcriber
def fixture(request):
    assert request.url.host == 'api.groq.com'
    assert b'RIFF' in request.content
    return httpx.Response(200, json={'text': 'Synthetic microphone transcript.'})
voice = Transcriber('synthetic-local-key', transport=httpx.MockTransport(fixture))
model = MockPlannerModel(('{"kind":"answer","text":"Synthetic account response."}',))
serve(Path(sys.argv[1]), int(sys.argv[2]), model=model, voice=voice, accounts=True,
      dynamic_workspace=True, managed=True)
"""
PASSWORD = "Synthetic password 3951"


def auth(page, email, name=None):
    if name:
        page.get_by_role("button", name="Create an account", exact=True).click()
        page.get_by_label("Display name").fill(name)
    page.get_by_label("Email", exact=True).fill(email)
    page.locator("#account-password").fill(PASSWORD)
    page.get_by_role("button", name="Create account" if name else "Sign in", exact=True).click()
    expect(page.locator("#shell")).to_be_visible(timeout=15000)


def test_browser(browser, url, capture):
    desktop = browser.new_context(viewport={"width": 1440, "height": 980}, permissions=["microphone"])
    page = desktop.new_page()
    page.set_default_timeout(9000)
    errors, requests, audio_posts = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append(request.url) if not request.url.startswith(url) else None)
    page.on("request", lambda request: audio_posts.append(request.url) if request.url.endswith("/api/voice") else None)
    page.goto(url)
    expect(page.get_by_role("heading", name="Sign in to your workspace")).to_be_visible()
    screenshot(page, capture, "account-sign-in.png")
    auth(page, "alice@example.test", "Alice Example")
    expect(page.get_by_role("heading", name="Welcome, Alice Example")).to_be_visible()

    page.get_by_role("button", name="Account menu").click()
    page.get_by_label("Appearance", exact=True).select_option("dark")
    page.get_by_role("button", name="Save profile", exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    screenshot(page, capture, "account-profile-dark.png")
    page.get_by_role("button", name="Account menu").click()
    screenshot(page, capture, "account-settings-dark.png")
    page.get_by_role("button", name="Close dialog").click()

    conversation(page, "Synthetic private conversation")
    expect(page.get_by_text("Synthetic account response.", exact=True)).to_be_visible()
    page.get_by_role("button", name="Options for Synthetic private conversation").click()
    page.get_by_role("button", name="Rename", exact=True).click()
    page.get_by_label("Conversation title").fill("Alice notes")
    page.get_by_role("button", name="Save title").click()
    expect(page.get_by_role("button", name="Alice notes", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Alice notes", exact=True)).to_be_visible()

    page.get_by_role("button", name="Dictate a message").click()
    page.get_by_role("button", name="Record", exact=True).click()
    expect(page.get_by_text("Recording · up to 30 seconds", exact=True)).to_be_visible()
    page.get_by_role("button", name="Cancel recording").click()
    expect(page.get_by_role("dialog")).to_be_hidden()
    assert not audio_posts

    page.get_by_role("button", name="Dictate a message").click()
    page.get_by_role("button", name="Record", exact=True).click()
    expect(page.get_by_text("Recording · up to 30 seconds", exact=True)).to_be_visible()
    expect(page.locator(".dictation-clock")).to_have_text("0:01")
    screenshot(page, capture, "account-dictation.png")
    page.get_by_role("button", name="Stop recording").click()
    expect(page.get_by_role("dialog")).to_contain_text("shares this audio with Groq")
    assert not audio_posts
    page.get_by_role("button", name="Send audio to Groq").click()
    expect(page.get_by_role("textbox", name="Message or objective")).to_have_value("Synthetic microphone transcript.")
    assert len(audio_posts) == 1
    assert page.locator("#messages").get_by_text("Synthetic microphone transcript.").count() == 0

    mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    other = mobile.new_page()
    other.add_init_script("navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('Denied', 'NotAllowedError'); };")
    other.goto(url)
    expect(other.get_by_role("heading", name="Sign in to your workspace")).to_be_visible()
    other.get_by_role("button", name="Switch theme").click()
    other.get_by_role("button", name="Create an account", exact=True).click()
    expect(other.get_by_label("Display name")).to_be_visible()
    screenshot(other, capture, "account-register-mobile.png")
    other.get_by_role("button", name="Use an existing account").click()
    auth(other, "bob@example.test", "Bob Example")
    expect(other.get_by_role("heading", name="Welcome, Bob Example")).to_be_visible()
    other.get_by_role("button", name="Toggle history").click()
    expect(other.get_by_text("No conversations yet.", exact=True)).to_be_visible()
    assert other.get_by_text("Alice notes", exact=True).count() == 0
    other.get_by_role("button", name="Close history").click()
    other.get_by_role("button", name="Dictate a message").click()
    other.get_by_role("button", name="Record", exact=True).click()
    expect(other.get_by_role("dialog")).to_contain_text("Microphone access was denied")
    other.get_by_role("button", name="Cancel recording").click()

    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out", exact=True).click()
    expect(page.get_by_role("heading", name="Sign in to your workspace")).to_be_visible()
    auth(page, "alice@example.test")
    expect(page.get_by_role("button", name="Alice notes", exact=True)).to_be_visible()
    page.get_by_role("button", name="Options for Alice notes").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("Saved workflows, approvals, evidence and files remain")
    page.get_by_role("button", name="Delete conversation", exact=True).click()
    expect(page.get_by_text("No conversations yet.", exact=True)).to_be_visible()
    assert not requests and not errors, (requests, errors)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", default="chrome", choices=("msedge", "chrome"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="ppae-account-ui-") as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        process = subprocess.Popen([sys.executable, "-c", SERVER, directory, str(port)], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True)
        try:
            assert process.stdout.readline().strip() == f"Workspace Agent at {url}"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=args.channel, args=["--use-fake-device-for-media-stream"])
                test_browser(browser, url, args.screenshots)
                browser.close()
        finally:
            process.terminate()
            process.wait(timeout=10)
    print("Browser account and dictation smoke passed with synthetic fixtures.")


if __name__ == "__main__":
    main()
