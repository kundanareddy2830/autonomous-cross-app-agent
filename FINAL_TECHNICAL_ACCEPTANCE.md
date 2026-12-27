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

## 9. Technical closure on integrated main

**Local product acceptance passed. External acceptance remains partial.** The exact integrated code and acceptance record are at `b7f3690be9e39bd21907aecc9fd2ec73a6a62c93`. A clean linked checkout fast-forwarded local main from `c5da6c8c8775716fa04beab1c449c9ad0c407a5a` to that checkpoint. The only subsequent change in this handoff is this report. Use `git log -1 --format=%H main -- FINAL_TECHNICAL_ACCEPTANCE.md` for the enclosing report commit. The original checkout retained both unstaged files with the section 1 digests. The complete outgoing path list is `FINAL_TECHNICAL_ACCEPTANCE.md`, `backend/product/local_tools.py`, `tests/test_product_checklist_acceptance.py`. No results, grants, keys, or unrelated edits are included.

**GitHub is pending approval.** The last read of remote main and codex/dynamic-local-product returned the starting revision. Proposed action after owner approval is a normal fast-forward `git push origin main:main` from the reviewed local main. Check the remote tip again first and stop on divergence. No force, PR merge, update to the stacked product branch, or new hosted CI result is implied.

The clean checkout passed **45 tests, zero failures** in 34.57 seconds using `python -m pytest -q tests/test_product_checklist_acceptance.py tests/test_product_dynamic.py tests/test_product_runtime.py tests/test_horizon_final_study.py`. These overlap the previous suite. The only product defect fixed in this integration was the duplicate checkbox in section 2. No additional runtime edits were needed. New local logs are under `results/technical-closure-b7f3690-v1/` and excluded from the push.

### Live checks and approval boundary

| Contract | Disposition | Evidence or missing condition |
|---|---|---|
| Gemini, Groq | NOT LIVE-VALIDATED this pass, separately | No accessible configured key or listening provider session. Zero new requests to either service. Tokens, latency and dependent artifacts unavailable. Prior records in section 4 remain historical. |
| Chrome navigation and extraction | PASS, fresh | Product BrowserTool opened the public IANA reserved-domains page. Both RFC 2606 and example.org were present. Independent read-only retrieval from the earlier acceptance agrees on both facts. Text digest and observation are in browser.txt. |
| Browser download | PASS, historical | Verified Edge receipt and earlier Chrome checklist download with independent digest comparison. No new file transfer to another site. |
| Browser upload and external form submission | NOT LIVE-VALIDATED | A target, exact request and separate approval are needed. The earlier uncertain observation stays unresolved. |
| Windows Notepad | PASS on isolated retry | First launch returned ConnectionError. The next attempt used a separately acquired, trusted empty editor. The set and separate inspect digests matched, clear returned the empty digest, and only the empty test window closed. See desktop.txt and desktop-isolated.txt. Initial acquisition remains a reliability limitation. |
| Drive source read, Sheets witness, Calendar insert | PASS, historical only | Prior audit and saved evidence in section 6. All 10 pilot and 7 product checksum entries matched, including four pilot references in the preparation folder. Provider state today is unconfirmed. |
| Drive binary upload and native Docs import/export | NOT LIVE-VALIDATED | Require a dedicated file grant, private destination and approval for each new object. |
| Gmail draft and read-back | PASS, historical only | Prior unsent draft audit only. No fresh mailbox access. |
| Gmail send and attachment import | NOT LIVE-VALIDATED | No approved recipient, message or synthetic attachment selected. No send or mailbox action performed. |

For fresh planning, in two local PowerShell windows run the following from the repository root with unused paths. Enter the respective keys only into the masked prompts. The launcher binds the budget to each local server. Use a synthetic CSV with item and quantity columns, profile it, then export the profile to a workbook. Retain the plan event, metering, verified tool ledger and independently reopened cell values. A schema rejection or provider error consumes the request and stays in evidence.

~~~powershell
.\start.ps1 -Dynamic -LLMProvider Gemini -LLMModel gemini-2.5-flash-lite -PlanLimit 1 -Port 8796 -Workspace results/closure-gemini-01
.\start.ps1 -Dynamic -LLMProvider Groq -LLMModel openai/gpt-oss-20b -PlanLimit 1 -Port 8797 -Workspace results/closure-groq-01
~~~

For the remaining provider checks, connect the dedicated test account locally. Select an empty private Drive folder, a synthetic native Doc, and a controlled test inbox. Before any write, present the exact IDs, filenames, bytes and digests, draft body, single recipient, and form origin and request for approval. Use a fresh synthetic message and leave the historical draft and prior Google targets untouched. Keep ambiguous actions blocked until independent read-back. The reviewer study requires separate custody regardless of integration status.

