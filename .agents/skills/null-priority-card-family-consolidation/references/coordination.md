# Coordinate a bounded family

Use this spoke for the hub. For a standalone goal, use the available capabilities
and authorized workers. For a supported card campaign, use the
[throughput skill](../../null-priority-card-throughput/SKILL.md) as required by
root `AGENTS.md`. Keep `null-priority-card-family-consolidation` strictly
provider-neutral with zero duplicated provider-specific copies; any host-specific
note carries only host-capability deltas (tool names or invocation syntax), never
duplicated workflow, acceptance, or verification prose. Reuse the existing
scheduler, test hub, capability registry and acceptance process.

## Keep ownership explicit

The hub owns source identity, the ranked work ledger, shared file claims,
integration decisions and the verification queue. One worker owns each changing
shared contract. Dependent workers consume its agreed interface and claim
disjoint consumer paths. Serialize registry shards, architecture declarations,
impact policy and other overlapping files through one named writer.

Independent discovery and established consumer migrations can proceed in
parallel. A novel shared family remains bounded until its canary completes the
normal acceptance contract. Under explicit source-authoring scope, a few named
consumers may be drafted in one reviewable patch; do not mark the family proven
or expand an unattended dependent campaign.

Use live agent capacity and ready work. Extra agents carry coordination and
context cost; do not spawn one merely to reread the same owner. Reuse a warm
worker for adjacent work or repairs. A new worker receives a fresh task packet
rather than full conversation history.

## Dispatch a compact packet

Use the existing candidate record as the source of detail. Include these fields
in the worker brief, normally within a few hundred words excluding required
Oracle/ruling text:

- Role, concrete outcome, exact baseline and local patch identity.
- Execution mode and current prohibitions, including inherited no-run scope.
- Owned files/symbols, dependencies, shared writer and collision boundary.
- Canonical owner, real consumers and the complete relevant behavior contract.
- Material variants, independent expected outcomes and unsupported neighbors.
- Exact source coordinates, evidence paths and known dynamic/FFI consumers.
- Candidate future selectors and generator inputs; identify who may execute them.
- Return format: patch paths, decisions, accounting, risks and next action.

Supply evidence paths rather than large generated reports. Retain necessary
primary source and clauses; token savings do not justify summaries that omit a
condition. Have workers open only their task's rows and relevant source ranges.
Keep detailed reasoning local; return decisions and evidence needed for integration.

## Keep one external run record

Reuse the external campaign ledger and code-health candidate template. Add a
small family-work section for baseline/patch identities, current mode, ownership,
dependency order, state and artifact paths. Do not create a permanent runtime
family registry from this derived view.

Use explicit states such as `lead`, `source_reviewed`,
`authored_unverified`, `queued_for_verification`, `accepted` and
`blocked`. Each transition records its reason and evidence path. Source review
cannot produce an accepted verdict. Unknown measurements remain unknown.

Record a compact resume entry after each coherent change: what changed, where the
diff is, source identity, remaining risk and the next concrete action. On resume
reread changed source and invalidate stale dependent evidence. Keep raw reports,
logs and downloaded data outside the source patch.

## Nonblocking asynchronous publication lane

When publication is authorized, push through a dedicated isolated publisher
checkout with a CPython 3.12 `.venv` running the real `.githooks/pre-push`
hooks so active development continues unblocked while pushes and CI run:

- Pin the exact candidate SHA (never a mutable `HEAD`).
- Allow at most 1 in-flight push per branch; never force-push.
- Track each candidate through explicit queue states: `locally committed` →
  `locally verified` → `queued for publication` → `push running` →
  `remote publication confirmed` → `CI running` → `CI passed` / `CI failed`.
- Leave the publisher checkout untouched by new edits until its in-flight push
  completes and remote publication is confirmed.

## Integrate without duplicate effort

Review the actual consumer diffs and shared-owner changes. Integrate in dependency
order and combine selector/generator obligations before freezing the candidate.
Keep one candidate under verification and one assembling next when normal
execution is authorized; never edit the tree being tested.

Cluster failures by cause and return one representative trace with the affected
selectors and exact log path. A shared-owner repair belongs to its writer.
Rerun only for a changed relevant input, incomplete run, diagnosed transient or
required gate; unchanged failure repetition does not add evidence.

Measure actual agent usage when available, context rereads, overlapping commands,
first-pass failures, queue age and authoring touches per consumer. Do not report
estimated token reduction as a measured result. Cleanup, publication and persistent
monitoring remain subject to the existing operations contract and current scope.
