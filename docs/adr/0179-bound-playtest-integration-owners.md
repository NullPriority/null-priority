---
title: "ADR 0179: Bound the playtest integration owners"
status: "ADR"
authoritative_source: "Architecture guard baseline, identified loop and server owners, and focused replay evidence"
verified: "2026-12-01"
audience: "rules, server, replay, and architecture contributors"
maintenance: "hand-maintained"
adr_id: "0179"
decision_status: "accepted"
date: "2026-12-01"
---

# ADR 0179: Bound the playtest integration owners

## Context

The playtest integration introduces witnessed loop replay, bounded result
projection and scoped account and deck routes. Native commands, compact replay,
and administrative transitions need the same legality and transaction owners.
Several existing owners and their integration methods cross the repository's
logical-line threshold during this integration.

## Decision

Declare the exact loop observers and commit owners in the architecture policy.
Preserve the existing battlefield membership mutation under the zone owner.
Deck advice reads printed face projections from the card catalog.

Bind the exact measured module and method ceilings for this integration with
ARCH-EXC-0068. Existing engine, direct state mutation, registered operation,
and runtime Oracle interpretation restrictions remain enforced. New loop
projections require a verified native witness, replay fidelity, and unchanged
consent and priority boundaries.

## Alternatives

Raising the global line limit would discard useful protection for unrelated
owners. An immediate extraction across all affected owners would mix replay and
authorization changes with the integration. Review can track each measured
ceiling and retire it through focused follow-up changes.

## Consequences

The exception caps the listed owners at their current size. Reduce the next
changes by extracting smaller shared owners and retaining focused evidence
for their existing entry points. Remove the ceiling entries as each owner
falls below its threshold.
