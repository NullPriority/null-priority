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

## Meridian development showcase

Start the local web development server with `npm run dev --prefix web`. In an
isolated headless context, open `/tabletop-showcase` with the `showcase` query
parameter set to one. The showcase
uses fictional tables and card offers with an in-memory selection and activity
log. It needs no account or game server. The card art atlas is a raster export
of the original illustrations in the [design study](../docs/design/tabletop-ui-v2/study.html).
The showcase is only available in Vite development mode.

### Interaction lab

Open `/tabletop-showcase` with the `showcase` and `lab` query parameters
set to `1` on that Vite server. Choose a
fixture, perspective and lifecycle. Open **Catalogue** to search by family,
operation or ID. The results separate intended interactions from contract
failures. Opening a family example uses a synthetic snapshot. Check the
[generated report workflow](../docs/testing/interaction-coverage.md#browser-interaction-evidence)
for call and completion diagnostics. The preview uses the production adaptive
decision surface, local decision hook and result tray. Its command transport
is an in-memory fixture. Every answer stays local. Switch to **Completed** for
an independent snapshot of the public vote or secret reveal. Dice and coins
start with results. **Overflow** exercises large targets, piles and dice.
**Reconnect** simulates an uncertain first answer for decisions or duplicate
delivery for dice. **Reset** clears the draft and command preview.

Run `npx playwright test interaction-lab.spec.ts outcome-tray.spec.ts` from
`web` in the prepared checkout. Set `QUORUNE_PLAYTEST_FIREFOX=1` to include
Firefox and `NP_LAB_CAPTURE` to a local directory for Chromium snapshots.
These synthetic examples establish component behavior only.

For real browser witnesses, select a prepared compact fixture database
with `MTG_CARD_DB` and run from `web` in PowerShell.

```powershell
$env:MTG_E2E_INTERACTIONS = "1"
$env:QUORUNE_PLAYTEST_FIREFOX = "1"
npx playwright test --grep "@interaction-live" --trace off
```

Use the optional `MTG_PLAYWRIGHT_JSON` output path to collect a local
report. Keep it outside the source tree. The interaction catalogue accepts
`--browser-report` for each separate run. Treat the original Playwright
output as private. The lab also exercises paged combat damage, pool
spending, mana production and ordered references in `interaction-controls.spec.ts`.

Only the isolated Playwright launcher installs the scene endpoint. Each
test creates independent browser sessions for four pilots and a spectator.
Game actions, authorization, delivery, journal pages and reconnects use
the production server. Keep traces and runtime databases local.

## Start a connected Meridian game

Meridian opens at `/` and `/tabletop` by default. Use the
[local setup instructions](../README.md#play-locally) to start the server,
then open a match as a guest or sign in to your account.
To try both renderers, set `$env:VITE_TABLETOP_DUAL_RENDERER = "1"` before
starting Vite or building the browser bundle. Classic then opens at `/`,
Meridian opens at `/tabletop`, and the match toolbar offers a renderer switch.
Both renderers use the same match connection, decisions and companion windows.

The connected table shows the live hand and the offers issued by the match.
The board draws on demand through a pitched orthographic WebGL scene.
A browser without a usable context gets the same card and zone controls in
the DOM. The match still uses the shared decision components.
The phase and match menus in the development showcase use sample state.
