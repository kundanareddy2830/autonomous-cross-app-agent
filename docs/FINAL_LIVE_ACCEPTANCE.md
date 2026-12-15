# Final live product acceptance handoff

The accepted application checkpoint is `cf83949f8e7f04ed656e772d5eadc0c1a24d2258` on draft PR #28. GitHub Actions run `49300134051`, attempt 2, passed on that exact revision. A fresh local `python -m pytest -ra` completed with 501 passed and 2 skipped in 226.87 seconds. The skips were the optional external LIMBO checkout and Windows symlink permissions. This handoff records the remaining checks. It grants no permission to run them. No hosted request, OAuth consent, external write or audio disclosure was made while preparing it.

## Capability and evidence matrix

All rows are implemented within their documented limits. “Offline” refers to regression tests, controlled fixtures, or source review as indicated. The live column identifies historical evidence when available. A local feature tested through the real browser is identified separately from an external provider check.

| Capability | Offline evidence | Live evidence and remaining check |
|---|---|---|
| Local registration, login, profiles, themes, history, rename, deletion and logout | Real loopback app and browser with fixture providers. Account isolation is tested at the API | Verify the signed-in acceptance session and the second unprovisioned account at the current checkpoint |
| Composer, attachments, approvals, progress, downloads and persistence | Real loopback app and browser with fixture providers | The earlier integrated run verified seven tasks, five artifacts and two Google effects through Enhanced PPAE in 24.66 seconds. Repeat only the specific account-mode path needed for current acceptance |
| Groq conversation and follow-up | Mocked hosted responses and real local conversation storage | Live task routing, hosted planning and synthesis passed. Ordinary contextual follow-up is pending |
| Microphone and Groq dictation | Fake microphone and fixture transcription exercised the real browser controls | Real microphone capture and Groq transcription are pending |
| Adaptive browser and workflow revision | Model proposals mocked. Exact step approval, runtime observations, durable receipts and progress-preserving revisions tested | Real Edge navigation and controlled input passed through Enhanced PPAE. The live managed Word run resumed across restart with the original folder intent. Live model action selection and revision of remaining tasks are pending |
| Website extraction and Brave search | Provider and evidence handling tested | Public website extraction passed through Enhanced PPAE. Brave query is pending |
| Drive binary upload with byte read-back | Mocked provider upload and byte comparison | Binary upload is pending. Earlier live Drive JSON reads passed |
| Native Google Docs text and PDF/DOCX export | Mocked exports and local artifact checks | Pending with one selected synthetic native Doc |
| Gmail attachment import | Mocked Gmail metadata and byte checks | Pending with one selected synthetic attachment |
| Gmail draft and send | Mocked MIME, send approval and outcome verification | Earlier unsent draft verified through Enhanced PPAE against Gmail raw MIME. Sending and current account-mode consent are pending. The archived draft stays unsent |
| Browser file upload, download and submission | Actual Edge file transfer through Enhanced PPAE with an in-process fixture. Redirect and form submission safeguards tested | Controlled external HTTPS transfer and submission are pending. Fixture transfer does not verify an external site |
| Authenticated browser and account-specific provider grants | Account and browser state separation tested locally with fixtures | Pending with a dedicated authenticated test site and one provisioned account. The second account remains unprovisioned |
| Windows desktop automation | Real Windows applications and accessibility controls | Notepad typing and read-back verified through Enhanced PPAE. Character Map edit and restoration also passed. Desktop control is available in single-operator mode |

Historical evidence is described in the [integrated product release](PRODUCT_RELEASE.md), [Gmail backend acceptance](BACKEND_LIVE_ACCEPTANCE.md), [hosted planner checkpoint](DYNAMIC_LIVE_CHECKPOINT.md) and [Windows and Edge smoke records](PROGRESS.md). Original integrated and Gmail audits were checked locally. The earlier Gmail audit recorded one draft create, one Google intent, no hosted calls during the draft stage, and 5.634 seconds for the draft advance. No raw provider responses, account IDs, client configuration, signing key or session data are included here.

