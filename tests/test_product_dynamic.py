from hashlib import sha256
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.llm.hosted import HostedPlannerModel
from backend.product.dynamic import DynamicRuntime, approval_hash
from backend.product.local_artifacts import LocalArtifacts
from backend.product.server import public_run


def node(identity, tool, *inputs):
    return {"id": identity, "tool": tool, "title": identity, "inputs": list(inputs)}


def setup(tmp_path, nodes, *, unsupported=()):
    incoming = tmp_path / "inputs"
    incoming.mkdir()
    (incoming / "doc.json").write_text('{"fact":"approved","private":"not sent to the model"}')
    (incoming / "data.csv").write_text("week,count\n1,10\n2,15\n")
    reply = json.dumps({"tasks": nodes, "unsupported": list(unsupported)})
    model = MockPlannerModel((reply,))
    provider = LocalArtifacts(tmp_path, ("doc.json", "data.csv"))
    return DynamicRuntime(tmp_path, provider, model), model


def approve(runtime, record):
    return runtime.approve_digest(record["id"], approval_hash(record["proposed"]))


def status(record):
    return {step["id"]: step["status"] for step in record["steps"]}


def test_twenty_task_dynamic_chain_finishes_within_the_durable_budget(tmp_path):
    nodes = [node(f"t-{i}", "write-txt", "input:doc.json.fact" if i == 0 else f"task:t-{i-1}.result")
             for i in range(20)]
    runtime, _ = setup(tmp_path, nodes)
    run = runtime.preview("Produce a twenty-step chain")
    for _ in nodes:
        runtime.approve_digest(run["id"], runtime.public_details(run)["approval_digest"])
        run = runtime.advance(run["id"])
    assert set(status(run).values()) == {"verified"}
    assert len(run["steps"]) == 20 and run["remaining"] > 0
    assert sum(e["event"] == "charged" and e.get("role") == "mutation" for e in run["events"]) == 20


def test_malformed_planning_reply_can_be_corrected_to_a_conversational_answer(tmp_path):
    (tmp_path / "inputs").mkdir()
    model = MockPlannerModel(('{"text":"wrong response shape"}',
                              '{"tasks":[],"unsupported":[],"reply":{"kind":"answer","text":"The Moon reflects sunlight."}}'))
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), model)
    assert runtime.preview("Why does the Moon shine?") == {
        "reply": {"kind": "answer", "text": "The Moon reflects sunlight."}}
    assert runtime.history() == []


@pytest.mark.parametrize("invalid", ["nested-task", "oversized", "overdeep-json"])
def test_workflow_prompt_and_bounded_correction_keep_all_tasks(tmp_path, invalid):
    (tmp_path / "inputs").mkdir()
    nodes = [{**node(f"note-{i}", "write-txt"), "arguments": f"Note {i}", "filename": f"note-{i}.txt"}
             for i in range(8)]
    valid = json.dumps({"tasks": nodes, "unsupported": [], "reply": None})
    malformed = {
        "nested-task": json.dumps({"tasks": [*nodes[:4], [nodes[4]], *nodes[5:]], "unsupported": [], "reply": None}),
        "oversized": " " * 16_001,
        "overdeep-json": "[" * 2_000 + "]" * 2_000,
    }[invalid]
    prompts = []

    def transport(request, _timeout):
        body = json.loads(request.data)
        assert body["response_format"]["json_schema"]["strict"] is True
        instructions, objective = (item["content"] for item in body["messages"])
        assert '"unsupported":[],"reply":null' in instructions
        assert "structured arguments as a JSON object serialized inside a string" in instructions
        prompts.append(json.loads(objective))
        content = malformed if len(prompts) == 1 else valid
        return json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": content}}]}).encode()

    model = HostedPlannerModel(endpoint="https://api.groq.com/openai/v1/chat/completions",
                               model="openai/gpt-oss-20b", api_key="offline-test", transport=transport)
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), model)
    record = runtime.preview("Write eight independent local notes")
    assert len(prompts) == 2 and "previous_validation_error" not in prompts[0]
    assert "previous_validation_error" in prompts[1]
    if invalid == "nested-task":
        assert "tasks.4" in prompts[1]["previous_validation_error"]
    assert list(status(record)) == [task["id"] for task in nodes]


