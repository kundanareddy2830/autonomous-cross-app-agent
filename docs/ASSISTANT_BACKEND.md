# Bounded assistant backend

Launch the product with a private workspace and an authorized Groq key. Without that key, the hosted endpoints cannot run. The existing offline catalog and recorded test modes remain available for development. Normal dynamic operation uses the configured model and enabled real adapters.

For separate signed-in workspaces and optional dictation, follow the [local accounts guide](LOCAL_ACCOUNTS.md). Preserve the original single-operator launch for previously approved machine-only integrations and recovery ledgers.

```powershell
.\start.ps1 -Dynamic -Workspace results/assistant-live -PlanLimit 4 -EnableManagedFiles
```

Add `-EnableWeb` for public extraction. Search requires `PPAE_BRAVE_API_KEY` set locally. Add one exact public HTTPS origin with `-BrowserOrigin`. Use private Playwright storage state where appropriate. Use manually authenticated state only for approved sites and explicitly review any observation disclosure.

Generalized desktop is opt-in through `-DesktopApps` and the installed pywinauto. Store the JSON outside the checkout. A read-only configuration example is:

```json
{"windows-version":{"exe":"C:\\Windows\\System32\\winver.exe","class":"#32770","editable":[]}}
```

An application may expose a list of exact editable UI Automation control IDs. The adapter launches the configured executable without arguments, binds one visible window to its process and class, checks the prior value, and reads back the authorized edit. It blocks password controls and will not close edited general application windows automatically. Application process handoff, opaque controls, arbitrary keystrokes, and vision are outside this general adapter. The existing Notepad adapter separately supports its tested handoff.

Manage files only within the workspace's `managed/` subdirectory. Keep this directory under exclusive local control while actions run. Recipes use relative paths, exclude links and reserved names, and limit listing and filename search to one directory. Supported Office documents can be read into a downstream document task. Copy, rename and move require the exact source SHA-256 and a new destination. Rename and move use Windows no-overwrite behavior. Deletion and overwrite are unavailable.

## Frontend flow

Open `http://127.0.0.1:8765` after launch. Choose **Chat** to ask a question, or **Plan a task** to preview work directly. **Attach** uploads or selects local files for planning. **Apps** manages the configured Google connection and selected sources. **Tools** opens forms for the enabled browser, desktop, web, and managed-file tools. The chat sidebar lists conversations from the workspace database. This browser remembers which conversation and workflow were open.

The [API reference](BACKEND_API.md) lists contracts. A conversation can return an answer or a workflow objective. A workflow objective opens the existing planning and review flow. It never runs on classification alone. The model sees a bounded window of recent conversation turns, and SQLite retains up to twenty exchanges per conversation. Required permissions are displayed for each stage. In-progress work may need another approval. Verified deliverables are downloadable, and optional execution details show the saved progress trail.

To check the UI with installed Microsoft Edge and Playwright, run `.\.venv\Scripts\python.exe tests\frontend_smoke.py --screenshots results/frontend-final`. This uses the real loopback API and local fixtures for hosted planning and the browser observation. It performs no external submissions or connected-account changes.

For browser or desktop work, stage an initial observation using `/api/operator/preview`, approve its digest and advance. Show the exact returned `/api/operator/context` disclosure before requesting one model-selected action. Review the new action before execution. Browser continuations are limited to four, select observed control IDs and guard the initial page state. Each action opens an isolated browser context. An in-memory form, DOM changes that cannot be reconstructed from the URL, cross-origin sign-in, elements without stable approved IDs, and verification challenges can require a fresh observation or the operator. An HTTP submission requires the exact request and a separate submission flag. Downloads resolve a selected same-origin link in Edge and fetch it through the restricted HTTPS transport. Script-generated and cross-origin downloads are outside this contract.

Replanning stays in the existing run and keeps the original durable intents and approval payloads for dispatched tasks. It revokes approvals for unfinished work, recomputes readiness and uses a new approval revision. It refuses to replace previously dispatched tasks, and an unresolved dispatched task blocks replanning. A model may propose up to three revisions per run. These product extensions do not change the frozen Enhanced PPAE policy or benchmark.

## Consolidated live acceptance

Use the preserved dedicated account and private OAuth profile in `%LOCALAPPDATA%\PPAE-private\integrated-demo-01`. Start an isolated acceptance workspace. Use short-lived consent, confirm the configured Google identity, and use existing per-file grants. Add `-EnableGmailSend` only if sending is approved. No Calendar or Sheets writes are required for this campaign.

| Check | Exact scope or required input |
| --- | --- |
| Groq | `openai/gpt-oss-20b`, synthetic questions and public browser observations only. Allocate at most four calls to cover conversation, follow-up, adaptive selection and workflow replan. Enter the key locally. |
| Brave | Use the locally set key with one public query, `IANA example domains documentation`. Preserve the URL and verified result receipt. |
| Native Google Docs and Gmail attachment | Identify one synthetic native Doc and one test message attachment visible to the approved account. Expected text or attachment bytes establish the independent read-back check. The Doc needs an existing Picker grant or a locally confirmed grant. |
| Drive binary upload | One file named `ppae-live-acceptance.pdf` in the dedicated account's default My Drive root. Use the prepared 1,678-byte fixture with SHA-256 `f5e0e62ae42a39199cd0637f8d8ac46a681294c955ffee69961e5b00089e3230`. Verify downloaded bytes and provider metadata. |
| Gmail draft and send | If approved, create one new draft to `devsandbox03@gmail.com`, subject `PPAE live acceptance synthetic message`, body `Synthetic acceptance fixture PPAE-LIVE-01. No reply requested.` Review its exact ID and send digest separately before sending once, then check SENT read-back. |
| Browser upload, submit and download | Use a controlled exact HTTPS origin selected by the account owner. Stage the exact URL, payload and postcondition. Use the synthetic PDF or another separately reviewed artifact. Approve the upload submission independently of the read-only download. |

Do not reuse a previous accepted mutation, Google Sheet row, Calendar target, or draft. Preserve any uncertain result. Adapter tests and real local smoke evidence do not certify the pending hosted and consequential actions.
