"""Deterministic product workflows for the offline long-horizon mode."""

from contextlib import closing
from dataclasses import dataclass
import json
import re
import sqlite3


@dataclass(frozen=True)
class Task:
    id: str
    app: str
    label: str
    bindings: dict[str, tuple[str, str]]

    @property
    def needs(self) -> list[str]:
        return sorted({origin for origin, _ in self.bindings.values() if not origin.startswith("drive:")})


SOURCES = {
    "drive:report": {"period": "Q4", "revenue": 42000, "note": "Internal"},
    "drive:forecast": {"forecast": 46000, "comment": "Draft estimate"},
    "drive:hire": {"employee": "Sample hire", "start": "Monday", "role": "Analyst"},
    "drive:team": {"manager": "Team lead", "location": "North office"},
    "drive:stock": {"sku": "P-25", "count": 72, "threshold": 100},
    "drive:supplier": {"vendor": "Sample vendor", "lead_days": 10, "contact": "Procurement"},
    "drive:delivery": {"quantity": 48, "arrival": "Friday"},
    "drive:project": {"project": "Portal refresh", "deadline": "Week 6", "owner": "Delivery team"},
    "drive:design": {"reviewer": "Design lead", "prototype": "v2", "accessibility": "AA"},
    "drive:engineering": {"build": "Sprint 8", "environment": "Staging", "lead": "Engineering"},
    "drive:operations": {"rollback": "Previous release", "support": "Operations", "window": "Tuesday"},
}


def task(identity: str, app: str, label: str, **bindings: str) -> Task:
    return Task(identity, app, label, {key: tuple(ref.rsplit(".", 1)) for key, ref in bindings.items()})


CATALOG = {
    "reporting": (
        task("actuals", "sheets", "Publish actuals", period="drive:report.period", revenue="drive:report.revenue"),
        task("variance-review", "calendar", "Schedule forecast review", period="actuals.period",
             revenue="actuals.revenue", forecast="drive:forecast.forecast"),
        task("review-brief", "gmail-draft", "Prepare review brief", forecast="variance-review.forecast",
             revenue="variance-review.revenue", period="variance-review.period"),
    ),
    "onboarding": (
        task("roster", "sheets", "Register employee", employee="drive:hire.employee", role="drive:hire.role"),
        task("orientation", "calendar", "Reserve orientation", start="drive:hire.start", location="drive:team.location"),
        task("access-checklist", "drive", "Create role-specific access checklist", employee="roster.employee", role="roster.role"),
        task("manager-brief", "gmail-draft", "Draft manager introduction", employee="roster.employee",
             manager="drive:team.manager", start="orientation.start"),
        task("first-week", "calendar", "Schedule first-week check-in", manager="manager-brief.manager", role="access-checklist.role"),
        task("welcome", "gmail-draft", "Assemble welcome and logistics draft", employee="roster.employee",
             start="orientation.start", role="first-week.role", location="orientation.location"),
    ),
    "inventory": (
        task("stock", "sheets", "Publish cycle count", sku="drive:stock.sku", count="drive:stock.count"),
        task("vendor", "drive", "Record supplier lead time", vendor="drive:supplier.vendor", lead_days="drive:supplier.lead_days"),
        task("inbound", "calendar", "Reserve inbound receiving", arrival="drive:delivery.arrival", quantity="drive:delivery.quantity"),
        task("threshold-review", "calendar", "Schedule replenishment review", count="stock.count", threshold="drive:stock.threshold"),
        task("buy-request", "drive", "Prepare replenishment request", sku="stock.sku", vendor="vendor.vendor",
             threshold="threshold-review.threshold"),
        task("vendor-brief", "gmail-draft", "Draft supplier availability request", vendor="buy-request.vendor",
             lead_days="vendor.lead_days", sku="buy-request.sku"),
        task("dock-brief", "gmail-draft", "Draft dock booking confirmation", arrival="inbound.arrival", quantity="inbound.quantity"),
        task("receive-checklist", "drive", "Issue receiving checklist", sku="stock.sku", quantity="dock-brief.quantity"),
        task("stock-projection", "sheets", "Publish available and incoming quantities", count="stock.count",
             quantity="receive-checklist.quantity", sku="receive-checklist.sku"),
        task("buyer-review", "calendar", "Schedule purchase readiness review", vendor="vendor-brief.vendor",
             quantity="stock-projection.quantity", threshold="buy-request.threshold"),
        task("control-record", "drive", "Prepare inventory control record", count="stock-projection.count",
             threshold="buyer-review.threshold", arrival="dock-brief.arrival"),
        task("handoff", "gmail-draft", "Draft warehouse and buyer handoff", vendor="buyer-review.vendor",
             count="control-record.count", threshold="control-record.threshold", arrival="control-record.arrival"),
    ),
    "coordination": (
        task("scope", "drive", "Publish project scope", project="drive:project.project", owner="drive:project.owner"),
        task("design-register", "sheets", "Register design deliverables", prototype="drive:design.prototype",
             accessibility="drive:design.accessibility"),
        task("build-register", "sheets", "Register engineering deliverables", build="drive:engineering.build",
             environment="drive:engineering.environment"),
        task("ops-plan", "drive", "Prepare operations window plan", window="drive:operations.window", support="drive:operations.support"),
        task("kickoff", "calendar", "Schedule project kickoff", owner="scope.owner", deadline="drive:project.deadline"),
        task("design-review", "calendar", "Schedule prototype review", prototype="design-register.prototype",
             reviewer="drive:design.reviewer"),
        task("accessibility-plan", "drive", "Prepare accessibility acceptance criteria",
             accessibility="design-register.accessibility", reviewer="design-review.reviewer"),
        task("build-review", "calendar", "Schedule engineering readiness review", build="build-register.build",
             lead="drive:engineering.lead"),
        task("test-plan", "drive", "Prepare staging test plan", build="build-review.build",
             environment="build-register.environment", accessibility="accessibility-plan.accessibility"),
        task("rollout-slot", "calendar", "Reserve rollout window", window="ops-plan.window", environment="test-plan.environment"),
        task("rollback-plan", "drive", "Document rollback path", rollback="drive:operations.rollback", window="rollout-slot.window"),
        task("launch-review", "calendar", "Schedule launch readiness review", deadline="kickoff.deadline",
             build="test-plan.build", window="rollout-slot.window"),
        task("support-brief", "gmail-draft", "Draft operator briefing", support="ops-plan.support",
             rollback="rollback-plan.rollback", environment="test-plan.environment"),
        task("design-brief", "gmail-draft", "Draft accessibility reviewer briefing",
             reviewer="design-review.reviewer", accessibility="accessibility-plan.accessibility"),
        task("decision-log", "sheets", "Publish release decision record", project="scope.project",
             build="launch-review.build", rollback="support-brief.rollback", accessibility="design-brief.accessibility"),
        task("stakeholder-brief", "gmail-draft", "Draft stakeholder decision update", project="decision-log.project",
             owner="scope.owner", deadline="launch-review.deadline"),
        task("training", "calendar", "Schedule support training", support="support-brief.support", window="rollout-slot.window"),
        task("runbook", "drive", "Assemble release operator runbook", support="training.support",
             rollback="decision-log.rollback", build="decision-log.build"),
        task("retrospective", "calendar", "Schedule delivery retrospective", owner="stakeholder-brief.owner",
             support="runbook.support"),
        task("handover", "gmail-draft", "Prepare closeout and handover draft", project="stakeholder-brief.project",
             rollback="runbook.rollback", owner="retrospective.owner", accessibility="decision-log.accessibility"),
    ),
}