@pytest.mark.parametrize("tool,filename,text,expected", [
    ("write-docx", "Artificial_Intelligence.docx", "AI systems learn from examples.", "Artificial Intelligence\nAI systems"),
    ("write-xlsx", "Artificial_Intelligence.xlsx", "Area,Use\nMedicine,Screening", "Medicine,Screening"),
])
def test_original_content_uses_exact_named_output_and_needs_no_source(tmp_path, tool, filename, text, expected):
    from backend.product.office import extract_document

    (tmp_path / "inputs").mkdir()
    task = {"id": "report", "tool": tool, "title": "Artificial Intelligence", "inputs": [],
            "arguments": text, "filename": filename}
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()),
                             MockPlannerModel((json.dumps({"tasks": [task], "unsupported": []}),)))
    preview = runtime.preview("Create an original document", selected=[])
    detail = runtime.public_details(preview)
    assert detail["writes"][0]["draft"] == text
    runtime.approve_digest(preview["id"], detail["approval_digest"])
    final = runtime.advance(preview["id"])
    assert status(final)=={"report":"verified"}
    name, raw = runtime.download(preview["id"], "report")
    assert name == filename and (tmp_path / "outputs" / preview["id"] / filename).read_bytes() == raw
    assert expected in extract_document(raw, filename[filename.rindex("."):])


@pytest.mark.parametrize("read,write,references,write_inputs", [
    ("read-google-sheet", "write-google-sheet", ["input:google-sheet.period", "input:google-sheet.revenue"],
     ["input:google-drive.period", "input:google-drive.revenue"]),
    ("read-google-calendar", "insert-google-event",
     ["input:google-calendar.summary", "input:google-calendar.start", "input:google-calendar.end"],
     ["input:google-drive.period"]),
])
def test_same_resource_reads_rebind_to_verified_write(read, write, references, write_inputs):
    from backend.product.dynamic import PlanValidationError, Proposal, repair_connected_dependencies, validate_graph

    sources = {"google-drive": ["period", "revenue"], "google-sheet": ["period", "revenue"],
               "google-calendar": ["summary", "start", "end"]}
    tasks = [node("snapshot", read, *references), node("deck", "write-pptx", "task:snapshot.result"),
             node("writer", write, *write_inputs)]
    original = Proposal.model_validate({"tasks": tasks, "unsupported": []})
    repaired, changes = repair_connected_dependencies(original)
    assert original.tasks[1].inputs == ["task:snapshot.result"]
    ordered = validate_graph(repaired, sources, google_writes=True)
    assert [(task.id, task.needs) for task in ordered] == [("writer", []), ("deck", ["writer"])]
    assert changes[0]["removed_read"] == "snapshot"
    tasks[1]["tool"] = "write-xlsx"
    with pytest.raises(PlanValidationError):
        repair_connected_dependencies(Proposal.model_validate({"tasks": tasks, "unsupported": []}))


def test_connected_catalog_examples_match_strict_graph_contract():
    from backend.product.dynamic import PlanValidationError, Proposal, planner_catalog, validate_graph

    sources = {"google-drive": ["period", "revenue"], "google-sheet": ["period", "revenue"],
               "google-calendar": ["summary", "start", "end"]}
    catalog = planner_catalog(sources, google_writes=True)
    assert catalog["read-google-drive"]["exact_inputs_in_order"] == [
        "input:google-drive.period", "input:google-drive.revenue"]
    examples = [contract["example"] for contract in catalog.values() if "example" in contract]
    proposal = Proposal.model_validate({"tasks": examples, "unsupported": []})
    assert len(validate_graph(proposal, sources, google_writes=True)) == 5
    next(example for example in examples if example["tool"] == "read-google-drive")["inputs"].reverse()
    rejected = Proposal.model_validate({"tasks": examples, "unsupported": []})
    with pytest.raises(PlanValidationError, match="connected read contract"):
        validate_graph(rejected, sources, google_writes=True)
    assert "read-google-drive" not in planner_catalog({}, google_writes=False)


