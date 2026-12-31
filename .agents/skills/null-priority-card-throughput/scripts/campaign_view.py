"""Read-only phase ledger projections. Only the leased hub can advance work."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_encode(value).encode()).hexdigest()


def _object(pairs):
    _need(len(dict(pairs)) == len(pairs), "duplicate ledger key")
    return dict(pairs)


def _label(value):
    # Short machine identifiers only. Never return paths, prompts or messages.
    if type(value) is str and re.fullmatch(r"[\w.:+-]{1,96}", value, re.ASCII):
        return value
    return "ref-" + _digest(value)[:16]


def _ids(value):
    _need(type(value) is list and all(type(x) is str and x.strip() for x in value),
          "expected IDs")
    return set(value)


def _pin(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def _time(value):
    if type(value) is int and value >= 0:
        return value
    _need(type(value) is str, "expected UTC timestamp or epoch nanoseconds")
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    _need(when.tzinfo is not None, "timestamp needs an offset")
    return int(when.astimezone(timezone.utc).timestamp() * 1_000_000_000)


def _tokens(usage):
    _need(type(usage) is dict, "invalid usage record")
    def count(field, nested=None):
        raw = usage.get(field)
        if nested:
            details, key = nested
            section = usage.get(details, {})
            _need(type(section) is dict, "invalid usage details")
            if key in section:
                _need(field not in usage or raw == section[key], "conflicting usage details")
                raw = section[key]
        _need(raw is None or type(raw) is int and raw >= 0, "invalid token count")
        return raw
    inputs = count("input_tokens")
    cached = count("cached_input_tokens", ("input_tokens_details", "cached_tokens"))
    output = count("output_tokens")
    reasoning = count("reasoning_output_tokens", ("output_tokens_details", "reasoning_tokens"))
    total = count("total_tokens")
    if inputs is not None and output is not None:
        _need(total in (None, inputs + output), "inconsistent total tokens")
        total = inputs + output
    if reasoning is not None and output is not None:
        _need(reasoning <= output, "reasoning exceeds output")
    uncached = None
    if inputs is not None and cached is not None:
        _need(cached <= inputs, "cache exceeds input")
        uncached = inputs - cached
    return uncached, cached, output, total


class _Usage:
    def __init__(self):
        self.responses = {}
        self.missing = self.repeats = self.undated = 0
        self.start = self.end = None

    def add(self, event):
        key = event.get("response_id")
        if not isinstance(key, str) or not key.strip():
            self.missing += 1
            return
        _need(key == key.strip(), "invalid response ID")
        counts = _tokens(event.get("usage", {}))
        if key in self.responses:
            _need(self.responses[key] == counts, "conflicting response usage")
            self.repeats += 1
            return
        self.responses[key] = counts
        if event.get("observed_at") is None:
            self.undated += 1
        else:
            stamp = _time(event["observed_at"])
            self.start = stamp if self.start is None else min(stamp, self.start)
            self.end = stamp if self.end is None else max(stamp, self.end)

    def report(self, net):
        fields = ("uncached_input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
        result = dict.fromkeys(fields)
        for index, field in enumerate(fields):
            if self.responses and all(v[index] is not None for v in self.responses.values()):
                result[field] = sum(v[index] for v in self.responses.values())
        total = result["total_tokens"]
        return dict(result, responses=len(self.responses), duplicates=self.repeats,
                    missing_response_ids=self.missing, undated=self.undated,
                    first_observed_ns=self.start, last_observed_ns=self.end,
                    tokens_per_net_gain=total / net if net and net > 0 and total is not None
                    and not self.missing else None)


def usage_summary(events, *, net=None):
    """Only identified responses contribute. Missing counters stay unknown."""
    usage = _Usage()
    for row in events:
        usage.add(row)
    return usage.report(net)


def _read(stream, cursor, digest):
    boundary = cursor.get("offset", 0)
    _need(type(boundary) is int and boundary >= 0, "invalid cursor offset")
    _need(not cursor or _pin(cursor.get("sha256")), "invalid cursor digest")
    position = 0
    while True:
        if position == boundary and cursor:
            _need(digest.hexdigest() == cursor["sha256"], "ledger prefix changed")
        line = stream.readline()
        if not line:
            _need(position >= boundary, "ledger shrank")
            return
        _need(line.endswith(b"\n"), "incomplete ledger line")
        _need(not position < boundary < position + len(line), "cursor splits a line")
        digest.update(line)
        row = json.loads(line, object_pairs_hook=_object,
                         parse_constant=lambda _: _need(False, "nonfinite ledger number"))
        _need(type(row) is dict, "invalid ledger event")
        yield row, position >= boundary
        position += len(line)


def _snapshot(snapshot, limit):
    """Only machine fields enter the view. Additional payload stays private."""
    result = {}
    for field in ("source", "candidate", "successor", "jobs", "holds", "ready",
                  "failures", "next_actions", "actors", "prerequisites"):
        if field not in snapshot:
            continue
        values = snapshot[field]
        singular = field in ("source", "candidate", "successor")
        if singular:
            values = [values]
        _need(type(values) is list, "expected list for " + field)
        def item(value):
            if type(value) is dict:
                return {k: _label(value[k]) for k in
                        ("id", "commit", "tree", "inputs_sha256", "execution_id", "job_id",
                         "role", "state", "status", "action", "cluster", "actor", "sha256")
                        if k in value}
            return _label(value) if value is not None else None
        visible = [item(value) for value in values[:limit]]
        result[field] = visible[0] if singular else {
            "count": len(values), "items": visible, "sha256": _digest([item(v) for v in values])}
    return result


def monitor(ledger, *, cursor=None, wave_id=None, baseline=None, snapshot=None,
            max_items=8, deadline=None, now=None):
    """Controller poll with a trusted prior cursor. No processes or writes.

    Pass a verified starting set to measure net gains. Pass current controller
    facts in snapshot, since an old reservation cannot establish live status.
    Deadlines accept offset timestamps or epoch nanoseconds.
    """
    _need(type(max_items) is int and 1 <= max_items <= 100, "invalid view size")
    _need(baseline is None or isinstance(baseline, (set, list, tuple, frozenset)), "invalid baseline")
    initial = _ids(list(baseline)) if baseline is not None else set()
    accepted, local, published, ci = initial.copy(), set(), set(), set()
    scope = _digest([wave_id, sorted(initial) if baseline is not None else None, max_items])
    prior = {} if cursor is None else cursor
    _need(type(prior) is dict and (cursor is None or (
        set(prior) == {"offset", "sha256", "scope", "signals", "due"}
        and prior["scope"] == scope and type(prior["signals"]) is dict
        and all(_pin(v) for v in prior["signals"].values()))), "invalid cursor or scope")
    _need(snapshot is None or type(snapshot) is dict, "invalid controller snapshot")
    live = _snapshot(snapshot or {}, max_items)
    digest, usage = hashlib.sha256(), _Usage()
    phases, added, actors = Counter(), Counter(), Counter()
    jobs, ready, holds, failures, pending = {}, set(), set(), defaultdict(set), set()
    publications = {}
    seen = defaultdict(set)
    last = {}
    with Path(ledger).open("rb") as stream:
        for row, fresh in _read(stream, prior, digest):
            name = row.get("phase", row.get("kind"))
            _need(isinstance(name, str) and name.strip(), "missing phase")
            if wave_id is not None and row.get("wave_id") != wave_id:
                continue
            if name == "usage":
                usage.add(row)
                continue
            phase = _label(name)
            phases[phase] += 1
            if fresh:
                added[phase] += 1
            actors[_label(row.get("role", "unknown"))] += 1
            ids = _ids(row.get("oracle_ids", []))
            seen[phase].update(ids)
            attempt = row.get("attempt_id")
            if name in ("source", "candidate", "successor"):
                last[name] = _label(row.get("commit", row.get("id")))
            if name in ("submitted", "integrated", "reconciled_submission", "invalidated"):
                pending.difference_update(ids)
            if name == "queued":
                pending.update(ids)
            if name in ("ready", "ready_for_freeze"):
                ready.update(ids)
            if name in ("frozen", "accepted", "held", "invalidated"):
                ready.difference_update(ids)
            if name in ("hold", "held", "blocked"):
                holds.update(ids or {_label(row.get("hold_id", attempt))})
            if name in ("released", "unblocked"):
                holds.difference_update(ids or {_label(row.get("hold_id", attempt))})
            if name in ("reserved", "verification_start", "verification_end"):
                job = row.get("execution_id")
                _need(isinstance(job, str) and job.strip(), "missing execution ID")
                if name == "verification_end":
                    code = row.get("code", row.get("exit_code"))
                    _need(code is None or type(code) is int, "invalid job exit")
                    state = "unknown" if code is None else "failed" if code else "passed"
                else:
                    state = "reserved" if name == "reserved" else "started"
                if jobs.get(job) in ("passed", "failed"):
                    _need(jobs[job] == state, "contradictory execution state")
                jobs[job] = state
                if state == "failed":
                    failures["verification"].add(job)
            if name in ("failed", "failure", "error", "repair_required"):
                failures[_label(row.get("cluster", name))].add(_digest([attempt, sorted(ids)]))
            if name == "review" and row.get("verdict") in ("accept", "withhold"):
                last["review"] = row["verdict"]
                if row["verdict"] == "withhold":
                    failures["review"].add(_label(row.get("turn", attempt)))
            if name == "integrated" and row.get("commit"):
                last["integrated"] = _label(row["commit"])
            if name == "reconciled" and row.get("cohort_complete_current_target") is True:
                if not row.get("errors"):
                    local.update(_ids(row.get("local_only_ids", [])))
            if name == "published":
                published.update(ids)
                if row.get("commit") and row.get("hosted_run"):
                    publications[(row["commit"], str(row["hosted_run"]))] = ids
            if name == "ci_verified" and row.get("success") is True and _pin(row.get("proof")):
                key = (row.get("commit"), str(row.get("hosted_run")))
                ci.update(publications.get(key, set()) & ids)
            if name == "accepted":
                accepted.update(ids)
            if name == "invalidated":
                for pool in (accepted, local, ci):
                    pool.difference_update(ids)
                for pool in publications.values():
                    pool.difference_update(ids)
        offset = stream.tell()

    def counts(counter):
        return dict(counter.most_common(max_items))

    def sample(pool):
        return {"count": len(pool), "items": [_label(x) for x in sorted(pool)[:max_items]]}

    new = accepted - initial if baseline is not None else None
    lost = initial - accepted if baseline is not None else None
    net = len(new) - len(lost) if baseline is not None else None
    state = dict(observation_only=True, live=live, last=last, phase_counts=counts(phases),
                 distinct_ids=counts(Counter({k: len(v) for k, v in seen.items() if v})),
                 actors=counts(actors), jobs=dict(Counter(jobs.values())),
                 failures=counts(Counter({k: len(v) for k, v in failures.items()})),
                 queued=sample(pending), ready=sample(ready), holds=sample(holds),
                 local_only=len(local - ci), published=len(published), ci_backed=len(ci),
                 accepted=len(accepted) if baseline is not None or "accepted" in phases else None,
                 gains=len(new) if new is not None else None,
                 regressions=len(lost) if lost is not None else None, net=net,
                 usage=usage.report(net))
    signals = {key: _digest(value) for key, value in live.items()}
    signals.update({
        "work": _digest([sorted(pending), sorted(ready), sorted(holds), last]),
        "execution": _digest(jobs),
        "handoff": _digest({k: sorted(v) for k,v in seen.items() if k in
                            ("submitted", "integrated", "reconciled_submission", "approved",
                             "missing", "unknown", "decision", "prerequisite")}),
        "failure": _digest({k: sorted(v) for k, v in failures.items()}),
        "completion": _digest([sorted(p) for p in (accepted, local, published, ci)]),
    })
    previous = prior.get("signals", signals if not offset and not live else {})
    reasons = sorted(k for k in signals.keys() | previous.keys() if signals.get(k) != previous.get(k))
    due = None
    if deadline is not None:
        _need(now is not None, "deadline needs explicit current time")
        if _time(now) >= _time(deadline):
            due = _time(deadline)
            if due != prior.get("due"):
                reasons.append("deadline")
    next_cursor = dict(offset=offset, sha256=digest.hexdigest(), scope=scope, signals=signals, due=due)
    return dict(cursor=next_cursor, changed=next_cursor != prior, wake=bool(reasons),
                reasons=reasons, delta=counts(added), status=state)


def role_packet(role, contract, cards, *, evidence, findings=(), max_chars=6000):
    """Bound optional findings, retaining complete assigned facts and sealed references."""
    _need(type(role) is str and role.strip() and type(contract) is dict and contract,
          "missing role contract")
    _need(type(max_chars) is int and max_chars > 0, "invalid packet budget")
    _need(type(cards) is list and cards and evidence, "missing assignment or evidence")
    _need(contract.get("source") and contract.get("claims"), "missing source or claims")
    expected = _ids(contract["included_ids" if role in ("certifier", "reviewer") else "assigned_ids"])
    for card in cards:
        _need(type(card) is dict and card.get("oracle_id") and card.get("faces")
              and type(card.get("rulings")) is list and card.get("material_clauses")
              and card.get("required_tests"), "incomplete assigned card")
    _need(len(cards) == len(expected) and {card["oracle_id"] for card in cards} == expected,
          "role coverage differs from assignment")
    for ref in evidence:
        _need(type(ref) is dict and set(ref) == {"path", "sha256"} and _pin(ref["sha256"]),
              "invalid evidence reference")
        name = ref["path"]
        _need(type(name) is str and name and not PurePosixPath(name).is_absolute()
              and not any(part in ("", ".", "..") for part in name.split("/"))
              and "\\" not in name and ":" not in name, "unsafe evidence path")
    packet = dict(role=role, contract=contract, cards=cards, evidence=evidence, findings=[],
                  omitted_findings=len(findings), budget_exceeded=False)
    for finding in findings:
        packet["findings"].append(finding)
        packet["omitted_findings"] -= 1
        if len(_encode(packet)) > max_chars:
            packet["findings"].pop()
            packet["omitted_findings"] += 1
            break
    packet["budget_exceeded"] = len(_encode(packet)) > max_chars
    return json.loads(_encode(packet))
