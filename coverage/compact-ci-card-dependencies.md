---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "54758b492d5460a8d75157e4d342654b9820d5afdf50ebc76facd319eff5f044"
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
| Fixture files | 1654 |
| Cards | 9644 |
| Rulings | 34191 |
| Modules inspected | 2023 |
| Static requirements | 156554 |
| Declared dynamic requirements | 14025 |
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
| functional-01 | 134 | closed |
| functional-02 | 166 | closed |
| functional-03 | 266 | closed |
| functional-04 | 143 | closed |
| functional-05 | 144 | closed |
| functional-06 | 167 | closed |
| functional-07 | 175 | closed |
| functional-08 | 227 | closed |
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
