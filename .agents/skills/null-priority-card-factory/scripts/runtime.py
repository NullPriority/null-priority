"""One logical request per invocation. No credentials, messages or raw rollouts in state.

The trusted coordinator supplies spawn_agent / followup_task responses (agent_id
or exact rejection reason). An uncertain request keeps its claims. Recover it
with codex_events, never a timeout. Only native task_started + turn_context
prove start. Runtime observations are scheduling evidence, never acceptance or
review authority. Sealed reviewer qualification stays in provider_adapter.

Every event has key, lane, role, at (UTC), kind. A first spawn_requested or
continued records controller_id, portfolio, parent_id, agent_path, requested_model
and requested_effort when supplied. Continued requires predecessor + agent_id.
After admission, all turn receipts carry agent_id, invocation_id and
observation_source. The dispatcher owns cross-request identity, predecessor and
lease checks. It authenticates progress and checkpoint receipts before use.
"""
from datetime import datetime, timedelta
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import UUID

_legacy = Path(__file__).resolve().parents[2] / "null-priority-card-throughput" / "scripts"
if _legacy.is_dir() and str(_legacy) not in sys.path:
    sys.path.insert(0, str(_legacy))


def capabilities(provider="codex"):
    """Coordinator operations, not a Python bridge. Unknown capacity is never a slot."""
    codex = provider == "codex"
    return dict(provider=provider, start=codex, **{"continue": codex}, observe=codex,
                interrupt=codex, close=False, rotate=codex, identity=codex,
                model_selection=codex, token_telemetry=codex, occupancy=False, limits=None)


