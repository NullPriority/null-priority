---
title: "Architecture debt status"
status: "generated"
authoritative_source: "coverage/architecture-audit.json"
verified: "1121c5f0a93ba1d9f56e892e2d91d8de9350dff97e276047f0dee6aa68ddf670"
audience: "maintainers and rules contributors"
maintenance: "generated"
generated_source: "coverage/architecture-audit.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write"
---

# Architecture debt status

Source fingerprint: `1121c5f0a93ba1d9f56e892e2d91d8de9350dff97e276047f0dee6aa68ddf670`

## Current top-level state

- Production logical lines: `570168`
- Engine logical lines: `6439`
- Direct GameState-write heuristic: `66`
- Registered typed semantic handlers: `211`
- Registered runtime components: `440`
- Oversized production modules: `3`

## Top blockers

- None detected by the configured architecture policy.

Complete module, symbol, ownership, test, and documentation inventories are in the [machine-readable architecture audit](../coverage/architecture-audit.json).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_architecture_audit.py --write
```
