---
title: "Reusable rules piece matrix"
status: "generated"
authoritative_source: "coverage/reusable-piece-matrix.json.gz"
verified: "6f413d0d7895fcf9298d62fca868abce50b9417ef73df17020f525334df908a2"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Reusable rules piece matrix

Current Oracle IR material ability and residual spans plus all registered capabilities, mechanics, handlers, components, and pinned rule references. This inventories current source relations without claiming universal runtime completion.

Counts official ruling presence by Oracle ID. Ruling prose is not yet behaviorally classified, so these counts are composition evidence rather than coverage claims.

## Snapshot

- Profile: `commander_review`
- Ontology: `reusable-pieces-v1`
- Pieces: 7,597
- Cards indexed: 31,623
- Material abilities classified: 59,528
- Unclassified material spans: 0
- Mapped pinned rules: 2,066 / 3,309
- Applicable piece pairs: 252,050
- Covered piece pairs: 1,956

## Ontology classes

| Class | Pieces |
|---|---:|
| `actions_permissions` — Actions, permissions, and prohibitions | 1,020 |
| `card_forms` — Card types and specialized forms | 19 |
| `choices_continuations` — Modes, targets, choices, and continuations | 45 |
| `combat` — Combat | 69 |
| `compiler_cardprogram` — Compiler and CardProgram pieces | 3,782 |
| `continuous_effects` — Static abilities and continuous effects | 303 |
| `costs_mana` — Costs and mana | 65 |
| `events_mutations` — Typed events and mutations | 382 |
| `keyword_mechanics` — Keyword actions and keyword abilities | 1,092 |
| `multiplayer_commander` — Multiplayer, Commander, and profile pieces | 8 |
| `object_identity` — Object identity and lifetime | 266 |
| `one_shot_effects` — One-shot semantic effects | 354 |
| `players_format` — Players, relationships, and format state | 7 |
| `proposals` — Casting and activation proposals | 123 |
| `quantities` — Quantity and value expressions | 2 |
| `references` — References | 1 |
| `replacement_prevention` — Replacement and prevention | 56 |
| `triggers` — Triggers | 3 |

## Universal systems

| System | Status | Pieces | Blocking pieces |
|---|---|---:|---:|
| `action_legality_casting_activation_costs_mana` | `inventoried` | 1,208 | 9 |
| `combat` | `compositional` | 69 | 0 |
| `derived_characteristics_static_layers` | `inventoried` | 303 | 7 |
| `generic_triggers_stack_placement` | `inventoried` | 3 | 3 |
| `multiplayer_player_leaving_commander` | `compositional` | 15 | 0 |
| `objects_identity_zones_faces_copies` | `inventoried` | 285 | 3 |
| `replacement_prevention` | `inventoried` | 56 | 4 |
| `state_turn_loops_stabilization` | `inventoried` | 0 | 0 |
| `targets_modes_searches_references_choices` | `inventoried` | 48 | 11 |
| `typed_transactions_events_mutations` | `inventoried` | 736 | 94 |

## Highest current blocker leverage

| Piece | Class | Residuals | Sole blockers | Expected cards | Runtime | Assurance |
|---|---|---:|---:|---:|---|---|
| `residual.continuous_layer.continuous-effect-layers-and-dependencies` | `continuous_effects` | 1,658 | 694 | 694 | `absent` | `untested` |
| `residual.effect_clause.unparsed-clause-grammar` | `one_shot_effects` | 1,788 | 72 | 72 | `absent` | `untested` |
| `residual.activated_effect.unparsed-clause-grammar` | `one_shot_effects` | 671 | 54 | 54 | `absent` | `untested` |
| `residual.effect_clause.create-token` | `one_shot_effects` | 572 | 17 | 17 | `absent` | `untested` |
| `residual.effect_clause.return` | `one_shot_effects` | 620 | 11 | 11 | `absent` | `untested` |
| `residual.effect_clause.exile` | `one_shot_effects` | 797 | 9 | 9 | `absent` | `untested` |
| `residual.effect_clause.put-onto-battlefield` | `one_shot_effects` | 316 | 9 | 9 | `absent` | `untested` |
| `residual.keyword_dependency.harmonize` | `keyword_mechanics` | 9 | 7 | 7 | `absent` | `untested` |
| `residual.replacement.damage-prevention` | `replacement_prevention` | 93 | 6 | 6 | `absent` | `untested` |
| `residual.effect_clause.deal-damage` | `one_shot_effects` | 635 | 5 | 5 | `absent` | `untested` |
| `residual.effect_clause.put-counter` | `one_shot_effects` | 549 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.life-change` | `one_shot_effects` | 426 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.exile` | `one_shot_effects` | 176 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.create-token` | `one_shot_effects` | 141 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.return` | `one_shot_effects` | 134 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.copy` | `one_shot_effects` | 62 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.typed-spell-additional-cost-clause` | `one_shot_effects` | 55 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.gain-control` | `one_shot_effects` | 23 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.variable-nonmana-repeated-granted-instances-and-permanent-spells` | `one_shot_effects` | 5 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.look-reveal` | `one_shot_effects` | 414 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.sacrifice` | `one_shot_effects` | 291 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-counter` | `one_shot_effects` | 176 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.deal-damage` | `one_shot_effects` | 165 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.draw` | `one_shot_effects` | 118 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-onto-battlefield` | `one_shot_effects` | 99 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.destroy` | `one_shot_effects` | 97 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.remove-counter` | `one_shot_effects` | 74 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.add-mana` | `one_shot_effects` | 54 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.copy` | `one_shot_effects` | 34 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.epic` | `keyword_mechanics` | 5 | 2 | 2 | `absent` | `untested` |

## Boundary

Inventory and classification are not implementation or trust. Universal systems remain conservatively below snapshot-complete until all required rules, pieces, rulings, and interactions close.
