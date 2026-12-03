---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "abb424ec1562c0a67314b743b1702083ac0d3fe4f3539154811e915402b5331c"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":22082,"partial":5791,"unresolved":4770}`
- CardProgram states: `{"residual":10561,"trusted":22068,"untrusted":14}`
- Hard construction failures: 0
- Frontier fingerprint: `abb424ec1562c0a67314b743b1702083ac0d3fe4f3539154811e915402b5331c`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,765 | 1,406 | 748 | 1,765 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 191 | 190 | 23 | 62 | missing_lowering | high |
| `effect_clause:create-token` | 606 | 597 | 19 | 58 | missing_lowering | high |
| `effect_clause:return` | 618 | 606 | 11 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 130 | 129 | 11 | 16 | missing_lowering | high |
| `effect_clause:exile` | 817 | 808 | 9 | 81 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 329 | 328 | 8 | 12 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 24 | 24 | 7 | 23 | missing_lowering | high |
| `replacement:damage-prevention` | 94 | 93 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:deal-damage` | 657 | 646 | 5 | 24 | missing_lowering | high |
| `activated_effect:create-token` | 153 | 148 | 5 | 23 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 142 | 142 | 4 | 29 | missing_lowering | high |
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
| `effect_clause:tap-state` | 315 | 310 | 2 | 16 | missing_lowering | high |
| `effect_clause:remove-counter` | 76 | 76 | 2 | 11 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 820 | 1,908 | 1,908 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 820 | 1,885 | 1,885 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 817 | 1,856 | 1,856 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 813 | 1,862 | 1,862 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 813 | 1,843 | 1,843 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 807 | 1,839 | 1,839 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 806 | 1,850 | 1,851 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 805 | 1,843 | 1,843 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 805 | 1,840 | 1,840 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 805 | 1,835 | 1,835 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 804 | 1,851 | 1,851 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 804 | 1,850 | 1,852 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 804 | 1,845 | 1,845 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 804 | 1,843 | 1,843 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 804 | 1,833 | 1,833 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 803 | 1,833 | 1,833 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 803 | 1,832 | 1,832 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 802 | 1,839 | 1,839 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 802 | 1,838 | 1,838 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 802 | 1,835 | 1,835 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
