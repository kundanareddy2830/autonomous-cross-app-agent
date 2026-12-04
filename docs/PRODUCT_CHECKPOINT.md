# Product checkpoint 1

Run `python -m backend.product.server` from the repository root and open `http://127.0.0.1:8765`. The app uses a fixed local quarterly report and an offline, restricted goal router. Preview the plan, inspect and approve the exact simulator writes, then choose **Pause after first write**. Stop the server and launch it again with the same data directory. The browser resumes the saved run. Select **Run or resume** to independently verify the first write and finish the remaining tasks. For a fresh isolated demonstration, choose a new `--data` directory.

## Integration decision

The product branch starts from main. PRs #17 and #18 remain stacked experimental drafts and can be reviewed independently. The product runtime implements the relevant verification and accounting principles without depending on the v3 selector or journal. Frozen executor and benchmark code remain separate.

The product SQLite database is the authoritative execution ledger. It records the plan preview, exact grants, dispatch intents, budget debits, and verification decisions. The second SQLite file represents the simulator's provider objects. That file is where the simulator models remote commitments independently of the execution process. Run one local server per data directory. There is no concurrent worker ownership protocol.

The product provider port separates read-back from write requests. The current adapter can match a deterministic target and operation identity and verify actual fields. This is a simulator guarantee. A missing or mismatched read leaves a durable unresolved intent and prevents replay while independent approved work can continue. A source change invalidates only payloads with changed relevant fields and tasks whose dependencies cannot be reverified. The UI displays simulation, exact proposed writes, remaining calls, task states and the evidence timeline.

## Limits and research hypothesis

This checkpoint uses deterministic offline routing over sample Sheets, Calendar and draft artifacts. It does not demonstrate hosted LLM planning, real Google writes, OAuth, multiple users, or editing an approved workflow in place. The real adapter phase must implement the account-bound capability and evidence rules per provider and fail closed when those rules are unavailable. The initial live scope is Drive reads, an app-owned Sheets range, and an explicitly authorized test calendar. Gmail draft access depends on consent and documented reconciliation behavior.

**Hypothesis.** Under equal plans, grants, capabilities, read opportunities and budgets, provider-specific evidence binding increases independently verified completion after ambiguous writes and restarts relative to a generic verified executor. Measure unsafe attempts, duplicate commits, actual calls, interventions and preserved valid work separately. Keep the selector fixed in this comparison. These simulator checks cover correctness and establish no performance advantage. The older cohort remains exposed and no independent benchmark should run until review and explicit approval.
