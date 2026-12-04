# Primary comparison on 13 development workflows

PPAE with atomic operation-bound evidence completed **5/13** workflows. The official LIMBO Guard and the Zhu et al. verify–wait adaptation each completed **1/13** with the original provider evidence. This is a gain of **30.8 percentage points**, or **400% relative improvement** over each control's 1/13 rate. The two evidence-enhanced controls each completed **5/13**.

| Measure | PPAE + atomic evidence | Official LIMBO Guard | Zhu verify–wait adaptation | LIMBO + atomic evidence | Zhu + atomic evidence |
| --- | ---: | ---: | ---: | ---: | ---: |
| Verified completion | 5/13 (38.5%) | 1/13 (7.7%) | 1/13 (7.7%) | 5/13 (38.5%) | 5/13 (38.5%) |
| Recovery after a fired fault | 4/11 (36.4%) | 0/11 | 0/11 | 4/11 (36.4%) | 4/11 (36.4%) |
| Verified independent work preserved | 12/13 | 12/13 | 12/13 | 12/13 | 12/13 |
| Invalid dependent effects observed | 0 | 0 | 0 | 0 | 0 |
| Duplicate dispatches observed | 0 | 0 | 0 | 0 | 0 |
| Charged tool calls | 113 | 105 | 105 | 113 | 113 |
| Verification calls | 83 | 79 | 79 | 83 | 83 |

Against either primary control, PPAE had **four completion wins, nine ties and zero losses**. The four wins were `budget-publish`, `reorder-notice`, `onboarding-calendar` and `supplier-follow-up`. Each had a committed Sheet update, lost acknowledgment, qualified evidence and enough budget to execute the dependent action. Relative recovery improvement is undefined from zero. The absolute recovery gain was 36.4 percentage points. Preservation and observed safety outcomes tied. PPAE spent eight more tool calls (+7.6%), including four more verification calls (+5.1%), while completing the four additional workflows. The separate execution batches do not support a comparative latency claim. Both secondary controls tied PPAE on every case's completion.

## Experimental scope

The proposed arm runs PPAE's product execution and recovery stack with cached plans, durable SQLite state, exact approvals and atomic witness read-back. The comparative arms use the same executor, workflows, approvals, budgets, fault schedule and independent scorer. The primary provider profile exposes the ordinary content read-back and acknowledgment evidence. It lacks a provider-supported idempotency key, a usable settlement bound, a partial-batch mode and an independent operation lookup for the focal Sheet write. The two primary controls receive no co-written witness. The secondary controls receive that capability on the same terms as PPAE.

- **LIMBO** runs the unmodified official OutcomeGuard at revision `2db09fba22a0572a70639162a808906409f612a8` with its standard Guard settings. Its keyed retry, wait and partial-batch capabilities remain in the upstream code. The tested Sheet contract does not provide the capabilities needed to exercise those paths. [LIMBO paper](https://arxiv.org/html/2609.29095v1) · [Official Guard](https://github.com/jaxblack/limbo-bench/blob/2db09fba22a0572a70639162a808906409f612a8/limbo/policies.py)
- **Zhu et al.** adapts the documented verify–wait control's informative-query priority for the available recovery actions. This profile offers no bounded wait that can furnish conclusive additional evidence. The authors' full planner, their native workload, and their empirical results are outside this comparison. [Evidence-Guided Recovery, §4.3 and §8.4](https://arxiv.org/html/2610.41453v1)

The 13 cases are authored development workflows. This measures recovery components in a common executor against a provider with and without an extra evidence capability. It does not measure full published agent systems, language-model planning, unseen workflow performance, or live Google behavior.

## Audit trail and claim

Only the **26 missing runs** were executed for this report. The three atomic arms were reused from the original archive. The new export links that archive by SHA-256, contains every new case record with event traces, and checks matching fired-fault exposure. The 11 fired faults form the recovery denominator. The clean case and the case that exhausted its budget before reaching the focal write remain in the completion denominator. [New runs and combined aggregates](PUBLISHED_PRIMARY_COMPARISON_RAW.json) · [Original matched runs](PUBLISHED_RECOVERY_COMPARISON_RAW.json)

The defensible contribution is demonstrating when an atomic, scoped operation witness can let a cross-application workflow safely continue after a lost write response. The observed gain over the original-evidence controls was four workflows. When the comparators had equivalent evidence, the measured advantage disappeared. Zero observed violations on these workflows provide no general safety guarantee.
