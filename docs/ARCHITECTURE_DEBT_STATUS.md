---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "287eb364e66c3b17d7e3407340a7251ddfbcf0a6395241d5719abc2316b0205b"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `287eb364e66c3b17d7e3407340a7251ddfbcf0a6395241d5719abc2316b0205b`

## Current top-level state

- Production logical lines: `595157`
- Engine logical lines: `6444`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `212`
- Registered runtime components: `447`
- Oversized production modules: `4`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
