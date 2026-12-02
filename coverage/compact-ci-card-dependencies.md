---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "2775e8ef97306c0a2d4b850ee63efd200e693e0bf59664caddbb0d114d44cfbd"
audience: "maintainers and contributors"
maintenance: "generated"
---

# Compact CI card dependencies

This report measures whether every test module assigned to a compact-card
database shard has a statically discovered or explicitly declared card and
deck dependency that resolves through the canonical fixture manifest.

Overall closure: **closed**.

| Measure | Value |
| --- | ---: |
| Fixture files | 1730 |
| Cards | 9844 |
| Rulings | 35667 |
| Modules inspected | 2109 |
| Static requirements | 164846 |
| Declared dynamic requirements | 14668 |
| Unresolved dynamic sites | 0 |
| Missing cards | 0 |
| Missing deck dependencies | 0 |
| Fixture identity conflicts | 0 |

## Shard closure

| Shard | Modules | Status |
| --- | ---: | --- |
| casting-costs-mana | 95 | closed |
| combat-declarations | 29 | closed |
| compiler-cardprogram | 155 | closed |
| core-domain | 14 | closed |
| counter-continuous-effects | 67 | closed |
| deterministic-game-regressions | 6 | closed |
| events-replacement-zone | 89 | closed |
| functional-01 | 139 | closed |
| functional-02 | 172 | closed |
| functional-03 | 276 | closed |
| functional-04 | 153 | closed |
| functional-05 | 163 | closed |
| functional-06 | 174 | closed |
| functional-07 | 181 | closed |
| functional-08 | 236 | closed |
| functional-09 | 142 | closed |
| functional-10 | 178 | closed |
| functional-11 | 115 | closed |
| functional-12 | 146 | closed |
| generated-validation | 34 | closed |
| main-integration-smoke | 3 | closed |
| main-smoke | 6 | closed |
| merge-core | 9 | closed |
| multiplayer-commander | 19 | closed |
| nightly-property | 3 | closed |
| server-replay-privacy | 74 | closed |
| state-actions-damage | 23 | closed |
| targets-choices-continuations | 89 | closed |
| triggers-turns-exact-decks | 22 | closed |
| windows-compat | 21 | closed |

The JSON companion contains canonical identities, fixture owners, source
provenance, unresolved dynamics, and exact missing dependencies.
