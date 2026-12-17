import json

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product.deliverable_checks import validate_synthesis
from backend.product.dynamic import DynamicRuntime, PlanValidationError
from backend.product.local_artifacts import LocalArtifacts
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
    runtime.artifacts.synthesis = MockPlannerModel((json.dumps({
        "markdown": "## Findings\n- Verified example evidence. [1]"
    }),))
    run = runtime.preview(goal)
    assert [(s["app"], list(s["needs"])) for s in run["steps"]] == [
        ("extract-website", []), ("ai-synthesize", ["page"]), ("write-pptx", ["prepare-content-1"])]
    for index in range(3):
        details = runtime.public_details(run)
        runtime.approve_digest(run["id"], details["approval_digest"],
                               authorize_operator=index == 0, authorize_content=index == 1)
        run = runtime.advance(run["id"])
    assert all(step["status"] == "verified" for step in run["steps"])
    assert runtime.public_details(run)["semantic_review_required"]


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
