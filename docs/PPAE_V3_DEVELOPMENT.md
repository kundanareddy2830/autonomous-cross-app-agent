# Module 20 experimental contingency recovery

The v3 prototype completed 7 of 19 development cases. The optimistic comparator completed 8. Both share the same simulator actions, verification, authorization checks, and durable accounting. V3 saved a call on one successful pair and lost a separate completion. These development results do not establish general superiority.

## Implementation

The selector consumes verified facts, canonical unresolved and applied intents, declarations of conditional outcomes, and remaining budgets. The SQLite journal records candidate ranks, modeled branches, truncated search, the selected action, actual provider-call roles, classified outcomes, charges and releases. Adapter observations, scoped CAS repair and reversible retries reuse the experimental v2 simulator contracts. A trusted complete field delta propagates only through relevant dependency edges. An unknown delta is conservative. No full production workflow integration, cross-intent correlations, or provider-independent receipt model is available.

The design defines the mathematical objective and clarifies information incentives, crash accounting and unknown observations. Search visits at most 256 action expansions per decision with default depth 3 and width 4. With depth D, width W and at most three outcomes, the unbounded node count at those limits is O((3W)^D). The implementation stops at the expansion cap. Per state it scans the shared catalog and sorts feasible actions. Depth-first recursion retains the branch scores on the active recursion path. The root decision log grows with the catalog. Reported timings include Python allocation tracing. They are descriptive of this run and do not measure process RSS.

## Matched development comparison

Nineteen paired cases per selector, 95 matched runs. The fixture scorer checks the final simulated draft, approved input content, required calendar commit count and alternative dependency routes independently. All 95 runs retained the initially valid independent scope. Each incomplete run below ended in an abstention or call for intervention. No manual intervention was simulated to completion. The no-fault case succeeded for all selectors.

| Selector | Final success / 19 | Recovery / 18 disrupted | Interventions / 19 | Total calls | Verification calls | Max per-case search, ms | Peak traced search bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | 7 | 6 | 12 | 51 | 36 | 1.28 | 1,720 |
| Greedy | 7 | 6 | 12 | 51 | 35 | 1.28 | 1,664 |
| Optimistic | 8 | 7 | 11 | 48 | 34 | 10.74 | 8,888 |
| One-step | 2 | 1 | 17 | 6 | 3 | 1.65 | 4,200 |
| V3 | 7 | 6 | 12 | 46 | 33 | 24.57 | 11,424 |

The raw records include each action's projections and actual branch outcome. There were zero observed unsafe or duplicate effects in this fixture suite. The irreversible constraint blocked replay even after a no-effect finding. Missing, contradictory, stale and unmodeled receipts retained unresolved hypotheses. The restart fixture consumed the prior verification debit and did not replay the interrupted probe.

| V3 compared with | Completion wins / ties / losses | Both succeed | Calls on mutually successful cases, V3 / reference |
| --- | --- | ---: | --- |
| Fixed | 1 / 17 / 1 | 6 | 27 / 28 |
| Greedy | 1 / 17 / 1 | 6 | 27 / 28 |
| Optimistic | 0 / 18 / 1 | 7 | 34 / 35 |
| One-step | 5 / 14 / 0 | 2 | 4 / 4 |

## Cases

| Development fixture | Outcome and observed mechanism |
| --- | --- |
| Field repair, deleted projection | Fixed, greedy, optimistic and v3 repaired then produced the draft. One-step stopped before a multistep continuation. |
| Ambiguous committed, confirmed unapplied | The same four completed using scoped reconciliation and, only for the second case, confirmed reversible retry. One-step stopped. |
| Competing fan-in | V3 and optimistic selected the feasible route. Fixed and greedy consumed the budget on a longer route. One-step stopped. |
| Forecast conflict | All finished. V3 and one-step avoided a failed shortcut, taking two instead of three calls. |
| Conservative loss | Fixed, greedy and optimistic completed via the shortcut. V3 and one-step chose the lower-risk route, which failed without effect and left insufficient reserve to dispatch the alternative. |
| No fault | All produced and verified the draft. |
| Missing, contradictory, stale or unmodeled receipt | No selector could certify the required effect. |
| Irreversible unapplied | No selector replayed the action. |
| Legitimate edit, denied repair | A CAS repair precondition or explicit grant prohibited the mutation. |
| Insufficient budget, verification budget | The route or minimum probe envelope did not fit. |
| Observation detour | A prospective shortcut read returned UNKNOWN and consumed budget. No selector could complete the remaining verification. |
| Restart after charge | A persisted attempted probe was charged on restart. The unresolved effect remained blocked. |

Separate v3 capability ablations each ran the same 19 fixtures. Removing repair reduced completions from 7 to 4, removing field repair, deleted projection and competing fan-in successes. Removing reconciliation reduced completions from 7 to 5, removing the two successful effect-recovery cases. All other safety gates remained enabled.

## Reproduction and limits

Run `python -m experiments.ppae_v3_development <output.json>` with the existing dependencies. The archived raw JSON contains all 133 runs. Its performance counters vary by host. These fixtures were designed during development and share a small simulator substrate. They support mechanism checks and failure diagnosis, without population uncertainty estimates. The one-step reference uses the same stop comparison and cannot assign information value to a chain past its horizon. Single-owner restart was tested. Concurrent runtime ownership and provider-specific side-effect guarantees remain outside this prototype. Cassandra, belief-state planning and evidence-guided recovery already establish overlapping mechanisms. The current work is a simulator implementation and matched comparison within a particular set of contracts and budgets.
