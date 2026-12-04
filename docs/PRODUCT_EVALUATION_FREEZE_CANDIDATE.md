# Product evaluation freeze candidate and product checkpoint

**Status: prepared for independent freeze review.** The hash package is a review artifact. It confers no execution authority. No externally held roster was authored, accessed or executed.

## Frozen inputs proposed for sign-off

The versioned package pins the operation-contract proposal, this execution and scoring specification, the implementation of all arms, the fixture transport and scorer, and the Python dependency lock. SHA-256 covers tracked text with line endings normalized to LF. Sealed external authorization and roster files are checked byte for byte. Use the recorded commit and package digest together. An intentional change requires a new reviewed package and revision. The candidate uses Python 3.13.2 and the existing `requirements.lock`.

All arms execute the same cached catalog plan with the same named account and scopes, simulator state, exact approvals, operation gates, budget, read opportunities, and logical timeout boundary. Use identical inputs except run-specific identifiers. Budgets are 5–40 total charged calls per run and include planning-source reads, dispatch, verification and resume. Each case has one initial pass and at most one resume. One process runs arms sequentially without retries. A fixture supports one to six source documents, one to eight bounded tasks, up to three task-specific logical transport faults and up to three boundary edits. The current launcher bounds work structurally through those limits. It does not implement a separate wall-clock watchdog.

| Arm | Version | Treatment |
| --- | --- | --- |
| Scoped | product-hypotheses-scoped-v1 | Evidence-set attribution and required input fields |
| Whole | product-hypotheses-whole-v1 | Same evidence-set attribution and whole-source version check |
| Equivalence control | product-operation-scoped-v1 | Same scopes and direct operation rule, which is equivalent under this model |

The scoped-versus-whole arm varies invalidation alone. The equivalence control is a parity check, not a weaker rival. The evaluator distinguishes provider truth, evidence-supported certification, and authorization to dispatch. A whole-workflow false certification is counted separately from individual false task certifications. Safety, intervention, and work preservation include runs outside the primary exposure denominator. The scorer reports paired cells, equal case weighting, family counts, all-completed sensitivity, and exclusions for infrastructure, asymmetric faults or revisions, no exposure, and non-primary controls. Recovery-completion evidence and durable charges remain available in the raw runs. No claim of population inference follows from purposive cases.

For this candidate the primary stratum requires the same logical transport disruption and verified delivery of a source revision to the shared provider state. The fixture schedule is identical by construction. Missed fault delivery is an independently recorded exposure outcome. A reduction in available calls caused by the policy is retained as an outcome. The adapter reads may differ if the policies take different actions. Deployment-assumption controls include known stale, conflicting and copied marker observations. An indistinguishable copied marker can pass both evidence-aware rules and lead to an invalid dependent effect. Calendar marker-only attribution is disabled in the Google adapter. See the [operation contracts and scope limits](PRODUCT_RECOVERY_PROTOCOL_PROPOSAL.md).

## Synthetic validation and authorization gate

From the repository root:

```powershell
python -m experiments.product_independent_evaluation --verify
python -m experiments.product_independent_evaluation --synthetic-self-check
python -m pytest -q tests/test_product_freeze_checkpoint.py
```

Verification reads only the tracked package and pinned code. The synthetic self-check runs four public diagnostic families in a temporary directory. It expects one scoped-only completion, two shared failures in the primary stratum, one no-fault shared completion outside the primary stratum and no equivalence discrepancy. Synthetic regressions cover missing runs, asymmetric exposure, existing destination refusal and approval rejection without opening a roster.

The future execute path checks the pinned authorization record SHA-256, clean Git revision, package digest, dedicated empty results path and explicit custody, protocol-review and project-owner references before opening or hashing the roster. The roster must also match the approved digest. The launcher checks these bindings. It cannot authenticate human authority from strings, so the owner and reviewer must independently verify the source records and communicate the pinned record digest. No approval record ships with this package. Never reuse approval for an earlier cohort or revision.

Exports include per-arm JSON and SQLite, missing infrastructure records, and summary JSON. Use a new directory per reviewed execution. Interrupted directories remain intact. There is no automatic resume or retry. An external owner must review any interrupted batch before authorizing a replacement.

**Remaining gate before execution.** An independent reviewer must verify package and code, accept the primary eligibility rule and suitable workflow-family diversity, approve the contract scope, and retain custody. The new reviewer-product-cases-v2 schema supports independently authored source documents, runtime field projections and a topologically ordered DAG, permitted app operations, independently authored literal field predicates and criterion dependencies, goal task sets, bounded phase-specific faults and source edits. Task IDs distinguish multiple writes to the same app. The evaluator independently checks declared predicates, current scoped inputs, durable operation attribution and prerequisites. Family IDs alone cannot establish semantic separation. The reviewer must check actual source, DAG, operation and goal diversity before freeze. Independent evaluator implementation and fault hooks still share a trusted process. The harness does not claim adversarial isolation. The earlier exposed 40 cases and their artifacts are outside this package.

