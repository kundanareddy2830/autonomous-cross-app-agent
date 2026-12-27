# Final technical acceptance

**Autonomous Cross-Application Agents for Reliable Long-Horizon Task Execution**

**Verdict — PASS WITH LIMITATIONS.** The bounded, single-operator research prototype is technically complete for the evaluated local execution and recovery contract. Two required conditions for the wider deployment claim remain open. The current revision needs a fresh credentialed run to establish provider availability, and the independent horizon study needs external custody and authorization. Those gates are separate from the local prototype acceptance.

## 1. Checkout and test environment

The starting checkout was `codex/dynamic-local-product` at `c5da6c8c8775716fa04beab1c449c9ad0c407a5a`, tracking its matching origin branch at `github.com/kundanareddy2830/autonomous-cross-app-agent`. Both `FINAL_PROJECT_REPORT.md` and `tests/test_product_dynamic.py` had pre-existing, unstaged modifications. They remained in place for both suites. Their SHA-256 digests at inspection were respectively `eed7e7797c56716031e46e253eb5e5d7c8404befe68e1f870714fd40ab9cb3e3` and `feeb56a971b78d5f8485d612cf805a51a19508b9893eb764465c589c723519de`. Reproduction from Git alone omits the local dynamic-test edit.

The isolated local branch is `codex/final-engineering-acceptance`. Tested implementation commit `69084b52e93082b24190e730aad21a45e7d9aa25` contains only the checklist writer/read-back fix and its regression. The tests ran against those same working files immediately before committing. No push, PR merge, or CI run for this local branch occurred.

Windows 11 x64 build 26300, CPython 3.13.2, virtual environment `.venv`, pytest 8.3.5. The 32 checked pins across the base, product, Groq and automation requirements matched. `pip check` found no broken requirements. Key versions include Groq 1.7.0, Playwright 1.52.0, pywinauto 0.6.9, python-docx 1.2.0, python-pptx 1.0.2, openpyxl 3.1.5 and pypdf 7.3.0.

## 2. Regression evidence and defect

All new private evidence paths below are relative to `results/engineering-acceptance-20261227-085052/` unless otherwise stated. This directory is ignored by Git. Keep the evidence locally with the project archive.

| Check | Observed result |
|---|---|
| Initial sequential `.venv\Scripts\python.exe -m pytest -ra` | 562 passed, 0 failed, 2 skipped, 2 warnings in 320.95 s. See `pytest.txt`. |
| Focused product, authoring, provider and recovery selection | 96 passed, 1 deselected in 66.52 s. The subsequent full suite included the deselected case. See `focused.txt`. |
| Final unfiltered sequential `.venv\Scripts\python.exe -m pytest -ra` | **563 passed, 0 failed, 2 skipped, 2 warnings** in 340.74 s. 565 collected. See `pytest-final.txt`. |
| Skips | External pinned LIMBO repository unavailable in the test environment, and the Windows test user could not create a symlink. The two warnings print the development-study classifications and metrics. |

**Defect reproduced.** An existing Markdown checkbox received a second unchecked prefix, also visible in the historical Gemini checklist. The old read-back code accepted the duplicate. `backend/product/local_tools.py` now normalizes the outer list marker, retains checked and unchecked states, and accepts an exact legacy representation for digest-bound historical read-back. `tests/test_product_checklist_acceptance.py` checks the corrected rows, completion-state tampering and historical compatibility. This fix changes product Markdown rendering. No frozen research file, provider policy, archive or score was edited. No P0 safety defect or P1 failure of the required local flow remained in the tested scope.

## 3. Current end-to-end application

The documented Windows launcher `.\start.ps1 -Workspace <fresh-folder> -Port 8796` served the actual loopback application and capabilities in offline mode. The dynamic workflow used the documented recorded-model server option in a separate fresh folder. No planning output was represented as freshly inferred. The recorded proposal used the same graph validator, approval digest, product runtime, durable intents, adapters and download verification as configured planning.

The local request asked for an inventory profile, workbook, Word handoff, slide, PDF and reviewer checklist. Run `eb8b718a72a740f0b946302e86c3d591` rejected a deliberately wrong approval digest, accepted the exact proposed digest, then stopped at the post-dispatch boundary. The first process exited and a new process reopened the same workspace. Independent read-back reconciled the profile. The two dependent writers waited for their next approval, while three independent outputs became verified. A further advance preserved all six verified steps. Six distinct intents, six logical mutation charges, six matching disk receipts, and SQLite integrity OK. The workspace read-back showed no duplicated operation.

