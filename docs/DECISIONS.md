# Decisions

## Approved for Module 1

- Keep the project title, architecture and research protocol in master specification v1.1. Preserve academic originals.
- Use installed Python 3.13.2 subject to compatibility, a project-local .venv, Pydantic, NetworkX and pytest. Prefer standard-library SQLite initially.
- Use plain Python state-machine orchestration. Prioritize simulation and research execution ahead of optional Workspace APIs and frontend. Use npm.cmd if later needed in PowerShell.
- Retain 20 development and 40 held-out workflows. Keep independent evaluator data outside execution.

## Module 2 interface refinements

- Whole-object dependencies require whole-object declarations at both endpoints. Named field contracts may use either matching declared fields or a whole-object declaration.
- Evidence explicitly records missing artifacts. Logical identity, adapter object identity, revision, and observed field values are independent. Field comparisons use explicit observation coverage.
- An intent binds a stable tool request to a logical operation. Dispatch, reported outcome, and verified effect have separate records. Checkpoints restore workflow snapshots while preserving these records. Operation IDs are workflow-scoped and attempts are numbered from one.
- Use standard-library SQLite with transactional migrations and a runtime application ID. The store assumes one scheduler per workflow.

## Open interface decisions

- Confirm canonical field names and whether nested paths need a formal syntax.
- Freeze adapter capability and authorization checks with the execution engine.
- Confirm budget semantics, comparable observation points, and the recovery tie-break and no-progress signature in the applicable implementation module.
