---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "3a05e94062cb5d911b5d99240de673e7b44fbe7345f3c7843e3d35813e3b774f"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `3a05e94062cb5d911b5d99240de673e7b44fbe7345f3c7843e3d35813e3b774f`

## Current top-level state

- Production logical lines: `754978`
- Engine logical lines: `6509`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `218`
- Registered runtime components: `496`
- Oversized production modules: `9`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
