"""Pure scheduling proposals for the card hub. No leases, seals or verdicts.

Pass resolve_config(...)["effective"] and an explicit snapshot. Handoff status
is a current ledger observation, not a projection. Only accepted_ids or accepted
handoffs discharge prerequisites. Use card counts per cycle, UTC timestamps and
seconds for durations (except fields whose names explicitly specify minutes).
One proposal per owner may be sealed now. Remaining IDs stay in the portfolio.
"""
from collections import defaultdict, deque
from copy import deepcopy
from datetime import date, datetime
import hashlib
import json
import math
import statistics
from pathlib import PurePosixPath


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _name(value, label):
    _require(isinstance(value, str) and value and value.strip() == value, label)
    return value


def _strings(values, label):
    _require(isinstance(values, list), label)
    for value in values:
        _name(value, label)
    _require(len(set(values)) == len(values), "duplicate " + label)
    return values


def _paths(values):
    claims = set()
    for path in _strings(values, "write_paths"):
        p = PurePosixPath(path)
        _require(p.parts and not p.is_absolute() and p.as_posix() == path
                 and ".." not in p.parts and not any(c in path for c in "\\:*?[]")
                 and not any(ord(c) < 32 or ord(c) == 127 for c in path)
                 and not any(part.endswith((".", " ")) for part in p.parts),
                 "noncanonical file claim")
        key = path.casefold()
        _require(not _overlap([key], claims), "overlapping file claims")
        claims.add(key)
    return claims


def _overlap(left, right):
    return any(a == b or a.startswith(b + "/") or b.startswith(a + "/")
               for a in left for b in right)


def _number(value, key, *, integer=False):
    valid = type(value) is int or (not integer and type(value) is float and math.isfinite(value))
    _require(valid and value >= 0, "invalid " + key)
    return value


def _rows(values, *, sealed):
    _require(isinstance(values, list), "expected a list")
    result = {}
    reserved = set()
    field = "batch_id" if sealed else "oracle_id"
    for row in values:
        _require(isinstance(row, dict), "invalid scheduling row")
        key = _name(row.get(field), field)
        _require(key not in result, "duplicate " + field)
        _name(row.get("owner"), "owner")
        _name(row.get("route"), "route")
        _paths(row.get("write_paths"))
        _number(row.get("age_minutes", 0), "age_minutes")
        _require(row.get("priority", "P3" if sealed else None) in ("P1", "P2", "P3"),
                 "invalid priority")
        for field_name in ("fixtures", "generated_owners", "hub_intents", "tests", "review"):
            _strings(row.get(field_name, []), field_name)
        for flag in ("repair", "prerequisite", "integrated", "family_complete"):
            _require(type(row.get(flag, False)) is bool, flag)
        requires = _strings(row.get("requires", []), "requires")
        if sealed:
            ids = _strings(row.get("oracle_ids"), "oracle_ids")
            _require(ids and reserved.isdisjoint(ids), "empty or overlapping sealed handoff")
            _require(key != "hub" and row.get("status") in
                     ("running", "ready", "frozen", "accepted", "held"), "invalid sealed handoff")
            reserved.update(ids)
        else:
            _require(key not in requires, "self prerequisite")
        result[key] = row
    return result


def _priorities(cards):
    # A lower-tier implementation needed by a higher-tier consumer inherits
    # that priority. Cycles stay pending until actual acceptance breaks them.
    rank = {key: row["priority"] for key, row in cards.items()}
    queue = deque(cards)
    while queue:
        key = queue.popleft()
        for upstream in cards[key].get("requires", []):
            if upstream in rank and rank[key] < rank[upstream]:
                rank[upstream] = rank[key]
                queue.append(upstream)
    return rank


def _time(value):
    if isinstance(value, str):
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        _require(moment.utcoffset() is not None, "timezone required")
        return moment.timestamp()
    return _number(value, "timestamp")


def _key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _union(rows, field):
    return sorted({v for row in rows for v in row.get(field, [])})


