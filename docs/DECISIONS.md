# Decisions

## Approved for Module 1

- Keep the project title, architecture and research protocol in master specification v1.1. Preserve academic originals.
- Use installed Python 3.13.2 subject to compatibility, a project-local .venv, Pydantic, NetworkX and pytest. Prefer standard-library SQLite initially.
- Use plain Python state-machine orchestration. Prioritize simulation and research execution ahead of optional Workspace APIs and frontend. Use npm.cmd if later needed in PowerShell.
- Retain 20 development and 40 held-out workflows. Keep independent evaluator data outside execution.

## Proposed for interface freeze

- Confirm named predicates and canonical field names, including whether nested paths need a formal syntax.
- Confirm version/fingerprint requirements for observed artifacts and how to represent missing artifacts through evidence.
- Confirm logical operation and attempt scope, unknown-outcome reconciliation, and authorization checks against tool metadata.
- Confirm budget semantics, comparable observation points, and the recovery tie-break and no-progress signature in the applicable implementation module.
