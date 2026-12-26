# Decide the Rust boundary

Use this spoke before changing language or adding a native surface. Read the
[native rules contract](../../../../rust/rules-runtime/README.md), the actual
`quorune/native_rules.py` loader, relevant ABIs and canonical mutation owners.
The existing native extension is required; do not invent an optional missing-native
fallback as a migration strategy.

## Separate consolidation from placement

First identify the reusable behavior and its owner. Then decide where it belongs.
Sharing one closed contract can reduce source in either language. Moving several
independent card implementations into Rust preserves their duplication and adds
conversion, build and compatibility cost.

Prefer an existing Rust kernel when consumers already operate on detached typed
facts and need the same deterministic calculation. Predicate evaluation, target
assignment, bounded matching, mana planning and stable value transformations are
reasonable candidates to inspect. A common function name alone is insufficient.

Keep stateful choice orchestration, principal visibility, authoritative mutation,
event emission and persistence with their current owners unless a separately
reviewed architecture migration moves that responsibility. A whole-card Rust
executor is not the default unit of reuse.

## Require a concrete boundary contract

Record these inputs in the existing candidate ledger:

- Current Python and Rust owners, all callers, FFI exports and feature gates.
- Detached input/output types, integer bounds, ordering and error semantics.
- Object incarnation, source/controller capture and cache invalidation rules.
- Where validation, authoritative mutation, randomness and logging occur.
- Conversion frequency, allocation/copying, interpreter attachment and callbacks.
- Current profile evidence, build/ABI identities and missing measurements.
- Independent expected outcomes, parity obligations and historical compatibility.
- Total additions and deletions in both languages, bridges, specs and tests.

A kernel should process a useful unit of work per boundary crossing. Inspect
whether the existing bridge repeatedly calls Python or walks dynamic Python
objects; native source alone does not establish native execution benefits.
Check signed/unsigned conversions, overflow, booleans versus integers, Unicode,
mapping order, exception identity and platform differences.

For a performance-motivated port, require representative profiling before choosing
the hot path and the repository's native parity gates before acceptance. When
profiling or verification is prohibited, keep the proposal unmeasured and defer
the port, unless the change is an independently justified source consolidation
within an already established native boundary.

## Run a measured pilot first

Before expanding a native migration across multiple families, run one bounded
pilot on a single detached pure kernel with 2+ real callers:

1. **Detached typed inputs:** Confirm inputs and outputs are detached typed
   values with no Python callbacks, principal-visibility logic, or authoritative
   mutation crossing the boundary.
2. **Crossing overhead and baseline:** Record boundary-crossing count,
   representative timing and allocation baselines, and the net line diff across
   Python, Rust, bridges, specs, and tests before and after the pilot.
3. **Independent parity:** Verify the pilot against an independent oracle (not
   the implementation under test) covering edge bounds, error semantics, and
   ordering.
4. **Go/no-go abort criteria:** Abort and roll back to the existing Python or
   Rust owner if crossing overhead negates the measured gain, net maintenance
   cost grows without a clear reuse benefit, or any parity/ABI check regresses.

Verified pilot reference baselines:
- **Pilot #1 (`object_query.rs`, ABI 8):** Direct-attribute `ObjectQueryPlan`
  achieved `GO 33/35` (`5.8×–28.9×` vs Python at `N >= 8`, `-32%` to `-99.3%`
  allocs) and is wired into 10 `count_objects`/`count_matching_objects` consumer
  sites.
- **Pilot #2 (`affected_permanents.rs`, `AFFECTED_PERMANENTS_ABI=1`):**
  Zero-clone filter-first reusing `object_query.rs` shared
  `InternedRowCoreFields`/`RowCache`/`accepts_row`/`frozen_map_lookup`
  achieved `30/30` `N >= 8` faster and lower-alloc (`25/30` strict GO,
  `1.12×–4.67×`, `-17%` to `-58%` allocs). Its initial eager-clone draft was
  rejected as NO-GO at `0.33×–0.95×`—filter before cloning or allocating across
  the FFI boundary.

Implementation safety checks:
- **Direct `getattr` safety:** Avoid dynamic/unbounded attribute walking; bind
  only the required interned attributes through safe PyO3 accessors and fail
  closed on unexpected shapes. Before deleting any `quorune/` import or
  constant, grep Rust sources for `getattr` string references to it.
- **MSRV (`rust-version = "1.90"`):** Keep stdlib calls within MSRV 1.90 (for
  example, use `fetch_update` instead of newer `try_update`).
- **Architecture check:** Run `scripts/validate_architecture.py --source-check`
  and verify `oversized_functions` does not regress.

## Preserve the independent authorities

Keep compiler recognition, capability admission and live rules legality distinct.
Keep intentionally independent Python/Rust oracles independent of the implementation
they assess. Remove an old production path only after its compatibility role is
resolved; do not keep two competing production owners under an unexplained fallback.

Prefer narrow typed results over unbounded Python object manipulation or arbitrary
callbacks from generic Rust code. Keep the existing ABI when an internal private
helper suffices. A changed ABI or wire contract needs its version, loader, package,
feature, compatibility and evidence obligations accounted for explicitly.

## Make the decision reviewable

Choose one of four outcomes: reuse the current Rust owner, consolidate in the
current Python owner, author a bounded native prototype with deferred evidence, or
retain an exceptional path with a concrete blocker. Record why the other placements
do not fit the current contract.

Use full accounting. Python removed is not total source removed. Rust added is
not a measured speedup. A smaller common parser may be a sound maintenance change
without any performance claim. A multi-card query kernel may justify native
investment when representative measurements and ownership support it.

The hub owns one native build per frozen verification candidate and routes its
consumers' parity and regression obligations together. An explicit source-only
scope permits source analysis and authoring, not builds, benchmarks or certification.
