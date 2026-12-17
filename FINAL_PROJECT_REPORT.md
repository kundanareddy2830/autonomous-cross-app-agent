# Final project checkpoint

## Status

Phase 1 remains **open**. The latest hosted generalization workflow completed and its deliverables were verified. The eight-task objective and accessible-source equivalent have yet to complete. No independent-study claim is made. PR #28 remains unmerged.

## Product and architecture

The loopback application uses a hosted Groq planner to propose typed task graphs, validates tool arguments and dependencies, previews actions for approval, and executes through the durable Enhanced PPAE runtime. SQLite records intents, budgets, task states and verification receipts. Field-scoped revalidation preserves independent verified work. Local artifact checks compare actual file bytes and content with approved inputs; supported Google Sheets mutations use an operation-bound witness. Ambiguous external effects are not blindly retried. The application includes local document and file tools, scoped browser/desktop tools, selected Google operations, web retrieval and conversational APIs. Availability depends on the configured provider, permissions and local platform. See [backend API](docs/BACKEND_API.md) and [product guide](docs/DYNAMIC_LOCAL_PRODUCT.md).

The selected research mechanism and frozen baselines, manifests and historical results remain unchanged. Product-only validation checks now reject placeholder content, inspect document structure and literal spreadsheet data, and check explicit objective constraints where deterministic checks are available. They cannot establish arbitrary semantic correctness. Public read failures have separate diagnostics and bounded transient retries. A bounded planner correction handles a model incorrectly asking for Google access to a supplied public URL.

## Phase 1 evidence

- The Windows host and application transport could not resolve `example.com` (11001). DNS-only lookup timed out. The same application transport retrieved `https://www.iana.org/domains/reserved` successfully. The specific resolver failure cause remains unknown.
- Fresh hosted original preview returned a clarification asking for Google connection or permission for the public URL. No plan executed. The new correction is covered offline and was added after that server started.
- Separate stock generalization preview returned upstream HTTP 429. No workflow executed.
- The separately labelled IANA equivalent returned HTTP 500 during preview. No saved run was found in the isolated ledger. The precise exception was not captured, so the cause remains unverified. No Google writes were requested. The running server did not include the last clarification correction.
- A subsequent targeted regression reproduced an uncaught malformed-CSV parser exception during planning. CSV syntax errors now enter the bounded plan-correction path. Unexpected server errors now log only the exception class, function and line locally, without exception messages or request content. This fixes a demonstrated failure mode; it has not been established as the cause of the earlier HTTP 500.
- Full sequential Windows regression after the targeted CSV fix: **537 passed, 2 skipped** in 198.96 seconds. Skips require an external pinned LIMBO checkout and Windows symlink permission. `git diff --check` passed. The earlier archived partial run remains intact. The latest test log is `results/phase1-stabilization-v2/pytest-csv-final.txt`.

Evidence is local and ignored by Git under `results/phase1-stabilization-v2/`, including `live-original.json`, `live-generalization.json`, `live-equivalent.json`, `pytest-final-check.txt`, `dns-diagnostic.json` and `archived-placeholder-audit.json`. Original failed outputs remain under `results/phase1-live-acceptance/`. The existing application ledger is under `results/phase1-live-acceptance-v2/`; keep it private. The source and prior evidence checksum inventories in the stabilization directory precede the final clarification correction and are not a checksum of this final report.

### Final authorized frontend attempts

On port 8774 the separately labelled IANA equivalent returned HTTP 400 after the model again asked for Google access. No tasks were dispatched. A product-only correction now requires an executable plan for explicitly requested public HTTPS reads when the extraction tool is available. Groq's strict workflow schema disallows a conversational reply in that case, and graph validation checks that the requested URL is included. This correction passed 41 targeted offline tests; a fresh hosted acceptance has not verified it. The prior successful stock workflow remains valid and was not repeated. The new private capture is `results/phase1-final-v3-evidence/live-equivalent.json`.

