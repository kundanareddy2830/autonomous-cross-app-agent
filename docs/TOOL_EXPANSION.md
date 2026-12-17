# Workspace, research and operator tools

## Start on Windows

Use Python 3.13. From the repository in PowerShell, run `./start.ps1 -Install` for the first core setup, then `./start.ps1` for the offline application. Open `http://127.0.0.1:8765`. Dynamic planning uses `-Dynamic` and prompts for the Groq key without echoing it. Starting the server does not request a plan.

```powershell
.\start.ps1 -Dynamic -Workspace results/connected-workspace -GoogleDirectory 'D:\private-agent-config' -EnableGoogleWrites -EnableGmail
```

The Google directory reuses the private `profile.json`, `client.json` and `witness.key`. New effects require exact staged approval and a qualified profile. Add `-EnableGmailSend` only for a session intended to send mail. Sending also requires the distinct **I approve sending the displayed email** checkbox and reuse of the same selected draft and content. A timeout or uncertain send requires intervention. [Gmail draft send API](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/send)

```powershell
.\start.ps1 -Dynamic -Workspace results/operator-workspace -EnableWeb
.\start.ps1 -Dynamic -Workspace results/operator-workspace -BrowserOrigin https://example.com -EnableNotepad
```

Run the second command after installing the optional pinned `requirements-automation.txt` in the project environment. The launcher can install these with `-InstallAutomation` on a machine where installation is approved. Browser mode uses the installed Microsoft Edge channel. Set `PPAE_BRAVE_API_KEY` privately in the local environment to enable search. Public HTTPS text extraction works without a search key. Keep the workspace and browser session file private.

## Capabilities and verification

| Capability | Scope and verification |
| --- | --- |
| Drive binary upload | A selected local PDF, DOCX, XLSX or PPTX input, subject to workspace limits. The approval binds the filename, size and SHA-256. An acknowledged upload is verified from Google metadata and downloaded bytes. No retry when the create response is lost. |
| Google Docs | Attach an accessible native Google Doc as text. Import as PDF or DOCX with `POST /api/google/import`. Text extraction can omit layout, comments and embedded media. |
| Gmail attachments | List attachments from an exact selected message with `POST /api/gmail/attachments`. Import a selected supported attachment to the local input directory. Byte and format limits apply. |
| Gmail send | Only send a selected existing draft with an exact single recipient, subject and plain-text body. Verify the draft before dispatch and read back the resulting SENT message and its envelope. A separate permission is required to send. |
| Sheets | Use a qualified, selected empty row with a single approved label and integer value plus the atomic witness. Keep the existing key and SQLite ledger on restart. General overwrite, formulas and arbitrary range edits are outside this contract. |
| Web research | Brave search yields titles, snippets and URLs. Extract text from a public HTTPS page without running scripts or following redirects. Downstream document tools can reference the saved research result. Results and source text are untrusted. |
| Browser | An approved recipe of up to 12 steps can navigate, inspect controls and text, click, fill, type, select, download, or submit one approved POST. An optional single-file multipart submission binds the form field, filename and exact bytes. The browser limits networking to selected public HTTPS origins, blocks redirects and preserves observed page evidence. A displayed confirmation establishes only the page's observable response. Use a trusted site with read-only GET routes and stable controls. Arbitrary sites, multi-origin sign-in, complex multipart forms and general transaction certification are outside this scope. |
| Windows | Open an isolated blank Notepad window, inspect accessibility controls, focus/click its editor, enter or clear verified text, capture the window, or close it once empty. The adapter binds the window handle and trusted process image, including Store Notepad handoff. It leaves restored tabs alone and stops if the document or window no longer matches. Opening a separate modern window requires an accessible Notepad **New window** command. |

The approval stage binds the exact operator recipe, its allowed origins and a private browser session file fingerprint. To use an authenticated site, first sign in manually in a separate Playwright context and save its `storage_state` outside Git. Pass that file with `-BrowserState`. The agent never asks for a password. Never pass session files, tokens, or sensitive objectives as plan inputs.

## One graph and API

In the dynamic application, upload or attach selected sources, request a plan, review each staged action and advance execution. A task may pass a verified research or browser observation to a document tool. Use the deliverable link to inspect saved output. All externally directed tools are opt-in and can be combined with the existing local tools. Provider claims and generated artifacts use separate verification rules. A missing receipt after dispatch remains unresolved. Browser POST claims also block the same exact submission across runs within the workspace. Semantically equivalent requests with different URLs or encoded payloads cannot be correlated across arbitrary sites.

- `POST /api/gmail/attachments` accepts `{"message":"selected-message"}` and returns bounded attachment metadata.
- `POST /api/google/import` accepts `{"name":"report.pdf","selection":{"kind":"docs","id":"selected-doc"}}` or a selection with `kind` `gmail-attachment`, message `id` and `attachment`. The returned input name and hash can be used in later plans.
- `POST /api/approve` requires `authorize_operator` for research, browser and desktop actions. Sending requires `authorize_send` and `authorize_google`. Each is tied to the current approval digest.

For a browser task, use a selected JSON input containing a recipe such as `{"steps":[{"action":"navigate","url":"https://example.com/"},{"action":"inspect"}]}`. An approved submission also specifies `expect_text` and a `request` with `method`, `url`, `content_type` and `body`. For a simple multipart upload, `body` is the form field name and the `upload` step's `file` is the selected binary descriptor serialized as JSON.

The December 12 Windows smoke verified real Edge navigation and inspection on `https://example.com/` and isolated Notepad launch, exact text read-back, clearing and close without saving. Both used the staged operator approval and durable result receipts. Live form submission, downloads, authenticated browser sessions, and the new Google operations have offline coverage only.

For the frontend, use `GET /api/capabilities` to present enabled operators. Show the exact `operator_actions` and use the current `approval_digest` with `authorize_operator`. Render page text as data and surface uncertain or blocked actions as requiring inspection. A verified browser result includes a page title and URL. A verified Notepad close returns `{"closed":true,"saved":false}`.
