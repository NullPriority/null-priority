---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "9f6366d4a8d0c75ebfe3cd1838803286b815972ee0dfa9cb4703aaab07b3ceda"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 31,623
- Oracle states: `{"exact":21458,"partial":5575,"unresolved":4590}`
- CardProgram states: `{"residual":10165,"trusted":21446,"untrusted":12}`
- Hard construction failures: 0
- Frontier fingerprint: `9f6366d4a8d0c75ebfe3cd1838803286b815972ee0dfa9cb4703aaab07b3ceda`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,658 | 1,315 | 694 | 1,658 | missing_lowering | very_high |
| `effect_clause:create-token` | 572 | 563 | 17 | 53 | missing_lowering | high |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 15 | 50 | missing_lowering | high |
| `effect_clause:return` | 620 | 607 | 11 | 36 | missing_lowering | high |
| `effect_clause:exile` | 797 | 787 | 9 | 83 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 127 | 126 | 9 | 14 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 316 | 315 | 9 | 13 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 27 | 27 | 7 | 26 | missing_lowering | high |
| `keyword_dependency:harmonize` | 9 | 9 | 7 | 9 | missing_contract | medium |
| `replacement:damage-prevention` | 93 | 92 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:unparsed-at-the-beginning` | 138 | 138 | 5 | 29 | missing_lowering | high |
| `effect_clause:deal-damage` | 635 | 625 | 5 | 24 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 549 | 546 | 3 | 18 | missing_lowering | high |
| `activated_effect:create-token` | 141 | 136 | 3 | 17 | missing_lowering | high |
| `effect_clause:life-change` | 426 | 421 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 176 | 166 | 3 | 12 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 134 | 134 | 3 | 4 | missing_lowering | high |
| `effect_clause:copy` | 62 | 62 | 3 | 3 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 55 | 55 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 291 | 290 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 755 | 1,791 | 1,791 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:create-token, effect_clause:unparsed-when-this-creature` | 752 | 1,761 | 1,761 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 751 | 1,737 | 1,737 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 747 | 1,744 | 1,744 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 745 | 1,722 | 1,722 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 742 | 1,721 | 1,721 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 740 | 1,734 | 1,735 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, keyword_dependency:harmonize` | 740 | 1,717 | 1,717 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 739 | 1,732 | 1,732 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 739 | 1,721 | 1,721 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 738 | 1,726 | 1,726 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 738 | 1,724 | 1,724 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 738 | 1,714 | 1,714 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-one-or` | 737 | 1,713 | 1,713 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 737 | 1,713 | 1,713 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 737 | 1,713 | 1,713 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 736 | 1,725 | 1,727 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 736 | 1,720 | 1,720 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 736 | 1,719 | 1,719 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 736 | 1,716 | 1,716 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
