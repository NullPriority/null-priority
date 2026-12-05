---
title: "Compact CI card dependencies"
status: "generated"
authoritative_source: "tests/fixtures/compact-ci-fixtures.json and platform/test-shards.json"
verified: "f4f6207c9c8dfc2ed2ed35a9bc0ff73a6fceec1bf85bdbdc9ff2e60481061406"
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
| Fixture files | 1731 |
| Cards | 9847 |
| Rulings | 35667 |
| Modules inspected | 2198 |
| Static requirements | 173047 |
| Declared dynamic requirements | 15478 |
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
| functional-01 | 150 | closed |
| functional-02 | 185 | closed |
| functional-03 | 282 | closed |
| functional-04 | 163 | closed |
| functional-05 | 166 | closed |
| functional-06 | 179 | closed |
| functional-07 | 189 | closed |
| functional-08 | 250 | closed |
| functional-09 | 147 | closed |
| functional-10 | 184 | closed |
| functional-11 | 119 | closed |
| functional-12 | 150 | closed |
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
| windows-compat | 22 | closed |

The JSON companion contains canonical identities, fixture owners, source
provenance, unresolved dynamics, and exact missing dependencies.
