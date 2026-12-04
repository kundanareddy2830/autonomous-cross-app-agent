# Independent reviewer handoff

**Status:** the project owner reports conditional independent source sign-off. The signed protocol freeze, private roster custody and separate execution approval are distinct future records. Please review and retain those records independently.

| Item | Reviewed value |
| --- | --- |
| Repository checkpoint | Draft PR #19 |
| Git revision | `3c5c62f90f9b78f9b3c07113425298f059cb7e06` |
| Candidate | `product-recovery-candidate-v3` |
| Package SHA-256, LF-normalized repository text | `287ba1aefa322622b052e90be9024b734297c553e3fd0064f8223e4fff968231` |
| Private roster envelope | `reviewer-product-cases-v2` |
| Runtime | Python 3.13.2 and the exact pins in `requirements.lock` |
| Reviewed verification | 358 tests passed and one skipped locally, CI run 47280205177 passed |

[Draft PR #19](https://github.com/kundanareddy2830/autonomous-cross-app-agent/pull/19) · [Reviewed CI](https://github.com/kundanareddy2830/autonomous-cross-app-agent/actions/runs/47280205177) · [Freeze specification](PRODUCT_EVALUATION_FREEZE_CANDIDATE.md) · [Operation contracts](PRODUCT_RECOVERY_PROTOCOL_PROPOSAL.md) · [Package inventory](PRODUCT_EVALUATION_FREEZE_CANDIDATE.json) · [Public synthetic evidence](PRODUCT_EVALUATION_V3_SYNTHETIC_RAW.json)

## Verify and freeze

1. Independently check out the exact revision in a separate clean checkout. Verify Python and the lockfile. Run `python -m experiments.product_independent_evaluation --verify` and compare its output byte-for-byte with the digest above. The optional `--synthetic-self-check` runs only the four public diagnostics.
2. Inspect the pinned contracts, launcher, scorer and boundaries. Review the public equivalence check and test outcomes. Record a dated sign-off referring to the exact revision, package digest, scoring rules, approved scope and any unresolved limitations. Store the record with the reviewer. A product branch is not the reviewed execution revision.
3. Author the private roster after confirming the freeze. Keep candidates, fault schedules, goals, fixture values, budgets, expected results, and exclusions outside this workspace and away from the implementation team. Validate the fixture schema and compute a byte-for-byte SHA-256 of the sealed roster in reviewer custody. Retain access history, the roster fingerprint, and who can release or execute it. Do not send cases for development debugging.
4. Provide a genuine custody reference and freeze sign-off to the project owner. The owner must separately authorize execution against the exact revision, package digest, sealed roster digest and fresh results destination. Use authentic owner, custody and protocol-review references. The launcher requires the authorization record's SHA-256. The implementation team must not generate approval on the owner's behalf. The reviewer may operate the run to retain custody. No authorization record or roster is bundled here.

## Workflow diversity and comparison

Use at least four genuinely distinct workflow families and keep within the launcher's 4–100 case schema. Distinct means different source documents and fields, DAG shapes, goal conditions and permitted app combinations. Do not rename the public cases or reuse the exposed H01–H40 cohort. Favor a mix of chains, fan-in and independent branches, with Calendar, Sheets and draft operations where their contracts apply. Include unrelated and relevant edits, no-fault controls, insufficient budget, absent or contradictory evidence and nonrecoverable cases. Use each case's bounds of 5–40 charged calls, at most eight ordered tasks, up to three faults, and up to three before-resume edits. Preserve both favorable and unfavorable cases.

**Primary endpoint.** Paired independently verified completion for eligible pairs with matched logical fault and source-revision exposure. Compare field-scoped invalidation with whole-source revision invalidation. Both arms share the same evidence-set verifier, plans, executor, approvals, operations and budget. Equal-weight the eligible workflows and report both succeed, scoped only, whole only, and neither. Report mean paired difference and the all-completed sensitivity analysis. The direct-operation verifier with field scopes is a parity comparator that should tie under the declared evidence model. This tests scoped invalidation, not superiority over full published agent systems.

**Safety endpoints.** Report false task certification and affected runs, invalid dependent attempts and commits, duplicate attempts and commits, valid work preserved, and interventions, with denominators from the pinned specification. Preserve missing, incomplete, ineligible and safety-critical records. An extra read caused by a selector is not automatically a comparable delivery mismatch. Report matched classifications and unmatched requested opportunities separately.

**Limitations for sign-off.** Trusted in-process simulator wiring is not adversarial isolation. Faults attach to logical initial and resume boundaries. The scenario schema does not model live provider consistency, independently authenticated operation markers, or general concurrency. If a sealed roster exceeds those semantics or the results warrant a protocol change, retain the original records and seek documented review before changing anything.
