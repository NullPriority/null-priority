---
title: "Semantic compiler"
status: "current"
authoritative_source: "Oracle compiler and CardProgram implementation"
verified: "2026-12-01"
audience: "card implementation contributors"
maintenance: "hand-maintained"
---

# Semantic compiler

[Rules engine README](../README.md) · [Project architecture](../../ARCHITECTURE.md)

The compiler lowers recognized Oracle clauses to source-spanned typed nodes.
It retains a residual when a material clause has no exact representation.
CardProgram validation checks complete source and capability closure before
the native engine can execute the compiled card in a strict match.

Use `gated_node.py` for an existing closed battlefield triggered-node shape or
single-row spell face. Family compilers retain grammar, effects, conditions and
stable identities. Preserve explicit runtime coverage and closure-dependent
lowerability; producers with shared diagnostics or different node contracts
remain separate rather than widening the builder with unrelated switches.

| Contents | Purpose |
| --- | --- |
| [Implement a card](../../docs/extension/card-implementation.md) | Start with a pinned card, follow a residual, and verify the fix. |
| [Compiler architecture](../../docs/architecture/compiler.md) | Find stages, templates, and registration boundaries. |
| [Oracle IR](../../docs/reference/oracle-ir.md) | Inspect nodes, residuals, and diagnostic commands. |
| [Semantic node extension](../../docs/extension/semantic-node.md) | Add a reusable mechanic with typed runtime behavior. |
| [Reviewed card overrides](../../docs/extension/card-override.md) | Handle a narrow exceptional card with pinned evidence. |
