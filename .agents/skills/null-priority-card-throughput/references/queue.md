# Prepare the next card packets

Use `flow_queue.plan(cards, config, *, busy=(), accepted=(), held=())` from the skill scripts directory.
This pure function returns advisory proposals. It cannot grant work, claim files, change a roster,
release holds, certify a route or authorize tests. Feed it a fresh hub snapshot on every refill.
Keep dispatch, native admission, physical path checks, seals and independent acceptance in the
existing controller. Never copy a proposal into an active ledger.

## Scout inputs

Use the existing campaign planner row. Each candidate needs a canonical `oracle_id`, qualified
40-character source SHA, explicit `eligible` and `source_qualified`, queue `priority`, semantic
`owner`, `route` and exact `write_paths`. Predict production, shared helpers, fixtures, tests
and configuration together. Pin reads separately. Return registry intent to the hub.
Preserve all clauses, faces, selectors, witnesses and review obligations on the rows.

```python
from flow_queue import plan

config = dict(authors=12, packet_size=5, rounds=2, low_water=18,
              proven_routes=["draw"], protected_paths=["generated"],
              protected_ids=["withheld-id"], aging_minutes=60)
card = dict(oracle_id="example-id", source="a" * 40, priority="P2",
            source_qualified=True, eligible=True, owner="draw-owner", route="draw",
            mechanic="draw", write_paths=["src/draw.py", "tests/test_draw.py"],
            tests=["test_draw"], hub_intents=["registry"], requires=[],
            precons=[dict(precon_id="example-deck", release_date="2025-09-26")])
result = plan([card], config, busy=[], accepted=[], held=[])
```

These synthetic values only demonstrate the interface. Pass the entire live inherited inventory,
including withheld IDs and protected writes. `protected_writes` and `protected_paths` are additive.
Supply each live or sealed reservation as `{owner, oracle_ids, write_paths}` in `busy`, including
unresolved writes. Resolve directory claims to files before admission. Claims use canonical
repository-relative POSIX paths. Windows case folding and ancestor overlap apply in both directions.
Physical aliases and symlinks still require the controller preflight. No model provider is implied.

## How to pull

* Defaults prepare 24 independent proposals for 12 implementers. Ask scouts to restore two rounds
  when supply falls to 18 packets or 90 cards. Report both shortfalls. Disjoint short families
  can fill seats without representing a full five-card handoff. Refresh immediately on completion,
  failure, changed claims or acceptance. Do not wait for a round to finish.
* `packets` is the ordered independent stock. Every packet includes `packet_id`, canonical
  `oracle_ids`, `owner`, `route`, `write_paths`, `priority`, source rows in `cards`, tests,
  precons and any known original release. Multiple evidence rows may support one ID. Count IDs
  only. Authors write integrated behavioral tests, controls and repairs. They never run them.
  The test lead can isolate `test_canary_id` on an unproven route. Existing qualification and
  predecessor gates remain binding even when more disjoint work is prepared.
* `write_owners` lists the sole proposed owner for each ready file. `backlog` preserves all
  other mapped packets, with a reason and any blocking packet IDs in `after`. Resolve overlapping
  scopes with that owner, then require a fresh plan and separate seal after acknowledged handoff.
  `deferred` records nonactionable canonical IDs, including accepted IDs, holds, missing
  prerequisites, active work and disputed evidence. Reconcile the union of all three sections
  against `unique_count`. No section counts toward acceptance.
* Use P1 imported and saved decks, then P2 newest Commander products, then P3 remaining legal gaps.
  Prerequisites inherit priority transitively. Only trusted acceptance or qualified completion
  discharges them. Holds and reservations override completion. Preserve explicit urgent flags,
  product date, authoritative rank and repair boundaries. Within the same priority band, supplied
  `age_minutes` of 60 or more puts the oldest eligible work first. Retain the original wait clock
  between calls. Escalate aged blocked work with its reason instead of bypassing a higher tier.
* Attach actual MTGJSON `precons` entries, or use `deck_id` and `released_at` aliases. Repeated
  Oracle IDs contribute demand to every deck but belong to one packet under the newest deck.
  Year-only and missing product dates stay visible in `undated_precons` and follow dated products.
  Within compatible scopes, group shared writes before mechanic affinity. Split large groups at
  five cards, preserving short tails and serializing continuing owners. Keep prerequisites,
  fixtures, generated owners, routes and repair queues separate.
* P3 groups by original release date ascending, set code, then stable ID. Explicit urgency breaks
  release grouping. Unknown releases follow dated work within the same priority band and appear in
  `unknown_releases`. Never infer the original from the catalog's representative `released_at`.

## Offline release evidence

Supply verified `original_release={"set": "lea", "released_at": "1993-08-05"}` per row or
`config["original_releases"]` keyed by canonical ID. To build the map once per pinned input,
use `original_releases(database, oracle_sha256, bulk=bulk, bulk_sha256=bulk_sha256)`.
Read the Oracle source digest from the selected `rules/manifest.json`. First verify the immutable
database through the normal snapshot check. The helper compares schema, metadata pin and row
count, opens SQLite read-only, and verifies the optional local printings JSONL.gz by SHA-256.
It accepts only explicit non-reprints for pinned IDs, no later than their representative printing.
Earliest date wins and set code breaks ties. No network lookup or cache write occurs.

Set `release_as_of` to the printings snapshot date and `as_of` to the planning date, both ISO dates.
Record the source pins alongside the proposal. Missing dates yield `evidence_age_days=None`.
An older supplement may omit newer products. Missing original evidence leaves the card eligible
for the unknown group. Omit the supplement when its identity cannot be verified.

Run `python -B -m unittest -q test_flow_queue` in the scripts directory. For the optional reference
snapshot check set `FLOW_QUEUE_DB` to the immutable 2026-12-15 compact-raw bulk SQLite file and
`FLOW_QUEUE_PRINTINGS` to the 2026-11-27 all-cards JSONL.gz. The fixture pins are in the test.
These are infrastructure checks only.
