---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "f808f3745073b772f09c88eed198d04bf78f8bfa963cc9e034e4a9e345beb55f"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `f808f3745073b772f09c88eed198d04bf78f8bfa963cc9e034e4a9e345beb55f`

## Current top-level state

- Production logical lines: `569466`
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
