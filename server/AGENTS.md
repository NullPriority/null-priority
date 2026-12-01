---
title: "Server instructions"
status: "current"
authoritative_source: "scoped server contribution and verification policy"
verified: "2026-12-01"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Server instructions

Read [server runtime](../docs/architecture/server-runtime.md),
[visibility](../docs/architecture/visibility.md), and the
[protocol reference](../docs/reference/protocol.md) for the affected endpoint.
The transport derives identity. Project every response for the authenticated
principal, including spectators and reconnects, and keep command consumption,
persistence, and acknowledgement in the existing serialized game owner.
For persisted games, also read the [Game Record contract](../docs/reference/game-record.md).
Use isolated ports and launch local checks with `python -m server --no-open`
from the worktree environment.