Read-only integrity checks matched these research package digests. No evaluation ran.

| Package | SHA-256 |
|---|---|
| Frozen 40-workflow manifest | `83059f909a12455b3f9834bbbf910728fdf12bc51f27943c769bd58667f7d74b` |
| Horizon development | `03b9c5be499441872c9d05e28c83f954dc2d566308d8095acbe63d7c5e0e3a63` |
| Horizon final study | `54daa5f728bb0fcc04c370cd6576da42989723f1390b06b3430ab3d3e5ac270a` |
| Product independent evaluation | `287ba1aefa322622b052e90be9024b734297c553e3fd0064f8223e4fff968231` |
| Horizon developer study | `62bcc22c9bde092277d392a2b358c1bb15ae930f444001e4272d25951a42f123` |

## Primary single-operator startup

```powershell
.\start.ps1 -SingleOperator
```

Open `http://127.0.0.1:8765` and enter the Groq key only at the local PowerShell prompt. This starts the actual hosted planner, conversations, optional dictation after audio approval, managed files, and public website extraction. It uses `results/workspace-agent-dynamic` and up to seven hosted planning/conversation requests per launch unless overridden. Use `-Workspace results/final-live-operator` for an isolated acceptance run. Keep the same workspace across an interruption.

Restart the app after updating the checkout so the frontend and backend use the same revision. The launcher checks whether the port is occupied before asking for the key. Use `-Port` to leave another running workspace intact. A key explicitly set in the launcher's process environment is reused. The Apps panel distinguishes a connected Google account from enabled writes, separate Gmail sending, and available dictation.

The launcher uses `profile.json`, `client.json` and `witness.key` from `%LOCALAPPDATA%\PPAE-private\integrated-demo-01` when all three files exist. Use `-GoogleDirectory <private-directory>` to select another authorized profile. Connect the dedicated account in **Apps** locally. Existing Google Picker grants or a new selected-file grant determine what can be read. `-EnableGoogleWrites` makes mutations available for review and `-EnableGmailSend` separately makes sending available. Run without these flags until the corresponding exact actions are ready. Reusing the private profile does not authorize another mutation to an already used Sheet row or Calendar event. Use fresh approved targets where needed, and keep the signing key and profile bound to the resume ledger.

Optional integrations use `-BrowserOrigin <exact-HTTPS-origin>`, `-BrowserState <private-state-file>`, `-EnableNotepad`, and `-DesktopApps <private-allowlist>`. Browser and desktop tool actions still need their exact approvals. Brave search is available when `PPAE_BRAVE_API_KEY` is set locally. The secure input example below can be used with the single-operator command. Keep the app on loopback.

## Optional local accounts setup

1. In the dedicated Google test account, select one **native Google Doc** containing only synthetic data and one **existing message** containing a small synthetic PDF or Office attachment. Use the app's Google file selection and mail attachment selection. Keep IDs and contents local. The existing private Google profile, Desktop OAuth client and persistent witness key were found and match the dedicated account and Cloud project. A prior grant does not establish a current session. Connect through the app and check the account and returned capabilities before proceeding.
2. For the browser checks, provide a controlled HTTPS origin with a synthetic account, stable controls, a small same-origin download and a test upload/form that records a verifiable result. Use a dedicated session saved outside Git. The browser origin and storage-state file go in the account manifest described below. Sign in manually when required. If the site cannot be controlled or independently checked, leave the corresponding action unverified.
3. Run the launcher in the repository. Enter the Brave key at the secure prompt and then the Groq key at the launcher's secure prompt. Skip the Brave lines and remove `-EnableWeb` if the key is unavailable, so the other checks can proceed. Keep the application on loopback.

