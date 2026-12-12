# Workspace Agent backend API

## Start the backend

Install with `.\start.ps1 -Install` on Python 3.13 if the dependencies are missing. Stop the offline server before starting another mode on the same port. Use a new workspace for development. The launcher prompts privately for the Groq key.

```powershell
.\start.ps1 -Dynamic -Workspace results/backend-workspace -PlanLimit 2 -SynthesisLimit 2
```

To connect Google, add `-GoogleDirectory` with the directory containing the approved private files. The resource profile binds the account and the owned Calendar. Drive and Sheets discovery use per-file grants. Add `-EnableGoogleWrites` with a qualified exclusive-writer profile to enable staged creates. Add `-EnableGmail` only for an account that has approved Gmail read and compose scopes. Sending a selected draft additionally requires `-EnableGmailSend` and a separate send approval for the exact envelope. See the [tool guide](TOOL_EXPANSION.md) for research and operator tools.

## Frontend contract

The server is single-user and listens only on loopback. Use the same origin for API calls. POST requests use JSON, including the `Origin` header supplied by the browser.

| Method and path | Request and result |
|---|---|
| GET `/api/capabilities` | Workspace mode, connection status, hosted synthesis capability and enabled web, browser and desktop tools |
| POST `/api/files` | `{name, content_base64}` stores a validated, create-once file. Returns the filename, size and SHA-256 |
| GET `/api/files` | Uploaded and startup-allowlisted filenames |
| POST `/api/google/connect` or `/api/google/disconnect` | Empty object. Returns updated connection status. Connection may open OAuth in the browser |
| POST `/api/google/search` | `{query}` returns a bounded list of accessible Drive files, subject to the existing file grants |
| POST `/api/gmail/search` | `{query}` returns up to 25 matching message and thread IDs when Gmail is enabled |
| POST `/api/gmail/attachments` | `{message}` lists attachment metadata for the selected message |
| POST `/api/google/import` | `{name, selection}` stores a selected Docs export or Gmail attachment under the local file policy |
| POST `/api/google/sources` | `{alias, selection}` registers and checks a connected source. The alias starts with `google-selected-` |
| GET `/api/google/sources` | Aliases and source kinds |
| POST `/api/preview` | `{goal, files}` plans a workflow from the selected local filenames and registered connected sources. An omitted file list uses all workspace files. No file bodies go to the planner |
| POST `/api/approve` | `{id, digest, authorize_google, authorize_content, authorize_send, authorize_operator}` approves the current stage. Each boolean must be explicitly true when the stage includes that type of action |
| POST `/api/advance` | `{id}` executes approved, ready work and returns current state and the next stage |
| POST `/api/pause` or `/api/resume` | `{id}` persists the requested state between advances. An in-flight synchronous advance runs to its current boundary |
| GET `/api/runs` | Up to 50 saved workflows with objectives and verified counts |
| GET `/api/run/{id}` | Saved task state, current actions, approval digest, disclosure requirements, artifacts and evidence timeline |
| GET `/api/artifact/{id}/{task}` | Downloads a verified local artifact after checking its receipt |

Examples of `selection` are `{"kind":"drive","id":"FILE_ID"}`, `{"kind":"sheets","id":"SPREADSHEET_ID","range":"Finance!A1:D20"}`, `{"kind":"calendar","start":"2027-01-14T10:00:00+05:30","end":"2027-01-14T11:00:00+05:30"}`, and `{"kind":"gmail","id":"MESSAGE_ID"}`. Choose a new alias to change a registered selection. Gmail reading supports plain-text messages without attachments. Calendar availability is limited to the profile's owned calendar. Drive reads support JSON, CSV, Markdown and plain text within the existing response limit.

To register a write destination, use `{"kind":"sheet-target","id":"SPREADSHEET_ID","range":"Finance!A20:C20","exclusive_writer":true}` only after the operator confirms exclusive control of that row. The application checks spreadsheet ownership, tab identity and formula-aware emptiness. A plan can use the attached destination as the first input to `write-selected-sheet`. It stages a label, exact integer value and operation witness in columns A through C, then rechecks the row before dispatch.

Use `steps[].label`, `steps[].status`, `writes`, `external_actions`, and `content_disclosures` for user-visible state. Present the current exact Google actions and the disclosure destination, model and source references for content synthesis. Submit the digest unchanged with affirmative consent. Hosted synthesis sends the selected task inputs only after approval. Changed input content requires a new approval. File verification proves the saved artifact matches its receipt. Generated conclusions still require editorial review.

Typical task statuses are `needs-approval`, `verified`, `blocked`, `source-unverified`, `approval-stale`, `budget-blocked` and `uncertain`. API errors return `error` and may include a sanitized category. Reload saved state after a transport error. An uncertain operation has a durable intent and cannot be blindly repeated.

## Representative acceptance workflow

Upload a regional brief and a JSON file containing a recipient and subject. Attach the desired Finance spreadsheet range. Ask the agent to compare regional revenue with the brief, draft an evidence-cited Word report, and prepare an unsent Gmail draft containing its analysis. First authorize planning, then separately approve the input disclosure for synthesis and the exact draft payload. The offline integration test covers this sequence and a lost draft response. A new live acceptance run requires an authorized provider session and exact payload approval.

Current remaining gaps are arbitrary-range or overwrite Sheets operations, interactive browser actions, Drive binary uploads and native Docs exports, Gmail multipart and attachment processing, and concurrent multi-user operation. Both Sheets writers use an empty reserved row and a witness. New Drive text uploads, user-timed Calendar events and Gmail drafts use acknowledged provider identity plus read-back. If acknowledgment is lost, they remain uncertain. These new Google operations have mock coverage and still require live acceptance.
