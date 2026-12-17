# Researcher-authored balanced horizon evaluation (follow-up)

**Design status:** implemented. **Classification:** publicly generated, researcher-authored synthetic development evaluation. **Not** independent, unseen, live-provider, or representative of real-world production workloads.

This is a separate second study, **not an overwrite** of `researcher-synthetic-32-v1` or an amendment to the separately gated `horizon-final-v1` reviewer-controlled protocol.

## Question and factors

Does the observed PPAE behavior differ across 3-, 6-, 12-, and 20-task workflows when fault condition and application family are controlled instead of confounded?

- 4 workflow families: reporting, onboarding, inventory, coordination.
- 4 task counts: 3, 6, 12, 20 meaningful action nodes.
- 8 condition categories: `after-commit`, `interrupted`, `missing-witness`, `conflicting-witness`, `before-commit`, `unrelated-edit`, `relevant-edit`, and `none`.
- **128 public synthetic cases**, one for each family × length × condition, with 2 chain and 2 branched topology variants across the four family replicates for each length × condition.
- 4 policies: `ppae`, `field-aware-reference`, `whole-artifact`, `ordinary-readback`.
- **512 policy executions** in total, on the same synthetic provider and matching case per arm. The evaluator, underlying policies, and frozen evaluator package are unchanged.

The design reduces the *specific length × fault and length × topology confounding* in the earlier 32-case synthetic cohort. It does **not** fully cross topology within each individual family × length × condition cell or randomly sample a real deployment population. Content and goals are template-generated; family semantics are schematic.

## Execution and audit

From repository root after pulling the branch; requires the project's installed Python dependencies, but no Gemini/Groq API key and no network service:

```powershell
.\.venv\Scripts\python.exe -m experiments.researcher_balanced --verify
.\.venv\Scripts\python.exe -m experiments.researcher_balanced --run "results/researcher-balanced-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
```

The run creates `raw-captures.json` (every policy trace, matched comparison, manifest, hashes) and `summary.json` (aggregates and 32 length × condition cells). Never overwrite an existing directory, or rerun for performance-based selection.

A separate read-only audit verifies the existing saved capture against the pinned package and exact generated manifest:

```powershell
$folder = Get-ChildItem "results" -Directory -Filter "researcher-balanced-*" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
.\.venv\Scripts\python.exe -m experiments.researcher_balanced --audit-export "$($folder.FullName)\raw-captures.json"
```

For publication, retain the actual `raw-captures.json` and `summary.json`, SHA-256 hashes, commit, exact runtime versions and original 32-case dataset separately.

## Required reporting

Report the exact denominator: 128 assigned cases per arm and 512 policy executions, plus scored/missing counts. For every arm and length × condition stratum, report independently verified completion, fired-fault rate and recovery, unsafe/duplicate actions, intervention, retention, and tool/verification calls. Use the paired comparison's **eligible exposure denominator** for any paired completion difference. Also report all assigned-case completion rates and the separately calculated, asymmetric-exposure sensitivity cells. The four policy arms are not all expected to be causally superior; the field-aware equivalent-evidence control is a critical parity comparison.

For a horizon claim, **compare completion/recovery conditional on fault type and family**, and report topology constraints. Do not infer a horizon effect from pooled length rates alone. Because these are purposive, deterministic, template-derived cases, avoid IID confidence intervals, causal generalization or statistical significance assertions.

## Source code

- `experiments/researcher_balanced.py` generates cases, runs the four arms, and exports independently rescored results.
- `tests/test_researcher_balanced.py` checks the complete crossed case matrix and exercises all 512 policy runs through the simulator.
- `experiments/horizon_eval_scoring.py` scores physical provider state independently of the controller's success flag.
- `experiments/researcher_cohort.py` is the **separate, archived first study** and must not be modified to inflate new evidence.

**No independent held-out claim** should be made unless an externally controlled, reviewer-sealed roster is separately executed under the protocol in `docs/HORIZON_FINAL_STUDY.md`.
