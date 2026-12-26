---
title: "Tooling instructions"
status: "current"
authoritative_source: "scoped tooling contribution and verification policy"
verified: "2026-12-25"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Tooling instructions

Read the [agent development workflow](../docs/development/agent-workflow.md)
and the [CI pipeline](../docs/development/ci-pipeline.md). Use
[generated-artifacts policy](../platform/generated-artifacts.json) to find
the owner, storage mode (`tracked` vs `artifact`), cache inputs, and
generated-output contract. Use
[change-impact policy](../platform/change-impact-policy.json) and the
quick-gate dry run to find affected checks. Preserve fail-closed artifact
validation and exact-source evidence. Ordinary pushes do not require a
separate generation branch or pre-push finalization receipt; CI builds and
publishes `artifact` reports automatically.

Local writes, background warming and CI use the same generated-owner runner.
Use `finalize_generated.py --warm-cache --owner <id> --db <existing-pinned-db>`
for local report needs; the manifest supplies prerequisites and invalidation.
Warm mode validates tracked prerequisites without writing them, excludes manual
history, and never grants finalization or certification. Use the controller
refresh hook for a clean detached tracking checkout. Keep source, database,
upstream output and payload checks; a file's presence or timestamp is not reuse
evidence. Checkpoint after completed owners and resume through their cache keys.
Keep cache diagnostics and operational state under ignored storage, never Git.
In multi-worker or campaign runs, run registered generation centrally once per
frozen candidate in dependency order as described in
[verification.md](../.agents/skills/null-priority-card-family-consolidation/references/verification.md).
