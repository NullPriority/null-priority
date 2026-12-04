---
title: "Server"
status: "current"
authoritative_source: "server app, room store, and game actor"
verified: "2026-12-01"
audience: "server contributors"
maintenance: "hand-maintained"
---

# Server

[Project README](../README.md) · [Architecture](../ARCHITECTURE.md) · [Agent instructions](AGENTS.md)

FastAPI and Uvicorn serve HTTP and WebSocket clients. SQLite stores accounts,
rooms, and other server data. The game actor serializes accepted commands for
each match and delegates legality and mutation to the Python rules engine.

Start with [app.py](app.py) for runtime composition and transport,
[request_auth.py](request_auth.py) for caller identity,
[permissions.py](permissions.py) for role checks, and [store.py](store.py) for
control-plane persistence.

For operator-requested restarts, run the [managed startup procedure](../docs/operations/local-app.md#graceful-operator-restart).

| Contents | Purpose |
| --- | --- |
| [Server runtime](../docs/architecture/server-runtime.md) | Request authentication, command ownership, and persistence. |
| [Protocol](../docs/reference/protocol.md) | Transport shapes, capability submission, and reconnect behavior. |
| [Local operation](../docs/operations/local-app.md) | Startup, pinned local data, and recovery. |
| [Rules engine](../quorune/README.md) | Authoritative gameplay and replay. |
