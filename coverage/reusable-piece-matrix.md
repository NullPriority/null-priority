---
title: "Reusable rules piece matrix"
status: "generated"
authoritative_source: "coverage/reusable-piece-matrix.json.gz"
verified: "4331252627f1e5998150e6a2db2ca506fbf6f66952261b4354c7dc0ee52323d9"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Reusable rules piece matrix

Current Oracle IR material ability and residual spans plus all registered capabilities, mechanics, handlers, components, and pinned rule references. This inventories current source relations without claiming universal runtime completion.

Counts official ruling presence by Oracle ID. Ruling prose is not yet behaviorally classified, so these counts are composition evidence rather than coverage claims.

## Snapshot

- Profile: `commander_review`
- Ontology: `reusable-pieces-v1`
- Pieces: 8,846
- Cards indexed: 32,643
- Material abilities classified: 61,596
- Unclassified material spans: 0
- Mapped pinned rules: 2,093 / 3,309
- Applicable piece pairs: 281,163
- Covered piece pairs: 1,956

## Ontology classes

| Class | Pieces |
|---|---:|
| `actions_permissions` — Actions, permissions, and prohibitions | 1,259 |
| `card_forms` — Card types and specialized forms | 25 |
| `choices_continuations` — Modes, targets, choices, and continuations | 54 |
| `combat` — Combat | 75 |
| `compiler_cardprogram` — Compiler and CardProgram pieces | 4,392 |
| `continuous_effects` — Static abilities and continuous effects | 348 |
| `costs_mana` — Costs and mana | 78 |
| `events_mutations` — Typed events and mutations | 458 |
| `keyword_mechanics` — Keyword actions and keyword abilities | 1,247 |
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
| `action_legality_casting_activation_costs_mana` | `inventoried` | 1,479 | 7 |
| `combat` | `compositional` | 75 | 0 |
| `derived_characteristics_static_layers` | `inventoried` | 348 | 7 |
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
| `residual.continuous_layer.continuous-effect-layers-and-dependencies` | `continuous_effects` | 1,635 | 690 | 690 | `absent` | `untested` |
| `residual.effect_clause.unparsed-clause-grammar` | `one_shot_effects` | 1,734 | 72 | 72 | `absent` | `untested` |
| `residual.activated_effect.unparsed-clause-grammar` | `one_shot_effects` | 610 | 49 | 49 | `absent` | `untested` |
| `residual.effect_clause.create-token` | `one_shot_effects` | 547 | 14 | 14 | `absent` | `untested` |
| `residual.effect_clause.return` | `one_shot_effects` | 579 | 11 | 11 | `absent` | `untested` |
| `residual.effect_clause.exile` | `one_shot_effects` | 782 | 9 | 9 | `absent` | `untested` |
| `residual.effect_clause.put-onto-battlefield` | `one_shot_effects` | 313 | 7 | 7 | `absent` | `untested` |
| `residual.replacement.damage-prevention` | `replacement_prevention` | 91 | 6 | 6 | `absent` | `untested` |
| `residual.activated_effect.create-token` | `one_shot_effects` | 139 | 4 | 4 | `absent` | `untested` |
| `residual.effect_clause.deal-damage` | `one_shot_effects` | 605 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.put-counter` | `one_shot_effects` | 540 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.life-change` | `one_shot_effects` | 422 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.exile` | `one_shot_effects` | 172 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.return` | `one_shot_effects` | 132 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.destroy` | `one_shot_effects` | 94 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.typed-spell-additional-cost-clause` | `one_shot_effects` | 56 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.add-mana` | `one_shot_effects` | 50 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.gain-control` | `one_shot_effects` | 22 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.variable-nonmana-repeated-granted-instances-and-permanent-spells` | `one_shot_effects` | 5 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.look-reveal` | `one_shot_effects` | 418 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.sacrifice` | `one_shot_effects` | 286 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-counter` | `one_shot_effects` | 165 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.deal-damage` | `one_shot_effects` | 151 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.draw` | `one_shot_effects` | 121 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.remove-counter` | `one_shot_effects` | 74 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.copy` | `one_shot_effects` | 55 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.copy` | `one_shot_effects` | 31 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.epic` | `keyword_mechanics` | 5 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.time-travel` | `keyword_mechanics` | 4 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.tap-state` | `one_shot_effects` | 288 | 1 | 1 | `absent` | `untested` |

## Boundary

Inventory and classification are not implementation or trust. Universal systems remain conservatively below snapshot-complete until all required rules, pieces, rulings, and interactions close.
