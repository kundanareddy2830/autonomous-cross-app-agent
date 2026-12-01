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

Records support Pydantic JSON round trips. Field mappings contain JSON values and require copy-on-write discipline because Pydantic's frozen configuration is shallow. Conditions are named predicates, with no arbitrary expression execution. Tool-specific argument checks, condition registration, runtime transition guards, state timestamps, attempt history, and durable storage belong to later modules.

## Upcoming runtime boundaries

- The scheduler persists operation intent before dispatch. A retry of the same effect retains logical identity and any supported key while incrementing the attempt. A changed intended effect gets a new logical ID. Unknown irreversible effects require observation and escalation when unresolved.
- The planner and runtime verifier consume adapter observations. The evaluator receives a separate simulator view and side-effect log. The fault injector runs in the harness at predefined logical triggers. Only observable consequences cross into the agent.
- Replan matching uses compatible tool semantics, dependency contracts, and artifact identity, followed by verification of reused work. Task names alone are insufficient.
- Hard feasibility checks precede lexicographic minimization of estimated valid tasks discarded, tool calls, and unresolved conditions. Rollback restores a reversible change. Compensation applies a separate authorized effect. No-progress signature and tie-breaking rules still need approval.
