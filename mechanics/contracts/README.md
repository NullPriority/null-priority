---
title: "Mechanic contracts"
status: "current"
authoritative_source: "mechanic contract schema and contract files"
verified: "2026-12-01"
audience: "rules and compiler contributors"
maintenance: "hand-maintained"
---

# Mechanic contracts

[Project README](../../README.md) · [Rules metadata](../../rules/README.md)

A versioned contract states the exact rules behavior reviewed for a mechanic.
It identifies the source rules, supported and blocked variants, dependencies,
state reads and writes, and ownership of timing, costs, targets, effects, and
choices. Its evidence covers the relevant multiplayer ordering, visibility,
copying, zone changes, and replacement or layer interactions.

Each contract uses the [mechanic contract schema](../contract.schema.json)
and cross-field checks in [mechanic_contracts.py](../../quorune/mechanic_contracts.py).
Trust requires reviewed evidence, witness cards, tests, and no known blockers
for the supported variant. A partial contract records the verified pieces and
the remaining boundaries.

| Contents | Purpose |
| --- | --- |
| [Mechanics coverage](../../coverage/mechanics-coverage.md) | Current contract inventory, status, and blockers. |
| [Mechanic capability extension](../../docs/extension/mechanic-capability.md) | Define and verify a reusable rules capability. |
| [Rules assurance model](../../docs/rules/assurance-model.md) | Interpret trust and source-pinned evidence. |
| [Interaction coverage](../../docs/testing/interaction-coverage.md) | Record which behavior a test proves for a pair or group of rules pieces. |

Run `simctl rules sync` to overlay the changed contract's hash and status into
the mechanics registry. Run `simctl rules verify` to check structure.
