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

## Module 2 review corrections

- Represent effect identity with canonical targets shared across workflows in the same runtime database. Check and insert dispatch in one write transaction. Reject a matching unresolved or already-applied target even when task IDs and logical operation IDs differ.
- Revalidate completion and validity at restart and after checkpoint restoration. A verified applied effect is retained as history, with freshness checked separately. An unresolved dispatch blocks the task.
- Accept a finding only when the application-configured verifier independently supports it. Keep semantic verification and adapter target derivation outside Module 2. The trusted verifier runs against already collected evidence. Existing SQLite databases retain their schema version and can load legacy targetless records.

## Open interface decisions

- Confirm canonical field names and whether nested paths need a formal syntax.
- Freeze adapter capability and authorization checks with the execution engine.
- Confirm budget semantics, comparable observation points, and the recovery tie-break and no-progress signature in the applicable implementation module.

## Module 3

- Keep planner JSON separate from execution authority. Registered Pydantic argument schemas validate literals, and the registry owns risk, reversibility, and required authorizations. Registered predicate names are data and are never evaluated as code.
- Use strict planner task IDs beginning with an ASCII letter, followed by up to 63 ASCII letters, digits, underscores, or hyphens. Retain the existing identifier format for persisted workflow snapshots.
- Bind each produced input to one producer per consumer and logical artifact. Preserve all field or predicate contracts for that binding. Use lexicographic task IDs to break topological ties.
- Require explicit, current findings to consider a dependency ready. Missing findings, expired findings, and UNCERTAIN findings block readiness. Application wiring will provide current verifier findings and enforce authorization.
- Keep impact analysis separate from recovery policy. Direct consumers and uncertain consumers are distinct from descendants that may require checks. No stored task status or validity changes as part of impact analysis.

## Module 3 review corrections

- Readiness compares each finding's scoped state identity with a separately supplied current identity. Missing or mismatched identities block readiness. Scoped fingerprints preserve verified inputs across confirmed unrelated changes. Predicate-bearing checks must include condition state in their fingerprints.
- Predicate field dependencies are optional, trusted registry metadata. An absent declaration means the predicate's scope is unknown. A known or possible predicate change requires verification even when the contract's value fields are unchanged.
- Keep state identities and predicate metadata in the runtime interface. The Module 2 SQLite schema and persisted records are unaffected.

## Module 4

- Use a seeded, resettable simulated world and a separate SQLite ledger. Require application-granted capabilities and durable dispatch for all simulator operations.
- Use stable creation keys and provider IDs. Use expected revisions for object replacements and removals. A Gmail send is irreversible and keyed to a pre-existing draft. Simulator receipts model same-key replay within a world without promising exactly-once execution.
- Keep fault controls and commit truth in the evaluator harness. No benchmark scheduler, scoring, live API, credentials, or general code execution is part of this module.
- Simulate whole-sheet row replacement, bounded text documents and messages, event lifecycle, and a fixed CSV report summary. The demonstration uses explicit sequential tool calls.

## Module 5

- Keep plan generation separate from execution authorization and persistence. Restrict both the prompt tool list and Module 3 validation to the same application-granted catalog and optional tool allowlist.
- Require planner-proposed external artifacts to match application-supplied input scopes. Annotate simulator tool arguments that carry artifact IDs so a plan cannot omit their declared inputs or producer contracts.
- Use bounded validation repair with structured diagnostics. Abort on provider errors. Return token counters and fingerprints in reproducible attempt records when available.
- Default to offline mock use. A hosted adapter is explicitly selected and configured through process environment variables. The offline example uses literal arguments and scripted branching; symbolic argument substitution is deferred.

## Module 6

- Use independent simulator read attempts from the durable runtime ledger as evidence. Keep artifact checks and predicate implementations in trusted application code.
- Bind findings to canonical observed identity and full or scoped contents. Reject fabricated provenance, stale observations, conflicting contents, and mismatched output claims. Verify postconditions separately from transport outcomes.
- Reconcile only the simulated Gmail send lifecycle in this module. Keep effect decisions distinct from observed postconditions and evaluator commit logs. Other ambiguous effects stay unresolved.
- Add optional observation metadata without a SQLite migration. Add a read-only summary probe so postcondition checks can independently inspect a derived report.

