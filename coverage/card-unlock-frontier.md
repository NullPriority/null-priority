---
title: "Commander card-unlock frontier"
status: "generated"
authoritative_source: "coverage/card-unlock-frontier.json.gz"
verified: "43e20ddbb317b881a8a8cdeba6e14cad057e21a596aa7b4c4bec8e92565cc771"
audience: "compiler and rules contributors"
maintenance: "generated"
---

# Commander card-unlock frontier

This generated report ranks minimum known compiler and rules blockers for the pinned Commander-legal card snapshot. It is not a claim of complete Comprehensive Rules coverage.

## Snapshot

- Cards considered: 32,654
- Oracle states: `{"exact":22403,"partial":5878,"unresolved":4373}`
- CardProgram states: `{"residual":10251,"trusted":22402,"untrusted":1}`
- Hard construction failures: 0
- Frontier fingerprint: `43e20ddbb317b881a8a8cdeba6e14cad057e21a596aa7b4c4bec8e92565cc771`

## Highest-leverage single families

| Family | Occurrences | Cards | Sole-blocker cards | Exact abilities | Readiness | Risk |
|---|---:|---:|---:|---:|---|---|
| `continuous_layer:continuous-effect-layers-and-dependencies` | 1,636 | 1,296 | 659 | 1,636 | missing_lowering | very_high |
| `capability_dependency:permanent.transform.face_change` | 807 | 662 | 122 | 265 | implemented_untrusted | medium |
| `capability_dependency:zone.entry.public_designation` | 311 | 174 | 79 | 223 | implemented_untrusted | medium |
| `capability_dependency:card.preparation.fixed_entry_spell` | 63 | 59 | 50 | 63 | implemented_untrusted | medium |
| `capability_dependency:zone.linked_exile_return.transformed_source` | 40 | 40 | 21 | 40 | implemented_untrusted | medium |
| `effect_clause:unparsed-when-this-creature` | 179 | 178 | 20 | 58 | missing_lowering | high |
| `effect_clause:create-token` | 545 | 537 | 15 | 47 | missing_lowering | high |
| `effect_clause:return` | 571 | 559 | 12 | 35 | missing_lowering | high |
| `effect_clause:unparsed-whenever-this-creature` | 115 | 114 | 10 | 15 | missing_lowering | high |
| `effect_clause:exile` | 770 | 762 | 9 | 78 | missing_lowering | high |
| `activated_effect:unparsed-you-get-an` | 24 | 24 | 7 | 23 | missing_lowering | high |
| `effect_clause:put-onto-battlefield` | 316 | 315 | 7 | 10 | missing_lowering | high |
| `replacement:damage-prevention` | 90 | 89 | 6 | 13 | missing_lowering | very_high |
| `activated_effect:unparsed-the-next-time` | 14 | 14 | 5 | 6 | missing_lowering | high |
| `activated_effect:create-token` | 140 | 135 | 4 | 21 | missing_lowering | high |
| `effect_clause:life-change` | 412 | 406 | 4 | 17 | missing_lowering | high |
| `effect_clause:put-counter` | 534 | 531 | 3 | 16 | missing_lowering | high |
| `effect_clause:destroy` | 93 | 93 | 3 | 7 | missing_lowering | high |
| `effect_clause:variable-nonmana-repeated-granted-instances-and-permanent-spells` | 5 | 5 | 3 | 5 | missing_lowering | high |
| `capability_dependency:zone.return.attachment_departure_source` | 6 | 6 | 3 | 4 | implemented_untrusted | medium |
| `effect_clause:typed-spell-additional-cost-clause` | 56 | 56 | 3 | 3 | missing_lowering | high |
| `activated_effect:gain-control` | 22 | 22 | 3 | 3 | missing_lowering | high |
| `activated_effect:unparsed-the-next-1` | 6 | 6 | 3 | 3 | missing_lowering | high |
| `effect_clause:unparsed-at-the-beginning` | 131 | 131 | 2 | 26 | missing_lowering | high |
| `effect_clause:deal-damage` | 598 | 587 | 2 | 20 | missing_lowering | high |

## Highest-leverage bounded bundles

| Families | Exact cards | Exact abilities | Residuals |
|---|---:|---:|---:|
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, capability_dependency:zone.entry.public_designation` | 878 | 2,124 | 2,181 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, capability_dependency:card.preparation.fixed_entry_spell` | 836 | 1,964 | 1,964 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:unparsed-when-this-creature` | 832 | 1,959 | 1,959 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:exile` | 806 | 1,979 | 1,979 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, capability_dependency:zone.linked_exile_return.transformed_source` | 806 | 1,941 | 1,941 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:zone.entry.public_designation, capability_dependency:card.preparation.fixed_entry_spell` | 803 | 1,922 | 1,979 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:create-token` | 802 | 1,948 | 1,948 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:return` | 800 | 1,936 | 1,936 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:unparsed-at-the-beginning` | 800 | 1,927 | 1,927 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:zone.entry.public_designation, effect_clause:unparsed-when-this-creature` | 798 | 1,917 | 1,974 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:unparsed-whenever-this-creature` | 797 | 1,916 | 1,916 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, activated_effect:unparsed-you-get-an` | 792 | 1,924 | 1,925 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:put-onto-battlefield` | 792 | 1,911 | 1,911 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:life-change` | 791 | 1,918 | 1,918 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, replacement:damage-prevention` | 791 | 1,914 | 1,914 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:unparsed-when-way-of` | 791 | 1,909 | 1,909 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, capability_dependency:zone.return.attachment_departure_source` | 791 | 1,907 | 1,907 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, effect_clause:put-counter` | 790 | 1,917 | 1,917 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, activated_effect:unparsed-the-next-time` | 790 | 1,907 | 1,907 |
| `continuous_layer:continuous-effect-layers-and-dependencies, capability_dependency:permanent.transform.face_change, activated_effect:create-token` | 789 | 1,922 | 1,924 |

## Hard construction failures

- None in the pinned Commander-legal snapshot.

## Boundary

This is a minimum-known-blocker frontier for the pinned Commander-legal snapshot. It does not prove complete Comprehensive Rules behavior.
The JSON artifact contains every card, every represented material ability, canonical blocker sets, dependency categories, and the bounded one/two/three-family evaluation.