| Download | Independent checks on downloaded bytes and source transfer |
|---|---|
| profile.csv and workbook.xlsx | Input quantities 2 and 5. Exact profile columns and both rows. Two populated quantities, min 2, max 5, sum 7. Reopened workbook values and numeric types checked. |
| brief.docx | Shift handoff heading, both supplied inspection instructions, and the verified quantitative profile row. |
| deck.pptx | One slide with the requested title and both instructions in the body. |
| guide.pdf | One page with the exact guide heading and both source instructions in order. |
| review.md | One heading and two unique action rows. Neither row contained repeated checkbox prefixes. |

These checks used Office readers, pypdf, CSV and plain-text assertions separately from runtime task status. They establish content and simple layout structure on these fixtures. Pixel-level clipping and general factual accuracy were outside this check. The saved graph, records and outputs are under `first/`, including `independent-check.json`, the runtime and receipt databases, and `outputs/<run-id>/`. The harness is `fixture.py`. Synthetic input and recorded plans are explicit in the workspace.

An additional Windows Chrome run exercised the actual composer, local attachment selection, preview, approval, execution and browser download in recorded-model mode. The checklist matched the specified text and the downloaded digest matched its receipt. See `browser04/browser.json`, `browser04/verified.png` and `ui_run.py`. The earlier harness attempts are retained. They attempted to use a hidden mode selector, omitted attachment selection, or referenced an undefined harness variable. The browser acceptance used the default plan mode and explicitly selected the synthetic attachment.

## 4. Hosted planning and archived content

The server had no authorized model key available in the execution environment. Windows user and process key checks returned absent for the application, Gemini, Google API and Groq variables. No key, grant, source content or external write was requested from a provider during offline tests. There were **zero new hosted LLM requests**. The launcher defaults to Groq `openai/gpt-oss-20b` and permits Gemini `gemini-2.5-flash-lite` through Google's compatible chat endpoint. Settings can be overridden. Gemini uses JSON object output. Selected Groq workflow models use strict JSON Schema and have a bounded HTTP 400 correction path. Both go through local schema, tools, input and DAG validation before approval.

The offline injected transports checked both endpoint/model contracts against synthetic valid responses, malformed JSON, authentication failure, HTTP 429, timeout and connection failure. See `Gemini-offline.json` and `Groq-offline.json`. Groq SDK transport tests further cover output limits, redaction, redirect rejection and bounded fallback. The suite also covers graph validation and invalid or stale approval. A fresh invalid digest caused no dispatch in the six-task run. No real invalid credentials were submitted.

**The archived seven-task authoring run used Gemini.** The read-only model-plan event and both disclosure grants identify `hosted:gemini-3.1-flash-lite` and a Google model destination. Run `0db240cac93448b783e6d72ea633fe04` has 7/7 verified, seven distinct dispatch records, a post-dispatch pause and a recovered Word operation. All seven output digests matched receipt bytes and the separately retained copies. The Word report has five subject sections and the deck has five topic slides with two body bullets apiece. Both mention RFC 2606 and contain numbered references. The reserved-domain source includes the cited example-domain policy. Neither native file contains the literal IANA URL. Keep the retrieval receipt with the outputs when resolving [1]. The Excel schedule has four headers and three illustrative reviewer assignments. These represent sample rows, not provider facts. The historical checklist has four doubled markers. The historical files remain unchanged. This run provides evidence of successful execution and interrupted recovery with limitations on standalone citation traceability and checklist quality.

Groq `openai/gpt-oss-20b` was independently identified in the historical warehouse and stock runs (3/3 each), the integrated provider run (7/7), and the Gmail draft run (3/3). The earlier failed authoring run `02384465906841bcbeeb43da203d86cc` remains 3/7 with five intents and three receipts. Its discarded exception cannot be reconstructed. See `confirmed.txt`, `provider-ledgers.json`, `results/final-gemini-fixed/`, `results/final-success-evidence/`, and `results/final-live-authoring-retest/`. Historical provider attribution relies on saved application records and read-back evidence. It does not independently establish current service availability.