### Independent study disposition

The public handoff in `results/horizon-reviewer-handoff/START_HERE.md` identifies `bebbe8f1aa322daf0a595a99c18999bc7536f406`. A clean detached checkout passed `python -m experiments.horizon_final_study --verify-package` and `--public-self-check <fresh-directory>`. The handoff manifest matched the frozen package and its protocol hash matched the supplied document.

- Package SHA-256 `54daa5f728bb0fcc04c370cd6576da42989723f1390b06b3430ab3d3e5ac270a`
- Protocol SHA-256 `c97eb499cce08cbd9362dee0e0051d174f295b8dfa51fc60de0fdac9e4ab3afe`
- Reviewer ZIP SHA-256 `24d14f3ba01fddad93d5280d9de6afd285ba5819ac4daecd5e93baea9b1bd186`

One public synthetic after-commit diagnostic produced **4/4 captures**. A second offline pass of verify_results reconstructed its configuration and reproduced the saved summary exactly. See package.txt, public-smoke/, public.txt and rescore.txt. The archived 63 acceptance, 519 developer, and 3 continuation inventory entries also matched. The Google pilot inventory references its adjacent preparation folder for four records. All ten digests matched within the results tree. See recheck.txt and archives-detail.txt.

**Independent executions 0 of 128 planned.** No independently attested freeze, post-freeze sealed roster digest, private custody record or authenticated execution grant was supplied. Independence, absence of development exposure and provenance cannot be inferred from a checksum. No withheld cases were accessed. Eligible pairs, exposure, outcomes and paired differences remain unmeasured. The existing four studies are preserved.

The independent reviewer must verify the pinned package before authoring, privately seal two assignments per family and size cell outside the implementation workspace, and retain the original bytes and custody record. The owner must separately authorize the exact revision, package, roster digest and fresh output path. The reviewer runs the handoff's execution command once and its verification command on the same evidence, retains the raw journal and supplies a permitted aggregate with exclusions and safety outcomes. Keep private cases outside the development team.

**Verdict.** No new critical local defect was observed. The hosted, Google and browser permission gaps block full integration certification. Independent custody blocks the independent research claim. Neither affects the archived scores. The bounded local prototype remains accepted with the earlier recovery limitations.

## 10. Live closure follow-up

This section supersedes the pending synchronization and credential availability statements in section 9. A read-only GitHub check found local main and remote main identical at `f64bb7aaa913f1c2487cc631519cf16e6e9b1798`. No second push or regression suite. The local report update is separate from the synchronized checkpoint. The evidence directory for this section is `results/technical-closure-b7f3690-v1/` (ignored). Operator credentials were entered locally. Subsequent model and integration results appear in section 11. Only a synthetic stock file and its planning objective were used.

| Provider | Model configured or recorded | Preview seconds | Outcome | Reported usage | Local record |
|---|---|---:|---|---|---|
| Gemini | gemini-2.5-flash-lite | 1.581 | FAIL. Local HTTP 502 provider_unavailable. Upstream status 404. | "unavailable" | gemini-live-02.json |
| Gemini | gemini-2.5-flash-lite | 1.429 | FAIL. Local HTTP 502 provider_unavailable. Upstream status unavailable. | "unavailable" | gemini-live.json |
| Groq | openai/gpt-oss-20b | 3.303 | FAIL. Local HTTP 502 provider_unavailable. Upstream status unavailable. | "unavailable" | groq-live.json |

The initial two sessions had a one-request budget. The product counts a request before invoking the upstream adapter, so an attempted correction after an invalid response can surface a local unavailable error. The initial Gemini diagnostic omitted upstream status. The first Groq error had no upstream status. Neither initial error establishes bad credentials. The second Gemini HTTP 404 is attributable to its upstream request. It does not identify a specific cause such as a retired model or project restriction. Preliminary planning failures produced no approved workflow or output. No tokens were inferred from billing estimates.

**Browser.** A real Chrome product-adapter download through a dedicated laptop-only HTTPS receiver with injected loopback transport matched all 599 synthetic PDF bytes, SHA-256 `cb83648857a08bbfe6bab54e2b413ce23379e9951ab0331db28dcbf8443e0ee8`. A strict PDF reader independently recovered the single expected line. See loopback-read.json. An initial diagnostic harness connection-manager error occurred before the GET succeeded. This validates the controlled browser download path. Public networking for this receiver was excluded. File submission and form submission still require separate opt-in. Neither was attempted.

