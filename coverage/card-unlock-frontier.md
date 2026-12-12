---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "536f07b5e164c59333a6351808571abc616aa870ea08785c6a80f0df7505ebd7"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22845,"partial":5306,"unresolved":4492}`
- CardProgram states: `{"residual":9798,"trusted":22843,"untrusted":2}`
- Hard construction failures: 0
- Frontier fingerprint: `536f07b5e164c59333a6351808571abc616aa870ea08785c6a80f0df7505ebd7`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,637 | 1,298 | 691 | 1,637 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 181 | 180 | 20 | 57 | missing_lowering | high |
| `effect_clause:create-token` | 550 | 542 | 14 | 46 | missing_lowering | high |
| `effect_clause:return` | 585 | 573 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 119 | 118 | 10 | 15 | missing_lowering | high |
| `effect_clause:exile` | 782 | 774 | 9 | 79 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 313 | 312 | 7 | 10 | missing_lowering | high |
| `replacement:damage-prevention` | 91 | 90 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 140 | 135 | 4 | 21 | missing_lowering | high |
| `effect_clause:deal-damage` | 608 | 597 | 3 | 20 | missing_lowering | high |
| `effect_clause:put-counter` | 540 | 537 | 3 | 16 | missing_lowering | high |
| `effect_clause:life-change` | 423 | 417 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 172 | 162 | 3 | 11 | missing_lowering | high |
| `effect_clause:destroy` | 94 | 94 | 3 | 7 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 132 | 132 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 54 | 52 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 134 | 134 | 2 | 26 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 295 | 294 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 758 | 1,773 | 1,773 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 753 | 1,740 | 1,740 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 752 | 1,720 | 1,720 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 751 | 1,729 | 1,729 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 750 | 1,709 | 1,709 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 744 | 1,716 | 1,717 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 744 | 1,704 | 1,704 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 743 | 1,707 | 1,707 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 743 | 1,702 | 1,702 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 742 | 1,710 | 1,710 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 742 | 1,710 | 1,710 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 742 | 1,700 | 1,700 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 741 | 1,715 | 1,717 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 741 | 1,708 | 1,708 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 741 | 1,700 | 1,700 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 741 | 1,699 | 1,699 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 740 | 1,714 | 1,714 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 740 | 1,705 | 1,705 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 740 | 1,705 | 1,705 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 740 | 1,702 | 1,702 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
