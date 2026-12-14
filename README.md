# Autonomous Cross-Application Agents for Reliable Long-Horizon Task Execution

Workspace Agent runs staged workflows from a local browser. It checks task dependencies, records approved operations, and verifies outputs before releasing dependent work. The [product release guide](docs/PRODUCT_RELEASE.md) covers the core application. The [tool guide](docs/TOOL_EXPANSION.md) covers optional Google, research, browser and Windows automation setup and limits.

## Windows setup

From the repository root in PowerShell:

```powershell
.\start.ps1 -Install
```

Install Python 3.13 before the first run. Open `http://127.0.0.1:8765` and choose an offline workflow example. On later runs, use `.\start.ps1`. The default mode needs neither a Google account nor a model key.

For separate signed-in workspaces and optional Groq dictation, run `.\start.ps1 -Dynamic -Accounts -Voice -EnableManagedFiles`. See the [local accounts guide](docs/LOCAL_ACCOUNTS.md) for ownership boundaries and migration from a single-operator workspace.
