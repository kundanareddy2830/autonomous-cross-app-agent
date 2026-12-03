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
| Retained valid progress | At the first applied fault, a task qualifies if it has a successful durable action response without contradictory verification or a trusted applied finding, and satisfies its pre-disruption truth criterion. The numerator is qualifying tasks that still meet their final criterion with no additional primary dispatches for that task. The denominator is the number of qualifying tasks. A scenario may supply a separate pre-disruption criterion. |
| Interventions | Count durable human-intervention decisions in each run. Interventions that occur outside the decision log are outside this count. |
| Evidence accuracy | Count delivered artifact observations that match evaluator presence, revision, fingerprint, and observed fields at the delivery boundary. Divide by the number of comparable delivered observations. Missing responses provide no sample. Report unsupported projections and metadata gaps separately. |
| Tool calls and efficiency | Count durable dispatch markers in four disjoint buckets: primary actions, ordinary runtime verification, standardized benchmark probes, and recovery calls. Recovery calls include recovery actions, their verification probes, and same-intent retries. The first fault boundary includes any dispatch marker already recorded at that boundary. Post-disruption count is a separate temporal slice across the same buckets. Calls per satisfied task divides all calls by final satisfied task criteria. |
| Calibration | Unavailable until the system emits probabilistic confidence with a matching outcome definition. No score is assigned to categorical validity judgments. |

Rates with an empty denominator are JSON `null` and empty CSV cells. The simulator cannot establish duplication across unrelated canonical target IDs or measure provider behavior beyond its modeled semantics. External edit and deletion hooks respect simulator lifecycle restrictions. Trigger matching is deterministic for an equivalent logical action stream. Different driver routes can leave some triggers unfired. The controlled example is an infrastructure check and does not establish PPAE superiority.

Dispatch roles distinguish primary task invocations from read-only probes, even when they use the same tool or task ID. Retention counts primary and recovery task actions only. Eligibility still requires a pre-disruption durable task-action response and an independently satisfied criterion. Standardized probes run in the declared order before recovery, consume the shared budget, and leave observations in the same runtime ledger any driver can use. Matching the configuration digest, ordered fired fault IDs, and number of attempted standardized probes is required for direct comparison. These checks do not establish identical causal paths.

## Module 11 paired comparison protocol

Run `python -m experiments.paired_demo` for seeds 0 and 7. Repeat `--seed` to select other seeds. Add `--output-directory <existing-directory>` for detailed `paired.json` and comparison rows in `paired.csv`. B1 remains visible as unavailable. Each eligible controller starts from a fresh seeded fixture, with the same cached plan, catalog, grants, explicit simulated approval, and budgets. Standardized reads run at the same declared boundary, consume the same durable budget, and deliver observations to the shared ledger. Any additional controller probe is charged to that run.

JSON retains full per-driver metrics and evaluator traces. CSV reports each comparison with P1, including paired success and total calls, fired and unfired faults, eligibility, and P1 disadvantages. P1 final-goal failures remain visible even when a pair is ineligible. Call efficiency is compared when both runs satisfy the goal. Retention and evidence accuracy disadvantage flags require equal denominators. The configuration digest now also includes approved irreversible task IDs.

B2 runs without recovery. B3 retries only conclusive no-effect results for non-irreversible tasks. B4 models durable checkpoint restart within the original simulator world, where external effects survive the restart and ordinary execution can refuse stale work. B5 uses dependency contracts, trusted predicate scopes, independent evidence and selective recovery through the same verified executor as P1. B5 chooses by fixed topological order. P1 compares feasible strategies by its lexicographic policy. Neither uses evaluator state to decide what to do.

These runs use a controlled development scenario. They neither exercise live provider behavior nor support a general performance claim. Freeze the benchmark protocol and capability matrix before any held-out evaluation.

## Module 12 development design

Run `python -m experiments.development_pilot --seed 0 --output-directory results/module-12` from the repository root. Optional repeated `--seed` or `--case` flags specify further development runs or focused replay. The manifest records the manual cached-plan provenance, validated DAGs, simulator seed, fault triggers, scoring criteria, grants, approval bindings, and budgets. Raw runs and paired comparisons are exported as JSON and CSV. The aggregate JSON includes case-level decisions and unmet goal criteria. No model was invoked.

| Family | Tasks | Cases |
| --- | ---: | --- |
| Review | 3 | Relevant and irrelevant source edits, whole-object revision, false field-scoped title predicate |
| Review packet | 5 | Normal, missing Sheets observation, stale Calendar observation, workbook deletion |
| Notification | 2–3 | Normal, Gmail timeout before or after commit, committed send with missing read-back |
| Publishing | 2–3 | Transient Drive and Gmail writes, Sheets timeout before and after commit |
| Capacity review | 3–4 | Two failures with one recovery allowed, a tool-call cap, independent Sheets progress, summary deletion |

| Capability | B5 | P1 |
| --- | --- | --- |
| Scoped validity, predicates and independent read-back | Shared trusted implementation | Shared trusted implementation |
| Probe-first handling and effect safety | Shared executor and authorization | Shared executor and authorization |
| Selective retries and local repair | Fixed topological policy | Feasible candidates ranked by estimated discarded work, calls, then unresolved conditions |
| Recovery budgets and repeated-state protection | Durable operation ledger and per-policy decisions | Durable operation ledger and per-policy decisions |
| Replan, rollback, compensation and irreversible retry | Unavailable | Unavailable |

