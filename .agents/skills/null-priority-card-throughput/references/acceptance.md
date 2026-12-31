# Card, candidate and deck acceptance

Load this reference for independent review, hub acceptance or changes to the classifier. Give implementers the gates relevant to their assignment. These requirements are the shared verdict for dispatch, pruning and progress; reducing context or increasing throughput never reduces proof.

## Exact evidence and complete review

Each card must satisfy every applicable gate on the same exact integrated snapshot. Record its Oracle ID, catalog/rulings/source identities, compiler and rules versions, production registry/evidence fingerprints, native build, profile, complete clause mapping, test selectors, results and exact candidate commit. Unknown or stale required evidence keeps the item open. An implementation commit is not an acceptance receipt.

Before dispatch, the coordinator seals the full card/face/clause inventory and assigned Oracle IDs. The implementer returns one disposition for every assigned ID and cannot edit that inventory, verdict thresholds, baseline status or acceptance records to make its own submission pass. A required classifier repair is a separate reviewed change, with frozen negative controls, before it can authorize pruning. Use the [campaign state contract](campaign-state.md) and its guard to reconcile submissions and controller-observed receipts. A worker's `implemented`, a file hash, or a passing structural guard does not prove semantic correctness.

The independent reviewer examines the full candidate diff and relevant integrated source, every affected card's material clauses and the complete evidence chain. Review actual behavior and dependencies, including shared-owner effects on existing cards. Do not sample a few cards, approve from a short summary, or treat a worker's assertion as proof. Require the exact sealed [reviewer route](campaign-state.md) and native proof. Record reviewer identity and actual configuration in the receipt.

The plan retains the complete immutable wave roster and explicitly selects whole ownership batches for a cohort. Tests and independent review must cover exactly its included IDs, selected current attempts and every sealed required logical job/selector. Any global evidence error or included card failure prevents promotion of the entire candidate. A rejected candidate can be repaired, or a new smaller candidate can be assembled and sealed; removing failed IDs from an otherwise unchanged report is not acceptance. Excluded, blocked and missing wave IDs remain visible and never count as complete.

The final combined wave gate covers all original wave IDs, required behavior and cross-batch effects on its exact final candidate. Individual rolling passes may provide history or explicitly permitted unchanged evidence, but cannot be unioned into a fabricated final-head pass. If any original card remains pending, report a partial wave rather than a completed wave.

Required checks and review must identify the exact accepted commit. A repair, rebase, regenerated artifact, registry change or changed source dependency invalidates affected evidence. Recheck and review the resulting candidate. Old receipts remain useful diagnostic inputs, not automatic approval of a new hash. Keep card approval, complete-deck readiness, independent format certification, CI and merged status separate.

Keep immutable `accepted_at_candidate` history separate from validity on the current delivery head. On a later candidate, reuse unaffected evidence only through the repository's explicit input-identity policy and record the coverage proof; unknown dependency closure remains stale. Do not rerun the entire historical card catalog for every unrelated change, and do not relabel an old checkpoint receipt as final-head proof. Measure newly accepted IDs against the sealed baseline, subtract regressions and count re-acceptance of the same ID only once.

## Gate 1: complete source and compilation

Read the full original Oracle text, all faces, official rulings and applicable mechanics. Preserve source and ruling completeness through mapping, implementation and review. Do not substitute an excerpt, a generated summary, an old support label or a truncated cache row for the authoritative record.

Compile the original record under `commander_review` using the production registry. Require exact IR, no material residuals, matching source hashes and no errors. A favorable compiler status is necessary evidence, not proof that the registered game executes every ability. Never lower a draft by changing a flag alone.

## Gate 2: every material clause has an owner

Map every material clause to an executable program or a named native/rules owner with direct evidence at its authoritative point of use. Include alternate costs, granted abilities, copies, replacements, delayed effects, modal branches, triggers, interaction continuations and all relevant faces. Check source-to-program correspondence, not just program counts.

A nonlowerable template remains draft unless a separately proven owner executes that clause. A vanilla card may legitimately have zero programs. One trusted program never proves an omitted sibling. An alternative execution owner must be explicit and tested, not a placeholder label or unimplemented fallback.

Compare the returned clause matrix to the coordinator's independently derived full record, including every face. The worker may propose corrections but cannot silently shorten the expected matrix. Require a source-to-owner link and an independently expected legal-action witness for each material clause. Native and vanilla routes need a positive, reviewed explanation of why generated bindings are unnecessary; a vacuous `all([])` is never that explanation.

