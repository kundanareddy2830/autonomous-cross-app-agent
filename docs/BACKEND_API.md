# Workspace Agent backend API

## Start the backend

Install with `.\start.ps1 -Install` on Python 3.13 if the dependencies are missing. Stop the offline server before starting another mode on the same port. Use a new workspace for development. The launcher prompts privately for the Groq key.

```powershell
.\start.ps1 -Dynamic -Workspace results/backend-workspace -PlanLimit 2 -SynthesisLimit 2
```

To connect Google, add `-GoogleDirectory` with the directory containing the approved private files. The resource profile binds the account and the owned Calendar. Drive and Sheets discovery use per-file grants. Add `-EnableGoogleWrites` with a qualified exclusive-writer profile to enable staged creates. Add `-EnableGmail` only for an account that has approved Gmail read and compose scopes. Sending a selected draft additionally requires `-EnableGmailSend` and a separate send approval for the exact envelope. See the [tool guide](TOOL_EXPANSION.md) for research and operator tools.

## Frontend contract

The server listens only on loopback. Use the same origin for API calls. POST requests use JSON and the exact browser `Origin`. In account mode, registration and login require `X-Workspace-Auth: 1`; subsequent POST requests require the cookie and `X-Workspace-CSRF` from the session response. Account identity is selected by the server. See [Local accounts](LOCAL_ACCOUNTS.md) for consent and isolation details.

| Method and path | Request and result |
|---|---|
| GET `/api/capabilities` | Workspace mode, connection status, hosted synthesis capability and enabled web, browser and desktop tools |
| GET `/api/tools` | Enabled dynamic tool contracts with input formats, approval flags, verification and recovery behavior |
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
| POST `/api/approve` | `{id, digest, authorize_google, authorize_content, authorize_send, authorize_operator, authorize_submission}` approves the current stage. Each boolean must be explicitly true when the stage includes that action type |
| POST `/api/advance` | `{id}` executes approved, ready work and returns current state and the next stage |
| POST `/api/pause` or `/api/resume` | `{id}` persists the requested state between advances. An in-flight synchronous advance runs to its current boundary |
| GET `/api/runs` | Up to 50 saved workflows with objectives and verified counts |
| GET `/api/run/{id}` | Saved task state, current actions, approval digest, disclosure requirements, artifacts and evidence timeline |
| GET `/api/artifact/{id}/{task}` | Downloads a verified local artifact after checking its receipt |
| POST `/api/conversation` | `{message, id?, authorize_content}` asks the configured model to answer or return a tool objective. A tool objective does not dispatch any tool. An affirmative flag authorizes the message and the recent context |
| GET `/api/conversations` | The latest 25 conversation IDs and short titles from the current workspace |
| GET `/api/conversation/{id}` | Durable local conversation messages |
| POST `/api/conversation/rename` | `{id, title}` updates the authenticated workspace’s display title |
| POST `/api/conversation/delete` | `{id, confirmed:true}` deletes conversation messages and title while preserving run evidence and files |
| GET `/api/session` | Account-mode flag and, if signed in, current profile and CSRF token |
| POST `/api/register` or `/api/login` | `{email,password,name?}` starts a new session. Name is required for registration |
| POST `/api/logout` | Revokes the current session |
| POST `/api/profile` | `{name,theme}` updates the current account’s profile |
| POST `/api/password` | `{current,password}` reauthenticates, changes password and rotates sessions |
| POST `/api/voice` | `{audio,format:"audio/wav",model,authorize_audio:true}` transcribes approved base64 PCM audio without saving it |
| POST `/api/replan` | `{id, goal, authorize_content}` sends task metadata to the model and revises unfinished work. Previous dispatched tasks remain fixed. The response supplies a new approval digest |
| POST `/api/operator/preview` | `{tool, recipe, goal?}` stages one explicitly enabled action without a hosted call |
| POST `/api/operator/context` | `{id, task, goal}` returns the exact verified observation and its digest for disclosure review |
| POST `/api/operator/plan` | `{id, task, goal, digest, authorize_content}` sends that exact observation and prepares a separately approved follow-up run |

Examples of `selection` are `{"kind":"drive","id":"FILE_ID"}`, `{"kind":"sheets","id":"SPREADSHEET_ID","range":"Finance!A1:D20"}`, `{"kind":"calendar","start":"2027-01-14T10:00:00+05:30","end":"2027-01-14T11:00:00+05:30"}`, and `{"kind":"gmail","id":"MESSAGE_ID"}`. Choose a new alias to change a registered selection. Gmail reading supports plain-text messages without attachments. Calendar availability is limited to the profile's owned calendar. Drive reads support JSON, CSV, Markdown and plain text within the existing response limit.

To register a write destination, use `{"kind":"sheet-target","id":"SPREADSHEET_ID","range":"Finance!A20:C20","exclusive_writer":true}` only after the operator confirms exclusive control of that row. The application checks spreadsheet ownership, tab identity and formula-aware emptiness. A plan can use the attached destination as the first input to `write-selected-sheet`. It stages a label, exact integer value and operation witness in columns A through C, then rechecks the row before dispatch.

Use `steps[].label`, `steps[].status`, `writes`, `external_actions`, and `content_disclosures` for user-visible state. Present the current exact Google actions and the disclosure destination, model and source references for content synthesis. Submit the digest unchanged with affirmative consent. Hosted synthesis sends the selected task inputs only after approval. Changed input content requires a new approval. File verification proves the saved artifact matches its receipt. Generated conclusions still require editorial review.

Typical task statuses are `needs-approval`, `verified`, `blocked`, `source-unverified`, `approval-stale`, `budget-blocked` and `uncertain`. API errors return `error` and may include a sanitized category. Reload saved state after a transport error. An uncertain operation has a durable intent and cannot be blindly repeated.

## Representative acceptance workflow

Upload a regional brief and a JSON file containing a recipient and subject. Attach the desired Finance spreadsheet range. Ask the agent to compare regional revenue with the brief, draft an evidence-cited Word report, and prepare an unsent Gmail draft containing its analysis. First authorize planning, then separately approve the input disclosure for synthesis and the exact draft payload. The offline integration test covers this sequence and a lost draft response. A new live acceptance run requires an authorized provider session and exact payload approval.

Current gaps include arbitrary-range or overwrite Sheets operations, general Gmail MIME composition, and live acceptance of the new Google operations. Signed-in accounts are local application profiles. Both Sheets writers use an empty reserved row and a witness. Drive uploads, user-timed Calendar events and Gmail sends or drafts use acknowledged provider identity plus read-back. If acknowledgment is lost, they remain uncertain. See the [assistant guide](ASSISTANT_BACKEND.md) for product-only capabilities and acceptance boundaries.
