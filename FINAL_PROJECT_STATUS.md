# Final project status

**Review candidate, 4 December 2026.** The selected mechanism is PPAE with atomic operation-bound evidence, field-scoped input revalidation, independent provider read-back and progress-preserving resume. The runnable application is a single-user localhost simulator. The live Google work is a separate conformance harness with an explicit approval gate.

## Architecture and retained mechanisms

1. A bounded goal router produces a catalog workflow. The optional hosted model proposes only the catalog applications and cannot expand the goal's allowed write scope. The browser previews the exact payloads and requires explicit simulated approval.
2. The product executor records the plan, approval, budgets and intent in SQLite before shipping an authorized mutation. Each task has a stable logical operation identity. The provider SQLite database is separate from the execution ledger.
3. The default application server uses [AtomicLocalWorkspace](backend/product/atomic_local.py) for simulated Sheets. A single transaction commits the output and a witness bound to account, target, operation and canonical payload. A joined provider read verifies the witness and observed payload using [the witness verifier](backend/product/commit_witness.py). The synthetic signing key is specific to simulation. Calendar and drafts continue to use native simulator operation identities.
4. [The product runtime](backend/product/runtime.py) independently reads output and checks approval, current source fields and verified producer outputs. It reuses valid independent work after restart. An ambiguous Sheet write without qualifying evidence stays unresolved, and its dependent work waits without replaying that write. Legacy simulated writes created without a witness can still use persisted acknowledgments plus matching read-back. An unacknowledged legacy Sheet write requires intervention.
5. The benchmark subsystem independently scores effects. The product UI reports runtime verification decisions and the durable event timeline. Evaluator truth remains outside the agent's verification policy.

| Mechanism | Disposition |
| --- | --- |
| Modules 2–9 typed state, graph contracts, planner, verifier, execution and P1 adaptive recovery | Retained as the original research engine and frozen benchmark lineage. The localhost product has a separate, narrower execution runtime. |
| P1-v1 and B5-v1 | Frozen reference policies. Neither is relabeled as the selected product configuration. |
| P2 artifact repair, receipt reconciliation and goal-aware candidate selection | Archived experimental capabilities on main. Development gains were case-specific. The product makes no general repair or compensation claim. |
| V3 AND–OR contingency search and durable reservations | Separate design and prototype drafts #17 and #18. The conservative selector is excluded from the selected runtime. The development comparison reported 7/19 versus optimistic 8/19, with zero wins, 18 ties and one loss. |
| Three-read goal-aware verification scheduling | Archived developer-only diagnostic and source. Pair lookahead and triple search tied at 6/12 and 37 calls each, with more search expansions for triples. Neither selector is wired into the product runtime. |
| Generic content/acknowledgment verification | Retained for known acknowledgments and the primary controls. Matching content alone cannot attribute an ambiguous write. |
| Atomic witness, scoped resume and independent read-back | Selected application mechanism. The matched evidence-aware controls also benefit from the same witness. |

## Implemented application and research capabilities

| Area | Current behavior and scope |
| --- | --- |
| Backend | `backend/product/server.py` exposes capabilities, preview, exact approval, run retrieval and advance/resume. `runtime.py` persists and charges work, checks fields and predecessor verification, and blocks ambiguous replay. One server per data directory. |
| Frontend | `frontend/product.html`, `product.js` and `product.css` provide goal entry, exact write preview, approval, simulated interruption/resume, connection state, remaining calls and a run timeline. |
| Planning | Offline routing requires no credentials. Hosted catalog validation is optional and request-limited. The separate research planner supports validated structured DAGs and bounded repair. The product is scoped to its catalog and sample source. |
| Google | `google.py` maps provider operations using injected transports. `google_transport.py` provides allowlisted read-only transport. `experiments/live_workspace_comparison.py` is a mock-tested, separately authorized Sheets-write/Calendar-insert conformance runner. The product still reports Google disconnected. Account consent, live write contracts, token lifecycle management and real provider conformance remain pending. |
| Evaluation | The legacy frozen evaluator, archived cohort, baseline runners and reports remain separate from the product protocol package. The latter has synthetic family and exposure validation and a reviewer custody gate. It predates the selected witness comparison. |

## Verified research evidence

| Study | Verified result and boundary |
| --- | --- |
| 13-workflow primary comparison | PPAE 5/13 vs. official LIMBO Guard and Zhu verify–wait adaptation at 1/13 each. +4 completions, +30.77 percentage points, +400% relative to 1/13. Fired-fault recovery 4/11 vs. 0/11. Preservation 12/13 each. Zero observed unsafe dependent effects or duplicate dispatches. Calls 113 vs. 105; checks 83 vs. 79. |
| Enhanced controls | Each evidence-matched published component completed 5/13 with 113 calls and 83 checks. The gain comes from the provider evidence capability. |
| Trusted atomic-ID ablation | The signed witness and equivalent trusted atomic ID each completed 5/13. This isolates the value of trusted operation binding from the particular signature representation. |
| Historical frozen P1-v1/B5-v1 cohort | 40 eligible pairs, 24/40 completion each, 9/25 recovery each, 54/69 preserved opportunities each. Calls 361 vs. 363. H01/H02 had been exposed before the replacement study and the cohorts were kept separate. The cohort is now exposed and cannot serve as fresh evaluation for this mechanism. |
| Live comparison preparation | Nine synthetic conformance trials exercised all three arms and their authorization gate. Real Google performance is unmeasured. |