The first CI run caught an unintended change to the pinned planner interface. The interface has been restored byte-for-byte and the product constraint is now carried by a product-only prompt subclass. The frozen package digest verifies as `287ba1aefa322622b052e90be9024b734297c553e3fd0064f8223e4fff968231`; 55 targeted tests passed after the correction. No frozen package was updated.

On the 8773 instance, the original preview returned an incorrect Google Drive clarification. The public-read correction missed that wording; it is now covered by a targeted offline regression. The separately labelled IANA equivalent returned `provider_unavailable` before execution. Its exact underlying cause was not established. No further hosted requests were made after the authorized three-request limit.

The stock generalization generated a genuine three-task Groq plan and completed through the frontend and Enhanced PPAE. All three tasks verified, including the intermediate extraction. Independent inspection confirmed the workbook's exact headers and two source rows and the Word heading and values. Browser downloads matched the local files. SQLite integrity was `ok`, with three unique dispatches, 14 verification reads and 3,137 provider-reported tokens for the accepted plan. The initial acceptance harness rejected the extra valid extraction task; the saved plan was then resumed without another planning request. No Google writes, mail sends or external submissions occurred.

New private evidence is under `results/phase1-final-evidence/`, including `live-original.json`, `live-generalization.json`, `generalization-resumed.json` and `live-equivalent.json`. Actual files and ledgers are in `results/phase1-final-acceptance/`. The resumed audit records file hashes. These local files are not included in Git.

## Phase 2

Previously recorded live acceptance includes Drive JSON reads, reserved Sheets and Calendar effects, and a separately approved unsent Gmail draft with MIME read-back. See [live acceptance](docs/FINAL_LIVE_ACCEPTANCE.md), [Gmail acceptance](docs/BACKEND_LIVE_ACCEPTANCE.md), and [integrated release](docs/PRODUCT_RELEASE.md). These are historical scoped checks. The current isolated Phase 1 server has no Google connection. No new Google mutations, mail sends, browser submissions, audio disclosures or fresh OAuth consent were performed. Further live writes need exact destinations, payloads and separate approval. Account-specific read access requires a connected authorized session.

## Phase 3 and research readiness

The frozen developer-authored horizon study already has 128/128 captured arms across 32 assignments. Its [report](results/horizon-developer-frozen-v1/REPORT.md), [raw evidence](results/horizon-developer-frozen-v1/), and [protocol](docs/HORIZON_DEVELOPER_STUDY.md) remain separate from independent evaluation. PPAE and the field-aware reference each completed 17/32; whole-artifact completed 14/32 and ordinary read-back 15/32 available runs. On matched exposure, PPAE versus ordinary read-back was +28 percentage points over 25 pairs, with seven PPAE-only wins. The equivalent field-aware reference tied. These are purposive simulated development results, with exposure exclusions and no independent authorship. Do not pool them with live Google results or infer population superiority.

The [reviewer handoff](results/horizon-reviewer-handoff/START_HERE.md) provides the freeze, custody and authorization procedure for a separately authored independent study. No independent roster was created, inspected or executed here. Independent reviewer custody and owner authorization remain necessary. Frozen package and archived checksum checks passed locally, including 519 horizon evidence files, 10 live pilot files, 7 product Google files and 7 prior Phase 1 files.

## Review and remaining blockers

PR #28 is a draft. Checkpoint `ee2afaa9585eae0a4da039934991eab34ec041d9` passed [CI](https://github.com/kundanareddy2830/autonomous-cross-app-agent/actions/runs/49804718290). The subsequent targeted fix requires its own CI result after push. Do not merge before review.

Phase 1 requires the updated code and renewed authorization for a bounded hosted attempt at the original or separately labelled accessible-source equivalent. The generalization workflow has passed and need not be repeated. The original source also has a documented Windows DNS failure. Retain failed evidence. Independent study execution and any new live mutation require the separate authorizations described above. Publication readiness is limited to a qualified mechanism-level contribution and descriptive results; comparator parity and evidence-capability differences must be disclosed.
