from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from backend.llm.planning_model import ModelReply
from backend.product.assistant import Assistant
from backend.product.desktop_apps import DesktopApps, field_value
from backend.product.dynamic import DynamicRuntime, Proposal
from backend.product.local_artifacts import LocalArtifacts
from backend.product.operator_tools import BrowserTool


class Model:
    name = "test-provider"
    disclosure_destination = "https://example.test/model"

    def __init__(self, **response):
        self.response = response
        self.requests = []

    def generate(self, prompt, *, timeout):
        self.requests.append(json.loads(prompt.user))
        assert timeout == 35
        return ModelReply(json.dumps(self.response))


def create(tmp_path, model, **tools):
    (tmp_path / "inputs").mkdir(exist_ok=True)
    artifacts = LocalArtifacts(tmp_path, (), **tools)
    runtime = DynamicRuntime(tmp_path, artifacts, model)
    return Assistant(runtime), runtime


def approve(runtime, run, **flags):
    runtime.approve_digest(run["id"], runtime.public_details(run)["approval_digest"], **flags)
    return runtime.advance(run["id"])


def test_conversation_reuses_persisted_context_without_dispatch(tmp_path):
    model = Model(kind="answer", text="A concise explanation.")
    assistant, runtime = create(tmp_path, model)
    with pytest.raises(PermissionError):
        assistant.message("Explain durable execution.", None, False)
    assert not model.requests
    conversation = assistant.message("Explain durable execution.", None, True)
    reopened, _ = create(tmp_path, model)
    model.response = {"kind": "workflow", "text": "Review a plan first.", "objective": "Summarize the selected file."}
    answer = reopened.message("Summarize my file instead.", conversation["id"], True)
    assert answer["reply"]["kind"] == "workflow"
    assert model.requests[-1]["context"][0]["text"] == "Explain durable execution."
    assert len(reopened.messages(conversation["id"])) == 4
    assert reopened.history() == [{"id": conversation["id"], "title": "Explain durable execution."}]
    assert not runtime.history()


def test_first_workflow_retains_the_users_destination(tmp_path):
    model = Model(kind="workflow", text="Review a plan first.", objective="Create a folder in Google Drive.")
    assistant, _ = create(tmp_path, model)
    request = "Make a folder in my local managed workspace."
    assert assistant.message(request, None, True)["reply"]["objective"] == request


def test_managed_folder_and_word_document_verify_and_download(tmp_path):
    from backend.product.office import extract_document

    text = "A solar panel converts light into electricity."
    proposal = Proposal.model_validate({"unsupported": [], "tasks": [
        {"id": "document", "tool": "managed-file", "title": "Write Word brief", "inputs": [],
         "arguments": {"action": "write-document", "path": "Notes/panel.docx", "title": "Solar energy", "text": text}},
        {"id": "folder", "tool": "managed-file", "title": "Create folder", "inputs": [],
         "arguments": {"action": "mkdir", "path": "Notes"}},
    ]})
    _, runtime = create(tmp_path, Model(), managed=True)
    run = runtime.preview_proposal(proposal, model="test-provider")
    assert [(step["id"], step["needs"]) for step in run["steps"]] == [("folder", []), ("document", ["folder"])]
    destination = tmp_path / "managed" / "Notes" / "panel.docx"
    assert not destination.parent.exists()
    first = approve(runtime, run, authorize_operator=True)
    assert [step["status"] for step in first["steps"]] == ["verified", "needs-approval"]
    assert destination.parent.is_dir() and not destination.exists()
    _, reopened = create(tmp_path, Model(), managed=True)
    completed = approve(reopened, reopened.get(run["id"]), authorize_operator=True)
    assert [step["status"] for step in completed["steps"]] == ["verified", "verified"]
    name, raw = reopened.download(run["id"], "document")
    assert name == destination.name and raw == destination.read_bytes()
    assert extract_document(raw, ".docx") == "Solar energy\n" + text
    assert reopened.public_details(completed)["artifacts"][1]["path"] == "managed/Notes/panel.docx"
    destination.write_bytes(b"modified")
    with pytest.raises(ValueError, match="verified receipt"):
        reopened.download(run["id"], "document")


