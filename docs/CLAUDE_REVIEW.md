# Pre-Implementation Review of the PPAE Project

I read all five files. The Master Specification is the governing document. The abstract, concept notes and presentation script are consistent with it, and I flag the few places where they diverge. I have not implemented anything. I also have not verified any citation: I know ReAct, Reflexion, Mind2Web, OSWorld, JARVIS-1 and SagaLLM reasonably well, but I cannot confirm the details of Agent-SAMA, WindowsWorld, AgentRewind or MementoGUI from memory. Those must be checked before any claim about them goes into the paper.

## 1. Understanding of the project

You are building a model-independent, inspectable execution layer on top of an LLM planner. It converts a goal into a dependency graph of tasks with contracts, executes them across simulated and real Google Workspace tools, records evidence, and handles disruptions without restarting the workflow. The scientific contribution is not the agent. It is the recovery logic and its controlled evaluation against baselines under reproducible faults. The simulated environment is the research vehicle, and the real Google APIs are only for demonstration.

## 2. Understanding of PPAE

PPAE is a control loop wrapped around execution. After every action or observation it asks four questions:

1. **Did something change or fail?**
2. **What is still valid, invalid or uncertain?** Execution status is separate from validity status.
3. **What is the minimal affected scope?** This is found by traversing dependencies whose contracts reference the changed artifact or field.
4. **What is the safest, cheapest recovery?** The choices are continue, repair, selectively re-execute, replan, rollback or compensate, or ask a human. Safety constraints filter the options first, and then the cost function J(a) ranks what remains.

## 3. How this differs from a conventional agent

A ReAct-style agent keeps its state implicitly in the context window and treats "completed" as permanent. Its failure responses are retry, reflect or restart. PPAE keeps explicit external state, separates "done" from "still valid", and requires evidence for success. It reasons over a dependency graph, and it treats uncertainty and irreversibility as first-class inputs to the decision.

## 4. Critical assessment of novelty

| Claim | Assessment |
|---|---|
| **N1** Architecture | Weak as a standalone novelty claim. Integration of known components is an engineering contribution unless ablations show the integration matters. Present it as the substrate, not the headline. |
| **N2** PPAE algorithm | Plausible but at risk. Validity tracking plus dependency-scoped invalidation is conceptually close to incremental computation and build systems, workflow provenance, and saga-style recovery. Novelty has to come from artifact- and field-level contracts, the three-state validity model, and handling of uncertain evidence, shown empirically. |
| **N3** Recovery policy | Moderate. A hand-weighted J(a) is hard to defend as novel. The defensible part is the lexicographic structure of safety first, then cost, together with uncertainty-aware strategy selection. |
| **N4** Experimental framework | Probably your strongest and most defensible contribution. A reproducible fault-injection benchmark for workflow-level recovery, with independent ground truth and irreversible and ambiguous actions, is useful even if PPAE only modestly beats B5. |

My recommendation is to frame the paper's primary claim as **N2 and N4 together**, and to keep N1 and N3 supporting. Also keep the null result in mind: if B5 matches PPAE on most faults, the paper becomes "when does validity-aware recovery help," which is still publishable but must be written honestly.

## 5. Likely overlaps (all to be verified)

- **SagaLLM** (saga transactions, compensation and dependency handling for LLM planning). This is the closest to N3 and to the rollback strategy.
- **AgentRewind and MementoGUI-style work** (checkpoint, rewind and recovery for agents), if they say what your notes imply.
- **Agent-SAMA** (state modeling, verification and recovery), per your own slides.
- **Classical background:** sagas and compensating transactions, incremental build systems (Make, Bazel), durable-execution engines (Temporal-style), data provenance and lineage, and truth-maintenance systems. Reviewers will expect these to be cited as the origins of dependency-scoped invalidation.
- **LangGraph checkpointing and time-travel**, which is essentially your B4.

B5 should be implemented as the strongest honest version of existing selective-recomputation ideas, and the paper should disclose that it is inspired by the literature rather than an exact reproduction.

## 6. Feasibility within four weeks

The core engine is feasible. The full evaluation as specified is not, because of cost:

100 workflows × 6 agents × ~10 fault types × several seeds is roughly 6,000 or more runs per seed, at 10–20 LLM calls each. That is on the order of 100,000 calls. Free-tier rate limits, not your 8 GB laptops, will be the bottleneck.

Ways to make it tractable:
- **Plan once, cache, and replay.** Generate each workflow plan once per task, with temperature 0 and cached outputs, and share it across agents. This also removes planner variance as a confound.
- **Keep LLM use in the recovery path minimal.** Most of PPAE is deterministic graph logic, which is cheap.
- **Reduce the benchmark** to about 60 workflows with a dev/held-out split (about 20 and 40), and expand only if time allows.
- **Treat real Google integration as a thin demo** (Drive, Sheets, Calendar, Gmail with test accounts). It must not block the experiments.

## 7. Inconsistencies and missing requirements

### Mandatory corrections