Read the [primary report](docs/PUBLISHED_PRIMARY_COMPARISON.md), [new raw runs](docs/PUBLISHED_PRIMARY_COMPARISON_RAW.json), [original enhanced archive](docs/PUBLISHED_RECOVERY_COMPARISON_RAW.json) and [witness ablation](docs/COMMIT_WITNESS_DEVELOPMENT.md). The archive SHA-256 linked by the primary export is `8ea3e84c481e9c88454b3931a08f80e7dbefecda26a573c9cfd4b190a1290f8e`. The primary export ran only the two missing original-evidence arms. Reproduction requires clean official LIMBO at `2db09fba22a0572a70639162a808906409f612a8`. The commands below are optional replays to fresh outputs.

```powershell
.venv/Scripts/python -m experiments.published_primary_comparison --limbo <official-checkout> --archive docs/PUBLISHED_RECOVERY_COMPARISON_RAW.json <fresh-primary.json>
.venv/Scripts/python -m experiments.published_recovery_comparison --limbo <official-checkout> <fresh-enhanced.json>
```

The paper contribution is a scoped application of atomic operation binding at a cross-application dependency boundary. After a lost acknowledgment, a qualified read-back can release downstream work without replaying the original effect. Originality and generalization require comparison with prior durable-workflow and safe-agent continuation work. Technical limitations include the copied same-location witness under a violated writer assumption, the shared synthetic trust boundary, authored development fixtures, and lack of live provider validation. These results compare recovery components using cached plans and a shared execution path.

## Run the application

From the repository root with Python 3.13.2 and the existing `requirements.lock` environment:

```powershell
.venv/Scripts/python -m backend.product.server --data results/product-local --port 8765
```

Open `http://127.0.0.1:8765`. Enter “Summarize the quarterly report in Sheets, schedule a Calendar event and prepare a draft.” Preview, approve the simulated writes and choose **Pause after first write**. Restart the server with the same data directory, then select **Run or resume**. The Sheet should be verified from persisted read-back and remaining tasks should proceed. Leave hosted flags unset for the offline path. See the [OAuth checklist](docs/GOOGLE_OAUTH_CHECKLIST.md) for the separate future consent and hosted-planning scope.

## Git and integrity

Local regression with Python 3.13.2 and the pinned upstream LIMBO checkout: `python -m pytest -q` reported **372 passed, 1 skipped in 131.59 seconds**. The run had Windows local loopback and hardlink permissions. `python -m pip check`, `node --check frontend/product.js` and the staged whitespace check passed. The HTTP restart test now inspects the simulator witness record, and a focused regression demonstrates that removing it leaves the dependent draft blocked.

- Main at inspection: `5adb83fb1e7f24edf4870c4273e565183b0696ab`. The exact local and GitHub main references agreed.
- PR #19 product freeze head: `3c5c62f90f9b78f9b3c07113425298f059cb7e06`. PR #20 preflight head and consolidation base: `55176819a7d33aeab25c27016229631c53104107`.
- V2 source review head: `718d8b851d5014a30a4c277a049502ea670a13b5`. V3 design and prototype heads: `e831c1a719f9d41db971067ed797e694470c519a`, `689d2b36f03b6f5e057e45a10af319f5ff97c1d3`. PRs #17–#20 were open drafts when queried.
- Review branch: `codex/final-project-consolidation`, based on preflight and proposed against main for review of the entire product candidate. Use `git rev-parse HEAD` for the checked-out review commit.
- Read-only checks verified the legacy held-out manifest at `83059f909a12455b3f9834bbbf910728fdf12bc51f27943c769bd58667f7d74b` and the product package at `287ba1aefa322622b052e90be9024b734297c553e3fd0064f8223e4fff968231`. The signed application provider is additive, outside the pinned evaluator files. Local result directories and private approval records remain local.

## Remaining roadmap

1. **Independent source review.** Review the application wiring, including durable intent, missing-witness behavior and scoped revalidation. Review branch disposition before merging any draft.
2. **Google conformance.** Obtain explicit consent for an isolated test identity and exact targets. Qualify the Sheet's writer boundary, verify protected atomic batch/read-back behavior and run the gated Drive → Sheets → Calendar pilot with no attendees or notifications. Keep uncertain operations blocked when the contract cannot support attribution.
3. **Independent evaluation.** Preserve the earlier frozen packages. Independently review and version an atomic-evidence protocol amendment, then freeze the mechanism, strong controls, budgets, scoring and exclusions before outside case custody and separate run authorization. Report evidence-matched ties, negative controls and missing observations.
4. **Product completion.** Add consent and connection lifecycle, clear evidence qualification and intervention UI, better error and resume states, and accessibility checks. Keep catalog and optional hosted usage bounded.
5. **Paper.** Write the method around the provider-to-dependency boundary. Separate simulated development results, live conformance, and independent replication. Include prior work, absolute counts, efficiency costs, safety denominators, equivalence to trusted atomic IDs and threats to validity.
