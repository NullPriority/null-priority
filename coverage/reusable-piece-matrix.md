---
title: "Reusable rules piece matrix"
status: "generated"
authoritative_source: "coverage/reusable-piece-matrix.json.gz"
verified: "b048f14d0bd33fe78253911e839fc45cad653f92591e83aaa48bd32fd064e7f6"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Reusable rules piece matrix

Current Oracle IR material ability and residual spans plus all registered capabilities, mechanics, handlers, components, and pinned rule references. This inventories current source relations without claiming universal runtime completion.

Counts official ruling presence by Oracle ID. Ruling prose is not yet behaviorally classified, so these counts are composition evidence rather than coverage claims.

## Snapshot

- Profile: `commander_review`
- Ontology: `reusable-pieces-v1`
- Pieces: 7,992
- Cards indexed: 32,643
- Material abilities classified: 61,635
- Unclassified material spans: 0
- Mapped pinned rules: 2,077 / 3,309
- Applicable piece pairs: 263,228
- Covered piece pairs: 1,956

## Ontology classes

| Class | Pieces |
|---|---:|
| `actions_permissions` — Actions, permissions, and prohibitions | 1,086 |
| `card_forms` — Card types and specialized forms | 21 |
| `choices_continuations` — Modes, targets, choices, and continuations | 48 |
| `combat` — Combat | 69 |
| `compiler_cardprogram` — Compiler and CardProgram pieces | 3,979 |
| `continuous_effects` — Static abilities and continuous effects | 318 |
| `costs_mana` — Costs and mana | 69 |
| `events_mutations` — Typed events and mutations | 395 |
| `keyword_mechanics` — Keyword actions and keyword abilities | 1,148 |
| `multiplayer_commander` — Multiplayer, Commander, and profile pieces | 8 |
| `object_identity` — Object identity and lifetime | 288 |
| `one_shot_effects` — One-shot semantic effects | 359 |
| `players_format` — Players, relationships, and format state | 7 |
| `proposals` — Casting and activation proposals | 135 |
| `quantities` — Quantity and value expressions | 2 |
| `references` — References | 1 |
| `replacement_prevention` — Replacement and prevention | 56 |
| `triggers` — Triggers | 3 |

## Universal systems

| System | Status | Pieces | Blocking pieces |
|---|---|---:|---:|
| `action_legality_casting_activation_costs_mana` | `inventoried` | 1,290 | 9 |
| `combat` | `compositional` | 69 | 0 |
| `derived_characteristics_static_layers` | `inventoried` | 318 | 7 |
| `generic_triggers_stack_placement` | `inventoried` | 3 | 3 |
| `multiplayer_player_leaving_commander` | `compositional` | 15 | 0 |
| `objects_identity_zones_faces_copies` | `inventoried` | 309 | 3 |
| `replacement_prevention` | `inventoried` | 56 | 4 |
| `state_turn_loops_stabilization` | `inventoried` | 0 | 0 |
| `targets_modes_searches_references_choices` | `inventoried` | 51 | 12 |
| `typed_transactions_events_mutations` | `inventoried` | 754 | 94 |

## Highest current blocker leverage

| Piece | Class | Residuals | Sole blockers | Expected cards | Runtime | Assurance |
|---|---|---:|---:|---:|---|---|
| `residual.continuous_layer.continuous-effect-layers-and-dependencies` | `continuous_effects` | 1,768 | 749 | 749 | `absent` | `untested` |
| `residual.effect_clause.unparsed-clause-grammar` | `one_shot_effects` | 1,868 | 85 | 85 | `absent` | `untested` |
| `residual.activated_effect.unparsed-clause-grammar` | `one_shot_effects` | 673 | 57 | 57 | `absent` | `untested` |
| `residual.effect_clause.create-token` | `one_shot_effects` | 608 | 19 | 19 | `absent` | `untested` |
| `residual.effect_clause.return` | `one_shot_effects` | 618 | 11 | 11 | `absent` | `untested` |
| `residual.effect_clause.exile` | `one_shot_effects` | 817 | 9 | 9 | `absent` | `untested` |
| `residual.effect_clause.put-onto-battlefield` | `one_shot_effects` | 329 | 8 | 8 | `absent` | `untested` |
| `residual.replacement.damage-prevention` | `replacement_prevention` | 94 | 6 | 6 | `absent` | `untested` |
| `residual.effect_clause.deal-damage` | `one_shot_effects` | 657 | 5 | 5 | `absent` | `untested` |
| `residual.activated_effect.create-token` | `one_shot_effects` | 153 | 5 | 5 | `absent` | `untested` |
| `residual.effect_clause.put-counter` | `one_shot_effects` | 585 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.life-change` | `one_shot_effects` | 448 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.exile` | `one_shot_effects` | 178 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.return` | `one_shot_effects` | 135 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.copy` | `one_shot_effects` | 61 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.add-mana` | `one_shot_effects` | 60 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.typed-spell-additional-cost-clause` | `one_shot_effects` | 56 | 3 | 3 | `absent` | `untested` |
| `residual.activated_effect.gain-control` | `one_shot_effects` | 23 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.variable-nonmana-repeated-granted-instances-and-permanent-spells` | `one_shot_effects` | 5 | 3 | 3 | `absent` | `untested` |
| `residual.effect_clause.look-reveal` | `one_shot_effects` | 437 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.tap-state` | `one_shot_effects` | 315 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.sacrifice` | `one_shot_effects` | 301 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.put-counter` | `one_shot_effects` | 184 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.deal-damage` | `one_shot_effects` | 169 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.draw` | `one_shot_effects` | 132 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.destroy` | `one_shot_effects` | 98 | 2 | 2 | `absent` | `untested` |
| `residual.effect_clause.remove-counter` | `one_shot_effects` | 76 | 2 | 2 | `absent` | `untested` |
| `residual.activated_effect.copy` | `one_shot_effects` | 33 | 2 | 2 | `absent` | `untested` |
| `residual.capability_dependency.activation.loyalty.announced_x` | `actions_permissions` | 7 | 2 | 2 | `absent` | `untested` |
| `residual.keyword_dependency.epic` | `keyword_mechanics` | 5 | 2 | 2 | `absent` | `untested` |

## Boundary

Inventory and classification are not implementation or trust. Universal systems remain conservatively below snapshot-complete until all required rules, pieces, rulings, and interactions close.