## Module 7

- Persist application-owned argument bindings and external locators with each submitted workflow. The planner cannot set execution configuration. Reserve read-only probe tasks for trusted execution wiring.
- Schedule the DAG deterministically and count every recorded action and probe against the durable call budget. Reserve budget and verify capability for independent read-back before dispatch. Require a separate application approval for irreversible operations.
- Resume from durable intent and dispatch history. Re-observe prior results where possible, block unresolved effects, and decline redispatch or adaptive recovery. Keep transient execution events separate from durable tool and evidence records.

## Module 8

- Store exact consumed input evidence and the original verified output with the executed task. Reuse checks require current proof against the original consumed scope. An old durable output alone is insufficient.
- Preserve execution status when recording a new validity assessment. Distinguish confirmed field, revision, predicate, postcondition, or absence failures from stale, missing, conflicting, and ambiguous evidence.
- Keep dependency impact and recovery candidates deterministic and inspectable. Permit selective re-execution candidates only for confirmed invalid read-only work with verified parents and remaining budget. Require future recovery authorization before any tool action.
- Keep validation and impact analysis reusable by field-aware baseline implementations. Do not include evaluator data or assign benchmark scores in this module.

## Module 9

- Filter infeasible options before deterministic lexicographic selection. Keep the cost fields and supporting operation identities in the durable decision record.
- Support independent probes, local summary repair, read-only re-execution, and same-operation retries for reversible effects with conclusive no-effect evidence. Do not dispatch irreversible retries through the recovery controller.
- Keep the active recovery attempt separate from prior attempts. Use persisted decisions and semantic signatures to bound repeated recovery across restarts.
- Leave replanning, rollback, and compensation infeasible until supported and verified by specific application capabilities. Compare only against an isolated full restart in the controlled demonstration.

## Module 10

- Use logical action boundaries and explicit lifecycle checkpoints. Match repeated actions by stable selectors and configured occurrence. Reject conflicting transport faults at a single invocation. Report unmet triggers instead of applying substitute faults.
- Keep ground truth and traces in the evaluator-owned runner. Do not substitute returned agent success, absence of an observation, or recovery estimates for measured outcomes.
- Compare drivers with an identical configuration fingerprint, fresh seeded worlds, and the same durable call budget. Preserve baseline agent implementation for Module 11.
- Treat uninferable measures as unavailable. Calibration requires confidence probabilities. Projected search and list observations currently lack independent accuracy criteria.

## Module 11

- Keep B1 explicitly unavailable until reproducible live or recorded model outputs can be scored. All available controllers use one cached validated plan per paired case.
- Compare PPAE's lexicographic selection with B5's fixed topological selection while sharing trusted validity, runtime observation access, effect safety, and supported executor transitions. B4 restores a checkpoint inside the same world and ledger. The full scheduler pass attempts only work its ordinary safety and verification rules permit.
- Bind simulated irreversible approvals to explicitly named cached plan tasks and matching executed arguments. Approval is part of the paired configuration fingerprint. It defaults to empty.

## Module 12

- Count 20 development configurations across five workflow families. Analyze repeated family structures and reused fixture seeds descriptively. Keep held-out data outside the pilot entry point.
- Keep goal truth, runtime verification, and recovery decisions separately auditable. A fault can apply without making the goal unmet. A failure can also leave every external operation safely blocked.
- Require matched applied fault boundaries and standardized probe delivery summaries for paired comparisons. Keep ineligible comparisons in the exports.
- Promote a whole-revision check or first-feasible ordering only through research wiring. Leave disabling uncertainty safeguards unavailable.

## Module 13

- Require positive durable completion evidence for preservation eligibility. Keep independent boundary criteria and call-role accounting intact. The audited replay changed zero archived metrics.
- Preserve P1-v1 and B5-v1. The development cases support evidence of a different ordering and do not justify adding a goal-coverage P2.
- Freeze the held-out assignments and analysis rules before dispatch. Require independent review of serialized manifest identities and criteria before opening execution.