```powershell
$ppaeBrave = Read-Host 'Brave Search API key' -AsSecureString
$ppaePreviousBrave = $env:PPAE_BRAVE_API_KEY
try {
    $env:PPAE_BRAVE_API_KEY = [System.Net.NetworkCredential]::new('', $ppaeBrave).Password
    .\start.ps1 -Dynamic -Accounts -Voice -EnableManagedFiles -EnableWeb `
      -Workspace results/final-live-accounts -Port 8766 -PlanLimit 7
} finally {
    $env:PPAE_BRAVE_API_KEY = $ppaePreviousBrave
    $ppaeBrave.Dispose()
}
```

Open `http://127.0.0.1:8766` and register two synthetic local users. Use the first user's signed-in `/api/session` to read `profile.workspace` locally. Put that value in a private [account integration manifest](LOCAL_ACCOUNTS.md#provision-connected-apps), with the existing Google directory, `gmail: true`, and initially `google_writes: false` and `gmail_send: false`. Omit browser fields until the exact test origin is known. Stop the server and restart with the same command and `-AccountIntegrations <private-manifest-path>`. Keep the second account out of the manifest. Account mode tests application isolation under one trusted Windows operator, whose OS-level access can bypass that boundary.

Use the original workspace, scope configuration and witness key across a restart. Never delete or edit an active ledger, copy a session to another account, or use either new workspace to resume an archived run. For primary single-operator acceptance, perform the workflow checks below without local registration. Account B isolation belongs to optional account mode.

## Live sequence and separate approvals

- Use two synthetic chat turns, first setting a marker in conversation and then asking for it without repeating it. For dictation, record only “PPAE acceptance marker, violet seven” and confirm that exact clip before selecting **Send audio to Groq**. The destination is `https://api.groq.com/openai/v1/audio/transcriptions` with `whisper-large-v3-turbo` unless explicitly configured otherwise. The approved public Brave query can be `IANA example domains documentation`. Record provider latency, token counts where returned, and the distinction between provider output and tool verification.
- In account A, plan from the selected native synthetic Doc to two local deliverables. Use its verified text to write `acceptance-summary.txt`, then depend on that output for a second deliverable. Pause after the first receipt and before approving the next consequential stage, restart the same workspace, and use **Revise remaining work** to request a DOCX for the unfinished step. Resume after the updated preview. Check that the original verified intent and receipt remain unchanged and unique, and independently verify both output files. Record this as a controlled interruption. Also check the selected Doc export and attachment import against the returned format and saved bytes. In account B confirm that files, conversation, run, artifact, stage and connections are unavailable, including direct requests using a known account A run or artifact reference.
- Use the exact controlled origin for one bounded model-selected browser action. Review the public synthetic observation being given to Groq. Preserve the page origin and selected action. For any external form or upload, first record the precise site, method, target, fields or file, and independent success check. Approve each separately. Download only the agreed same-origin synthetic file and verify its bytes. Credentials, browser cookies and private page text are outside this preview. If no outcome is observable, record it as uncertain.
- Drive upload has a separate approval. Proposed fixture is `ppae-live-acceptance.pdf`, 1,678 bytes, SHA-256 `f5e0e62ae42a39199cd0637f8d8ac46a681294c955ffee69961e5b00089e3230`, stored locally under `results/assistant-live-acceptance-prepared/`. Confirm the dedicated account's My Drive as the actual destination, exact filename, bytes and hash in the preview before enabling and approving the operation. Verify the created provider object by metadata and downloaded byte hash. Stop on missing identity or uncertain outcome.
- Gmail draft and send are distinct approvals. Use a **new** synthetic draft to the dedicated test mailbox itself, subject `PPAE live acceptance synthetic message`, body `Synthetic acceptance fixture PPAE-LIVE-01. No reply requested.` and no attachment. Approve creation only after viewing the exact recipient and text. Independently verify raw MIME. Only then review and approve sending that exact draft identity and content. The send capability flag alone grants no action approval. Stop and reconcile if send status is uncertain, including after restart.

Preserve raw local evidence privately and export only sanitized outcome records, stage and artifact hashes, provider status categories, operation counts, and verified/blocked task statuses. Prior Sheets, Calendar and research resources remain untouched. Do not rerun a partially completed external action merely to obtain cleaner evidence.
