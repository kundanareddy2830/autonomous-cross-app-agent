# IEEE independent evaluation: execution handoff and claim boundary

**Status (2026-12-17): READY FOR INDEPENDENT REVIEW; NOT EXECUTED.**
This document is a task handoff, not an authorization, dataset, completed run, or certificate. Never report new independent results before the externally sealed experiment is completed and audited.

## Existing evidence (keep separate)

- Completed live, user-authorized authoring demo: run `0db240cac93448b783e6d72ea633fe04`, seven of seven verified tasks, one recovered post-dispatch interruption, one mutation dispatch per task. Downloaded artifacts and SHA-256 evidence are in the owner's local `results/final-success-evidence`; they are not part of the independent benchmark.
- Published-component **development** study: PPAE with atomic evidence completed 5/13 workflows versus 1/13 for the original-evidence LIMBO and Zhu-style controls; each evidence-enhanced control also completed 5/13. See `docs/PUBLISHED_PRIMARY_COMPARISON.md`. Not an unseen benchmark.
- Historical 40-pair P1-v1/B5-v1 cohort is exposed; do not relabel as fresh unseen evaluation. See `FINAL_PROJECT_STATUS.md`.
- The separate H01–H40 benchmark is a serialized, statically validated manifest but has not been run; its launcher requires independently reviewed execution authorization. See `docs/HELD_OUT_STATIC_SIGNOFF.md`, `docs/HELD_OUT_LAUNCHER.md`. It measures historical P1-v1 versus B5-v1 and does not replace the new four-arm evaluation.

## Primary proposed independent study

Use `docs/HORIZON_FINAL_STUDY.md`, `experiments/horizon_final_contract.py`, and `experiments/horizon_final_study.py` as the authoritative existing protocol, schema, and launcher. The selected design is **32 genuinely new assignments**, two in each of the 16 cells (four families: reporting, onboarding, inventory, coordination × task counts 3, 6, 12, 20). Counterbalance shallow/branched and deep/chain-heavy shapes and early/late fault placement where feasible; document unavoidable small-DAG constraints. Run four sequential arms on the identical, independently prepared assignments: PPAE with atomic evidence, ordinary read-back without equivalent attribution capability, whole-artifact revalidation with witness, and field-aware parity control with equivalent witness. Verify exact arm identifiers against `experiments/horizon_evaluator.py` and the frozen protocol instead of guessing command-line labels.

**Primary outcome:** matched-exposure, paired difference in independently verified full-goal completion, PPAE minus ordinary read-back; retain matched no-fault pairs in completion, but not recovery denominators. Report paired cells (both succeed; only PPAE succeeds; only comparator succeeds; both fail), eligible and ineligible denominators, and all reasons for exclusion. **Secondary:** fault recovery, preserved verified work per opportunity, intervention, provider effects, unsafe or duplicate attempts/commits, evidence coverage, verification/tool calls, efficiency and descriptive timing. Separately report same-evidence comparator parity, topology/family/task-length breakdown and negative controls. Do not claim statistical significance for this purposive sample.

## Required custody and authorization (do not bypass)

1. A reviewer **outside the implementation team** independently reviews and freezes the exact clean Git commit, package fingerprint, protocol and evaluator; record genuine freeze approval. Ensure no policy or evaluator tuning afterward. All experimental datasets must be synthetic, contain no personal information, and remain outside the developer checkout.
2. That reviewer, or a separately assigned author under reviewer custody, creates a **new** 32-assignment roster after freeze, keeps it hidden from developers, verifies diversity, hashes and seals the exact JSON using `horizon-final-v1` / `reviewer-sealed`. Do not use the public development/H01–H40 rosters as unseen replacements; do not accept a developer-supplied answer key as independent.
3. The project owner issues **separate explicit execution approval** for the exact revision, roster digest, and fresh external result destination. Reviewer independently authenticates owner approval and custody and records real distinct references and chronology. No fabricated reference, approval, SHA-256 or signature.
4. Reviewer runs the checks and authorized study in a separate **offline Python 3.13 environment** with clean, pinned dependencies and a fresh output directory outside the checkout. Retain raw captures, SQLite ledgers, traces, journal, errors and missing outcomes. Stop on the protocol's safety/infrastructure rule; never silently retry or cherry-pick cases.
5. Independently recompute the exported result summary, verify hashes, and preserve an externally authenticated inventory. Keep all failures and missing data in the paper.

## Exact supported CLI entry points

Read-only package check, before any roster is opened:

```powershell
.\.venv\Scripts\python.exe -m experiments.horizon_final_study --verify-package
```

Public **synthetic diagnostic only** (must supply a fresh public output path, distinct from the eventual study destination):

```powershell
.\.venv\Scripts\python.exe -m experiments.horizon_final_study --public-self-check "D:\ppae-public-self-check-unique"
```

**Reviewer only, after genuine freeze/seal/owner authorization and custody check:**

```powershell
.\.venv\Scripts\python.exe -m experiments.horizon_final_study --execute --reviewer-confirm-external-checks --authorization "D:\reviewer\authorization.json" --authorization-sha256 "<64-character-digest-communicated-through-trusted-channel>"
```

**Reviewer only, independently verify existing completed export:**

```powershell
.\.venv\Scripts\python.exe -m experiments.horizon_final_study --verify-results --reviewer-confirm-external-checks --authorization "D:\reviewer\authorization.json" --authorization-sha256 "<same-approved-digest>"
```

The paths and digest above are examples/placeholders, **not** an authorization. Do not execute the last two commands until the authenticated records exist and match. The launcher enforces the clean revision, externally stored sealed roster, digest, time ordering and fresh destination. See `docs/HORIZON_FINAL_STUDY.md` for the full contract and limitations.

## Release gates before writing the paper's independent-results section

- [ ] Freeze commit + matching package verification archived by reviewer.
- [ ] Genuine reviewer-controlled 32 new cases; sealed digest and design inventory.
- [ ] Authenticated owner execution authorization + distinct reviewer custody references.
- [ ] Four arms launched under matched allocation on all 32 cases without outcome-driven exclusions.
- [ ] Captured/missing/ineligible counts reported, all journals and raw traces retained.
- [ ] Results independently verified; paired primary and parity/ablation controls reported.
- [ ] No-fault, uncertain-effect, duplicated/unsafe actions and evidence-assumption failures disclosed.
- [ ] Independent tables added to IEEE manuscript with exact denominators and qualified claims.

## Writing boundary

Until all gates pass, the paper may report the **development results** and **single live product demonstration** with their actual denominators, the proposed held-out protocol in future-tense, and threats to validity. It must not list a 32-workflow independent success rate, independent generalization improvement, deployment-grade safety guarantee, or statistically significant effect.

The four-arm offline suite evaluates **recovery with cached task plans and local simulated provider semantics**, not live LLM planning accuracy or internet provider SLAs. The separate successful seven-task Gemini run demonstrates an integrated product path but not the simulator's unseen generalization. Even a successful independent study cannot by itself establish production safety under adversarial provider behavior.
