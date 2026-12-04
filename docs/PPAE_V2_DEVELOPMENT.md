# PPAE v2 experimental development

## Architecture and safety boundary

P2 is a separate experimental orchestration layer. No frozen module imports it. Existing P1-v1 and B5-v1, evaluator, held-out manifest, and shared state and execution code stay intact. The two development surfaces answer different questions.

| Surface | Recovery surface | Comparison |
| --- | --- | --- |
| Existing 20-case development suite | Existing candidate generation, trusted verifier, durable store and executor | Frozen P1/B5 references, instrumented fixed order, greedy immediate cost, and a downstream-coverage preview |
| Ten new development fixtures | Typed contract repair and operation reconciliation plus local goal/dependency actions | Fixed order, greedy, and bounded goal search with identical capabilities. Separate repair and reconciliation ablations use the same goal selector. |

`planner.py` works on public task facts, dependencies, explicit goals, capabilities and remaining budget. The fixture controller receives scoped observation and action functions. Evaluator-only fault declarations and final truth remain in the fixture and are not inputs to selection. As with the existing Python simulator, this is a boundary for trusted in-process code. It is not a sandbox against arbitrary Python introspection.

**Artifact repair.** A grant names the target, trusted damage marker, expected damaged fields, patch and explicit permission to reconstruct a missing projection. The adapter compares the observed revision and the exact authorized damaged values before applying the patch. A second observation checks the full resulting field map, including unchanged fields. Unexpected concurrent edits prevent stale writes. The deletion case reconstructs a synthetic local projection under explicit authority. The prototype can choose an alternate local handoff route when its declared prerequisites hold. It does not implement automatic rebinding of real external artifacts or recreate committed irreversible effects. The damage marker is fixture-issued and is never inferred from a value mismatch alone.

**Effect reconciliation.** A reported timeout does not authorize retry. The receipt must match the approved operation ID, idempotency key and target. Independent target read-back must agree. Absence alone is insufficient. Conflicting or missing evidence remains unknown. A reversible retry rechecks both observations, then requests an atomic adapter write under the original identity and verifies the postcondition. The experimental SQLite provider emulator persists operation receipts across restarts and enforces unique accepted targets, tokens and operations. The case matrix uses an in-memory fixture with the same evidence API so that it can inject missing and contradictory receipts. Neither emulates the guarantees of an actual provider. Automatic irreversible retry is denied even after trusted no-effect evidence.

**Candidate logging.** Every step records rejected and available strategies, prerequisites, remaining budgets, immediate estimates, bounded downstream projections, dependency impact, authorization and safety constraints, selected action, rationale, and observed cost where available. The existing-runtime wrapper records the same documented feasible candidates returned by the existing controller. Its preview uses a lower bound for affected descendants and inferred terminal-task coverage. It does not claim that downstream recovery is already feasible or verified. The original durable choices are still executed through the frozen executor.

## Formulation

Let V be verified facts, G required goal facts, A the declared actions, and (C,D) the remaining tool-call and decision budgets. Each action a has prerequisites R(a), conditional postconditions Q(a), a positive estimated call cost c(a), an authority and safety predicate S(a), and an optional mutually exclusive group. For a simulated sequence, each chosen action must have R(a) contained in the projected facts. Search rejects disabled capabilities and impossible authorization, and keeps total estimated calls at most C and path length at most D. Facts are monotone in this small prototype. Existing verified facts are retained. The real controller does not add conditional postconditions until adapter verification succeeds.

The bounded search minimizes the tuple `(-|V' ∩ G|, -|V' ∩ Anc(G)|, calls, decisions, action IDs)`. Here V' is a projected fact set and Anc(G) is the fixed-point backward reachability set over declared action prerequisites. The second term gives partial credit for verified prerequisites when the full goal cannot be reached in the bound. Priority is descriptive and should not be interpreted as an expected probability of success. The fixed and greedy baselines use exactly the same candidates, filters and action constraints. Fixed takes the first feasible action in the declared order. Greedy minimizes the immediate estimate.

```text
observe verified prerequisites and available budget
enumerate candidate actions and record rejection reasons
for each feasible first action:
    extend its conditional path within depth and width limits
    keep best projections by goal coverage and costs
select by fixed order, immediate cost, or best bounded projection
execute only the first authorized action under adapter checks
verify the actual outcome before adding facts
reassess; stop if the goal is verified or no safe progress remains
```

