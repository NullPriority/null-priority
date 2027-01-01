---
title: "Documentation map and standard"
status: "current"
authoritative_source: "platform/documentation-policy.json and the maintained documentation set"
verified: "2026-12-01"
audience: "users, operators, contributors, and coding agents"
maintenance: "hand-maintained"
---

# Documentation map and standard

This page is the authoritative map for maintained project documentation.
Current prose explains stable contracts and links to generated evidence for
changing measurements. Accepted decisions remain in ADRs; release chronology
belongs in the changelog or `docs/history/`.

## Start here

- [Product overview and quick start](../README.md)
- [Architecture portal](../ARCHITECTURE.md)
- [Implement a card](extension/card-implementation.md)
- [Rules engine](../quorune/README.md) · [Semantic compiler](../quorune/compiler/README.md)
- [Server](../server/README.md) · [Web client](../web/README.md)
- [Contributor contract](../CONTRIBUTING.md)
- [AI use in development](../AI-DECLARATION.md)
- [Security policy](../SECURITY.md)
- [Code of Conduct](../CODE_OF_CONDUCT.md)
- [Agent instructions](../AGENTS.md)
- [Meridian map direction](../web/src/tabletop/scene/atlas/AGENTS.md)
- [Agent development workflow](development/agent-workflow.md)
- [Rebrand and compatibility status](REBRAND_STATUS.md)
- [Migrating to Null Priority](MIGRATING_TO_QUORUNE.md)

## Product, operations, and protocol

