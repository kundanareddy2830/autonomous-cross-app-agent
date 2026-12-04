# Matched comparison with published recovery approaches

## Answer to the three review questions

1. **Published approaches tested:** Jiapeng Li's LIMBO Guard (2026 preprint) and the verify–wait control described by Zhu, Chen, Wang and Wang in Evidence-Guided Recovery (2026 preprint). The LIMBO arm executes the actual upstream OutcomeGuard class at revision `2db09fba22a0572a70639162a808906409f612a8` through an adapter. The Zhu arm adapts the documented informative-query-first priority. Its full research artifact is not public per §8.4, so this is an adaptation in our narrow provider profile. No complete upstream model-agent benchmark was reproduced. [LIMBO paper](https://arxiv.org/html/2609.29095v1) · [Pinned LIMBO source](https://github.com/jaxblack/limbo-bench/blob/2db09fba22a0572a70639162a808906409f612a8/limbo/policies.py) · [Zhu et al. §4.3 and §8.4](https://arxiv.org/html/2610.41453v1)
2. **Limitation addressed:** if a write loses its acknowledgment, ordinary content read-back cannot identify the responsible operation. The atomic witness removes that information gap under qualified scope, freshness and writer-control assumptions. Both papers already identify operation observability as a boundary. The proposed provider mechanism gives their recovery rules the same additional evidence as PPAE.
3. **Experimental evidence:** the atomic witness helped against the prior no-witness condition, and **PPAE did not beat either published recovery arm after matching the provider capability**. Both published approaches recovered every case PPAE recovered and did so with the same number of calls. The observed improvement belongs to supplying operation-bound evidence. The experiment does not attribute it to a more capable PPAE policy.

## Matched execution

All arms used the same 13 public development assignments, including 11 actual focal fault exposures. Each runs its own SQLite provider world and durable executor ledger. The same cached workflow, provider operations, atomic witness, consent and read scope, approved payloads, charged call budget, safety gate, scheduled fault and final truth scorer apply to each arm. The fixtures use three workflow tasks with varied use cases and Calendar or draft continuations. This is a bounded cross-application execution test. No language model was called in any arm. It does not measure end-to-end planning, model quality or published native scores. Run order rotates within the pairs.

The bridge submits the original request to the upstream LIMBO guard and registers a timeout as ambiguous using its public execution entry point. During recovery it presents the same intent, charges through the common executor, and maps only a qualified witness to a positive verification result. A missing observation is unverifiable. This provider profile supplies neither an authorized server idempotency key nor a known in-flight settlement bound, so there is no safe retry or useful clock-wait action to request in any arm. LIMBO's keyed retry, reconciliation of late commits and partial-batch behavior remain upstream capabilities and are outside this comparison. The upstream guard is unmodified. The guard object itself stays in the experiment process when the shared executor is reconstructed. This does not test durable restart of the original LIMBO harness.

Zhu's adaptation prioritizes the informative query for a ready unresolved root before independent continuation. The same verifier, evidence and operation gates still apply. All focal writes in this fixture are dependency roots. The study does not reproduce Zhu’s planner, supported stochastic future model, finite pending-tail logic, compensation, or native implementation. No upstream system scores are treated as comparable to these counts.

## Results

| Metric | PPAE with atomic witness | Official LIMBO Guard component | Zhu verify–wait adaptation |
| --- | ---: | ---: | ---: |
| Verified workflow completion | 5/13 | 5/13 | 5/13 |
| Recovery after an actually fired fault | 4/11 | 4/11 | 4/11 |
| Independent work preserved | 12/13 | 12/13 | 12/13 |
| Duplicate dispatches | 0 | 0 | 0 |
| Invalid dependent effects | 0 | 0 | 0 |
| Total charged calls | 113 | 113 | 113 |
| Verification calls | 83 | 83 | 83 |
| Total observed time, seconds | 5.44 | 5.46 | 5.44 |

Against either published arm, PPAE had 0 completion wins, 13 ties and 0 losses. Calls matched case by case. The timing measurement is a single rotating-order pass with SQLite and adapter overhead included, without a measured statistical or operational speed advantage. All outcomes and call counts reproduced after the initial run. The installed environment also passed five official LIMBO Guard tests with 28 other upstream tests deselected. [Raw runs and Guard decision traces](PUBLISHED_RECOVERY_COMPARISON_RAW.json)

## Claim boundary

The practical finding remains that operation-bound evidence can enable safe dependent continuation after a lost response, while stale, missing, wrong-scope and unqualified evidence must stop the affected branch. The product study’s four additional completions demonstrate a change in the available evidence contract. This comparison shows it works with more than one recovery method. The strongest defensible research claim is a reproducible, provider-grounded capability and safety-boundary result. There is no measured superiority over these matched published methods. No recovery redesign follows from these results.

## Reproduction

Use Python 3.13 with the repository's existing environment. Obtain the clean official LIMBO source at the exact revision listed above. From the project root, run:

```powershell
python -m experiments.published_recovery_comparison --limbo <official-checkout> <new-output.json>
```

The runner refuses to reuse an output path and verifies the upstream revision and checkout status. It performs no live provider calls or hosted inference. Earlier benchmarks and the independently reviewed evaluation package remain separate.