Search uses a depth of 4 and beam width of 16. Let F be the number of feasible first actions, A the action count, b the width, d the bounded depth, and k the maximum fact-set size. Expansion and sorting cost is bounded by approximately `O(F d b A (k + log(b A)))` plus backward reachability. A layer retains at most `b A` generated states before pruning, with approximately `O(b A (k + d))` space plus the selected projections and logs. Hard dispatch and decision caps limit the real loop. Prototype comparisons and the existing suite run sequentially, without local model inference, training or provider calls.

## Limitations and next evaluation

The prototype projects action effects optimistically and cannot model all observation-contingent branches. For example, receipt lookup may reveal a reversible retry opportunity instead of an already-applied effect. Runtime replanning handles that observation, but the forecast does not assign probabilities to outcomes. The action model cannot yet represent arbitrary artifact supersession, concurrent workflows, or a restartable multi-step artifact transaction. Live provider receipts, independent trust roots and actual idempotency guarantees require separate implementations and safety review.

The existing suite adapter grants all selectors the same original capabilities. The prototype matrix measures capability ablations separately. The new fan-in fixture is an engineered development stress case, so any observed gain is a mechanism check. Bounded search may choose poorly outside its horizon or when future observations invalidate previous facts. A future study should preregister resource limits and comparison rules, include capability-matched ablations, and use new independently prepared cases. The previous 40-case cohort is exposed and is not a fresh evaluation set for P2. No novelty, superiority, or provider reliability claim follows from these results.

## Reproduction

Run the development-only entry point from the pinned environment. Choose an unused output directory.

```powershell
python -m experiments.ppae_v2_development --seed 0 --output-directory results/module-18-development
```

The runner emits per-case JSON/CSV, candidate traces and a summary. It accepts no held-out selection or manifest parameter.

## Seed-0 development results

The sequential development benchmark finished in 77.061 seconds on Windows with Python 3.13.2. It ran 100 existing-suite executions and 60 prototype executions, one at a time. Each legacy run used a temporary SQLite workspace. Peak memory and CPU usage were not sampled. Observed time and tool-call counts are development measurements.

| Existing development variant | Goals / 20 | Tool calls | Intervention decisions |
| --- | ---: | ---: | ---: |
| B5-v1 | 13 | 233 | 11 |
| P1-v1 | 13 | 231 | 11 |
| Instrumented fixed | 13 | 233 | 11 |
| Instrumented greedy | 13 | 231 | 11 |
| Instrumented goal preview | 13 | 231 | 11 |

All 80 comparisons against the P1 reference met the existing fault and probe comparability checks. No existing-suite variant recorded unsafe attempts or duplicate effects. The goal preview did not improve completion or calls relative to the capability-matched greedy selector on these cases.

| Prototype comparison | Goals / 10 | Tool calls | Interventions |
| --- | ---: | ---: | ---: |
| Fixed, both capabilities | 4 | 41 | 6 |
| Greedy, both capabilities | 4 | 41 | 6 |
| Goal-aware, both capabilities | 5 | 41 | 5 |
| Goal-aware, repair disabled | 2 | 27 | 8 |
| Goal-aware, reconciliation disabled | 3 | 22 | 7 |
| Goal-aware, both disabled | 0 | 8 | 10 |

All three capability-matched selectors repaired scoped damage, reconstructed the explicitly authorized missing projection, recognized the already-applied effect, and recovered the confirmed unapplied reversible effect. All three stopped without modifying the legitimate-edit fixture, without retrying on missing or contradictory evidence, and without repeating an irreversible send. All also failed under the insufficient budget. The goal-aware selector was the only one to complete the engineered competing fan-in case. It repaired the report, selected the shorter review route, and verified the draft within seven calls. Fixed and greedy chose the alternate route and exhausted the same budget. No prototype produced a duplicate effect. The reduced call totals in disabled variants largely reflect blocked work.

The focused integration and static manifest suite passed 44 tests. The full suite passed 329 tests with one existing Windows symlink skip in 67.60 seconds. The final adapter wiring reproduced all 60 prototype traces byte-for-value after JSON normalization. Development exports occupied approximately 1.70 MB. Read-only verification confirmed the unchanged manifest and the hashes of 32 original interrupted-cohort files and 40 replacement captures.

## Independent review follow-up

The planner treats a primary postcondition as a conditional forecast. It records alternative outcomes such as an unapplied or inconclusive receipt. Each trace separates already verified goals, goals predicted if the selected path works, the assumptions behind that forecast, and goals newly verified after action. A failed action keeps its actual call cost and contributes no unverified goals. The caller recalculates after every observation. The search does not assign probabilities or guarantee success, and it does not branch over all alternative outcomes.

