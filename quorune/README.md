---
title: "Rules engine"
status: "current"
authoritative_source: "quorune engine, rules owners, and replay code"
verified: "2026-12-01"
audience: "rules and engine contributors"
maintenance: "hand-maintained"
---

# Rules engine

[Project README](../README.md) · [Architecture](../ARCHITECTURE.md) · [Agent instructions](AGENTS.md)

`CommanderEngine` owns match state. Typed rule queries and mutation owners
implement the game. Session code connects issued decisions to commands, and
projection sends a separate authorized view to each principal.

Start with [engine.py](engine.py) for orchestration, [session.py](session.py)
for command and decision handoff, and [runtime.py](runtime.py) for the match
actor. The [rules kernel guide](../docs/architecture/rules-kernel.md) maps
individual mechanics to their typed owners.

| Contents | Purpose |
| --- | --- |
| [Semantic compiler](compiler/README.md) | Convert pinned Oracle text into executable card descriptors. |
| [Implement a card](../docs/extension/card-implementation.md) | Diagnose coverage and extend a mechanic. |
| [Rules kernel](../docs/architecture/rules-kernel.md) | Find rules, event, and mutation owners. |
| [Game Record and replay](../docs/reference/game-record.md) | Preserve exact commands, state hashes, and compatibility. |
| [Loop shortcuts](../docs/architecture/replay.md#repeated-actions) | Trace witnessed repeats, compact records, and priority holds. |