1. **Who authors the dependency contracts?** If the LLM writes field-level contracts, errors there silently break PPAE's core mechanism. You need a contract validator, a ground-truth dependency annotation per benchmark task, and a metric for contract accuracy. Otherwise PPAE's failures cannot be attributed.
2. **UNCERTAIN has no resolution action.** The strategy list has no "probe and re-verify" step. Uncertainty should first trigger read-back or observation, and only then escalate to human intervention. Add this as an explicit action.
3. **Replanning needs task identity matching.** To preserve valid progress across a replan, new tasks must be mapped to old ones (by contract and artifact, not by name). The specification does not define this.
4. **Detection model is undefined.** A change is only discovered when something is observed. You must specify when observation occurs (before every task, at precondition checks, or by periodic polling) and treat that as an experimental variable, applied equally across agents.
5. **J(a) must be made concrete.** Specify a lexicographic order (hard safety constraints, then minimize L, C and U). Define L as the count or cost of valid tasks discarded, C as measured tool calls and tokens, and R as a rule-based irreversibility and side-effect class rather than a probability. Tune any weights on dev tasks only, and report sensitivity.
6. **Baseline and ablation overlap.** B5 and P1 are close, and the ablations are also near-baselines. Define the exact feature differences in a table so each comparison answers one question.
7. **Loop prevention needs a concrete rule:** a bounded recovery count per task, a global recovery budget, and detection of repeating state signatures.
8. **Idempotency in the simulator.** Simulated Gmail, Calendar and Drive must support idempotency keys, timeouts that may or may not have taken effect (F8), and ground-truth side-effect logs for duplicate-action metrics.
9. **Metric definitions** (denominators, how terminated or human-escalated runs are counted) must be written down before experiments, so you cannot be accused of post-hoc choices.

### Optional enhancements

- Drop LangGraph in favor of a plain Python state-machine orchestrator. PPAE needs a custom control loop, and LangGraph adds coupling and learning cost for little benefit. If you keep it, use it only for baselines.
- Build a CLI and static HTML execution report before React. The dashboard is Layer 1 and the lowest research value.
- Add a lightweight "oracle PPAE" variant (perfect contracts and perfect detection). It separates algorithm quality from LLM quality, which strengthens the paper.
- Use bootstrap confidence intervals and paired tests such as McNemar's for binary success outcomes.

## 8. Main implementation risks

- **LLM nondeterminism** undermining reproducibility. Mitigate with caching, temperature 0 and fixed seeds.
- **Benchmark bias toward PPAE.** Keep the F0 and "recovery gives no advantage" cases, and have someone other than the PPAE implementer review the baselines.
- **Semantic faults** (F4, F5) depend on LLM verification, which weakens the "deterministic first" principle. Limit them to cases with machine-checkable ground truth.
- **Scope creep** from the real API environment, OAuth and the frontend.
- **Time:** four people working in parallel need frozen interfaces (schemas and tool signatures) by about day 3, or integration will fail.
- **Overclaiming** in the paper, given the unverified literature.

## 9. Documentation inconsistency to resolve

Your presentation uses "Workflow-Validity-Aware Adaptive Execution," your concept notes say the PPAE label may change, and the specification fixes PPAE as the core mechanism. I suggest keeping PPAE as the algorithm name and "workflow-validity-aware adaptive execution" as the descriptive research direction. Agree on this now so the paper and defense use one story.

## 10. Dependency-ordered roadmap

1. **Literature verification** (runs in parallel throughout). Confirm the references, especially SagaLLM, Agent-SAMA, AgentRewind, MementoGUI and WindowsWorld.
2. **Repository, config and test scaffolding,** and a frozen schema freeze (Task, Artifact, Evidence, Validity).
3. **State layer:** models, state manager, evidence store, checkpoints.
4. **Dependency graph** (NetworkX DAG with field-level contracts) and the contract validator.
5. **Simulated environment and tools** (Drive, Sheets, Calendar, Gmail, filesystem, Python) with ground-truth state, idempotency and fault hooks.
6. **LLM adapter** with mock and cached modes, then goal understanding and planner with schema validation.
7. **Verification engine** (pre- and postconditions, deterministic first).
8. **Orchestrator** and a basic executor, with B1 and B2 as sanity checks.
9. **PPAE core:** validity assessor, impact analyzer (conservative first), risk evaluator, recovery policy, recovery executor with loop guards.
10. **Fault injection engine** and independent ground-truth evaluator.
11. **Remaining baselines (B3, B4, B5)** and the experiment runner.
12. **Benchmark tasks** (dev set first), pilot runs, then metric and policy tuning on dev only.
13. **Full experiments, ablations and statistics** on held-out tasks.
14. **Thin real-API demo and CLI/HTML report,** with React only if time remains.
15. **Manuscript and reproducibility documentation.**

I'll wait for your instruction. Good next steps would be either approving or amending the mandatory corrections above, or starting with item 2 (repository scaffolding and the schema freeze). I can also run the literature verification first if you'd like.