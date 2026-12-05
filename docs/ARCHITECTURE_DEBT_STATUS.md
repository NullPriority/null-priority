---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "2053489ceea5a14a3cc040cf8c7f59cfae0af0b0ff9b6dd6e87583acf706a215"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `2053489ceea5a14a3cc040cf8c7f59cfae0af0b0ff9b6dd6e87583acf706a215`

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
