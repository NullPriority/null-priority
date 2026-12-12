---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "2b1ef16035c00d537309c5fa39f79ee2d79ebb95a551abaf906a2612455439a6"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":23139,"partial":5147,"unresolved":4357}`
- CardProgram states: `{"residual":9504,"trusted":23139}`
- Hard construction failures: 0
- Frontier fingerprint: `2b1ef16035c00d537309c5fa39f79ee2d79ebb95a551abaf906a2612455439a6`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,629 | 1,290 | 684 | 1,629 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 21 | 58 | missing_lowering | high |
| `effect_clause:create-token` | 541 | 533 | 14 | 46 | missing_lowering | high |
| `effect_clause:return` | 571 | 559 | 12 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 116 | 115 | 10 | 15 | missing_lowering | high |
| `effect_clause:exile` | 771 | 763 | 9 | 79 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 315 | 314 | 7 | 10 | missing_lowering | high |
| `replacement:damage-prevention` | 91 | 90 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 138 | 133 | 4 | 21 | missing_lowering | high |
| `effect_clause:deal-damage` | 599 | 588 | 3 | 20 | missing_lowering | high |
| `effect_clause:put-counter` | 536 | 533 | 3 | 16 | missing_lowering | high |
| `effect_clause:life-change` | 411 | 405 | 3 | 16 | missing_lowering | high |
| `effect_clause:destroy` | 94 | 94 | 3 | 7 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 130 | 130 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 50 | 48 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 131 | 131 | 2 | 26 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 289 | 288 | 2 | 10 | missing_lowering | high |
| `activated_effect:exile` | 169 | 160 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 752 | 1,766 | 1,766 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 747 | 1,733 | 1,733 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 746 | 1,722 | 1,722 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 746 | 1,713 | 1,713 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 744 | 1,702 | 1,702 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 738 | 1,709 | 1,710 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 738 | 1,697 | 1,697 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 737 | 1,700 | 1,700 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 737 | 1,695 | 1,695 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 736 | 1,703 | 1,703 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 736 | 1,703 | 1,703 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 736 | 1,693 | 1,693 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 735 | 1,708 | 1,710 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 735 | 1,701 | 1,701 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 735 | 1,693 | 1,693 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 735 | 1,692 | 1,692 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 734 | 1,707 | 1,707 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 734 | 1,698 | 1,698 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 734 | 1,695 | 1,695 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:destroy` | 734 | 1,694 | 1,695 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
