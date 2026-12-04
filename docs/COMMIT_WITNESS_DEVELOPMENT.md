# Commit witness development checkpoint

## Review answer

The previous scheduler experiment tied because scheduling could not recover evidence the provider never exposed. In the product study, both evidence-aware policies stopped on the committed-but-unacknowledged Sheets writes. Current cell values could match without identifying the writer. The v3 audit independently found shared failures on missing and stale receipts. Reordering the same ambiguous read could not close the attribution gap.

**Proposed contribution.** Design and quantify a scoped **commit witness for progress-preserving cross-application recovery**. Commit the approved data update and a witness bound to its account, exact target, logical operation and payload in the same provider transaction. After restart, validate a coherent read of both with the same dependency verifier. A successful check can release the dependent task without replaying the original write. Independently verified work remains reusable. This is a change to the evidence available after failure, with the recovery scheduler and safety gate held fixed.

An academic reviewer should hear the boundary explicitly. Atomic co-write is established transactional-outbox practice. The proposed contribution is its qualified use for recovering cross-application dependencies and an independently scored comparison showing exactly when it helps. The work does not establish that this construction is first, and the protected atomic-ID control below achieves the same results. [Transactional outbox precedent](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

## Design and controls

The prototype reuses the actual product Runtime, exact approvals, durable execution journal, existing verifier and restart path. A provider emulator writes the data and its evidence in one SQLite transaction. A fresh joined read obtains both from one provider snapshot. The witness uses HMAC over version, account, target, operation and canonical payload hash. The existing evidence-set verifier still decides whether the claimed operation matches the pending intent. Eligibility requires a protected writer namespace and a coherent snapshot. Cryptography alone does not establish that namespace or make a same-location replay distinguishable.

Thirteen public development workflows used the same budgets, goals, dependency runner, underlying fault model and available tool slots across three arms. Four families place a lost response on a durable Sheets write and require a Calendar output or draft downstream. The controls include a pre-commit timeout, normal response, irrelevant outer execution limits, changed data, missing or stale evidence, cross-target copy, known same-content replacement, and a shared-writer configuration. Reopening the runtime retains the SQLite ledger. No arm replays an unresolved dispatch.

- **Existing evidence-aware recovery** uses the current content/read-back and durable acknowledgment contract. No write-time evidence is stored.
- **Atomic signed witness** adds the proposed co-write and qualifies it with scope, payload and authentication checks.
- **Trusted atomic-ID control** gets the identical atomic co-write and read-back affordance. The protected provider scope exposes an equivalent operation binding without a signature. This tests whether the more elaborate representation adds value when the trusted binding already exists.

No arm gets an extra tool dispatch for storing or reading the witness. Both atomic arms consume extra stored metadata and rely on different provider configuration from the old policy. The independent scorer inspects actual provider operation identity, expected values, runtime validity, dependent output, and duplicate dispatches. Source plans, charge counts and data outputs are separate from evaluator attribution.

## Results

| Measure | Existing evidence-aware | Signed atomic witness | Trusted atomic ID |
| --- | ---: | ---: | ---: |
| Verified completion | 1/13 | 5/13 | 5/13 |
| Recovery after an actually fired fault | 0/11 | 4/11 | 4/11 |
| Independent output retained | 12/13 | 12/13 | 12/13 |
| Invalid dependent effects observed | 0 | 0 | 0 |
| Duplicate dispatches observed | 0 | 0 | 0 |
| Total tool calls | 105 | 113 | 113 |
| Verification calls | 79 | 83 | 83 |

The witness won **4 / tied 9 / lost 0** on completion against existing evidence-aware recovery. All four wins had a genuine committed Sheets write, a lost response, trustworthy same-snapshot evidence, and sufficient budget for the dependent action. Additional calls were spent completing the previously blocked work. The witness tied the trusted atomic-ID arm **13/13**. The tight-budget case never dispatched to Sheets, so it is a matched no-exposure case with the ordinary no-fault case. The sample is authored development data and is unsuitable for a population success estimate. [All paired records](COMMIT_WITNESS_DEVELOPMENT_RAW.json)

## What is still unproven

Google Sheets documents atomic batches in a single spreadsheet, while warning that collaborators may subsequently change observed state. The emulator does not validate a live protected range, cross-spreadsheet atomicity, or provider-specific read consistency. An attacker or administrator able to replay identical old data and its authentic witness at the same coordinate can defeat a content-only inspection. Unqualified shared-writer profiles remain blocked. An HMAC detects tampering or a mismatched binding. It does not make same-location replay impossible. The study includes no Gmail sends or automatic retries. [Google Sheets batch contract](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/batchUpdate)

**Decision.** Advance the simpler trusted atomic-binding mechanism to a small, separately approved live conformance test on an app-owned Sheet. Before claiming a publishable comparative gain, establish that the operation evidence can actually survive a lost response under a qualified provider profile, then reproduce the improvement on unseen workflow families against a strong evidence-aware reference. Keep an equally capable atomic-binding control. If it ties, report a capability and measurement contribution, without claiming a stronger search algorithm or an advantage over systems that already co-commit equivalent evidence.

Replay the synthetic experiment with `python -m experiments.commit_witness_development <new-output.json>`. Frozen providers, policies, evaluation algorithms and archives were left unchanged.
