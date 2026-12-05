---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "8dded588fb534f6a7372e641301276619805d872dc96bb2730b86b71ce038874"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22317,"partial":5636,"unresolved":4690}`
- CardProgram states: `{"residual":10326,"trusted":22290,"untrusted":27}`
- Hard construction failures: 0
- Frontier fingerprint: `8dded588fb534f6a7372e641301276619805d872dc96bb2730b86b71ce038874`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,711 | 1,356 | 721 | 1,711 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 187 | 186 | 20 | 59 | missing_lowering | high |
| `effect_clause:create-token` | 587 | 578 | 18 | 52 | missing_lowering | high |
| `effect_clause:return` | 607 | 595 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 129 | 128 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 805 | 797 | 9 | 81 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 326 | 325 | 7 | 11 | missing_lowering | high |
| `replacement:damage-prevention` | 93 | 92 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:deal-damage` | 646 | 635 | 5 | 24 | missing_lowering | high |
| `activated_effect:create-token` | 148 | 143 | 5 | 23 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 575 | 572 | 3 | 17 | missing_lowering | high |
| `effect_clause:life-change` | 443 | 437 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 175 | 165 | 3 | 11 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 133 | 133 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 57 | 55 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 139 | 139 | 2 | 27 | missing_lowering | high |
| `effect_clause:tap-state` | 310 | 305 | 2 | 16 | missing_lowering | high |
| `effect_clause:remove-counter` | 75 | 75 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 296 | 295 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 790 | 1,851 | 1,851 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 789 | 1,822 | 1,822 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 785 | 1,797 | 1,797 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 783 | 1,805 | 1,805 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 783 | 1,786 | 1,786 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 776 | 1,792 | 1,793 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 776 | 1,781 | 1,781 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 775 | 1,786 | 1,786 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 775 | 1,783 | 1,783 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 775 | 1,778 | 1,778 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 774 | 1,794 | 1,794 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 774 | 1,793 | 1,795 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 774 | 1,787 | 1,787 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 774 | 1,786 | 1,786 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 774 | 1,776 | 1,776 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 773 | 1,776 | 1,776 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 773 | 1,775 | 1,775 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 772 | 1,781 | 1,781 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 772 | 1,781 | 1,781 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 772 | 1,778 | 1,778 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
