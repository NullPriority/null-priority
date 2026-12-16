---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "74b489bd66c04ef8cd7b8af3939fd14519500a55517c19edf7ea7816afeb368e"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,654
- Oracle states: `{"exact":23342,"partial":5032,"unresolved":4280}`
- CardProgram states: `{"residual":9312,"trusted":23341,"untrusted":1}`
- Hard construction failures: 0
- Frontier fingerprint: `74b489bd66c04ef8cd7b8af3939fd14519500a55517c19edf7ea7816afeb368e`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,613 | 1,276 | 678 | 1,613 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 178 | 177 | 21 | 57 | missing_lowering | high |
| `effect_clause:create-token` | 530 | 522 | 14 | 46 | missing_lowering | high |
| `effect_clause:return` | 558 | 546 | 11 | 33 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 114 | 113 | 10 | 15 | missing_lowering | high |
| `effect_clause:exile` | 745 | 737 | 9 | 74 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 22 | 22 | 7 | 21 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 301 | 300 | 7 | 9 | missing_lowering | high |
| `replacement:damage-prevention` | 89 | 88 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 134 | 130 | 4 | 21 | missing_lowering | high |
| `effect_clause:life-change` | 406 | 400 | 4 | 17 | missing_lowering | high |
| `effect_clause:deal-damage` | 587 | 576 | 3 | 19 | missing_lowering | high |
| `effect_clause:put-counter` | 528 | 525 | 3 | 16 | missing_lowering | high |
| `effect_clause:destroy` | 90 | 90 | 3 | 7 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 128 | 128 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 44 | 42 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 52 | 52 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 130 | 130 | 2 | 26 | missing_lowering | high |
| `effect_clause:remove-counter` | 73 | 73 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 283 | 283 | 2 | 10 | missing_lowering | high |
| `activated_effect:exile` | 169 | 160 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 745 | 1,744 | 1,744 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 740 | 1,716 | 1,716 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 739 | 1,696 | 1,696 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 738 | 1,703 | 1,703 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 737 | 1,685 | 1,685 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 731 | 1,691 | 1,692 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 731 | 1,679 | 1,679 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 730 | 1,687 | 1,687 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 730 | 1,683 | 1,683 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 730 | 1,678 | 1,678 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 729 | 1,686 | 1,686 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 729 | 1,676 | 1,676 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 728 | 1,691 | 1,693 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 728 | 1,684 | 1,684 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 728 | 1,676 | 1,676 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 728 | 1,675 | 1,675 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 727 | 1,689 | 1,689 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 727 | 1,681 | 1,681 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 727 | 1,678 | 1,678 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:destroy` | 727 | 1,677 | 1,678 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
