---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "873f745b36f74394afcaabf5bbea761918c4bd8bd0787f7498b1780c49b74a1f"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 31,623
- Oracle states: `{"exact":21387,"partial":5626,"unresolved":4610}`
- CardProgram states: `{"residual":10236,"trusted":21375,"untrusted":12}`
- Hard construction failures: 0
- Frontier fingerprint: `873f745b36f74394afcaabf5bbea761918c4bd8bd0787f7498b1780c49b74a1f`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,675 | 1,330 | 703 | 1,675 | missing_lowering | very_high |
| `effect_clause:create-token` | 574 | 565 | 17 | 53 | missing_lowering | high |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 15 | 50 | missing_lowering | high |
| `effect_clause:return` | 623 | 610 | 11 | 36 | missing_lowering | high |
| `effect_clause:exile` | 799 | 789 | 9 | 83 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 128 | 127 | 9 | 14 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 318 | 317 | 9 | 13 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 28 | 28 | 8 | 27 | missing_lowering | high |
| `keyword_dependency:harmonize` | 9 | 9 | 7 | 9 | missing_contract | medium |
| `replacement:damage-prevention` | 93 | 92 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:unparsed-at-the-beginning` | 138 | 138 | 5 | 29 | missing_lowering | high |
| `effect_clause:deal-damage` | 635 | 625 | 5 | 24 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 550 | 547 | 3 | 18 | missing_lowering | high |
| `activated_effect:create-token` | 142 | 137 | 3 | 17 | missing_lowering | high |
| `effect_clause:life-change` | 431 | 426 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 178 | 168 | 3 | 12 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 134 | 134 | 3 | 4 | missing_lowering | high |
| `effect_clause:copy` | 62 | 62 | 3 | 3 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 55 | 55 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 295 | 294 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 764 | 1,808 | 1,808 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:create-token, effect_clause:unparsed-when-this-creature` | 761 | 1,778 | 1,778 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 760 | 1,754 | 1,754 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 756 | 1,761 | 1,761 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 754 | 1,739 | 1,739 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 751 | 1,738 | 1,738 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 750 | 1,752 | 1,753 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, keyword_dependency:harmonize` | 749 | 1,734 | 1,734 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 748 | 1,749 | 1,749 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 748 | 1,738 | 1,738 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 747 | 1,743 | 1,743 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 747 | 1,741 | 1,741 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 747 | 1,731 | 1,731 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-one-or` | 746 | 1,730 | 1,730 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 746 | 1,730 | 1,730 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 746 | 1,730 | 1,730 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 745 | 1,742 | 1,744 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 745 | 1,737 | 1,737 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 745 | 1,736 | 1,736 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 745 | 1,733 | 1,733 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