- [Browser product guide](product/browser.md)
- [How Local AI plays Commander](product/local-ai.md)
- [Pinned cards and queued responses proposal](product/pinned-cards.md)
- [Tabletop UI v2 proposal](design/tabletop-ui-v2.md) · [Implementation stories](design/tabletop-ui-v2-stories.md)
- [Studio template preview assets](../web/src/assets/artwork-recipe-previews/README.md)
- [Local application operations](operations/local-app.md)
- [Discord game invitations and server membership](operations/discord-invites.md)
- [Hosted deployment boundary](operations/hosted.md)
- [Network protocol](reference/protocol.md)
- [Generated protocol inventory](development/ci-pipeline.md#generated-reports)
- [Game Record contract](reference/game-record.md)
- [Oracle IR reference](reference/oracle-ir.md)
- [Local card database](../data/README.md)
- [Protocol smoke fixture](../demo/SMOKE_TEST.md)

## Architecture

- [System context](architecture/context.md)
- [Runtime containers](architecture/containers.md)
- [Rules kernel](architecture/rules-kernel.md)
- [CardProgram architecture](architecture/card-programs.md)
- [Oracle compiler architecture](architecture/compiler.md)
- [Typed semantic handlers](architecture/semantic-handlers.md)
- [Runtime components](architecture/runtime-components.md)
- [Reusable rules pieces](architecture/reusable-rules-pieces.md)
- [Counter placement](architecture/counter-placement.md)
- [Damage transaction](architecture/damage.md)
- [Damage prevention](architecture/prevention.md)
- [Drawing](architecture/drawing.md)
- [Library inspection and ordering](architecture/library-ordering.md)
- [Target legality and protection](architecture/target-legality.md)
- [Trust closure](architecture/trust-closure.md)
- [Server runtime](architecture/server-runtime.md)
- [Replay](architecture/replay.md)
- [Visibility](architecture/visibility.md)
- [Dependency and mutation rules](architecture/dependency-rules.md)
- [Architecture decisions](adr/index.md)
- [Native game authority and migration gates](adr/0184-native-gameplay-authority.md)
- [Rust workspace ownership](../ARCHITECTURE.md#rust-ownership)
- [Rust build measurements and runtime profiling](../rust/rules-runtime/README.md#measure-builds-and-profile-the-runtime)

## Rules, compiler, and extension references

- [Rules assurance model](rules/assurance-model.md)
- [Current rules claim boundary](RULES_COMPLETENESS_STATUS.md)
- [Mechanic contracts](../mechanics/contracts/README.md)
- [Derived rules metadata](../rules/README.md)
- [Implement a card](extension/card-implementation.md)
- [Card override extension](extension/card-override.md)
- [Mechanic capability extension](extension/mechanic-capability.md)
- [Semantic node extension](extension/semantic-node.md)
- [Runtime component extension](extension/runtime-component.md)
- [Declarative P2 wire spec schema](../quorune/compiler/p2_wire_specs/SCHEMA.md)

## Optional clients

- [Commander Campaign](product/browser.md#play-commander-campaign) · [Campaign storage and results](adr/0183-commander-campaign.md)
- [Local Commander demo](operations/local-app.md#local-commander-demo) · [Pilot decision](adr/0182-local-commander-pilot.md)

- [Provider adapters](optional-clients/providers.md)
- [Null Priority Pilot Harness adapter](optional-clients/codex-arena.md)
- [Pilot Harness operational skill](../.agents/skills/quorune-pilot-harness/SKILL.md)

Optional clients consume the ordinary seat-projected protocol. They do not
define rules authority or become a production runtime dependency.

## Testing and development

- [Testing strategy](testing/strategy.md)
- [CI pipeline and local workflow](development/ci-pipeline.md)
- [Audit duplication and behavior ownership](development/code-health.md)
- [Card throughput and factory operations](../.agents/skills/null-priority-card-throughput/SKILL.md)
- [Locate an owner and verify a caller](../.agents/skills/null-priority-card-family-consolidation/references/ownership.md)
- [Card family consolidation skill](../.agents/skills/null-priority-card-family-consolidation/SKILL.md)
- [Native rules build](../rust/rules-runtime/README.md)
- [Rust compiler and runtime conformance](../rust/engine-conformance/README.md)
- [Batch Rust migration tools](../rust/migration/README.md)
- [Interaction coverage](testing/interaction-coverage.md)
- [Replay testing](testing/replay.md)
- [Privacy testing](testing/privacy.md)
- [Mutation testing](testing/mutation.md)

## Legal, privacy, and security

- [Legal and third-party content boundary](LEGAL_CONTENT_BOUNDARY.md)
- [Threat model](THREAT_MODEL.md)
- [Security policy](../SECURITY.md)
- [Software license](../LICENSE)

## Generated current status

- [Platform implementation status](development/ci-pipeline.md#generated-reports)
- [Architecture debt status](development/ci-pipeline.md#generated-reports)
- [Compiler coverage status](development/ci-pipeline.md#generated-reports)
- [Rules dependency queue](development/ci-pipeline.md#generated-reports)
- [Platform readiness](development/ci-pipeline.md#generated-reports)
- [Card-unlock frontier](development/ci-pipeline.md#generated-reports)
- [Reusable rules-piece matrix](development/ci-pipeline.md#generated-reports)
- [Reusable rules-piece delta](development/ci-pipeline.md#generated-reports)
- [Complex-card composition](development/ci-pipeline.md#generated-reports)
- [Mechanics coverage](../coverage/mechanics-coverage.md)
- [Rules coverage](../coverage/rules-coverage.md)
- [Rules conformance coverage](../coverage/rules-conformance.md)
- [Rules delta](../coverage/rules-delta.md)
- [CI escape report](development/ci-pipeline.md#generated-reports)
- [Compact CI card dependencies](development/ci-pipeline.md#generated-reports)

## Decision and compatibility records

- [Changelog](../CHANGELOG.md)
- [Architecture decision records](adr/index.md)
- [Generated-artifact finalization decision](adr/0042-canonical-generated-artifact-finalization.md)
- [Face-status timestamp compatibility](adr/0150-versioned-face-status-timestamps.md)
- [Face-down characteristic compatibility](adr/0151-versioned-face-down-characteristics.md)
- [State-based physical departure ordering](adr/0152-state-based-physical-departure-order.md)
- [Merged commander damage identities](adr/0153-merged-commander-damage-identities.md)
- [Physical commander destination replacement](adr/0154-physical-commander-destination-replacement.md)
- [Semantic-pack compatibility](history/semantic-packs.md)

## Maintenance rules

- Prefer editing an existing owner over adding a document.
- Give each document one dominant purpose and one audience.
- Keep hand-maintained current guidance free of copied metrics and transient
  branches, pull requests, and workflow runs.
- Put changing inventories in machine-readable generated artifacts and link to
  them from concise dashboards.
- Link to an authority instead of repeating its contract in several places.
- Delete superseded guidance in the same change as its replacement.
- Add an ADR only for a durable decision with meaningful alternatives and
  consequences.
- Run `scripts/finalize_generated.py --write` before the final commit; it also
  validates documentation and generated freshness.
