---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "258e2dda2f859a2a1e69486f3af77627cbc85ea6a65a8c52739931545d620773"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,643
- Oracle states: `{"exact":23168,"partial":5127,"unresolved":4348}`
- CardProgram states: `{"residual":9475,"trusted":23167,"untrusted":1}`
- Hard construction failures: 0
- Frontier fingerprint: `258e2dda2f859a2a1e69486f3af77627cbc85ea6a65a8c52739931545d620773`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,625 | 1,286 | 681 | 1,625 | missing_lowering | very_high |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 21 | 58 | missing_lowering | high |
| `effect_clause:create-token` | 539 | 531 | 14 | 46 | missing_lowering | high |
| `effect_clause:return` | 571 | 559 | 12 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 115 | 114 | 10 | 15 | missing_lowering | high |
| `effect_clause:exile` | 768 | 760 | 9 | 78 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 23 | 23 | 7 | 22 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 314 | 313 | 7 | 10 | missing_lowering | high |
| `replacement:damage-prevention` | 90 | 89 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 138 | 133 | 4 | 21 | missing_lowering | high |
| `effect_clause:deal-damage` | 598 | 587 | 3 | 20 | missing_lowering | high |
| `effect_clause:put-counter` | 533 | 530 | 3 | 16 | missing_lowering | high |
| `effect_clause:life-change` | 410 | 404 | 3 | 16 | missing_lowering | high |
| `effect_clause:destroy` | 93 | 93 | 3 | 7 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `activated_effect:return` | 130 | 130 | 3 | 4 | missing_lowering | high |
| `effect_clause:add-mana` | 50 | 48 | 3 | 4 | missing_lowering | high |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 131 | 131 | 2 | 26 | missing_lowering | high |
| `effect_clause:remove-counter` | 74 | 74 | 2 | 11 | missing_lowering | high |
| `effect_clause:sacrifice` | 289 | 288 | 2 | 10 | missing_lowering | high |
| `activated_effect:exile` | 169 | 160 | 2 | 10 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:exile` | 749 | 1,761 | 1,761 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:create-token` | 744 | 1,729 | 1,729 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:return` | 743 | 1,718 | 1,718 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-at-the-beginning` | 743 | 1,709 | 1,709 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-this-creature` | 741 | 1,698 | 1,698 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-you-get-an` | 735 | 1,705 | 1,706 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-onto-battlefield` | 735 | 1,693 | 1,693 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, replacement:damage-prevention` | 734 | 1,696 | 1,696 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-when-way-of` | 734 | 1,691 | 1,691 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:life-change` | 733 | 1,699 | 1,699 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:put-counter` | 733 | 1,699 | 1,699 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:unparsed-the-next-time` | 733 | 1,689 | 1,689 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, activated_effect:create-token` | 732 | 1,704 | 1,706 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:tap-state` | 732 | 1,697 | 1,697 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:unparsed-whenever-you-cast` | 732 | 1,689 | 1,689 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 732 | 1,688 | 1,688 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:deal-damage` | 731 | 1,703 | 1,703 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:remove-counter` | 731 | 1,694 | 1,694 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:linked-entry-card-name-ownership` | 731 | 1,691 | 1,691 |
| `continuous_layer:continuous-effect-layers-and-dependencies, effect_clause:unparsed-when-this-creature, effect_clause:destroy` | 731 | 1,690 | 1,691 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
