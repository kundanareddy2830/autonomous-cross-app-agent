# Local accounts and voice dictation

Run the account-enabled product in PowerShell. The launcher prompts for the Groq key without echoing it. Keep keys out of the repository and chat.

```powershell
.\start.ps1 -Dynamic -Accounts -Voice -EnableManagedFiles -PlanLimit 4
```

Open `http://127.0.0.1:8765`, create an account and choose **Account menu** for display name, appearance, password changes, connected apps and sign-out. The default account root is `results/workspace-accounts`. Text transcripts remain editable in the composer and require the usual separate message review. Dictation uses the configured Groq transcription model. The default is `whisper-large-v3-turbo`. Pass `-VoiceModel whisper-large-v3` to use that model instead. [Groq speech-to-text contract](https://console.groq.com/docs/speech-to-text)

## Account boundary

The server binds only to `127.0.0.1`, checks the exact Host, and validates the Origin on state-changing requests. Cookies are host-only, `HttpOnly` and `SameSite=Strict`. Local productive requests also use a session-bound CSRF token. The loopback service uses HTTP and is for trusted local Windows users. Never expose or forward this port to another machine. Passwords use Python/OpenSSL scrypt with individual salts and a 128 MiB work factor. Only hashes of the random session identifiers are stored. Password changes revoke all previous sessions. Sessions expire after 30 minutes of inactivity or 12 hours total. Login and registration attempts are bounded. Email is a local sign-in identifier and is unverified. [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

Each authenticated account has a separate directory and distinct product databases for messages, uploaded and managed files, artifacts, workflow records and approvals. The API resolves all of these under the account selected from the cookie. Someone with access to the same Windows user’s files or process can bypass application boundaries. Use separate Windows accounts where operating-system isolation is required. Account mode leaves physical desktop control disabled. Use the existing single-operator launch for explicitly authorized desktop tasks.

## Provision connected apps

By default new accounts have no Google or browser grants. After verifying the user locally, the operator can find the assigned account ID in that signed-in session’s `/api/session` response under `profile.workspace`. Stop the server and create an integration manifest outside the checkout. Restart with `-Accounts -AccountIntegrations <private-manifest-path>`. A manifest can grant independent Google profiles or approved browser origins.

```json
{
  "11111111111111111111111111111111": {
    "google_directory": "C:/private/approved-alice-google",
    "gmail": true,
    "gmail_send": false,
    "google_writes": false,
    "browser_origins": ["https://example.com"],
    "browser_state": "C:/private/approved-alice-browser.json"
  }
}
```

Use the same `profile.json`, `client.json` and `witness.key` layout as the single-operator guide, with dedicated identities and resources for each authorized account. You can omit Google and/or browser fields. Browser state is optional for public sites. Use separate state files and independent identities for authenticated browser sessions. The operator grants account-scoped, headless browser use explicitly through the manifest. The existing action, scope, OAuth and approval checks still apply. Treat browser state, profiles and signing keys as private files. Hosted model credentials and process-level request budgets are operated centrally by the local server.

## Existing data and deletion

Account mode refuses to initialize over a pre-existing single-user data directory. Keep the existing workspace and its execution ledgers intact. After confirming ownership, export a legacy conversation as Markdown or upload explicitly selected copies of files to the desired account. This preserves the source and avoids moving stale approvals. Resume legacy runs only in their original single-operator workspace. SQLite databases, approval journals, browser sessions, credentials and research evidence are never imported automatically.

Conversation deletion removes its title and messages from the active SQLite store. It leaves workflow runs, copied objectives, approval and evidence journals, artifacts, external effects, and any exported copies or backups intact. A retained workflow remains visible in history and can still use its original recovery ledger. Deletion is irreversible through the UI.

## Dictation and acceptance

Record in a visible tab for up to 30 seconds, then stop and review the disclosure to Groq. Canceling or hiding the tab stops the microphone and discards the recording. The app sends bounded 16 kHz PCM WAV only after the explicit **Send audio to Groq** action. It does not write recordings to disk. The provider handles any audio it receives under its own terms. There is no live voice session or automatic message dispatch.

See the [remaining live acceptance matrix](ASSISTANT_BACKEND.md#consolidated-live-acceptance). Collect the locally configured Groq and Brave keys, dedicated Google OAuth files, one synthetic native Doc, one synthetic attachment, and an approved test HTTPS destination together. A live voice smoke needs an explicitly approved synthetic sample and the configured model. Drive upload, draft creation, send and external form submission each remain separately gated by their exact previews.

The Chrome browser smoke uses a fake microphone and an in-process transcription fixture. It captures the account and dictation views without transmitting audio outside loopback.

```powershell
.\.venv\Scripts\python.exe tests\account_frontend_smoke.py --screenshots results/frontend-accounts
```
