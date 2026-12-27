# Rust performance scout

Assign one dedicated **Medium** reasoning agent as a support role within the agreed budget. The coordinator wakes it after a clean integrated wave or when a matching profile lands. End each run with a recorded disposition. No daemon, polling, raw filesystem watch, integration rights or publication rights.

## Inspect one interval

Use the selected checkout and immutable full commit IDs supplied by the consolidator. Confirm branch, ownership, hold and absence of unfinished operations with the coordinator. Bootstrap the cursor from an explicitly reviewed baseline. Read the **last successfully inspected** commit from the coordinator's durable record for this checkout and lineage. Never substitute the previous parent, an index tip or a remote head.

Run with the selected worktree's Python from this helper directory. Replace uppercase arguments with actual values. Omit the profile option for inventory alone.

```
python -B rust_watch.py --repo CHECKOUT --last-inspected CURSOR_SHA --latest CLEAN_SHA --profile PROFILE_JSON
python -B -m unittest test_rust_watch
```

The stdlib API is `rust_watch.inspect_wave(repo, last_inspected, latest, profile=None)` with a decoded profile object. It compares local Git objects with optional locks and lazy fetching disabled, checks ancestry and verifies clean HEAD before and after inspection. It returns a dictionary or raises on refusal. The CLI emits a single JSON report on success. On failure retain the cursor and resolve the source discrepancy. Never clean, switch, fetch or repair the selected checkout.

The coordinator saves the report, receipts, checkout identity and both interval endpoints outside Git before acknowledging `next_last_inspected`. Advance only if the durable cursor still equals the interval start and the selected source remains current. Keep pending profile intervals. For a late profile rerun the original endpoints while HEAD still matches, without advancing twice. If HEAD moved, preserve the old report and remeasure the affected range through the new clean SHA. Keep outstanding intervals until covered. An empty diff has no candidates. Inventory is the net file diff, including deletions and both sides of renames.

## Supply observed evidence

Use one UTF-8 JSON object per matched workload. Record these fields.

- `source` and `tree` are the latest full commit and tree IDs. `workload` identifies the exact fixture set, case order, environment and build settings. `rows` is an array with at most one row per changed, surviving file.
- Each row has `path` in repository-relative Git spelling, positive integers `samples`, `cases`, `calls`, nonnegative `distinct_cards` (zero for a non-card workload), and `receipt` pointing to the immutable profile. Count samples attributed to the owner and observed invocations, never source references. Trace changed callers to existing hot owners, note symbols in the receipt and attribute each observation once. Do not infer reuse from a file count.
- Optional `trial` contains the isolated full `candidate` commit ID, its own `receipt`, positive counts `warm_cases`, `cold_cases`, `builds`, and three arrays `warm`, `cold`, `build`. Each array holds two nonnegative integer nanosecond totals in before, after order. Warm and cold case counts sum to cases. Use identical workloads, build counts and hardware on both sides. Count disjoint end-to-end wall times including dispatch, conversion and startup where incurred. Count builds separately, once. Compare one change at a time.

The helper checks IDs against the selected source, validates row shape and ranks repeated paths by observed total nanoseconds saved across the three phases. It flags individual regressions. It does not authenticate receipts, inspect candidate content or prove significance. Independently verify candidate ancestry, receipts, comparable case identities and counts, repeated runs, variability and native route coverage. Never sum overlapping trials. Reject incomparable, noisy or stale evidence. A profile alone can justify investigating an isolated experiment but earns no savings estimate. Skip Rust for a single call, missing evidence, no net gain, unacceptable cold latency or memory cost, I/O bottlenecks, or a simpler proven improvement in the existing owner.

## Return a candidate

Suggest the owner and experiment first. When assigned exact write claims, author only in a separate task worktree based on the reported SHA. Check local instructions, existing native exports, registrations, API and ABI versions, feature flags and generated owners. Preserve typed mutation authority, deterministic order, replay hashes, rollback, visibility, errors and unsupported-input behavior.

Run the impact planner and affected tests. Compare native and Python results on identical fixtures including edge inputs and failure paths. Exercise the existing Python fallback with native dispatch disabled where supported. Required native routes must still fail closed on missing or incompatible binaries. Check supported feature combinations and verify the loaded binary receipt. For rules work consult rust/rules-runtime/README.md and rust/migration/README.md for locked Rust tests, native builds and enabled/disabled pack comparison.

Submit the exact base and candidate commit/tree, changed paths and symbols, owner, claims, selectors, parity receipts, before/after measurements, build cost, possible regressions and rollback plan to the coordinator. Record independent review before marking the patch a reviewed candidate. Invalidate affected evidence on changes to source, callers, bindings, flags, toolchain, fixtures or workload. Rebase only in isolation and repeat checks. Only the consolidator integrates an approved candidate outside a sealed test. A ranking grants no acceptance or merge authority.
