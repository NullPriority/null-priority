---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "8ed6c99f6389b3886b784d305a3e484dc2e2ad6d8f52c5c23533fcd3c96c95af"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `8ed6c99f6389b3886b784d305a3e484dc2e2ad6d8f52c5c23533fcd3c96c95af`

## Current top-level state

- Production logical lines: `633818`
- Engine logical lines: `6490`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `215`
- Registered runtime components: `461`
- Oversized production modules: `9`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
