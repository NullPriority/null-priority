---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "cb15c908f4c457ec6b2ca5136ed4ebb53dc6f4dbe0758a3c8892a33ad2b3c822"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `cb15c908f4c457ec6b2ca5136ed4ebb53dc6f4dbe0758a3c8892a33ad2b3c822`

## Current top-level state

- Production logical lines: `569470`
- Engine logical lines: `6440`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `210`
- Registered runtime components: `439`
- Oversized production modules: `3`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
