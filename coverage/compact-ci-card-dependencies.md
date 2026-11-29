---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "027497d23044ec0b00ee84d949e662cf4abc802f01b6bfbaa7fa7ff361176734"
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
| Fixture files | 1658 |
| Cards | 9666 |
| Rulings | 34277 |
| Modules inspected | 2048 |
| Static requirements | 159952 |
| Declared dynamic requirements | 14241 |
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
| functional-01 | 135 | closed |
| functional-02 | 168 | closed |
| functional-03 | 271 | closed |
| functional-04 | 145 | closed |
| functional-05 | 149 | closed |
| functional-06 | 168 | closed |
| functional-07 | 178 | closed |
| functional-08 | 233 | closed |
| functional-09 | 141 | closed |
| functional-10 | 169 | closed |
| functional-11 | 111 | closed |
| functional-12 | 146 | closed |
| generated-validation | 34 | closed |
| main-integration-smoke | 3 | closed |
| main-smoke | 6 | closed |
| merge-core | 9 | closed |
| multiplayer-commander | 19 | closed |
| nightly-property | 3 | closed |
| server-replay-privacy | 73 | closed |
| state-actions-damage | 23 | closed |
| targets-choices-continuations | 89 | closed |
| triggers-turns-exact-decks | 22 | closed |
| windows-compat | 21 | closed |

The JSON companion contains canonical identities, fixture owners, source
provenance, unresolved dynamics, and exact missing dependencies.
