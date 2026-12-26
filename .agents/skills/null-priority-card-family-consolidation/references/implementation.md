# Consolidate through an existing owner

Use this spoke for the shared-contract writer and consumer migration workers.
Read the actual scoped instructions and canonical code. The
[card implementation guide](../../../../docs/extension/card-implementation.md),
[dependency rules](../../../../docs/architecture/dependency-rules.md) and
[rules assurance model](../../../../docs/rules/assurance-model.md) own the
architecture and independent expected-behavior requirements.

## Define a closed contract

Write the input/output and supported-variant contract before editing. Identify
the common operation, parameters that are real rules values, and relationships
between targets, results, choices, events and lifetimes. Keep full relevant Oracle
clauses and rulings with independent expected outcomes.

Prefer an established typed template, handler, choice frame, intent or mutation
port. Add a new owner only when no cohesive owner exists and the architecture
policy supports it. Keep compiler recognition, capability closure, live legality
and independent oracles as separate authorities even when they share structural
value types.

Avoid card-name dispatch in generic owners, parallel registries, arbitrary
callbacks, runtime Oracle parsing and broad helpers with independent flags.
Do not create new wave-, priority-, or numbered helper buckets
(`semantic_runtime_helpers_NN`, `p2_wire_*`, `p2_b*`, `wNN`). Consolidate broad
switch-heavy functions into established mechanic-named owners. Use the single
neutral face-handler route in `quorune/compiler/p2_face_registry.py`
(`FaceHandler`, `register_face_handler`, `discover_face_handlers`,
`dispatch_face_handlers`, `load_face_spec_handlers`); keep
`enforce_supported_effect_ops` strictly after `dispatch_face_handlers` and keep
`_MODULE_DECORATOR_HANDLERS` separate so the `face_index` fast path survives
resets. A growing set of unrelated switches is evidence to split the proposed
family.

Established retirement patterns:
- Card-specific finalizer calls (`Balor` through `Unbound Flourishing`,
  including split DFC `Thousand Moons Smithy // Barracks of the Thousand`) moved
  out of `card_face_finalization.py` into `p2_face_registry.py` builtins
  (`9 → 22`, `1,639` total handlers, `0` collisions); all 9 `p2_wire_*.py`
  modules use `@register_face_handler(..., source="<stem>")` (`trample_menace`
  retains compat `P2_FACE_HANDLERS` metadata string).
- Numbered helper buckets retire directly into their semantic owners. For
  example, the historical, now-deleted bucket names
  `semantic_choice_helpers_03.py`, `semantic_choice_helpers_02.py`, and
  `semantic_runtime_helpers_12.py` were already migrated into `model.py`,
  `response_extraction.py` + canonical owners, and leaf `context.py`,
  respectively; do not look for those deleted filenames.
- Keep shared test-support `.lookup()` helpers pure (`fixture_db_support.py`,
  `runtime_assertion_support.py`, `session_fixture_support.py`).

## Author the migration

1. Read all proposed members with their bindings and meaningful differences.
   Preserve signatures, defaults, errors, import-time effects and public symbols.
2. Extend the existing owner for the smallest demonstrated relationship. Keep
   deterministic ordering and fail-closed handling of malformed or unsupported
   variants. Use named types or narrow adapters for actual semantic differences.
3. Migrate each consumer explicitly. Preserve source identities, template
   selection precedence, discovery order, handler/operation IDs and serialized
   fields unless the reviewed migration explicitly versions them.
4. Remove the superseded implementation, legacy numbered/wave bucket module, and
   redundant wrapper chain only after accounting for public imports, registries,
   dynamic discovery, monkeypatch targets, and historical records. Keep
   necessary compatibility readers; do not describe retained old behavior as
   removed.
5. Update hand-maintained imports, ownership declarations, packaging and impact
   mappings. Identify registered generated outputs for the hub; do not fabricate
   them or edit their fingerprints.
6. Review the complete resulting diff, including every migrated member and new
   file. A mechanical codemod must be bounded by an observed pattern and preserve
   original bindings/literals. Keep exploratory scripts outside the patch.

Read size thresholds from `platform/architecture-policy.json`. Leave cohesive
owners below the applicable limits and avoid growth in ratcheted debt. Moving a
large function or changing formatting without removing repeated implementation
is not substantive reduction.

## Treat temporal and private behavior as explicit contracts

A sequence of effects does not itself bind a later reference to an earlier
object. Preserve logical incarnations, capture time, announced targets, live
revalidation and action order. Keep delayed triggers on the normal occurrence,
stacking and resolution path. A cleanup callback is not automatically equivalent
to a triggered ability.

For private choices retain controller/principal scope, hidden projections,
cardinality, permitted response values, suspended program position, cancellation
and rollback. Share existing selection and movement owners before inventing a new
choice protocol.

Changing a mutation owner may change event order or replacement participation.
Follow the repository ADR path when ownership or cross-layer dependencies change.
An operation alias does not by itself preserve an old replay. Make execution or
record version changes explicit and preserve old readers and historical fixtures.

## Preserve the assurance surface

Keep ordinary named tests and independent expected values. Consolidate setup,
resource cleanup or driver mechanics only when fixture contents and dependency
discovery remain explicit. Retain distinct negative and interaction scenarios.
Do not generate expected results from the implementation under test or make an
independent Python/Rust oracle call it.

Author focused characterization and boundary witnesses when the change needs
them. During a source-only session leave all such witnesses unexecuted. In normal
execution send the union to the hub instead of running overlapping suites in each
worker.

Return changed paths/symbols, migrated consumers, remaining exceptions, actual
additions/deletions, public and historical contracts retained, focused selectors,
generated obligations and unresolved risks. Use `authored_unverified` until the
existing acceptance process establishes more.
