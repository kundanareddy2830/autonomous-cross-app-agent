# Autonomous Cross-Application Agents for Reliable Long-Horizon Task Execution

Workspace Agent runs staged workflows from a local browser. It checks task dependencies, records approved operations, and verifies outputs before releasing dependent work. The [product release guide](docs/PRODUCT_RELEASE.md) covers the core application. The [tool guide](docs/TOOL_EXPANSION.md) covers optional Google, research, browser and Windows automation setup and limits.

## Windows setup

From the repository root in PowerShell, start the primary single-operator app:

```powershell
.\start.ps1 -SingleOperator
```

Enter the Groq key at the local prompt and open `http://127.0.0.1:8765`. No registration is needed. The app reuses an existing private Google profile when available. See the [single-operator runbook](docs/FINAL_LIVE_ACCEPTANCE.md#primary-single-operator-startup) for connected apps and exact action approvals.

For a first installation with Python 3.13, install the pinned product dependencies:

```powershell
.\start.ps1 -Install
```

Running `.\start.ps1` without flags opens the separate offline demonstration. It needs neither a Google account nor a model key.

For separate signed-in workspaces and optional Groq dictation, run `.\start.ps1 -Dynamic -Accounts -Voice -EnableManagedFiles`. See the [local accounts guide](docs/LOCAL_ACCOUNTS.md) for ownership boundaries and migration from a single-operator workspace.
