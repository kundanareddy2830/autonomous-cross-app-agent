# Run the Workspace Agent on Windows

## Offline demonstration

From the repository root in PowerShell, use the existing Python 3.13 virtual environment with the pinned requirements installed:

```powershell
.venv/Scripts/python -m backend.product.server --data results/product-local --port 8765
```

Open `http://127.0.0.1:8765`. Preview the default goal, inspect and approve the exact simulated writes, then run it. To demonstrate restart, choose **Pause after first write**, stop the server with Ctrl+C, launch it with the same data directory and use **Run or resume**. The UI restores the most recent run for that mode. The default planner uses deterministic catalog routing. The optional existing hosted-planner flags and environment settings use an actual configured model for a bounded catalog proposal. A model cannot select resource IDs or approve writes. No local model loading, frontend build or database service is required.

## Google mode after review and separate real-write approval

Use a dedicated account and new test destinations. Never reuse a row or event from the preserved pilot. The application supports one explicitly configured row and event per profile. Keep the run database and the exact profile for any later reconciliation. Use one server per data directory.

1. Keep a private directory outside Git, ideally under your Windows user profile. Restrict its ACL to your account, avoid cloud sync, and keep the Desktop OAuth download and witness key there. The app reads these files locally. Generate a fresh key once, without printing it or replacing an existing key:

   ```powershell
   $private = Join-Path $env:LOCALAPPDATA 'PPAE-private'
   New-Item -ItemType Directory -Path $private -Force | Out-Null
   .venv/Scripts/python -c "from pathlib import Path; import secrets,sys; Path(sys.argv[1]).open('x').write(secrets.token_hex(32))" (Join-Path $private 'witness.key')
   ```

2. Create a private `profile.json` containing these keys. Use a verified Google subject, the dedicated test identity and project, a Drive JSON file with a short string `period` and integer `revenue`, a private Sheet tab with an empty A–C row, and an owned private secondary Calendar. Obtain explicit owner qualification before setting `exclusive_writer` true. Only the operator should have write access to the targets through execution and reconciliation.

   ```json
   {
     "subject": "<verified-google-subject>",
     "email": "<dedicated-account>",
     "project_id": "<oauth-project>",
     "report_id": "<selected-drive-file>",
     "spreadsheet_id": "<selected-workbook>",
     "sheet_id": 0,
     "sheet_title": "Summary",
     "row": 2,
     "calendar_id": "<secondary-id>@group.calendar.google.com",
     "event_id": "<fresh-32-character-lowercase-hex-id>",
     "start": "2026-12-18T10:00:00+05:30",
     "end": "2026-12-18T10:15:00+05:30",
     "exclusive_writer": false
   }
   ```

3. Obtain separate consent for `drive.file` grants for **both** files through the reviewed Picker preflight flow when needed. The application connects an existing grant and does not request Drive-wide access. Account connection requests OpenID identity, email, per-file Drive access and owned-Calendar event access. Review that screen using the exact account. Workspace connection performs read-only identity and destination checks. Calendar scope provides provider-level write capability, while the app requires a separate exact per-run approval and a Run or resume action.

4. Launch Google mode with the private paths. Leave all three Google options unset for the simulator.

   ```powershell
   .venv/Scripts/python -m backend.product.server --data results/product-local --port 8765 --google-profile "$private/profile.json" --google-client "$private/client.json" --google-witness-key "$private/witness.key"
   ```

5. Open the UI and choose **Connect Google**. A system-browser consent window will open. Submit “Summarize the quarterly report in a spreadsheet and schedule a Calendar event.” Inspect the target IDs, payload and dependencies. Approve and run only after separate authority for those exact real writes. The “independent Calendar” phrase explicitly makes a requested Calendar event independent of the Sheet. Gmail and destructive actions are unsupported in Google mode.

6. On restart, supply the same key and immutable resource profile. Reconnect to get a new short-lived token, then use **Run or resume**. Disconnect drops the current process's token and blocks further Google calls until reconnect. It does not revoke the OAuth grant at Google. An absent key blocks startup. A changed key or profile blocks an existing run. A missing or conflicting witness leaves Sheets uncertain. An unacknowledged Calendar insert remains uncertain even if content matches. The application makes no retry or delete attempt to resolve it.

## Scope and verification

The product uses a new live adapter and durable Google runtime backed by SQLite, separate from the pinned simulator/evaluator code. Destination identity probes at account connection and each execution pass are separate from charged workflow reads and mutations. Mutation targets are reserved durably before dispatch. A reservation is never automatically released. A new run on the same still-reserved target will block. Exclusive writer qualification is an operator declaration rather than a distributed lock.

The Google product path has mock HTTP and runtime tests. The separately reviewed harness validated the underlying Google operations live. This application path still needs end-to-end live conformance on separately approved resources. It has no general Google planner, shared-writer guarantee, automatic credential refresh, or autonomous repair of uncertain Calendar actions.

## Offline Google interruption demo

```powershell
.venv/Scripts/python -m experiments.google_product_mock_demo --data results/google-product-mock --port 8766
```

Open `http://127.0.0.1:8766`. The header identifies the **Mock Google demonstration**. Preview the default goal, approve simulated writes, and click **Pause after first write**. The Sheet has committed to a separate local mock state file. The controller has persisted its intent and has no acknowledgment recorded. Stop the process and run the same command again with the same data directory. Select **Run or resume**. The Sheet should show recovered by read-back, and Calendar should show verified. Use a new data directory for a fresh demo. This entry point has a synthetic credential and no Google network transport or OAuth client. The live application's API rejects interruption requests.

## Local HTTP disclosure boundary

The API returns the exact target and payload once in the approval preview. Task rows and timeline entries use task names. OAuth material, witness signatures, account subjects, provider bindings, source identifiers, and internal operation IDs stay out of the browser response. The local approval preview intentionally displays the exact workbook, row, Calendar and event target. It should not be included in screenshots for external distribution. The browser remembers only the last run ID per mode, and request logging omits paths and payloads.

The approval remains bound to the run's provider account, configured targets and witness key. A missing or ambiguous read-back cannot clear a durable intent. A Calendar acknowledgment recorded before failure is still subject to read-back. An unacknowledged Calendar dispatch remains unresolved even if a matching event is visible. Use the same ledger on restart, and keep the qualified resource exclusive to this installation during execution and reconciliation.
