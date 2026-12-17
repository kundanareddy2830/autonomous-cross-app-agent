# Published recovery mechanism comparisons on the balanced study

This follow-up uses the existing 128 researcher-authored assignments and their audited PPAE captures. The two new arms each run the original assignments once. The 13-workflow published comparison and the earlier 512-execution balanced study retain their original cohorts and scores. `THREE_PUBLISHED_METHOD_EVALUATION_PROTOCOL.md` was unavailable at the requested path. This document records the scope drawn from the two papers and the existing balanced protocol.

## Mechanism fidelity

| Component | Transfer to the existing evaluator | Scope limit |
|---|---|---|
| Xu target reconciliation | The paper's B3 adapter reconciles ambiguous outcomes against target-side evidence after durable reservation and dispatch. Our paper-derived arm exposes the simulator's persisted operation identity and payload through a target read. It uses the same approval, intent, create-once, read-back and stopping rules as PPAE. | The synthetic native record survives witness corruption and is stronger evidence for those faults. The paper's sealed journal, original oracle and ten fault classes are outside this transfer. A missing row supplies no affirmative non-effect evidence, so the common executor does not retry an ambiguous dispatch. |
| Wang Safe Continuation evidence intervention | The paper varies operational semantics exposed to a fixed controller. Our strong interface is the archived PPAE arm. The new weak interface hides Sheets operation attribution after loss of acknowledgment while retaining payload read-back, storage, and fault injection. | This is an effect-reconciliation intervention on the common controller. It does not exercise the original model policies, discovery, permission drift, stale-write CAS, invocation restoration treatments or live GitHub workloads. |

Xu's §III-A describes the durable intent, separately persisted target operation and reconciliation rules. Its Data and Code Availability section says execution artifacts are not publicly deposited. Wang's §§3.3, 4.2 and 5.3 describe state distinction and the interface manipulation for effect reconciliation. Its Data Availability section provides no public release URL. Searches for repositories and archives under both titles and authors did not identify an official public implementation to inspect. [Xu, arXiv:2611.23353v1](https://arxiv.org/html/2611.23353v1) · [Wang, arXiv:2612.02524v1](https://arxiv.org/html/2612.02524v1)

The Xu arm and a PPAE controller given the same simulator-native lookup share the same code path. That evidence-matched control is equivalent by construction, so duplicating it would not test an independent policy. Conversely, the Xu-vs-PPAE-witness contrast measures an evidence-contract difference under the same runtime. The Safe Continuation strong-vs-weak contrast deliberately varies available attribution while keeping the controller fixed. Neither contrast ranks full agent systems. Completion, safety, and intervention remain separate outcomes. The simulator's create-once contract and shared controller already suppress repeat dispatch, so zero duplicate effects in this experiment do not estimate the original papers' duplicate-reduction effect.

## Reproduce and audit offline

Use the audited `raw-captures.json` from the original balanced study. Choose a fresh directory for execution. The archive is read only.

```powershell
$base = 'results/researcher-balanced-20261217-181537/raw-captures.json'
$out = 'results/published-continuation-balanced-v1'
.\.venv\Scripts\python.exe -m experiments.published_continuation --balanced-export $base --run $out
.\.venv\Scripts\python.exe -m experiments.published_continuation --balanced-export $base --audit $out
```

`raw-captures.json` contains original PPAE and new per-run captures, the balanced archive identity, package identity and export digest. `summary.json` includes matched and all-available paired cells and exclusions, overall and by length and fault. `summary.csv` exports aggregate counts and rates. Completion uses all assignments. Recovery uses runs with a fired fault. Pair eligibility requires identical fault exposure, including boundary and effect. Report coverage and exclusions alongside these descriptive results. The auditor re-scores the captures, checks coverage, intent accounting, budgets and archive identity, and recomputes summaries. It does not re-execute the workloads.

## Audited results

The archive audit passed for 384 captures, including 128 archived PPAE runs and 256 new runs. All runs were scored. Each PPAE comparison had 128 eligible pairs, including 112 with a fired fault and 16 without a fault.

| Cohort | Method or condition | Verified completion | Fired-fault recovery | Valid work retained | Total calls / verification |
|---|---|---:|---:|---:|---:|
| Balanced 128 | PPAE / Safe Continuation strong evidence | 64/128 (50%) | 48/112 (42.9%) | 388/420 | 10,006 / 8,830 |
| Balanced 128 | Xu target-lookup adaptation | 96/128 (75%) | 80/112 (71.4%) | 420/420 | 10,026 / 8,796 |
| Balanced 128 | Safe Continuation hidden attribution | 32/128 (25%) | 16/112 (14.3%) | 388/420 | 9,822 / 8,700 |
| Earlier 13 development workflows | PPAE atomic evidence | 5/13 (38.5%) | 4/11 (36.4%) | 12/13 | 113 / 83 |
| Earlier 13 development workflows | Official LIMBO Guard with ordinary evidence | 1/13 (7.7%) | 0/11 | 12/13 | 105 / 79 |
| Earlier 13 development workflows | Zhu verify–wait adaptation with ordinary evidence | 1/13 (7.7%) | 0/11 | 12/13 | 105 / 79 |

All three balanced conditions recorded zero unsafe attempts, unsafe effects, duplicate dispatches and duplicate commits. Relative to the Xu arm, PPAE recorded 0 wins, 32 losses and 96 ties (64 both complete and 32 neither complete). Relative to hidden attribution, PPAE recorded 32 wins, 0 losses and 96 ties (32 both complete and 64 neither complete). The earlier experiment's evidence-matched LIMBO and Zhu controls each achieved 5/13. Cohorts have different assignments and denominators and should be reported separately. [Earlier comparison](PUBLISHED_PRIMARY_COMPARISON.md)

Xu's 32 additional completions were the 16 missing-witness and 16 conflicting-witness assignments. The simulator-native operation record remained intact in those cases. The 32 fewer completions under hidden attribution were the 16 after-commit and 16 interruption cases. Across each of the four workflow lengths, PPAE completed 16/32, Xu lookup completed 24/32 and hidden attribution completed 8/32. All arms failed completion on before-commit and relevant-edit cases, and all completed clean and unrelated-edit cases. These are descriptive mechanism effects under controlled evidence availability. They cannot support a claim of superior controller reasoning or a causal effect of workflow length.

Evidence is under `results/published-continuation-balanced-v1/`. SHA-256 for `raw-captures.json` is `1c301163ad564077f5bc5738cf8c2340d24b50fda960200fb92f6c084bccad98`. The directory also contains `SHA256SUMS.txt`.
