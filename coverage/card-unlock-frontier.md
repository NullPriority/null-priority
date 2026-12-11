---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "fdfd9410a0b05b2535540de8b85734e191e8b0009f9c093d8860ad7f9ed1f09e"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22621,"partial":5433,"unresolved":4589}`
- CardProgram states: `{"residual":10022,"trusted":22605,"untrusted":16}`
- Hard construction failures: 0
- Frontier fingerprint: `fdfd9410a0b05b2535540de8b85734e191e8b0009f9c093d8860ad7f9ed1f09e`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,658 | 1,318 | 706 | 1,658 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 183 | 182 | 20 | 57 | missing_lowering | high |
| `effect_clause:create-token` | 557 | 549 | 15 | 47 | missing_lowering | high |
| `effect_clause:return` | 588 | 576 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 126 | 125 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 788 | 780 | 9 | 80 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 315 | 314 | 7 | 10 | missing_lowering | high |
| `replacement:damage-prevention` | 92 | 91 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 141 | 136 | 4 | 22 | missing_lowering | high |
| `effect_clause:deal-damage` | 628 | 617 | 3 | 20 | missing_lowering | high |
| `effect_clause:put-counter` | 560 | 557 | 3 | 16 | missing_lowering | high |
| `effect_clause:life-change` | 431 | 425 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 173 | 163 | 3 | 11 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:deal-damage` | 160 | 153 | 3 | 4 | missing_lowering | high |
| `activated_effect:return` | 132 | 132 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 55 | 53 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 136 | 136 | 2 | 26 | missing_lowering | high |
| `effect_clause:tap-state` | 305 | 300 | 2 | 15 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 773 | 1,795 | 1,795 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 769 | 1,762 | 1,762 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 767 | 1,741 | 1,741 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 766 | 1,750 | 1,750 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 766 | 1,731 | 1,731 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 759 | 1,737 | 1,738 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 759 | 1,725 | 1,725 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 758 | 1,728 | 1,728 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 758 | 1,723 | 1,723 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 757 | 1,731 | 1,731 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 757 | 1,731 | 1,731 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 757 | 1,730 | 1,730 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 757 | 1,721 | 1,721 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 756 | 1,737 | 1,739 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 756 | 1,721 | 1,721 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-one-or` | 756 | 1,720 | 1,720 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 756 | 1,720 | 1,720 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:deal-damage` | 756 | 1,719 | 1,721 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 755 | 1,735 | 1,735 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 755 | 1,726 | 1,726 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
