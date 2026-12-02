---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "2b27e233620d18a68453859246865e97310cccca408ecf33a281fb86d56b302a"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `2b27e233620d18a68453859246865e97310cccca408ecf33a281fb86d56b302a`

## Current top-level state

- Production logical lines: `620237`
- Engine logical lines: `6465`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `214`
- Registered runtime components: `451`
- Oversized production modules: `10`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