def _eligibility(snapshot, sealed):
    accepted = set(_strings(snapshot.get("accepted_ids", []), "accepted_ids"))
    held = set(_strings(snapshot.get("held_ids", []), "held_ids"))
    held.update(_union([r for r in sealed.values() if r["status"] == "held"], "oracle_ids"))
    reserved = set(_union(sealed.values(), "oracle_ids"))
    accepted.update(_union([r for r in sealed.values() if r["status"] == "accepted"], "oracle_ids"))
    rows = snapshot.get("cards")
    _require(isinstance(rows, list), "cards")
    eligible, excluded, seen = [], {}, set()
    for row in rows:
        _require(isinstance(row, dict), "card")
        key = _name(row.get("oracle_id"), "oracle_id")
        _require(key not in seen, "duplicate oracle_id")
        seen.add(key)
        kind = row.get("classification", "new")
        _require(kind in ("new", "repair", "complete", "held", "absent", "special", "unknown"), "classification")
        if key in held or kind == "held":
            held.add(key)
            kind = "held"
        elif key in reserved:
            kind = "sealed"
        elif key in accepted or kind == "complete":
            accepted.add(key)
            kind = "complete"
        elif row.get("eligible", True) is not True or row.get("source_qualified", True) is not True:
            kind = "unknown"
        if kind in ("new", "repair"):
            eligible.append(dict(row, repair=True) if kind == "repair" else row)
        else:
            excluded[key] = kind
    return _rows(eligible, sealed=False), accepted - held, held, excluded


def _portfolios(cards, accepted, proven, config, blocked):
    ranks = _priorities(cards)
    groups = defaultdict(list)
    for key in sorted(cards):
        row = cards[key]
        requires = tuple(sorted(row.get("requires", [])))
        missing = sorted(set(requires) - accepted)
        if missing:
            blocked[key] = {"reason": "prerequisites", "missing": missing}
            continue
        fixtures = tuple(sorted(row.get("fixtures", [])))
        owners = tuple(sorted(row.get("generated_owners", [])))
        groups[ranks[key], row["owner"], row["route"], requires, fixtures, owners].append(key)

    def order(k):
        row = cards[k]
        release = row.get("released_at")
        day = date.fromisoformat(release).toordinal() if release and ranks[k] == "P2" else 0
        return -day, not row.get("repair"), -row.get("age_minutes", 0), k

    plans = []
    for (priority, owner, route, requires, fixtures, owners), ids in groups.items():
        ids.sort(key=order)
        plans.append(dict(owner=owner, route=route, requires=list(requires), fixtures=list(fixtures),
                          generated_owners=list(owners), priority=priority, canary=route not in proven,
                          oracle_ids=ids[:config["owner_lookahead_ids"]]))
        for key in ids[config["owner_lookahead_ids"]:]:
            blocked[key] = {"reason": "lookahead"}
    return sorted(plans, key=lambda p: (p["priority"], order(p["oracle_ids"][0]), p["owner"]))


