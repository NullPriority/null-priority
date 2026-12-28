# Plan and route a verification cohort

The high-effort consolidator owns all execution. Authors submit required methods, exact write paths and owners. Combine compatible submissions at roughly 30 cards, or flush a smaller ready set when needed. Include impact-selected neighbors, retained regressions and shared gates on every affected card. Resolve the current integrated head and tree and verify the catalog, fixtures and environment before planning. Keep the authorized execution and independent acceptance procedures separate. This module does no discovery, execution, source inspection or publication.

## Example

Use Python with the skill scripts on the import path. Replace illustrative values with real immutable identities and measured resources. Give each attempt a fresh identifier, including a retry on the same source.

```python
from flow_verify import plan, route

config = dict(head="a" * 40, tree="b" * 40, attempt="cohort-7-run-1",
              catalogs=["compact", "pinned"], environment="py-locked-3",
              group_by="module", max_processes=8, cold_seconds=4.25)
resources = dict(cpu=12, slots=8, physical_free_gib=25, commit_free_gib=25,
                 peak_gib=1.6, peak_commit_gib=2)
case = "test_example.Rules.test_resolution"
snapshot = dict(selector="local.astra_gates.Production.test_pinned_snapshot",
                catalog="pinned")
cards = [dict(oracle_id=oid, worker=worker, write_paths=[path], tests=[case, snapshot])
         for oid, worker, path in [("id-1", "writer-1", "tests/test_example.py"),
                                   ("id-2", "writer-2", "tests/test_other.py")]]
history = dict(timings={"compact": {"py-locked-3": {
    "seconds": {case: 2.8}, "setup": {"test_example": 0.6}}}},
    samples=[dict(processes=6, cases_per_second=3.1),
             dict(processes=8, cases_per_second=3.5)])
schedule = plan(cards, config, resources=resources, history=history)
# After authorized execution, supply actual receipts.
def summarize(receipts):
    return route(schedule, receipts)
```

Provide full Git object IDs in config or on every card. Reject conflicting identities, empty submissions, duplicate Oracle IDs and invalid resource inputs. Treat input exceptions as a blocked plan. Ordinary methods target all configured catalogs unless a selector specifies one. A selector object may also specify an environment and `exclusive=True`. Bind each environment name to immutable dependency, runner and data identities. Use explicit compact catalog for local compact gates and pinned for the other local production gates. All local modules run exclusively.

Provide `config["inventory"][catalog][environment]` as a closed list of exact dotted unittest methods for every context when submitting any broad module or class. This expands overlapping selections once, stripping a leading `tests.`. Without inventory submit only exact methods. Preserve original alias mappings upstream. Never merge independently parameterized cases into a single method result.

## Scheduling and receipts

Keep at least 2 GiB of physical and commit headroom free after charging the actual worker peaks and supervisor costs. The default extra allowance for supervisors is 1 GiB. Use a larger reserve if requested. Report free capacity net of other reservations and measured positive per-process peaks for both. Process count is bounded by available CPU, assigned slots, configured maximum and both memory budgets. For comparable completed cohorts, choose the feasible measured count with highest mean cases per second, preferring fewer processes on ties. Recheck headroom before each stage. Zero capacity leaves no runnable stages.

Run stages in order. Within each stage run each task ID once, concurrently up to the plan limit. Every task has one catalog and environment. The planner assigns groups longest first to the lightest process using measured method and group setup seconds. Use `group_by="class"` only for independently safe classes. An exclusive request isolates the whole module in its own stage.

Pass a list with one receipt per task. Copy task_id, catalog and environment from the selected task and include observed head and tree. Supply status `pass` or `fail` with a cases list of objects containing the exact canonical selector and status `pass` or `fail`. Report setup, discovery, teardown or process errors with status `setup_error`. Missing, duplicate, skipped, extra, inconsistent or stale evidence blocks verification. Always route against the trusted current plan. The caller must confirm source and attempt freshness independently.

Use failures and their zero-based indexes in cards to contact affected writers. The rerun list isolates failing methods by context, widening to the affected task when evidence is incomplete. After a fix, rebuild that diagnostic subset from the original owners with new head, tree and attempt. Preserve every obligation for the complete current-source rerun. A diagnostic pass cannot clear the original cohort. Even a full pass describes only this submitted scope and confers no acceptance.

### Review cards as their evidence arrives

For a new plan with a long tail, use
`python -B scripts/flow.py verify batch.json --pair-fixtures`. This keeps
one task per fixture group and catalog, with the shortest combined pairs
first inside each regular stage. Screen order, exclusive jobs, fixture
sharing and process limits still apply. Even one worker can finish a pair
before it starts a slower fixture. Use the default grouped plan when setup
dominates. Neither mode releases a card from an unfinished task.

