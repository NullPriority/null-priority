---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "d5c9cf4b4b275f83c3d229e7e7df6a8ec130f7afbc715b7f549dee24c5431056"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `d5c9cf4b4b275f83c3d229e7e7df6a8ec130f7afbc715b7f549dee24c5431056`

## Current top-level state

- Production logical lines: `722641`
- Engine logical lines: `6503`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `218`
- Registered runtime components: `490`
- Oversized production modules: `9`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
