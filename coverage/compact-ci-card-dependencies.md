---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "f25ac2135b777758406f519354184238d54101bb709633d08b78d84a8f09b697"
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
| Fixture files | 1733 |
| Cards | 9890 |
| Rulings | 35880 |
| Modules inspected | 2393 |
| Static requirements | 189826 |
| Declared dynamic requirements | 17025 |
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
| functional-01 | 164 | closed |
| functional-02 | 192 | closed |
| functional-03 | 296 | closed |
| functional-04 | 176 | closed |
| functional-05 | 173 | closed |
| functional-06 | 186 | closed |
| functional-07 | 205 | closed |
| functional-08 | 265 | closed |
| functional-09 | 151 | closed |
| functional-10 | 193 | closed |
| functional-11 | 123 | closed |
| functional-12 | 235 | closed |
| generated-validation | 34 | closed |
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