At each sealed task receipt, run `python -B scripts/flow.py review-ready observation.json` from the skill directory. Use the original complete
`plan` from `verify` and a cumulative `receipts` list for that attempt.
Supply `handed_off` as an optional list of handoff IDs already assigned.
Save the complete plan, including `review_sha256`, at dispatch. Check the
digest against that saved copy and never recompute it to fit a subset.
Older plans without that value continue through their original `route`.
Keep the original failed attempts available for independent review.

- `ready` lists Oracle IDs with a complete passing set of planned cases.
  Send the reviewer the card, its clauses, the relevant diff, the exact
  source and input pins, and the receipts for its task IDs immediately.
  Include the shared owner proofs, original card and rulings, actual
  catalog and session identities, replay and all applicable negatives.
  A reviewer can identify a missing witness even when the plan is green.
- Record the card's `handoff_id` only after assigning the review. Pass
  it back to suppress repeat dispatch. Check `cards` on every update.
  A new source, attempt or input digest creates a fresh key. If a prior
  handoff becomes blocked, tell its reviewer and retain the old finding
  with its original source. A handoff has no acceptance authority.
- `waiting` names outstanding task IDs. Keep them in flight. An absent
  receipt during execution is different from an execution failure. A
  failed selector blocks its owners. A corrupt or stale receipt blocks
  all owners of that task. An unknown receipt blocks the plan. Keep the
  full result for `route` once execution ends.
- If the author, shared dependency, fixture or scope of a failure is
  uncertain, keep all affected cards open until the boundary is proven.
  Route repairs immediately with the failed selector and observed reason.
  Preserve passing siblings only under the existing input-identity policy.

Plan paired compact and pinned jobs around small sets of cards that can
finish together. For a shared supplier, check it once per identical input
and record each affected ability and its unaffected siblings. Schedule
the matching catalog before starting a long unrelated tail. Keep the
fixture together when splitting would repeat expensive setup. Emit a
durable receipt at each completed boundary. Unsealed log fragments and
partial output from failed jobs cannot clear missing checks.

For example, if two cards share a failing dependency test, both stay
blocked. A third card with disjoint, complete evidence can enter review
while those repairs run. Record its recommendation or exact missing case
by Oracle ID. Leave unrelated CI, report generation and deck checks with
their own owners. Wait for any that are required for the card in question.

This command only proposes review work. It never starts a job, changes
the ledger, or grants acceptance. Retain one independent formal decision
for the entire sealed candidate. A failing candidate still requires
repair or a newly assembled and sealed eligible cohort under the
[acceptance contract](acceptance.md). Never subtract failed IDs from a
result or count a local recommendation as a new acceptance. Deduplicate
the controller's decisions by canonical Oracle ID against the baseline.

## First-pass checks

### Check the submitted bytes and actual data source

Before scheduling a class, parse each changed Python file from raw bytes in
the receiving checkout. Record the path and first bad byte on failure. Two
independent submissions passed whitespace checks but carried a Windows em
dash in otherwise UTF-8 source. Preserve the original diff, correct the text
and check the assembled bytes before collection.

Trace each class through setup to the database opened by the engine. Record
the catalog digest, fixture inputs and the identities of the loaded cards,
faces and rulings. Use the repository fixture reader for compact records
and check the schema before building SQLite. For a pinned run supply
`QUORUNE_PINNED_CARD_DB` and the matching `QUORUNE_PINNED_ORACLE_SHA256`
from the verified snapshot together. Fail a requested pinned witness if its
source is missing or falls back to constructed rows. An export from the
verified source can populate an isolated test database. Record the separate
compact check against the compact payload.

In separate five-card and ten-card trials, both environment labels passed
while class setup still selected a private fixture. Keep those results as
fixture evidence. Check the actual records and the default registry's binding
and server preflight before seeking whole-card approval. Compare each changed
clause with the declared capability inputs and exclusions. A strict binding
flag alone missed exclusions in both trials.

For each gameplay method in each lane, follow inherited setup and instance
overrides to the effective database. Where the ownership check requires a
direct class assignment, make it explicit in setup. Assert the selected file
with `samefile` and check that registration, the live engine and the reloaded
session use that database. For a verified export or a reopened connection,
verify the source mapping and loaded records. Match the original Oracle ID,
face, rulings and bound program through replay. A preflight can read the
selected catalog while the game still uses private rows.

Direct checks found unresolved dynamic lookups in two submissions. Run
`scripts/quick_gate.py --validate-compact-lookups` for the changed test
modules before scheduling expensive paired runs. Trace helper arguments
through callers, class constants and inherited setup. Check the exact
source and symbol, the union of card names or Oracle IDs, and the fixtures
that supply those records. Repeat that check after repairs. The full
dependency check covers a wider set of modules.

