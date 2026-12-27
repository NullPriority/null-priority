"""Pure scout proposals. Recompute on acceptance, holds or route qualification.

Supply a single source snapshot of campaign_planner cards, including protected
canaries, explicit eligible and source_qualified flags and optional packet data.
Only the controller can establish accepted IDs, proven routes and live authority.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import date

import campaign_planner as legacy
from campaign_guard import sha
from leases import paths


def _names(values, label):
    if isinstance(values, (set, frozenset, tuple)):
        values = list(values)
    return set(legacy._strings(values, label))


def _snapshot(cards, protected, accepted):
    legacy._require(isinstance(cards, list), "cards")
    rows = deepcopy(cards)
    sources = set()
    for row in rows:
        legacy._require(isinstance(row, dict), "card")
        qualified = row.get("source_qualified") is True
        if qualified:
            sha(row.get("source"), 40, "source")
            sources.add(row["source"])
        elif row.get("classification") == "complete":
            row["classification"] = "unknown"
        row["eligible"] = qualified and row.get("eligible") is True
    legacy._require(len(sources) <= 1, "mixed sources")
    snapshot = dict(cards=rows, held_ids=list(protected), accepted_ids=list(accepted))
    ready, done, _, excluded = legacy._eligibility(snapshot, {})
    keys = set(ready) | set(excluded) | protected | accepted
    legacy._require(len(keys) == len({k.casefold() for k in keys}), "ambiguous Oracle IDs")
    return {r["oracle_id"]: r for r in rows}, ready, done, excluded


def _groups(cards, accepted):
    ranks = legacy._priorities(cards)
    waiting = defaultdict(list)
    for key, row in cards.items():
        for dependency in set(row.get("requires", [])) - accepted:
            waiting[dependency].append(key)

    def order(key):
        row = cards[key]
        release = row.get("released_at")
        day = date.fromisoformat(release).toordinal() if release and ranks[key] == "P2" else 0
        rank = legacy._number(row.get("rank", 2**63), "rank", integer=True)
        return (ranks[key], not (key in waiting or row.get("prerequisite")), -day,
                rank, not row.get("repair"), -row.get("age_minutes", 0), key)

    groups = defaultdict(list)
    sequence = {key: i for i, key in enumerate(sorted(cards, key=order))}
    for key in sequence:
        row = cards[key]
        requires = tuple(sorted(row.get("requires", [])))
        if set(requires) - accepted:
            continue
        prerequisite = key in waiting or row.get("prerequisite", False)
        repair = row.get("repair", False)
        default = "prerequisite" if prerequisite else "repair" if repair else "default"
        queue = legacy._name(row.get("queue", default), "queue")
        scope = (int(ranks[key][1]), row["owner"], row["route"], queue, prerequisite,
                 repair, requires, tuple(sorted(row.get("fixtures", []))),
                 tuple(sorted(row.get("generated_owners", []))))
        groups[scope].append(key)
    return groups, waiting, ranks, sequence


def _blockers(rows, waiting, ranks, excluded):
    for key in sorted(waiting.keys() | excluded.keys()):
        row = rows.get(key, {})
        reason = excluded.get(key, "prerequisite")
        if reason == "complete":
            continue
        ids = sorted(waiting.get(key, []))
        priority = ranks.get(key, row.get("priority", "P3"))
        legacy._require(priority in ("P1", "P2", "P3"), "invalid priority")
        priority = min([priority] + [ranks[i] for i in ids])
        owner = row.get("owner") or "scout"
        if key not in rows:
            action = "map prerequisite and identify its owner"
        elif key in excluded:
            action = "reconcile eligibility and existing claims"
        else:
            action = "qualify and accept representative before releasing dependents"
        yield dict(id=key, ids=ids or [key], owner=owner, priority=int(priority[1]),
                   reason=reason, next_action=action, estimated_minutes=row.get("estimated_minutes"))


def _checkpoints(rows, size):
    # Balance the tail (e.g. 11 -> 6 + 5), retaining short complete families.
    count = min(max(1, len(rows) // 5), (len(rows) + size - 1) // size)
    width, extra = divmod(len(rows), count)
    start = 0
    for index in range(count):
        stop = start + width + (index < extra)
        batch = rows[start:stop]
        writes = legacy._union(batch, "write_paths")
        paths(writes)
        yield dict(ids=[row["oracle_id"] for row in batch], writes=writes)
        start = stop


def prepare(cards, proven_routes, protected_ids, policy, *, accepted_ids=()):
    """Return ordered candidates and one unblock action per missing prerequisite.

    Pass hub-confirmed accepted_ids or source-qualified complete rows. Protected
    IDs override completion. A plan, attempted checkpoint or elapsed time cannot
    discharge a prerequisite.
    """
    target, size = policy["portfolio_size"], policy["checkpoint_size"]
    for value in (target, size):
        legacy._require(type(value) is int and value > 0, "invalid portfolio or checkpoint size")
    proven = _names(proven_routes, "proven_routes")
    protected = _names(protected_ids, "protected_ids")
    rows, ready, accepted, excluded = _snapshot(cards, protected, _names(accepted_ids, "accepted_ids"))
    groups, waiting, ranks, sequence = _groups(ready, accepted)
    blockers = list(_blockers(rows, waiting, ranks, excluded))
    canaries = {rows[key]["route"]: key for key in sorted(excluded)
                if excluded[key] in ("held", "complete") and rows[key].get("route")}
    portfolios = []
    for scope, ids in groups.items():
        priority, owner, route, queue, prerequisite, repair, requires, fixtures, generated = scope
        canary = route not in proven
        if canary:
            first = canaries.setdefault(route, ids[0])
            deferred = [key for key in ids if key != first]
            if deferred:
                blockers.append(dict(id=first, ids=deferred, owner=rows[first].get("owner") or "scout",
                                     priority=priority, reason="await_route_qualification",
                                     next_action="verify and independently accept canary"))
            ids = [first] if first in ids else []
        for start in range(0, len(ids), target):
            chunk = ids[start:start + target]
            packet = [ready[key] for key in chunk]
            checkpoints = list(_checkpoints(packet, size))
            source = packet[0]["source"]
            identity = legacy._key([source, owner, route, checkpoints])
            portfolios.append(dict(
                id=identity, owner=owner, route=route, priority=priority, queue=queue,
                prerequisite=prerequisite, repair=repair, source=source, canary=canary,
                oracle_ids=chunk, cards=packet, checkpoints=checkpoints, requires=list(requires),
                fixtures=list(fixtures), generated_owners=list(generated),
                size_reason="canary" if canary else "target" if len(chunk) == target else "family_tail",
            ))
    portfolios.sort(key=lambda p: sequence[p["oracle_ids"][0]])
    return dict(portfolios=portfolios, blockers=sorted(blockers, key=lambda b: (b["priority"], b["id"])))
