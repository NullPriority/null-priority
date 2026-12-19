---
title: "Null Priority rebrand and compatibility status"
status: "current"
authoritative_source: "repository metadata, pyproject.toml, protocol identifiers, and maintained product surfaces"
verified: "2026-11-28"
audience: "users, maintainers, release engineers, and coding agents"
maintenance: "hand-maintained"
concern: "rebrand-status"
---

# Null Priority rebrand and compatibility status

## Public identity

| Surface | Value |
| --- | --- |
| Product | Null Priority |
| Repository | [NullPriority/null-priority](https://github.com/NullPriority/null-priority) |
| Previous repository URL | `https://github.com/NullPriority/quorune` redirects to the current repository |
| Planned public host | `nullpriority.com` |
| Browser and API titles | Null Priority and Null Priority Server |
| Preferred local commands | `null-priority` and `null-priority-server` |
| Compatible local commands | `quorune`, `simctl`, and `quorune-server` |
| Python distribution and import namespace | `quorune` |
| Private browser workspace package | `quorune-web` |
| Migration guide | [Migrating to Null Priority](MIGRATING_TO_QUORUNE.md) |

Null Priority is an independent implementation of parts of Magic: The
Gathering and Commander. Those names, along with Oracle, the Comprehensive
Rules, Scryfall, and Moxfield, describe third-party compatibility.

## Brand surfaces

The product name appears in the browser document, lobby, startup and recovery,
menus, companion windows, deck editor, shared decks, API title, launcher
messages, package description, and current documentation. The optional client
uses the display name **Null Priority Pilot Harness**. Its skill ID and path
remain `quorune-pilot-harness`.

Package and issue-tracker links use the current GitHub repository URL.
The Windows ZIP updater accepts the current and legacy archive root names
for the requested commit. See [local application operations](operations/local-app.md)
for its use with an existing installation.

The [generated protocol inventory](development/ci-pipeline.md#generated-reports) reads the
API title from the application. The published message schema documents and
generated browser types retain their existing titles, `$id` values, and
versioned shapes. Generated inventory and status outputs use their registered
writers. Historical changelog, decision, evidence, and release references
continue to identify their original artifacts.

## Compatibility identifiers

- `quorune` is the installed Python distribution and import package. Existing
  local rule, test, and optional-client entry points continue to use it.
- Game Record v3, the engine identity used by replay, capability IDs, format
  profile IDs, and the `mtg-commander-sim.local` schema IDs retain their original
  values. Portable decks still use the `quorune-deck` discriminator and format
  version 1.
- Browser authentication uses `commander_guest` and `commander_csrf`, with the
  existing optional namespace and per-tab cookie forms. The browser uses
  `X-Commander-Tab`, `commander.tab.*`, and its current storage keys. Local drag
  data keeps the `application/x-quorune-*` types.
- Operators and automation use the existing `MTG_*` settings and applicable
  `QUORUNE_*` build, artwork, and Discord settings. The Windows playtest
  updater still recognizes `%LOCALAPPDATA%\QuorunePlay\app` and the
  `.quorune-build` stamp. Existing runtime, card, and Game Record directories
  continue under their configured paths.
- Existing local and Tailnet sessions use their current browser origins and
  listener settings. The planned public host is a separate deployment step.