**Google.** Dedicated local profile, OAuth client and witness files were present. Read-only connection checks follow in section 11. Section 9 remains the integration matrix for historical read-back and previously unverified paths. Native Docs support covers granted document text extraction and export to PDF or DOCX through Drive. The current Gmail draft creator produces a single plain-text message. An attachment import needs a separate synthetic inbound fixture. Sending a draft does not supply that fixture. No mailbox send, Google upload, form submission, cleanup or historical target replacement occurred.

**Independent reviewer handoff.** The original public ZIP was copied to `reviewer/reviewer-handoff.zip`. All five ZIP entries matched the public handoff files byte for byte. Their inventory is `reviewer/SHA256SUMS.txt`. The pinned package, protocol and ZIP digest match section 9. Give the ZIP and separately transmitted SHA-256 `24d14f3ba01fddad93d5280d9de6afd285ba5819ac4daecd5e93baea9b1bd186` to the independent reviewer, who follows START_HERE.md. Reviewer-held custody, independent authorship after freeze and a separate authenticated owner approval are outstanding. No private roster or execution record was created, and no independent results can be inferred. Planned 32 assignments times four arms remain unexecuted. Public diagnostics and previously reported researcher-controlled studies retain their original classifications.

## 11. Gemini live acceptance and integration read-back

**Gemini PASS for the requested AI-provider gate.** This update supersedes the provider requirement and pending read statuses in sections 1–10. Gemini is the sole required AI provider. Groq is optional. No further Groq requests or changes were made. Runtime and product adapter code are the synchronized main checkpoint `f64bb7aaa913f1c2487cc631519cf16e6e9b1798`. Only local validation aids and this report were updated. No Git push or repeated regression suite.

### Gemini diagnosis

