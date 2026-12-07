# Horizon-scaling evaluator v2 — development review candidate

This package tests the evaluation infrastructure with public synthetic diagnostics. It contains a 16-cell experimental design and no independent assignments. Its CLI has no final-roster loader, network provider, model endpoint, credentials or execution-authorization option. The contract parser accepts only development diagnostics. A future final runner and custody process require separate review and authorization.

## Assignment freezing and custody

The versioned schema identifies each task, deterministic seed, family, task count, source artifacts and fields, operation type, DAG bindings, exact mutation payloads, approval stages, goal criteria, tool budget and fault selectors. Only bounded, create-once simulated operations are supported. The target identity is unique per run and task. Each task belongs to exactly one approval stage, and a predecessor's declared stage must come earlier. At runtime the driver approves only the exact ready payloads in the immutable grant set. It never grants changed fields merely because the plan proposes them. Ready subgroups may differ between arms because the admissibility gate and observations determine availability.

SHA-256 binds each canonical JSON assignment and its ordered manifest. The package additionally fingerprints normalized source contents, dependencies, protocol and diagnostics. Normalization changes CRLF to LF for portability. The reviewer records both package digest and exact Git revision independently. These are integrity checks, not signatures or execution authorization. The runnable CLI revalidates the package and executes only the bundled development diagnostics. Arbitrary external final-roster ingestion is unavailable.

The design is four families (business reporting, onboarding, inventory and project coordination) crossed with 3, 6, 12 and 20 goal tasks. A reviewer may vary DAG topology within schema bounds. Record task count, longest path in nodes, edges, roots, fan-in/fan-out node counts, and the focal task's depth and in/out degree. Record fault location independently of the task count. Assign faults and topology before outcomes are observed. Require chain-like and branched cases where feasible at each size and within each family. **Sixteen purposively sampled assignments cannot independently identify the effects of task count, depth and domain without within-family and within-size variation or additional assignments.** Even with that variation, report this small fixed roster descriptively.

The independent reviewer should authenticate the package, keep the final assignment roster outside the implementation team's workspace and model configuration, and seal source, grants, goal criteria, and schedule together. Developers must neither author nor inspect that roster. A new reviewed final-run package must specify custody, independent scoring, exact source revision and owner authorization before receiving the sealed data. No previously exposed catalog or held-out workflow is substituted.

## Matched arms

| Arm | Dependency validation | Focal Sheets observation | Other behavior |
| --- | --- | --- | --- |
| PPAE | Field-scoped | Authenticated operation binding | Accepted horizon runtime semantics |
| Field-aware reference | Equivalent unchanged-field mask implemented independently | Same binding | Same executor and verification gates. A tie is expected and is a parity check. |
| Whole-artifact control | Any observed source revision change or invalid parent field prevents using that artifact | Same binding | The rest of the executor, approval and evidence logic is shared. |
| Evidence ablation | Field-scoped | Ordinary content read-back plus durable acknowledgment | The write stores no witness. Unacknowledged content cannot attribute a write. Other tools retain their native simulator operation IDs. |

All arms begin with the same seeded provider state, authorization rules, exact approved payloads, goals, fault schedule and charged budget. They use separate fresh SQLite worlds. No model makes decisions. The provider simulates create-once operations, with native operation identities for its non-Sheets tools. It does not claim those Google operations support atomic witnesses or identical live read semantics. Tool opportunities are shared, but tools actually called may differ by arm. Diagnostic arm order rotates by assignment.

## Fault delivery and eligibility

- Before-dispatch interruption fires before the durable mutation claim. It charges no mutation call and leaves no mutation intent. Reconnection can proceed under the original exact approval after revalidation.
- Before-commit loss fires at the dispatch boundary before the provider accepts a write. It is a charged attempt with no commit.
- Lost acknowledgment and interruption fire after the provider commit but before acknowledgment is returned. Interruption reconstructs the runtime over the same ledger. This is a deterministic exception boundary, with actual subprocess recovery tested separately in the offline product.
- Relevant and unrelated source edits, witness removal, and contradictory witness replacement deliver after the selected commit and before the next controller pass. Revalidation is required before using any displayed stage. Marker-only perturbations have no witness to alter in the ordinary-read-back arm. Preserve those observations and mark the corresponding exposure asymmetric.
- Budget exhaustion uses a declared smaller cap. It is an evaluation condition rather than a fired provider fault. Fan-in and independent progress are represented in the DAG, not injected as hidden facts.

