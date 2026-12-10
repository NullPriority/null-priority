---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "1a03cd4ef564c4076d36f7df20b661c64a126105258aac4dce3679f6287cb229"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `1a03cd4ef564c4076d36f7df20b661c64a126105258aac4dce3679f6287cb229`

## Current top-level state

- Production logical lines: `650601`
- Engine logical lines: `6518`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `218`
- Registered runtime components: `479`
- Oversized production modules: `9`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
