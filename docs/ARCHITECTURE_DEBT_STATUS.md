---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "91553b9924239edb06f74121606f26322f292dbda3eb2181baa31d3bebdf0c0c"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `91553b9924239edb06f74121606f26322f292dbda3eb2181baa31d3bebdf0c0c`

## Current top-level state

- Production logical lines: `753281`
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
