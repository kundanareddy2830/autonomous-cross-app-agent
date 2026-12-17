"""Opt-in tools for one workspace. Commands are data, never shell or page code."""

import json
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from mimetypes import guess_type
from pathlib import Path
import re
from urllib.parse import urljoin

from .research_web import exchange, public_url

WEB = {"search-web", "extract-website"}
BROWSER = {"browser-workflow", "browser-download"}
DESKTOP = {"windows-notepad", "windows-screenshot"}
MANAGED = {"managed-file", "windows-application"}
OPERATOR_TOOLS = WEB | BROWSER | DESKTOP | MANAGED


def matches_submission(expected, url, method, content_type, data, upload):
    if (url, method) != (expected["url"], "POST") or not data or len(data) > 2_012_000:
        return False
    if expected["content_type"] != "multipart/form-data":
        return content_type == expected["content_type"] and data == expected["body"].encode()
    if not upload or not content_type.startswith("multipart/form-data;") or any(c in content_type for c in "\r\n"):
        return False
    envelope = BytesParser(policy=policy.default).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + data)
    if not envelope.is_multipart() or envelope.defects:
        return False
    parts = list(envelope.iter_parts())
    if len(parts) != 1 or parts[0].is_multipart() or parts[0].defects:
        return False
    part = parts[0]
    return (part.get_content_disposition() == "form-data"
            and part.get_param("name", header="content-disposition") == expected["body"]
            and part.get_filename() == upload["name"] and part.get_content_type() == upload["mimeType"]
            and part.get_payload(decode=True) == upload["buffer"])


def recipe(value, required, optional=()):
    data = json.loads(value)
    if not isinstance(data, dict) or not set(required) <= data.keys() or not data.keys() <= set(required) | set(optional):
        raise ValueError("Invalid tool recipe")
    return data