Reuse typed owners and existing choice, activation, movement, replacement, replay and projection contracts. Preserve gameplay authority in `CommanderEngine` and the rules owners. Ordinary player commands consume capabilities issued to the authenticated principal; generic effects require the scoped arbiter capability. Unknown semantics and untrusted dependencies fail closed before mutation. A yield must not suppress a meaningful legal action.

## Gate 3: production registration and binding

Register through the actual production path and bind the complete `CardProgram`. Require strict capability readiness, trusted dependencies and no blockers. Exercise ordinary registered dispatch and real response shapes.

An empty binding list can make `all()` look successful. One working keyword or trigger can conceal an omitted sibling. Neither an isolated fragment, helper-only test, compiler status nor a temporary alternate registry closes a card. Legitimate native or vanilla handling needs positive evidence explaining why no generated binding is necessary.

## Gate 4: semantic and server readiness

Run `quorune.preflight.semantic_preflight` and the checks in `server/deck_readiness.py` with the real default registry and current source. Require `fully_playable`, trust, current source/fingerprint, working bindings, no unresolved material and no integrity errors. Inspect `server/precon_catalog.py` and `quorune/card_programs/binding.py` where necessary to follow the actual path.

If compiler, binding, trust, diagnostic or readiness evidence disagrees, record exactly which gate fails. Do not override a blocker, manufacture a missing format pin, or synthetically promote status. A green precon diagnostic can contain deferred abilities; verify the underlying clauses and owners. Never remove a card from the queue on that diagnostic alone.

## Gate 5: legal behavior, replay and privacy

Every newly accepted card must satisfy the mandatory 6-point end-to-end bar:
1. Start from the **real printed card** (exact pinned Oracle fields and rulings; never a synthetic stand-in for the target card).
2. Obtain a **real engine offer** from `packet["decision"]["ctx"]["legal"]["actions"]` and **submit it** (no bypassing via internal `_cast` or private engine helpers).
3. Assert **what opponents can see** (hidden-info redaction using a **unique** sentinel — never `Generic Bound Plains` or `00000000`) **and when they can respond** (priority/timing windows).
4. Verify the **result** and **`replay(load=True)`** authoritative state hash match.
5. Include a **negative case that catches a plausible mistake** (wrong target, type, seat, timing, condition, or unpaid cost, asserting the rollback `authoritative_state_hash` is unchanged).
6. Register new production modules, test files, and fixtures cleanly in **`platform/rules-subsystems.json`**, **`platform/test-shards.json`**, and **`tests/fixtures/compact-ci-fixtures.json`** where applicable.

Prove behavior from normal legal `CommanderEngine` actions to independently expected state changes. The expected result must follow Oracle text and rulings, not be copied from the implementation. Require a witness for every material clause, including the working sibling alongside a newly added ability. Verify every new rule/choice/cost/permission/trigger entrypoint has live callers outside its owner module and `HANDLERS` forwarding strips runtime keys cleanly without dropping mandatory kwargs. **Zero test-local compiler/rules hooks (`NP016`):** never use `patch.object`, `_hub_hooks`, `_hooked_*`, or `"pending hub integration"` to fake missing positive production behavior in any test; wire the real production owner directly in `quorune/` (reduced-closure negative tests withdrawing a capability via a blocked `CapabilityRegistry` remain required).

### Per-card evidence classification & hook-removal remediation
Classify every cited test selector before counting coverage or accepting any card (do not rely on `git grep <card name>` in `tests/*.py` alone):
- **`e2e_catalog_action` (required for `ACCEPT`):** loads the actual catalog card (exact Oracle ID + pinned rulings), obtains an unmodified legal engine offer (`packet["decision"]["ctx"]["legal"]["actions"]`), submits it through the normal game action path, verifies opponent visibility & timing window, checks the game effect + `replay(load=True)` hash match, and runs a plausible-mistake negative case asserting rollback `authoritative_state_hash` is unchanged.
- **`helper_only` (diagnostic only — never counts as `ACCEPT`):** calls an internal rules helper, compiler shape, template, or synthetic stand-in directly without driving the actual catalog card through an unmodified game action. Record as **`evidence_gap`** (missing attached E2E proof), never as `broken_card` and never toward accepted-card totals.
- **`hooked_temp` (prohibited — `NP016`):** supplies, patches, or shims missing compiler/rules behavior inside a test file (`_hub_hooks`, `_hooked_*`, `patch.object` on templates/shapes/compiler/registry).

**Hook-removal remediation (`NP016`):** whenever a test file contains a temporary compiler/rules hook, strip the hook completely, wire any genuinely missing behavior in its real `quorune/` owner (never in `tests/`), run the unmodified test directly against production code to confirm it passes, and still require an `e2e_catalog_action` witness before marking the card `ACCEPT`.

