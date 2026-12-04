---
title: "Web client"
status: "current"
authoritative_source: "web package manifest and browser routes"
verified: "2026-12-01"
audience: "browser contributors"
maintenance: "hand-maintained"
---

# Web client

[Project README](../README.md) · [Architecture](../ARCHITECTURE.md) · [Agent instructions](AGENTS.md)

The React and TypeScript app uses Vite. It displays each principal's projected
game state, submits issued capabilities, and receives server updates over
WebSockets.

Start with [App.tsx](src/App.tsx) for application state, [Lobby.tsx](src/Lobby.tsx)
for the lobby and account entry points, and [api.ts](src/api.ts) for the HTTP
client. Wire types come from the versioned schemas under [schemas](../schemas/).

| Contents | Purpose |
| --- | --- |
| [Browser guide](../docs/product/browser.md) | User flows for rooms, decks, play, and replay. |
| [Protocol](../docs/reference/protocol.md) | Server contract used by browser actions. |
| [Visibility](../docs/architecture/visibility.md) | Principal projections and hidden information. |
| [Contributing](../CONTRIBUTING.md) | Type checks, headless tests, and setup. |
