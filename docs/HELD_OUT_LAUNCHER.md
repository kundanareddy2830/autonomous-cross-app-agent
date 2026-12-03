# Held-out launcher pre-execution review

**Status: implementation and static/synthetic verification only. No H01–H40 policy, fault scenario or trial ran. Held-out execution still requires independent review and a separate explicit authorization.**

The launcher verifies the immutable [Module 14 manifest](../benchmarks/manifests/heldout-v1.json) and implements the primary P1-v1 versus B5-v1 cohort from the [frozen protocol](HELD_OUT_PROTOCOL.md). It leaves the manifest, simulator, evaluator, and both policy implementations unchanged. B2–B4 remain protocol-defined secondary comparators outside this primary launcher. B1, model-token cost and calibration remain unavailable.

## Read-only verification

From the repository root, run:

```powershell
python -m experiments.heldout_evaluation
```

The default command reads the frozen artifact and sidecar. It checks the hard-coded reviewed master SHA-256, all three hashes per workflow, the exact roster, immutable source checksums, protocol, simulator and scoring provenance, and policy versions. Static validation checks cached plans, grants, approvals, budgets, fault selectors and probes. The launcher has no regeneration path.

## Execution boundary

A future authorized invocation must provide the explicit execution switch, a separate authorization file, a dedicated results subdirectory, and the reviewed pair process limit. The authorization record names the exact reviewed Git revision, manifest SHA-256, independent review reference, separate execution authorization reference, approving party, results subdirectory and process time limit. Review and authorization must refer to distinct records. The operator supplies this record only after independent review and separate authorization. The record is a trusted attestation of those approvals, not an online GitHub or identity verification mechanism.

A clean checkout and the pinned Python 3.13 dependencies are required. No result directory is opened before authorization and provenance checks. Workers repeat these checks before dispatch. The authorization binds one output directory and timeout. The frozen manifest's execution flag stays false. No execution authorization was created or used during this implementation.

After an independent reviewer records approval of the exact launcher commit in PR #14, the project owner must separately approve execution in a durable record. The approval must name that commit, the manifest SHA-256, the exact results subdirectory, the pair timeout in seconds, and the approving authority by name. The operator checks both original records and copies their references and the approved values into the local authorization file. Retain the approval and review records with the experiment audit materials. The gate checks the bindings and distinct references. It performs no cryptographic identity verification or authentication of those references.

## Scoring and analysis

Each pair uses a fresh seeded simulator and SQLite ledger per policy. The runner records the runtime configuration digest and the launcher checks it against the frozen inputs. The initial-state digest comes from an evaluator-only fresh fixture witness built by the same pinned deterministic constructor with the same seed. The launcher compares those witnesses across the pair. It does not inspect controller state or pass the witness to the controller. Simulator and benchmark isolation assumes trusted in-process Python drivers as in the frozen protocol.

Final success requires all artifact goals in the final evaluator snapshot and exactly one evaluator-observed committed effect for each required canonical target. Failed attempts and controller reports cannot satisfy the count. The same conjunction is checked before recovery. The launcher matches committed effects to the durable dispatch prefix taken before recovery. This preserves the recovery denominator when artifact truth alone would hide an unmet count constraint.

Pair eligibility uses observed applied fault IDs and logical boundaries, matching initial fixture and runtime configuration, and configured and consumed standardized probe opportunities with matching delivery summaries. Run exports distinguish no, partial and complete scheduled exposure. Matched no-exposure and matched partial-exposure cases with scheduled faults are excluded from the primary endpoint and retained in the completed-pair sensitivity table. F0 cases remain eligible when the other checks pass. The recovery denominator requires an applied fault before recovery and an unmet combined goal at that boundary.

The primary endpoint is the difference in success proportions over eligible pairs, one vote per workflow. Exports include both succeed, P1 only, B5 only and both fail. The all-completed-pair sensitivity table retains ineligible completed pairs and states the denominator. Missing and pending counts are separate. Secondary tables show paired recovery outcomes and successful-pair calls, all completed per-policy metrics and denominators, and family and fault-category strata. Totals distinguish all four durable dispatch roles. Unsafe and duplicate rates use explicit attempt/commit denominators. No IID intervals are estimated.

## Restart and evidence

A process lock guards the results directory. The launcher persists the original source, environment, review and authorization references, frozen scoring configuration, versions and wall limit, then journals one pair at a time. Each pair uses an isolated bounded subprocess. Each attempt retains its worker log, per-policy evaluator snapshot and event traces when present, and SQLite runtime ledgers. The result record includes seed, workflow ID, runtime and manifest fingerprints, fired and unfired faults, and policy metrics. Completed pairs are checksum-verified and not repeated on restart.

An infrastructure interruption pauses the launcher. A later authorized resume permits one whole-pair retry using fresh simulator worlds. Partial attempts stay in the journal and receive no success score. A second infrastructure failure is reported missing. An unsafe or duplicate effect latches a safety stop for that output directory. The original trace remains available for independent review. A corrupt completed trace or changed run configuration prevents resume. Budget stops and policy interventions remain policy results.

Authorized reports write `pairs.json`, `pairs.csv`, `runs.csv`, `attempts.csv`, `aggregate.json`, `secondary.csv`, and `primary-strata.csv` alongside the original run configuration and raw attempts. Until execution is authorized, these are format definitions and synthetic test outputs only.

Interrupted attempts with incomplete records are reported as effects unknown. Their existing captures and logs remain separate from the fresh-world retry. Even an empty safety-stop marker or unreadable published safety capture blocks retry for independent review.
