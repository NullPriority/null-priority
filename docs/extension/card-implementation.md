---
title: "Implement a card"
status: "current"
authoritative_source: "simctl card commands, Rust lowering and admission owners, and fixture workflow"
verified: "2027-01-01"
audience: "card implementation contributors"
maintenance: "hand-maintained"
---

# Implement a card

[Project README](../../README.md) · [Semantic compiler README](../../quorune/compiler/README.md)

## Check the execution boundary

Read the [gameplay ownership decision](../adr/0184-native-gameplay-authority.md).
Identify the printed source, exported program and runtime owner before
closing a residual. Prefer an existing shared operation whose full behavior
matches the source. If a new operation is needed, describe its inputs,
preconditions, choices, state changes, timing and expected events. Keep
the compiler free of live-state mutations.

Report current-engine support, export readiness and native execution
separately. Record any required Python predicate, generator, registry
callback or mutation as an open dependency. Preserve supported parts of
partial cards and report unsupported siblings. Verify both a real legal
action and an adjacent case that must fail. Include the actual generated
artifact and application route in evidence for native claims.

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

## Find the implementation owner

Use the current generated reusable-piece indexes after you have the card, an
ability ID, a capability, or a residual. Obtain artifact-delivered outputs through
the existing workflow when absent. These commands describe their pinned report snapshot.
Compare them with a fresh pinned-source compile and audit when working on changes.
For callers and owners, follow
[local code navigation](../../AGENTS.md#code-navigation) and the
[ownership guide](../../.agents/skills/null-priority-card-family-consolidation/references/ownership.md).
Verify the current implementation, its registration and a behavioral witness.

```powershell
.\.venv\Scripts\python.exe simctl.py card pieces "Marionette Apprentice"
.\.venv\Scripts\python.exe simctl.py pieces show capability.counter.producer.fabricate
.\.venv\Scripts\python.exe simctl.py pieces cards capability.counter.producer.fabricate
.\.venv\Scripts\python.exe simctl.py pieces interactions capability.counter.producer.fabricate
```

- Start with the `card pieces` ability row that matches the face and source
  position. Follow `pieces show` to the implementation paths, capability IDs,
  and evidence IDs. Use `pieces cards` for a nearby working card. For a
  residual piece, use `pieces blockers <piece-id>` to inspect cards and
  neighboring blockers. See the [index reference](../architecture/reusable-rules-pieces.md#inspection-and-extension).
- If the typed behavior already executes, extend its existing compiler
  production. Use a close unsupported wording in the same test class.
  [Fabricate's compiler tests](../../tests/test_fabricate_compiler.py) cover
  the source span, invalid values, and a withdrawn dependency.
- If the clause combines existing pieces, follow each capability to its owner
  and confirm the continuation, ordering, and visibility at the join.
  `pieces interactions` shows recorded co-occurrence and declared evidence.
  The [Kinship tests](../../tests/test_kinship_revealed_play.py) exercise the
  private look, public reveal, and resolving play as one sequence.
- If the typed result needs a new runtime operation, follow the
  [semantic node extension](semantic-node.md). Keep unsupported material
  unresolved or the required capability blocked until strict preflight has an
  executable binding and current evidence.
- If compile succeeds and audit reports a source, capability, or binding
  blocker, start at [trust closure](../architecture/trust-closure.md). If audit
  passes and a legal command still behaves incorrectly, trace that command
  through its [rules owner](../architecture/rules-kernel.md#responsibility)
  and compare the result with pinned rules and a focused regression.

### Choose the missing Rust layer

Use the first failing boundary to choose the edit. A new card usually belongs
to an existing mechanic family; its printed name belongs in the pinned input
and behavioral witness.

| Observed gap | Edit and evidence |
| --- | --- |
| The Oracle clause remains a compiler residual. | Extend the existing Python grammar or template. Preserve the complete source span and a nearby unsupported wording. |
| CardProgram compiles, but Rust lowering rejects an otherwise supported descriptor. | Extend the matching family in `rust/lowering/src/lowering/`. Check exact fields, capability dependencies, face identity and target pack version. Reuse the native descriptor. |
| Lowering produces a descriptor that native admission rejects. | Trace the diagnostic through the checked projection façade, version checks and effect admission. Fix incomplete lowering first. A new semantic contract needs the extension review described below. |
| An admitted native action produces the wrong result. | Follow the legal offer through payment, scheduler, effect and event owners. Add a real command regression with rejection, rollback and replay checks. |
| The rule works, but audit or deck readiness fails. | Repair the existing source, capability, registration or evidence dependency. Preserve the gameplay owner. |

The authored [CardProgram V2 schema](../../schemas/card-program-v2.schema.json)
and native card pack schema versions are separate contracts. Rust lowering
consumes captured CardProgram data and produces native descriptors. It does
not parse Oracle prose during a game. Use the existing closed operation and
enum vocabularies; adding a new compiler stage, schema version or extension
interface follows the [semantic node extension guide](semantic-node.md).

### Rust owner map

Start at the row for the missing behavior and follow its existing tests.
Paths identify ownership, not a second registration mechanism.

| Concern | Authoring or descriptor owner | Execution or verification owner |
| --- | --- | --- |
| Captured card, face and ability data | [`lowering/input.rs`](../../rust/lowering/src/lowering/input.rs), [`card_header.rs`](../../rust/lowering/src/lowering/card_header.rs), [`context.rs`](../../rust/lowering/src/lowering/context.rs) | [`lowering/project.rs`](../../rust/lowering/src/lowering/project.rs) binds captures and reports projection results. |
| Native program and schema admission | [`card-program/src/artifacts/`](../../rust/card-program/src/artifacts/) contains program, instruction, activation, cost and target descriptors. | [`artifacts/projection.rs`](../../rust/card-program/src/artifacts/projection.rs) exposes checked compiler entry points; [`validation.rs`](../../rust/card-program/src/artifacts/validation.rs) and [`admission/`](../../rust/card-program/src/admission/) enforce supported compositions. |
| Resolving instructions | [`lowering/instructions.rs`](../../rust/lowering/src/lowering/instructions.rs) dispatches to mechanic families; `artifacts/instruction.rs` owns the typed vocabulary. | [`game/effects.rs`](../../rust/rules-runtime/src/game/effects.rs) and its family modules execute within the scheduler transaction through canonical [`game/events/`](../../rust/rules-runtime/src/game/events/) commit owners. |
| Triggers | [`lowering/triggers/`](../../rust/lowering/src/lowering/triggers/), program `artifacts/trigger.rs` and [`event_spec/`](../../rust/card-program/src/event_spec/) | `game/events/subscriptions.rs`, `events/triggers.rs` and occurrence owners capture event facts; `game/scheduler/placement.rs` handles stack placement and ordering. |
| Continuous characteristics | [`lowering/continuous.rs`](../../rust/lowering/src/lowering/continuous.rs) and its families, program `artifacts/continuous.rs` and [`layer_spec/`](../../rust/card-program/src/layer_spec/) | [`game/layers.rs`](../../rust/rules-runtime/src/game/layers.rs) and `layers/` own current and prospective characteristic evaluation. |
| Costs and activated abilities | [`lowering/costs.rs`](../../rust/lowering/src/lowering/costs.rs), [`lowering/activations/`](../../rust/lowering/src/lowering/activations/), `artifacts/cost.rs`, `activation.rs` and `selected_cost.rs` | [`game/actions/`](../../rust/rules-runtime/src/game/actions/) separates offers, declarations and payment; `events/mana_production.rs` commits mana production. |
| Targets and private selections | [`lowering/targets.rs`](../../rust/lowering/src/lowering/targets.rs), instruction families, `artifacts/action_targets.rs` and private-selection descriptors | `game/effects/private_selection.rs`, `scheduler/choices.rs`, `scheduler/replies.rs` and `game/view/` preserve legal domains, continuations and actor visibility. |
| Shared primitives and pure mana search | [`rust/game-types/`](../../rust/game-types/), [`rust/mana/`](../../rust/mana/) | Their package tests protect shared types and algorithms. Gameplay legality, state mutation and event publication remain in the runtime. |
| Combat and play permissions | [`combat_spec/`](../../rust/card-program/src/combat_spec/), [`permission_spec/`](../../rust/card-program/src/permission_spec/) and the matching lowering families | Runtime `game/combat/`, `game/actions/` and permission owners bind descriptors to current objects and game facts. |
| Shared mechanic predicates | [`vocabulary/`](../../rust/card-program/src/vocabulary/) contains pure shape queries used by validation and execution. | Extend the existing mechanic owner; a predicate must not obtain live state or mutate a game. |
| Mechanic and command evidence | Colocated program, lowering and runtime unit tests, plus existing [`scenario_support.rs`](../../rust/rules-runtime/tests/common/scenario_support.rs) helpers | [`rust/engine-conformance/`](../../rust/engine-conformance/) owns tests that combine lowering and live games. [`rust/rules-runtime/tests/`](../../rust/rules-runtime/tests/) exercises native scenarios; [`rust/game-api/tests/`](../../rust/game-api/tests/) covers application and record boundaries. |

In this table, unqualified descriptor paths such as `artifacts/instruction.rs`
refer to `rust/card-program/src/`. Live binding modules at
`rust/rules-runtime/src/game/artifacts/` retain payment evidence and methods
that need an actual game object; their compatibility reexports are not another
descriptor authority. New compiler code imports `np_card_program` directly.

For an existing supported mechanic, extend its lowering production and focused
tests without changing execution. For a new ability contract, add its typed
descriptor and pure admission checks in `np-card-program`, then implement its
live behavior through the existing runtime owner. Keep shape tests in the
program crate, source translation tests in lowering, and command/replay tests
in the runtime. Use `np-engine-conformance` when one test must exercise both
translation and a live game. Its opt-in compiler test-support helpers contain
fixtures and read-only projection queries; they cannot depend on the runtime.

Compiler diagnostics use `InspectionCatalog` or the checked projection façade.
Playable games require the full `VerifiedPack` admission path. Do not replace
that path with a raw registry, a synthetic fixture, or a second card registry.

## Prepare an ownership batch

Every card—single-PR or campaign, regardless of provider or queue—follows the
same neutral route:
`explain → compile → audit → card pieces → mechanic owner → verify`.
Legacy `P1`/`P2`/`P3` labels are strictly work-queue metadata, not
implementation categories or module boundaries. For a campaign, keep the
[throughput skill](../../.agents/skills/null-priority-card-throughput/SKILL.md)
as the scheduling and acceptance authority. Group related clauses by expected
production, test, helper and fixture writes, using existing piece IDs and typed
owners. Shared reads stay pinned; each written file has one owner. Shared
registration and deterministic generation belong to the integration hub.

The assignment records the chosen route: extend existing parsing, compose
existing typed pieces, add a missing reusable operation, or use a justified
reviewed override. Include the owner's path/symbol, a working consumer, intentional
semantic differences, source revision and local patch, write claims, prerequisite
contract and applicable impact-policy evidence. A graph or detector lead alone
does not justify a new abstraction or prove an owner is unused.

A new semantic operation needs a contract that existing owners cannot express.
New helpers or files need a concrete ownership or maintainability reason; do not
create wave-, priority-, or numbered helper buckets (`semantic_runtime_helpers_NN`,
`p2_wire_*`, `p2_b*`, etc.) or duplicate existing behavior merely to separate
workers. Migrate cards out of legacy buckets and consolidate broad switch-heavy
functions into established mechanic-named owners; retire an old bucket module
only after accounting for callers, registries, dynamic discovery, monkeypatch
targets, and historical records.

Face-handler registration uses the single neutral route in
`quorune/compiler/p2_face_registry.py` via the neutral aliases `FaceHandler`,
`register_face_handler`, `discover_face_handlers`, `dispatch_face_handlers`, and
`load_face_spec_handlers` (`@register_face_handler(..., source="<stem>")`).
The former card-specific finalizer calls in `card_face_finalization.py`
(including the split DFC `Thousand Moons Smithy // Barracks of the Thousand`)
have moved into `p2_face_registry.py` builtins, and
`enforce_supported_effect_ops` runs strictly after `dispatch_face_handlers`.
A separate `_MODULE_DECORATOR_HANDLERS` registry preserves the `face_index` fast
path across registry resets. All existing `p2_wire_*.py` modules register via
`@register_face_handler(..., source="<stem>")` (with `trample_menace` keeping
its compatibility `P2_FACE_HANDLERS` metadata string). Reuse common builders
and parameterized witnesses, preserving independent expected outcomes. Keep card-specific data in the established declaration path.
Return all assigned cards and clauses, including blocked or unfinished work.
Use the campaign hub for overlapping setup and combined checks; do not launch
one broad suite per worker or alter acceptance criteria to complete an assignment.

## Implement the smallest reusable rule

1. Use the ability and its source span to select a working example and a
   focused test. For Unsummon, follow target selection, revalidation, and the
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

A fixed creature token's single protection-from-a-color clause belongs in its
copiable typed ability fragments. For a targeted token producer, use the
existing player-target template so the selected player owns the tokens and
supplies any applicable creation replacements.

## Check a Rust mechanic change

Use the pinned toolchain from the repository root. The
[native build and profiling guide](../../rust/rules-runtime/README.md)
owns profiles, build caches and receipts. During iteration, select the changed
package and mechanic's test module. For example, a mana activation lowering
change uses these focused checks:

```powershell
cargo test --locked -p np-lowering --no-default-features --features native-game --lib lowering::activations::mana
if ($LASTEXITCODE) { throw "Mana lowering checks failed" }
cargo test --locked -p np-card-program --lib artifacts::activation::tests
if ($LASTEXITCODE) { throw "Activation descriptor checks failed" }
cargo run --locked -p xtask -- arch
if ($LASTEXITCODE) { throw "Rust dependency boundary checks failed" }
```

Replace the filters with the actual affected owner and confirm that tests ran.
Then select the relevant scenario binary under `rust/rules-runtime/tests/`
with `--test`, including `artifact_admission` when changing schema or admission.
Run the affected game-api boundary when changing application or saved-record
behavior. Run `cargo test --locked -p np-engine-conformance` after changes to
compiler/runtime composition. `np-card-program`, `np-mana` and `np-game-types`
require their own package tests when changed; testing a dependent package does
not run their unit tests.

Reuse an existing test builder and record the expected source-derived result
before invoking the implementation. A new mechanic witness needs its exact
positive shape, malformed or unsupported neighbor, version boundary, real legal
action and unchanged state after rejection. Extend replay and visibility checks
when the behavior crosses those boundaries. Use the
[changed-file gate](../development/agent-workflow.md#verify-and-finalize) to find
the additional consumers affected by the edit.

## Verify the native program for a residual

Use the same CardProgram that supplies the trusted deck. Keep each
printed clause, physical face and linked ability tied to its source span.
The compiler may produce a well-formed empty program or omit one clause
while other abilities survive. Check every material obligation against
the current source preflight. An ordinary vanilla permanent can have no
printed abilities. Intrinsic land abilities and generated tokens still
need their own registered source relationship.

Use the [native build](../../rust/rules-runtime/README.md#build-the-native-game)
and the stock extension for the same worktree. From the root in PowerShell,
set `$env:MTG_CARD_DB` to the pinned database and `$native` to the verified
standalone executable. Set `$nativeDigest` and `$stockDigest` to the
SHA-256 values in their build receipts. Use a fresh output directory
for each comparison.

```powershell
$review = "local/native-evidence/" + [Guid]::NewGuid().ToString("N")
$py = ".venv/Scripts/python.exe"
& $py -B .agents/skills/native-migration/scripts/review_card_batch.py --db $env:MTG_CARD_DB --binary $native --binary-sha256 $nativeDigest --stock-extension-sha256 $stockDigest --profile commander_review --pack-version 5 --card "Unsummon" --output $review
if ($LASTEXITCODE) { throw "Check the failed phase in $review" }
```

Repeat `--card` for every member of a batch. The helper verifies the
binary digest and records the issuer inputs. It calls the production issuer
once for the whole selection and runs the standalone loader on success.
An issuer failure retains its original log and runs a diagnostic inventory
to show which individual operations the exporter could translate.
That diagnostic cannot establish the identity of a failed stock build.
Read `review.json` and the corresponding phase outputs in the private
evidence directory. The workflow requires a source-pinned compiler.

The batch helper defaults to schema 5. Request `--pack-version 3` or
`--pack-version 4` to check earlier contracts. When one printed face has
an unimplemented clause, keep every independent trusted ability visible
in the diagnostic inventory. Match the original face identity and span
before interpreting its price or type. Reject the complete card until
all required siblings and prices have a verified implementation.
Keep every required definition in the first run. Record the exact failed
ability, missing sibling and responsible owner when a step rejects the
input. A separate diagnostic subset can help isolate the cause. Preserve
the original rejection and make no whole-card claim from the subset.

For the Rust schema-6 projection path, `np_project` accepts captured card data
as `.json` or `.jsonl`, or a directory of JSONL blocks. This copyable example
uses an existing captured fixture. Replace the input with the complete captured
program for the card under review and keep its source identity with the output:

```powershell
$projection = "local/native-evidence/project-" + [Guid]::NewGuid().ToString("N")
cargo run --locked -p np-lowering --no-default-features --features native-game --bin np_project -- --input rust/lowering/src/lowering/project/fixtures/warping_wail_capture.json --output $projection --schema-version 6 --profile commander_review --threads 1 --check-groups
if ($LASTEXITCODE) { throw "Inspect projection diagnostics in $projection" }
```

Read `summary.json`, `demand.json` and `refusal-reasons.json`, including blocked
ability findings. A completed projection command can still report blocked cards.
This diagnostic command does not emit a playable pack or execute a match. Pack
emission additionally requires exact provenance, source slots, derivative
definitions and self-load validation. The standalone
[`verify_card_program_pack.py`](../../rust/migration/verify_card_program_pack.py)
can compare projection output and, with an explicit pack and deck selection,
run native deck admission. Preserve the runtime and replay checks below.

- The inventory shows which operations can be translated. The production
  issuer checks source completeness and binds the profile, capabilities
  and derivative definitions. The native check validates the pack
  without executing a game.
- Continue with the [paired verification workflow](../../.agents/skills/native-migration/SKILL.md#exercise-the-shared-core).
  Exercise the real ability through a legal command, check a nearby
  rejection and replay the same saved decision. Include the corresponding
  authenticated application route when claiming native user support.
- If an existing ability still depends on a Python predicate, registry
  callback, generator or mutation, record that dependency with the
  existing behavior. Extend the shared Rust operation and its typed
  inputs before marking the native path ready. Keep the unsupported
  branch visible during the transition.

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