class BrowserTool:
    def __init__(self, origins, *, storage_state=None, channel="msedge", transport=None):
        self.origins = frozenset(origins)
        for origin in self.origins:
            host, path = public_url(origin)
            if origin != f"https://{host}" or path != "/":
                raise ValueError("Browser permission must be an exact HTTPS origin")
        self._state = storage_state.read_bytes() if storage_state else None
        self.channel = channel
        self._transport = transport
        if self._state and len(self._state) > 262_144:
            raise ValueError("Browser session exceeds limit")

    def state_fingerprint(self):
        return sha256(self._state).hexdigest() if self._state else None

    def origin_allowed(self, url):
        try:
            if not isinstance(url, str) or len(url) > 2048 or any(ord(char) < 33 for char in url):
                return False
            # SPA fragments belong to the document, never to the routed network request.
            host, _ = public_url(url.partition("#")[0])
        except ValueError:
            return False
        return f"https://{host}" in self.origins

    def validate(self, value, tool):
        spec = recipe(value, ("steps",), ("request", "expect_text", "page_sha256"))
        guard = spec.get("page_sha256")
        if guard is not None and (not isinstance(guard, str) or not re.fullmatch(r"[a-f0-9]{64}", guard)):
            raise ValueError("Invalid browser observation fingerprint")
        steps = spec["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
            raise ValueError("Use one to twelve browser steps")
        keys = {"navigate": {"url"}, "inspect": set(), "click": {"selector"}, "fill": {"selector", "value"},
                "type": {"selector", "value"}, "select": {"selector", "value"}, "upload": {"selector", "file"},
                "download": {"selector"}, "submit": {"selector"}}
        for step in steps:
            if not isinstance(step, dict):
                raise ValueError("Expected a browser step object")
            action = step.get("action")
            if action not in keys or set(step) != {"action", *keys[action]}:
                raise ValueError("Unrecognized browser operation")
            if any(not isinstance(v, str) or len(v) > 2000 for v in step.values()):
                raise ValueError("Browser argument exceeds limits")
            if action == "navigate" and not self.origin_allowed(step["url"]):
                raise PermissionError("Website origin is outside browser permission")
            if action == "upload":
                file = recipe(step["file"], ("name", "sha256", "bytes"))
                if (not isinstance(file["name"], str) or not re.fullmatch(r"[a-z0-9_-]+\.(pdf|docx|xlsx|pptx)", file["name"])
                        or not isinstance(file["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", file["sha256"])
                        or type(file["bytes"]) is not int or not 0 < file["bytes"] <= 2_000_000):
                    raise ValueError("Upload needs an approved binary workspace descriptor")
        if steps[0]["action"] != "navigate":
            raise ValueError("Begin with a fresh authorized navigation")
        submits = sum(step["action"] == "submit" for step in steps)
        uploads = sum(step["action"] == "upload" for step in steps)
        request = spec.get("request")
        signal = spec.get("expect_text")
        if signal is not None and (not isinstance(signal, str) or not 1 <= len(signal.strip()) <= 300):
            raise ValueError("Use bounded observable confirmation text")
        if submits:
            if (submits != 1 or not spec.get("expect_text") or not isinstance(request, dict)
                    or set(request) != {"url", "method", "body", "content_type"} or request["method"] != "POST"
                    or not self.origin_allowed(request["url"]) or "#" in request["url"] or not isinstance(request["body"], str)
                    or len(request["body"]) > 12000 or request["content_type"] not in (
                        "application/x-www-form-urlencoded", "application/json", "multipart/form-data")
                    or uploads != int(request["content_type"] == "multipart/form-data")):
                raise ValueError("A submission needs one exact POST and a visible confirmation")
        elif request is not None or uploads:
            raise ValueError("A POST or upload requires an explicit submission")
        if (tool == "browser-download") != (steps[-1]["action"] == "download") or any(
            step["action"] == "download" for step in steps[:-1]
        ):
            raise ValueError("Use browser-download with a final download step")
        return spec

    def submission_key(self, value, tool):
        spec = self.validate(value, tool)
        if "request" not in spec:
            return None
        upload = next((json.loads(step["file"]) for step in spec["steps"] if step["action"] == "upload"), None)
        return sha256(json.dumps([spec["request"], upload], sort_keys=True).encode()).hexdigest()

    def download_link(self, page_url, href, marked, cookies):
        target = urljoin(page_url, href)
        current, _ = public_url(page_url.partition("#")[0])
        host, _ = public_url(target)
        if current != host or not self.origin_allowed(target):
            raise PermissionError("Downloads must use an approved same-origin link")
        headers = {"accept-encoding": "identity"}
        if selected := cookies([target]):
            headers["cookie"] = "; ".join(f"{item['name']}={item['value']}" for item in selected)
        status, response, raw = (self._transport or exchange)(
            target, headers, method="GET", limit=2_000_000)
        attachment = response.get("content-disposition", "").partition(";")[0].strip().lower() == "attachment"
        if (status != 200 or not (marked or attachment) or not 0 < len(raw) <= 2_000_000
                or response.get("content-encoding", "identity") != "identity"):
            raise ConnectionError("The selected link did not return a bounded downloadable file")
        return raw

    def run(self, tool, value, workspace_file):
        from playwright.sync_api import sync_playwright

        spec = self.validate(value, tool)
        submitted = False
        accepted = False
        sending = False
        snapshots = []
        request_count = 0
        upload = None
        with sync_playwright() as engine:
            browser = engine.chromium.launch(channel=self.channel, args=[
                "--disable-background-networking", "--disable-quic",
                "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
            context = browser.new_context(accept_downloads=True, service_workers="block",
                                          storage_state=json.loads(self._state) if self._state else None)
            context.route_web_socket("**/*", lambda route: route.close())

            def route_request(route):
                nonlocal submitted, accepted, request_count
                request = route.request
                expected = spec.get("request")
                request_count += 1
                if request_count > 64 or not self.origin_allowed(request.url):
                    route.abort()
                    return
                headers = {key: value for key, value in request.all_headers().items() if key in {
                    "accept", "accept-language", "content-type", "cookie", "origin", "referer", "user-agent"}}
                data = request.post_data_buffer
                approved_post = sending and not submitted and expected and matches_submission(
                    expected, request.url, request.method, headers.get("content-type", ""), data, upload)
                if request.method not in {"GET", "HEAD"} and not approved_post:
                    route.abort()
                    return
                if approved_post:
                    submitted = True
                headers["accept-encoding"] = "identity"
                try:
                    status, response, body = (self._transport or exchange)(
                        request.url, headers, method=request.method, data=data, limit=2_000_000)
                except (OSError, ValueError):
                    route.abort()
                    return
                if approved_post:
                    accepted = 200 <= status < 300
                if 300 <= status < 400 or response.get("content-encoding", "identity") != "identity":
                    route.abort()
                else:
                    route.fulfill(status=status, body=body, headers={key: value for key, value in response.items()
                                  if key in {"content-type", "content-disposition", "set-cookie", "content-security-policy"}})

            context.route("**/*", route_request)
            page = context.new_page()
            page.set_default_timeout(5000)
            page.set_default_navigation_timeout(12000)

            def observe():
                if page.locator('iframe[src*="captcha" i], [id*="captcha" i], [data-sitekey]').count():
                    raise PermissionError("Site challenge needs manual interaction")
                record = {"url": page.url, "text": page.locator("body").inner_text()[:4000],
                          "controls": page.locator("a,button,input,select,textarea").evaluate_all(
                              """els => els.filter(e => e.getClientRects().length && e.type !== 'password')
                              .slice(0, 30).map(e => ({
                                  tag:e.tagName, id:e.id.slice(0,64), name:(e.getAttribute('name') || '').slice(0,64),
                                  role:(e.getAttribute('role') || '').slice(0,32),
                                  type:e.type || null, label:(e.getAttribute('aria-label') || e.innerText || '').slice(0,100)
                              }))""")}
                return {**record, "sha256": sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()}

            try:
                for step in spec["steps"]:
                    operation = step["action"]
                    if operation == "navigate":
                        page.goto(step["url"], wait_until="domcontentloaded")
                        if not self.origin_allowed(page.url):
                            raise ConnectionError("Expected navigation was unavailable")
                        if spec.get("page_sha256") and observe()["sha256"] != spec["page_sha256"]:
                            raise ConnectionError("Browser state changed before the approved action")
                    elif operation == "inspect":
                        snapshots.append(observe())
                    else:
                        observe()
                        selector = page.locator(step["selector"])
                        if selector.count() != 1:
                            raise ValueError("Browser selector must resolve to one element")
                        if selector.get_attribute("type") == "password":
                            raise PermissionError("Passwords require manual operator input")
                        match operation:
                            case "click":
                                selector.click()
                            case "submit":
                                if spec["expect_text"] in page.locator("body").inner_text():
                                    raise PermissionError("The confirmation was present before submission")
                                sending = True
                                selector.click()
                                sending = False
                                if not submitted or not accepted:
                                    raise ConnectionError("Approved request has no verified response")
                            case "fill":
                                selector.fill(step["value"])
                                if selector.input_value() != step["value"]:
                                    raise ConnectionError("Filled value differs")
                            case "type":
                                selector.press_sequentially(step["value"])
                                if not selector.input_value().endswith(step["value"]):
                                    raise ConnectionError("Typed value differs")
                            case "select":
                                if selector.select_option(step["value"]) != [step["value"]]:
                                    raise ConnectionError("Selected value differs")
                            case "upload":
                                descriptor = json.loads(step["file"])
                                upload = {"name": descriptor["name"],
                                          "mimeType": guess_type(descriptor["name"])[0] or "application/octet-stream",
                                          "buffer": workspace_file(descriptor)}
                                selector.set_input_files(upload)
                            case "download":
                                if not selector.evaluate("element => element.tagName === 'A'") or not (
                                    href := selector.get_attribute("href")
                                ):
                                    raise ValueError("Choose an observed downloadable link")
                                return self.download_link(page.url, href, selector.get_attribute("download") is not None,
                                                          context.cookies)
                expected = spec.get("expect_text")
                body = page.locator("body").inner_text()
                if expected and expected not in body:
                    raise ConnectionError("Expected page evidence unavailable")
                evidence = {"url": page.url, "title": page.title()[:250],
                            "observations": snapshots[-1:], "final_text": body[:4000]}
                result = json.dumps(evidence, ensure_ascii=False)
                if len(result) > 15500:
                    raise ValueError("Browser evidence exceeds the result limit")
                return result
            finally:
                context.close()
                browser.close()


class NotepadTool:
    def __init__(self):
        self.window_id = None
        self.text = ""

    def validate(self, value):
        spec = recipe(value, ("action",), ("text",))
        action = spec["action"]
        if action not in {"launch", "inspect", "set-text", "append-text", "focus", "click-editor",
                          "clear-editor", "close-empty", "screenshot"}:
            raise ValueError("Unsupported Notepad action")
        if action in {"set-text", "append-text"}:
            if not isinstance(spec.get("text"), str) or len(spec["text"]) > 4000:
                raise ValueError("Text is missing or too long")
        elif "text" in spec:
            raise ValueError("Unexpected text argument")
        return spec

    @staticmethod
    def _trusted(window):
        import os
        from pywinauto.application import process_module

        image = Path(process_module(window.element_info.process_id))
        classic = Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe"
        packages = Path(os.environ["ProgramFiles"]) / "WindowsApps"
        return image == classic or (image.name.lower() == "notepad.exe" and image.parent.name == "Notepad"
            and image.parent.parent.parent == packages
            and re.fullmatch(r"Microsoft\.WindowsNotepad_[\d.]+_(x64|x86|arm64)__8wekyb3d8bbwe", image.parent.parent.name)
            is not None)

    @staticmethod
    def _editor(window):
        if len(window.descendants(control_type="TabItem")) > 1:
            raise PermissionError("Notepad window contains multiple documents")
        edits = window.descendants(control_type="Edit") or window.descendants(control_type="Document")
        editors = [edit for edit in edits if edit.is_visible() and edit.is_enabled()]
        if len(editors) != 1:
            raise ConnectionError("Expected one accessible editor")
        return editors[0]

    def _launch(self, desktop):
        import os
        import subprocess
        from pywinauto.timings import wait_until_passes

        windows = desktop.windows(class_name="Notepad")
        if self.window_id and any((w.handle, w.element_info.process_id) == self.window_id for w in windows):
            raise ValueError("The workspace already has an active Notepad")

        def new_window(exclude):
            matches = [w for w in desktop.windows(class_name="Notepad") if w.handle not in exclude and self._trusted(w)]
            if len(matches) != 1:
                raise ConnectionError("Expected one new Notepad window")
            return matches[0]

        if not windows:
            subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe")])
            window = wait_until_passes(5, 0.2, new_window, (ConnectionError,), set())
            try:
                if self._editor(window).iface_value.CurrentValue == "":
                    return window
            except (ConnectionError, PermissionError):
                pass
            windows = [window]

        # Restored tabs stay in their original window. Bind only a new blank window.
        anchor = next((w for w in windows if self._trusted(w)), None)
        if anchor is None:
            raise PermissionError("No trusted Notepad window could open a new document")
        items = [item for item in anchor.descendants(control_type="MenuItem")
                 if item.element_info.automation_id == "File"]
        if len(items) != 1:
            raise ConnectionError("Notepad File menu is unavailable")
        items[0].invoke()
        menus = desktop.windows(process=anchor.element_info.process_id)
        items = [item for menu in menus for item in menu.descendants(control_type="MenuItem")
                 if item.window_text() == "New window"]
        if len(items) != 1:
            raise ConnectionError("Notepad New window command is unavailable")
        prior = {w.handle for w in desktop.windows(class_name="Notepad")}
        items[0].invoke()
        return wait_until_passes(5, 0.2, new_window, (ConnectionError,), prior)

    def run(self, tool, value, workspace_file):
        from io import BytesIO
        from pywinauto import Application, Desktop

        spec = self.validate(value)
        action = spec["action"]
        if (tool == "windows-screenshot") != (action == "screenshot"):
            raise ValueError("Use the screenshot tool for screenshot requests")
        if action == "launch":
            window = self._launch(Desktop(backend="uia"))
            if self._editor(window).iface_value.CurrentValue != "":
                raise PermissionError("New Notepad document is not empty")
            self.window_id = (window.handle, window.element_info.process_id)
            self.text = ""
        if not self.window_id:
            raise ConnectionError("The workspace Notepad is unavailable")
        handle, pid = self.window_id
        target = Application(backend="uia").connect(handle=handle, timeout=5).window(handle=handle)
        window = target.wrapper_object()
        if window.element_info.process_id != pid or not self._trusted(window):
            raise PermissionError("Unexpected application window")
        edit = self._editor(window)
        editor = edit.iface_value
        text = editor.CurrentValue
        if text != self.text:
            raise PermissionError("Notepad text changed outside the workspace action")
        if action == "close-empty":
            from pywinauto.timings import wait_until
            from win32gui import IsWindow

            if text:
                raise PermissionError("Clear the test text before closing Notepad")
            window.close()
            wait_until(5, 0.2, lambda: not IsWindow(handle))
            self.window_id = None
            return json.dumps({"closed": True, "saved": False})
        if action == "focus":
            window.set_focus()
        if action == "screenshot":
            stream = BytesIO()
            window.capture_as_image().save(stream, format="PNG")
            return stream.getvalue()
        if action == "click-editor":
            window.set_focus()
            edit.click_input()
            if not edit.has_keyboard_focus():
                raise ConnectionError("Editor focus could not be verified")
        if action in {"set-text", "append-text", "clear-editor"}:
            expected = (text if action == "append-text" else "") + spec.get("text", "")
            editor.SetValue(expected)
            text = editor.CurrentValue
            if text != expected:
                raise ConnectionError("Accessibility read-back differs")
            self.text = text
        controls = [{"name": item.window_text()[:100], "role": item.element_info.control_type}
                    for item in window.children()[:30]]
        return json.dumps({"window": window.window_text(), "text": (text or "")[:8000], "controls": controls})
