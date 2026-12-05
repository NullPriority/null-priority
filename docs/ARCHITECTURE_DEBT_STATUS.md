---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "1429217fb2653965483dbd41ac5068c21e07a00f157ffa6e4ded0cd49d20c882"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `1429217fb2653965483dbd41ac5068c21e07a00f157ffa6e4ded0cd49d20c882`

## Current top-level state

- Production logical lines: `634651`
- Engine logical lines: `6506`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `217`
- Registered runtime components: `477`
- Oversized production modules: `10`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
