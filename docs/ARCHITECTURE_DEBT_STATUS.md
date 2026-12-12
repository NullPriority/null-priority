---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "08732d7db1501b9e9b5446c0aedd5300301054aaeb429d7ebd3beb9b1257330d"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `08732d7db1501b9e9b5446c0aedd5300301054aaeb429d7ebd3beb9b1257330d`

## Current top-level state

- Production logical lines: `687069`
- Engine logical lines: `6503`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `218`
- Registered runtime components: `489`
- Oversized production modules: `8`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
