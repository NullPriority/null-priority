# Phase 6–7 Scaling Architecture Note (P3.12)

> Baseline: `rust-engine-conversion` @ `e388a3e18` (`fix(rust): harden numeric limits, mana bucket width, and scaling guards`).
> Scope: design note only — documents verified current limits, target designs, invariants, migration phases, and acceptance tests for four long-horizon scaling tracks.

## 1. Token Cohorting and Multiplicity

### Current state (verified at `e388a3e18`)
- `CardStore` ([card_store.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-state-data/src/state/card_store.rs#L8)) stores every permanent as an individual entry: `pub struct CardStore(pub Arc<BTreeMap<ObjectId, Arc<Card>>>)`.
- `ObjectId` ([identity.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/game-types/src/identity.rs#L26)) is `u64`, paired with `incarnation: u32` in `ObjectRef` ([identity.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/game-types/src/identity.rs#L33-L36)).
- Token creation loops allocate one `Card` and one `ObjectRef` per token:
  - `create_for_controllers` ([tokens.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/tokens.rs#L523)): `for _ in 0..count { created.push(host.create_token(...)); }`
  - `create_token_cohort` ([tokens.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/tokens.rs#L552)): materializes each `group.count` via repeated `host.create_token(...)` calls.
  - `create_one_definition_batch` ([tokens.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/tokens.rs#L569)): same per-token loop.
  - `copy_transform.rs` ([copy_transform.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/copy_transform.rs#L21)) calls `create_token_copy_extended`, allocating one `Card` per copy.
- Consequence: exponential token boards (e.g., doubling effects, Treasure/Scute Swarm chains) grow `CardStore`, layer evaluation, state hashing, and snapshot serialization as `O(total_tokens)` instead of `O(distinct_token_states)`.

### Target design: `TokenCohort` representation with lazy split
Introduce a cohort-backed entry (alongside individual `Card` entries) keyed by a structural equivalence class:
- **Cohort key**: `(controller, owner, zone, token_definition_or_copy_spec, tapped, phased_out, face_down, counters, attachments, timestamps_bucket, sickness, combat_role, cleanup_tag, base_pt)`.
- **Multiplicity**: `count: u64` (checked arithmetic; never wraps).
- **Exact identity preservation**: assign each cohort a contiguous `ObjectId` range `[base_id, base_id + count)` (or virtual cohort-local index mapped lazily on materialization). No external caller can tell a cohort apart from `count` identical `Card` entries when inspecting rules state.
- **Lazy split rule**: whenever an effect, trigger, damage assignment, attachment, counter mutation, or tap/sacrifice targets `k < count` members of a cohort, split out a new cohort (or single `Card`) of size `k` and decrement the source cohort to `count - k` in `O(1)` map operations.
- **Bulk operations**: state-based actions, anthem/layer evaluation, board-wide damage/destroy, and token-sacrifice loops operate on `(prototype, count)` rather than iterating `count` times.
- **Boundary adapter**: Game Record v3 and legacy snapshot codecs continue emitting/accepting individual object rows until a v4 cohort-aware encoding is explicitly versioned.

---

## 2. Mana-Source Deduplication

### Current state (verified at `e388a3e18`)
- `e388a3e18` widened `VisitKey.counts` ([mana_solver.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/mana/src/mana_solver.rs#L828-L837)) from `Vec<u16>` to `Vec<u32>`, fixing bucket-count truncation past `65_535`.
- However, two structural bottlenecks remain:
  1. `CollapsedBucket` ([mana_solver.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/mana/src/mana_solver.rs#L571-L586)) and `SolverSource` ([mana_solver.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/mana/src/mana_solver.rs#L113-L122)) still use `u16` for source IDs (`id: u16`, `source_ids: Vec<u16>`), capping distinct uncollapsed source IDs at `65_535`.
  2. `build_buckets` ([mana_solver.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/mana/src/mana_solver.rs#L598-L600)) disables collapsing whenever `source.treasure` is true:
     ```rust
     let can_collapse =
         !source.consumed_matters && !source.snow && !source.treasure && !has_mode_snow;
     ```
     Every identical Treasure token therefore becomes its own singleton `CollapsedBucket`, expanding `VisitKey.counts` length linearly with Treasure count and inflating DFS branching.
- Upstream source construction from `State` still enumerates one `SolverSource` per permanent before `build_buckets` runs.

### Target design: multiplicity-aware upstream source builder + safe Treasure collapsing
1. **Allow identical Treasure collapsing when safe**: collapse Treasure (and snow) sources that share identical `(class_id, modes, snow, treasure, consumed_matters)` into one `CollapsedBucket` while retaining the `treasure`/`snow` flags on the bucket itself so Treasure-sacrifice/spend counting and snow-mana tracking remain exact.
2. **Replace `source_ids: Vec<u16>` with `SourceSpan` / `u32` IDs**: support either explicit `Vec<u32>` (when IDs are sparse) or a compact `(cohort_id, start_offset, count: u32)` representation for cohort-backed tokens so memory is `O(buckets)` rather than `O(total_sources)`.
3. **Upstream deduplication**: build `SolverBucketInput { class_id, modes, flags, count: u32, representatives }` directly from `TokenCohort` entries in `State` without materializing one `SolverSource` per Treasure token.
4. **Canonical tie-breaking**: keep deterministic ordering by `(ref_rank, id)` and allocate the lowest canonical IDs (or cohort prefix) when emitting concrete payment taps/sacrifices.

---

## 3. Incremental Choices (Replacing Subset / Combination Enumeration Caps)

### Current state (verified at `e388a3e18`)
Three choice paths currently rely on eager domain materialization or hard caps:
1. **`choose_mana`** ([choose_mana.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-zones/src/choose_mana.rs#L24), [#L379-L413](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-zones/src/choose_mana.rs#L379-L413)):
   - `MAX_COMBINATION_OPTIONS: usize = 2048`.
   - `enumerate_bundles` / `collect_combinations` eagerly enumerates all stars-and-bars compositions of `amount` across allowed colors and fails with `invalid_state("chosen mana combination domain exceeds maximum offer size")` once `out.len() >= 2048`.
   - Single-color mode is already `O(5)`, but combination mode grows as $\binom{\text{amount} + k - 1}{k - 1}$ (exceeds `2048` around `amount = 14` with 5 colors).
2. **`choose_untap_lands`** ([choose_untap_lands.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/choose_untap_lands.rs#L21-L22), [#L36-L70](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-effects-permanents/src/choose_untap_lands.rs#L36-L70)):
   - `MAX_CHOOSE_UNTAP_LANDS: u32 = 10` (also enforced in lowering at [tap.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/lower-inst-modifiers/src/permanent_state/tap.rs#L343)).
   - Offers all eligible lands in a single `ChoiceSlot` with `min = 0|1`, `max = min(maximum, candidates.len())`, decoded against a `BTreeSet<ObjectRef>`.
3. **`target_matching`** ([target_matching.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rule-kernel/src/target_matching.rs#L6-L7), [#L290](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rule-kernel/src/target_matching.rs#L290)):
   - Hard bounds `MAX_SLOTS: usize = 512` and `MAX_OFFERS: usize = 32_768`.
   - `accumulate_offer_bounds` returns `None` when total required slots or offered candidates exceed these bounds.

### Target design: incremental selection protocol
Instead of materializing all combinations or full candidate lists in one `ChoiceSlot`:
- **For `choose_mana` (combination mode)**: represent a pending allocation as `{ remaining: u32, allowed: [bool; 5], allocated: [u32; 5] }`. On each step, offer only `{ W, U, B, R, G }` (plus optional bulk step counts or `done` when `remaining == 0`), decrementing `remaining` until `0`. Each step has at most `O(5)` options regardless of `amount`. Keep the existing single-shot `enumerate_bundles` fast path only when total combination count is statically proven `<= MAX_COMBINATION_OPTIONS` for backward wire compatibility.
- **For `choose_untap_lands` (and similar multi-pick effects)**: support cursor/stepwise picking with `{ selected: BTreeSet<ObjectRef>, remaining: u32, done_allowed: bool }`, or cohort-aware `(cohort_id, quantity)` picks when multiple identical land tokens are eligible. Each step removes the chosen item (or decrements cohort count) and commits atomically via `commit_ordinary_taps` only once selection terminates.
- **For `target_matching`**: retain exact bipartite feasibility checking over distinct object classes, but group identical cohort members with capacity `count` (flow network capacity edges) instead of expanding `count` individual offer rows. Keep `MAX_SLOTS` / `MAX_OFFERS` as explicit defensive limits returning a structured error rather than silent truncation.

---

## 4. JS `2^53 - 1` Safe-Integer Wire-Precision Policy

### Current state (verified at `e388a3e18`)
JavaScript `Number` loses integer precision above `Number.MAX_SAFE_INTEGER` (`9007199254740991`, i.e., `(1 << 53) - 1`).
- [motion.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/motion.rs#L18) defines `const MAX_BROWSER_ID: u64 = (1 << 53) - 1;` and checks:
  - `self.event.0 <= MAX_BROWSER_ID` in `VisibleBoundary::follows` ([motion.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/motion.rs#L133))
  - `*turn <= MAX_BROWSER_ID` in combat damage cue projection ([motion.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/motion.rs#L277))
- [events.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/events.rs#L66-L69) defines `const MAX_WIRE_INTEGER: u64 = (1 << 53) - 1;` and returns `None` from `public_event_time` when `time.revision > MAX_WIRE_INTEGER || time.turn_sequence > MAX_WIRE_INTEGER`.
- However, `EventPage.next_after`, `EventPage.next_before`, `Activity.id` ([events.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/events.rs#L24-L32)), and `VisibleBoundary.revision` ([motion.rs](file:///F:/NullPriority-development/worktrees/rust-engine-conversion/rust/rules-view/src/motion.rs#L43)) are serialized as bare `u64` JSON numbers without a shared checked wire contract or decimal-string fallback.

### Target wire contract across Rust ↔ Python ↔ Browser JS
1. **Tier A — Bounded ordinals/IDs (`<= 2^53 - 1`)**:
   - `revision`, `turn_sequence`, `EventId`, `DecisionId`, `StackId`, `ObjectId`, and pagination cursors (`next_after`, `next_before`) MUST be validated at the Rust view boundary against a single shared constant `MAX_SAFE_WIRE_INT: u64 = (1 << 53) - 1`.
   - Values within `[0, 2^53 - 1]` continue serializing as JSON integers for backward compatibility.
   - Any value exceeding `2^53 - 1` MUST fail loudly (or omit optional metadata as `public_event_time` does today) — never emit an imprecise JSON number to Browser JS.
2. **Tier B — Unbounded gameplay quantities (`i64` / `u64` / `u128`)**:
   - Counters, life totals, token cohort `count`, damage amounts, mana pool totals, and scalar query outputs that can exceed `2^53 - 1` MUST be encoded as decimal strings (e.g., `"9007199254740993"`) once a wire schema opts into big-int fields, and parsed as `BigInt` in JS and `int` in Python.
   - Legacy v1/v2 fields remain JSON integers strictly guarded by `<= MAX_SAFE_WIRE_INT` (and `>= -MAX_SAFE_WIRE_INT` for signed values).
3. **Python bridge contract**:
   - Python accepts `int` directly without precision loss; when serializing to Browser JS JSON, Python must enforce the same `±(2^53 - 1)` check or pass through Rust's already-validated JSON unchanged.
4. **Centralized guard**:
   - Extract `MAX_BROWSER_ID` and `MAX_WIRE_INTEGER` into one shared constant in `rules-view` (or `game-types`) so `motion.rs`, `events.rs`, and future DTOs cannot drift.

---

## 5. Invariants

Every phase must preserve:
- **Exactness**: cohorting, Treasure bucket collapsing, and incremental choice flows produce rules outcomes bit-for-bit equivalent to fully materialized execution for all inputs within bounds.
- **Determinism**: identical seed + action stream yields identical canonical `ObjectId` assignments, APNAP/layer order, solver tie-breaks, and serialized hashes across runs.
- **Rollback**: `State` cloning and undo snapshots remain `O(touched_cohorts)` via `Arc` copy-on-write; cohort splits and merges do not mutate shared prior snapshots.
- **Game Record v3 compatibility**: existing v3 replay/wire payloads decode and replay identically; cohort/big-int wire extensions require explicit version bumps or optional additive fields.
- **Privacy**: cohort keys and motion/event DTOs never merge objects with different visibility domains or leak hidden-zone identities, `ObjectRef`s, or private event details across viewers.

---

## 6. Phased Migration Plan

| Phase | Deliverable | Exit Criteria |
| --- | --- | --- |
| **Phase 6a** | Extract shared `MAX_SAFE_WIRE_INT` constant and audit all `u64`/`i64` fields in `rules-view` (`events.rs`, `motion.rs`). | No unguarded `u64`/`i64` > `2^53 - 1` can be emitted as a JS JSON number. |
| **Phase 6b** | Enable safe Treasure collapsing in `build_buckets` and widen `SolverSource.id` / `CollapsedBucket.source_ids` to `u32` (or `SourceSpan`). | 100k Treasure board solves in `O(1)` buckets without `BudgetExceeded` or `u16` overflow. |
| **Phase 6c** | Add incremental selection protocol for `choose_mana` (combination mode) behind existing wire compatibility for small domains. | `choose_mana` handles `amount > 14` (5 colors) without hitting `MAX_COMBINATION_OPTIONS = 2048`. |
| **Phase 7a** | Introduce `TokenCohort` storage in `CardStore` with lazy split and cohort-aware token creation in `tokens.rs`. | Doubling token boards allocate `O(distinct_states)` entries; rollback snapshots share unchanged cohorts. |
| **Phase 7b** | Flow-capacity cohort grouping in `target_matching` and stepwise picking for `choose_untap_lands`. | Multi-target and untap choices scale past `MAX_OFFERS` / `MAX_CHOOSE_UNTAP_LANDS` without combinatorial blowup. |

---

## 7. Acceptance Tests

1. **Token cohort equivalence & rollback**: create 10,000 identical tokens, snapshot `State`, tap/damage/add counter to 1 token, verify cohort splits cleanly to `(9_999, 1)`, prior snapshot remains `(10_000)`, and rules queries match uncohorted baseline.
2. **Mana Treasure deduplication**: solve complex mana payment with `70_000` identical Treasure tokens and mixed colored/generic/snow costs; verify exact solvability, deterministic source selection, zero `u16` truncation, and bounded `VisitKey.counts` length.
3. **Incremental `choose_mana`**: resolve combination mana choice with `amount = 20`, all 5 colors allowed (`\binom{24}{4} = 10_626 > 2048`); verify valid completion, exact pool total, and rejection of invalid/over-allocated bundles.
4. **Incremental `choose_untap_lands` & `target_matching`**: verify exact feasibility and atomic commit on boards exceeding `MAX_CHOOSE_UNTAP_LANDS` (in stepwise mode) and cohort-backed candidate sets exceeding `MAX_OFFERS` distinct individuals.
5. **Safe-integer wire boundary**: inject `revision`, `turn_sequence`, `EventId`, and cursor values at `2^53 - 1` (accepted as JSON integer) and `2^53` (rejected or omitted/string-encoded per tier policy) across Rust `rules-view` and Python↔JS bridge tests.