Every author handoff and verifier receipt must record `evidence_class` (`e2e_catalog_action` | `helper_only` | `blocked`) alongside the exact selector proving the real catalog card traversed an unmodified game action. Use `python .agents/skills/null-priority-card-throughput/scripts/card_precheck.py --repo . --require-e2e <tests>` as a fast first-pass gate verifying `e2e_catalog_action` and zero `NP016` hooks (still review semantics directly), and record verified accepts via `python .agents/skills/null-priority-card-throughput/scripts/record_accept.py --apply` (dry-run by default). Keep `e2e_catalog_action`, `helper_only` (`evidence_gap`), and genuine `broken_card` failures strictly separate in progress reports and pruning/recensus audits.

Cover official rulings, positive and negative cases, legal responses, malformed inputs, source departure, attack timing, multiplayer interactions and hidden state as applicable. Preserve deterministic hashes, exact Game Record v3 replay, transactional rollback and principal-scoped visibility. Confirm failure leaves no partial mutation. Keep gameplay, enforcement, CI and releases deterministic without a live model; derive principal identity from transport authentication.

When a browser choice changes, exercise the issued form through the real server, including rejection and recovery. Use authorized headless automation and clean up its owned processes. Do not open, navigate or repurpose user-owned visible browsers without the explicit current authorization required by repository instructions.

Run behavior against production registration and the pinned catalog. Test the compact CI database independently rather than assuming the full-catalog fixture covers it. Verify native build/fixture identity and native parity where relevant. Source or snapshot mismatch is a failure of evidence even when an assertion happens to pass.

Run the union of required selectors and shared gates once per frozen cohort. Each card references the actual job ID and its relevant results. Reconcile requested selectors against collected, executed and passed results: zero collected tests, a skipped required witness, expected failure or missing subtest is not a pass. A quarantined unrelated baseline failure must retain its authorized disposition; it cannot hide a new card's obligation. The hub owns captured command/output artifacts, and the reviewer inspects whether tests exercise production behavior rather than patching away the clause under test.

## Gate 6: complete decks and truthful claims

Recheck every impacted complete deck through the lobby's actual preflight and legality paths. Include strict commander registration, command-zone structure and the pinned applicable format. Another card's blocker keeps a deck open. A deck's absence from a queue does not establish readiness.

Group precon SKUs by board and summed copies per Oracle ID without losing distinct command zones, alternate printings or release metadata. Keep companion, token, plane and scheme scope explicit. Saved active definitions and coverage requests include previously green cards; current source may invalidate that label.

Report card-level approval, deck readiness, support, trust, composition, match readiness, format-wide certification, CI and merge as distinct facts. Count unique Oracle IDs once. A new regression reduces net accepted progress. Mapped, implemented, compiled and queued-for-review are intermediate states, not accepted cards or complete decks.

## Classifier controls and canaries

Before automatic acceptance/pruning, exercise frozen fixtures for a zero-binding trigger, a Flash-only incomplete copy card, a keyword masking a missing trigger, a legitimate vanilla control and a verified multi-ability control. Use frozen fixtures because real cards can be repaired. Any false positive freezes automatic pruning until the classifier is repaired and the controls pass. Unrelated implementation work may continue without claiming acceptance through the broken classifier.

A new shared mechanism needs one canary through all applicable gates before its dependent consumer family expands. Do not make each unrelated established family wait on that canary. The canary qualifies the mechanism, not every later consumer: each consumer still needs complete clause evidence, required checks and independent review on its actual candidate.

## Receipt and closure

Record gate facts, evidence paths, clause-to-owner/test mappings, ruling proof, replay/privacy results, outstanding blockers, failure cluster and next action. Preserve the canonical shared-rule review record when changing an owner. Run the applicable derived generators/checks once on a stable candidate, retaining unrelated blockers and independent approvals. Do not migrate hot paths to native code without profiling and the native parity gates.

The hub must clean up a finished worker after its exact changes are integrated into a candidate with required checks and independent review passed. First preserve evidence and resume information outside the disposable worktree, stop its owned processes, inspect tracked/untracked/ignored files and preserve user or unknown material. Remove the owned worktree without force. Use `git branch -d` and retain a reference when ordinary deletion cannot recognize a cherry-picked merge. Do not force deletion or wait for a final PR merge to perform otherwise safe cleanup.

Publication, CI and merge have their own current authorization and repository gates. A local acceptance receipt does not assert that they happened. Every handoff accounts for pending verification, interrupted assignments, cleanup blockers and unmerged changes.