def _handoffs(cards, portfolios, sealed, config, slots, barrier, budget, blocked):
    occupied, claims, canaries = set(), set(), set()
    for batch in sealed.values():
        canaries.add(batch["route"])
        acknowledged = batch["status"] == "accepted" or (
            batch["status"] in ("ready", "frozen") and batch.get("integrated"))
        if not acknowledged:
            occupied.add(batch["owner"])
            claims.update(_paths(batch["write_paths"]))

    needed = set(_union(cards.values(), "requires"))
    proposals, roadmap, mapped = [], [], set()
    for p in portfolios:
        ids, owner, route = p["oracle_ids"], p["owner"], p["route"]
        target, limit = config["proven_batch_target"], config["proven_batch_max"]
        size = min(target, len(ids))
        if p["canary"]:
            size = config["canary_size"]
        elif len(ids) == target + 1:
            size = len(ids) if len(ids) <= limit else max(1, target - 1)

        reason = None
        prior_claims = {path.casefold() for batch in sealed.values() if batch["owner"] != owner
                        for path in batch["write_paths"]}
        if owner in mapped:
            reason = "next_portfolio"
        else:
            roadmap.append(p)
            mapped.add(owner)
            if owner in occupied:
                reason = "owner_busy"
            elif p["canary"] and route in canaries:
                reason = "await_route_qualification"
            elif len(proposals) >= slots or budget <= 0:
                reason = "capacity"
        selected, paths, branches = [], {}, set()
        if not reason:
            for key in ids:
                if len(selected) >= min(size, budget):
                    break
                row = cards[key]
                branch = row.get("mandatory_branch")
                if p["canary"] and selected and (not branch or branch in branches):
                    continue
                new = row["write_paths"]
                unique = {path.casefold() for path in new}
                if _overlap(unique, claims | prior_claims) or _overlap(unique - paths.keys(), paths):
                    blocked[key] = {"reason": "write_conflict"}
                    continue
                selected.append(key)
                branches.add(branch)
                for path in new:
                    paths.setdefault(path.casefold(), path)
            if selected:
                first = selected[0]
                singleton = ("unproved_route" if p["canary"] else "prerequisite" if first in needed
                             else "repair" if cards[first].get("repair") else "complete_family"
                             if cards[first].get("family_complete") else "wave" if barrier
                             else "age" if cards[first].get("age_minutes", 0) * 60 >=
                             config["ready_age_soft_limit_seconds"] else "policy" if target == 1 else None)
                if len(selected) == 1 and not singleton:
                    reason = "await_family"
                else:
                    predecessors = sorted(k for k, row in sealed.items()
                                          if row["owner"] == owner or _overlap(paths, _paths(row["write_paths"])))
                    proposals.append(dict(owner=owner, route=route, priority=p["priority"],
                                          kind="canary" if p["canary"] else "proven",
                                          oracle_ids=selected, requires=p["requires"],
                                          singleton_reason=singleton if len(selected) == 1 else None,
                                          hub_intents=_union([cards[i] for i in selected], "hub_intents"),
                                          write_paths=sorted(paths.values()), predecessors=predecessors))
                    budget -= len(selected)
                    occupied.add(owner)
                    claims.update(paths)
                    canaries.add(route)
        for key in ids:
            if key not in selected or reason:
                blocked.setdefault(key, {"reason": reason or "next_handoff"})
    for key, why in blocked.items():
        why.update(owner=cards[key]["owner"], next_action={
            "prerequisites": "qualify prerequisites", "write_conflict": "serialize claims",
            "await_family": "reconcile family or age", "capacity": "reassess capacity",
            "await_route_qualification": "verify canary",
        }.get(why["reason"], "reconcile owner handoff"))
    return roadmap, proposals


def _estimates(metrics, policy, now, unknowns):
    """Serial owner stages precede parallel test/review and hosted evidence."""
    samples = metrics.get("stage_samples", {})
    _require(isinstance(samples, dict), "stage_samples")
    stages = {}
    for stage in ("generation", "validation", "history", "tests", "review", "hosted"):
        values = samples.get(stage, [])
        _require(isinstance(values, list), stage)
        for value in values:
            _number(value, stage)
        if not values:
            unknowns.append(stage)
        stages[stage] = dict(samples=len(values), median=statistics.median(values) if values else None,
                             minimum=min(values, default=None), maximum=max(values, default=None))
    seconds = {k: v["median"] for k, v in stages.items()}
    fallback = policy.get("expected_critical_path_seconds")
    generation = seconds["generation"]
    if generation is None and "generation_minutes" in metrics:
        generation = _number(metrics["generation_minutes"], "generation_minutes") * 60
    seconds["generation"] = generation
    for k in ("review", "verification"):
        field = k + "_minutes"
        stage = "tests" if k == "verification" else k
        if seconds[stage] is None and field in metrics:
            seconds[stage] = _number(metrics[field], field) * 60
    observed = sum(seconds[k] or 0 for k in ("generation", "validation", "history", "hosted"))
    observed += max(seconds[k] or 0 for k in ("tests", "review"))
    complete = None not in seconds.values()
    critical = observed if complete else max(observed, fallback or 0)
    left = []
    if policy.get("deadline_utc"):
        left.append(_time(policy["deadline_utc"]) - now)
    if "minutes_left" in metrics:
        left.append(_number(metrics["minutes_left"], "minutes_left") * 60)
    reserve = policy["completion_reserve_seconds"]
    return dict(stages=stages, generation_mode=metrics.get("generation_mode", policy["generation_mode"]),
                generation_seconds=generation, expected_critical_path_seconds=critical,
                partial=not complete and fallback is None, completion_reserve_seconds=reserve,
                seconds_left=min(left, default=None))