* **Goal ancestry** lists the candidate's possible output facts that appear in the backward closure of the unresolved goal.
* **Reachable dependents** lists downstream actions reachable by a structural closure under public prerequisites and current static guards. The closure can include incompatible alternatives and does not prove a feasible plan within budget.
* **Estimated downstream calls** counts the extra estimated calls on the selected bounded projection for that candidate. A missing estimate indicates that the candidate was unavailable as the first action.
* **Verified contribution** is the intersection of the observed new facts with required goals. The legacy wrapper reports reusable tasks and a separately labeled *conditional terminal coverage* estimate, since it lacks a public structured goal and does not execute projected descendants.

Search deduplication retains the projected facts, attempted action set, and exclusive groups. Beam pruning can discard a viable route. After a real dispatch, its exclusive group stays consumed across replanning, including when its primary postcondition fails. Runtime adapters check the actual budget before charging a call, while search checks projected calls and decision slots. The study checks matching public input fingerprints per scenario. The three selectors start from the same public observations, action contracts, authorization and budgets, and share the same observation and call-accounting rules. Later observations can differ when they choose different actions.

### Broader development comparisons

The new graph matrix contains 12 synthetic cases spanning fan-in, independent and multiple goals, authorized alternatives, misleading forecasts, exclusive routes, tight decision caps, and horizons or widths that hide feasible continuations. It uses abstract observed action outcomes rather than real adapter effects. Repair and reconciliation ablations are reported separately on the ten capability fixtures. The previous 20-case results above remain a separate historical development run.

| Graph selector | Goals / 12 | Calls | Interventions |
| --- | ---: | ---: | ---: |
| Fixed order | 9 | 35 | 3 |
| Greedy | 8 | 34 | 4 |
| Goal-aware, depth 4 and width 16 | 9 | 35 | 3 |

| Graph comparison, left versus right | Wins / ties / losses | Mutual successes | Calls on mutual successes, left / right |
| --- | ---: | ---: | ---: |
| Fixed versus greedy | 2 / 9 / 1 | 7 | 21 / 21 |
| Goal-aware versus fixed | 3 / 6 / 3 | 7 | 21 / 21 |
| Goal-aware versus greedy | 2 / 9 / 1 | 8 | 23 / 23 |

There were no trade-offs under the declared componentwise rule and no unsafe dispatches or duplicate effects in the graph matrix. Equal goal completion hides different wins and losses. Goal-aware avoids expensive and exclusive dead ends in some cases. In the misleading-write case, fixed order takes the viable fallback while both ranking policies spend the budget on an unverified optimistic option. On the six-link case a shallow forecast cannot see the full route, and a narrow beam can miss it even with a longer horizon.

On the ten separate capability fixtures, the earlier 4/4/5 completion counts and 41-call totals reproduced. Goal-aware beat each comparator on the same one fan-in case and tied on the other nine. Each pair of selectors shared four successes and used 23 calls each on those shared successes. The capability ablations again reached 2 of 10 without repair, 3 of 10 without reconciliation, and 0 of 10 without both. These results separate the observed capability contribution from the selector differences. The gains remain fixture-specific.

### Depth and width sensitivity

The following grid holds the 12 graph fixtures and dispatch caps fixed. Each cell is goals completed / expanded successor states. Default depth 4 and width 16 were retained.

| Depth | Width 1 | Width 4 | Width 16 |
| ---: | ---: | ---: | ---: |
| 1 | 8 / 0 | 8 / 0 | 8 / 0 |
| 2 | 9 / 36 | 9 / 36 | 9 / 36 |
| 4 | 9 / 50 | 9 / 64 | 9 / 64 |
| 6 | 9 / 55 | 10 / 99 | 10 / 99 |

On this laptop a grid cell took approximately 99–106 ms and peaked at 222–290 kB of Python-traced allocations, including result traces. These are single-run wall times under allocation tracing and do not measure process RSS or isolate search allocations. Expanded-state counts better describe the search work. Increasing width at depth 4 raised the count without improving completion. Depth 6 with width at least 4 recovered the engineered six-link case. These measurements do not support choosing a new default from this development set.

To reproduce the graph, paired, capability and sensitivity exports, use a fresh destination.

```powershell
python -m experiments.ppae_v2_search_study --output-directory results/module-18-review-followup-final
```

The exposed 40-case frozen cohort did not run. The prototype still lacks calibrated outcome probabilities, explicit contingent search, durable exclusivity state across a restart, and real provider evidence. The graph fixtures are error probes, not independent evidence of superiority.