def test_groq_managed_document_uses_task_title_when_recipe_omits_it(tmp_path):
    # The captured model put the title on the task and omitted the duplicate recipe field.
    proposal = Proposal.model_validate({"unsupported": [], "tasks": [
        {"id": "folder-create", "tool": "managed-file", "title": "Create folder", "inputs": [],
         "arguments": {"action": "mkdir", "path": "Test Folder"}},
        {"id": "doc-create", "tool": "managed-file", "title": "Create AI doc",
         "inputs": ["task:folder-create.result"],
         "arguments": {"action": "write-document", "path": "Test Folder/AI_explanation.docx",
                       "text": "Artificial intelligence can learn patterns from data."}},
    ]})
    assistant, runtime = create(tmp_path, Model(), managed=True)
    managed = next(tool for tool in assistant.tools() if tool["name"] == "managed-file")
    assert managed["argument_fields"]["write-document"] == ["action", "path", "title", "text"]
    run = approve(runtime, runtime.preview_proposal(proposal, model="test-provider"), authorize_operator=True)
    action, = runtime.public_details(run)["operator_actions"].values()
    assert action["input"] == {**proposal.tasks[1].arguments, "title": "Create AI doc"}
    assert run["steps"][1]["needs"] == ["folder-create"]
    wrong_path = proposal.tasks[1].model_copy(update={"arguments": {**proposal.tasks[1].arguments,
                                                                  "path": "Elsewhere/AI_explanation.docx"}})
    with pytest.raises(ValueError, match=r"tasks\.1\.inputs"):
        runtime.preview_proposal(proposal.model_copy(update={"tasks": [proposal.tasks[0], wrong_path]}),
                                 model="test-provider")


def test_managed_document_preserves_explicit_heading_from_the_objective(tmp_path):
    proposal = Proposal.model_validate({"unsupported": [], "tasks": [
        {"id": "document", "tool": "managed-file", "title": "Write Word document Notes.docx", "inputs": [],
         "arguments": {"action": "write-document", "path": "Notes.docx", "text": "Use the library for source research."}},
    ]})
    _, runtime = create(tmp_path, Model(), managed=True)
    run = runtime.preview_proposal(proposal, model="test-provider", goal=
        "Create a Word document named Notes.docx with the heading Library Research and a short explanation.")
    action, = runtime.public_details(run)["operator_actions"].values()
    assert action["input"]["title"] == "Library Research"


def test_replan_keeps_dispatched_evidence_and_clears_former_unfinished_approval(tmp_path):
    first = {"id": "first", "tool": "write-txt", "title": "Copy source", "inputs": ["input:source.txt.text"]}
    last = {"id": "last", "tool": "write-txt", "title": "Prepare output", "inputs": ["task:first.result"]}
    model = Model(tasks=[first, last], unsupported=[])
    assistant, runtime = create(tmp_path, model)
    runtime.artifacts.upload("source.txt", b"Synthetic context")
    preview = runtime.preview_proposal(Proposal.model_validate(model.response), model=model.name)
    started = approve(runtime, preview)
    assert [step["status"] for step in started["steps"]] == ["verified", "needs-approval"]
    previous_digest = runtime.public_details(started)["approval_digest"]
    runtime.approve_digest(started["id"], previous_digest)
    revised = assistant.replan(started["id"], "Revalidate and keep approved evidence", True)
    assert [step["status"] for step in revised["steps"]] == ["verified", "needs-approval"]
    assert revised["steps"][0]["preserved"]
    with pytest.raises(ValueError, match="no longer matches"):
        runtime.approve_digest(started["id"], previous_digest)
    final = approve(runtime, revised)
    assert all(step["status"] == "verified" for step in final["steps"])
    assert [event["target"] for event in final["events"] if event.get("role") == "mutation"] == [
        final["steps"][0]["target"], final["steps"][1]["target"]]


def test_replan_refuses_to_replace_dispatched_task(tmp_path):
    valid = {"id": "first", "tool": "write-txt", "title": "Preserve", "inputs": ["input:source.txt.text"]}
    model = Model(tasks=[valid], unsupported=[])
    assistant, runtime = create(tmp_path, model)
    runtime.artifacts.upload("source.txt", b"Evidence")
    run = approve(runtime, runtime.preview_proposal(Proposal.model_validate(model.response), model=model.name))
    model.response = {"tasks": [{**valid, "title": "Alter"}], "unsupported": []}
    with pytest.raises(PermissionError, match="retained exactly"):
        assistant.replan(run["id"], "Make a change", True)
    assert runtime.get(run["id"])["steps"][0]["label"] == "Preserve"


def test_managed_file_hash_and_no_overwrite(tmp_path):
    assistant, runtime = create(tmp_path, Model(), managed=True)
    tools = {entry["name"]: entry for entry in assistant.tools()}
    assert tools["managed-file"]["approval"] == ["stage_digest", "authorize_operator"]
    assert "windows-application" not in tools
    scope = runtime.artifacts.managed.root
    (scope / "report.txt").write_bytes(b"Synthetic")
    recipe = {"action": "copy", "path": "report.txt", "destination": "copy.txt",
              "sha256": sha256(b"Synthetic").hexdigest()}
    with pytest.raises(ValueError):
        assistant.operator_preview("managed-file", {**recipe, "destination": "../outside.txt"})
    with pytest.raises(ValueError):
        assistant.operator_preview("managed-file", {**recipe, "destination": "nul.txt"})
    run = assistant.operator_preview("managed-file", recipe)
    final = approve(runtime, run, authorize_operator=True)
    assert final["steps"][0]["status"] == "verified"
    (scope / "copy.txt").write_bytes(b"Operator changed destination")
    other = assistant.operator_preview("managed-file", recipe)
    assert approve(runtime, other, authorize_operator=True)["steps"][0]["status"] == "uncertain"
    assert (scope / "copy.txt").read_bytes() == b"Operator changed destination"
    assert runtime.advance(run["id"])["steps"][0]["status"] == "uncertain"