def _admission(metrics, config, queued, aged, previous, estimates, unknowns, barrier):
    capacity = min(_number(metrics.get(k, config["cohort_target"]), k, integer=True)
                   for k in ("review_capacity", "verification_capacity"))
    cycles = _number(metrics.get("ready_service_cycles", queued / max(capacity, 1)), "ready_service_cycles")
    holds = []
    left = estimates["seconds_left"]
    reserve = estimates["expected_critical_path_seconds"] + estimates["completion_reserve_seconds"]
    if left is not None and (left <= reserve or estimates["partial"]):
        holds.append("deadline")
    for field in ("uncached_input_tokens", "output_tokens"):
        limit = config.get("max_" + field)
        if limit is None:
            continue
        if field not in metrics:
            unknowns.append(field)
            holds.append(field)
        elif _number(metrics[field], field, integer=True) >= limit:
            holds.append(field)
    for key in ("review_available", "native_available", "stable_inputs"):
        if metrics.get(key, True) is not True:
            holds.append(key)
    if config["runtime"].get("available") is not True:
        holds.append("unqualified_runtime")
    if not capacity or (not barrier and (cycles >= config["ready_service_high_cycles"] or aged)):
        holds.append("queue")

    # Never advance a streak or staffing target just because the hub polled twice.
    sample = metrics.get("observation_id")
    fresh = sample is not None and sample != previous.get("observation_id")
    stable = _number(previous.get("stable", 0), "stable", integer=True)
    if holds or cycles > config["ready_service_low_cycles"]:
        stable = 0
    elif fresh:
        stable = min(2, stable + 1)
    if not holds and previous.get("paused") and stable < 2:
        holds.append("hysteresis")
    initial = config["initial_authors"]
    target = min(config["author_cap"], _number(previous.get("target", initial), "target", integer=True))
    clean = _number(metrics.get("clean_handoffs", 0), "clean_handoffs", integer=True)
    if fresh and not holds and clean and all(metrics.get(k) is True for k in
            ("qualified", "first_pass_improved", "stable_inputs", "downstream_draining")):
        target = min(config["author_cap"], target + 1)
    state = dict(observation_id=sample, stable=stable, paused=bool(holds), target=target)
    return state, capacity, cycles, holds


def _arrival(snapshot, config, rows, sealed, estimates, now, oldest, previous):
    """Only a named in-flight compatible handoff can justify waiting."""
    arrival = snapshot.get("arrival")
    if not arrival or not config["coalesce_in_successor"]:
        return None
    _require(isinstance(arrival, dict), "arrival")
    worker = sealed.get(arrival.get("batch_id"))
    key = arrival.get("compatible_key")
    if (not worker or worker["status"] != "running" or not key
            or worker.get("compatible_key") != key or worker.get("kind") == "canary"
            or any(row.get("compatible_key") != key for row in rows)):
        return None
    due = _time(arrival.get("eta"))
    expires = min(_time(arrival.get("expires_at")), oldest + config["idle_coalesce_max_seconds"],
                  oldest + config["ready_age_soft_limit_seconds"], due)
    if previous.get("arrival_id") == worker["batch_id"]:
        expires = min(previous["expires_at"], expires)
    gain = _number(arrival.get("incremental_ids"), "incremental_ids", integer=True)
    extra = _number(arrival.get("extra_cost_seconds"), "extra_cost_seconds")
    total = sum(len(r["oracle_ids"]) for r in rows)
    saved = (estimates["generation_seconds"] or 0) * gain / (total + gain)
    left = estimates["seconds_left"]
    if (not now < due <= expires or not 0 < gain <= len(worker["oracle_ids"])
            or saved <= due - now + extra or estimates["generation_mode"] in ("cached", "history_only")
            or left is not None and left <= estimates["expected_critical_path_seconds"]
            + estimates["completion_reserve_seconds"] + due - now + extra):
        return None
    return dict(arrival_id=worker["batch_id"], expires_at=expires)


