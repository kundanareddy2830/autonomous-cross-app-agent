# Codex project instructions
Read docs/MASTER_PROJECT_SPECIFICATION.md and docs/CLAUDE_REVIEW.md before implementing. The master specification v1.1 governs proposed implementation; the review is historical advice. Original academic documents are read-only references. If contradictions arise, report them and seek approval for major changes.

## Workflow
- First inspect repository and Python/Node/npm/Git availability; report actual findings. Do not install or implement until user approves the first module.
- Implement one approved module at a time. Inspect existing code, explain scope, interfaces, assumptions and tests; make minimal coherent changes; run tests and report actual commands/results and blockers. Never claim unrun tests passed.
- Keep docs/PROGRESS.md updated with changes, tests, pending work and decisions; maintain architecture, implementation plan and research methodology documents. Freeze interfaces early. Do not silently change research objectives, policy or evaluation protocol.
- Use typed Python, validated schemas, deterministic logic, modular adapters, bounded execution, explicit errors and reproducible tests. Mock external services by default. Keep frontend optional until research engine works.
- Never expose secrets, modify original academic documents, perform real external side effects, install dependencies, push commits or make destructive changes without appropriate authorization. Use .env.example and ignore secrets. Real integrations require test accounts and explicit approval. Research agent tools are allowlisted; no arbitrary shell access.
- Separate simulator ground truth from agent observations. Do not hardcode benchmark answers or tune on held-out tasks. Preserve fair baselines and raw experiment logs. No invented citations, results or novelty guarantees.
- After each module report files changed, interfaces, test results, limitations and next step. Wait for user approval before next module.

## First task
Read both context files, inspect the selected workspace, check development prerequisites, identify discrepancies and propose dependency-ordered implementation milestones. Do not generate application code yet. Wait for approval.
