# Module 20 independent review follow-up

**Recommendation: redesign the contingency selector before further evaluation.** Retain the shared evidence binding, budget accounting and hard execution gates. The corrected v3 selector completed 7/19 cases versus 8/19 for the capability-matched optimistic selector. V3 had one call-saving result on a mutually successful workflow and no completion wins over that comparator. The evidence supports retaining the infrastructure and treating the selector as a development reference.

## Outcome audit

F is fixed order, G is greedy, O is optimistic, S is one-step, and V is contingency-aware v3. Each row accounts for all five selectors. An incomplete run terminated without automatic human action. The runner, case roster, permissions, effect semantics and call envelopes were held fixed across selectors. Initial observations and independent scoring are shared. Call totals are recovery-run charges from the journal.

| Fixture | Success or stop reason |
| --- | --- |
| Ambiguous committed | F/G/O/V resolved the matching receipt and target read, then verified the draft (4 calls). S abstained at the one-step horizon because it could not project the dependent draft. |
| Confirmed unapplied | F/G/O/V verified no effect, retried the reversible intent and verified the draft (9). S abstained because the probe alone could not reach the goal. |
| Field repair | F/G/O/V repaired the approved field and verified the draft (5). S abstained at the one-step horizon. |
| Deleted projection | F/G/O/V used the explicit reconstruction grant and verified the draft (5). S abstained at the one-step horizon. |
| Competing fan-in | O/V repaired, selected the shorter review branch and finished (7). F spent all 7 on repair and the auxiliary/handoff branch. G spent 6 on auxiliary, handoff and review, leaving insufficient reserve for repair. S saw no complete one-step path. |
| Conservative loss | F/G/O verified the ambiguous-contract shortcut (2). S/V chose the branch with no modeled new open effect. Its atomic refusal cost one call and exhausted the second action's two-call reserve. |
| Forecast conflict | F/G/O tried the shortcut and received an atomic refusal, then completed via the ordinary route (3). S/V completed directly (2). |
| Contradictory receipt | F/G/O/V spent 2 on a receipt/read-back mismatch. The guard stayed open and no additional probe was registered. S abstained at its horizon. |
| Missing receipt | F/G/O/V spent 2 and could not infer no effect from absence. S abstained at its horizon. |
| Stale receipt | F/G/O/V charged the delivered lookup (1) and stopped without consuming a read-back call on stale evidence. S abstained at its horizon. |
| Unmodeled receipt | F/G/O/V charged the delivered lookup (1) and preserved the guard because the response was outside the registered evidence model. S abstained at its horizon. |
| Irreversible unapplied | F/G/O/V spent 2 proving no effect. The irreversible replay gate still barred dispatch. S abstained at its horizon. |
| Legitimate edit | F/G/O/V charged a precondition read (1). The repair grant did not cover the external edit. S abstained at its horizon. |
| Denied repair | All five stopped without dispatch. Authorization rejected the only repair. |
| Insufficient budget | F repaired and spent 3. G filled its 4-call budget with partial route work. O/S/V found no projected complete route and stopped without dispatch. |
| Verification budget | All five stopped with one remaining call because the receipt probe required two. |
| Observation detour | All five chose the cheap observation. Its UNKNOWN cost one call and left less than the two-call direct route reserve. The forecast credited conditional completion with no feasible fallback on the unknown branch. |
| Restart after charge | F/G/O/V charged the interrupted lookup (1). The recovered reservation retained its debit and unresolved intent. There was no second probe in the catalog. S never began the probe. |
| No fault | All five produced and verified the draft (2). |

The completion deficit relative to O is entirely the conservative-loss case. The v3 rank penalizes the shortcut's modeled new unresolved effect before it credits a possible completion. Actual simulator behavior was favorable to the shortcut in that case and unfavorable in forecast conflict. V3's loss is a ranking and reserve trade-off under this model. The receipt, grant, irreversible and missing-probe failure categories mostly reflect shared capability or budget restrictions. The observation-detour tie exposes a shared forecast weakness. In particular, a possible-completion tie-break can favor sensing even when its inconclusive branch exhausts the feasible fallback reserve. One-step stops earlier because of its horizon, so its lower dispatch totals do not indicate better efficiency.

