# Proposed held-out instrumentation amendment

**Status** — Pending independent review and separate project-owner authorization. The frozen protocol and execution authorization remain unchanged.

The original run at revision `7123040d9a1264bded5b3e78181a48a16c8f4b65` completed and accepted H01 before discovery. H02 produced both raw policy captures but was rejected before pair acceptance. H03–H40 did not start. No H02 score was produced, and no original observations enter a replacement cohort.

The state store returns attempts in workflow ID, logical operation ID and attempt order. This ordering places `probe:15` before `probe:2`. A pre-recovery history read and a final history read can therefore contain identical pre-recovery dispatches without sharing an ordered prefix. Diagnostic inspection of both H02 captures confirmed the ordering mismatch. The inspection did not rescore H02.

The scorer now matches each boundary dispatch against the final durable history using the store key of workflow ID, logical operation ID and attempt. It checks the complete immutable identity, including task ID and idempotency key, and rejects duplicate keys and missing or changed records. The launcher still captures the boundary before invoking recovery. Only exact boundary members contribute to pre-recovery fault and committed-effect checks. No changes are proposed to either policy, the scientific endpoints, the frozen manifest or the state store.

## Evidence and proposed restart

1. Preserve the original `results/heldout-v1-primary/` directory and its sibling authorization file in place. Do not resume or write to that journal. The local checksum inventory at `results/heldout-v1-primary-original-sha256.json` covers all 31 original run files and the authorization record. Its SHA-256 is `52ff21201d23ac6a3a0c8fc972079978b2673c37599b3f4043728a93e830d66f`.
2. Independently review the correction, the unchanged frozen manifest, the checksum inventory and the proposed deviation from the original interrupted run. Disclose H01's prior acceptance and the existence of both rejected H02 captures. The new cohort includes previously exposed cases. Preserve the original records separately and exclude them from every replacement-cohort estimate.
3. Obtain a new approval bound to the exact reviewed clean revision, frozen manifest hash, proposed fresh directory `results/heldout-v1-primary-v2`, and proposed 120-second pair timeout. Retain the old authorization and use a distinct record for the new run.
4. Only after those approvals, start the full 40-pair cohort from H01 in the fresh directory, in frozen order and with the existing safety and infrastructure rules. Report the deviation, both revisions, original stopping point and preservation evidence. Do not pool or replace cases across cohorts.