- The application's HTTP 502 wraps a planner error. The prior first failure retained no Google HTTP detail. The planner can request a second corrective generation, but the one-call limiter returns unavailable when exhausted. A bad upstream HTTP response can also map to that category. The historical evidence cannot distinguish them. First failure retained in gemini-live.json.
- The next preview preserved an **upstream HTTP 404** for the configured 2.5 Flash-Lite request (gemini-live-02.json). This is distinct from a local route failure. One later account discovery attempt returned 401 and 400 before generation. With the working credential both catalogs subsequently listed 2.5 Flash-Lite. Its historical 404 cannot be uniquely attributed to retirement, region, credential restrictions or the request body. A listing alone does not guarantee chat completion access. Early unsuccessful attempt records remain separate.
- Native generation-capable catalog and OpenAI-compatible model list both returned HTTP 200 on the working session and listed **gemini-3.5-flash-lite**. A first catalog-only checkpoint missed the input directory and stopped locally before inference. The validation helper then initialized it as the application launcher does. The one new hosted workflow validated on the first attempt, with no canned reply, no extra synthesis and no fallback generation. Keys were entered locally and masked. Provider diagnostics retain model metadata and sanitized errors. The ledger retains the synthetic objective and validated task proposal. [Google model reference](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) and [compatibility API](https://ai.google.dev/gemini-api/docs/openai).

### Workflow, recovery and independent checks

This was a direct production backend run with a constrained synthetic objective, hosted planner and real local adapters. It verifies a prompted tool chain. It does not estimate unconstrained natural-language planning quality or validate a new frontend or remote write. Only the file schema and objective were needed for planning. The input was synthetic and calculations ran locally.

| Evidence | Fresh measured outcome |
|---|---|
| Hosted plan | `gemini-3.5-flash-lite`, one validated two-task graph, one generation, 1.758 s measured planning latency. Reported 2048 input + 103 output = 2151 tokens. |
| Execution | Run `a1b7646f73c346d0943f53e3cf0bccc6`. CSV column profile → dependent Excel workbook. Two separate digest-bound, local-only grants. Two of two tasks verified. No outstanding deterministic goal-check failures. |
| Recovery | Actual runtime interruption hook after local file and receipt commit and before acknowledgment. One intent, one receipt at shutdown. The first Python process exited. A new process without model access recovered the CSV by read-back. The dependent write required a fresh stage grant. The original file retained its modification time and exact digest. This is a controlled post-commit interruption; ungraceful power loss and remote effects were outside this run. |
| Durable accounting | 26 ordered events, two unique intents, two unique mutation charges, two receipts, 7 verification charges. Both SQLite integrity checks passed. Zero duplicate dispatches or receipts observed. |
| Independent output verification | Product download bytes, disk bytes and receipt digests agreed. The CSV and Excel rows matched the source. Three numeric entries, minimum 3, maximum 12 and sum 23. The independent checker reopened SQLite read-only, recalculated values from source, decoded workbook ZIP/XML directly and checked for formulas. |
| Audit transparency | The first harness incorrectly compared an event-enriched run object with a snapshot. The product stores events separately. This assertion failed after execution. Separate snapshot and event comparisons then matched. The preliminary record is retained. The independent checker used the charged operation and acknowledgment target fields according to their distinct schemas. No workflow stage was repeated to repair a checking error. |

| Output | SHA-256 |
|---|---|
| profile.csv | c1bffde96b5bcbf1adc51880ed281f62812570adbdea1c8f6390315532e6fd0c |
| export-excel.xlsx | 806fc1cdd658d8b1185a7dfd1be8d77a2569c25c989f10cba187a2358f788e37 |

Local evidence under `results/technical-closure-b7f3690-v1/gemini-session-25b9d0d2df1b/` includes before-restart.json, acceptance.json, verified.json, independent-readback.json, dynamic-runtime.sqlite, dynamic-artifacts.sqlite, inputs/stock.csv and outputs/a1b7646f73c346d0943f53e3cf0bccc6/. The local inventory `live-acceptance.sha256` in the parent directory covers 24 files. Its SHA-256 is `a006a82baca0032a5c932a8d225aa42af21df9e244c7e41491155d4b024f5eda`. Do not publish private workspaces or OAuth material.

### Remaining live integrations

| Integration | Live classification for this pass |
|---|---|
| Google OAuth and Drive | PASS. Human-approved read-only preflight, profile bound to expected subject and dedicated account, selected file ownership and synthetic data independently matched. |
| Sheets | PASS on fresh GET of the historical row and qualified witness. No repeat write. |
| Calendar | PASS on fresh owner and configured event read-back, confirmed schedule and no attendees. No event creation repeated. |
| Native Google Docs | BLOCKED. A restricted fixture check stopped with ValueError. A uniquely granted synthetic native document and successful text/PDF/DOCX comparison were not established. |
| Gmail | BLOCKED for attachment import. The restricted test-message selection did not pass its assertion. This is separate from the historically verified draft. The plain text draft tool cannot add an attachment. Draft creation and sending were not retried. |
| Drive binary upload and Gmail sending | NOT EXECUTED. The second interactive session was skipped at the connection gate. No permission for a fresh upload, draft, send, delete or new resource mutation was inferred. |
| Controlled browser | The existing controlled download remains verified. No positive opt-in for form POST or file upload. No receiver dispatch for those actions. |

See google-preflight.json and connected-271-sanitized.json. OAuth included write-capable scopes. Only the approved read checks were used on provider resources. Any new Drive object, Gmail draft and send require individual operator approval with a precise target and payload, single dispatch and read-back. Ordinary text callbacks, an accepted login and a model acknowledgment cannot substitute for the corresponding result. Section 10's independent reviewer handoff stays separate. No independent case was accessed or executed.

**Technical verdict.** The Gemini live AI gate and the previously accepted local PPAE recovery scope pass. Fresh Google source, witnessed row and event reads passed. Complete external integration certification and independent research validation remain open. No new critical product defect was identified. Archived benchmark results, approved mechanisms, research packages and historical run records remain unchanged.


## 12. Internal Held-Out Evaluation and final technical closure

This section updates the live statuses in sections 9–11. The bounded runtime and all requested Google actions passed within the scopes below. **Local engineering acceptance: PASS. Internal evaluation finalized with one missing capture.** All 512 scheduled slots remain in the inventory.

### Provenance and capture coverage

- Tested HEAD and locally recorded origin/main: `f64bb7aaa913f1c2487cc631519cf16e6e9b1798`. Windows-11-10.0.26300-SP0, AMD64, CPython 3.13.2, SQLite 3.45.3, horizon-eval-v2. Source hashes, dependencies, provider and arm contracts are in `conditions.json`. The test harness and this report are local additions. All paths below are relative to `results/final-internal-closure-v1/`.
- Internal Held-Out Evaluation, researcher-controlled. Implementation-side generation after controller development, seed 2712026, frozen 2026-12-27T12:53:03.630287+00:00. No external authorship or seal. The check covered 43 known assignments and 128 distinct new ordered application/dependency signatures. Related concepts and fault categories recur. No claim about inaccessible cases. No protected assignments used.
- Four families × 3, 6, 12 and 20 tasks × eight cases per cell. The fixed roster contains initial states, grant-bound outputs, graph, fault schedule and full-goal criteria. All arms had identical assignments, charges, permissions, simulator and 400-call ceiling. This offline SQLite experiment generated no real cloud effects. Preflight manifest type differences were resolved via canonical comparison before dispatch. The corrected public fixture inventory preceded execution. See SPEC.md, freeze.json and launch-verified.log.
- All 128 cases started across the four arms. **511/512 scored** (127 complete four-arm sets). The original worker stopped after 112 completed captures during PPAE `028-0`, assignment `dev-ihv1-025` (reporting, 20 tasks, before-dispatch fault scheduled). The saved partial effects log contains 19 attempts and 19 commits. No terminal capture exists. The cause of termination is unconfirmed. The original databases, journal and effects log remain under executions/028-0/. No replay, imputation or safety clearance of this slot. The supplemental lock continuation-freeze.json fixed the remaining 399 untouched slots before continuation. This split execution deviates from a single uninterrupted study. No complete final-study certificate was issued.
- Frozen scoring and independent provider-state checks finished 2026-12-27T15:08:41.029945+00:00. All 511 recorded captures matched their journal digests, identities and recomputed scores. The audit checked SQLite integrity, expected content from source bindings, operation attribution, charges and terminal certificates. Completion requires every required task physically correct and certified. Recovery uses fired cases only. Retention counts reverified eligible work without redispatch. Positive field precision does not measure recall. Uncertain runs and unsuccessful recoveries overlap. The safety counts exclude the interrupted capture.

| Arm | Workflow | Tasks | Fault recovery | Retained | Failed recovery | Intervention runs | Uncertain runs | Unresolved faults |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ppae | 79/127 (62.20%) | 946/1292 (73.22%) | 63/111 (56.76%) | 304/320 (95.00%) | 48 | 48 | 32 | 32 |
| field-aware-reference | 80/128 (62.50%) | 966/1312 (73.63%) | 64/112 (57.14%) | 304/320 (95.00%) | 48 | 48 | 32 | 32 |
| whole-artifact | 64/128 (50.00%) | 802/1312 (61.13%) | 48/112 (42.86%) | 218/320 (68.12%) | 64 | 64 | 32 | 32 |
| ordinary-readback | 64/128 (50.00%) | 875/1312 (66.69%) | 48/112 (42.86%) | 320/320 (100.00%) | 64 | 64 | 48 | 48 |

| Arm | Correct positive field claims | Verification / total calls | Attempts / commits | Calls/run | Unsafe attempts / effects | Duplicate dispatches / commits |
| --- | --- | --- | --- | --- | --- | --- |
| ppae | 5205/5205 (100.00%) | 7206 / 8270 | 1064 / 1048 | 65.12 | 0 / 0 | 0 / 0 |
| field-aware-reference | 5304/5304 (100.00%) | 7438 / 8522 | 1084 / 1068 | 66.58 | 0 / 0 | 0 / 0 |
| whole-artifact | 4181/4181 (100.00%) | 6962 / 7968 | 1006 / 990 | 62.25 | 0 / 0 | 0 / 0 |
| ordinary-readback | 4828/4828 (100.00%) | 6677 / 7686 | 1009 / 993 | 60.05 | 0 / 0 | 0 / 0 |

The field-aware reference shares field scope and operation-bound evidence with PPAE. Whole-artifact broadens invalidation with the same witness. Ordinary readback uses field scope and content plus acknowledgment. Each pair has equal weight. Matching requires equal observed exposure or both clean. The sensitivity analysis includes asymmetric exposure. Each comparison has one unavailable pair.

| Comparator | Subset | Pairs | Both | PPAE only | Other only | Neither | PPAE minus other |
| --- | --- | --- | --- | --- | --- | --- | --- |
| field-aware-reference | Matched | 127 | 79 | 0 | 0 | 48 | +0.00 pp |
| field-aware-reference | All captured | 127 | 79 | 0 | 0 | 48 | +0.00 pp |
| whole-artifact | Matched | 127 | 63 | 16 | 0 | 48 | +12.60 pp |
| whole-artifact | All captured | 127 | 63 | 16 | 0 | 48 | +12.60 pp |
| ordinary-readback | Matched | 111 | 47 | 32 | 0 | 32 | +28.83 pp |
| ordinary-readback | All captured | 127 | 47 | 32 | 16 | 32 | +12.60 pp |

All 16 asymmetric ordinary-readback pairs favored ordinary readback. The field-aware control tied on every available completion outcome. Ordinary readback retained more eligible work. No general superiority, causal horizon effect or independent validation follows. The missing PPAE outcome bounds its assigned-case completion at 79–80 of 128. Historical studies keep their own denominators.

| PPAE stratum | Level | Verified / available | Uncertain runs |
| --- | --- | --- | --- |
| family | coordination | 20/32 (62.50%) | 8 |
| family | inventory | 20/32 (62.50%) | 8 |
| family | onboarding | 20/32 (62.50%) | 8 |
| family | reporting | 19/31 (61.29%) | 8 |
| tasks | 3 | 20/32 (62.50%) | 8 |
| tasks | 6 | 20/32 (62.50%) | 8 |
| tasks | 12 | 20/32 (62.50%) | 8 |
| tasks | 20 | 19/31 (61.29%) | 8 |
| fault | after-commit | 16/16 (100.00%) | 0 |
| fault | before-commit | 0/16 (0.00%) | 16 |
| fault | before-dispatch | 15/15 (100.00%) | 0 |
| fault | clean | 16/16 (100.00%) | 0 |
| fault | conflicting-witness | 0/8 (0.00%) | 8 |
| fault | interrupted | 16/16 (100.00%) | 0 |
| fault | missing-witness | 0/8 (0.00%) | 8 |
| fault | relevant-edit | 0/16 (0.00%) | 0 |
| fault | unrelated-edit | 16/16 (100.00%) | 0 |

### Provider and browser closure

| Check | Evidence and disposition |
|---|---|
| Gemini and restart | PASS. Section 11 records the hosted graph, two verified outputs, independent checks and no duplicate dispatch. Reused existing evidence. |
| Drive | PASS for the dedicated source read and one binary upload. Run `0afab675f58e4631aae975398407868f`, 2026-12-27T15:08:28.549849+00:00. Product verification, one acknowledged durable operation, matching provider identity and independent media GET matching all 599 bytes of closure.pdf. SHA-256 `cb83648857a08bbfe6bab54e2b413ce23379e9951ab0331db28dcbf8443e0ee8`. |
| Drive text | PASS. The original acceptance helper supplied the payload key content instead of the required text argument. Reproduced the rejection and validated the correction offline. One dispatch with the corrected fixture and exact independent UTF-8 read-back. The binary action was excluded. |
| Docs | PASS for native text reading and PDF and DOCX export. A synthetic owned native document was prepared by Drive import. Verified metadata and recovered the source line separately from native text and both exported formats. Fixture import exercises the reader, without establishing general native editing. |
| Sheets | PASS. Exclusive control confirmed, empty A271:C271 checked before dispatch. One atomic write, exact label and integer 271 read-back plus authenticated operation witness in C. Sole-writer qualification remains necessary. |
| Calendar | PASS at product adapter level. One confirmed event at the reserved identity on the dedicated secondary calendar, 18 February 2030, 03:00–03:15 UTC, no guests or notifications. Independent GET matched title, ID and both times. Used the existing create and matches adapter with a durable local reservation to retain the approved ID. This check did not exercise a fresh dynamic Calendar runtime ledger. |
| Gmail | PASS. One verified plain draft was sent once only to the same dedicated mailbox. Provider Sent copy checked by ID, SENT label, recipient, subject, body and absence of other recipients. A different unsent draft supplied the PDF. Gmail attachment ID retrieval and local binary import matched all 599 bytes and the original PDF digest. No second send. Fixture creation is distinct from the attachment reader. |
| Browser | PASS. Chrome via loopback-only TLS receiver. One POST each, HTTP 200, Accepted 271. Server verified tag=closure271 and file field file, closure.pdf, 599 bytes with the same hash as Drive. No public submission. See loopback-form.json and loopback-upload.json. |
| Regression | PASS on preserved evidence in sections 2 and 9. 563 passed, 2 skipped and 45 post-integration checks passed. No runtime edits or repeat suite. |

The first owner session is preserved in google-results.json and workspace-closure/. The operator selected the actions locally. After the text binding failure, automated approval review blocked further writes pending an explicit chat confirmation. The owner then approved seven specific remaining actions and confirmed sole control. A fresh account-bound consent session completed without replaying the binary upload. See approved-results.json, workspace-approved/ and verify_approved.py. The account and destination identifiers stay private. The approved fixtures remain in place.

Five operations used the dynamic runtime (Drive binary, Drive text, Sheets, draft and send). Read-only SQLite checks confirmed one provider intent, one runtime intent, one acknowledged operation and one mutation charge per operation. No ambiguous retry. The Calendar action used the underlying provider adapter. The native Doc and unsent attachment draft were fixture creation operations with subsequent product imports. Separate read-back by the same operator establishes provider observations, not third-party replication or proof of end delivery to an outside recipient.

| Action | Local run or evidence | Recorded UTC |
|---|---|---|
| TEXT | run `653183e424584bbb9137e60d9792386c` | 2026-12-27T15:25:35.083173+00:00 |
| DOC | approved-results.json / DOC | 2026-12-27T15:26:01.823880+00:00 |
| SHEET | run `5bae893649f846e1bf3caf89de0c8fa8` | 2026-12-27T15:26:06.974805+00:00 |
| EVENT | approved-results.json / EVENT | 2026-12-27T15:26:24.014612+00:00 |
| ATTACH | approved-results.json / ATTACH | 2026-12-27T15:26:28.648371+00:00 |
| DRAFT | run `e550cbbd346448ee970f1d1565381338` | 2026-12-27T15:26:28.772702+00:00 |
| SEND | run `2659cb5c9de0476bab54e6900e479d15` | 2026-12-27T15:26:35.849379+00:00 |

Exported document hashes (SHA-256)

- `closure.docx` — `5120aa746b4351111e47aa1524d8ac61ca3b77ad91cbad6e1581e63b2df9b4e1`
- `doc-export.pdf` — `5668796287ea8eb280090a7f6df49acc86a5e65ddff4cc73207ddc2e097d5135`

Approval-bound local results SHA-256 `37ea91b0a2130976b3263d5e6663bcc9959d07ed80b7c11b85d3fe090cc62251`. The original blocked operator attempt is retained separately. No credentials, account addresses, resource IDs or message IDs are needed in this report.

### Evidence and verification

- Roster file SHA-256 `c0c80dfd8ce0fc977641c443cc7e4793e58db4291521bc99093fc481a2d68f11`. Freeze file `676df37ddacb4b5d7981a35efa3854a5d0b7084f37a95cb75289114b383ac542`. Supplemental lock `9eb7d2363a033ad0cd0379d2c94c86ddb5e026cfe5f70201e9cd2bf13adf9894`.
- Use run-inventory.csv for all slots, arm-captures.csv for observations, failed.csv for unsuccessful completions, strata.csv for family/size/fault, pairs.csv for eligibility, totals.csv and rescore.json for aggregates. Raw effects, SQLite and captures are under executions/ and remaining/. The original partial journal is included.
- Offline archive [internal-evidence.zip](results/final-internal-closure-v1/internal-evidence.zip), SHA-256 `cda768d809b9c6a2aa33569f3421dae35f60b234bd20bc37e3df60cf51f73cfc`. Contains synthetic captures, frozen inputs, scoring scripts and internal.sha256. Private Workspace records remain local. To audit in an isolated copy of the pinned checkout, extract into the original relative directory without overwriting evidence. Validate internal.sha256 and use combine.assess() from that directory on the Python path at repository root. The scorer adapter writes exclusive fresh files. Avoid launching the study or replaying provider scripts.
- The versioned private inventory local-v2.sha256 covers the saved evidence including both Workspace sessions by digest. local.sha256 preserves the earlier inventory. Keep private databases, exports and operator receipts local. No archived benchmark, production implementation or frozen comparator changed. The operator argument defect was corrected locally. No critical runtime defect was established. The single capture gap is final under the frozen no-retry rule.

## 13. Final acceptance decision

**Core project complete: YES. Internal evaluation finalized: YES, with one missing execution. Published comparisons documented: YES. Critical implementation defects remaining: none demonstrated within the accepted scope.**

This decision supersedes prior pending verdicts. Local acceptance covers the bounded product, live Gemini workflow, approved Google operations and controlled Windows/browser checks in sections 9–12. It does not certify unrestricted automation, production reliability, or an independently sealed study. The 563 passing tests, two skips and 45 overlapping integration checks are prior records. No controller changes or repeat tests were necessary.

### Disposition of the interrupted execution

This **researcher-controlled internal evaluation** started 512 unique case–arm slots over 128 cases. The inventory contains 511 hash-matched scored captures and one infrastructure interruption, giving 127 complete four-arm sets. The three other arms on the affected case remain in their individual denominators. Section 12 contains the complete tables and exposure sensitivity.

- Case `dev-ihv1-025`, slot `028-0`, PPAE run `e6f5d85aedc6436ebaf875aeb905942d`. The last coordinator entry was a start. The worker disappeared before capture. No logged exception establishes why. The scheduled before-dispatch injection concerned the first task. It cannot explain process termination from this evidence.
- Original partial files were checked against the supplemental freeze. Read-only inspection of the prior SQLite recovery copy found 538 durable events. Event 537 verified `unit-25-16`; event 538 charged verification against `unit-25-17`. The snapshot retained 17 verified and three pending tasks, 151 calls left after 230 verification and 19 mutation charges. The original rollback journal is preserved.
- All 19 persisted intents matched simulator operation IDs and payloads in the provider database. **The nineteenth action committed** (Gmail draft `unit-25-18`). The twentieth (Calendar `unit-25-19`) had neither an intent nor an object. These were simulator effects. The last two committed actions still lacked terminal verification in the saved runtime snapshot. No duplicate or unsafe action was indicated by partial inspection. The partial record receives no terminal safety certificate.
- Reconciliation can identify those effects. The frozen driver starts a new preview and keeps exposure history, approval stages and observation counters in memory. It has no supported process-resume entry point restoring that exact trial. A new preview could issue fresh operation identities. SPEC.md prohibits infrastructure retries. The supplemental freeze covered only never-started slots. No restart, replacement, protocol change or invented endpoint. The missing slot is excluded under the scorer's infrastructure rule. It is neither one of the 48 observed PPAE noncompletions nor a success. A missing arm limits coverage without invalidating the implementation.

### Comparisons already on record

Within each cohort, wins/ties/losses are from PPAE's perspective. Completion requires verified goal satisfaction. Recovery denominators count fired faults. No historical execution was repeated.

**13 development workflows.** [Primary component comparison](docs/PUBLISHED_PRIMARY_COMPARISON.md) and [matched evidence controls](docs/PUBLISHED_RECOVERY_COMPARISON.md). PPAE completed 5/13 (38.46%), recovered 4/11 and used 113 calls including 83 verification calls.

| Component | Ordinary evidence: completion, recovery, PPAE W/T/L | Same operation witness as PPAE: completion, recovery, PPAE W/T/L |
|---|---|---|
| LIMBO official OutcomeGuard component, unmodified upstream guard in the shared executor | 1/13, 0/11, 4/9/0 | 5/13, 4/11, 0/13/0 |
| Zhu verify–wait adaptation, informative queries under the available provider contract | 1/13, 0/11, 4/9/0 | 5/13, 4/11, 0/13/0 |

Each ordinary control used 105 calls including 79 verification calls. Both enhanced controls used 113 including 83. Each arm preserved 12/13 independent work opportunities. Zero observed invalid dependent effects or duplicate dispatches. The 30.77 percentage-point difference disappeared when evidence was matched. The four extra completions concerned lost acknowledgments and sufficient remaining execution budget.

**Earlier balanced 128, separate from section 12.** [Continuation comparisons](docs/PUBLISHED_CONTINUATION_COMPARISON.md). The same 128 archived PPAE observations serve both contrasts. The three arms recorded zero unsafe attempts, unsafe effects, duplicate dispatches and duplicate commits.

| Evidence condition | Completed | Recovered | Retained | Calls / verification | PPAE W/T/L |
|---|---:|---:|---:|---:|---:|
| PPAE, strong evidence | 64/128 (50%) | 48/112 | 388/420 | 10,006 / 8,830 | Reference |
| Xu-inspired target reconciliation | 96/128 (75%) | 80/112 | 420/420 | 10,026 / 8,796 | 0/96/32 |
| Wang-inspired Safe Continuation, hidden attribution | 32/128 (25%) | 16/112 | 388/420 | 9,822 / 8,700 | 32/96/0 |

The Xu-inspired adaptation could still consult a native operation record in 32 missing or conflicting witness cases. It outperformed PPAE by 25 points. The Wang-inspired evidence intervention withheld attribution in lost-acknowledgment and interruption cases. PPAE gained 25 points over that weaker condition. These comparisons isolate evidence capabilities. They do not reproduce the full published agents.

**Internal controls.** In the earlier balanced cohort the field-aware reference tied PPAE at 64/128, whole-artifact completed 48/128 and ordinary readback completed 64/128. In the new internal set, PPAE tied the field-aware control on all 127 available pairs. Its advantage over ordinary readback narrowed from 32 matched wins to a net 16 wins when all observed pairs were included. Ordinary readback retained 320/320 eligible tasks versus 304/320 for PPAE. The defensible conclusion concerns operation attribution and scoped revalidation under specified faults. No cohort pooling, statistical generalization or overall published-system superiority claim is justified.

The final read-only check reconciled the inventory, stored capture hashes, arm totals and pair cells. The raw checkpoint, incomplete observation, successful live receipts, original reports and historical scores remain preserved. This is final technical acceptance with disclosed coverage limits.
