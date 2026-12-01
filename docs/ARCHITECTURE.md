# Architecture

Natural-language goal → structured planner → validated workflow DAG → state-machine scheduler and allowlisted adapters → evidence and verification → PPAE recovery or continuation → runtime final verification and report. The experiment harness scores separately through a privileged evaluator.

## Module 1 contracts

| Record | Contract |
|---|---|
| Workflow, Task | A plan has stable task IDs, tool/argument pairs, artifact inputs and outputs, named conditions, risk and reversibility. Status and validity are independent. Workflow validation checks unique task IDs, references, contract presence for inputs produced by other tasks, and acyclicity. Use distinct logical artifact IDs when a plan must distinguish an initial input from an output that later updates the same adapter object. |
| DependencyContract, ArtifactReference | A directed producer–consumer edge refers to an artifact and required fields, a condition, or both. An empty field list on an artifact reference denotes whole-object scope. Fields are opaque canonical names for now. |
| Artifact | Logical ID and adapter object identity, revision by version or fingerprint, observed fields, provenance through producer/consumers, and timestamp. |
| Evidence | Observation ID and source, artifact scope, JSON values, observed time, optional freshness deadline and logical operation ID. A timezone is mandatory. |
| ToolRequest, OperationIdentity | A request carries a logical operation ID scoped to a workflow and task, a 1-based attempt, and an optional adapter-supported idempotency key. |
| ToolOutcome | Reported success still requires verification. Confirmed failure and unknown outcome are distinct. Failure or uncertainty carries diagnostic detail. |
| RiskClassification, ReversibilityClassification | Classify effects independently from their reversibility. Tool registry capabilities and authorization govern the actual action. |
| RecoveryDecision, RecoveryStrategy, ExecutionBudget | A decision records a strategy, rationale, affected tasks, evidence and optional observable estimates. Probe, rollback and compensation have distinct representations. Defaults allow 3 recoveries per task and 20 per workflow. The caller supplies a total tool-call budget. |

Records support Pydantic JSON round trips. Field mappings contain JSON values and require copy-on-write discipline because Pydantic's frozen configuration is shallow. Conditions are named predicates. The state store persists the names as data. Tool-specific argument checks, condition registration, and scheduler transition guards belong to later modules.

## Durable runtime state

`StateStore(path)` owns a file-backed SQLite database. It checks its runtime application ID, applies schema migrations atomically, and rejects unrelated databases and unsupported future versions. The benchmark evaluator uses its own storage and has no interface through this store.

- Load or enumerate workflow snapshots with `load_workflow` and `workflow_ids`. Update execution and validity independently through `set_execution_status` and `set_validity_status`.
- Append evidence and recovery decisions with `append_evidence` and `append_decision`. Histories are ordered by SQLite insertion sequence. `record_artifact_observation` adds evidence and its optional artifact revision in one transaction. Logical artifact IDs are workflow-scoped. Adapter object identity uses app and object ID. Revisions carry a version, fingerprint, or both. A missing observation carries no revision or field values. `changed_fields` compares observed values for named fields on the same object and returns unknown when inputs are insufficient. A version-only change does not establish field invalidation. A whole-object dependency requires whole-object scope on both endpoints.
- The lifecycle is `record_intent`, `record_dispatch`, `record_outcome`, and `record_verified_effect`. Record both intent and the dispatch marker durably before invoking the adapter. A marker without an outcome may mean the adapter was never called or that the action committed before the process stopped. Confirmed failure means the caller knows the action had no effect. Reported success and UNKNOWN remain unresolved until suitable operation-linked evidence supports an applied or not-applied finding. The store enforces evidence linkage and timing. The future verifier must establish semantic sufficiency.
- `load_for_restart` returns a reconciled view and unresolved attempts, with affected tasks blocked and uncertain. It does not execute actions. `create_checkpoint` and `restore_checkpoint` operate transactionally on workflow snapshots. Restoration keeps operation and observation history. An unresolved dispatch blocks the restored task. Tasks with changed, settled operation records return to verification. A checkpoint does not reverse an external effect or establish that previously observed conditions are still current.

SQLite serializes writes. Each API call uses a transaction and waits up to five seconds on locks. Use one scheduler per workflow. The store has no worker fencing, distributed transaction, or exactly-once dispatch guarantee. Adapters must keep credentials outside requests, evidence, and diagnostics. The store rejects common credential-shaped fields and values as a second line of defense. Arbitrary secrets embedded in otherwise ordinary text cannot be reliably identified.

## Upcoming runtime boundaries

- The scheduler will use the durable operation API. A retry of the same effect retains logical identity and any supported key while incrementing the attempt. A changed intended effect gets a new logical ID. Unknown irreversible effects require observation and escalation when unresolved. Dispatch authorization, including protection across different tasks and workflows, belongs to the scheduler's safety policy.
- The planner and runtime verifier consume adapter observations. The evaluator receives a separate simulator view and side-effect log. The fault injector runs in the harness at predefined logical triggers. Only observable consequences cross into the agent.
- Replan matching uses compatible tool semantics, dependency contracts, and artifact identity, followed by verification of reused work. Task names alone are insufficient.
- Hard feasibility checks precede lexicographic minimization of estimated valid tasks discarded, tool calls, and unresolved conditions. Rollback restores a reversible change. Compensation applies a separate authorized effect. No-progress signature and tie-breaking rules still need approval.