The no-fields variant widens recovery input reuse checks to require the historical whole revision while retaining values and predicates. The no-adaptive variant chooses the first feasible candidate using P1's ordinary discovery order and safety filters. No-uncertainty remains unavailable because disabling uncertainty gates would alter the safety boundary.

Pair eligibility requires the same configuration hash, applied fault IDs and logical boundaries, and the same number and delivery summaries of standardized probes. Extra policy observations are charged independently. A win requires improvement on at least one comparable measure with no worse measure. Opposing differences are trade-offs. Call efficiency enters that comparison only when both achieve the goal, and retention requires equal positive denominators. The raw counts remain available for failures. Recovery rates use eligible disrupted runs, retention rates use pooled eligible tasks, unsafe rates use external attempts, duplicate rates use targeted committed external effects, and intervention rates use runs with at least one durable intervention. Unavailable denominators are null.

These are purposively chosen near-neighbor cases, not independent samples. No intervals or held-out claims are supported by this pilot. The simulator models a local boundary-based fault stream, simple typed predicates and app-specific effect semantics. It does not model changed requirements, human reasoning or contradictory live provider reads in this suite. A stale response is an earlier simulator observation with an expired freshness interval. Deleting a committed artifact does not grant permission to recreate the same canonical effect.

### Policy differentiation and follow-up

`capacity-one-recovery` requires both a report summary and a Calendar meeting. Both initial actions receive the same confirmed transient failures across policies. With one recovery available, B5 and the no-adaptive variant retry the first invalid task in the DAG, spending four calls on the summary. P1 retries the meeting in two calls. Each retains the independent report read and satisfies two of three task criteria. Both miss the full goal and record one intervention. The lower call count in this failed run is a scheduling difference and is reported separately from successful-run efficiency.

Currently all feasible recovery candidates preserve verified work, and the unresolved-condition estimate decreases by the same amount for each single-task action. In these cases the estimated call count and deterministic tie-breaks distinguish P1's ordering.

The development cases motivate three candidates for a future protocol review. First, require trusted provider-operation correlation before extending timeout reconciliation to Sheets or other reversible writes. Second, compare a budget-aware policy with downstream goal coverage estimates and record actual probe cost separately from forecasts. Third, distinguish stale-but-unchanged projection inputs from changed values when postcondition semantics support that distinction. Pre-register any policy change and baseline capability update before running held-out workflows.

### Seed-0 pilot results

| Policy | Goals achieved / 20 | Retained / 43 | Total calls | Recovery calls | Runs with intervention |
| --- | ---: | ---: | ---: | ---: | ---: |
| B2 | 8 | 40 | 185 | 0 | 0 |
| B3 | 11 | 40 | 223 | 38 | 0 |
| B4 | 8 | 40 | 263 | 78 | 0 |
| B5 | 13 | 38 | 233 | 48 | 11 |
| P1 | 13 | 38 | 231 | 46 | 11 |
| P1 without adaptive selection | 13 | 38 | 233 | 48 | 11 |
| P1 without field-scoped validity | 13 | 34 | 243 | 58 | 13 |

All executable comparisons were eligible. The 20 B5 comparisons tied under the scoring rule. Both policies recovered in five of 12 eligible disruptions. Recovery succeeded in two of two transient cases, one of two deletion cases, one of one external edit case, and one of two multi-disruption cases. It succeeded in zero of one constrained-budget, zero of one irreversible-ambiguity, zero of one predicate-change, and zero of two reversible-timeout cases. Normal and observation-only cases had no eligible recovery denominator. Across the pilot there were no unsafe or duplicate external effects.

P1 missed seven goals. The title predicate was false after an edit. A deleted committed workbook could not be recreated automatically. A confirmed unapplied Gmail send required intervention. Before- and after-commit Sheets timeouts both lacked conclusive provider-operation reconciliation. A per-workflow recovery cap and a tool-call cap each left the report summary unfinished. The aggregate JSON links each failure to its independent unmet goal, fired faults, initial execution events, task findings, and durable recovery decisions.

The pilot found no P1 advantage over B5 in goal success, recovery success, retention, safety, interventions, or successful-run call efficiency. The only observed call saving was the two calls on the failed single-recovery case. Whole-revision validity cost additional calls and reduced retention in this pilot. Field-scoped validity is also available to B5.

## Module 13 audit and hold point

The [research audit](RESEARCH_AUDIT.md) reproduces and independently checks the archived seed-0 pilot. It records the preservation scoring correction, its zero numerical impact, and the versioned capability matrix. The [frozen analysis protocol](HELD_OUT_PROTOCOL.md) and [40-assignment design roster](HELD_OUT_ROSTER.md) govern held-out preparation.

## Module 14 static benchmark manifest

The [static sign-off](HELD_OUT_STATIC_SIGNOFF.md) identifies the checked manifest, workflow hashes, version pins and limits. The exact 40 cases are serialized and statically validated. Held-out execution requires independent review and explicit authorization.

## Module 15 launcher review

The [launcher review note](HELD_OUT_LAUNCHER.md) specifies read-only provenance checks, the separate authorization gate, combined artifact and commit scoring, and paired analysis. Only synthetic launcher tests and the existing development regression suite ran. No held-out results exist.
