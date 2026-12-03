# Independent research audit v1.0

## Scope and result

Audited evaluator, runtime boundary, paired runner, baseline controllers, ablations and development case declarations from Modules 10–12. The audit adds a separate evaluator-truth export and verifier. No held-out workflow ran. The archived Module 12 outputs were left untouched.

The fresh seed-0 replay reproduced all 140 results across 20 configurations. Every scheduled fault fired at its declared logical boundary. Of 140 proposed pair comparisons, 120 were eligible and 20 were unavailable B1 comparisons. All archived per-run metric records match the replay. Independent goal rescoring reproduced B2 8/20, B3 11/20, B4 8/20 and B5, P1 and both P1 ablations 13/20 each. P1 and B5 tied in all 20 eligible pairs. Each recovered in 5/12 eligible disruptions and retained 38/43 eligible tasks. P1 saved two calls in one failed run. B5 used 233 total and 48 recovery calls. P1 used 231 and 46. Each recorded intervention in 11 runs. Neither recorded an unsafe or duplicate effect.

## Audit findings

| Area | Verification | Residual limitation |
| --- | --- | --- |
| Fault selectors and configuration | Recomputed manifests and matched each applicable selector occurrence to the durable dispatch ledger or named checkpoint. Every scheduled pilot fault reached its target. | Generic dynamic selectors may remain unfired. Future runs must report planned-but-unfired faults and matching exposure separately. |
| Goals and tasks | Recomputed fixed criteria against frozen evaluator-side final snapshots and compared the indexed unmet goal list. Checked the archived manifest for equality. | A criterion certifies only its annotated presence and values. Task criteria can be deliberately partial. Goal truth and verified agent completion are separate. |
| Evaluator isolation | The optional audit sink receives snapshots after controller callbacks complete. Driver context holds runtime observations and metadata, with no audit sink or snapshot API. | Trusted in-process Python modules share the environment. This boundary does not contain malicious arbitrary code. |
| Observation fairness and budget | Rechecked applied fault operations, standardized read counts and delivery summaries across paired runs. Recomputed disjoint durable call buckets and verified every budget. | A common read opportunity and delivery count can yield different artifact values because policy actions change state. Cost estimates are distinct from actual calls. |
| Recovery and preservation | Recomputed pre-recovery eligibility from independent truth. Recomputed eligibility before the first applied fault and compared final criteria and repeated primary actions. | A projected criterion may omit stale inputs. Results measure criteria-preserving work and refrain from claiming semantic equivalence beyond those annotations. |
| Effect accounting | Independently counted adapter invocations against allowlists and additional committed effects at canonical targets. Excluded evaluator mutations. | Attempts stopped before dispatch do not enter unsafe-action rates. Provider-equivalent effects using distinct canonical targets are outside this duplicate measure. |
| Policy parity and ablations | Audited shared runtime, authorization, budget and verifier wiring. Checked the no-fields and no-adaptive variants retain the common feasibility gates. | Matching capabilities do not imply identical candidate generation or decision traces. B5 priority and P1 ordering differ by design. |
| Exports | Recomputed run configuration digest, rescored goal and task criteria, checked raw CSV against JSON, recomputed paired eligibility and outcomes, compared every replay metric with the archive. | The raw archive assumes the checked-in simulator and catalog revision. Model tokens, live-provider behavior and probabilistic calibration are unavailable. |

### Methodological correction

Previously any durable response could qualify a task for retained progress if the target was already present. This could count a failed action or an unresolved dispatch as prior progress. Eligibility now requires a reported successful task action without contradictory effect verification, or a trusted applied finding. Independent pre-disruption truth and final criterion checks still apply, and additional read-back alone still preserves progress. Parameterized regressions cover failure, UNKNOWN with and without reconciliation, and NOT_APPLIED. **Effect on the published pilot: zero changes across all 140 per-run metric records.** The independent audit export adds instrumentation without changing agent-visible inputs.

## Policy definitions and capability matrix

| Version | Selector | Scope and safety |
| --- | --- | --- |
| B1 unavailable | No reproducible live/cached LLM baseline | No score assigned |
| B2-v1 | One deterministic scheduler pass | Common graph, verifier, authorizations and call cap |
| B3-v1 | One bounded proven no-effect retry per task | Same cached plan and hard constraints |
| B4-v1 | Checkpoint restoration and full scheduler revisit | Original world and ledger persist. Committed effects are not replayed. |
| B5-v1 | First safe recovery in fixed topological task order | Field-aware validity, shared predicates, probes, selective repair/re-execution, canonical effects and durable budget |
| P1-v1 | Lexicographic order over feasible recovery candidates | Same scoped validity, probes, dispatch permissions, transitions and durable caps |
| P1-v1 no-adaptive | First feasible candidate in P1 discovery order | P1 candidate and feasibility logic remain enabled |
| P1-v1 no-fields | P1 selector with historical whole revision required for input reuse | Values, predicates, dispatch checks and postconditions remain enabled |
| P1-v1 no-uncertainty unavailable | No isolated safe uncertainty toggle | Unresolved-effect and trusted-verification gates remain enabled |

### Budget-aware policy investigation

P1 first prioritizes the estimated verified work discarded, then estimated added calls, then estimated unresolved conditions. Currently every feasible candidate discards zero verified work and assigns the same unresolved-condition estimate within each iteration. Tool-call estimates and deterministic tie-breaking therefore decide the feasible action order. This is an immediate-step estimate and does not estimate final goal completion or search recovery sequences. B5 walks the same visible dependency structure in fixed order and applies a single supported action when feasible. Both enforce the same durable execution cap even if a candidate estimate is too low.

The paired replay provides two useful stress cases. In `capacity-one-recovery`, B5 repairs the four-call summary and P1 repairs the two-call meeting under one recovery slot. Both goal artifacts are independently required, so neither ordering can complete the goal. In `capacity-tight-calls`, the two-call meeting is feasible but the four-call projection is outside the residual budget. Ranking projected goal coverage cannot make the infeasible projection dispatchable. The full-budget independent-log case allows both safe repairs and the pilot shows no paired P1–B5 gain in successful-run efficiency. These examples differentiate actions and expose a possible weakness without establishing that a coverage term would improve outcomes.

A future offline hypothesis is to prioritize required, downstream, currently blocked tasks reachable within residual budget. That needs application-owned weights or goal-to-task annotations available equally to controllers, a guarded cost-to-go estimate and evaluation on additional development scenarios with feasible alternative paths. Deriving such priorities from hidden evaluator criteria would contaminate the experiment. **No P2 was implemented.** A viable proposal needs separate versioning and an ablation of its coverage term.

## Reproduction

From the repository root in the pinned environment:

```powershell
python -m experiments.development_pilot --seed 0 --output-directory results/module-13/audited-replay --audit-truth
python -m experiments.research_audit results/module-13/audited-replay --archived results/module-12
```

The replay export includes manifest, paired and raw JSON/CSV, aggregate results, and evaluator-only JSONL. The archive argument is optional when reproducing on a machine without the original results. Never make evaluator truth available to controller input, including on future retries. The [frozen analysis protocol](HELD_OUT_PROTOCOL.md) defines the hold point and threats to any later held-out inference.
