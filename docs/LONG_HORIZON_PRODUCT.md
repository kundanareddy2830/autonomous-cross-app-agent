# Offline long-horizon product checkpoint

## Architecture decisions

The accepted live product uses one Drive report, one fixed Sheet row, one event ID and a catalog route that selects applications. Its ordinary Google configuration also has one writer qualification and one allowlist of exact destination identities. The original localhost product chooses one task per application and previews its writes together. Those limits come from the catalog, adapter configuration and product workflow shape. They are separate from the atomic witness and confidence rules.

The new offline mode adds typed catalog tasks with unique IDs, field bindings and a validated DAG. The UI still uses the product HTTP server. The horizon runtime reuses the existing SQLite run and event storage, trusted observation interface, account binding, recovery policy and simulated atomic Sheets provider. It has a separate ledger and simulated provider database. The original simulator and live Google modes retain their existing entry points. Pinned evaluator, verifier, runtime, frozen policies and live harness source remain unchanged.

Each task corresponds to a distinct artifact write. A task names fields from source documents or observed predecessor artifacts. The runtime validates all references and traverses the DAG in deterministic order. It derives the exact next-stage payload from current observations and waits for human approval of the displayed stage. Previously approved values cannot authorize a different payload. Approval and intent are durable. The mutation debit, intent and run state commit together before dispatch.

Approving a saved display records that exact historical grant. The execution pass revalidates its inputs before acting. A confirmed payload mismatch retires the unused grant and logs the retired payload. Even if the source later returns to its old value, the task needs a new approval after revalidation. A dispatched target cannot be approved again. On resume the original approved payload and operation must agree with the durable intent. A mismatched snapshot and ledger block the run. Failure to persist a claim rolls back the intent, dispatch snapshot and mutation charge together. Reads that succeeded earlier in the pass remain charged.

After interruption, the runtime probes saved intents and never automatically replays a missing or ambiguous effect. A Sheet requires its original authenticated witness. Other offline adapters expose trusted native operation IDs. No claim is made that Calendar or Gmail exposes an atomic witness on a live service. Scope is evaluated recursively through dependency fields. If one parent field becomes invalid, a dependent can reuse another field only when the parent operation still verifies against its exact original payload and the sources in that field's dependency chain still agree. If the parent evidence itself fails, no fields are released. Every new pass obtains bounded current observations. Reads across different objects are not a single transactional snapshot.

The default budget is 400 charged calls for each public demonstration. Every provider read and mutation attempt is charged. Approval review is a human boundary and is separate from a tool call. Durable intents stay reserved. Changed data on an already-dispatched target does not authorize an overwrite, rollback, or automatic repair.

## Development workflows and topology

| Family | Goal examples | Tasks | Depth | Dependency edges | Fan-out nodes | Fan-in nodes | Roots |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Business reporting | Publish actuals, schedule variance review, draft the review brief | 3 | 3 | 2 | 0 | 0 | 1 |
| Employee onboarding | Register an analyst, reserve orientation, prepare access and manager materials, draft the welcome | 6 | 4 | 8 | 2 | 3 | 2 |
| Inventory management | Publish stock counts, record supplier lead times, schedule receiving, assemble buyer and warehouse handoff | 12 | 7 | 19 | 6 | 7 | 3 |
| Project coordination | Register design and build, plan testing and rollback, schedule readiness and training, prepare handover | 20 | 11 | 36 | 13 | 12 | 4 |

Depth counts task nodes on the longest path. Fan-in and fan-out count nodes with degree greater than one. Reads, verification, approvals and bookkeeping are excluded from all task counts. Tests check the resulting provider rows and their operation IDs separately from agent status. These are four authored product development workflows, with family and size confounded by design. They are engineering demonstrations rather than evidence of a horizon effect.

## Windows demonstration

```powershell
.venv/Scripts/python -m backend.product.server --long-horizon --data results/product-horizon-demo --port 8767
```

Open `http://127.0.0.1:8767`. Select **Project coordination** and click **Preview plan**. The UI shows unique task IDs, dependencies, graph measures and only the exact writes currently ready for approval. Approve the displayed stage, then select **Run or resume**. Review and approve each newly derived stage as it appears. The fan-in steps wait for verified fields from multiple predecessors.

To demonstrate interruption, approve a stage and use **Pause after first write**. Stop the server with Ctrl+C and reopen it with the same data directory. Click **Run or resume** to independently read back the pending effect. You can repeat this at a later stage. Preserve both `horizon.sqlite` and `horizon-provider.sqlite` across restart. Use a fresh data directory to start over. Do not use multiple servers on one data directory.

This mode uses deterministic natural-language catalog selection. Hosted planning remains separately available in the narrow product mode as a model-assisted catalog route. The horizon catalog does not generate arbitrary DAGs from an LLM. Google mode remains explicit and limited to the accepted one-row and one-event profile. This change runs no external API calls and adds no runtime dependencies.

## Proposed independent horizon-scaling evaluation

**Question.** On unseen workflows, how do completion, retained verified work and verification cost change with task count, dependency depth and fan-in, and how much does the frozen evidence contract contribute under matched fault exposure?

1. **Freeze first.** Have an external reviewer author and seal 16 assignments after the code, contracts, evaluator, exclusions and budgets are frozen. Cross four families with four task counts (3, 6, 12, 20). Vary depth and branching separately where feasible at each count and publish the individual topology measures. The supplied catalog is development-only and must not be used as unseen data.
2. **Matched controls.** Compare scoped versus whole-artifact invalidation with identical operation evidence, then compare operation-bound evidence versus ordinary read-back with the scheduler and approval policy fixed. Keep a capability-matched field-aware reference with the same witness as a check for policy equivalence. Give each arm identical cached plans, approvals, provider affordances, initial state, budgets, and exposure opportunities within each assignment. Exact stage approvals should be scripted by the evaluator without providing evidence or authorizing changed payloads.
3. **Predefine faults and denominators.** Allocate clean runs, lost acknowledgments before and after commit, interruption after durable intent, relevant and unrelated scoped edits, and missing or conflicting evidence across families and shapes. Use stable task/operation boundaries and log actual delivery and read opportunities. Predefine the post-commit recovery subset. Report all assigned, completed, eligible, mismatched, and missing runs. Use paired completion cells and an all-completed sensitivity comparison. Keep infrastructure-only whole-pair retry separate from runtime retry.
4. **Score independently.** Require goal artifacts with expected contents, the necessary prerequisite evidence chain and exact external commit counts. Score recovery per matched fired fault, retained valid work per previously verified and still-valid task, unsafe attempts and effects, duplicate dispatches and effects, and intervention per run. Report all provider calls, verification calls, and wall-clock time separately from graph measures. Negative controls should include missing evidence, duplicate ambiguity and budgets too small for safe verification. Keep severe faults offline.
5. **Interpret per family and shape.** Publish raw paired rows, case-level failures and cost by action role. Avoid IID inference on a small purposive roster. Do not attribute differences to task count when depth or fault location also differs. Require separate custody sign-off and authorization before any independent execution.

No independent assignments have been authored, inspected or executed as part of this change.
