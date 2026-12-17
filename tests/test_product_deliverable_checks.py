import json
import socket
from hashlib import sha256

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product.deliverable_checks import check_draft, objective_plan_issues, verify_document
from backend.product.dynamic import DynamicRuntime, PlanValidationError
from backend.product.local_artifacts import LocalArtifacts
from backend.product.office import extract_document, write_document
from backend.product.research_web import RetrievalFailure, WebResearch
from backend.product.server import public_run


@pytest.mark.parametrize(("kind", "original", "changed"), [
    (".docx", "## Findings\nA valve leaked at 18 bar.", "## Findings\nA valve leaked at 12 bar."),
    (".pptx", "## Findings\nA valve leaked at 18 bar.", "## Findings\nThe pressure was normal."),
    (".pdf", "## Findings\nA valve leaked at 18 bar.", "## Findings\nA valve leaked."),
    (".xlsx", "item,count\nValve,18\nSeal,3", "item,revenue\nValve,18\nSeal,3"),
    (".xlsx", "item,count\nValve,18\nSeal,3", "item,count\nValve,18"),
])
def test_valid_native_file_with_wrong_content_does_not_match_its_contract(kind, original, changed):
    tool = "write-" + kind[1:]
    for content, expected in ((original, True), (changed, False)):
        raw = write_document(kind, "Inspection", content)
        projected = extract_document(raw, kind)
        assert verify_document(tool, raw, projected, "Inspection", [original]) is expected


@pytest.mark.parametrize(("tool", "draft"), [
    ("write-txt", "Handoff details"),
    ("write-pdf", "One-page QA explainer content"),
    ("write-checklist", "Checklist items for QA review"),
    ("write-docx", "# Findings\nTBD"),
    ("write-xlsx", "CSV rows for schedule"),
    ("write-xlsx", "Item,Count\nTBD,8"),
    ("write-xlsx", "Item,Item\nValve,8"),
])
def test_placeholder_or_incomplete_draft_is_rejected(tool, draft):
    with pytest.raises(ValueError):
        check_draft(tool, draft, authored=True)


def test_explicit_output_name_and_unsupported_formula_contract():
    assert objective_plan_issues("Read source.docx and save as findings.pdf.", {"findings.pdf"}, {"source.docx"}) == []
    assert objective_plan_issues("Write report.pdf.", set(), set())
    assert objective_plan_issues("Create a workbook with formulas.", set(), set())
    assert objective_plan_issues("Create a workbook without formulas.", set(), set()) == []


def test_corresponding_receipt_digest_alone_cannot_certify_wrong_document(tmp_path):
    (tmp_path / "inputs").mkdir()
    artifacts = LocalArtifacts(tmp_path, ())
    target = "write-docx:" + "a" * 32 + "/report"
    fields = {"label": "Inspection", "input_1": "The unit passed at 18 bar."}
    artifacts.create(target, "op", fields)
    assert artifacts.read(target)
    path = artifacts.artifact_path(target, fields)
    changed = write_document(".docx", "Inspection", "The unit passed at 12 bar.")
    path.write_bytes(changed)
    from contextlib import closing
    import sqlite3

    with closing(sqlite3.connect(artifacts.database)) as db, db:
        db.execute("UPDATE receipts SET digest=? WHERE operation=?", (sha256(changed).hexdigest(), "op"))
    assert artifacts.read(target) is None


def test_public_read_retries_transient_dns_and_never_retries_no_such_host(monkeypatch):
    monkeypatch.setattr("backend.product.research_web.sleep", lambda _: None)
    attempts = []

    def reader(url, _headers):
        attempts.append(url)
        if len(attempts) == 1:
            raise socket.gaierror(socket.EAI_AGAIN, "temporary resolution failure")
        return "text/html", b"<h1>Inspection records</h1>"

    web = WebResearch(reader=reader)
    url = "https://example.com/"
    assert "Inspection records" in web.run("extract-website", url)
    assert attempts == [url, url]
    attempts.clear()

    def missing(_url, _headers):
        attempts.append(url)
        raise socket.gaierror(11001, "no such host")

    with pytest.raises(RetrievalFailure) as failure:
        WebResearch(reader=missing).run("extract-website", url)
    assert failure.value.category == "dns" and failure.value.attempts == 1
    assert attempts == [url]


def test_failed_read_is_audited_without_replay_and_independent_file_continues(tmp_path):
    (tmp_path / "inputs").mkdir()
    calls = []

    def unavailable(url, _headers):
        calls.append(url)
        raise socket.gaierror(11001, "no such host")

    nodes = [
        {"id": "page", "tool": "extract-website", "title": "Public source", "inputs": [],
         "arguments": "https://example.com"},
        {"id": "notes", "tool": "write-txt", "title": "Notes", "inputs": ["task:page.result"]},
        {"id": "memo", "tool": "write-docx", "title": "Pressure inspection", "inputs": [],
         "arguments": "Schedule the valve inspection before the Monday shift."},
    ]
    model = MockPlannerModel((json.dumps({"tasks": nodes, "unsupported": []}),))
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, (), web=WebResearch(reader=unavailable)), model)
    run = runtime.preview("Read a public source and create an independent inspection note.")
    runtime.approve_digest(run["id"], runtime.public_details(run)["approval_digest"], authorize_operator=True)
    first = public_run(runtime.advance(run["id"]), runtime)
    second = public_run(runtime.advance(run["id"]), runtime)
    assert {s["id"]: s["status"] for s in first["steps"]} == {
        "page": "retrieval-failed", "notes": "blocked", "memo": "verified",
    }
    assert second["retrieval_failures"] == {"page": {"category": "dns", "attempts": 1}}
    assert calls == ["https://example.com"]


def test_placeholder_draft_fails_before_approval_or_dispatch(tmp_path):
    (tmp_path / "inputs").mkdir()
    plan = {"tasks": [{"id": "handoff", "tool": "write-txt", "title": "Handoff",
                       "arguments": "Handoff details", "inputs": []}], "unsupported": []}
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), MockPlannerModel((json.dumps(plan),)))
    with pytest.raises(PlanValidationError, match="placeholder"):
        runtime.preview("Write an operational handoff note.")
    assert runtime.history() == []


@pytest.mark.parametrize(("draft", "verified"), [
    ("## Results\nInspection cleared at 18 bar.", True),
    ("## Overview\nInspection cleared at 12 bar.", False),
])
def test_final_user_requirements_are_checked_against_verified_deliverable(tmp_path, draft, verified):
    (tmp_path / "inputs").mkdir()
    plan = {"tasks": [{"id": "report", "tool": "write-docx", "title": "Inspection",
                       "arguments": draft, "filename": "inspection.docx", "inputs": []}], "unsupported": []}
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), MockPlannerModel((json.dumps(plan),)))
    run = runtime.preview('Write inspection.docx with a section named "Results" and include the phrase "18 bar".')
    runtime.approve_digest(run["id"], runtime.public_details(run)["approval_digest"])
    result = public_run(runtime.advance(run["id"]), runtime)
    assert result["steps"][0]["status"] == "verified"
    assert (not result["goal_checks"]) is verified
