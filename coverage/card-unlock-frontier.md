---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "a86ddd59cfbfe71f38f44b3da52efa00a1977c43b1b89561246a626e4ae2eddb"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22116,"partial":5762,"unresolved":4765}`
- CardProgram states: `{"residual":10527,"trusted":22102,"untrusted":14}`
- Hard construction failures: 0
- Frontier fingerprint: `a86ddd59cfbfe71f38f44b3da52efa00a1977c43b1b89561246a626e4ae2eddb`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,743 | 1,384 | 728 | 1,743 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 188 | 187 | 20 | 59 | missing_lowering | high |
| `effect_clause:create-token` | 605 | 596 | 19 | 58 | missing_lowering | high |
| `effect_clause:return` | 618 | 606 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 130 | 129 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 817 | 808 | 9 | 81 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 329 | 328 | 8 | 12 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 24 | 24 | 7 | 23 | missing_lowering | high |
| `replacement:damage-prevention` | 94 | 93 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:deal-damage` | 657 | 646 | 5 | 24 | missing_lowering | high |
| `activated_effect:create-token` | 153 | 148 | 5 | 23 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 585 | 582 | 3 | 18 | missing_lowering | high |
| `effect_clause:life-change` | 448 | 442 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 178 | 168 | 3 | 12 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 135 | 135 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 60 | 58 | 3 | 4 | missing_lowering | high |
| `effect_clause:copy` | 61 | 61 | 3 | 3 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 140 | 140 | 2 | 27 | missing_lowering | high |
| `effect_clause:tap-state` | 315 | 310 | 2 | 16 | missing_lowering | high |
| `effect_clause:remove-counter` | 76 | 76 | 2 | 11 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 797 | 1,883 | 1,883 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 797 | 1,860 | 1,860 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 792 | 1,829 | 1,829 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 790 | 1,837 | 1,837 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 790 | 1,818 | 1,818 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 784 | 1,814 | 1,814 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 783 | 1,825 | 1,826 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 782 | 1,818 | 1,818 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 782 | 1,815 | 1,815 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 782 | 1,810 | 1,810 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 781 | 1,826 | 1,826 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 781 | 1,825 | 1,827 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 781 | 1,820 | 1,820 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 781 | 1,818 | 1,818 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 781 | 1,808 | 1,808 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 780 | 1,808 | 1,808 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 780 | 1,807 | 1,807 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 779 | 1,814 | 1,814 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 779 | 1,813 | 1,813 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 779 | 1,810 | 1,810 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
