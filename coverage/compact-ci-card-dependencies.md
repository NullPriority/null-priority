---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "bb63af272406d7cfb5cb7dd1bceb7a240857a85d2b34bdd7784f53cc11cd9a50"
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
| Fixture files | 1828 |
| Cards | 10273 |
| Rulings | 36953 |
| Modules inspected | 2561 |
| Static requirements | 206745 |
| Declared dynamic requirements | 18264 |
| Unresolved dynamic sites | 0 |
| Missing cards | 0 |
| Missing deck dependencies | 0 |
| Fixture identity conflicts | 0 |

## Shard closure

| Shard | Modules | Status |
| --- | ---: | --- |
| casting-costs-mana | 96 | closed |
| combat-declarations | 29 | closed |
| compiler-cardprogram | 155 | closed |
| core-domain | 14 | closed |
| counter-continuous-effects | 67 | closed |
| deterministic-game-regressions | 6 | closed |
| events-replacement-zone | 89 | closed |
| functional-01 | 250 | closed |
| functional-02 | 193 | closed |
| functional-03 | 250 | closed |
| functional-04 | 189 | closed |
| functional-05 | 199 | closed |
| functional-06 | 192 | closed |
| functional-07 | 221 | closed |
| functional-08 | 190 | closed |
| functional-09 | 189 | closed |
| functional-10 | 208 | closed |
| functional-11 | 186 | closed |
| functional-12 | 210 | closed |
| generated-validation | 84 | closed |
| main-integration-smoke | 3 | closed |
| main-smoke | 6 | closed |
| merge-core | 9 | closed |
| multiplayer-commander | 19 | closed |
| nightly-property | 3 | closed |
| server-replay-privacy | 75 | closed |
| state-actions-damage | 23 | closed |
| targets-choices-continuations | 90 | closed |
| triggers-turns-exact-decks | 22 | closed |
| windows-compat | 23 | closed |

The JSON companion contains canonical identities, fixture owners, source
provenance, unresolved dynamics, and exact missing dependencies.