def _owner_action(generation, stable, unknowns):
    """Describe the next evidence obligation. A cache hint is never proof."""
    source = _name(generation.get("source"), "generation.source")
    owners = generation.get("owners")
    _require(isinstance(owners, list) and owners, "generation.owners")
    lookup = {}
    for row in owners:
        _require(isinstance(row, dict), "owner")
        name = _name(row.get("owner"), "owner")
        _require(name not in lookup, "duplicate owner")
        _name(row.get("key"), "owner key")
        _name(row.get("evidence_ref"), "owner evidence")
        _strings(row.get("requires", []), "owner dependencies")
        _require(row.get("status") in ("running", "cached", "missing", "current",
                                       "unknown", "stale_envelope", "failed"), "owner status")
        lookup[name] = row

    def action(kind, reason, owner=None):
        evidence = [owner["evidence_ref"]] if owner else [r["evidence_ref"] for r in owners]
        return dict(kind=kind, reason=reason, source=source, evidence_refs=evidence,
                    owner=owner["owner"] if owner else None, owner_key=owner["key"] if owner else None)

    for row in owners:
        if row["status"] == "running":
            return action("WAIT_FOR_EXISTING_OWNER", "attach to active producer", row)
    if not stable:
        unknowns.append("unstable source")
        return None
    for row in owners:
        if row["status"] == "failed":
            unknowns.append("explicit terminated retry required for " + row["owner"])
            return None
    for row in owners:
        status = row["status"]
        if status == "current":
            continue
        if any(lookup.get(key, {}).get("status") != "current" for key in row.get("requires", [])):
            continue
        if status == "missing":
            return action("GENERATE_MISSING_OWNER", row.get("reason") or "missing owner payload", row)
        if status == "stale_envelope":
            return action("REFRESH_SOURCE_ENVELOPES", "revalidate payload and issue current receipt", row)
        return action("VALIDATE_OR_RESTORE_OWNER", "verify exact cache inputs and outputs", row)
    if any(r["status"] != "current" for r in owners):
        unknowns.append("missing or cyclic owner prerequisites")
        return None
    for field, kind, reason in (
        ("history_ref", "REFRESH_HISTORY", "manual history and full comparison"),
        ("envelopes_ref", "REFRESH_SOURCE_ENVELOPES", "revalidate for final source"),
        ("assembly_ref", "ASSEMBLE", "refresh scheduler and check assembled outputs"),
    ):
        if not generation.get(field):
            return action(kind, reason)
    result = action("READY_FOR_FINAL_GATE", "require exact final-source checks and independent review")
    result["evidence_refs"].extend(generation[k] for k in ("history_ref", "envelopes_ref", "assembly_ref"))
    return result


