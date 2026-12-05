# Drive, Sheets and Calendar live conformance comparison

This is a nine-trial pilot with one trial per arm and fault condition. It uses a cached Drive → Sheets → Calendar workflow inspired by the development comparison. The upstream LIMBO OutcomeGuard runs at revision `2db09fba22a0572a70639162a808906409f612a8`. The experiment exercises that official recovery component through an adapter. It does not reproduce LIMBO's full benchmark or measure language-model quality.

| Arm | Sheet write | Recovery component |
| --- | --- | --- |
| Normal LIMBO control | Approved content | Official LIMBO guard with acknowledgment and content read-back |
| PPAE with atomic evidence | Content and operation-bound witness | PPAE recovery confirmation |
| Enhanced LIMBO control | Same content and operation-bound witness | Official LIMBO guard with the same verified evidence available to PPAE |

All arms use the same source, workflow, authorization, budget, content verification and independent scoring. Each gets a fresh approved row and event ID. The exact order is bound by the approved profile. Conditions are a clean execution, loss before sending the Sheet request, and response loss injected after the harness receives a successful Sheets response. The latter tests application-visible ambiguity with a real Google write. It does not simulate every possible provider outage or concurrency pattern.

The Sheet update places content and the witness in a single atomic batch. Read-back checks the account, target row, operation and payload. Use only a dedicated range with exclusive writer control throughout preflight, execution and audit. A preflight probe checks the target for existing content. It is not a write lock. A copied protected marker cannot establish attribution outside the qualified provider and resource profile. [Google Sheets batch update](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/batchUpdate)

The launcher records completion, recovery after fired faults, tool calls, verification calls, independent audit calls, attempts, unsafe dependent writes and elapsed time. One bounded client attempt is allowed per action. The audit checks the resulting row and Calendar event. Provider-internal executions and preservation of an independent downstream branch are unmeasured in this serial workflow. Timing is descriptive. The primary contrast isolates the effect of supplying a witness. The enhanced control tests whether the same evidence yields the same behavior using the published recovery component.

## Account and approval checkpoint

Use an isolated test identity with an OAuth test client. Grant identity lookup through `openid`, read access to one uploaded JSON file, write access to one dedicated spreadsheet and event access to one dedicated calendar. Check the OAuth setup guide and provider scope requirements before consenting. Keep the token and witness key out of the approval JSON, the repository and chat.

The human-approved JSON binds an absolute fresh output directory in `destination`, the record kind `project-owner-live-conformance`, a genuine nonempty `owner_reference`, and the following `profile`:

- `subject`, `report_id`, `spreadsheet_id`, numeric `sheet_id`, `sheet_title`, and explicit `calendar_id`.
- `expected_source` with string `period` and integer `revenue`. The uploaded non-native Drive file contains exactly these fields.
- `exclusive_writer: true` after verifying administrators, collaborators and other automation will leave the test targets alone during the run.
- `event` with the exact test summary and offset-qualified start and end timestamps.
- `call_budget` between 6 and 20. Each trial specifies `arm`, `fault`, one unused `row` and one unique 32-character lowercase hexadecimal `event_id`. There are nine trials in a fixed order. Each Sheet write is limited to columns A–C of its approved row. Calendar inserts use the specified IDs without attendees and with notifications disabled. The expected matrix has six Sheet writes and five Calendar inserts. The approval covers the precise set of possible targets, guarded by the evidence checks. Cleanup is a separate authorized action.

After review, the owner reference and approval file digest must correspond to the exact profile. Supply a local short-lived token via `PPAE_GOOGLE_ACCESS_TOKEN` and a private hex-encoded witness key of at least 32 bytes via `PPAE_LIVE_WITNESS_KEY`. The launcher verifies the account subject and checks every approved target before mutation. It records intent and charges to an append-only journal before dispatch. An unexpected transport failure stops the run and leaves the journal for inspection.

```powershell
.venv/Scripts/python -m experiments.live_workspace_comparison --execute-live --approval <approval.json> --approval-sha256 <approved-digest> --limbo <pinned-checkout> --output <fresh-directory>
```

The comparison has been exercised with synthetic provider responses. Live conformance and any resulting research claim require the approved real-account run.

## Read-only checkpoint

The first live preflight isolated a Sheets host mismatch. The documented `sheets.googleapis.com` origin answered the tab metadata request while the old common host returned 404. The product read transport and standalone launcher now share service-origin routing. The mock regression checks that the atomic payload and its marker still go in a single batch.

The separately consented preflight helper uses the system browser, an ephemeral loopback callback, PKCE S256 and callback state. It verifies identity through Google UserInfo and checks that the separate Picker grant belongs to the same account. The Picker scope is write-capable for the selected files. Workspace resource requests from this helper use GET only, and Calendar consent uses the owned-events read-only scope. The OAuth token exchange is a POST to Google's token endpoint. Tokens stay in process memory, and the helper writes only a local draft with `exclusive_writer: false`.

```powershell
.venv/Scripts/python -m experiments.google_read_only_preflight --output results/google-conformance-preparation/<fresh-draft.json>
```

Use the existing ignored local target and draft files or provide their paths with `--targets` and `--draft`. The helper uses the newest matching Desktop client download and checks its project against the local targets. Repeating preflight requires interactive consent and never authorizes the comparison launcher.
