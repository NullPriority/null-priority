---
title: "Implement a card"
status: "current"
authoritative_source: "simctl card commands, compiler trust checks, and fixture workflow"
verified: "2026-12-01"
audience: "card implementation contributors"
maintenance: "hand-maintained"
---

# Implement a card

[Project README](../../README.md) · [Semantic compiler README](../../quorune/compiler/README.md)

## Inspect the pinned source

Work from a bootstrapped development checkout with the
[local card database](../../data/README.md). Use the exact card name from the
configured snapshot. Match the compiler's capability profile to
your target. For browser Commander play, use `commander_review`.

```powershell
.\.venv\Scripts\python.exe simctl.py oracle explain "Unsummon" --db data/scryfall-current.sqlite3 --profile commander_review
.\.venv\Scripts\python.exe simctl.py card compile "Unsummon" --db data/scryfall-current.sqlite3 --profile commander_review
.\.venv\Scripts\python.exe simctl.py card audit "Unsummon" --db data/scryfall-current.sqlite3 --profile commander_review
```

Substitute the card you are working on. Read the outputs in this order.

1. **Explain** identifies each face, its typed Oracle IR nodes, and their
   source lines. A material residual identifies an unsupported clause. Use
   `oracle parse` with the same options for the full source spans.
2. **Compile** builds the CardProgram V2 artifact. Its face-specific ability
   IDs link executable descriptors to their source. The artifact records
   hashes for Oracle text and rulings and names the required capabilities.
3. **Audit** reports blockers in the artifact's trust closure. Unsummon has one
   front-face spell ability and no residuals. Its audit reports
   `strict_capability_ready` for `commander_review` with matching source pins.
   The deck check evaluates match-specific closure separately.

## Implement the smallest reusable rule

1. Read the exact material residual and find the rule family that owns it.
   Check a similar working card and its focused tests. For a spell like
   Unsummon, follow target selection, revalidation, and the existing
   [return-to-hand template](../../quorune/compiler/return_to_hand_templates.py).
   Its [focused rules tests](../../tests/test_return_to_hand_rules.py)
   show how to set up targets and verify the zone change.
2. Extend the exact compiler template when the runtime already owns the
   behavior. Keep the source span and reject nearby clauses with different
   targeting, timing, payments, or optional choices.
3. When runtime support is missing, use the
   [semantic node extension guide](semantic-node.md). Declare typed inputs and
   effects, reuse the native rule owners, and add capability evidence for each
   dependency. A narrow [reviewed card override](card-override.md) can bridge a
   genuinely card-specific gap using the same CardProgram format.

## Verify whole-card coverage

- Add a focused card fixture and compiler tests for the exact clause and a
  related unsupported form. Verify all material ability slots on every face.
- Exercise the actual native entry point and a rejected action. Cover costs,
  targets, replacement effects, and triggers that the change affects. Check
  principal visibility when the effect touches hidden information.
- Save and replay a real match command through the affected path. Check that
  discarded or failed commands roll back game state.
- Re-run the card audit on the intended rules and data pins. Check the
  [trust closure](../architecture/trust-closure.md), then use **Check deck**
  in the [browser deck editor](../product/browser.md#build-and-save-decks) with
  a legal list containing the card. Review the exact card row and verify that
  a trusted table using the same profile accepts the submitted deck.
- Run the focused checks and canonical generated-artifact workflow described
  in [Contributing](../../CONTRIBUTING.md) and the
  [agent workflow](../development/agent-workflow.md#verify-and-finalize).

A complete compile accounts for every material Oracle clause. The deck report
marks a card `fully_playable` when its supported behavior has no unresolved
parts. A `partial` result has provisional coverage or remaining gaps. An
`unresolved` result lacks a supported interpretation for play. Inspect the
affected abilities, source diagnostics, and runtime binding in the card row.

Strict admission also checks current source and rules fingerprints, supported
nodes, handler bindings, capability evidence, and their dependencies across
the match. Commander legality and special setup roles have separate checks.
