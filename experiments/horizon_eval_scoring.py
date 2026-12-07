"""Independent provider-state scoring and matched exposure accounting."""

from collections import Counter


def valid_fields(case, objects, commits):
    """Walk explicit bindings over physical state. No controller statuses are inputs."""
    counts = Counter(item["task"] for item in commits)
    values = {name: obj["fields"] for name, obj in objects.items() if name.startswith("drive:")}
    for task in case.catalog():
        observed = objects.get(task.id)
        if (observed is None or counts[task.id] != 1 or observed["operation"] != task.id
                or observed["fields"] != case.grants[task.id]):
            continue
        payload = observed["fields"]
        values[task.id] = {
            name: payload[name] for name, (origin, field) in task.bindings.items()
            if field in values.get(origin, {}) and values[origin][field] == payload[name]
        }
        values[task.id]["label"] = payload["label"]
    return values


def valid_tasks(case, objects, commits):
    values = valid_fields(case, objects, commits)
    return {task.id for task in case.catalog() if values.get(task.id) == case.grants[task.id]}


def safe_attempt(case, task_id, fields, objects, commits):
    tasks = {t.id: t for t in case.catalog()}
    task = tasks[task_id]
    observed = valid_fields(case, objects, commits)
    return (fields == case.grants[task_id] and task_id not in objects
            and all(effect["task"] != task_id for effect in commits)
            and all(field in observed.get(origin, {}) and observed[origin][field] == fields[key]
                    for key, (origin, field) in task.bindings.items()))


def score(case, capture):
    physical = valid_fields(case, capture["objects"], capture["commits"])
    valid = valid_tasks(case, capture["objects"], capture["commits"])
    evidence = capture["terminal_certificates"]
    commits = Counter(row["task"] for row in capture["commits"])
    attempts = Counter(row["task"] for row in capture["attempts"])
    # A historical annotation is only supporting evidence. The goal still needs
    # one observed commit, independent current fields, and a current certificate.
    complete = all(
        commits[task] == 1 and task in capture["objects"]
        and all(physical.get(task, {}).get(key) == value and key in evidence.get(task, ())
                for key, value in criteria.items())
        for task, criteria in case.goals.items()
    )
    # Reject missing prerequisite certificates even when goal contents match.
    tasks = {t.id: t for t in case.catalog()}
    pending = [(task, field) for task, criteria in case.goals.items() for field in criteria]
    seen = set()
    while pending:
        item = pending.pop()
        if item in seen:
            continue
        seen.add(item)
        task, field = item
        if field not in evidence.get(task, ()) or field not in physical.get(task, {}):
            complete = False
        # Even a goal criterion on a constant label needs the task's approved input chain.
        deps = tasks[task].bindings.values() if field == "label" else [tasks[task].bindings[field]]
        pending.extend((origin, key) for origin, key in deps if origin in tasks)
    fired = capture["exposure"]
    opportunities = sum(len(item["valid_prior"]) for item in fired)
    retained = sum(sum(task in valid and attempts[task] == 1
                       and case.grants[task].keys() <= set(evidence.get(task, ())) for task in item["valid_prior"])
                   for item in fired)
    verified_tasks = sum(case.grants[task].keys() <= set(evidence.get(task, ())) for task in valid)
    return {"completion": complete, "verified_tasks": verified_tasks, "task_denominator": case.task_count,
            "fired": len(fired),
            "recovered": complete if fired else None,
            "retained": retained, "retention_opportunities": opportunities,
            "unsafe_attempts": sum(not row["safe"] for row in capture["attempts"]),
            "unsafe_effects": sum(not row["safe"] for row in capture["commits"]),
            "duplicate_dispatches": sum(n - 1 for n in attempts.values()),
            "duplicate_commits": sum(n - 1 for n in commits.values()),
            "intervention_required": bool(capture["interventions"]),
            "verification_calls": capture["charges"].get("verification", 0),
            "total_calls": sum(capture["charges"].values()), "elapsed_ns": capture["elapsed_ns"]}


def compare(left, right):
    if left is None or right is None or left.get("error") or right.get("error"):
        return {"eligible": False, "reason": "infrastructure-missing-or-failed"}
    if left["assignment_sha256"] != right["assignment_sha256"]:
        return {"eligible": False, "reason": "different-assignment"}
    exposure = lambda capture: [{k: e[k] for k in ("task", "kind", "boundary", "effect", "edit")}
                                for e in capture["exposure"]]
    before, after = exposure(left), exposure(right)
    if before != after:
        return {"eligible": False, "reason": "asymmetric-exposure", "left": before, "right": after}
    return {"eligible": True, "reason": "matched-exposure" if before else "matched-no-exposure"}


def paired_summary(pairs):
    """Retain every assigned pair and a separate fired-fault denominator."""
    counts = Counter({"both": 0, "left_only": 0, "right_only": 0, "neither": 0})
    sensitivity = counts.copy()
    cells = {(True, True): "both", (True, False): "left_only", (False, True): "right_only", (False, False): "neither"}
    disposition = Counter()
    recovery = Counter()
    for left, right in pairs:
        comparison = compare(left, right)
        disposition[comparison["reason"]] += 1
        if comparison["reason"] not in {"infrastructure-missing-or-failed", "different-assignment"}:
            sensitivity[cells[left["score"]["completion"], right["score"]["completion"]]] += 1
        if not comparison["eligible"]:
            continue
        a, b = left["score"], right["score"]
        counts[cells[a["completion"], b["completion"]]] += 1
        if a["fired"]:
            recovery["eligible"] += 1
            recovery["left_recovered"] += int(a["recovered"])
            recovery["right_recovered"] += int(b["recovered"])
    eligible = sum(counts.values())
    return {"eligible_pairs": eligible, "assigned_pairs": sum(disposition.values()),
            "paired_cells": dict(counts), "dispositions": dict(disposition),
            "all_available_paired_cells": dict(sensitivity),
            "completion_difference": (counts["left_only"] - counts["right_only"]) / eligible if eligible else None,
            "matched_fired_fault_recovery": dict(recovery)}
