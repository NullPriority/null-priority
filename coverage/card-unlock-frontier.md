---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "8768d5172441b5bd08084ff8981a42ce1e978abc1b906a71689bff54276b6584"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22146,"partial":5756,"unresolved":4741}`
- CardProgram states: `{"residual":10497,"trusted":22131,"untrusted":15}`
- Hard construction failures: 0
- Frontier fingerprint: `8768d5172441b5bd08084ff8981a42ce1e978abc1b906a71689bff54276b6584`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,736 | 1,378 | 726 | 1,736 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 188 | 187 | 20 | 59 | missing_lowering | high |
| `effect_clause:create-token` | 604 | 595 | 19 | 58 | missing_lowering | high |
| `effect_clause:return` | 617 | 605 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 130 | 129 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 814 | 805 | 9 | 81 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 329 | 328 | 8 | 12 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 24 | 24 | 7 | 23 | missing_lowering | high |
| `replacement:damage-prevention` | 94 | 93 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:deal-damage` | 656 | 645 | 5 | 24 | missing_lowering | high |
| `activated_effect:create-token` | 152 | 147 | 5 | 23 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 583 | 580 | 3 | 18 | missing_lowering | high |
| `effect_clause:life-change` | 448 | 442 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 177 | 167 | 3 | 11 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 133 | 133 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 60 | 58 | 3 | 4 | missing_lowering | high |
| `effect_clause:copy` | 61 | 61 | 3 | 3 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 140 | 140 | 2 | 27 | missing_lowering | high |
| `effect_clause:tap-state` | 313 | 308 | 2 | 16 | missing_lowering | high |
| `effect_clause:remove-counter` | 76 | 76 | 2 | 11 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 795 | 1,876 | 1,876 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 795 | 1,853 | 1,853 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 790 | 1,822 | 1,822 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 788 | 1,830 | 1,830 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 788 | 1,811 | 1,811 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 782 | 1,807 | 1,807 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 781 | 1,818 | 1,819 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 780 | 1,811 | 1,811 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 780 | 1,808 | 1,808 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 780 | 1,803 | 1,803 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 779 | 1,819 | 1,819 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 779 | 1,818 | 1,820 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 779 | 1,813 | 1,813 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 779 | 1,811 | 1,811 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 779 | 1,801 | 1,801 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 778 | 1,801 | 1,801 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 778 | 1,800 | 1,800 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 777 | 1,806 | 1,806 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 777 | 1,806 | 1,806 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 777 | 1,803 | 1,803 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
