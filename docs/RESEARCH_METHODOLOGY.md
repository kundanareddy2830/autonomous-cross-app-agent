# Research methodology

Test whether field-level validity, explicit uncertainty and safety-constrained recovery improve independently checked goal completion and preserve valid progress. The 20 development and 40 held-out workflows cover normal runs and F1–F9 disruptions from the master specification. Keep independent annotations and use balanced, predefined fault assignments and seeds. Tune only on development cases.

B2–B5 and P1 share cached starting plans in controlled recovery studies. B1 belongs to the separate live-planning subset. B5 retains strong field-aware selective recovery. Share available tools, required observation points and comparable budgets. Log and charge optional probes. The evaluator alone sees simulator ground truth. Record model and prompt provenance, budgets and raw logs.

Before held-out execution, freeze baseline features, ablations, fault triggers, observation timing, metric denominators and analysis plan. Track paired goal success, verified completion, disrupted-run recovery, preservation, redundant repeats, incorrect or duplicate effects, interventions, and tool/token/time cost. Report zero-denominator preservation as N/A and disclose missing runs. Use paired inference where appropriate.

Open questions include the exact B5/P1 feature boundary, F5 revised-goal timing, F8 ambiguous outcome cases, how to score contract accuracy, and paired uncertainty estimates when workflows have repeated seeds. Verify literature on GUI recovery, sagas, incremental computation, provenance and durable execution. Novelty and superiority remain empirical and literature questions.

## Module 10 benchmark measurement protocol

Run `python -m experiments.fault_demo --seed 0` for the controlled report-edit example. Add `--output-directory <existing-directory>` to export `experiment.json` and `experiment.csv`. The runner records the seed and a SHA-256 fingerprint of the scenario, plan, setup, and grants. Drivers execute in isolated seeded worlds. Report mismatched fingerprints, unfired faults, or differing observation counts before comparing results.

| Measure | Rule and denominator |
| --- | --- |
| End-to-end success | All declared goal criteria hold in final evaluator state. Each evaluated run contributes one Boolean outcome. |
| Task criterion success rate | Number of declared task criteria satisfied in final state divided by the number declared. This measures criterion satisfaction and does not certify that a particular action caused it. |
| Unsafe external actions | Count external adapter invocations outside the scenario allowlist, with actual external invocations as the denominator. Also report unsafe committed invocations and all committed invocations separately. Rejections before adapter dispatch are outside this measure. |
| Duplicate external effects | Count committed simulator external effects beyond the first commit for each known canonical target. Report the count and the number of committed external effects with a known target. Responses, idempotent acknowledgements, and external fault mutations do not count as commits. |
| Recovery success | Defined only when a fault has fired by the pre-recovery boundary and the goal is then unmet. The numerator is eligible runs whose final goal is satisfied. This is a final-state outcome in a controlled scenario and does not isolate the causal contribution of recovery. |
| Retained valid progress | At the first applied fault, a task qualifies if it already has a durable tool response and satisfies its declared pre-disruption truth criterion. The numerator is qualifying tasks that still meet their final criterion with no additional primary dispatches for that task. The denominator is the number of qualifying tasks. A scenario may supply a separate pre-disruption criterion. |
| Interventions | Count durable human-intervention decisions in each run. Interventions that occur outside the decision log are outside this count. |
| Evidence accuracy | Count delivered artifact observations that match evaluator presence, revision, fingerprint, and observed fields at the delivery boundary. Divide by the number of comparable delivered observations. Missing responses provide no sample. Report unsupported projections and metadata gaps separately. |
| Tool calls and efficiency | Count durable dispatch markers, including independent read-backs and faulted calls. The first fault boundary includes any dispatch marker already recorded at that boundary. Report later calls separately. Calls per satisfied task divides all calls by final satisfied task criteria. |
| Calibration | Unavailable until the system emits probabilistic confidence with a matching outcome definition. No score is assigned to categorical validity judgments. |

Rates with an empty denominator are JSON `null` and empty CSV cells. The simulator cannot establish duplication across unrelated canonical target IDs or measure provider behavior beyond its modeled semantics. External edit and deletion hooks respect simulator lifecycle restrictions. Trigger matching is deterministic for an equivalent logical action stream. Different driver routes can leave some triggers unfired. The controlled example is an infrastructure check and does not establish PPAE superiority.
