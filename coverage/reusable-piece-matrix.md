---
title: "Reusable rules piece matrix"
status: "generated"
authoritative_source: "coverage/reusable-piece-matrix.json.gz"
verified: "4b9c0e5b75e69b808a600dc9c524d295eb7fa6b126885502fe5d820238174bea"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Reusable rules piece matrix

Current Oracle IR material ability and residual spans plus all registered capabilities, mechanics, handlers, components, and pinned rule references. This inventories current source relations without claiming universal runtime completion.

Counts official ruling presence by Oracle ID. Ruling prose is not yet behaviorally classified, so these counts are composition evidence rather than coverage claims.

## Snapshot

- Profile: `commander_review`
- Ontology: `reusable-pieces-v1`
- Pieces: 9,089
- Cards indexed: 32,654
- Material abilities classified: 61,611
- Unclassified material spans: 0
- Mapped pinned rules: 2,115 / 3,331
- Applicable piece pairs: 286,698
- Covered piece pairs: 1,956

## Ontology classes

| Class | Pieces |
|---|---:|
| `actions_permissions` — Actions, permissions, and prohibitions | 1,287 |
| `card_forms` — Card types and specialized forms | 26 |
| `choices_continuations` — Modes, targets, choices, and continuations | 54 |
| `combat` — Combat | 76 |
| `compiler_cardprogram` — Compiler and CardProgram pieces | 4,541 |
| `continuous_effects` — Static abilities and continuous effects | 350 |
| `costs_mana` — Costs and mana | 88 |
| `events_mutations` — Typed events and mutations | 468 |
| `keyword_mechanics` — Keyword actions and keyword abilities | 1,269 |
| `multiplayer_commander` — Multiplayer, Commander, and profile pieces | 8 |
| `object_identity` — Object identity and lifetime | 335 |
| `one_shot_effects` — One-shot semantic effects | 372 |
| `players_format` — Players, relationships, and format state | 7 |
| `proposals` — Casting and activation proposals | 144 |
| `quantities` — Quantity and value expressions | 2 |
| `references` — References | 1 |
| `replacement_prevention` — Replacement and prevention | 58 |
| `triggers` — Triggers | 3 |

## Universal systems

| System | Status | Pieces | Blocking pieces |
|---|---|---:|---:|
| `action_legality_casting_activation_costs_mana` | `inventoried` | 1,519 | 7 |
| `combat` | `compositional` | 76 | 0 |
| `derived_characteristics_static_layers` | `inventoried` | 350 | 7 |
| `generic_triggers_stack_placement` | `inventoried` | 3 | 3 |
| `multiplayer_player_leaving_commander` | `compositional` | 15 | 0 |
| `objects_identity_zones_faces_copies` | `inventoried` | 361 | 3 |
| `replacement_prevention` | `inventoried` | 58 | 4 |
| `state_turn_loops_stabilization` | `inventoried` | 0 | 0 |
| `targets_modes_searches_references_choices` | `inventoried` | 57 | 12 |
| `typed_transactions_events_mutations` | `inventoried` | 840 | 94 |

## Highest current blocker leverage

| Piece | Class | Residuals | Sole blockers | Expected cards | Runtime | Assurance |
|---|---|---:|---:|---:|---|---|
| `residual.continuous_layer.continuous-effect-layers-and-dependencies` | `continuous_effects` | 1,613 | 678 | 678 | `absent` | `untested` |
| `residual.effect_clause.unparsed-clause-grammar` | `one_shot_effects` | 1,680 | 71 | 71 | `absent` | `untested` |
| `residual.activated_effect.unparsed-clause-grammar` | `one_shot_effects` | 583 | 47 | 47 | `absent` | `untested` |
| `residual.effect_clause.create-token` | `one_shot_effects` | 530 | 14 | 14 | `absent` | `untested` |
| `residual.effect_clause.return` | `one_shot_effects` | 558 | 11 | 11 | `absent` | `untested` |
| `residual.effect_clause.exile` | `one_shot_effects` | 745 | 9 | 9 | `absent` | `untested` |
| `residual.effect_clause.put-onto-battlefield` | `one_shot_effects` | 301 | 7 | 7 | `absent` | `untested` |
| `residual.replacement.damage-prevention` | `replacement_prevention` | 89 | 6 | 6 | `absent` | `untested` |
| `residual.effect_clause.life-change` | `one_shot_effects` | 406 | 4 | 4 | `absent` | `untested` |
| `residual.activated_effect.create-token` | `one_shot_effects` | 134 | 4 | 4 | `absent` | `untested` |
| `residual.effect_clause.deal-damage` | `one_shot_effects` | 587 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.put-counter` | `one_shot_effects` | 528 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.return` | `one_shot_effects` | 128 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.destroy` | `one_shot_effects` | 90 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.typed-spell-additional-cost-clause` | `one_shot_effects` | 52 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.add-mana` | `one_shot_effects` | 44 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.gain-control` | `one_shot_effects` | 22 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.variable-nonmana-repeated-granted-instances-and-permanent-spells` | `one_shot_effects` | 5 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.look-reveal` | `one_shot_effects` | 403 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.sacrifice` | `one_shot_effects` | 283 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.exile` | `one_shot_effects` | 169 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-counter` | `one_shot_effects` | 163 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.deal-damage` | `one_shot_effects` | 150 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.draw` | `one_shot_effects` | 118 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.remove-counter` | `one_shot_effects` | 73 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.copy` | `one_shot_effects` | 55 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.copy` | `one_shot_effects` | 30 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.epic` | `keyword_mechanics` | 5 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.tap-state` | `one_shot_effects` | 283 | 1 | 1 | `absent` | `untested` |
| `residual.effect_clause.discard` | `one_shot_effects` | 163 | 1 | 1 | `absent` | `untested` |

## Boundary

Inventory and classification are not implementation or trust. Universal systems remain conservatively below snapshot-complete until all required rules, pieces, rulings, and interactions close.
