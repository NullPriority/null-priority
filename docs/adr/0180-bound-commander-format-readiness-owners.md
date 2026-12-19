---
title: "ADR 0180: Bound the Commander format readiness integration owners"
status: "ADR"
authoritative_source: "Architecture guard baseline, Commander format readiness capability closure, and focused replay/CI verification"
verified: "2026-12-19"
audience: "rules, server, replay, and architecture contributors"
maintenance: "hand-maintained"
adr_id: "0180"
decision_status: "accepted"
date: "2026-12-19"
---

# ADR 0180: Bound the Commander format readiness integration owners

## Context

PR #616 integrates the Commander format readiness checkpoint (`6e120364c`),
closes all 2,588 capabilities to `trusted`, fixes Phase A-C semantic and
fixture failures, clears all prohibited card-identity dispatches (`0`), and
reduces direct `GameState` writes (`75 -> 64`) and engine-local direct writes
(`43 -> 29`). Compared against the prior PR #577 architecture baseline
(`cd6691eb38`), several integration owners, read-only consumers, sticker-sheet
UUID literals (`quorune/rules/name_stickers.py`), and compatibility sites
exceed the previous baseline snapshot.

## Decision

Declare the seven read-only `GameState` consumers (`conspiracies.py`,
`draft.py`, `game_frame.py`, `planar.py`, `rules/general_actions.py`,
`session.py`, `vanguard.py`) in `platform/architecture-policy.json` with zero
new mutable owners.

Bind the exact measured module, method, runtime-text, and literal ceilings for
this integration with `ARCH-EXC-0069`, while preserving:

- `prohibited_identity_dispatch_count: 0`
- `unowned_direct_game_state_writes: 0`
- `registered_effect_operations: 180` (`delta: 0`)

Advance `ORACLE_COMPILER_VERSION` to `oracle-ir-v1267` with a non-harvest
transition declaration in `platform/rules-subsystems.json`.

Reclassify pure `damage_recipient_types.py` and `ninjutsu_reveal_version.py`
as `domain`, and `command_sources.py`, `planar.py`, `team.py`, and
`variant_setup.py` as `rules`, with explicit per-file layer allowances in
`scripts/update_module_classifications.py` for the 43 remaining PR #616
cross-layer imports (e.g. `carddb` lookups and shared value helpers) so they
can be retired individually in follow-up extractions.

## Alternatives

Refactoring every oversized module, moving sticker-sheet identifiers, and
replacing all 21 runtime Oracle-text compatibility reads inside PR #616 would
mix broad structural churn with the 2,588-capability closure and invalidate
the verified test matrix. Tracking exact ceilings in `ARCH-EXC-0069` keeps
every guard active against further growth.

## Consequences

Subsequent PRs may remove entries from `ARCH-EXC-0069` as owners shrink below
their thresholds, sticker UUIDs move into declarative data, and compatibility
readers migrate onto compiled program fields. No new guard growth is allowed.