## 5. Recovery and execution safety

| Scenario | Evidence and decision |
|---|---|
| Normal execution, interrupted process, restart, repeated resume | The fresh six-task process and ledger test verified every output with six distinct operations. Tests also cover two HTTP restarts and no duplicate writes. |
| Lost post-commit acknowledgment | Independent effect and witness read-back allow continuation only with matching operation, target, payload and provider scope. The Google fault tests use simulated HTTP. The local process interruption used real file writes. |
| Pre-commit failure | A failed intent transaction rolls back the charge and claim. A source outage before dispatch can proceed after revalidation. An ambiguous failure after durable intent remains unresolved without sufficient proof. |
| Missing, stale or conflicting evidence | A missing or invalid witness blocks unsupported dependent work. Matching visible content alone cannot establish an unacknowledged Calendar insertion. The controller conservatively retains unresolved state. |
| Unrelated and relevant edits | Field-aware revalidation retains valid unaffected inputs, invalidates changed approved content and blocks dependent work when certification fails. |
| Exact approval, repeated restart, insufficient budget, intervention | Changed inputs require fresh review. Old approvals cannot be revived after restart. Insufficient verification reserve blocks dispatch. Unresolved dispatched actions remain locked against blind replay. |

Regression references include `tests/test_product_long_horizon.py`, `test_product_runtime.py`, `test_product_dynamic.py`, `test_google_live_product.py`, `test_commit_witness.py`, `test_verification.py` and `test_recovery.py`. Local file creation and receipt persistence are separate operations. A crash between them can require intervention. Provider-specific exclusive-writer and witness assumptions limit the duplicate-prevention guarantee.

## 6. Application integrations

| Integration | Current acceptance evidence and remaining boundaries |
|---|---|
| Local workspace and Office | Fresh API and Chrome execution with a recorded planner, real filesystem, SQLite, downloads and independent content checks. |
| Public website | Fresh real HTTPS retrieval using the product adapter for the public IANA reserved-domain page. Source URL, RFC 2606 and example.org were present. See `public-page-final.json`. |
| Drive, Sheets, Calendar | Historical Drive JSON read, operation-attributed Sheets update and conditional Calendar insert. The integrated run retained five hash-matched local receipts, seven verified steps and verified provider audit entries. The separate Google product read-back confirmed two intents, two writes and the Sheet-before-Calendar ordering. Current suite uses controlled responses. |
| Gmail | Historical single unsent draft and archived recipient, subject and body read-back. Sending and attachment integration have restricted automated coverage. Fresh sending was excluded. |
| Docs, Drive uploads, general Google access | Selected-file contracts and fixtures. Fresh native Doc export, Drive binary upload and mailbox state **NOT LIVE-VALIDATED**. OAuth and the exact synthetic resource and write approvals are prerequisites. |
| Browser and Windows | Fresh local Chrome pass. Historical Edge interaction and download receipts and scoped Windows receipts checked in read-only ledgers. A prior uncertain browser observation remains visible. New external form submits, desktop control and cross-origin transfers were excluded. |
| Search, voice and adaptive control | Offline contracts and bounded permissions tested. Fresh search, audio transcription and model-selected live desktop/browser continuation **NOT LIVE-VALIDATED**. |

Read-only evidence includes `results/google-product-live-01/FINAL-AUDIT.json`, `results/integrated-live-demo-01/repaired-preview/approved-execution-audit.json`, `results/backend-live-acceptance-01/final-acceptance-audit.json`, and `historical-operator-states.json`. Provider private content and credentials stay outside this report.

## 7. Research evidence and reporting boundaries

This checkout does not supply an unambiguous A/B1/B2/C/D legend. Use the archive names, populations and denominators below to identify studies. Audits read existing captures. No new benchmark was launched to replace a score. The complete regression suite also exercised public synthetic fixtures, with its explicit study warnings retained.