def validate(tasks: tuple[Task, ...], sources: dict = SOURCES) -> tuple[Task, ...]:
    if not 1 <= len(tasks) <= 20 or len({t.id for t in tasks}) != len(tasks):
        raise ValueError("Expected at most 20 distinct tasks")
    pending = {t.id: t for t in tasks}
    schemas = {key: fields.keys() for key, fields in sources.items()}
    ordered = []
    while pending:
        ready = [t for t in pending.values() if all(dep not in pending for dep in t.needs)]
        if not ready:
            raise ValueError("Workflow has a cycle")
        for t in ready:
            if (not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", t.id)
                    or t.app not in {"sheets", "calendar", "gmail-draft", "drive"} or not t.bindings
                    or "label" in t.bindings):
                raise ValueError("Invalid task identity, operation or binding")
            if any(field not in schemas.get(origin, ()) for origin, field in t.bindings.values()):
                raise ValueError("Unresolved source or predecessor field")
            schemas[t.id] = t.bindings.keys()
            ordered.append(t)
            pending.pop(t.id)
    return tuple(ordered)


def graph_metrics(tasks: tuple[Task, ...]) -> dict[str, int]:
    levels, out = {}, {t.id: 0 for t in tasks}
    for t in tasks:
        levels[t.id] = 1 + max((levels[dep] for dep in t.needs), default=0)
        for dep in t.needs:
            out[dep] += 1
    return {"tasks": len(tasks), "depth": max(levels.values()), "edges": sum(out.values()),
            "fan_out_nodes": sum(n > 1 for n in out.values()),
            "fan_in_nodes": sum(len(t.needs) > 1 for t in tasks),
            "roots": sum(not t.needs for t in tasks)}


def choose(goal: str) -> str:
    matches = set(re.findall(r"[a-z]+", goal.casefold())) & CATALOG.keys()
    if len(matches) != 1 or not 3 <= len(goal) <= 500:
        raise ValueError("Choose one catalog family: reporting, onboarding, inventory, or coordination")
    return matches.pop()


def seed(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany("INSERT OR IGNORE INTO objects VALUES (?, 1, ?, NULL)",
                       [(key, json.dumps(value)) for key, value in SOURCES.items()])