@pytest.mark.parametrize("suffix", [".docx", ".pdf", ".xlsx", ".pptx"])
def test_office_input_projection(tmp_path, suffix):
    from backend.product.office import write_document

    incoming = tmp_path / "inputs"
    incoming.mkdir()
    name = "notes" + suffix
    raw = write_document(suffix, "Review", "topic,count\nStock,42" if suffix == ".xlsx" else "Review stock 42.")
    (incoming / name).write_bytes(raw)
    source = LocalArtifacts(tmp_path, (name,)).source(name)
    assert source.fields["sha256"] == sha256(raw).hexdigest()
    assert "42" in source.fields["text"]


def test_actionable_safe_schema_and_graph_errors(tmp_path):
    from backend.product.dynamic import PlanValidationError

    runtime, _ = setup(tmp_path, [node("review", "extract-text", "input:secret-file.md.text")])
    with pytest.raises(PlanValidationError, match=r"tasks\.0\.inputs\.0") as error:
        runtime.preview("Prepare review")
    assert "secret-file" not in str(error.value)
    runtime.model = MockPlannerModel(('{"tasks":[],"unsupported":[],"private-detail":42}',))
    with pytest.raises(PlanValidationError, match="unknown_field") as error:
        runtime.preview("Prepare review")
    assert "private-detail" not in str(error.value)


def test_content_checks_distinguish_checklist_and_csv_errors():
    from backend.product.local_tools import TOOLS, content_valid

    source = ["# Notes\n## Tasks\nCheck stock\n### Audit\nVerify lead time"]
    result = TOOLS["write-checklist"].render("Shift", source)
    assert result.splitlines()[2:] == ["- [ ] Check stock", "- [ ] Verify lead time"]
    assert content_valid("write-checklist", result, source)
    assert not content_valid("write-checklist", result + "- [ ] # Notes\n", source)
    assert not content_valid("export-csv", "item,count\nlabels,8", ["item,count\nlabels,9"])


def test_actual_artifacts_restart_and_no_duplicate_dispatch(tmp_path):
    runtime, model = setup(tmp_path, [
        node("summary", "write-report", "task:extract.result", "task:stats.result"),
        node("extract", "extract-text", "input:doc.json.fact"),
        node("stats", "profile-csv", "input:data.csv.text"),
    ])
    record = runtime.preview("Make a document and data summary")
    run = record["id"]
    with pytest.raises(ValueError, match="no longer matches"):
        runtime.approve_digest(run, "0" * 64)
    approve(runtime, record)
    paused = runtime.advance(run, interrupt=True)
    assert status(paused)["extract"] == "uncertain"
    file = tmp_path / "outputs" / run / "extract.md"
    initial = (file.stat().st_mtime_ns, sha256(file.read_bytes()).hexdigest())

    resumed = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ("doc.json", "data.csv")), model)
    (tmp_path / "inputs" / "doc.json").write_text('{"fact":"approved","private":"different"}')
    next_stage = resumed.advance(run)
    assert status(next_stage) == {"extract": "verified", "stats": "verified", "summary": "needs-approval"}
    assert next_stage["steps"][0]["recovered"]
    approve(resumed, next_stage)
    final = resumed.advance(run)
    assert set(status(final).values()) == {"verified"}
    assert initial == (file.stat().st_mtime_ns, sha256(file.read_bytes()).hexdigest())
    assert final["steps"][0]["preserved"]
    assert "count,2,2,2,10,15,25" in (file.parent / "stats.csv").read_text()
    assert "count,2,2,2,10,15,25" in (file.parent / "summary.md").read_text()
    with closing(sqlite3.connect(resumed.path)) as db:
        assert db.execute("SELECT count(*) FROM horizon_intents").fetchone() == (3,)
    assert len(public_run(final, resumed)["artifacts"]) == 3