| Evidence | Read-only result |
|---|---|
| Historical held-out replacement | Rebuilt all 40 paired scores from 80 captures under the frozen manifest. The pair records and aggregate matched. P1 and B5 each completed 24/40, with 16 joint failures. The interrupted first campaign stays separate. H01 and H02 were previously exposed. |
| Published recovery components | Recomputed the 39 archived and 26 added rows. The byte hash linked to the earlier archive matched. PPAE 5/13, original-evidence LIMBO and Zhu controls 1/13 each, enhanced controls 5/13 each. Independent of the long-horizon rosters. |
| Frozen developer horizon | 519 checksums verified, including 128 capture files and 256 SQLite stores. The original journal and evaluator verified all 128 arms and reproduced the saved summary. PPAE and field-aware reference 17/32, whole-artifact 14/32, ordinary read-back 15/32. |
| Researcher synthetic 32 | Audit of 128 saved policy traces matched the saved summary. PPAE 16/32. Separate from the earlier frozen 32. |
| Researcher balanced 128 | 512 captures were audited and the saved summary matched. PPAE and field-aware reference 64/128 each, whole-artifact 48/128, ordinary read-back 64/128. Ordinary read-back had 96 eligible pairs and 32 asymmetric exposures. PPAE gained 32 eligible completions, with 32 ordinary-only completions in all-available sensitivity. Both denominators matter. |
| Continuation interventions | 384 audited captures, including 128 reused PPAE captures. PPAE 64/128, native target lookup 96/128, hidden attribution 32/128. Both contrasts matched 128 pairs. Stronger native lookup outperformed PPAE where the operation record survived witness faults. |

The existing developer study, Google conformance and live product manifests matched 519, 10 and 7 files respectively. Product, horizon final and horizon development package checks passed. The developer package and roster were compared directly against their saved configuration and the evaluator verified the captures. This did not issue a new freeze or authorization. Capture consistency and checksum validation cannot establish independent authorship, prove absence of selection bias, or guarantee that every historical provider claim is authentic. The demonstrable mechanism-level result depends on provider evidence. The equivalent reference tied. Report the observational and exposure limits in any publication.

Raw evidence remains in `results/heldout-v1-primary-v2/`, `results/horizon-developer-frozen-v1/`, `results/researcher-study-20261217-175509/`, `results/researcher-balanced-20261217-181537/`, `results/published-continuation-balanced-v1/`, and the two published comparison raw exports under `docs/`. Current audit logs are `review-log.txt`, `cohort.txt`, `balanced.txt`, and `continuation.txt`. The independent 32-assignment, four-arm reviewer study remains unexecuted. Its handoff is under `results/horizon-reviewer-handoff/`. No independent roster was opened or authored.

## 8. Disposition and reproduction

- **P0** — No observed unsafe mutation, broken research package or new integrity failure in the checks performed. Safety is scoped to supported provider contracts.
- **P1** — No unresolved failure in the required isolated local workflow or recovery checks. The first browser harness attempts needed a corrected file selection and test path. The completed browser run used the normal interface. The suite had zero failures.
- **P2** — Obtain a dedicated synthetic hosted session for the new revision if a fresh hosted demonstration is required. Confirm optional real provider paths under separate exact permissions. Supply the pinned official LIMBO checkout and a symlink-capable test account to cover the two optional skips. Review archival citation traceability before presentation. Technical acceptance does not certify the independent research claim.

Run from the project root in the existing virtual environment. Use fresh workspaces for further authorized local runs. Keep the original evidence read-only.

```powershell
.\.venv\Scripts\python.exe -m pytest -ra
.\start.ps1 -Port 8796 -Workspace results/fresh-offline-review
# Separate offline archive validation only
.\.venv\Scripts\python.exe -m experiments.researcher_cohort --audit-export results/researcher-study-20261217-175509/raw-captures.json
.\.venv\Scripts\python.exe -m experiments.researcher_balanced --audit-export results/researcher-balanced-20261217-181537/raw-captures.json
.\.venv\Scripts\python.exe -m experiments.published_continuation --balanced-export results/researcher-balanced-20261217-181537/raw-captures.json --audit results/published-continuation-balanced-v1
```

The local evidence directory includes `fixture.py`, `ui_run.py`, `review.py`, `confirm.py`, individual artifact hashes, ledgers, and both complete suite logs. The 63-entry inventory `validation.sha256` has SHA-256 `0de18d811144499c52c7fa3038ae5a00b15ae7703aeedc0dc1ab01e2e7d8e939`. It covers the validation directory's top-level files and selected application sessions at checkpoint time. Early diagnostic attempts are retained. Final results use the passing logs and explicit independent checks. The raw application files remain private and outside Git.
