---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "9f28024a3f666a36cc3bea6f571b1b1bee8d8eaad960bf4d08c90f16b0b1ad40"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `9f28024a3f666a36cc3bea6f571b1b1bee8d8eaad960bf4d08c90f16b0b1ad40`

## Current top-level state

- Production logical lines: `648438`
- Engine logical lines: `6511`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `218`
- Registered runtime components: `479`
- Oversized production modules: `8`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
