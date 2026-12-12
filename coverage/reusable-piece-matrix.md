---
title: "Reusable rules piece matrix"
status: "generated"
authoritative_source: "coverage/reusable-piece-matrix.json.gz"
verified: "755a9d3bf770362f797e86751eac3d95b05ac9542b828b592a74f7020f9fd7e7"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Reusable rules piece matrix

Current Oracle IR material ability and residual spans plus all registered capabilities, mechanics, handlers, components, and pinned rule references. This inventories current source relations without claiming universal runtime completion.

Counts official ruling presence by Oracle ID. Ruling prose is not yet behaviorally classified, so these counts are composition evidence rather than coverage claims.

## Snapshot

- Profile: `commander_review`
- Ontology: `reusable-pieces-v1`
- Pieces: 8,879
- Cards indexed: 32,643
- Material abilities classified: 61,607
- Unclassified material spans: 0
- Mapped pinned rules: 2,093 / 3,309
- Applicable piece pairs: 282,407
- Covered piece pairs: 1,956

## Ontology classes

| Class | Pieces |
|---|---:|
| `actions_permissions` — Actions, permissions, and prohibitions | 1,259 |
| `card_forms` — Card types and specialized forms | 25 |
| `choices_continuations` — Modes, targets, choices, and continuations | 54 |
| `combat` — Combat | 75 |
| `compiler_cardprogram` — Compiler and CardProgram pieces | 4,423 |
| `continuous_effects` — Static abilities and continuous effects | 349 |
| `costs_mana` — Costs and mana | 81 |
| `events_mutations` — Typed events and mutations | 458 |
| `keyword_mechanics` — Keyword actions and keyword abilities | 1,245 |
| `multiplayer_commander` — Multiplayer, Commander, and profile pieces | 8 |
| `object_identity` — Object identity and lifetime | 321 |
| `one_shot_effects` — One-shot semantic effects | 369 |
| `players_format` — Players, relationships, and format state | 7 |
| `proposals` — Casting and activation proposals | 142 |
| `quantities` — Quantity and value expressions | 2 |
| `references` — References | 1 |
| `replacement_prevention` — Replacement and prevention | 57 |
| `triggers` — Triggers | 3 |

## Universal systems

| System | Status | Pieces | Blocking pieces |
|---|---|---:|---:|
| `action_legality_casting_activation_costs_mana` | `inventoried` | 1,482 | 7 |
| `combat` | `compositional` | 75 | 0 |
| `derived_characteristics_static_layers` | `inventoried` | 349 | 7 |
| `generic_triggers_stack_placement` | `inventoried` | 3 | 3 |
| `multiplayer_player_leaving_commander` | `compositional` | 15 | 0 |
| `objects_identity_zones_faces_copies` | `inventoried` | 346 | 3 |
| `replacement_prevention` | `inventoried` | 57 | 4 |
| `state_turn_loops_stabilization` | `inventoried` | 0 | 0 |
| `targets_modes_searches_references_choices` | `inventoried` | 57 | 12 |
| `typed_transactions_events_mutations` | `inventoried` | 827 | 94 |

## Highest current blocker leverage

| Piece | Class | Residuals | Sole blockers | Expected cards | Runtime | Assurance |
|---|---|---:|---:|---:|---|---|
| `residual.continuous_layer.continuous-effect-layers-and-dependencies` | `continuous_effects` | 1,629 | 684 | 684 | `absent` | `untested` |
| `residual.effect_clause.unparsed-clause-grammar` | `one_shot_effects` | 1,725 | 73 | 73 | `absent` | `untested` |
| `residual.activated_effect.unparsed-clause-grammar` | `one_shot_effects` | 600 | 49 | 49 | `absent` | `untested` |
| `residual.effect_clause.create-token` | `one_shot_effects` | 541 | 14 | 14 | `absent` | `untested` |
| `residual.effect_clause.return` | `one_shot_effects` | 571 | 12 | 12 | `absent` | `untested` |
| `residual.effect_clause.exile` | `one_shot_effects` | 771 | 9 | 9 | `absent` | `untested` |
| `residual.effect_clause.put-onto-battlefield` | `one_shot_effects` | 315 | 7 | 7 | `absent` | `untested` |
| `residual.replacement.damage-prevention` | `replacement_prevention` | 91 | 6 | 6 | `absent` | `untested` |
| `residual.activated_effect.create-token` | `one_shot_effects` | 138 | 4 | 4 | `absent` | `untested` |
| `residual.effect_clause.deal-damage` | `one_shot_effects` | 599 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.put-counter` | `one_shot_effects` | 536 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.life-change` | `one_shot_effects` | 411 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.return` | `one_shot_effects` | 130 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.destroy` | `one_shot_effects` | 94 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.typed-spell-additional-cost-clause` | `one_shot_effects` | 56 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.add-mana` | `one_shot_effects` | 50 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.gain-control` | `one_shot_effects` | 22 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.variable-nonmana-repeated-granted-instances-and-permanent-spells` | `one_shot_effects` | 5 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.look-reveal` | `one_shot_effects` | 419 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.sacrifice` | `one_shot_effects` | 289 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.exile` | `one_shot_effects` | 169 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-counter` | `one_shot_effects` | 164 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.deal-damage` | `one_shot_effects` | 151 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.draw` | `one_shot_effects` | 118 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.remove-counter` | `one_shot_effects` | 74 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.copy` | `one_shot_effects` | 55 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.copy` | `one_shot_effects` | 31 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.epic` | `keyword_mechanics` | 5 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.time-travel` | `keyword_mechanics` | 4 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.tap-state` | `one_shot_effects` | 287 | 1 | 1 | `absent` | `untested` |

## Boundary

Inventory and classification are not implementation or trust. Universal systems remain conservatively below snapshot-complete until all required rules, pieces, rulings, and interactions close.
