# Autonomous Cross-Application Agents for Reliable Long-Horizon Task Execution

This project builds an autonomous cross-application agent that plans, executes, and verifies multi-step workflows. Progress-Preserving Adaptive Execution (PPAE) is the agent's proposed reliability mechanism for preserving valid work and adapting when conditions change. Module 1 supplies validated interfaces and tests. See the [master specification](docs/MASTER_PROJECT_SPECIFICATION.md) and [progress log](docs/PROGRESS.md).

## Windows setup

From the repository root in PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest
```

The project targets Python 3.13 and was scaffolded with 3.13.2. Virtual environment activation is optional. If frontend tooling is added later, invoke `npm.cmd` in PowerShell.
