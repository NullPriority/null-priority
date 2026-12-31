"""Transactional selection for a single externally authorized coordinator.

tick(..., events=...) reconciles and reserves in one transaction. The caller
invokes native tools after commit. Supply hub-qualified portfolios, controller
identity, capacity observations and optionally support jobs [{role, id,
priority, heavy?}], external live counts by role, native_limit, can_continue,
parent_id and sources {lease_key: qualified SHA} for later checkpoints.
Live ticks require admissible {portfolio_id: index or list of indices}
and held_ids. Only the controller may supply verified_predecessors
{lease_key: sealed SHA}, after checking ancestry against sources in this tick.
A halt blocks new requests, never native observations.
Live ticks recycle completed authors after a verified clean final handoff.
This journal release says nothing about test results or acceptance.

poll is one bounded pass for an adapter with native access. A tool-only
coordinator uses tick, observe and a bounded native wait instead. Never
resend a journaled request on restart. Unobserved requests remain fenced.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256

from capacity import assess
from leases import LeaseBook, LeaseConflict
from runtime import context, transition


_ROLES = ("author", "scout", "tester", "consolidator", "certifier")
_FINISHED = {"completed", "released", "rejected"}
_PRESTART = {"spawn_requested", "continued", "admitted", "uncertain"}


def _start_deadlines(rows, now, interval):
    """Bound the next wait by actual pending starts, including after restart."""
    pending, missed = {}, {}
    timeout = interval
    current = datetime.fromisoformat(now)
    for row in rows:
        runtime = row["runtime"]
        if row["role"] != "author" or runtime["kind"] not in _PRESTART:
            continue
        deadline = datetime.fromisoformat(runtime["requested_at"]) + timedelta(seconds=interval)
        seconds = (deadline - current).total_seconds()
        pending[row["key"]] = deadline.isoformat()
        if seconds <= 0:
            # Reconcile promptly while there is still no observed outcome.
            timeout = min(timeout, 5)
            missed[row["key"]] = dict(lane=row["lane"], portfolio=row["portfolio"]["id"],
                                      kind=runtime["kind"], overdue_seconds=-seconds)
        else:
            timeout = min(timeout, seconds)
    return dict(start_deadlines=pending, missed_starts=missed, next_poll_seconds=timeout)


def _record(state, row, event):
    if not transition(row["runtime"], event):
        return False
    kind = event["kind"]
    for other in state["requests"].values():
        if other is row:
            continue
        prior = other["runtime"]
        if kind == "started" and event["invocation_id"] == prior.get("invocation_id"):
            raise ValueError("invocation already assigned")
        if kind == "admitted" and prior.get("agent_id") == event["agent_id"]:
            if prior["kind"] not in _FINISHED or other["lane"] != row["lane"]:
                raise ValueError("native agent already assigned")
            if not row.get("predecessor"):
                raise ValueError("spawn reused an existing native identity")

    ids = []
    if kind == "started":
        requested = datetime.fromisoformat(row["runtime"]["requested_at"])
        row["start_delay_seconds"] = (datetime.fromisoformat(event["at"]) - requested).total_seconds()
    if kind == "rejected":
        row["rejected"] = True
    if kind == "released" and row.get("rejected"):
        receipt = event.get("receipt", {})
        if (not isinstance(receipt, dict) or set(receipt) != {"key", "rejected"}
                or receipt["key"] != event["key"] or not isinstance(receipt["rejected"], str)
                or not receipt["rejected"].strip()):
            raise ValueError("need verified pre-start rejection for this request")
    if row["role"] == "author":
        book = LeaseBook(state["leases"])
        key = row["lease_key"]
        ids = row["portfolio"]["checkpoints"][row["index"]]["ids"]
        if kind in {"checkpoint", "completed"} and "receipt" in event:
            book.acknowledge(key, event["receipt"])
        if kind == "released":
            if row.get("rejected") and key != event["key"]:
                # A rejected successor cannot release the original owner's work.
                row["retry"] = True
            else:
                receipt = event.get("receipt", {})
                if ("rejected" in receipt) != bool(row.get("rejected")):
                    raise ValueError("release does not match native outcome")
                book.release(key, receipt)
    state.setdefault("events", []).append({**event, "ids": ids})
    return True


def _observe(state, event):
    if event["kind"] in {"continued", "spawn_requested"}:
        raise ValueError("requests are issued by tick only")
    row = state.get("requests", {}).get(event["key"])
    if row is None:
        raise ValueError("unknown request")
    return _record(state, row, event)


def _sync(state, events, now):
    observed = set()
    for event in events:
        _observe(state, event)
        observed.add(event["key"])
    pending = [key for key, row in state.get("requests", {}).items()
               if row["runtime"]["kind"] not in _FINISHED and key not in observed]
    state["reconciliation"] = {"at": now, "unobserved": pending}
    return pending


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected nonnegative capacity")
    return value


def _available(policy, capacity, obs, live):
    limits = {role: capacity.get(role + "s", policy[role + "s"]) for role in _ROLES}
    counts = Counter(row["role"] for row in live)
    for role, count in obs.get("external", {}).items():
        if role not in limits:
            raise ValueError("unknown external role")
        counts[role] += _count(count)
    total = min(capacity["children"], policy["max_children"])
    native = obs.get("native_limit", policy.get("native_limit"))
    if native is not None:
        total = min(total, _count(native))
    free = max(0, total - counts.total())
    if native is None:
        # Probe one at a time until there is positive admission evidence.
        pending = {"spawn_requested", "continued", "uncertain"}
        free = min(free, int(not any(r["runtime"]["kind"] in pending for r in live)))
    limit = "local_resource" if capacity["max_add"] < free else "native_limit"
    free = min(free, capacity["max_add"])
    if obs.get("halt", False) is not False or not capacity["threads_allowed"]:
        free = 0
    return free, {role: max(0, limits[role] - counts[role]) for role in limits}, limit


def _compatible(prior, job, obs, policy):
    previous = prior["runtime"]
    return (prior["portfolio"]["route"] == job["route"]
            and obs.get("can_continue") is True and previous.get("agent_id")
            and not previous.get("ended") and not prior.get("rejected")
            and previous.get("parent_id") == obs.get("parent_id")
            and all(not obs.get("requested_" + k) or obs["requested_" + k] == previous.get(k)
                    for k in ("model", "effort"))
            and not context(previous.get("usage") or {}, policy)["rotate"])


def _idle_author(latest, job, obs, policy):
    idle = [row for row in latest.values() if row["role"] == "author"
            and row["runtime"]["kind"] == "released" and not row.get("retry")]
    return next((r for r in idle if _compatible(r, job, obs, policy)), idle[0] if idle else None)


def _request(state, obs, policy, now, job, role, lane, index, source, prior):
    requests = state["requests"]
    number = len(requests) + 1
    key = sha256(f"{obs['controller']}:{number}:{role}:{job['id']}:{index}".encode()).hexdigest()
    action = dict(key=key, role=role, lane=lane, portfolio=job["id"], index=index,
                  source=source, lease_key=prior["lease_key"] if index else key)
    previous = prior["runtime"] if prior else {}
    settings = {k: job.get(k, obs.get(k)) if role != "author" else obs.get(k)
                for k in ("requested_model", "requested_effort")}
    reuse = prior is not None and _compatible(prior, job, obs, policy)
    if reuse:
        action.update(predecessor=prior["key"], agent_id=previous["agent_id"],
                      agent_path=previous["agent_path"])
    else:
        action["agent_path"] = f"/root/{lane}_{number}"
    row = {**action, "portfolio": deepcopy(job), "runtime": {}, "number": number}
    if role == "author" and not index:
        LeaseBook(state["leases"]).reserve(job, lane, key)
    requests[key] = row
    event = dict(action, kind="continued" if reuse else "spawn_requested",
                 controller_id=obs["controller"], at=now)
    event.update({k: v for k, v in dict(settings, parent_id=obs.get("parent_id")).items() if v})
    _record(state, row, event)
    return dict(action, kind="continue" if reuse else "spawn")


def _held(obs, ids):
    if obs.get("live") or "held_ids" in obs:
        held = obs.get("held_ids")
        if not isinstance(held, list) or not all(isinstance(i, str) and i.strip() for i in held):
            return "missing current holds"
        if set(map(str.casefold, ids)).intersection(map(str.casefold, held)):
            return "held checkpoint"
    return None


def _retire_clean(state, latest, book, obs, now):
    """Reapply the exact hub-verified final seal through the ordinary release gate."""
    if obs.get("live") is not True or obs.get("halt", False) is not False:
        return
    for row in latest.values():
        if (row["role"] != "author" or row["runtime"]["kind"] != "completed"
                or row["runtime"]["controller_id"] != obs["controller"]):
            continue
        claim = book.claims[row["lease_key"]]
        steps = claim["portfolio"]["checkpoints"]
        if (claim["index"] != row["index"] or row["index"] != len(steps) - 1
                or len(claim["seals"]) != len(steps) or claim["unresolved"]
                or _held(obs, (oid for step in steps for oid in step["ids"]))):
            continue
        _record(state, row, dict(kind="released", key=row["key"], lane=row["lane"], role="author",
                                 at=now, observation_source="hub", receipt=claim["seals"][-1]))


def _admission_block(obs, job, index):
    if obs.get("live") or "admissible" in obs:
        approved = obs.get("admissible", {})
        entries = approved.get(job["id"]) if isinstance(approved, dict) else None
        indices = entries if isinstance(entries, list) else [entries]
        if not any(type(i) is int and i == index for i in indices):
            return "missing checkpoint approval"
    return _held(obs, job["checkpoints"][index]["ids"])


def _select(state, policy, obs, portfolios, now):
    if not isinstance(obs.get("controller"), str) or not obs["controller"].strip():
        raise ValueError("controller identity required")
    rows = sorted(state.setdefault("requests", {}).values(), key=lambda row: row["number"])
    live = [row for row in rows if row["runtime"]["kind"] not in _FINISHED]
    latest = {row["lane"]: row for row in rows}
    book = LeaseBook(state.setdefault("leases", {}))
    _retire_clean(state, latest, book, obs, now)
    counts = Counter(c["portfolio"].get("queue", "default") for c in book.claims.values())
    queues = deepcopy(obs.get("queues", {}))
    for name, data in queues.items():
        data["active_authors"] = max(counts[name], _count(data.get("active_authors", 0)))
    sample = dict(obs, queues=queues)
    for role in ("scout", "tester"):
        occupied = sum(row["role"] == role for row in live)
        occupied += _count(obs.get("external", {}).get(role, 0))
        reserved = "reserved_" + role + "s"
        sample[reserved] = max(occupied, _count(obs.get(reserved, 0)))
    capacity = assess(policy, sample, state.get("capacity", {}))
    state["capacity"] = capacity
    openings = capacity["openings"].copy()
    heavy = capacity["heavy_slots"]
    free, slots, limit = _available(policy, capacity, obs, live)
    actions, blocked = [], {}
    reasons = set()
    candidates = []
    for row in latest.values():
        if row["role"] == "author" and (row["runtime"]["kind"] == "completed" or row.get("retry")):
            candidates.append((row["portfolio"], row))
    for job in portfolios:
        if job.get("role", "author") != "author":
            raise ValueError("invalid portfolio role")
        candidates.append((job, None))
    for job in obs.get("support", []):
        if job["role"] not in _ROLES[1:]:
            raise ValueError("invalid support role")
        candidates.append((job, None))
    canaries = {row["portfolio"]["route"] for row in rows if row["portfolio"].get("canary")
                and not (row.get("rejected") and row["runtime"]["kind"] == "released")}
    assigned = {(row["role"], row["portfolio"]["id"]) for row in rows
                if row["runtime"]["kind"] != "released" or not row.get("rejected")}
    eligible, remaining = set(), set()
    assignable = 0

    def order(candidate):
        job, prior = candidate
        author = job.get("role", "author") == "author"
        compatible = author and any(row["role"] == "author" and row["runtime"]["kind"] == "released"
                                    and _compatible(row, job, obs, policy) for row in latest.values())
        return not author and not job.get("prerequisite"), prior is None, job["priority"], not compatible

    for job, prior in sorted(candidates, key=order):
        role, name = job.get("role", "author"), job["id"]
        if prior is None and (role, name) in assigned:
            continue
        index, source = 0, job.get("source")
        if job.get("heavy") and not heavy:
            blocked[name] = ["heavy"]
            if role == "author":
                reasons.add("local_resource")
            continue
        if role == "author":
            queue = job.get("queue", "default")
            if not capacity["author_allowed"] or queue not in capacity["known"]:
                reasons.add("local_resource")
                blocked[name] = ["host or unobserved queue"]
                continue
            if prior:
                index = prior["index"] + int(not prior.get("retry"))
                if index >= len(job["checkpoints"]):
                    blocked[name] = ["awaiting clean final handoff or release"]
                    continue  # final release requires explicit durable evidence
                key = prior["lease_key"]
                source = obs.get("sources", {}).get(key)
                predecessor = obs.get("verified_predecessors", {}).get(key)
                if (not book.qualified(key, index, source, predecessor)
                        or prior.get("retry") and source != book.claims[key]["source"]):
                    blocked[name] = ["unqualified successor"]
                    continue
            else:
                if queue in capacity["paused"] or not openings[queue]:
                    reasons.add("downstream_saturation")
                    blocked[name] = ["paused queue"]
                    continue
                if job.get("canary") and job["route"] in canaries:
                    blocked[name] = ["existing canary"]
                    continue
                conflicts = book.conflicts(job)
                if conflicts:
                    blocked[name] = conflicts
                    continue
            reason = _admission_block(obs, job, index)
            if reason:
                blocked[name] = [reason]
                continue
            if len(actions) >= free or not slots[role]:
                remaining.add(name)
                eligible.update(i for cp in job["checkpoints"][index:] for i in cp["ids"])
                continue
        if len(actions) >= free or not slots[role]:
            continue
        if prior:
            lane = prior["lane"]
            if not prior.get("retry"):
                try:
                    book.advance(prior["lease_key"], index, source, predecessor)
                except LeaseConflict as exc:
                    blocked[name] = [str(exc)]
                    continue
        else:
            prior = _idle_author(latest, job, obs, policy) if role == "author" else None
            lane = prior["lane"] if prior else f"{role}_{len(state['requests']) + 1}"
            if role == "author":
                openings[queue] -= 1
        if role == "author":
            assignable += 1
            eligible.update(i for cp in job["checkpoints"][index:] for i in cp["ids"])
        action = _request(state, obs, policy, now, job, role, lane, index, source, prior)
        actions.append(action)
        if job.get("heavy"):
            heavy -= 1
        assigned.add((role, name))
        latest[lane] = state["requests"][action["key"]]
        slots[role] -= 1
        if job.get("canary"):
            canaries.add(job["route"])
    deadlines = _start_deadlines(state["requests"].values(), now, policy["refill_seconds"])
    reason = "scheduler_delay" if deadlines["missed_starts"] else None
    if slots["author"] and not reason:
        if obs.get("halt") or not capacity["threads_allowed"]:
            reason = "local_resource"
        elif remaining:
            reason = limit
        else:
            reason = min(reasons) if reasons else ("dependency" if blocked else "supply")
    snapshot = dict(kind="dispatch", at=now, eligible_ids=len(eligible),
                    assignable_portfolios=assignable + len(remaining),
                    remaining_portfolios=len(remaining), unfilled_reason=reason,
                    missed_start_count=len(deadlines["missed_starts"]))
    for field, output in (("age_seconds", "queue_age_seconds"), ("service_seconds", "service_seconds")):
        snapshot[output] = {q: row[field]["ready"] for q, row in queues.items()
                            if "ready" in row.get(field, {})}
    for field in ("test_tail_seconds", "hosted_wait_seconds", "allowance", "tokens"):
        if field in obs:
            snapshot[field] = obs[field]
    state.setdefault("events", []).append(snapshot)
    state["dispatch"] = dict(snapshot, blocked=blocked, starved=slots["author"], **deadlines)
    return actions


class Dispatcher:
    def __init__(self, journal, policy, guard=None):
        self.journal = journal
        self.policy = policy
        self.guard = guard
        self._ready = False

    def observe(self, event):
        return self.journal.update(lambda state: _observe(state, event))

    def acknowledge(self, key, receipt):
        """Attach a late, hub-verified handoff to the exact completed invocation."""
        def attach(state):
            row = state["requests"][key]
            if (row["role"] != "author" or row["runtime"]["kind"] != "completed"
                    or row["index"] != receipt["index"]):
                raise ValueError("expected completed author checkpoint")
            LeaseBook(state["leases"]).acknowledge(row["lease_key"], receipt)
        self.journal.update(attach)

    def reconcile(self, events, now):
        pending = self.journal.update(lambda state: _sync(state, events, now))
        self._ready = True
        return pending

    def tick(self, portfolios, observations, now, events=None):
        def reserve(state):
            if self.guard is not None and self.guard(state) is False:
                raise ValueError("controller guard denied dispatch")
            if events is not None:
                _sync(state, events, now)
            elif not self._ready and state.get("requests"):
                raise ValueError("reconcile native state before restart")
            return _select(state, self.policy, observations, portfolios, now)
        actions = self.journal.update(reserve)
        self._ready = True
        return actions

    def poll(self, read, send, clock):
        """read(timeout_seconds) returns (portfolios, observations, events).

        send(action) returns a native receipt. Any interruption leaves the
        request fenced. Neither waiting nor launching holds the journal lock.
        """
        rows = self.journal.read().get("requests", {}).values()
        timeout = _start_deadlines(rows, clock(), self.policy["refill_seconds"])["next_poll_seconds"]
        portfolios, observations, events = read(timeout)
        actions = self.tick(portfolios, observations, clock(), events)
        for action in actions:
            try:
                receipt = send(action)
            except OSError as exc:
                receipt = dict(kind="uncertain", reason=type(exc).__name__, at=clock(),
                               **{field: action[field] for field in ("key", "role", "lane")})
            if receipt["key"] != action["key"]:
                raise ValueError("native receipt belongs to a different request")
            self.observe(receipt)
        return actions
