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

## First-pass checks

The test lead joins the weighted checklist and the executable test inventory before running anything. Report uncovered clauses immediately. One smoke per card is insufficient. A method covering several cards runs once per catalog and environment with all owners recorded. Match full parameter identities as well as counts. Pass a digest of the reviewed environment in `identity.inputs_sha256`, covering interpreter, native module, catalog, fixtures, selector domains and runner. Preserve the exact source and attempt in every receipt.

1. Add `"screen": true` to a high-signal exact selector in a card's tests. Choose a production binding and a restrictive or privacy-sensitive case for each new shared mechanic. Put failed exact names in `history.failed_selectors`. History only changes scheduling. A compact witness goes first where both catalogs run that method. Exclusive modules stay together. If setup dominates, compare the same inventory with `verification.screen_first` set to false.
2. Run `flow.py verify` once. In stage order run tasks marked `screen` and pass only those receipts with the full plan to `flow.py screen`. A blocked response routes the failure to its owners and holds remaining work. Do not report unstarted tests as failed. On a continue response, consume its remaining stages under one global process cap. The ordinary stage interleaves compact and pinned work so a long tail in one catalog does not block the other. Keep 2 GiB free after forecast physical and commit costs.
3. Submit all receipts including the first stage to `flow.py route`. A screen never grants credit. Keep the manifest indexed by source, tree, owners, dependency fingerprints, checks, catalog, runtime and result. Reuse an exact receipt only where the controlling gate permits. For a changed source, link the earlier evidence and recheck changed dependencies, shared mechanics and every required new-source obligation. Unknown coverage remains pending.
4. Run the complete affected card checklists and required release probes locally. Submit broad regression to CI when that is the selected boundary. Report CI separately and reserve acceptance for complete, independently verified behavior.

An eight-card trial produced the same nine failures in both catalogs. The second pass took 8 minutes 49 seconds. Four qualification attempts spanned 58 minutes 34 seconds with 36 minutes 5 seconds between attempts, including repairs. These observations do not establish savings. Measure cold setup, time to first failure, utilization, review count and net accepted cards per hour before increasing the process count.