def _tokens(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("invalid token count")
    return value


def context(usage, policy):
    """Policy includes configured window and compaction headroom. Respect a smaller live window."""
    limit = min(500_000, _tokens(policy["context_limit"]))
    window = _tokens(usage.get("effective_window"))
    if window is not None:
        limit = min(limit, int(window * Fraction(str(policy["context_fraction"]))))
    if limit <= 0:
        raise ValueError("no usable context")
    occupancy = _tokens(usage.get("occupancy"))
    proxy = _tokens((usage.get("last_request") or {}).get("input_tokens"))
    elapsed = usage.get("elapsed_seconds")
    due = elapsed is not None and elapsed >= policy["session_minutes"][0] * 60
    return dict(soft_limit=limit, occupancy=occupancy, effective_window=window,
                last_request=usage.get("last_request"), cumulative=usage.get("cumulative"),
                rotate=occupancy is not None and occupancy >= limit,
                elapsed_seconds=elapsed,
                reassess_at_checkpoint=due or occupancy is None or occupancy >= limit or
                (proxy is not None and proxy >= limit))


_TURN = {"started", "working", "waiting", "checkpoint", "blocked"}
_NEXT = {
    None: {"spawn_requested", "continued"},
    "spawn_requested": {"admitted", "uncertain", "rejected"},
    "continued": {"admitted", "uncertain", "rejected"},
    "uncertain": {"admitted", "rejected"},
    "admitted": {"started"},
    **{kind: (_TURN - {"started"}) | {"completed"} for kind in _TURN},
    "completed": {"released"},
    "rejected": {"released"},
}
_ID = ("key", "lane", "role")
_REQUEST = ("controller_id", "portfolio", "parent_id", "agent_path", "requested_model",
            "requested_effort", "predecessor")


def _text(row, field):
    value = row.get(field)
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError(f"missing or invalid {field}")
    return value


def _time(at):
    value = datetime.fromisoformat(at)
    if value.utcoffset() != timedelta(0):
        raise ValueError("expected UTC timestamp")
    return value


def transition(state, event):
    """Apply a normalized event atomically. Return False only on exact replay."""
    kind = _text(event, "kind")
    at = _time(_text(event, "at"))
    digest = hashlib.sha256(json.dumps(event, sort_keys=True, allow_nan=False).encode()).hexdigest()
    if digest in state.get("receipts", []):
        return False
    previous = state.get("kind")
    if kind not in _NEXT.get(previous, ()):
        raise ValueError(f"invalid transition {previous} -> {kind}")
    update = {field: _text(event, field) for field in _ID}
    if previous is None:
        update.update(requested_at=event["at"], operation=kind)
        update.update({k: event[k] for k in _REQUEST if k in event})
        if kind == "continued":
            update["agent_id"] = _text(event, "agent_id")
            if _text(event, "predecessor") == event["key"]:
                raise ValueError("continuation requires a new key")
    else:
        # Spawn responses may arrive after the actual native start.
        floor = state["requested_at"] if kind in ("admitted", "started") else state["at"]
        if at < _time(floor):
            raise ValueError("stale observation")
        for field in (*_ID, *_REQUEST, "agent_id", "invocation_id", "model", "effort"):
            if field in event and field in state and event[field] != state[field]:
                raise ValueError(f"changed {field}")
    if kind in ("uncertain", "rejected", "blocked"):
        update["reason"] = _text(event, "reason")
    if kind in ("admitted", "rejected"):
        operation = "followup_task" if state["operation"] == "continued" else "spawn_agent"
        source = event.get("observation_source")
        if source != operation and not (kind == "admitted" and source == "rollout"):
            raise ValueError("unsupported native receipt")
        if kind == "admitted":
            update["agent_id"] = _text(event, "agent_id")
    if kind in _TURN or kind == "completed":
        for field in ("agent_id", "invocation_id", "observation_source"):
            update[field] = _text(event, field)
        source = update["observation_source"]
        if source != "rollout" and (kind in ("started", "completed") or
                                    source not in ("signed_progress", "hub")):
            raise ValueError("unsupported turn observation")
        if kind == "started":
            update.update(model=_text(event, "model"), effort=_text(event, "effort"),
                          started_at=event["at"], service_tier=event.get("service_tier"))
            for name in ("model", "effort"):
                requested = state.get("requested_" + name)
                if requested is not None and requested != update[name]:
                    raise ValueError(f"unexpected native {name}")
        if kind == "completed":
            update["ended"] = event.get("ended", False)
            if type(update["ended"]) is not bool:
                raise ValueError("invalid ended observation")
        if "usage" in event:
            update["usage"] = event["usage"]
    update.update(kind=kind, status=kind, at=event["at"],
                  observation_source=event.get("observation_source"))
    if "reason" not in update:
        state.pop("reason", None)
    state.update(update)
    state.setdefault("receipts", []).append(digest)
    return True


def _rows(path):
    # Same strict decoder as the legacy evidence collector. A growing tail
    # becomes visible on reconciliation only once the record is complete.
    from campaign_guard import decode
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            if any(token in line[:175] for token in (
                b'"session_meta"', b'"turn_context"', b'"event_msg"', b'"token_usage_record"'
            )):
                row = decode(line)
                yield row["type"], row["payload"], row["timestamp"]


def _counts(data):
    if data is not None:
        return {k: _tokens(data[k]) for k in ("input_tokens", "output_tokens", "cached_input_tokens",
                                              "reasoning_output_tokens", "total_tokens") if k in data}
    return None


def _recover(sessions, state, parent_id):
    """Bound search to the dispatch day and its immediate time zone neighbors."""
    from campaign_guard import decode
    requested = _time(state["requested_at"])
    candidates = []
    for offset in (-1, 0, 1):
        folder = sessions / (requested + timedelta(days=offset)).strftime("%Y/%m/%d")
        for path in folder.glob("rollout-*.jsonl"):
            if not path.resolve().is_relative_to(sessions):
                continue
            with path.open("rb") as stream:
                line = stream.readline()
            if not line.endswith(b"\n") or parent_id.encode() not in line:
                continue
            row = decode(line)
            meta = row["payload"]
            source = meta.get("source")
            if not isinstance(source, dict):
                continue
            spawn = source.get("subagent", {}).get("thread_spawn", {})
            if (spawn.get("parent_thread_id") == parent_id and
                    spawn.get("agent_path") == state["agent_path"] and _time(row["timestamp"]) >= requested):
                candidates.append(meta["id"])
    if len(candidates) > 1:
        raise ValueError("ambiguous native spawn")
    return candidates[0] if candidates else None


def codex_events(state, agent_id, parent_id):
    """Read only a known native child. Missing evidence means hold, never retry.

    Call outside journal transactions. Replay a started receipt on every scan,
    preserving later progress via transition's exact-replay check.
    """
    if parent_id != _text(state, "parent_id"):
        raise ValueError("invalid thread identity")
    sessions = (Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "sessions").resolve()
    if not state.get("agent_id"):
        # Supplying a guessed ID must never disambiguate two unconfirmed spawns.
        recovered = _recover(sessions, state, parent_id)
        if recovered is None:
            return []
        if agent_id is not None and agent_id != recovered:
            raise ValueError("foreign native child")
        agent_id = recovered
    elif agent_id is None:
        agent_id = state["agent_id"]
    if (str(UUID(agent_id)) != agent_id or agent_id == parent_id or
            state.get("agent_id", agent_id) != agent_id):
        raise ValueError("foreign native child")
    paths = list(sessions.glob(f"*/*/*/rollout-*-{agent_id}.jsonl"))
    if not paths:
        return []
    if len(paths) != 1 or not paths[0].resolve().is_relative_to(sessions):
        raise ValueError("ambiguous or foreign rollout")
    rows = _rows(paths[0])
    first = next(rows, None)
    if first is None:
        return []
    kind, meta, session_at = first
    spawn = meta["source"]["subagent"]["thread_spawn"]
    if (kind != "session_meta" or meta["id"] != agent_id or
            spawn["parent_thread_id"] != parent_id or spawn["agent_path"] != _text(state, "agent_path")):
        raise ValueError("foreign native session")
    requested = _time(state["requested_at"])
    if state["operation"] == "spawn_requested" and _time(session_at) < requested:
        raise ValueError("pre-existing native session")
    base = {k: state[k] for k in _ID}
    base.update(agent_id=agent_id, observation_source="rollout")
    turn = started = settings = completed = None
    usage = dict(occupancy=None, last_request=None, cumulative=None)
    for kind, data, at in rows:
        event = data.get("type") if kind == "event_msg" else None
        if kind == "session_meta":
            raise ValueError("duplicate native session")
        if event == "task_started" and _time(at) >= requested:
            if started or state.get("invocation_id", data["turn_id"]) != data["turn_id"]:
                raise ValueError("ambiguous native invocation")
            turn, started = _text(data, "turn_id"), at
            usage["effective_window"] = _tokens(data.get("model_context_window"))
        if not turn or data.get("turn_id") != turn:
            continue
        if kind == "turn_context":
            observed = dict(model=_text(data, "model"), effort=_text(data, "effort"),
                            service_tier=data.get("service_tier"))
            if completed or (settings and settings != observed):
                raise ValueError("ambiguous turn context")
            settings = observed
        elif kind == "token_usage_record":
            if (completed or not settings or data["thread_id"] != agent_id or
                    data["model"] != settings["model"]):
                raise ValueError("foreign or inconsistent native usage")
            usage.update(last_request=_counts(data.get("usage")),
                         cumulative=_counts(data.get("thread_token_usage")))
        elif event in ("task_complete", "turn_aborted"):
            if not settings or completed or _time(at) < _time(started):
                raise ValueError("inconsistent native terminal event")
            usage["elapsed_seconds"] = (_time(at) - _time(started)).total_seconds()
            completed = dict(kind="completed", at=at, ended=event == "turn_aborted",
                             terminal=event, usage=usage)
    if not settings:
        return []
    events = []
    if state["kind"] in ("spawn_requested", "continued", "uncertain"):
        events.append(dict(base, kind="admitted", at=started))
    base.update(invocation_id=turn)
    events.append(dict(base, kind="started", at=started, **settings,
                       usage=dict(occupancy=None, effective_window=usage["effective_window"])))
    if completed:
        events.append(dict(base, **completed))
    return events
