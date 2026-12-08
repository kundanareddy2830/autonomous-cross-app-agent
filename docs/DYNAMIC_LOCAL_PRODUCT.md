# Dynamic local workspace

This product mode accepts a natural-language objective and asks a configured model to return a bounded DAG using the local tool registry. The model receives the objective, allowlisted filenames, available field names and tool descriptions. File values stay on the machine. Avoid including confidential details in the objective or filenames when using a hosted endpoint.

The structured plan passes strict validation for tool names, references, input formats, DAG order, cycles and size. The existing Enhanced PPAE HorizonRuntime handles exact stage approvals, dependency readiness, budget charges, durable intents, scoped revalidation and continuation.

### Connected Google sources

Use a fresh workspace and add the existing `--google-profile`, `--google-client` and `--google-witness-key` options to the dynamic launch command only when the corresponding connection is authorized. Use **Connect Google** to connect the configured account. The dynamic planner sees source aliases and field names. The provider fetches their values during execution and revalidation. A node can bind any combination of these fields, allowlisted local fields and verified predecessor results within its tool's input limit.

| Source alias | Available fields | Resource contract |
|---|---|---|
| `google-drive` | period, revenue | Configured Drive JSON report |
| `google-sheet` | period, revenue | Configured Sheet row with verified operation witness |
| `google-calendar` | summary, start, end | Configured confirmed event with matching identity and window |

For example, a report can combine `input:google-drive.revenue` with `task:local-analysis.result` and feed a slide outline. The private workspace binds to the existing Google profile and signing key across restarts. Disconnection or insufficient source evidence blocks dependent work.

The registered operations `read-google-drive`, `read-google-sheet` and `read-google-calendar` each materialize their resource as a local two-row CSV. Their ordered inputs follow the fields in the table. A downstream task can use `task:<read-task-id>.result`. Each read uses the existing connected Google provider. The current account connection uses its existing OAuth scope set, which includes write-capable scopes.

### Approved writes in a mixed graph

Add `--enable-dynamic-google-writes` to enable writes for a qualified exclusive-writer profile. Use the same workspace and profile on restart. The profile reserves one empty Sheets row and one unused Calendar event ID and time window. `write-google-sheet` takes a period and exact integer revenue. `insert-google-event` takes a short verified summary. The plan cannot pick new remote destinations. Inspect the exact staged Google payload and destination, tick the separate Google approval box, and advance. The application rechecks the approved dependency chain and destination before dispatch. Keep one writer for the reserved resources, including across workspaces.

The Sheets batch commits data and its operation witness together. The Calendar insert uses independent event read-back and a recorded acknowledgment. If the acknowledgment is lost, the action remains uncertain and blocks its dependents. Both tools record durable intents and hold their reservation after an unresolved write.

### DOCX, PDF, XLSX and PPTX

Install the pinned product dependencies with `.venv/Scripts/python -m pip install -r requirements-product.lock`. Allowlist the source files on launch with `--local-input filename`. Office and PDF inputs are limited to 2 MB. DOCX extracts paragraphs and tables. PDF extracts selectable text from up to 40 pages. PPTX extracts text frames from up to 60 slides. XLSX reads a single values-only sheet into CSV. OCR, formula evaluation, and layout reconstruction are outside these tools' scope.

The graph can create Word documents, ASCII text PDFs, literal-cell workbooks, and briefing slides. The application records the original file hash for each directly bound Office or PDF input. Output verification reopens the generated format and checks its stored receipt. Verify factual interpretation and presentation quality before distribution. The workflow view offers a download for each currently verified local deliverable and can reopen a run by its saved ID.

The offline mixed-workflow demonstration is covered by `test_office_and_connected_mutations_in_one_dynamic_graph` in `tests/test_google_live_product.py`. It profiles a workbook, combines its output with a Word brief into a PDF, exports a results workbook, and creates a deck that depends on verified Sheets read-back. The same graph inserts a mock Calendar event and can produce a Word decision record from verified event evidence. The test checks both Sheets and Calendar acknowledgment loss across runtime reopen.

Checklist read-back checks source item coverage and excludes Markdown ATX headings. CSV export read-back checks cell equivalence after spreadsheet escaping. A matching file hash establishes byte integrity. The other transformations have no independent assessment of factual or editorial quality.

## Start on Windows

