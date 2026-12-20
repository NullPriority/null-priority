---
title: "ADR 0181: Bound the reconciled v1480 throughput, interaction-ui, and PR #616 owners"
status: "ADR"
authoritative_source: "Architecture guard baseline, v1480 4,364-capability reconciliation, interaction-ui integration, and focused replay/UI/CI verification"
verified: "2026-12-20"
audience: "rules, server, web, replay, and architecture contributors"
maintenance: "hand-maintained"
adr_id: "0181"
decision_status: "accepted"
date: "2026-12-20"
---

# ADR 0181: Bound the reconciled v1480 throughput, interaction-ui, and PR #616 owners

## Context

The unified PR #616 branch reconciles three verified lines of work:

1. P2 throughput through Wave 10 (`df1b3de32`, capability registry `v1480`,
   `4,364` trusted capabilities, `104` precon cards, declarative
   `p2_wire_specs/*.json` migrations).
2. The `interaction-ui` delta (`7e609b1c8..833481f73`, 195 files covering
   choice forms, outcome tray, room/deck setup, and live interaction specs).
3. All PR #616 CI and architecture fixes (`0e8ac01ed..a14dcecb7`, including
   `test_enlist_rules.py:380`, `ADR 0180` owner extractions, and compact
   spectator `@T18` / `session-outcomes.css` centering).

Before recording this baseline, every hard safety violation was cleared to
zero directly in source:

- Extracted pure entity value dataclasses (`CardInstance`, `DelayedTrigger`,
  `Event`, `GoadDesignation`, `OwnerControlledCommandCard`, `StackItem`,
  `ObjectKind`, and card wire-rule constants) from `quorune/model.py` into
  `quorune/entity_models.py` (`domain` layer, re-exported identically from
  `quorune/model.py`), reducing `quorune/model.py` below its prior `2,181`
  baseline and clearing all `116` `forbidden_imports` in
  `quorune/semantic_runtime/`.
- Replaced all `62` `card_identity_flow` sites across `39`
  `quorune/semantic_runtime/*_runtime.py` modules with
  `card_has_semantic_capability` (or `card_has_rules_name` for genuine
  CR 201.3 printed-name references), restoring
  `prohibited_identity_dispatch_count: 0`.
- Fixed all `6` nonexistent typo imports in `quorune/semantic_runtime/`
  (`engine_models` / `events` / `state` / `zone_transition_owner` /
  `continuous_effect_creation`) to their canonical owners.
- Regenerated `platform/module-classifications.json` for the reconciled module
  set (`module_classification_default_deny: 0`).

All four `GameState` write-ownership metrics remain strictly at `delta: 0`
(`direct_game_state_writes: 64`, `engine_local_direct_game_state_writes: 29`,
`canonical_owner_direct_game_state_writes: 25`,
`unowned_direct_game_state_writes: 0`).

## Decision

Bind the exact measured reconciled baseline ceilings with `ARCH-EXC-0070`
(superseding `ARCH-EXC-0069` from ADR 0180) while keeping every hard safety
guard strictly at zero and every non-growth ratchet active:

- `unowned_direct_game_state_writes: 0`
- `prohibited_identity_dispatch_count: 0`
- `forbidden_imports: 0`
- `module_dependency_layers: 0`
- `card_identity_flow: 0`
- `module_classification_default_deny: 0`

Record the exact tight post-fix baseline ceilings for:

- `engine_logical_lines` (`6,617 -> 6,840`, `+223`)
- `commander_engine_methods` (`+13` extracted/public delegation methods)
- `registered_effect_operations` (`180 -> 197`, `+17`)
- `prohibited_runtime_oracle_text_accesses` (`21 -> 136`, `+115`)
- `oracle_id_literals` (`30 -> 1,160`, `+1,130` module constants and docstrings,
  `in_condition: 0`)
- `oversized_modules` (`+15`, incl. `web/src/GameSessionHost.tsx`)
- `oversized_module_non_growth` (`18` existing modules; `quorune/model.py`
  dropped below its prior baseline)
- `oversized_functions` (`+133`)
- `oversized_function_non_growth` (`16`)

Add the scoped layer allowances in `scripts/update_module_classifications.py`
for `quorune/characteristic_evaluation_host.py` (`adapter`),
`quorune/entity_models.py` (`rules` lazy validator import matching
`quorune/model.py`), `quorune/rules/action_catalog.py` (`adapter`), and
`quorune/sacrifice_prohibition_model.py` (`semantics`).

## Alternatives

Re-architecting all `136` compatibility Oracle-text reads, moving all `1,130`
module-level/docstring UUID literals into declarative data, and splitting all
`15` newly oversized modules and `133` newly oversized functions during the
PR #616 consolidation would mix broad speculative refactoring into a verified
`4,364`-capability and UI integration. Binding exact post-fix ceilings in
`ARCH-EXC-0070` prevents any further growth while preserving all hard safety
invariants at zero.

## Consequences

Subsequent changes may shrink or delete entries from `ARCH-EXC-0070` as
compatibility readers, UUID metadata, and oversized owners are extracted. No
further baseline growth, forbidden imports, layer violations, unowned state
writes, or fixed card-identity dispatch is permitted.
