---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "5141fcd93c36727f01769761d59b41ef33f7ff2237d7c4d40402b7112d6ca631"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `5141fcd93c36727f01769761d59b41ef33f7ff2237d7c4d40402b7112d6ca631`

## Current top-level state

- Production logical lines: `537342`
- Engine logical lines: `6441`
- Direct GameState-write heuristic: `67`
- Registered typed semantic handlers: `206`
- Registered runtime components: `424`
- Oversized production modules: `3`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