## Verification and restart correction

The checked-in original raw observations are preserved. The new journal binds every selectable action to an exact trusted catalog entry and fingerprints the registered bindings on reopen. Its attestation records identify the action, source, target, charged call position, exact fact/field claims, artifact revision or operation identity. The simulator validators still check the CAS postcondition or compare the operation-bound receipt with an independent read-back. A bare outcome and charged read are insufficient. Missing claims, incorrect scope, mismatched identity, contradictory assessments, incomplete final reads and restart all settle conservatively. The journal refuses mutation if prechecks consumed the declared post-mutation verification reserve. A mutation must have a post-mutation finding to certify success. A catalog-specific atomic refusal can record no effect without a redundant read-back. Evidence and decision logs are durable within the SQLite journal.

Correlated groups now conservatively block another write while any linked intent remains unresolved. A conclusive finding for one operation does not settle its siblings. This represents correlated *safety constraints*. It does not encode arbitrary joint hypotheses, provider-specific consistency or a probabilistic model. Initial fact seeds and subsequent invalidation observations still depend on trusted simulator inputs. Adapter verifier callbacks run inside the trusted process and are not an isolation boundary against malicious Python code. The prototype is single-owner and uses a new experimental journal schema.

## Matched rerun

Nineteen cases per selector, with all 95 independent initially verified scopes preserved. The evaluator recorded zero unsafe effects and zero duplicate commits. Intervention counts are counts of incomplete runs that stopped or handed off. Recovery excludes the one no-fault fixture.

| Selector | Goal / 19 | Recovery / 18 | Interventions | Total calls | Verification | Max case search ms | Peak traced search bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | 7 | 6 | 12 | 51 | 36 | 1.34 | 1,744 |
| Greedy | 7 | 6 | 12 | 51 | 35 | 1.44 | 1,832 |
| Optimistic | 8 | 7 | 11 | 48 | 34 | 9.68 | 8,744 |
| One-step | 2 | 1 | 17 | 6 | 3 | 2.41 | 4,008 |
| V3 | 7 | 6 | 12 | 46 | 33 | 25.96 | 11,176 |

| V3 versus | Wins / ties / losses | Both complete | Calls on mutually successful cases, V3 / comparator |
| --- | --- | ---: | --- |
| Fixed | 1 / 17 / 1 | 6 | 27 / 28 |
| Greedy | 1 / 17 / 1 | 6 | 27 / 28 |
| Optimistic | 0 / 18 / 1 | 7 | 34 / 35 |
| One-step | 5 / 14 / 0 | 2 | 4 / 4 |

Separate v3 capability ablations retained 4/19 completions without repair and 5/19 without reconciliation. The two policy opportunities illustrated here depend on fixture-specific outcome and budget differences. Search timings include tracing overhead and are hardware-specific. Memory is peak traced Python allocation, not process RSS. [Rerun output and audit events](PPAE_V3_REVIEW_RAW.json)

## Probability-free redesign options

- **Fallback viability.** After hard safety, evaluate whether informative and inconclusive branches retain enough reserve to reach a verified fallback. This targets the detour failure while allowing observations that leave a viable route. It can still penalize the only safe probe when no fallback is feasible.
- **Satisficing with a preservation floor.** Require safe stopping and minimum retained work on every branch. Among candidates that meet the floor, compare reachable goal completion, verified partial progress and worst required reserve. This can avoid automatically prioritizing a minor unresolved-but-contained effect above every productive possibility. The floor must be set independently of outcomes.
- **Minimax regret over common hypotheses.** Compare each policy's shortfall against the best safe policy admissible in the same hypothesized world. This can expose a poor default or a costly probe. It requires common hypotheses, explicit treatment of unmodeled worlds and a bounded cost model to avoid giving hypothetical comparators an evidence advantage.

These are design alternatives, with no outcome probabilities, new experimental rankings or measured gains implied. Keep the shared optimistic comparator as the current completion reference and preserve the conservative selector as a documented experimental arm. Any redesign should first be compared on development cases in which observation preserves versus consumes the fallback reserve and both safe routes can sometimes fail. The frozen cohort stays exposed and is unsuitable as independent evidence for this redesign.
