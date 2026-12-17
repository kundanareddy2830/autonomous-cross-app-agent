# Live planner product checkpoint

The two authorized previews used Groq SDK 1.7.0 with `openai/gpt-oss-20b`. The numbers below come from the original run before the validation and checklist fixes.

| Objective | Preview seconds | Outcome | Token usage |
|---|---:|---|---|
| Reviewer reference using experimental data and study scope | 3.615 | Local HTTP 400, no approved plan or outputs | Unavailable |
| Warehouse handoff checklist and separate CSV export | 2.852 | Three verified local files, 0.376 seconds of resumed approval and execution | 518 prompt, 566 completion |

The warehouse graph extracted handoff text, used the verified result for a checklist, and exported the stock table independently. The ledger recorded three unique intents and eleven verification reads. All three file hashes matched the operation receipts. The exported CSV matched the source rows. The original checklist preserved all three substantive source lines and also included an unwanted document heading.

The audit script initially retained the colon in a source alias when slicing the `drive:` prefix. It now removes the complete prefix. Execution resumed from the saved warehouse plan. The reviewer error response retained neither the rejected proposal nor a specific graph error. Its exact cause cannot be reconstructed from the archive. Current diagnostics expose safe schema paths and constraint failures.

| Local evidence under `results/live-planning-sdk-01/` | SHA-256 |
|---|---|
| `live-audit.json` | `d9909a1eabf53d1d4f0f78d2cd5039162651721c34eab943be4c941bb9245ba4` |
| `warehouse-final.json` | `380415b6b327742892b697228dad3c520ee25ec069bb927430200f5a0ef9e397` |

These records describe the original files. The corrected checklist and mixed Google/local graph were exercised separately with offline fixtures.
