"""Replay the controller's private, immutable observations. No verdict authority.

Every event has kind and at (UTC observation time). STAGES take ids (Oracle
IDs). The controller supplies accepted only after the existing hosted gates,
and records baseline repair/carry_in classifications before or alongside it.
Regression and withdrawal represent measured losses, never unverified holds.
Accepted may include cohort_started_at. A migration event flags sparse earlier
history. Numbers are observed deltas, not estimates for missing intervals.

Runtime events have role and lane. A dispatch snapshot has unfilled_reason
(null means allocated) and optional GAUGES. Authorized author requests still
awaiting native start count as scheduler delay, once per wall-clock second.
Gauges and usage are last observations within each window, never sums of
cumulative counters. Cache events use kind cache_hit,
cache_miss or invalidation. Hour ends are inclusive, and the first window also
includes the initial author start.
"""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

HOUR = timedelta(hours=1)
STAGES = (
    "started", "screened", "passing", "failed", "incomplete", "blocked",
    "untested", "locally_approved", "published", "promoted", "accepted",
    "repair", "carry_in", "regression", "withdrawal", "hold", "resolved",
)
STATES = {
    "spawn_requested", "admitted", "started", "working", "waiting", "checkpoint",
    "blocked", "completed", "continued", "rejected", "uncertain", "released",
}
PENDING = {"spawn_requested", "continued", "admitted"}
REASONS = {
    "supply", "dependency", "native_limit", "local_resource",
    "downstream_saturation", "scheduler_delay",
}
GAUGES = (
    "eligible_ids", "assignable_portfolios", "queue_age_seconds", "service_seconds",
    "test_tail_seconds", "hosted_wait_seconds", "allowance", "tokens",
)


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("expected ISO UTC timestamp")
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() != timedelta(0):
        raise ValueError("expected UTC")
    return dt


def _rate(count, seconds):
    return count * 3600 / seconds if seconds else None


class _Timeline:
    def __init__(self):
        self.seen = defaultdict(set)
        self.holds = set()
        self.losses = set()
        self.lanes = {}
        self.vacant = {}
        self.reason = "unknown"

    def apply(self, at, event):
        kind = event["kind"]
        lane, role = event.get("lane"), event.get("role")
        refill = None
        if kind == "dispatch":
            self.reason = event.get("unfilled_reason", "unknown")
            if self.reason not in REASONS | {None, "unknown"}:
                raise ValueError("unknown capacity reason")
        if kind in STATES and lane and role:
            self.lanes[lane] = (role, kind)
            if role == "author":
                if kind == "started":
                    if self.reason == "scheduler_delay":
                        self.reason = "unknown"
                    if lane in self.vacant:
                        refill = (at - self.vacant.pop(lane)).total_seconds()
                if kind in {"completed", "released"}:
                    self.vacant.setdefault(lane, at)
                if kind in {"completed", "rejected", "uncertain"}:
                    self.reason = "unknown"
        if kind not in STAGES or (kind in STATES and role not in (None, "author")):
            return {}, refill
        ids = event.get("ids", [] if kind in STATES else None)
        if not isinstance(ids, list) or any(
            not isinstance(i, str) or not i or i.strip() != i for i in ids
        ):
            raise ValueError("expected list of Oracle IDs")
        ids = {i.casefold() for i in ids}
        first = ids - self.seen[kind]
        self.seen[kind].update(ids)
        delta = {kind: len(first)}
        if kind == "hold":
            self.holds.update(ids)
        elif kind == "resolved":
            self.holds.difference_update(ids)
        elif kind == "accepted":
            gains = first - self.losses
            repairs = gains & self.seen["repair"]
            inherited = (gains & self.seen["carry_in"]) - repairs
            delta.update(
                newly_accepted=len(gains - repairs - inherited),
                restored=len(ids & self.losses),
                repair_accepted=len(repairs),
                carry_in_accepted=len(inherited),
            )
            self.losses.difference_update(ids)
        elif kind in {"regression", "withdrawal"}:
            delta["lost"] = len(ids - self.losses)
            self.losses.update(ids)
        return delta, refill