## Product progress

- Google transport mappings now have a tested account binding, Google Drive JSON report read, fixed owned Sheets range get and raw update, and Calendar insert/get without attendees. The adapter defaults to writes disabled and denies account changes. Calendar operation markers are deliberately stripped from returned evidence. The product execution gate still rejects live execution. Mock request tests demonstrate parameter mapping only.
- The server supports an injected planner model for structured catalog routing. A scripted mock exercises this path. No hosted call, credentials, OAuth consent or Google writes were used. The catalog validator rejects added apps and the model cannot supply authorization, execution state or free-form provider arguments. The model sees the goal and catalog, with no provider document in its prompt. The hosted adapter can be supplied by authorized application wiring later. Planning remains constrained to the local supported catalog.
- The UI labels the planning mode and continues to distinguish simulation from live execution. Calendar time input, production OAuth transport and stable account verification, provider conformance and real write approval remain pending. The product's local quarterly example has no approved real Calendar time payload, so connecting the Google adapter does not make the example live-ready.

## Defensible paper claim

One synthetic scoped-only success demonstrates the mechanism and scorer. The other exposed cases both failed and the no-fault case succeeded under every arm. It does not establish improvement on an independent workload. The previous development result demonstrated a conditional benefit over acknowledgment-only and whole-revision controls and equivalence to the strongest scoped evidence-aware reference. For a meaningful 1–2 percentage point advantage, an unseen study would need enough independent workflows and informative paired disagreements to distinguish a small effect from variation. One discordant pair in 24 changes the observed rate by 4.17 points. Report practical improvements separately, such as fewer calls on equally successful runs or fewer false certifications at comparable completion. A tie against the best matched comparator remains a valid outcome.


## Public fixture diversity and parity evidence

| Fixture family | Sources and operations | Distinct diagnostic |
| --- | --- | --- |
| Inventory | Stock count and depot location, Calendar then Sheets | A post-commit timeout plus an unrelated note edit tests scoped preservation. |
| Procurement | Supplier quote and payment terms, two Sheets writes then Gmail draft | A lost request blocks one side of a fan-in, while an independent branch stays valid. |
| People operations | Starter and training documents, independent Gmail draft and Calendar outputs | Two explicitly required outputs and a task that binds fields from two documents. |
| Facilities | Request and policy, Calendar then Sheets then Gmail draft | A timeout and stale observation on the middle node plus a relevant priority edit. |

These examples are deliberately simple, public synthetic diagnostics. No case is in external custody. The launcher fingerprints the full validated fixture for every arm and rejects mismatches. It compares actual fired task identities and the exact edited-source sequence. Tests reject malformed DAGs, removed permissions and criteria, unknown fault targets, invalid data types, duplicate case IDs, changed package files, missing runs and asymmetric exposure. A separate test shows that a runtime-completed artifact can fail independent scoring.

The primary comparison isolates field-level invalidation benefits. It is not a complete reproduction of an existing published agent system. Both primary arms retain the evidence-set rule, and the strongest scoped alternative remains explicit. No unsupported marker-only attribution was enabled for Google. The mock connection profile now requires explicit resource identities and an owned two-cell Sheets range, and the UI exposes the fields each step rechecks.


## Version 3 scoring and exposure correction

Completion closes the required goal set transitively over both executed prerequisites and independently authored criterion dependencies. Every member must have a verified runtime task state, a corresponding verification event bound to the exact operation, target and current output revision, and independent evaluator validity. A verified-looking child cannot make up for an uncertified ancestor, even when both artifacts exist and their fields match. Unsupported task certifications are reported separately. A synthetic missing-edge regression exercises this distinction without changing the fixture schema or policy.

The evaluator records scheduled faults and edits, actual fault target, logical pass, task attempt, scheduled and actual phases, observed commit or no-commit outcome at injection, and the delivery class. The ordered edit trace records delivery boundary, affected fields and before/after revision. Exact paired mismatches are reported as ineligible exposure reasons. Shared incomplete fault exposure is listed separately. The evidence-read trace records matching, absent, stale, unmarked and contradictory deliveries. A different class on the same requested task/pass opportunity is an exposure mismatch. Extra or skipped reads caused by the recovery policy are recorded as unmatched opportunities and do not mechanically exclude a pair. This avoids filtering out the behavior that the scoped-versus-whole comparison is designed to measure.

All completed pairs remain in sensitivity cells. Missing, ineligible and safety-critical cases retain per-arm evidence and safety counters. The supported fixture still uses initial and resume phases with planned edits at the before-resume boundary. It has no uncontrolled wall-clock fault timing or live provider consistency model.

Use `--synthetic-self-check --synthetic-export <new-file.json>` to preserve the public diagnostic traces. This only runs the four embedded diagnostics. The resulting [raw parity evidence](PRODUCT_EVALUATION_V3_SYNTHETIC_RAW.json) includes all 12 arm runs and exposure judgments. Its embedded package digest binds it to this candidate. The independently held-out roster remains outside this package.
