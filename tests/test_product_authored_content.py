import json

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product.deliverable_checks import validate_synthesis
from backend.product.dynamic import DynamicRuntime, PlanValidationError
from backend.product.local_artifacts import LocalArtifacts
from backend.product.office import extract_document, write_document
from backend.product.deliverable_checks import verify_document
from backend.product.research_web import WebResearch


def test_authored_deck_requires_approved_synthesis(tmp_path):
    (tmp_path / "inputs").mkdir()
    body = {"tasks": [
        {"id": "page", "tool": "extract-website", "title": "Page", "inputs": [],
         "arguments": "https://www.iana.org/"},
        {"id": "deck", "tool": "write-pptx", "title": "Findings", "inputs": ["task:page.result"]},
    ], "unsupported": []}
    model = MockPlannerModel((json.dumps(body),))
    web = WebResearch(reader=lambda *_: ("text/html", b"<p>Verified example evidence.</p>"))
    goal = "Extract https://www.iana.org/ and create a presentation from the page"
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, (), web=web), model)
    with pytest.raises(PlanValidationError, match="needs hosted synthesis"):
        runtime.preview(goal)
    runtime.artifacts.synthesis = MockPlannerModel((json.dumps({"markdown": "Only an outline"}), json.dumps({
        "markdown": "## Findings\n- Verified example evidence. [1]"
    })))
    run = runtime.preview(goal)
    assert [(s["app"], list(s["needs"])) for s in run["steps"]] == [
        ("extract-website", []), ("ai-synthesize", ["page"]), ("write-pptx", ["prepare-content-1"])]
    for index in range(3):
        details = runtime.public_details(run)
        runtime.approve_digest(run["id"], details["approval_digest"],
                               authorize_operator=index == 0, authorize_content=index == 1)
        run = runtime.advance(run["id"], interrupt=index == 2)
    assert any(e["event"] == "paused-after-dispatch" for e in run["events"])
    run = runtime.advance(run["id"])
    assert all(step["status"] == "verified" for step in run["steps"])
    assert [step["recovered"] for step in run["steps"]] == [False, False, True]
    assert len([e for e in run["events"] if e["event"] == "charged" and e.get("role") == "mutation"]) == 3
    assert runtime.public_details(run)["semantic_review_required"]
    assert [x["outcome"] for x in runtime.artifacts.synthesis_attempts(run["id"])] == [
        "invalid-synthesis-content", "validated"]


def test_source_extraction_retains_inline_text_and_table():
    html = "<nav>Menu</nav><main><p>Read <b>this</b> தமிழ்.</p><table><tr><th>Name</th><td>東京</td></tr></table></main><footer>Footer</footer>"
    web = WebResearch(reader=lambda *_: ("text/html", html.encode()))
    result = web.run("extract-website", "https://www.iana.org/")
    assert "Read this தமிழ்." in result and "Name | 東京" in result
    assert "Menu" not in result and "Footer" not in result


@pytest.mark.parametrize("draft", ["raw page text", "## Findings\n- Explanation [2]",
                                   "## Findings\n- Placeholder [1]", "## Findings\n- Fact [1]\n## Findings\n- Fact [1]"])
def test_synthesis_rejects_invalid_slide_content(draft):
    with pytest.raises(ValueError):
        validate_synthesis("slides", draft, ["Fact"])


@pytest.mark.parametrize("tool,suffix", [("write-docx", ".docx"), ("write-pptx", ".pptx")])
def test_literal_checkbox_content_survives_writer_readback(tool, suffix):
    content = "# Review guide\n## Review\n- [ ] Check the Tamil label தமிழ் and Japanese label 東京."
    raw = write_document(suffix, "Review guide", content)
    observed = extract_document(raw, suffix)
    assert "தமிழ்" in observed and "東京" in observed
    assert verify_document(tool, raw, observed, "Review guide", [content])


def test_shared_model_synthesis_is_replaced_by_two_format_specific_tasks(tmp_path):
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / "facts.txt").write_text("A source fact.")
    body = {"tasks": [
        {"id": "mixed", "tool": "ai-synthesize", "title": "Write everything", "inputs": ["input:facts.txt.text"]},
        {"id": "word", "tool": "write-docx", "title": "Report", "inputs": ["task:mixed.result"]},
        {"id": "deck", "tool": "write-pptx", "title": "Briefing", "inputs": ["task:mixed.result"]},
    ], "unsupported": []}
    model = MockPlannerModel((json.dumps(body),))
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ("facts.txt",), synthesis=model), model)
    run = runtime.preview("Create a report and presentation from facts.txt")
    steps = {step["id"]: step for step in run["steps"]}
    assert "mixed" not in steps
    for writer, label in (("word", "Prepare word content"), ("deck", "Prepare slides content")):
        producer = steps[steps[writer]["needs"][0]]
        assert producer["label"] == label
        assert list(producer["bindings"]["input_1"]) == ["drive:facts.txt", "text"]


def test_precommit_failure_requires_durable_adapter_record(tmp_path, monkeypatch):
    (tmp_path / "inputs").mkdir()
    artifacts = LocalArtifacts(tmp_path, ())
    monkeypatch.setattr("backend.product.local_artifacts.verify_document", lambda *args: False)
    operation = f"{'a' * 32}/word"
    target = f"write-docx:{operation}"
    payload = {"label": "Report", "input_1": "An explanatory paragraph."}
    assert artifacts.local_precommit_failure(target, operation) is None
    with pytest.raises(ConnectionError, match="could not be certified"):
        artifacts.create(target, operation, payload)
    assert artifacts.local_precommit_failure(target, operation) == "native-artifact-validation-failed"
    assert artifacts.read(target) is None