def test_stale_grant_and_changed_output_block_dependents_but_not_independent_work(tmp_path):
    runtime, _ = setup(tmp_path, [
        node("first", "extract-text", "input:doc.json.fact"),
        node("other", "export-csv", "input:data.csv.text"),
        node("next", "write-outline", "task:first.result"),
    ])
    original = runtime.preview("Prepare an outline and a separate data table")
    approve(runtime, original)
    run = original["id"]
    (tmp_path / "inputs" / "doc.json").write_text('{"fact":"changed"}')
    partial = runtime.advance(run)
    assert status(partial) == {"first": "needs-approval", "other": "verified", "next": "blocked"}
    assert not (tmp_path / "outputs" / run / "first.md").exists()
    approve(runtime, partial)
    stage = runtime.advance(run)
    assert status(stage)["next"] == "needs-approval"
    approve(runtime, stage)
    (tmp_path / "outputs" / run / "first.md").write_text("a different writer's output")
    final = runtime.advance(run)
    assert status(final) == {"first": "uncertain", "other": "verified", "next": "blocked"}
    assert not (tmp_path / "outputs" / run / "next.md").exists()


@pytest.mark.parametrize("nodes", [
    [node("bad", "shell", "input:doc.json.fact")],
    [node("bad", "extract-text", "input:../doc.json.fact")],
    [node("bad", "extract-text", "task:bad.result")],
    [node("con", "extract-text", "input:doc.json.fact")],
    [node("bad", "profile-csv", "input:doc.json.fact")],
])
def test_rejects_untrusted_invalid_plans(tmp_path, nodes):
    runtime, _ = setup(tmp_path, nodes)
    with pytest.raises(ValueError):
        runtime.preview("Attempt invalid plan")
    assert not list((tmp_path / "outputs").iterdir())


def test_unsupported_and_hard_link_input_not_readable(tmp_path, monkeypatch):
    runtime, _ = setup(tmp_path, [], unsupported=("Sending email is unavailable",))
    preview = runtime.preview("Send a message")
    public = public_run(preview, runtime)
    assert public["unsupported"] == ["Sending email is unavailable"]
    assert public["steps"] == [] and public["approval_digest"] is None and not public["approved"]
    with pytest.raises(ValueError, match="Approval no longer matches"):
        runtime.approve_digest(preview["id"], None)
    with pytest.raises(PermissionError, match="Approve the first stage"):
        runtime.advance(preview["id"])
    filename = tmp_path / "inputs" / "doc.json"
    # The Windows sandbox may disallow creating hard links even on NTFS.
    from pathlib import Path
    stat = Path.lstat

    def linked(path):
        observed = stat(path)
        if path == filename:
            return SimpleNamespace(st_mode=observed.st_mode, st_nlink=2, st_file_attributes=0)
        return observed

    monkeypatch.setattr(Path, "lstat", linked)
    assert runtime.artifacts.source(filename.name) is None


def test_disconnected_google_does_not_advertise_reads_or_writes(tmp_path, monkeypatch):
    runtime, model = setup(tmp_path, [], unsupported=("Connect Gmail in Apps first",))
    runtime.artifacts.google = SimpleNamespace(connected=False, enable_gmail=True, enable_gmail_send=True)
    runtime.artifacts.connected_schema = {"google-drive": ["period", "revenue"]}
    runtime.artifacts.effects = object()
    generate = model.generate

    def inspect_prompt(prompt, *, timeout):
        data = json.loads(prompt.user)
        assert data["google_connection"] == "disconnected"
        assert "google-drive" not in data["sources"]
        assert not {"read-google-drive", "create-gmail-draft", "send-gmail-draft"}.intersection(data["tools"])
        assert "write-txt" in data["tools"]
        return generate(prompt, timeout=timeout)

    monkeypatch.setattr(model, "generate", inspect_prompt)
    assert runtime.preview("Create a Gmail draft")["unsupported"] == ["Connect Gmail in Apps first"]


def test_approval_view_omits_raw_inputs(tmp_path):
    runtime, _ = setup(tmp_path, [node("report", "write-report", "input:doc.json.text")])
    record = runtime.preview("Prepare a confidential local report")
    view = public_run(record, runtime)
    assert view["proposed"] == {}
    assert view["writes"][0]["input_sha256"]["input_1"]
    assert "not sent to the model" not in json.dumps(view)