Use the repository's Python 3.13 virtual environment and pinned dependencies. Choose a private workspace folder such as `results/my-local-run`. Create `inputs` inside it and copy in the specific files to allow. Filenames must use lowercase ASCII and a supported extension. Each input is limited to 16,000 characters. The supported types are UTF-8 TXT, Markdown, CSV and JSON. JSON objects expose top-level string and integer fields separately. Other documents and the entire JSON representation can be used as text.

Configure `PPAE_LLM_ENDPOINT`, `PPAE_LLM_MODEL` and `PPAE_LLM_API_KEY` privately in the launching shell, using an authorized HTTPS JSON-mode Chat Completions endpoint. Do not store the key in the workspace or paste it into chat. The explicit request limit controls the maximum number of hosted planning calls per server process.

For Groq, install the product dependencies with `.venv/Scripts/python -m pip install -r requirements-groq.lock`. Set the endpoint to `https://api.groq.com/openai/v1/chat/completions` and the model to `openai/gpt-oss-20b`. The product selects Groq SDK 1.7.0, passes the origin as the SDK base URL and verifies the final request destination. Keep `GROQ_LOG` and `GROQ_CUSTOM_HEADERS` unset. Each preview consumes one request from the process limit, including a failed attempt. Approving and advancing an existing plan uses local tools. Other configured providers use the original HTTPS adapter.

```powershell
.venv/Scripts/python -m backend.product.server `
  --data results/my-local-run --allow-hosted-planner --hosted-request-limit 5 `
  --local-input review.json --local-input results.csv
```

Open http://127.0.0.1:8765. Enter an objective and select **Preview plan**. Review the task graph and local file actions. Each approval binds the tool, target, input references and exact observed values by digest. Approve the displayed stage, then select **Run or resume**. Review and approve new stages as verified predecessors release them. User deliverables are saved under `outputs/<run-id>` in the chosen workspace. The interface lists the paths for verified outputs.

To resume after interruption, restart the server with the same workspace and input allowlist, open the same localhost address and use **Run or resume**. Preserve the runtime SQLite ledger, artifact receipt SQLite database, input files and output files together. The single-user workspace must remain private. Do not edit either database or move input/output paths while the server runs.

## What this mode can do

| Tool | Result |
|---|---|
| Extract text | Markdown with up to 24 source lines |
| Profile CSV | CSV column counts, numeric min/max and sums |
| Export CSV | Spreadsheet-compatible CSV with formula-like cells escaped |
| Write report | Markdown assembling verified input documents, excerpts or data |
| Write checklist | Markdown checklist from selected source lines |
| Write outline | Markdown slide outline from selected source lines |

The model chooses the workflow. The tools perform deterministic transformations. This mode does not perform semantic document analysis, generate PPTX/XLSX, run shell commands, browse arbitrary paths or authorize external effects.

## Reproduce the local product demonstration

The local evidence directory `results/dynamic-product-demo-01` retains the two Codex-generated plan replies, allowlisted inputs, verified outputs, SQLite ledgers and HTTP evidence. The demonstration replayed those replies offline. It did not make a hosted LLM request. To try the same plans without touching the evidence, copy the recorded plan file and input files into a new private workspace and launch the app there:

```powershell
.venv/Scripts/python -m backend.product.server `
  --data results/my-demo-copy --recorded-model-plans results/my-demo-copy/recorded-plans.json `
  --local-input review.json --local-input results.csv --local-input warehouse.csv --local-input handoff.md
```

Copy an exact objective from `recorded-plans.json`. The first produces six outputs for study review, including a fan-in report and slide outline. The second produces three inventory outputs and explicitly reports unsupported email delivery. The localhost API demonstration stopped the process after the first file write and before the runtime acknowledged it. It reopened the same ledger, reconciled the file and then finished the remaining approved stages.

## Evidence boundaries

The local adapter creates new files exclusively and uses a separate receipt to associate the operation, exact inputs and file digest. Independent file read-back must match the receipt. File creation and the SQLite receipt are separate commits. An interruption inside that gap leaves an unresolved operation, which the runtime will not replay. The local receipt does not inherit the qualified atomic Sheets witness guarantee. This is a trusted, single-user workspace with guards for existing links, junctions, multihardlink files and reserved filenames. It is not designed for hostile concurrent filesystem changes by another local process.
