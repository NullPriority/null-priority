"""Opt-in, bounded comparison against GPT-6.3-Astra low in a private in-memory match.

Run from the approved pilot launcher environment. This tool is separate from the
offline Local AI demo and evaluator. Only --play can start a provider turn.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter, deque
from contextlib import suppress
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import stat
from threading import Lock
from time import monotonic, perf_counter
from uuid import uuid4

from scripts.local_ai_eval import DECKS, ROOT, Trial, distribution, offline, prepare
from scripts.tooling_io import read_json, sha256_file, write_json
from scripts.worktree_bootstrap import inspect_database

MODEL = "gpt-6.3-astra"
EFFORT = "low"
CHALLENGE = ROOT / "examples/local-ai-challengers.json"


def deck_pool(split):
    if split == "demo":
        return read_json(DECKS[0])
    if split not in ("development", "final"):
        raise ValueError("Unknown comparison split")
    private = split == "final"
    subset = [d for d in read_json(CHALLENGE) if d["split"] == ("final" if private else "tune")]
    if len(subset) != (8 if private else 4):
        raise ValueError("Incomplete comparison roster")
    if private:
        return subset
    return [d for path in DECKS for d in read_json(path)] + subset


def source_receipts(split):
    """Disambiguate same-named modules in different packages."""
    decks = {"demo": DECKS[:1], "development": (*DECKS, CHALLENGE), "final": (CHALLENGE,)}
    paths = (
        Path(__file__), *decks[split], *sorted((ROOT / "quorune").glob("local_ai*.py")),
        *(ROOT / rel for rel in (
            "scripts/local_ai_eval.py", "quorune/session.py", "quorune/service.py", "quorune/runtime.py",
            "quorune/projection_decisions.py", "quorune/projection_objects.py", "quorune/cast_payment_projection.py",
            "quorune/selection/public_choice.py", "quorune/conditional_exile_return.py",
            "quorune/state_based_execution.py", "quorune/engine.py", "quorune/turn_priority_owner.py",
            "quorune/rules/casting/affordable_x.py", "quorune/rules/casting/source_placement.py",
            "quorune/characteristic_read_frames.py", "quorune/compiler/p2_face_registry.py",
            "server/local_ai.py", "server/codex_pilot_provider.py", "server/codex_seat_runner.py",
            "server/codex_seat_framing.py",
        )),
    )
    return {path.resolve().relative_to(ROOT).as_posix(): sha256_file(path) for path in paths}


class _LocalMeter:
    """Measure wall time inside the local decision only. No requests or answers retained."""

    def __init__(self, factory):
        self.factory = factory
        self.latencies = {}
        self.fallback = self.exhausted = self.over_budget = 0

    def __call__(self, **kwargs):
        pilot = self.factory(**kwargs)
        meter = self

        class Timed:
            def decide(self, observation, decision, memory):
                start = perf_counter()
                response = pilot.decide(observation, decision, memory)
                ms = (perf_counter() - start) * 1000
                meter.latencies.setdefault(observation["principal"], []).append(round(ms, 5))
                meter.fallback += int(response.automatic_fallback)
                meter.over_budget += int(ms > pilot.milliseconds)
                meter.exhausted += int(bool(pilot.last_metrics.get("budget_exhausted")))
                return response

        return Timed()

    def metrics(self):
        samples = [ms for times in self.latencies.values() for ms in times]
        return {"calls": len(samples), "latency_ms": distribution(samples), "fallback": self.fallback,
                "over_budget": self.over_budget, "exhausted": self.exhausted,
                "timings_ms": {s: list(v) for s, v in self.latencies.items()}}


_VISIBLE = frozenset({
    "turn.begin", "land.play", "stack.cast", "stack.activate", "stack.counter",
    "combat.attack", "combat.block", "combat.damage", "effect.damage",
    "effect.damage.fixed_set", "effect.life", "player.eliminated",
})


def public_move(event):
    """Reduce a spectator activity event to a public play. Never serialize the event payload."""
    if event.get("code") not in _VISIBLE or event.get("importance") == "debug":
        return None
    actor = event.get("actor")
    return {"event": event["id"], "seat": actor if actor in ("A", "B", "C", "D") else None,
            "action": event["code"], "summary": event["summary"][:300]}


async def _public_plays(actor, after, moves):
    # Read the same sanitized activity log the spectator sees. Nothing is fed back into a pilot.
    while True:
        page = await actor.public_events(after=after, limit=200)
        for event in page["events"]:
            if play := public_move(event):
                moves.append(play)
        cursor = page["next_after"]
        if not page["has_more"] or cursor <= after:
            return cursor
        after = cursor


def approved_home() -> Path:
    from server.codex_pilot_provider import _approved_instructions

    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True)
    source = home / "AGENTS.md"
    if os.path.lexists(source):
        info = source.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 32768
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or _approved_instructions(home) != source):
            raise RuntimeError("Operator review of the global pilot instructions is required")
    elif os.environ.get("QUORUNE_CODEX_PILOT_AGENTS_SHA256"):
        raise RuntimeError("The approved pilot instructions are missing")
    return home


def require_model(catalog):
    if not any(row["id"] == MODEL and EFFORT in row["reasoning_efforts"] for row in catalog):
        raise RuntimeError("The exact requested model and effort are unavailable")


@dataclass
class _Binding:
    thread: str | None = None
    used: int = 0
    generation: int = 0


class _SchemaRecovery:
    """Record only server validation categories, never card refs, choices or prompts."""

    def __init__(self, limit):
        from server.codex_seat_framing import _DECISION_ATTEMPTS

        self.limit = limit
        self.observed = {}
        self.recent = deque(maxlen=_DECISION_ATTEMPTS)
        self.rejections = Counter()
        self.pauses = []
        self.resumed = set()

    def observe(self, seat, packet):
        from server.codex_seat_framing import _DecisionUnavailable, _read_decision

        self.observed.pop(seat, None)
        with suppress(_DecisionUnavailable):
            self.observed[seat] = replace(_read_decision(packet, seat), capability="")

    def returned(self, seat, frame, answer):
        from server.codex_seat_framing import _UnusableReply, _validate_response

        decision = self.observed.pop(seat, None)
        if (not decision or frame.get("seat") != seat or frame.get("revision") != decision.revision
                or frame.get("decision_kind") != decision.kind):
            return
        # Mirror the server's validator without changing the response. Only the
        # native runner can submit, reject, retry and eventually pause.
        try:
            _validate_response(answer, decision, stops=tuple(frame.get("priority_pass", {}).get("stops", ())))
        except _UnusableReply as exc:
            family = decision.kind
            code = exc.feedback.value
            self.rejections[f"{seat}/{family}/{code}"] += 1
            self.recent[-1] = ((seat, decision.revision, decision.decision_id), family, code)

    def paused(self, reason, principal, revision, decision_id):
        seat = principal.removeprefix("pilot:")
        key = (seat, revision, decision_id)
        expected = (f"Codex seat {seat} paused because Codex did not return a usable choice "
                    f"after {self.recent.maxlen} attempts.")
        if (reason != expected or len(self.recent) != self.recent.maxlen
                or any(item is None or item[0] != key for item in self.recent)):
            return
        _, family, code = self.recent[-1]
        self.pauses.append({"seat": seat, "revision": revision, "family": family,
                            "category": code, "resumed": False})

    def eligible(self, life):
        if not self.pauses or len(self.resumed) >= self.limit:
            return None
        last = self.pauses[-1]
        key = last["seat"], last["revision"]
        if (life["status"] == "paused" and (life.get("pause_reason") or {}).get("kind") == "codex_pilot"
                and key not in self.resumed and not last["resumed"] and life["state_revision"] == key[1]
                and f"pilot:{key[0]}" in life["pending_principals"]):
            return key
        return None


class Opponents:
    """Private call ledger for a single server runner, with a table-wide hard ceiling."""

    def __init__(self, provider, game_id, lists, calls, deadline, verify, *, schema_resumes=2):
        self.provider = provider
        self.game_id = game_id
        self.lists = lists
        self.bindings = {seat: _Binding() for seat in lists}
        self.limit = calls
        self.deadline = deadline
        self.verify = verify
        self.schema = _SchemaRecovery(schema_resumes)
        self.owners = {}
        self.stop = None
        self.lock = Lock()
        self.started = Counter()
        self.completed = Counter()
        self.errors = Counter()
        self.feedback = Counter()
        self.by_seat = {seat: {"reply_retries": Counter(), "provider_turns": 0, "usage_reports": 0}
                        for seat in lists}
        self.milliseconds = []
        self.totals = {}
        self.context_sizes = {}
        self.reports = 0
        self.turns = 0
        provider.usage_sink = self.usage

    def binding(self, game_id, seat):
        if game_id != self.game_id or seat not in self.bindings:
            raise ValueError("This conversation is not a configured opponent")
        return self.bindings[seat]

    def starting_list(self, game_id, seat):
        self.binding(game_id, seat)
        return self.lists[seat]

    def reserve(self, game_id, seat):
        from server.admin_dashboard import PILOT_CONTEXT_LIMIT

        with self.lock:
            current = self.binding(game_id, seat)
            if self.stop or monotonic() >= self.deadline or self.started.total() >= self.limit:
                self.stop = self.stop or ("timeout" if monotonic() >= self.deadline else "call_limit")
                return None
            if current.thread and self.context_sizes.get(current.thread, 0) >= PILOT_CONTEXT_LIMIT:
                current.thread = None
                current.generation += 1
            current.used += 1
            return current.thread, current.used, False, current.generation

    def require(self, game_id, seat, thread, used, generation):
        from server.store import StoreConflict

        current = self.binding(game_id, seat)
        if (current.thread, current.used, current.generation) != (thread, used, generation):
            raise StoreConflict("Expired pilot reservation")

    def remember(self, game_id, seat, thread, used, generation):
        current = self.binding(game_id, seat)
        self.require(game_id, seat, current.thread, used, generation)
        if current.thread not in (None, thread) or self.owners.setdefault(thread, (seat, generation)) != (seat, generation):
            raise ValueError("Thread ownership changed")
        current.thread = thread

    def forget(self, game_id, seat, thread, used, generation):
        self.require(game_id, seat, thread, used, generation)
        self.bindings[seat].thread = None
        self.bindings[seat].generation += 1

    def release(self, game_id, seat, used, generation):
        current = self.binding(game_id, seat)
        self.require(game_id, seat, current.thread, used, generation)
        current.used -= 1

    async def resume_schema_pause(self, actor):
        """One fresh conversation per paused decision, sharing the original call and time limits."""
        boundary = self.schema.eligible(await actor.inspect())
        if not boundary or self.stop or self.started.total() >= self.limit or monotonic() >= self.deadline:
            return False
        await asyncio.to_thread(self.verify)
        await asyncio.to_thread(self.provider.retire_game, self.game_id)
        if self.schema.eligible(await actor.inspect()) != boundary or monotonic() >= self.deadline:
            return False
        seat, _ = boundary
        current = self.binding(self.game_id, seat)
        self.forget(self.game_id, seat, current.thread, current.used, current.generation)
        if not (await actor.resume())["changed"]:
            return False
        self.schema.recent.clear()
        self.schema.resumed.add(boundary)
        self.schema.pauses[-1]["resumed"] = True
        return True

    def usage(self, conversation, thread, total, _estimate, *, model, effort, fast, kind, context_size=None):
        # The provider reports cumulative counters per chat. Never sum successive
        # totals or persist thread identifiers, estimates, prompts or replies.
        if (model, effort, fast, kind) != (MODEL, EFFORT, False, "game"):
            self.stop = "provider_mismatch"
            raise RuntimeError("Unexpected provider metadata")
        self.binding(*conversation[:2])
        seat = conversation[1]
        with self.lock:
            self.turns += 1
            self.by_seat[seat]["provider_turns"] += 1
            if type(context_size) is int and 0 < context_size < 10**9:
                self.context_sizes[thread] = context_size
            else:
                self.context_sizes[thread] = self.context_sizes.get(thread, 0) + _estimate
            measured = total.get("totalTokens")
            if (type(measured) is int and 0 <= measured < 10**15
                    and measured >= self.totals.get((seat, thread), {}).get("totalTokens", 0)):
                self.reports += 1
                self.by_seat[seat]["usage_reports"] += 1
                self.totals[seat, thread] = {key: total[key] for key in (
                    "totalTokens", "inputTokens", "cachedInputTokens", "outputTokens", "reasoningOutputTokens",
                ) if type(total.get(key)) is int and 0 <= total[key] <= measured}

    def choose(self, *, model, reasoning_effort, ultrafast, conversation, thread_id, prompt, schema, warm_prompt=None):
        from server.codex_seat_framing import _RetryFeedback

        game, seat, generation = conversation
        current = self.binding(game, seat)
        if (model != MODEL or reasoning_effort != EFFORT or ultrafast is not False
                or (current.thread, current.generation) != (thread_id, generation)):
            self.stop = "provider_mismatch"
            raise ValueError("Incorrect opponent settings")
        self.verify()
        with self.lock:
            if self.stop or monotonic() >= self.deadline or self.started.total() >= self.limit:
                self.stop = self.stop or ("timeout" if monotonic() >= self.deadline else "call_limit")
                raise RuntimeError("Match budget exhausted")
            # Count only recognized feedback codes issued by the server runner.
            # Never write the underlying prompt or response to benchmark output.
            frame = {}
            with suppress(ValueError, KeyError, TypeError):
                frame = json.loads(prompt.rsplit("\n", 1)[-1])
                retry = frame["retry"]
                code = _RetryFeedback(retry["reason"]).value
                self.feedback[code] += 1
                self.by_seat[seat]["reply_retries"][code] += 1
            self.started[seat] += 1
            self.schema.recent.append(None)
        before = monotonic()
        try:
            answer = self.provider.choose(
                model=MODEL, reasoning_effort=EFFORT, ultrafast=False, conversation=conversation,
                thread_id=thread_id, prompt=prompt, schema=schema, warm_prompt=warm_prompt,
            )
        except Exception as exc:
            with self.lock:
                self.errors[type(exc).__name__] += 1
            raise
        else:
            with self.lock:
                self.completed[seat] += 1
                self.schema.returned(seat, frame, answer[0])
            return answer
        finally:
            with self.lock:
                self.milliseconds.append((monotonic() - before) * 1000)

    def metrics(self):
        with self.lock:
            tokens = Counter()
            per_seat = {s: Counter() for s in self.bindings}
            for (seat, _), row in self.totals.items():
                tokens.update(row)
                per_seat[seat].update(row)
            return {
                "attempts": self.started.total(), "attempts_by_seat": dict(self.started),
                "provider_turns": self.turns, "responses": dict(self.completed),
                "retry_prompts": dict(self.feedback),
                "schema_rejections": dict(self.schema.rejections),
                "schema_pauses": [dict(event) for event in self.schema.pauses],
                "schema_resumptions": len(self.schema.resumed),
                "by_seat": {s: {**stats, "reply_retries": dict(stats["reply_retries"]),
                                "reported_tokens": dict(per_seat[s]) or None} for s, stats in self.by_seat.items()},
                "thread_rotations": {seat: b.generation for seat, b in self.bindings.items()},
                "provider_errors": dict(self.errors), "latency_ms": distribution(self.milliseconds),
                "provider_time_s": round(sum(self.milliseconds) / 1000, 3), "usage_reports": self.reports,
                "reported_tokens": dict(tokens) or None,
            }


def starting_lists(db, decks, seats):
    from quorune import DeckLoader, parse_deck_text

    result = {}
    for seat in seats:
        row = decks[seat]
        deck = parse_deck_text(row["list"], name=row["name"], commander=row["commander"], card_db=db)
        DeckLoader(db).resolve_names(deck)
        result[seat] = {"commanders": deck.commanders, "main": sorted(
            (item.name, item.quantity) for item in deck.entries if item.board == "mainboard"
        )}
    return result


def local_factory(policy):
    if policy == "strategist":
        from quorune.local_ai import LocalPilot
        return LocalPilot
    if policy == "next":
        from quorune.local_ai_next import NextPilot
        return lambda *, difficulty, cancelled: NextPilot(cancelled=cancelled)
    raise ValueError("Unknown local policy")


def _local_view(catalog, semantics, local, starting_list, timings):
    """Only the owner of this exact seat can read its submitted unordered list."""
    from quorune.local_ai_features import enrich_observation

    if starting_list is None:
        return lambda view: enrich_observation(view, catalog, semantics)
    from quorune.local_ai_profile import profiled_enricher

    def make(owner):
        def own(seat):
            if seat != owner:
                raise ValueError("Cross-seat deck lookup")
            return starting_list(seat)

        before = perf_counter()
        handler = profiled_enricher(catalog, semantics, own)
        timings[owner] = {"construction_ms": round((perf_counter() - before) * 1000, 4)}
        return handler

    handlers = {"pilot:" + s: make(s) for s in sorted(local)}

    def enrich(view):
        principal = view["principal"]
        if principal not in handlers:
            raise ValueError("Not a local principal")
        before = perf_counter()
        handlers[principal](view)
        timings[principal[6:]].setdefault("first_enrichment_ms", round((perf_counter() - before) * 1000, 4))

    return enrich


def _check_terminal(session, row):
    """The referee examines committed events only after both controllers have stopped."""
    if row["outcome"] not in {"win", "draw"}:
        return row
    from scripts.local_ai_eval import combat_integrity

    check = combat_integrity(session.state.events)
    counts = {key: check[key] for key in ("violations", "steps")}
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("Invalid combat integrity count")
    return {**row, "combat_integrity": counts,
            "outcome": "combat_integrity_failure" if counts["violations"] else row["outcome"]}


async def compare(session, local, factory, opponents, *, decisions, turns, checkpoint, public_moves=False,
                  starting_list=None):
    from quorune.runtime import GameActor
    from quorune.service import GameService
    from server.app import ProjectionHub
    from server.codex_seat_config import CodexSeatConfig
    from server.codex_seat_runner import run_codex_seats
    from server.local_ai import run_local_ai

    hub = ProjectionHub()
    accepted, rejected = Counter(), Counter()
    meter = _LocalMeter(factory)
    moves = []
    after = 0
    last_log = 0

    class MatchActor(GameActor):
        async def observe(self, principal, **kwargs):
            capture = await super().observe(principal, **kwargs)
            if kwargs.get("include_pilot_priority") and principal.startswith("pilot:"):
                opponents.schema.observe(principal[6:], capture["packet"])
            return capture

        async def pause_codex(self, reason, *, principal, revision, decision_id):
            result = await super().pause_codex(reason, principal=principal, revision=revision, decision_id=decision_id)
            if result["changed"]:
                opponents.schema.paused(reason, principal, revision, decision_id)
            return result

        async def command(self, principal, envelope, **kwargs):
            receipt = await super().command(principal, envelope, **kwargs)
            if receipt.ok and receipt.state_changed and not receipt.replayed:
                accepted[principal] += 1
            elif not receipt.ok:
                rejected[principal] += 1
            return receipt

    actor = MatchActor(GameService(session), publish_command_change=hub.notify)
    game = actor.game_id
    codex = {seat: CodexSeatConfig(MODEL, EFFORT, False, opponents.limit) for seat in opponents.bindings}
    if not local or not codex or set(local) & set(codex) or set(local) | set(codex) != set(session.state.turn_order):
        raise ValueError("Each seat must have exactly one controller")
    profile = {}
    enrich = _local_view(session.card_db, session.engine.semantics, local, starting_list, profile)
    active = True
    def start_opponents():
        return asyncio.create_task(run_codex_seats(
            game_id=game, actor=actor, hub=hub, seats=codex, provider=opponents,
            reserve_call=opponents.reserve, remember_thread=opponents.remember, require_thread=opponents.require,
            release_call=opponents.release, forget_thread=opponents.forget, starting_list=opponents.starting_list,
        ))

    codex_task = start_opponents()
    local_task = asyncio.create_task(run_local_ai(
        actor, hub, dict.fromkeys(local, 4), meter, bound=lambda: active,
        enrich=enrich,
    ))
    try:
        while True:
            version = hub.version(game)
            life = await actor.inspect()
            row = {"accepted": dict(accepted), "rejected": dict(rejected), "turn": life["turn_sequence"],
                   "commands": life["commands"], "winner": life["winner"], "codex": opponents.metrics(),
                   "local": {**meter.metrics(), "profile": profile}}
            if public_moves and monotonic() - last_log > 10:
                after = await _public_plays(actor, after, moves)
                last_log = monotonic()
            if public_moves:
                row["public_moves"] = moves
            if life["game_over"]:
                outcome = "draw" if life["draw"] else "win"
            elif opponents.stop:
                outcome = opponents.stop
            elif monotonic() >= opponents.deadline:
                outcome = "timeout"
            elif life["commands"] >= decisions:
                outcome = "decision_limit"
            elif life["turn_sequence"] > turns:
                outcome = "turn_limit"
            elif life["status"] != "active":
                pause = life.get("pause_reason") or {}
                if pause.get("kind") == "codex_pilot":
                    await codex_task
                    if await opponents.resume_schema_pause(actor):
                        hub.notify(game)
                        codex_task = start_opponents()
                        continue
                outcome = "local_pause" if pause.get("label", "").startswith("Local AI ") else (
                    "codex_pause" if pause.get("kind") == "codex_pilot" else "engine_pause")
            elif "arbiter" in life["pending_principals"]:
                outcome = "unsupported_engine"
            elif local_task.done() or codex_task.done():
                outcome = "local_stopped" if local_task.done() else "codex_stopped"
            else:
                checkpoint(row)
                with suppress(TimeoutError):
                    await hub.wait(game, version, timeout=min(2, max(.01, opponents.deadline - monotonic())))
                continue
            if public_moves:
                await _public_plays(actor, after, moves)
            final = {**row, "outcome": outcome, "codex": opponents.metrics()}
            break
    finally:
        active = False
        opponents.stop = opponents.stop or "stopped"
        for task in (local_task, codex_task):
            task.cancel()
        await asyncio.gather(local_task, codex_task, return_exceptions=True)
        await actor.close()
    return _check_terminal(session, final)


def run(args, path, decks):
    from quorune import CardDatabase
    from quorune.record import database_fingerprint
    from server.codex_lobby import CodexLobbySettings
    from server.codex_pilot_provider import CodexPilotProvider

    begin = monotonic()
    last = 0
    result = {
        "seed": args.seed, "model": MODEL, "effort": EFFORT, "first_player": "A",
        "controllers": {s: "codex" if s in args.codex else args.pilot for s in decks},
        "decks": {s: deck["name"] for s, deck in decks.items()},
        "limits": {name: getattr(args, name) for name in ("calls", "turns", "decisions", "seconds", "schema_resumes")},
        "pool": args.pool, "indices": [int(i) for i in args.decks.split(",")],
        "sources": source_receipts(args.pool),
    }

    def save(row, final=False):
        nonlocal last
        if final or monotonic() - last >= 10:
            last = monotonic()
            result.update(row, wall_s=round(last - begin, 3))
            write_json(path, result, compact=True, atomic=True)
            print(result["outcome"], "turn", row.get("turn"), "commands", row.get("commands"),
                  "calls", row.get("codex", {}).get("attempts", 0), "seconds", result["wall_s"], flush=True)

    try:
        result["outcome"] = "preparing"
        save({})
        if inspect_database(ROOT, argument=str(args.db)).status != "current":
            raise RuntimeError("A current pinned catalog is required")
        with CardDatabase(args.db) as db:
            attempts = []
            with offline(attempts):
                factory = local_factory(args.pilot)
                session = prepare(db, Trial(args.seed, args.pilot, decks, args.db, args.decisions))
                lists = starting_lists(db, decks, args.codex)
                local = set(decks) - set(lists)
                own_list = None
                if args.pilot == "next":
                    before = perf_counter()
                    own_list = starting_lists(db, decks, sorted(local)).__getitem__
                    result["local_list_prep_ms"] = round((perf_counter() - before) * 1000, 4)
                result["catalog_metadata"] = database_fingerprint(db)["metadata_hash"]
            if attempts:
                raise RuntimeError("Provider access during preparation")
            result["setup_s"] = round(monotonic() - begin, 3)
            result["outcome"] = "provider_preflight"
            home = approved_home()
            config = CodexLobbySettings.from_environment(os.environ)
            if not config:
                raise RuntimeError("No operator-configured pilot")

            def verify():
                if approved_home() != home:
                    raise RuntimeError("Pilot home changed")

            provider = CodexPilotProvider(config.binary, project_parent=config.project_parent)
            try:
                require_model(provider.catalog())
                result["catalog_verified"] = True
                result["outcome"] = "playing"
                opponents = Opponents(provider, session.state.game_id, lists, args.calls, begin + args.seconds, verify,
                                      schema_resumes=args.schema_resumes)
                row = asyncio.run(compare(session, local, factory, opponents, starting_list=own_list,
                                          decisions=args.decisions, turns=args.turns, checkpoint=save,
                                          public_moves=args.public_moves))
                row["codex"] = opponents.metrics()
            finally:
                provider.close()
    except Exception as exc:
        # A response body, capability or local launcher path must never be a benchmark artifact.
        row = {"outcome": result["outcome"] + "_failure", "error": type(exc).__name__}
    save(row, final=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play", action="store_true", help="Enable real GPT-6.3-Astra low opponent calls")
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--pool", choices=("demo", "development", "final"), default="demo",
                        help="Development combines demo, earlier evaluation and tune lists. Reserve final for frozen runs.")
    parser.add_argument("--decks", default="0,1", help="Two or four zero-based indices in the chosen pool")
    parser.add_argument("--public-moves", action="store_true", help="Include public plays from the spectator log")
    parser.add_argument("--codex", default="B", help="Opponent seat letters, e.g. B or BCD")
    parser.add_argument("--pilot", choices=("strategist", "next"), default="strategist")
    parser.add_argument("--seed", type=int, default=29001)
    parser.add_argument("--calls", type=int, default=5, help="Total attempt ceiling including retries, all opponents")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--decisions", type=int, default=1000)
    parser.add_argument("--turns", type=int, default=120)
    parser.add_argument("--schema-resumes", type=int, choices=range(6), default=2,
                        help="Resume at most this many distinct schema pauses, once per seat and revision")
    parser.add_argument("--out", type=Path, help="Fresh JSON path under the worktree's ignored local/ directory")
    args = parser.parse_args(argv)
    if not args.play:
        parser.error("Explicit --play is required for this separate online comparator")
    pool = deck_pool(args.pool)
    indices = args.decks.split(",")
    if len(indices) not in (2, 4) or any(not i.isdecimal() or int(i) >= len(pool) for i in indices):
        parser.error("Select two or four valid deck indices")
    decks = dict(zip("ABCD", [pool[int(i)] for i in indices]))
    if not (0 < len(set(args.codex)) == len(args.codex) and set(args.codex) < set(decks)):
        parser.error("Choose at least one distinct Codex seat and one local seat")
    if not 1 <= args.calls <= 1000 or min(args.seconds, args.decisions, args.turns) < 1:
        parser.error("Choose positive bounds and 1–1000 total calls")
    path = (args.out or ROOT / "local" / f"codex-{uuid4().hex}.json").resolve()
    if not path.is_relative_to(ROOT / "local") or path.suffix != ".json" or path.exists():
        parser.error("Choose an unused local/*.json result file")
    print(path, flush=True)
    return int(run(args, path, decks)["outcome"] not in {"win", "draw"})


if __name__ == "__main__":
    raise SystemExit(main())