def test_bounded_browser_replan_requires_exact_disclosure_and_action_consent(tmp_path):
    url = "https://example.com/"
    browser = BrowserTool(["https://example.com"])
    sample = {"url": url, "text": "Public fixture", "sha256": "5" * 64,
              "controls": [{"id": "next", "tag": "A", "label": "Next"}]}
    browser.run = lambda *args: json.dumps({"observations": [sample]})
    model = Model(tool="browser-workflow", recipe={"steps": [
        {"action": "navigate", "url": url}, {"action": "click", "selector": "#next"}, {"action": "inspect"}]})
    assistant, runtime = create(tmp_path, model, browser=browser)
    start = assistant.operator_preview("browser-workflow", {
        "steps": [{"action": "navigate", "url": url}, {"action": "inspect"}]})
    first = approve(runtime, start, authorize_operator=True)
    context = assistant.operator_context(first["id"], "next-action", "Open next resource")
    with pytest.raises(PermissionError):
        assistant.operator_plan(first["id"], "next-action", context["objective"], "wrong", True)
    assert not model.requests
    next_step = assistant.operator_plan(first["id"], "next-action", context["objective"], context["digest"], True)
    view = runtime.public_details(next_step)
    assert list(view["operator_actions"].values())[0]["input"]["page_sha256"] == sample["sha256"]
    with pytest.raises(PermissionError):
        runtime.approve_digest(next_step["id"], view["approval_digest"])
    assert approve(runtime, next_step, authorize_operator=True)["steps"][0]["status"] == "verified"
    with pytest.raises(PermissionError):
        assistant.operator_plan(first["id"], "next-action", context["objective"], context["digest"], True)
    assert len(model.requests) == 1


def test_browser_submit_requires_separate_exact_flag(tmp_path):
    url = "https://example.com/"
    assistant, runtime = create(tmp_path, Model(), browser=BrowserTool(["https://example.com"]))
    run = assistant.operator_preview("browser-workflow", {
        "steps": [{"action": "navigate", "url": url}, {"action": "submit", "selector": "#send"}],
        "expect_text": "Confirmed", "request": {"url": url, "method":"POST", "body": "synthetic=1",
                                                "content_type": "application/x-www-form-urlencoded"}})
    digest = runtime.public_details(run)["approval_digest"]
    with pytest.raises(PermissionError, match="separate approval"):
        runtime.approve_digest(run["id"], digest, authorize_operator=True)


def test_browser_same_origin_spa_fragments_do_not_relax_submission_route():
    browser = BrowserTool(["https://example.com"])
    assert browser.origin_allowed("https://example.com/app#/filter")
    assert not browser.origin_allowed("https://other.example/app#/filter")
    recipe = {"steps": [{"action": "navigate", "url": "https://example.com/app#/filter"},
                        {"action": "submit", "selector": "#send"}],
              "request": {"url": "https://example.com/#send", "method": "POST", "body": "value=1",
                          "content_type": "application/x-www-form-urlencoded"}, "expect_text": "Done"}
    with pytest.raises(ValueError, match="exact POST"):
        browser.validate(json.dumps(recipe), "browser-workflow")


def test_download_uses_restricted_same_origin_transport():
    calls = []

    def transport(url, headers, *, method, limit):
        calls.append((url, method, limit))
        return 200, {"content-disposition": "attachment; filename=fixture.txt"}, b"fixture content"

    browser = BrowserTool(["https://example.com", "https://other.example"], transport=transport)
    cookies = lambda urls: []
    with pytest.raises(PermissionError):
        browser.download_link("https://example.com/start", "https://other.example/file", True, cookies)
    assert not calls
    assert browser.download_link("https://example.com/start", "/file", False, cookies) == b"fixture content"
    assert calls == [("https://example.com/file", "GET", 2_000_000)]


def test_desktop_configuration_limits_controls_and_binds_executable(tmp_path):
    executable = tmp_path / "test.exe"
    executable.write_bytes(b"one")
    apps = DesktopApps({"app": {"exe": str(executable), "class": "Test", "editable": ["text"]}})
    prior = apps.binding("app")
    executable.write_bytes(b"two")
    assert apps.binding("app") != prior
    with pytest.raises(PermissionError):
        apps.validate('{"app":"app","action":"set-value","control":"other","before":"","value":"x"}')


def test_rich_edit_removes_only_its_structural_final_mark():
    iface = SimpleNamespace(CurrentValue=" synthetic \r")
    rich = SimpleNamespace(iface_value=iface, class_name=lambda: "RICHEDIT50W")
    plain = SimpleNamespace(iface_value=iface, class_name=lambda: "Edit")
    assert field_value(rich) == " synthetic "
    assert field_value(plain) == " synthetic \r"