Use the [controller's input records](controller.md#applying-a-decision)
to select the catalog. Set `MTG_CARD_DB` for every lane and clear inherited
pinned settings for compact runs. For pinned runs, direct both database
selectors to the same file. Otherwise, `common.DB_PATH` and
`resolve_pinned_card_db()` can lead two classes to different catalogs.
Recheck both catalog digests when joining resumed receipts. If SQLite
has pending journal data, verify a consistent snapshot before using a
file digest to identify the data tested.

Separate receipts for stock binding or refusal, gameplay, replay and fixture
or synthetic controls. Mark any registry substitutions even on real data.
A diagnostic game cannot establish stock admission. Attribute coverage only
to the methods and ordered cases observed in each lane.

Keep worker, supervisor and postcheck outcomes separate. If a reader fails,
preserve the failed check and original receipts. Verify the reader change
against the task schema and reconcile unchanged evidence by task identity,
including ordered cases, under the same source and input pins. Record the
correction separately. Missing evidence or changed execution inputs require
a fresh affected run.

### Compare compiler and production evidence

Keep the direct compiler artifact and the registered CardProgram with
their own versions, provenance and fingerprints. The ten-card review found
different fingerprints on every original because the server adapted
registered semantic groups. The compiler and server still agreed on all
18 abilities. Compare source spans, Oracle and ruling hashes, ordered
effects, dependency closures and actual bindings. Recompute each fingerprint
through its own serializer. Reject any unexplained difference.

For a shared dependency withdrawal, keep the graph valid by blocking just
the selected owner in a verified test fixture. Require an exact positive
first, the named blocker after withdrawal and an unaffected control. Two
cohorts exposed setup errors when removal left aggregate references dangling.
A fixture exception cannot prove the engine refused an action.

Recompute the closure from the declared dependencies and registry for each
profile. Confirm the named denial. Assert separately that the constructor
rejects trusted semantics with a blocked closure. Then bind the original
trusted program under the denied profile and require both
`capability:closure_binding_mismatch` and `capability:closure_untrusted`.
Bind a valid provisional program with the recomputed denied closure under
that same profile. Require the untrusted blocker without a mismatch.

Record a test's exit code separately from any log viewer's exit. A pause
can leave some tasks complete and others in setup. Keep the original attempt
and its terminal status. Use only an explicitly supported same-input
checkpoint for resumption. When that is unavailable, seal a fresh attempt
and retain earlier timings for scheduling.

### Screen the integrated revision

The test lead joins the weighted checklist and the executable test inventory before running anything. Report uncovered clauses immediately. One smoke per card is insufficient. A method covering several cards runs once per catalog and environment with all owners recorded. Match full parameter identities as well as counts. Pass a digest of the reviewed environment in `identity.inputs_sha256`, covering interpreter, native module, catalog, fixtures, selector domains and runner. Preserve the exact source and attempt in every receipt.

1. Add `"screen": true` to a high-signal exact selector in a card's tests. Choose a production binding and a restrictive or privacy-sensitive case for each new shared mechanic. Put failed exact names in `history.failed_selectors`. History only changes scheduling. A compact witness goes first where both catalogs run that method. Exclusive modules stay together. If setup dominates, compare the same inventory with `verification.screen_first` set to false.
2. Run `flow.py verify` once. In stage order run tasks marked `screen` and pass only those receipts with the full plan to `flow.py screen`. A blocked response routes the failure to its owners and holds remaining work. Do not report unstarted tests as failed. On a continue response, consume its remaining stages under one global process cap. The ordinary stage interleaves compact and pinned work so a long tail in one catalog does not block the other. Keep 2 GiB free after forecast physical and commit costs.
3. Submit all receipts including the first stage to `flow.py route`. A screen never grants credit. Keep the manifest indexed by source, tree, owners, dependency fingerprints, checks, catalog, runtime and result. Reuse an exact receipt only where the controlling gate permits. For a changed source, link the earlier evidence and recheck changed dependencies, shared mechanics and every required new-source obligation. Unknown coverage remains pending.
4. Run the complete affected card checklists and required release probes locally. Submit broad regression to CI when that is the selected boundary. Report CI separately and reserve acceptance for complete, independently verified behavior.

An eight-card trial produced the same nine failures in both catalogs. The second pass took 8 minutes 49 seconds. Four qualification attempts spanned 58 minutes 34 seconds with 36 minutes 5 seconds between attempts, including repairs. These observations do not establish savings. Measure cold setup, time to first failure, utilization, review count and net accepted cards per hour before increasing the process count.
