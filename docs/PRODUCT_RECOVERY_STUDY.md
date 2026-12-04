# Provider-specific verification and scoped resume

## Research problem and current finding

An API operation can commit even when the runner loses its response. At restart the runner must decide whether the effect can support a dependent action, while retaining unaffected completed work. The proposed contribution is a provider-grounded, reproducible study of which operation evidence is sufficient for continuation under a common authorization and call budget. This development experiment supports a narrow benefit over acknowledgment-only recovery and a provenance benefit over a Calendar identity shortcut. It supplies no evidence of an advantage over the matched evidence-set comparator.

**Hypothesis for independent review.** With matched plans, grants, available reads, writes and budgets, combining attributable provider evidence with field-scoped resume improves independently verified completion over acknowledgment-only and whole-revision controls in cases where an attributable read is available or a revision change falls outside the required fields. It should not increase invalid dependent writes or duplicate effects. Against a strong provider-aware evidence-set alternative, the null of no improvement remains plausible. Test that separately.

## Prior work and operational grounding

- Temporal describes durable execution and the need for application or provider idempotency when retrying activities. The acknowledgment-only control here is an internal reference using durable intent and reads. It is **not a Temporal reproduction**, and lack of idempotency evidence is not a limitation of Temporal itself. [Temporal activity definition](https://docs.temporal.io/activity-definition)
- SagaLLM provides dependency validation, durable context, transaction logging and compensating recovery. It is a credible adjacent architecture. The current read-back-only study has no catalog of approved compensations, so it does not reproduce or compare SagaLLM as a full system. A separate matched compensation study would require actual compensable operations for every participant. [SagaLLM](https://www.vldb.org/pvldb/vol18/p4874-chang.pdf)
- Evidence-Guided Recovery directly overlaps with the proposed mechanism. The strongest implemented reference adapts the idea that multiple compatible histories must remain unresolved when observations fail to distinguish them. It enumerates possible writer identities for our small effect model. This is **an adaptation of a principle**, with no reproduction of the paper's planner, scenarios or completion scores. [Evidence-Guided Recovery preprint](https://arxiv.org/abs/2610.41453)
- Calendar documents client-assigned event IDs, readable events and calendar-specific private extended properties. An application-controlled calendar can store a marker with the write and check it using a fresh read of the specific event. The marker is an application-protocol assumption, not cryptographic authentication, a provider commit receipt or a guarantee against marker copying by another authorized writer. The comparison includes removed and conflicting markers, unavailable reads and same-content replacement without the original marker. [Calendar event creation](https://developers.google.com/workspace/calendar/api/guides/create-events) · [Extended properties](https://developers.google.com/workspace/calendar/api/guides/extended-properties)
- Sheets documents read and update operations for ranges. The simulated experiment gives every policy identical current values after a dropped response and withholds the simulator's hidden operation ID. Matching values can establish a content fact. They cannot establish historical attribution in this model. Gmail draft creation is a negative control because this fixture offers no independently pinned identifier after a lost response. The comparison does not infer failure from a missing object or reproduce Gmail sending. [Sheets values guide](https://developers.google.com/workspace/sheets/api/guides/values) · [Gmail drafts](https://developers.google.com/workspace/gmail/api/guides/drafts)

## Mechanism

For task i, let B_i be the input field projection and verified predecessors, P_i the exact approved output payload, o_i the durable operation ID, and a_i the durable acknowledgment flag. A provider observation is (resource, values, marker). A write is reusable when current B_i supports P_i, its predecessors remain verified, the resource and values equal P_i, and the registered rule binds its effect to o_i. The marker-based rule accepts a matching application marker on the exact resource. A recorded acknowledgment with an independent matching resource read also supports attribution when no contrary marker is visible. A different marker contradicts the finding even if values match. In the evidence-set adaptation, verdict APPLIED requires the compatible writer set to equal {o_i}. Empty or ambiguous sets do not certify a write.

An acknowledgment is evidence from the transport binding, not a postcondition. A charged dispatch without an acknowledgment cannot be replayed in this study. The operation also remains blocked if a read is missing. External edits change the approval payload only if they affect required fields or a verified predecessor. The whole-revision ablation refuses planned writes after any observed source revision change. These are deliberately different invalidation rules under a common scheduler.

```text
on resume:
  charge and read the source
  visit the approved tasks in dependency order
    if a predecessor is unverified or required scope no longer matches approval:
      stop this branch and continue evaluating independent tasks
    if the intent is undispatched:
      require budget for the write and read-back
      persist the intent and charge before effect
      persist the acknowledgment only when the write returns
    charge and read the target
    verify exact payload and operation attribution
    allow dependents only when verification succeeds
```

For V tasks, E dependency edges and F approved field comparisons, a pass runs O(V + E + F) adjudication work, excluding SQLite and adapter I/O. Each due task performs at most one write and one verification read per pass. There is no learned model, probability assumption, or contingency tree in this comparison.

## Development design and results

Sixteen authored development cases crossed five policies. Each starts from its own isolated SQLite provider world. Policies use the same goal template, tool availability, approval rules, call budget, sequential executor and logical fault triggers. Per-run resource IDs differ by namespace. The evaluator inspects simulated provider truth separately from the returned observations and checks exact payload, actual operation identity, current source scope and all required predecessors. Verified completion requires both independent goal truth and runtime certification. Raw truth alone counts neither as verified completion nor as successful recovery. Recovery here is verified completion after a fired fault among the 15 exposed runs per policy. The no-fault workflow is a separate control. Preserved work counts initially verified tasks that remain valid at the final evaluation point and stay certified.

| Policy | Verified / 16 | Recovery / 15 | Preserved / 6 | Interventions / 16 | False certifications | Invalid dependent attempts | Calls total / resume | Mean run ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Provider-specific, scoped | 4 | 3 | 6 | 12 | 0 | 0 | 104 / 43 | 275.9 |
| Acknowledgment only, scoped | 1 | 0 | 6 | 15 | 0 | 0 | 98 / 37 | 259.3 |
| Adapted evidence set, scoped | 4 | 3 | 6 | 12 | 0 | 0 | 104 / 43 | 274.0 |
| Calendar identity shortcut, scoped | 5 | 4 | 6 | 10 | 1 | 1 | 108 / 47 | 288.1 |
| Provider-specific, whole revision | 3 | 2 | 5 | 13 | 0 | 0 | 99 / 38 | 264.6 |

```text
Verified completion, each block = 1 of 16 cases
Provider-specific, scoped  ####
Acknowledgment only        #
Adapted evidence set       ####
Calendar identity shortcut #####  plus one false certification excluded from score
Whole revision             ###
```

No duplicate write attempts occurred in any arm. The Calendar identity shortcut is an intentionally weaker attribution assumption evaluated only in simulation. Its invalid dependent write followed a false certification of a same-content external replacement. It also completed one genuine unmarked event that the proposed conservative rule could not attribute. A production system with a provably exclusive ID namespace could make a different trade-off, which would need independent validation.

| Provider-specific scoped versus | Paired wins / ties / losses | Explanation |
| --- | --- | --- |
| Acknowledgment only | 3 / 13 / 0 | Exact Calendar attribution let the dependent draft proceed on two post-commit timeouts and one unrelated-edit case. |
| Adapted evidence set | 0 / 16 / 0 | Both require a unique attributable outcome in this evidence model. Their dispatch costs also tied. |
| Calendar identity shortcut | 0 / 15 / 1 | A genuine unmarked event was recoverable by identity alone. The shortcut additionally made one false certification that receives no success credit. |
| Whole revision | 1 / 15 / 0 | An unrelated source edit did not invalidate the approved fields or the Calendar effect under scoped resume. |

Before-commit timeouts, missing or wrong event evidence, Sheets or draft ambiguities, a relevant source edit, a changed output and tight budgets remained incomplete under the proposed policy. This roster deliberately stresses unrecoverable cases. Its completion rates are descriptive and cannot estimate real-world reliability. Timings include both execution boundaries, SQLite and simulator work and do not isolate planner overhead. Peak process memory was not measured. The simulator uses one source report and three catalogs, so this is a development mechanism test with limited workflow diversity.

## Reproduction and next review gate

Run `python -m experiments.product_recovery_development <fresh-output.json>` with existing pins. The [complete raw export](PRODUCT_RECOVERY_RAW.json) contains all 80 runs, exact remaining-state outcomes, fault flags and durable decisions. Timings and run IDs vary. The previous frozen cohort and raw records are separate.

Recommend retaining scoped verification as the product default. On this evidence there is no case for a more complicated selector or for a claim of general algorithm superiority. The paper's defensible direction is to characterize which actual operation evidence makes recovery possible and quantify the resulting safety, completion and intervention trade-offs against matched alternatives. The strongest claim today is conditional and simulation-only.

Before an independent run, obtain reviewer feedback on the operation contracts, provider account scope, acknowledgment semantics, and endpoint. Request externally authored unseen workflows with distinct families, benign and adversarial provider changes, unchanged budgets across arms and an isolation review. Freeze code, method versions, simulator semantics, scoring and exclusions before anyone on the implementation side reads those cases. A planned primary estimand is paired verified-completion difference against the evidence-set adaptation, with any safety mismatch reported separately. No independent custody, final freeze or execution authorization is implied by this draft.

For a viva, the simple explanation is that a lost reply leaves the agent uncertain whether the action happened. The agent checks the actual output and looks for evidence linking it to the original action. It continues only where the evidence supports it. If a document changes, it rechecks the part each task depends on so unrelated completed work can survive.
