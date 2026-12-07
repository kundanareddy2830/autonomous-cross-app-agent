# Horizon final-study freeze handoff

**Review candidate.** The accepted mechanism and matched arms are pinned through the accepted development package. The only executable public fixture in the final launcher is a synthetic demonstration. The existing diagnostic launcher retains its development-only gate. No independent case is bundled.

## Design and preregistration

Use reporting, onboarding, inventory and coordination at 3, 6, 12 and 20 meaningful task nodes. A 16-case design has one assignment per cell and supports descriptive paired outcomes only. Prefer 32 distinct assignments, two per cell, with counterbalanced chain-heavy and branched topology and early/late fault placement across cells. At 64 assignments, use four per cell to cross two topology and two fault-placement strata where feasible. Record depth, edge count, fan-in, fan-out, independent roots and focal-task depth and degree. Keep matched clean and other fault types preallocated. Describe deviations for small DAGs. Replication helps separate topology and fault placement from task count. These purposive designs do not alone justify causal attribution or population inference.

Four sequential arms imply at most 64, 128 or 256 launches. The fixed upper bound is 400 charged operations per arm, or 25,600, 51,200 or 102,400 charged operations respectively. These are caps, not measured costs. The provider is local SQLite and no model or network service is called. Each launch retains two ledgers and a capture. Measure time and retained disk use before agreeing to the larger design.

The primary endpoint is the equal-weight paired difference in independently verified goal completion, **PPAE minus ordinary read-back**, on matched-exposure pairs. Publish all four paired cells and the denominator. Matched no-exposure pairs are eligible for this endpoint and labeled separately. Report matched post-commit outcomes as a secondary subset. The field-aware arm is an equivalence/parity control with identical witness semantics. The whole-artifact arm retains the witness and changes revalidation scope only. Ordinary read-back retains the field-scoped policy, but focal Sheets attribution requires a durable acknowledgment. All arms share initial state, plan, grants, budgets, provider semantics except that evidence capability, and opportunity schedule. Rotate arm order by roster order. Published-component comparisons remain separate.

Recovery counts each eligible pair with at least one genuinely delivered fault once. An eligible zero-fault pair contributes to completion and not fault recovery. Divergent delivery, order, boundary, effect or edit makes a pair ineligible and does not suppress either arm's safety data. Infrastructure errors and missing captures remain in the inventory. No automatic retry or resumption after infrastructure failure or safety stop. Any restart of the experimental study requires an independently documented amendment and new authorization. Report all available same-assignment pairs as sensitivity, including asymmetric exposure. Do not impute missing outcomes. Report coverage, per-family and per-shape results, retention opportunities and successes, intervention, duplicate/unsafe attempts and commits, verification and total calls, and descriptive time. Do not apply IID intervals to the fixed purposive assignments.

## Reviewer checklist

1. Review the staged launcher and protocol. Record the exact clean Git commit, package SHA-256, protocol SHA-256 and UTC freeze time independently. Run the package check and the public self-check only. Verify that no final roster is present. Separate study and developer workspaces.
2. After freeze, independently author and seal the roster outside the checkout. The strict schema is in `experiments/horizon_final_contract.py`. The JSON roster declares `version: horizon-final-v1`, `classification: reviewer-sealed`, revision, package hash, UTC seal time, design label, and ordered entries with `assignment` and canonical `sha256`. Assignments use the v2 task schema with classification `reviewer-sealed` and unique `sealed-…` identities. Use synthetic data only. Review exact grants, independent goals, artifact identities, topology variance, and scheduled faults. The launcher checks balanced cells and exact duplicate assignments. It cannot judge authorship, semantic diversity, topical replication, or scientifically equivalent variants under renamed task IDs.
3. Hash the exact roster bytes and protect the roster with reviewer-controlled filesystem permissions. After sealing, obtain genuine owner permission for the exact revision, package, roster hash and fresh destination. The independent reviewer keeps the authorization outside the checkout and records the authorization-file SHA-256 through a trusted channel. No developer receives or handles final cases. The machine verifies the record and chronology. A hash and a reference do not by themselves authenticate the person or prove custody.
4. The authorization JSON uses `version: horizon-final-v1`, `permission: execute-independent-study-once`, `revision`, `package_sha256`, `roster_sha256`, absolute `roster_path` and `output_path`, distinct genuine `freeze_reference` and `owner_reference`, plus `frozen_at`, `sealed_at`, `authorized_at` and `expires_at` in UTC. Keep the fresh output directory outside the checkout. The launcher checks authorization and clean Git state before opening the roster, reads a bounded snapshot once, and verifies the exact content hash before parsing it. Preserve the run directory to prevent reuse of the same authorization. Do not give the implementation team shell, filesystem or model access to the roster or raw output.
5. Run only after separate explicit authorization and on the independent reviewer's offline environment. Capture the configuration, append-only journal, ledgers and summary. Follow the stop rule and preserve partial data. Independently hash or sign the resulting directory inventory and keep an external copy.

## Commands

```powershell
.venv/Scripts/python -m experiments.horizon_final_study --verify-package
.venv/Scripts/python -m experiments.horizon_final_study --public-self-check <fresh-public-output>
```

The last two commands below are for the independent reviewer **after authorization**. Keep the same clean exact checkout for verification. Result verification can run after execution authorization expiry.

```powershell
.venv/Scripts/python -m experiments.horizon_final_study --execute --authorization <absolute-record.json> --authorization-sha256 <approved-sha256>
.venv/Scripts/python -m experiments.horizon_final_study --verify-results --authorization <absolute-record.json> --authorization-sha256 <approved-sha256>
```

## Export and limitations

The `horizon-final-results-v1` directory contains exact hash bindings in `configuration.json`, sequential start and capture hashes in `journal.jsonl`, per-arm `capture.json` and two SQLite ledgers, and a recomputable `summary.json`. Incomplete runs mark the in-flight slot unsealed and remaining slots missing. Captures include raw public observations, faults, attempted/committed effects, statuses, charges, intervention and score. Verification checks capture hashes, read and charge ordering, exact operation IDs, actual provider state, durable mutation intents, acknowledgment-supported receipts, and prerequisite certificates. It recomputes scores and compares the saved summary when available. Controller and evaluator are trusted Python in one process. There is no sandbox for untrusted controller code, cryptographic provider randomness, detached signature service, or independent protection against a privileged operator rewriting all local evidence. Preserve authenticated external hashes for independent review.
