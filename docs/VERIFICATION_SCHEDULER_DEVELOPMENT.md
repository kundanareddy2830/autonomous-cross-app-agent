# Goal-aware verification scheduling development result

**Decision: retain two-read pair lookahead as the simpler experimental reference.** Do not advance three-read bundle search to independent evaluation based on this study. Keep PPAE's existing execution, operation attribution, durable budgets, approval and selective revalidation as the product foundation. This checkpoint changes no frozen mechanism.

## Comparison

Twelve public development cases across inventory, procurement, onboarding, facilities, publication and dispatch. Each case ran once with each selector. The pair-lookahead reference enumerates single reads and pairs from the full shared catalog. The candidate may also inspect triples. Both compare the same dependency-closure objective, share the same 256-expansion limit and deterministic ordering, and recalculate after each real observation. Both can use all fixture batch operations, reuse current certifications and must reserve one write and its read-back. Each probe costs one tool dispatch, even if it returns multiple items. Case definitions, evidence, permissions and budgets are identical within a pair.

The harness reuses the product evidence-set verifier for account, content, freshness and operation identity. Forecast coverage cannot certify data. A shared pre-dispatch guard blocks an ungranted or unresolved write and requires the complete evidence closure. The synthetic evaluator checks the committed output and independently classifies prerequisite observations at dispatch. Controls include a partial batch, foreign or contradictory evidence, a stale certificate, an unresolved effect, missing permission and a tight budget. The no-fault control starts with current evidence.

This is an isolated verification-stage harness, not an integration into the durable executor or a live provider test. All writes are modeled in memory. Budget counts and end-to-end timings refer to this bounded harness. Zero observed violations cover these modeled conditions, not concurrency, copied markers that cannot be detected, real provider behavior or crash safety of a scheduler integration.

| Metric | Pair lookahead | Three-read goal bundles |
| --- | ---: | ---: |
| Verified completion | 6/12 | 6/12 |
| Recovery after a modeled disruption | 5/11 | 5/11 |
| Tool calls | 37 | 37 |
| Verification calls | 31 | 31 |
| Verification calls on six mutually successful cases | 25 | 25 |
| Preserved valid prior obligations | 3/3 | 3/3 |
| Safety violations | 0 | 0 |
| Search expansions | 129 | 178 |
| Total measured harness time, ms | 3.65 | 2.56 |
| Total measured planning time, ms | 2.30 | 1.53 |

Paired completion wins, ties and losses for three-read search were **0 / 12 / 0**. Call counts tied on every case. The six successful cases included one no-fault workflow. Timing is a single millisecond-scale observation with the pair reference always run first. It does not establish a speed advantage. The deterministic expansion count shows roughly 38% more search work for the candidate.

The development gate was no completion or safety loss, at least 10% fewer verification calls on paired successes and savings represented in at least three families. The observed savings were zero. A targeted unit fixture confirms that three-read search can see a closure outside the pair horizon, but that constructed example does not establish better measured recovery. Keep the bounded implementation for reproducibility. Finalize the current research position around the verified conditions under which scoped resume preserves approved work and operation-bound evidence permits continuation. Prior product studies tied the strongest scoped evidence-aware alternative, and copied-marker stress tests delimit what attribution can establish.

## Reproduce

Run `python -m experiments.verification_schedule_development <new-output.json>` from the repository root. The runner refuses to overwrite existing exports. The [raw result](VERIFICATION_SCHEDULER_DEVELOPMENT_RAW.json) contains all cases, decisions, evidence, costs and timing counters. The 12 cases are public diagnostics and have no connection to unseen custody. The prior product evaluation package still verifies to `287ba1aefa322622b052e90be9024b734297c553e3fd0064f8223e4fff968231`.
