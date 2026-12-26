---
title: "Audit duplication and behavior ownership"
status: "current"
authoritative_source: "scripts/code_health_audit.py, tools/code-health/audit.json, and platform/architecture-policy.json"
verified: "2026-12-25"
audience: "maintainers and coding agents"
maintenance: "hand-maintained"
---

# Audit duplication and behavior ownership

Use this guide to establish a source baseline and choose a bounded refactor.
The goal is fewer competing behavior owners and safer changes. A large source
count or similar syntax alone does not establish unnecessary code.

For a bounded migration of related card implementations, use the
[card family consolidation skill](../../.agents/skills/null-priority-card-family-consolidation/SKILL.md).
Its hub routes mapping, implementation, native-boundary decisions and verification
planning to focused references. It reuses this guide's analysis infrastructure,
the existing candidate template and the campaign's acceptance authority. Keep
changing refactor catalogues and receipts in the external evidence directory.

## Inspect existing evidence

Start with [reusable rules pieces](../architecture/reusable-rules-pieces.md),
[dependency rules](../architecture/dependency-rules.md), the
[architecture policy](../../platform/architecture-policy.json), and
[test-impact policy](../../platform/change-impact-policy.json). Inspect
`spannercg.json` and any available graph's source revision before querying callers.
Follow [graph freshness](../../AGENTS.md#graph-freshness) and the
[SpannerCG reference](../../.agents/skills/null-priority-card-family-consolidation/references/spannercg.md)
so selected source, checkout/candidate SHA, indexed full SHA, verification time,
index-build time, and local deltas versus `HEAD` remain distinct.
A configuration file does not establish that a graph is running or current.
The bootstrap's temporary import graph supplies review candidates; existing
architecture owners and guards remain authoritative.

Use the worktree's CPython 3.12 environment. The bootstrap uses only the standard
library and Git, does not import application modules, install tools, rewrite
source or update existing reports. It needs Linux or WSL for no-follow file
descriptor operations. Native Windows users run it inside the project's WSL
checkout and environment. Keep the source stable during a scan.

## Prepare a queryable owner map

For campaign preparation or repeated owner analysis, reuse or build a disposable
external projection of existing piece IDs and implementation
owners for the queued mechanic families. Reuse the reusable-piece matrix, card
relations, interaction evidence, architecture policy and impact planner. Do not
make a second capability or ownership registry or hand-catalog every method in
the repository. Deterministic source inventories and compiler indexes supply
coordinates; semantic review concentrates on the relevant owner groups.

Each inspected owner records its path/symbol and content identity, source commit
and local delta, indexed revision/query evidence (or explicit unknowns), known
callers and registration
entry points, material contract differences, existing witness IDs, matched impact
rules and their policy fingerprint. Keep unknown dynamic/FFI edges explicit.
The projection may answer owner, consumer, reuse-candidate and test-impact lookups;
its rows do not grant support, trust or acceptance. Invalidate affected rows when
source, graph, policy or dependencies change.

Produce short worker packets from that projection, with the existing interface,
examples, exclusions, shared prerequisite and write ownership. Store full scans
and filled candidate records outside Git. Rank a bounded consolidation shortlist
by relevance to the queued work, repeated repair/conflict cost and independent
owner reuse. Report measured source categories and honest scope/caps; candidate
lines and predicted savings are not verified removable lines. Preserve the first
wave's working interfaces while evaluating broader changes separately.

## Compare ownership between passes

Keep a small external scorecard tied to the source commit, local patch digest,
classification policy and evidence receipts. Reuse the generated module
classifications and architecture audit for their declared scopes. A module's
subsystem label identifies its policy owner; it does not prove that the behavior
has only one implementation or that a worker can safely edit every module with
that label. Do not infer contributor ownership from module labels.

| Question | Measurement and interpretation |
| --- | --- |
| Where is the source concentrated? | Report file counts and physical/nonblank lines by language and authored, test, tooling, generated and vendor role. Keep the architecture audit's logical-line totals separate. Use the same classifications for comparisons. |
| Where does one correction require several edits? | Count reviewed implementations of one contract and their migrated consumers. Record the surviving owner, intentional variants and actual net production/test diff separately. |
| Which shared owners are expensive to change? | Inspect module/function size, resolved caller/import fan-out and responsibilities together. A heavily reused immutable value helper differs from a dispatcher with hundreds of dependencies. |
| How much repetition is evidenced? | Separate detector groups from executable bodies and protocol/overload declarations. Merge overlapping intervals within and across detectors. The union measures candidate source, not removable source. |
| Where is mutation concentrated? | Use the architecture owner's classified write locations, including compatibility adapters and grandfathered debt. Zero unowned findings applies to that detector's vocabulary, not every possible mutation. |
| Is the workflow cheaper after a pass? | Record one exact CI run's job envelope, failed stage and repeated work. Multiple runs are needed for latency trends; summed overlapping job durations are not elapsed time or CPU use. |

Use source-backed relationships for dependency measurements. For an exported
graph, check its indexed commit and file hashes before using coordinates, retain
edge provenance, and compare imported aliases with the source. A conservative
static import component can include type-only and function-local imports; it is
not proof of a runtime import failure. A missing indexed edge is not dead-code
evidence. Exclude unprovenanced relationships when the exporter cannot establish
their meaning. Report omissions and denominators with every percentage.

Rank a few owner changes by repeated correction cost, contract fit and useful
consumer migration. Keep independent test oracles and narrow host protocols when
their repetition protects a boundary. Assign one writer to the shared contract,
then release disjoint consumer edits after the interface is frozen. Record
unexecuted impact obligations once for the combined candidate. Recompute the
scorecard from the same tools on the integrated source; do not equate fewer lines
with improved behavior, accepted cards or faster delivery.

## Run the source census

Choose a new report directory outside every active source worktree. Its parent
must already exist. The command rejects an existing output directory, an output
inside the audited repository, and output paths containing symlinks.

```bash
python scripts/code_health_audit.py --root . \
  --config tools/code-health/audit.json \
  --output ../null-priority-health-baseline-001
```

The default input is Git-tracked `.py` and `.rs` files in this worktree. Add
`--include-untracked` only when untracked source is part of the intended baseline;
Git-ignored untracked files remain excluded. Default build/cache/environment
directories are skipped and counted. The census reports physical and nonblank
lines, not logical SLOC. It records per-file hashes, read failures, source HEAD,
dirty source paths, settings and before/after source checks. It is not an atomic
snapshot; a clean frozen worktree gives stronger evidence than a live worktree.

Read `summary.md` first, then only the relevant sections of `census.json` and
`python-structure.json`. Do not put complete reports into every agent's context.

| Output | Meaning |
| --- | --- |
| Census categories | Authored production, tests/fixtures/benchmarks, tooling, generated and vendor files, classified at file level. |
| Identical AST body candidates | Same Python body structure and values. Signatures and decorators are outside the comparison; these are not complete-function equivalence claims. |
| Local-rename shape candidates | A conservative subset of renamed local variables/parameters; literals, attributes and external names remain material. Complex scope constructs are skipped for this pass. |
| Function hotspots | Long function spans for triage; not cognitive-complexity scores or a split mandate. |
| Static import cycles | Python components including conditional and function-local imports. Dynamic loading, runtime resolution, Rust macros/features and FFI edges require separate analysis. |

Rust receives a file census only in this bootstrap. Rust code inside
`#[cfg(test)]` within a production file stays in that file's category. The Python
candidate and import analyses cover authored files including tests/tools, with
candidate groups separated by category. They cannot identify equivalent Python
and Rust implementations by themselves.

Exit `0` means the selected bootstrap analysis completed. It does not mean the
code is healthy. Exit `2` means partial, capped, failed or changed-source evidence;
inspect the reasons before using it. Exit `1` means setup or report failure.
Do not convert a skipped pass into zero findings. Source-changing runs are not
actionable and must be repeated against stable source.

## Set scope and resource limits

Use repeatable `--path` arguments to inspect literal repository-relative files or
directories. Selection is the union of eligible source files beneath those
paths, before the file limit; overlapping paths do not duplicate files.

```bash
python scripts/code_health_audit.py --root . \
  --config tools/code-health/audit.json --path quorune/compiler \
  --output ../null-priority-compiler-health-001
```

Use repository-relative POSIX paths. Empty, `.` and `..` components, drive
prefixes, backslashes and ASCII controls are invalid. Glob characters are
literal. Omit `--path` for the full eligible inventory. Every supplied path must
match eligible source. Normal
exclusions, tracked-file rules and `--include-untracked` still apply. Scoped
reports distinguish selected files, eligible files outside scope and global
exclusions. Completeness and structural/import findings apply only to the chosen
scope. Git HEAD, dirty Python/Rust status and the eligible path list are compared
across the repository. Only successfully read files get a hash recheck. Further
edits to an already-dirty out-of-scope file can go undetected.

The [configuration](../../tools/code-health/audit.json) supplies conservative
ceilings for files, bytes, AST nodes, functions, edges and displayed candidates.
It is a discovery setting, not a new CI pass/fail threshold. Large scans can
finish with partial results because a cap or parse failure was reached. Inspect
the reported gap, then use a reviewed temporary configuration or raise one bound
within the script's documented hard ceilings. Do not raise every limit blindly.
Temporary exclusions narrow the measured scope and must stay in the report.

Classification priority is generated, vendor, tests, tools, then authored
production. Lists extend the script defaults; `module_roots` replaces the default
module roots. Patterns are case-sensitive Python `fnmatch` patterns on relative
POSIX paths, not gitignore patterns. Unknown keys and excessive limits fail.

The generated list intentionally starts empty. Inspect
[generated-artifacts policy](../../platform/generated-artifacts.json) and the
owning generator before adding exact source paths or specific patterns. A header
such as "do not edit" is reported as a hint, not proof. Never classify handwritten
generator code as generated merely because its filename starts with `generated_`.
Analyze test and vendor repetition separately; preserve independent assertions.

## Expand the shortlist with established tools

Load the [tool reference](../../.agents/skills/null-priority-card-throughput/references/code-health-tools.md)
only when operating those tools. The default progression is jscpd token clones,
separate normalized/near-miss passes, ast-grep searches for a reviewed pattern,
and the existing graph plus architecture guards for callers and boundaries.
Check installed versions and help before optional flags. If a required tool is
missing, use a pinned isolated development-tool installation under the normal
repository workflow; do not add it to gameplay dependencies. Record unavailable
passes when the environment cannot support them.

The [jscpd starting config](../../tools/code-health/jscpd.json) disables semantic
scanning and name/literal normalization, leaves the repository's CI thresholds
unchanged, and uses console output by default. Pass it explicitly to avoid
inheriting unrelated settings. With a verified compatible installed version:

```bash
jscpd --config tools/code-health/jscpd.json --debug
jscpd --config tools/code-health/jscpd.json rust/rules-runtime/src
```

Choose the actual Python owner from the inventory for a corresponding scan.
For persisted JSON add `--reporters json --output EXTERNAL_NEW_REPORT_DIRECTORY`.
That directory and any source snippets in the detector report stay outside Git.
Unlike the bootstrap, jscpd can inspect nonignored untracked files, so run it on
the same frozen source and record its file inventory before comparing counts.
Normalized and AST-similarity passes use explicit separate commands/reports from
the tool reference. Preserve literal and parameter differences in their reviews.

Import Linter and cargo-modules can fill identified Python/Rust dependency gaps.
LibCST or rust-analyzer can assist an already scoped migration. Semantic embedding
scans remain optional experiments because similar-purpose functions can still
have incompatible contracts. Do not automatically fetch a model, send repository
code to an API or provision a graph backend as part of the bootstrap.

## Turn a candidate into a verified change

Keep a small ranked shortlist using the
[candidate template](../../tools/code-health/candidate-template.json), copied to
the external campaign evidence directory. It is a review record, not an enforced
schema or an alternative ownership registry. `null` means unknown. Do not fill
unknowns with zero or fabricated estimates. Each member needs a relative path,
symbol, source hash and line range. Count overlapping candidate intervals once
per file; this union is not estimated removable source.

Prefer candidates with repeated maintenance, unclear mutation ownership,
conflicting behavior paths, cycles across a reviewed boundary, or direct benefit
to the current mechanic wave. Rank by mechanic-owner impact (repeated
maintenance cost, competing owners, consumer fan-out, and active wave
relevance). Historical `P1`/`P2`/`P3` labels are strictly work-queue metadata,
not implementation categories or module boundaries. Review the actual behavior
and callers before proposing an abstraction.
Choose the correct existing owner, record meaningful differences, and preserve
independent Python/Rust oracles, validators and compatibility surfaces. A
separately authorized consolidation session follows the current user's scope;
it does not implicitly start the campaign or inherit its numeric targets.

Start with one behavior family. Add meaningful characterization and boundary
tests where behavior risk requires them, establish the shared primitive, migrate
its callers, and run the checks selected by the existing impact policy. Compare
both paths with independently expected outcomes; agreement alone can preserve a
shared bug. Include legal-action behavior, event ordering, deterministic replay,
rollback, privacy and Python/Rust conversion/error boundaries as applicable.

Follow the [agent workflow](agent-workflow.md) and
[CI pipeline](ci-pipeline.md) for exact-source evidence. Inspect
`scripts/quick_gate.py --dry-run`, run the affected focused checks, and satisfy
the required documentation/generated checks in the normal local or CI route.
When changing Rust or Python owners, check `oversized_functions` via
`scripts/validate_architecture.py --source-check`.
Do not turn this exploratory audit into a full-corpus check for every packet.
The throughput skill's independent review and testing controller own acceptance
and worktree cleanup. Track ownership improvement and regressions alongside
authored-production size; measure accepted-card throughput separately.

## Completed consolidation baselines

- **Single neutral face-handler route:** The 12 former card-specific finalizer
  calls (`Balor` through `Unbound Flourishing`, including split DFC
  `Thousand Moons Smithy // Barracks of the Thousand`) moved out of
  `card_face_finalization.py` into `quorune/compiler/p2_face_registry.py`
  (`9 → 22` builtins, `1,639` total handlers, `0` collisions). A separate
  `_MODULE_DECORATOR_HANDLERS` registry preserves the `face_index` fast path
  across resets, and `enforce_supported_effect_ops` runs strictly after
  `dispatch_face_handlers`. Neutral aliases (`FaceHandler`,
  `register_face_handler`, `discover_face_handlers`, `dispatch_face_handlers`,
  `load_face_spec_handlers`) back all 9 `p2_wire_*.py` modules.
- **Numbered helper retirements:** `15/15` numbered helper buckets retired
  (`0/3` `semantic_choice_helpers_*` and `0/15` `semantic_runtime_helpers_*`
  remaining, down from `9,967` physical lines). Responsibilities now live in
  cohesive mechanic owners (`state_access.py`, `card_lookup.py`,
  `state_mutators.py`, `teamwork_cost.py`, `card_type_queries.py`,
  `zone_target_queries.py`, `effective_stats.py`, `event_logging.py`,
  `effect_source_binding.py`, `stack_item_queries.py`, and
  `card_movement.py`). Shared test-support `.lookup()` helpers remain pure in
  `fixture_db_support.py`, `runtime_assertion_support.py`, and
  `session_fixture_support.py`.
- **Rule binder, placement, and module splits:** `p2_bind_common.py` retired
  into `op_guarded_effect_binder.py`, which now also provides declarative
  per-op and dispatch binder factories (`make_declarative_op_effect_binder`,
  `make_op_dispatch_binder`). `stack_effect_binding.py` replaced its
  2,029-line lazy-import chain with a progressive lazy op-indexed dispatcher
  (`2,749 → 1,254` lines; `_bind_original_occurrence_result` `2,029 → 16`
  lines; warm miss `31.5×` faster). `quorune/rules/p2_common.py` gained
  `token_characteristics`, `token_spec`, `require_schema_version`, and
  `require_closed_mapping` (with `value_codec.py` reused across codec-shaped
  `rules/p2_*.py` records). `place_card_instance` and `place_state_card`
  retired; `test_neutral_face_handler_registry` registered.
  `objects_stack_and_tokens.py` split (`1,736 → 852` lines +
  `temporary_characteristic_effects.py`); monolith facades split across
  `report.py` (`1,740 → 207` lines), `preflight.py` (`1,312 → 594` lines),
  `cli.py` (`1,489 → 837` lines), `carddb.py` (`2,183 → 1,023` lines),
  `runtime.py` (`1,706 → 1,411` lines), `projection.py`
  (`1,902 → 1,180` lines), `session.py` (`2,230 → 1,561` lines / `1,436`
  logical), `work_selection.py` (`1,553 → 707` lines),
  `event_log_projection.py` (`1,278 → 238` lines),
  `reusable_pieces/generation.py` (`1,576 → 743` lines), `codex_cli.py`
  (`1,213 → 880` lines), `characteristic_fragments.py` (`1,426 → 555` lines),
  `fixed_mana_abilities.py` (`1,279 → 494` lines), `public_zone_moves.py`
  (`1,567 → 1,054` lines), and `library_search_model.py`
  (`1,583 → 805` lines). `server/` splits include `app.py` (`create_app`
  `530 → 155` lines + `room_routes.py` + `game_routes.py`),
  `deck_artwork_routes.py` (`1,692 → 1,045` lines), `deck_artwork.py`
  (`1,657 → 1,394` lines), `deck_workspace.py` (`877 → 463` lines),
  `codex_seat_runner.py` (`1,274 → 615` lines), and `store.py`
  (`1,865 → 1,151` lines); `server/request_auth.py` centralizes ID/hash
  validators across 32 `server/*.py` files. `web/src/` adds pure Node-24-safe
  `jsonRecord.ts` and `formatLabel.ts`, splits `api.ts` (`1,229 → 127` line
  barrel) and `ChoiceForm.tsx` (`1,446 → 426` lines + `choiceControls/`).
  `scripts/work_selection_cohort_measurements.py` split from `9,431` lines into
  9 flat modules with call-time facade patch resolution.
  `resolution_condition_shapes.py` (max function `163 → 74` lines) and
  `fixed_effect_clause_shapes.py` (max function `157 → 76` lines) are
  table-driven. `quorune/engine.py:_ability_choice_payable` replaced `O(12!)`
  DFS with exact Kuhn bipartite matching (`6,839 / 6,840` logical lines).
  `scripts/tooling_io.py` is shared by 63 scripts (with unit tests in
  `tests/test_tooling_io.py`).
- **Native loader & verified pilots:** `0` raw `_quorune_rules_native` bypasses
  remain in `quorune/`, `server/`, or `scripts/` (`44/44` ABI checks in
  `native_rules.py`).
  - Pilot #1 (`object_query.rs`, ABI 8): direct-attribute `ObjectQueryPlan`,
    `GO 33/35` (`5.8×–28.9×` vs Python at `N >= 8`, `-32%` to `-99.3%` allocs),
    wired into 10 `count_objects`/`count_matching_objects` consumer sites.
  - Pilot #2 (`affected_permanents.rs`, `AFFECTED_PERMANENTS_ABI=1`): zero-clone
    filter-first reusing `object_query.rs` shared
    `InternedRowCoreFields`/`RowCache`/`accepts_row`/`frozen_map_lookup`
    (`30/30` `N >= 8` faster and lower-alloc, `25/30` strict GO,
    `1.12×–4.67×`, `-17%` to `-58%` allocs).
  - Pilot #3 (`python_power_aggregate.rs`, `PUBLIC_POWER_TOTALS_ABI=3`): 8/9 new
    scenarios faster vs Python and hybrid. Exports `public_characteristic_reduce`
    and `public_seat_counts` remain reserved (`public_characteristic_reduce`
    benchmarked `0.82×–0.95×` on `power_distinct_ctrl` because
    `object_query_result(...)` dominates wall time).
  - Pilot #4 (`public_board_mana.rs`, zero ABI bump): `1.15×–1.55×` faster.
- **Contract note:** `quorune/semantic_choices/response_extraction.py`,
  `response_ref_lists.py`, `quorune/semantic_runtime/state_access.py`, and
  `card_type_queries.py` enforce runtime `isinstance(..., TypingMapping)`
  (`from typing import Mapping as TypingMapping`) where legacy contracts reject
  spoofed classes and `MagicMock(spec=dict)`.