def _epoch(snapshot, config, now, sealed, barrier, incomplete, estimates, previous, state, holds, capacity):
    def started(row):
        return (_time(row["ready_since"]) if "ready_since" in row
                else now - row.get("age_minutes", 0) * 60)

    ready = [row for row in sealed.values() if row["status"] == "ready"]
    ready.sort(key=lambda row: (not row.get("prerequisite"), not row.get("repair"),
                                started(row), row.get("priority", "P3"), row["batch_id"]))
    if barrier:
        ready.extend(row for row in sealed.values() if row["status"] == "accepted")
    elif ready:
        first = ready[0]
        ready = [row for row in ready if row is first or (
            row.get("compatible_key") == first.get("compatible_key")
            and "canary" not in (first.get("kind"), row.get("kind")))]
    oldest = min(map(started, ready), default=now)
    age = now - oldest
    expired = age >= config["ready_age_soft_limit_seconds"]
    count = sum(len(r["oracle_ids"]) for r in ready)
    active = (snapshot.get("active_epoch") or snapshot.get("generation") or snapshot.get("frozen_cohort")
              or any(row["status"] == "frozen" for row in sealed.values()))
    if active:
        reason = "active"
    elif barrier and incomplete:
        reason = "incomplete_wave"
    elif not ready:
        reason = "empty"
    elif not capacity:
        reason = "capacity"
    elif "stable_inputs" in holds:
        reason = "unstable_inputs"
    elif barrier:
        reason = "complete_wave"
    elif any(row.get("prerequisite") for row in ready):
        reason = "prerequisite"
    elif any(row.get("repair") for row in ready):
        reason = "repair"
    elif ready[0].get("kind") == "canary":
        reason = "canary"
    elif expired:
        reason = "age"
    elif "deadline" in holds:
        reason = "deadline"
    elif not snapshot.get("metrics", {}).get("clean_handoffs") and not snapshot.get("accepted_ids"):
        reason = "first_delivery"
    elif count >= config["cohort_target"] or "queue" in holds:
        reason = "target"
    else:
        arrival = _arrival(snapshot, config, ready, sealed, estimates, now, oldest, previous)
        if arrival:
            state.update(arrival)
        reason = "coalesce" if arrival else "no_compatible_arrival"

    waiting = reason in ("active", "empty", "incomplete_wave", "unstable_inputs", "coalesce", "capacity")
    if waiting and expired and ready:
        state["age_exception"] = dict(reason=config.get("ready_age_override_reason") or reason,
                                      owner="hub", reassess_at=now + config["progress_interval_seconds"])
    selected, included = [], 0
    if not waiting:
        for row in ready:
            size = len(row["oracle_ids"])
            if not barrier and selected and included + size > capacity:
                continue
            selected.append(row)
            included += size
    obligations = {k: _union(selected, k) for k in ("tests", "review", "fixtures", "generated_owners")}
    return dict(action="observe" if active else "wait" if waiting else "assemble",
                reason=reason, batch_ids=[r["batch_id"] for r in selected],
                card_count=included, obligations=obligations)


