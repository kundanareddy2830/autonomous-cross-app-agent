# Product evaluation freeze candidate and product checkpoint

**Status: prepared for independent freeze review.** The hash package is a review artifact. It confers no execution authority. No externally held roster was authored, accessed or executed.

## Frozen inputs proposed for sign-off

The versioned package pins the operation-contract proposal, this execution and scoring specification, the implementation of all arms, the fixture transport and scorer, and the Python dependency lock. SHA-256 covers tracked text with line endings normalized to LF. Sealed external authorization and roster files are checked byte for byte. Use the recorded commit and package digest together. An intentional change requires a new reviewed package and revision. The candidate uses Python 3.13.2 and the existing `requirements.lock`.

All arms execute the same cached catalog plan with the same named account and scopes, simulator state, exact approvals, operation gates, budget, read opportunities, and logical timeout boundary. Use identical inputs except run-specific identifiers. Budgets are 5–40 total charged calls per run and include planning-source reads, dispatch, verification and resume. Each case has exactly one initial pass and at most one resume. One process runs arms sequentially without retries. A fixture allows at most one logical transport fault and one boundary edit with at most three application tasks. The current launcher bounds work structurally through those limits. It does not implement a separate wall-clock watchdog.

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

Verification reads only the tracked package and pinned code. The synthetic self-check runs one embedded, labeled case in a temporary directory. It expects one scoped-only completion and no equivalence discrepancy. Synthetic regressions cover missing runs, asymmetric exposure, existing destination refusal and approval rejection without opening a roster.

The future execute path checks the pinned authorization record SHA-256, clean Git revision, package digest, dedicated empty results path and explicit custody, protocol-review and project-owner references before opening or hashing the roster. The roster must also match the approved digest. The launcher checks these bindings. It cannot authenticate human authority from strings, so the owner and reviewer must independently verify the source records and communicate the pinned record digest. No approval record ships with this package. Never reuse approval for an earlier cohort or revision.

Exports include per-arm JSON and SQLite, missing infrastructure records, and summary JSON. Use a new directory per reviewed execution. Interrupted directories remain intact. There is no automatic resume or retry. An external owner must review any interrupted batch before authorizing a replacement.

**Remaining gate before execution.** An independent reviewer must verify package and code, accept the primary eligibility rule and suitable workflow-family diversity, approve the contract scope, and retain custody. The current fixture schema supports catalog compositions over one bounded report with one boundary edit and one fault. Family IDs alone cannot establish meaningful semantic separation. The reviewer should reject an inadequate roster or request a versioned fixture-schema expansion before freeze. Independent evaluator implementation and fault hooks still share a trusted process. The harness does not claim adversarial isolation. The earlier exposed 40 cases and their artifacts are outside this package.

## Product progress

- Google transport mappings now have a tested account binding, Google Drive JSON report read, fixed owned Sheets range get and raw update, and Calendar insert/get without attendees. The adapter defaults to writes disabled and denies account changes. Calendar operation markers are deliberately stripped from returned evidence. The product execution gate still rejects live execution. Mock request tests demonstrate parameter mapping only.
- The server supports an injected planner model for structured catalog routing. A scripted mock exercises this path. No hosted call, credentials, OAuth consent or Google writes were used. The catalog validator rejects added apps and the model cannot supply authorization, execution state or free-form provider arguments. The model sees the goal and catalog, with no provider document in its prompt. The hosted adapter can be supplied by authorized application wiring later. Planning remains constrained to the local supported catalog.
- The UI labels the planning mode and continues to distinguish simulation from live execution. Calendar time input, production OAuth transport and stable account verification, provider conformance and real write approval remain pending. The product's local quarterly example has no approved real Calendar time payload, so connecting the Google adapter does not make the example live-ready.

## Defensible paper claim

A synthetic scoped-only success demonstrates the mechanism and the scorer. It does not establish improvement on an independent workload. The previous development result demonstrated a conditional benefit over acknowledgment-only and whole-revision controls and equivalence to the strongest scoped evidence-aware reference. For a meaningful 1–2 percentage point advantage, an unseen study would need enough independent workflows and informative paired disagreements to distinguish a small effect from variation. One discordant pair in 24 changes the observed rate by 4.17 points. Report practical improvements separately, such as fewer calls on equally successful runs or fewer false certifications at comparable completion. A tie against the best matched comparator remains a valid outcome.
