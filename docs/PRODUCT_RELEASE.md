# Workspace Agent release candidate

## Run on Windows

Install Python 3.13. In PowerShell at the repository root, run `.\start.ps1 -Install` once. Open `http://127.0.0.1:8765`, choose an example and preview it. Approve the displayed stage, then choose **Run or resume**. On later starts use `.\start.ps1`. To stop, press **Ctrl+C** in its PowerShell window. Use `-Port` if the default port is occupied.

For a hosted plan, put local files in the workspace's `inputs` subdirectory and allowlist their filenames. For example:

```powershell
.\start.ps1 -Workspace results/my-workflow -InputFile brief.docx,sales.xlsx
```

Enter the Groq key at the hidden prompt. The default planning budget is one request. Use `-PlanLimit` to authorize a larger session budget. Each preview consumes one request, even if rejected. The model receives the objective and tool and source descriptors. Source contents stay in local execution.

For connected tools, add `-GoogleDirectory` with the approved private directory containing `profile.json`, `client.json` and `witness.key`. Keep all three outside the repository. Select **Connect Google**. Add `-EnableGoogleWrites` only for a qualified exclusive-writer profile. Google changes still require review of the exact payload and destination and explicit approval in the UI. Use the [Google setup guide](GOOGLE_PRODUCT_RUNBOOK.md) for OAuth and resource qualification.

## How the product fits together

| Layer | Responsibility |
|---|---|
| Local browser | Preview the graph, approve stages, inspect progress and download verified files |
| Planner | Hosted Groq proposals or deterministic offline examples, with strict tool, input and graph contracts |
| Dynamic product runtime | Add explicit writer dependencies when a same-resource read can safely use the verified writer result. Record any repair before approval |
| Enhanced PPAE | Revalidate approved fields, preserve verified work and record durable intents before dispatch |
| Local and Google providers | Read allowlisted sources, produce local outputs and read back approved effects |
| SQLite and artifact receipts | Preserve decisions and task state, record operation evidence and verify file hashes |

The existing [architecture notes](ARCHITECTURE.md) cover the underlying PPAE components. The [dynamic product guide](DYNAMIC_LOCAL_PRODUCT.md) details the connected contracts and provenance.

## Supported capabilities and limits

- Local workflows support text, Markdown, JSON, CSV, DOCX, selectable-text PDF, single-sheet values-only XLSX and text in PPTX slides. Native writers produce DOCX, ASCII PDF, literal-cell XLSX and PPTX. Generated briefing decks and reports are simple text layouts. Review factual interpretation and presentation quality before external use.
- The qualified Google profile supplies a selected Drive JSON report, one reserved Sheet row and one reserved Calendar event ID and window. Writes are limited to the reserved row and a single event without attendees or notifications. Sheets pairs the mutation with an operation witness. A Calendar write with missing acknowledgment remains uncertain even if matching content appears.
- The browser and run database are intended for one local operator. Save the run ID, workspace, Google profile and witness key for recovery. Use **Open saved run** and **Run or resume** after checking pending actions. The product has no shared-writer guarantee, OCR, spreadsheet formula evaluation or arbitrary SaaS access.

## Demonstration evidence

The approved integrated demonstration verified seven tasks, five local deliverables, and two Google effects in 24.66 seconds. The archived files, approvals, repair log and execution audit stay in the original local evidence workspace.

The release review reopened the original artifacts. The PDF correctly contains the brief and the revenue total of 42, though it displays raw CSV and a Markdown heading. The XLSX has a frozen header and filters, but its numeric profile is stored as text. The two-slide PPTX contains the persisted Q4 revenue result, with repeated titles and raw CSV and JSON in the body. These outputs demonstrate verified data flow and are suitable for review before presentation.