def plan_next(snapshot, effective_policy, now, *, factory_author=False):
    """Use a UTC timestamp and feed the previous returned state into prior_state.

    The leased writer still checks actual authority, evidence and reservations.
    The action keys only suppress repeated scheduling recommendations.
    """
    _require(isinstance(snapshot, dict) and isinstance(effective_policy, dict), "expected mappings")
    now = _time(now)
    config = effective_policy
    metrics = snapshot.get("metrics", {})
    prior = snapshot.get("prior_state", {})
    _require(isinstance(metrics, dict) and isinstance(prior, dict), "metrics or prior_state")
    for field in ("whole_wave", "final_wave", "hosted_active"):
        _require(type(snapshot.get(field, False)) is bool, field)
    original = snapshot.get("handoffs", [])
    sealed = _rows(original, sealed=True)
    cards, accepted, held, excluded = _eligibility(snapshot, sealed)
    proven = set(_strings(snapshot.get("proven_routes", []), "proven_routes"))
    barrier = bool(snapshot.get("whole_wave") or snapshot.get("final_wave"))
    needed = (set(_union(cards.values(), "requires")) | set(_union(original, "requires"))) - accepted
    # Keep historical seals untouched, including failed or blocked batches.
    current = {}
    for key, batch in sealed.items():
        row = dict(batch)
        if held.intersection(batch["oracle_ids"]) or set(batch.get("requires", [])) - accepted:
            row["status"] = "held"
        if needed.intersection(batch["oracle_ids"]):
            row["prerequisite"] = True
        current[key] = row
    running = [r for r in original if r["status"] == "running"]
    ready = [r for r in current.values() if r["status"] == "ready"]
    queued = sum(len(r["oracle_ids"]) for r in ready)
    aged = any((now - _time(r["ready_since"]) if "ready_since" in r
                else r.get("age_minutes", 0) * 60) >= config["ready_age_soft_limit_seconds"]
               for r in ready)
    unknowns = []
    estimates = _estimates(metrics, config, now, unknowns)
    state, capacity, cycles, holds = _admission(metrics, config, queued, aged, prior,
                                               estimates, unknowns, barrier)
    if factory_author:
        # The factory already resolved staffing and checked forecast load.
        # A previous target must not silently cap a subsequent author ramp.
        state["target"] = min(config["initial_authors"], config["author_cap"])
    active = max(len(running), config["author_cap"] - config["available_authors"])
    slots = 0 if holds else max(0, min(config["available_authors"], state["target"] - active))
    outstanding = queued + sum(len(r["oracle_ids"]) for r in running)
    # Ready queue pressure still applies through _admission. In factory mode
    # running assignments consume author slots, not the next verification cycle.
    budget = len(cards) if barrier or factory_author else max(0, capacity - outstanding)
    blocked = {}
    portfolios = _portfolios(cards, accepted, proven, config, blocked)
    roadmap, proposals = _handoffs(cards, portfolios, sealed, config, slots, barrier, budget, blocked)
    incomplete = bool(cards or held or any(r["status"] not in ("accepted", "ready") for r in current.values()))
    epoch = _epoch(snapshot, config, now, current, barrier, incomplete, estimates, prior, state, holds, capacity)
    cohort = dict(active=snapshot.get("frozen_cohort"), proposal=epoch["batch_ids"].copy(),
                  whole_wave=barrier, freeze_after_generation=epoch["action"] == "assemble")
    age = _number(metrics.get("publication_age_minutes", 0), "publication_age_minutes")
    due = age >= config["publication_interval_minutes"] or "deadline" in holds or snapshot.get("final_wave", False)
    publishable = snapshot.get("publishable_cohort")
    review = due and publishable and not snapshot.get("hosted_active")
    publication = dict(action="review" if review else "wait", eligible_cohort=publishable, due=due)
    plan = dict(portfolios=roadmap, handoffs=proposals, preserved_handoffs=deepcopy(original),
                excluded=excluded, deferred=blocked, generation_epoch=epoch, frozen_cohort=cohort,
                publication=publication, capacity=dict(target_authors=state["target"], active_authors=active,
                    open_slots=slots, queued_cards=queued, cycle_cards=capacity, ready_cycles=cycles,
                    backpressure=bool(holds), deadline_flush="deadline" in holds))

    actions = [dict(kind="PROPOSE_HANDOFF", reason=p["singleton_reason"] or p["kind"], handoff=p)
               for p in proposals]
    for row in ready:
        if not row.get("integrated") and "stable_inputs" not in holds:
            actions.append(dict(kind="INTEGRATE_HANDOFF", reason="ready successor input",
                                batch_id=row["batch_id"]))
    if snapshot.get("generation"):
        _require(isinstance(snapshot["generation"], dict), "generation")
        generation = snapshot["generation"]
        same_source = "source" not in snapshot or generation.get("source") == snapshot["source"]
        owner = _owner_action(generation, same_source and "stable_inputs" not in holds, unknowns)
        if not same_source:
            unknowns.append("generation belongs to another source")
        active_producers = _number(metrics.get("active_heavy_producers", 0), "active producers", integer=True)
        if (owner and owner["kind"] == "GENERATE_MISSING_OWNER"
                and active_producers >= config["max_heavy_producers"]):
            holds.append("producer_capacity")
        elif owner:
            actions.append(owner)
    elif epoch["action"] == "assemble":
        actions.append(dict(kind="ASSEMBLE", reason=epoch["reason"], batch_ids=epoch["batch_ids"],
                            obligations=epoch["obligations"], evidence_refs=epoch["batch_ids"].copy()))
    if review:
        actions.append(dict(kind="REVIEW_PUBLICATION", reason="checkpoint due", cohort=publishable))

    keys = set(_strings(prior.get("action_keys", []), "action_keys"))
    result = []
    for action in actions:
        identity = {k: v for k, v in action.items() if k != "reason"}
        key = _key([snapshot.get("source"), identity])
        if key not in keys:
            result.append(dict(action, key=key))
            keys.add(key)
    state["action_keys"] = sorted(keys)
    return dict(actions=result, reasons=holds + [epoch["reason"]], estimates=estimates,
                unknowns=unknowns, state=state, plan=plan)


def plan_campaign(request, config):
    """Compatibility view for consumers that only display advisory portfolios."""
    return plan_next(request, config, request.get("now", 0))["plan"]
