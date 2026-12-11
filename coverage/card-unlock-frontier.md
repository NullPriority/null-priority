---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "d6e693fdc9fea359d2beb7e8573c58ff9ddca7b0c7b437e928d02d2a92e1abe7"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22341,"partial":5618,"unresolved":4684}`
- CardProgram states: `{"residual":10302,"trusted":22324,"untrusted":17}`
- Hard construction failures: 0
- Frontier fingerprint: `d6e693fdc9fea359d2beb7e8573c58ff9ddca7b0c7b437e928d02d2a92e1abe7`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,703 | 1,350 | 720 | 1,703 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 187 | 186 | 20 | 59 | missing_lowering | high |
| `effect_clause:create-token` | 582 | 573 | 16 | 50 | missing_lowering | high |
| `effect_clause:return` | 606 | 594 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 129 | 128 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 804 | 796 | 9 | 81 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 324 | 323 | 7 | 11 | missing_lowering | high |
| `replacement:damage-prevention` | 93 | 92 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:deal-damage` | 646 | 635 | 5 | 24 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 145 | 140 | 4 | 22 | missing_lowering | high |
| `effect_clause:put-counter` | 574 | 571 | 3 | 17 | missing_lowering | high |
| `effect_clause:life-change` | 443 | 437 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 174 | 164 | 3 | 11 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 132 | 132 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 57 | 55 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 137 | 137 | 2 | 26 | missing_lowering | high |
| `effect_clause:tap-state` | 310 | 305 | 2 | 16 | missing_lowering | high |
| `effect_clause:remove-counter` | 75 | 75 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 296 | 295 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 789 | 1,843 | 1,843 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 786 | 1,812 | 1,812 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 783 | 1,788 | 1,788 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 782 | 1,797 | 1,797 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 782 | 1,778 | 1,778 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 775 | 1,784 | 1,785 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 775 | 1,773 | 1,773 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 774 | 1,778 | 1,778 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 774 | 1,775 | 1,775 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 774 | 1,770 | 1,770 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 773 | 1,786 | 1,786 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 773 | 1,779 | 1,779 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 773 | 1,778 | 1,778 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 773 | 1,768 | 1,768 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 772 | 1,784 | 1,786 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 772 | 1,768 | 1,768 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 772 | 1,767 | 1,767 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 771 | 1,773 | 1,773 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 771 | 1,773 | 1,773 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 771 | 1,770 | 1,770 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
