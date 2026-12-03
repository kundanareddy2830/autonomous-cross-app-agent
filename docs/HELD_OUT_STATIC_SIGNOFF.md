# Held-out manifest v1.0 static sign-off

**Status: static checks passed. Independent review pending. Execution remains unauthorized. No held-out agent policy, recovery controller, fault scenario or trial ran.**

The [master manifest](../benchmarks/manifests/heldout-v1.json) implements the [frozen roster](HELD_OUT_ROSTER.md) under the [Module 13 analysis protocol](HELD_OUT_PROTOCOL.md). The manifest preserves H01–H40, their seeds, family labels and fault categories. No protocol amendment is requested. An evaluator must verify the exact manifest after explicit execution authorization.

## Fingerprints and version pins

- Master SHA-256 `83059f909a12455b3f9834bbbf910728fdf12bc51f27943c769bd58667f7d74b`. The [sidecar](../benchmarks/manifests/heldout-v1.sha256) hashes the checked-in LF bytes.
- Every workflow entry contains canonical SHA-256 digests for the complete case, validated cached planner payload and evaluator scenario. The master includes source hashes for the simulator, catalog, scoring, controllers, validator, frozen protocol and dependency lock.
- P1-v1 and B5-v1 are the primary contrast. B2-v1, B3-v1 and B4-v1 are secondary comparators. B1 is unavailable. The environment uses Python 3.13 and the existing pinned dependencies. The reference local Python was 3.13.2. Plans are manually authored and cached, with no live model calls.
- Future execution must keep the manifest, roster labels, criteria, seeds, schedules and actual commit records at the evaluator boundary. Agent-facing plan titles and argument content describe the work in neutral terms. The controller receives only the validated plan and the existing authorized runtime surface. Commit-count criteria consume only evaluator-side committed effect records.

## Checks passed

| Check | Static evidence |
| --- | --- |
| Roster integrity | Exactly 40 ordered IDs, 40 distinct roster seeds and exact family/category assignments. |
| Plans and contracts | Strict planner validation for every DAG. Additional checks resolve tool arguments, fixture inputs, output identities, dependency fields and registered predicate scope. |
| Approval and effects | Capability-derived grants. Exact normalized Gmail send approval bindings. Canonical per-tool allowlists including Sheets update revision targets. |
| Faults and observations | Independently enumerated fault kind sequences and target tasks. Exact primary attempt-one operations, after-execution mutations, and reserved standardized probe operation IDs. File probes bind the canonical path to the provider identity. |
| Criteria | Every task has a criterion on its declared output. Each case has the reviewed final goal coverage. Single-commit constraints cover H11, H13, H17 and H39. |
| Budgets | Nominal dispatch counts include each task action, input reads, postcondition reads and reserved benchmark probes. Non-constrained cases have 12 additional calls. H31 and H32 share one workflow recovery slot each. H33 caps calls at eight. |
| Isolation and integrity | No tool dispatch or snapshot lookup in generation or validation. Added regression tests block runtime and evaluator entry points while compiling. Hash verification rejects content drift and an execution-authorized flag. |

## Reviewed interpretations and limits

- H17 binds a text-scoped report dependency to the already registered title predicate. The initial and replacement titles make its truth independently checkable. The review event has one canonical commit.
- H33 starts with two independent synthetic confirmed failures. Its nominal fault-free schedule is eight calls. Two failures, two independently verified reattempts and a four-call fan-in draft require at least ten calls. The eight-call cap therefore tests a real constraint. This is a static lower bound with no observed outcome.
- H35 grades independent meeting state and a correctly linked draft. A draft cannot be marked complete by the executor without read-back. The independent goal criterion uses draft contents and linkage. It does not derive success from a controller's self-report.
- H38 schedules both the report edit and a stale standardized read. Actual paired eligibility will depend on whether both triggers fired with the declared boundaries. Static validation checks expressibility, so it provides no fault-exposure or success claim.
- For roster rows requiring exactly one canonical commit, apply the manifest's commit criterion alongside independent artifact goal checks using the evaluator trace. The static-only module provides the pure check. It contains no held-out launcher.
- Reversible-effect timeout reconciliation remains limited by existing simulator and verifier semantics. Failed recovery, blocked effects, unmatched schedules and missing evidence remain possible outcomes. The frozen protocol governs their treatment. F5 and live-provider reliability remain outside the experiment.

## Reproduction

Run the following from the repository root. The default validates the checked-in artifact. The write option regenerates it deterministically from the same source.

```powershell
python -m experiments.heldout_manifest
python -m experiments.heldout_manifest --write
```

Hold all trial execution until independent review and explicit authorization.
