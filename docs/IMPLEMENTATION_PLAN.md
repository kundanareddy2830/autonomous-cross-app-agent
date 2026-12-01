# Implementation plan

| Target | Scope and dependency |
|---|---|
| Dec 1–3 | Module 1 environment, schemas and scaffolding. Review and approve interface freeze. |
| Dec 4–7 | State, evidence, operation intent and checkpoints first. Then DAG/tool validation, resettable simulator, mock planner and basic verified execution. |
| Dec 8–14 | Validity and dependency impact, probe, recovery policy and loop guards. Exercise timeout, preservation, unsafe recovery and replan cases. |
| Dec 15–21 | Fault scheduling, independent evaluator, baselines, experiment runner and 20-workflow development pilot. Freeze protocol before held-out runs. |
| Dec 22–27 | Run paired held-out comparisons for 40 workflows and planned ablations. Retain raw logs. |
| Dec 28–31 | Statistics, failure analysis, CLI/static HTML reporting, reproducibility and manuscript draft. |
| January 2027 | Supervisor review and submission preparation. |

Literature verification and benchmark drafting can proceed alongside engineering. Each implementation module requires approval. The proposed next module is state and evidence persistence, including operation intent, attempt history, checkpoints and a deterministic event log. Real API and frontend work follow the research engine.