class _Window:
    def __init__(self, start):
        self.start = start
        self.counts = Counter(dict.fromkeys(STAGES, 0))
        self.lanes = defaultdict(Counter)
        self.reasons = Counter()
        self.refills = []
        self.latencies = []
        self.gauges = dict.fromkeys(GAUGES)
        self.cache = Counter()
        self.usage = {}

    def observe(self, at, event, delta, refill):
        self.counts.update(delta)
        if refill is not None:
            self.refills.append(refill)
        if delta.get("accepted") and event.get("cohort_started_at"):
            latency = (at - _utc(event["cohort_started_at"])).total_seconds()
            if latency < 0:
                raise ValueError("cohort starts after acceptance")
            self.latencies.append(latency)
        if event["kind"] == "dispatch":
            self.gauges["dispatch_at"] = event["at"]
            for name in GAUGES:
                value = event.get(name)
                self.gauges[name] = None if value == {} else value
        if event["kind"] in {"cache_hit", "cache_miss", "invalidation"}:
            self.cache[event["kind"]] += 1
        if event.get("usage") is not None and event.get("lane"):
            self.usage[event["lane"]] = {"at": event["at"], "usage": event["usage"]}

    def accrue(self, timeline, previous, at):
        seconds = (at - max(previous, self.start)).total_seconds()
        if seconds <= 0:
            return
        reason = timeline.reason or "filled"
        for lane, (role, state) in timeline.lanes.items():
            if role == "author" and state in PENDING:
                reason = "scheduler_delay"
            if state not in {"completed", "rejected", "released"}:
                self.lanes[role, lane][state] += seconds
        self.reasons[reason] += seconds

    def finish(self, timeline, end, migration):
        elapsed = (end - self.start).total_seconds()
        counts = self.counts
        net = counts["newly_accepted"] + counts["restored"] - counts["lost"]
        author = {lane: v for (role, lane), v in self.lanes.items() if role == "author"}
        support = defaultdict(dict)
        for (role, lane), times in self.lanes.items():
            if role != "author":
                support[role][lane] = times
        running = sum(v["working"] + v["started"] for v in author.values())
        observed = any(reason != "unknown" for reason in self.reasons)
        return {
            "start": self.start.isoformat(), "end": end.isoformat(),
            "elapsed_seconds": elapsed,
            "history_incomplete": bool(migration and self.start < migration),
            "stages": {key: counts[key] for key in STAGES},
            "newly_accepted": counts["newly_accepted"], "lost": counts["lost"],
            "repair_accepted": counts["repair_accepted"],
            "carry_in_accepted": counts["carry_in_accepted"],
            "restored": counts["restored"], "net_accepted": net,
            "net_per_hour": _rate(net, elapsed),
            "screened_per_hour": _rate(counts["screened"], elapsed),
            "unresolved_holds": len(timeline.holds), "cohort_latency_seconds": self.latencies or None,
            "author_states": Counter(s for role, s in timeline.lanes.values() if role == "author"),
            "author_lane_seconds": author, "support_lane_seconds": dict(support),
            "observed_author_concurrency": running / elapsed if elapsed and author else None,
            "refill_seconds": self.refills or None,
            "starvation_seconds": self.reasons["scheduler_delay"] if observed else None,
            "capacity_seconds": dict(self.reasons), "cache": dict(self.cache) or None,
            "usage_by_lane": self.usage or None, **self.gauges,
        }


def report(events, session_start, author_start, now):
    """Return every completed hour for catch-up plus the current partial window."""
    session, start, end = map(_utc, (session_start, author_start, now))
    if not session <= start <= end:
        raise ValueError("inconsistent clocks")
    # Baseline classifications can accompany an acceptance in the same receipt.
    rows = sorted(
        ((_utc(e["at"]), e) for e in events),
        key=lambda row: (row[0], row[1]["kind"] not in {"repair", "carry_in"}),
    )
    if rows and (rows[0][0] < session or rows[-1][0] > end):
        raise ValueError("event outside session")
    migration = next((at for at, e in rows if e["kind"] == "migration"), None)
    timeline = _Timeline()
    cumulative, trailing = _Window(start), _Window(max(start, end - 3 * HOUR))
    hourly = []
    previous = boundary = start
    index = 0
    while boundary < end or not hourly:
        current = _Window(boundary)
        boundary = min(boundary + HOUR, end)
        windows = current, cumulative, trailing
        while index < len(rows) and rows[index][0] <= boundary:
            at, event = rows[index]
            index += 1
            for window in windows:
                window.accrue(timeline, previous, at)
            delta, refill = timeline.apply(at, event)
            for window in windows:
                if at > window.start or at == window.start == start:
                    window.observe(at, event, delta, refill)
            previous = at
        for window in windows:
            window.accrue(timeline, previous, boundary)
        previous = boundary
        hourly.append(current.finish(timeline, boundary, migration))
    partial = hourly.pop() if hourly[-1]["elapsed_seconds"] < 3600 else None
    total = cumulative.finish(timeline, end, migration)
    session_seconds = (end - session).total_seconds()
    return {
        "session_start": session_start, "author_start": author_start,
        "migration_at": migration.isoformat() if migration else None,
        "session_seconds": session_seconds, "author_seconds": (end - start).total_seconds(),
        "setup_seconds": (start - session).total_seconds(),
        "session_net_per_hour": _rate(total["net_accepted"], session_seconds),
        "hourly": hourly, "partial": partial, "cumulative": total,
        "trailing_three_hours": trailing.finish(timeline, end, migration),
    }
