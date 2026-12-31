---
title: "Null Priority"
status: "current"
authoritative_source: "product entry point, supported profile, and local startup workflow"
verified: "2026-12-01"
audience: "new users and contributors"
maintenance: "hand-maintained"
concern: "project-overview"
---

# Null Priority

Null Priority is an experimental multiplayer card-game platform for playing
Magic: The Gathering Commander. The server enforces the supported rules,
keeps each player's private information scoped to that player, and records
games for deterministic replay.

Four-player Free-for-All Commander is the primary supported format. A narrower
duel profile supports local testing and play. Unsupported material interactions
fail trusted preflight or stop before changing game state. See the current
[platform scope](docs/development/ci-pipeline.md#generated-reports),
[rules scope](docs/RULES_COMPLETENESS_STATUS.md), and
[compiler coverage](docs/development/ci-pipeline.md#generated-reports).

## Play locally

Install CPython 3.12.x and Node.js 24 with npm to build and run a Windows
checkout. Run these commands from the repository root.

```powershell
.\scripts\bootstrap_windows.ps1
.\.venv\Scripts\null-priority-server.exe
```

Open the URL printed by the server. The first run may need to download the
local card-data snapshot. Press `Ctrl+C` to stop the server.

The [browser guide](docs/product/browser.md) covers rooms, decks, and the game
table. For offline setup, troubleshooting, and recovery, see
[local operations](docs/operations/local-app.md).

## Contents

| Area | Start here |
| --- | --- |
| Full stack and request lifecycle | [Architecture](ARCHITECTURE.md) |
| Implement and verify a card | [Card implementation guide](docs/extension/card-implementation.md) |
| Game engine and semantic compiler | [Rules engine](quorune/README.md) |
| HTTP, WebSocket, and game sessions | [Server](server/README.md) |
| Browser app | [Web client](web/README.md) |
| Scryfall imports and SQLite snapshots | [Local card data](data/README.md) |
| Pinned rules and coverage evidence | [Rules metadata](rules/README.md) · [Mechanic contracts](mechanics/contracts/README.md) |
| Development and tests | [Contributing](CONTRIBUTING.md) |
| AI use in development | [AI declaration](AI-DECLARATION.md) |
| Detailed subsystem guides | [Documentation map](docs/index.md) |
| Agent navigation and security | [Agent instructions](AGENTS.md) · [Security policy](SECURITY.md) |

## License and affiliation

Null Priority is independent and unofficial. Wizards of the Coast and
Scryfall do not endorse it. The original software and documentation are
licensed under [Apache 2.0](LICENSE). Local card data and images are rebuildable
and stay outside the repository. See the
[third-party content boundary](docs/LEGAL_CONTENT_BOUNDARY.md) before
redistributing or deploying the application.