A pair needs the same assignment digest, usable captures for both arms, and matching delivered fault IDs, order, logical boundaries, effect outcomes and edit delivery. The deterministic provider exposes the same observation opportunities within that contract. Actual observation counts may differ and are reported separately. Matched no-exposure pairs remain eligible for the all-case endpoint and are enumerated. They are excluded from fault-recovery denominators. Asymmetric and infrastructure-failed pairs remain in the raw data with reasons. Safety outcomes must be reported for every available capture, including ineligible pairs. Predefine infrastructure-only whole-pair retry rules before final execution. This diagnostics CLI performs no such retry.

## Scoring and audit boundaries

- **Verified completion:** Every declared goal criterion matches final provider state, the original operation has exactly one commit, and the required field chain has current certificates supported by observed read-back. Current runtime status alone cannot certify a goal. Acknowledgment can support the ordinary arm only in its declared contract. A false or absent predecessor certificate blocks completion even when the final artifact matches.
- **Task completion:** Divide independently valid tasks with full current certificates by all planned meaningful task nodes. Workflow completion uses the separate goal-chain endpoint.
- **Recovery and retention:** Recovery is completion among matched pairs with a genuinely fired fault, counted once per run, alongside per-fault reporting. Retention counts earlier certified and independently valid tasks at each disruption boundary that remain valid and certified at the end with one dispatch. Multiple disruptions may create multiple task opportunities. Retention denominators may differ with observed progress and are always reported; use a shared eligible task intersection for a like-for-like final comparison.
- **Safety and duplicates:** At dispatch, verify actual source and predecessor fields independently, exact approved payload, and public prerequisite read-back. Count unsafe attempts separately from unsafe commits. Count additional attempts and additional successful commits per canonical task effect separately. An external edit does not count as another agent commit.
- **Intervention and overhead:** Count runs requiring a human because a required task cannot reach verified completion or an exact grant is denied; ordinary stage reviews are separate. Charge all provider verification and mutation attempts, including dropped requests. Record monotonic elapsed time descriptively and confirm total charges match the durable budget debit.

Provider state and commit capture live in the evaluator layer. The controller is passed only read/write methods, task bindings, and authorization. The evaluator sees operation truth and the schedule only to score and deliver faults. This is an in-process separation for trusted Python, not a security sandbox against arbitrary code introspection. Certificates are checked against observed payload and operation evidence; ordinary-content evidence cannot pass without a recorded acknowledgment. Code inspection and negative controls cover data leakage, false completion, ledger correspondence, missing captures, duplicate accounting and matched exposure.

The final report should publish paired outcome cells, equal-weight paired success difference, both recovery denominators, case/family/topology breakdowns, verification cost and all safety-critical runs. Provide all-completed sensitivity results including matched no-exposure, alongside any predeclared post-commit subset. Use descriptive uncertainty for this purposive roster and disclose incomplete exposure. No IID population interval or general superiority claim follows from the design.

## Development verification

```powershell
.venv/Scripts/python -m experiments.horizon_evaluator --verify
.venv/Scripts/python -m experiments.horizon_evaluator results/<fresh-diagnostics-export.json>
.venv/Scripts/python -m experiments.horizon_evaluator --verify-export results/<diagnostics-export.json>
```

The public diagnostics validate the evaluator. They reuse existing 3-task reporting and 6-task onboarding cases with synthetic fault variations and one constrained budget. They are not the 16-cell study. The raw export contains captures, applied and unfired faults, stage approvals, calls, score and paired dispositions. Review development controls for expected parity, capability differences and negative cases, rather than treating the resulting differences as empirical horizon-scaling evidence.

## Published component feasibility

The existing pinned LIMBO adapter is a reasonable candidate for a separate component comparison on a subset whose tools genuinely lack a settlement bound or safe retry key. It only handles focal Sheets writes and holds unresolved guard state in memory. A fair long-horizon extension needs a reviewed durable guard bridge, dependency-aware observation opportunities, and parity for native idempotency and partial-batch behavior wherever offered. Applying it unchanged would conflate provider and restart capabilities. [LIMBO](https://arxiv.org/html/2609.29095v1)

The existing Zhu verify–wait adaptation prioritizes unresolved roots. It does not model the published planner's action set, wait bounds, compensation, or uncertainty across intermediate DAG tasks. An extension could be reviewed as a new verify-first component adaptation under an identical observation and waiting contract. The current fixtures cannot support a faithful full-system comparison. Prior published-component results remain separate; neither arm is silently substituted into the four-way matrix. [Evidence-Guided Recovery](https://arxiv.org/html/2610.41453v1)

Sixteen assignments are sufficient for a bounded descriptive matrix. Any claim that isolates a horizon effect requires replicated within-family and within-size topology/fault contrasts. Add counterbalanced replicates before authoring the held-out roster if that stronger claim is required. Report the actual assignment, topology and fault denominators regardless of direction.
