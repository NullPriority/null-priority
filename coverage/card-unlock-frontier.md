---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "9fdef4006908828ea78bfaa0bb7f989cf8a259f8a73b25fe0325275de3c9e902"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 31,623
- Oracle states: `{"exact":21549,"partial":5507,"unresolved":4567}`
- CardProgram states: `{"residual":10074,"trusted":21537,"untrusted":12}`
- Hard construction failures: 0
- Frontier fingerprint: `9fdef4006908828ea78bfaa0bb7f989cf8a259f8a73b25fe0325275de3c9e902`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,641 | 1,300 | 685 | 1,641 | missing_lowering | very_high |
| `effect_clause:create-token` | 566 | 557 | 17 | 53 | missing_lowering | high |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 15 | 50 | missing_lowering | high |
| `effect_clause:return` | 612 | 600 | 11 | 35 | missing_lowering | high |
| `effect_clause:exile` | 793 | 784 | 9 | 81 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 127 | 126 | 9 | 14 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 310 | 309 | 9 | 13 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 24 | 24 | 7 | 23 | missing_lowering | high |
| `keyword_dependency:harmonize` | 9 | 9 | 7 | 9 | missing_contract | medium |
| `replacement:damage-prevention` | 93 | 92 | 6 | 13 | missing_lowering | very_high |
| `effect_clause:unparsed-at-the-beginning` | 137 | 137 | 5 | 29 | missing_lowering | high |
| `effect_clause:deal-damage` | 631 | 621 | 5 | 24 | missing_lowering | high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `effect_clause:put-counter` | 548 | 545 | 3 | 18 | missing_lowering | high |
| `activated_effect:create-token` | 140 | 135 | 3 | 17 | missing_lowering | high |
| `effect_clause:life-change` | 425 | 420 | 3 | 16 | missing_lowering | high |
| `activated_effect:exile` | 173 | 163 | 3 | 12 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 130 | 130 | 3 | 4 | missing_lowering | high |
| `effect_clause:copy` | 61 | 61 | 3 | 3 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 55 | 55 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 23 | 23 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 290 | 289 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 745 | 1,772 | 1,772 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:create-token, effect_clause:unparsed-when-this-creature` | 743 | 1,744 | 1,744 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 742 | 1,720 | 1,720 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 738 | 1,726 | 1,726 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 736 | 1,705 | 1,705 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 733 | 1,704 | 1,704 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 731 | 1,714 | 1,715 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, keyword_dependency:harmonize` | 731 | 1,700 | 1,700 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 730 | 1,715 | 1,715 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 730 | 1,704 | 1,704 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 729 | 1,709 | 1,709 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 729 | 1,707 | 1,707 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 729 | 1,697 | 1,697 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-one-or` | 728 | 1,696 | 1,696 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 728 | 1,696 | 1,696 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 728 | 1,696 | 1,696 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 727 | 1,708 | 1,710 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:exile` | 727 | 1,703 | 1,703 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 727 | 1,702 | 1,702 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 727 | 1,699 | 1,699 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