def test_hosted_planner_receives_objective_and_metadata_only(tmp_path):
    first, _ = setup(tmp_path, [])
    goals = []

    def transport(request, timeout):
        messages = json.loads(request.data)["messages"]
        data = json.loads(messages[1]["content"])
        assert "not sent to the model" not in messages[1]["content"]
        assert data["sources"] == {"data.csv": ["text"], "doc.json": ["fact", "private", "text"]}
        assert timeout == 45
        goals.append(data["objective"])
        tasks = ([node("statistics", "profile-csv", "input:data.csv.text")] if len(goals) == 1 else
                 [node("outline", "write-outline", "input:doc.json.fact")])
        return json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"tasks": tasks, "unsupported": []})}}],
            "usage": {"total_tokens": 20}}).encode()

    hosted = HostedPlannerModel(endpoint="https://planner.example/api", model="test-model",
                                api_key="fake-key", transport=transport)
    runtime = DynamicRuntime(tmp_path, first.artifacts, hosted)
    first_plan = runtime.preview("Count numeric observations")
    second_plan = runtime.preview("Prepare a slide outline")
    assert goals == ["Count numeric observations", "Prepare a slide outline"]
    assert first_plan["steps"][0]["app"] == "profile-csv"
    assert second_plan["steps"][0]["app"] == "write-outline"
    assert first_plan["events"][-1]["usage"]["total_tokens"] == 20


@pytest.mark.parametrize("clarification", [
    "Please provide a configured Google connection or permission to access https://example.com/",
    "Please provide a configured Google Drive connection to extract https://example.com/.",
])
def test_public_read_permission_clarification_is_corrected_once(tmp_path, clarification):
    runtime, model = setup(tmp_path, [])
    runtime.artifacts.web = SimpleNamespace(brave_key=None)
    responses = iter([
        {"tasks": [], "unsupported": [], "reply": {"kind": "clarification", "text": clarification}},
        {"tasks": [dict(node("read", "extract-website"), arguments="https://example.com/")],
         "unsupported": [], "reply": None},
    ])
    from backend.llm.planning_model import ModelReply
    calls = []

    def generate(prompt, *, timeout):
        calls.append(prompt)
        return ModelReply(content=json.dumps(next(responses)))

    model.generate = generate
    plan = runtime.preview("Extract https://example.com/ into a local note")
    assert plan["steps"][0]["app"] == "extract-website"
    assert len(calls) == 2
    assert "No Google connection" in json.loads(calls[1].user)["previous_validation_error"]


def test_malformed_csv_is_a_repairable_plan_error(tmp_path):
    (tmp_path / "inputs").mkdir()
    def proposal(content):
        task = {**node("table", "write-xlsx"), "arguments": content, "filename": "table.xlsx"}
        return json.dumps({"tasks": [task], "unsupported": [], "reply": None})

    model = MockPlannerModel((proposal('item,count\n"unterminated'), proposal('item,count\nValve,18')))
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), model)
    record = runtime.preview("Create a local workbook named table.xlsx")
    assert record["steps"][0]["app"] == "write-xlsx"


def test_explicit_public_read_constrains_hosted_schema(tmp_path):
    (tmp_path / "inputs").mkdir()
    captured = []

    def transport(request, timeout):
        body = json.loads(request.data)
        captured.append(body)
        content = {"tasks": [{**node("read", "extract-website"), "arguments": "https://www.iana.org/"}],
                   "unsupported": [], "reply": None}
        return json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(content)}}]}).encode()

    model = HostedPlannerModel(endpoint="https://api.groq.com/openai/v1/chat/completions",
                               model="openai/gpt-oss-20b", api_key="offline-test", transport=transport)
    artifacts = LocalArtifacts(tmp_path, (), web=SimpleNamespace(brave_key=None))
    runtime = DynamicRuntime(tmp_path, artifacts, model)
    plan = runtime.preview("Extract https://www.iana.org/ into a local note")
    assert plan["steps"][0]["app"] == "extract-website"
    schema = captured[0]["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["reply"] == {"type": "null"}
    assert json.loads(captured[0]["messages"][1]["content"])["required_public_reads"] == ["https://www.iana.org/"]
