"""Bounded, offline Commander trials. Run with python -m scripts.local_ai_eval."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import itertools
import math
import multiprocessing
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import traceback
from unittest.mock import patch

from scripts.tooling_io import read_json, sha256_file, write_json


ROOT = Path(__file__).resolve().parents[1]
DECKS = (ROOT / "web/src/localAiDecks.json", ROOT / "examples/local-ai-evaluation-decks.json")


def source_fingerprints():
    paths = [
        Path(__file__), ROOT / "quorune/projection_decisions.py", ROOT / "quorune/cast_payment_projection.py",
        ROOT / "quorune/characteristic_read_frames.py", ROOT / "quorune/compiler/p2_face_registry.py",
        *sorted((ROOT / "quorune").glob("local_ai*.py")),
    ]
    return {path.name: sha256_file(path) for path in paths}


@contextmanager
def offline(attempts):
    """Fail at the provider or transport boundary, including localhost."""
    def blocked(*args, **kwargs):
        attempts.append("blocked")
        raise RuntimeError("Model or network access attempted during offline evaluation")

    with ExitStack() as stack:
        for owner, method in ((socket.socket, "connect"), (socket.socket, "connect_ex"), (subprocess, "Popen")):
            stack.enter_context(patch.object(owner, method, blocked))
        from quorune import ManualJsonPilot, SubprocessJsonPilot
        from server.codex_pilot_provider import CodexPilotProvider

        for owner, method in (
            (CodexPilotProvider, "choose"), (CodexPilotProvider, "catalog"),
            (ManualJsonPilot, "decide"), (SubprocessJsonPilot, "decide"),
        ):
            stack.enter_context(patch.object(owner, method, blocked))
        yield


def peak_mib():
    if sys.platform == "win32":
        import ctypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                        ("peak", ctypes.c_size_t), ("rest", ctypes.c_size_t * 7)]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb,
        ):
            return None
        return round(counters.peak / (1 << 20), 1)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 << 20 if sys.platform == "darwin" else 1024), 1)


def distribution(samples):
    ordered = sorted(samples)
    if not ordered:
        return None
    return {label: round(ordered[math.ceil(len(ordered) * p) - 1], 3)
            for label, p in (("p50", 0.5), ("p95", 0.95), ("max", 1))}


@dataclass(frozen=True)
class Trial:
    seed: int
    policy: str
    decks: dict
    db: Path
    decisions: int


def table(pool, seats, number):
    """Adjacent pairs of games rotate the same pod, then advance through all lists."""
    pod, rotation = divmod(number, 2)
    rotation += 2 * (pod // (len(pool) // math.gcd(len(pool), seats)))
    indices = [(pod * seats + seat) % len(pool) for seat in range(seats)]
    return {seat: pool[indices[(index + rotation) % seats]]
            for index, seat in enumerate("ABCD"[:seats])}


class AdmissionError(Exception):
    pass


def prepare(db, trial, *, submitted=None):
    from quorune import CommanderSession, DeckLoader, GameConfig, parse_deck_text
    from server.deck_readiness import assess_deck, programs_ready
    from server.room_rules import BROWSER_REVIEW_PROFILE

    decks = {}
    loader = DeckLoader(db)
    for seat, row in trial.decks.items():
        deck = parse_deck_text(row["list"], name=row["name"], commander=row["commander"], card_db=db)
        loader.resolve_names(deck)
        if loader.validate_commander_deck(deck) or not programs_ready(assess_deck(db, deck)):
            raise AdmissionError(seat)
        decks[seat] = deck
        if submitted is not None and seat in submitted:
            from quorune.local_ai_profile import starting_list
            submitted[seat] = starting_list(deck)
    config = GameConfig(
        seed=trial.seed, profile=GameConfig.commander_profile_for_count(len(decks)),
        review_profile=BROWSER_REVIEW_PROFILE, semantic_policy="trusted_only",
        starting_life=20 if len(decks) == 2 else 40,
        auto_pass_empty_priority=True, realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
        manual_active_main_phase=True, trace_level="debug",
    )
    return CommanderSession.create(db, decks, first_player="A", config=config)


def enrich(session, packet):
    from quorune.local_ai_features import enrich_observation

    if packet is not None and packet["principal"] != "arbiter":
        enrich_observation(packet, session.card_db, session.engine.semantics)


def action_tags(observation, decision, response):
    """Measure visible choices only. These counts are proxies, never causal win credit."""
    state = observation["state"]
    own = decision["actor"]
    cards = {row["id"]: row for p in state.get("players", {}).values() for row in p.get("bf", ())}
    choices = response.choices
    tags = Counter()
    if decision["kind"] == "priority" and state.get("stack") and state["stack"][0].get("ctl") != own:
        tags["opposing_stack_windows"] += 1
        tags["responses"] += int(response.action_id != "pass")
    if decision["kind"] == "combat.blockers":
        for blocker, attackers in choices.get("blocks", {}).items():
            for attacker in attackers if isinstance(attackers, list) else [attackers]:
                guard, incoming = cards.get(blocker, {}), cards.get(attacker, {})
                if all(type(c.get(k)) is int for c in (guard, incoming) for k in ("p", "q")):
                    tags["blocks_with_stats"] += 1
                    tags["favorable_by_stats"] += int(guard["p"] >= incoming["q"] and incoming["p"] < guard["q"])
    targets = choices.get("targets")
    if isinstance(targets, dict):
        opponents = {row["id"]: row.get("p") for s, p in state.get("players", {}).items() if s != own
                     for row in p.get("bf", ()) if type(row.get("p")) is int}
        for refs in targets.values():
            for ref in refs:
                if ref in opponents:
                    tags["opposing_creatures_targeted"] += 1
                    tags["highest_power_targeted"] += int(opponents[ref] == max(opponents.values()))
    return tags


class MeasuredSession:
    """Send the runner's responses through the same command checks as the browser."""

    def __init__(self, service, result, *, starting_list=None):
        self.prepare_view = None
        if starting_list is not None:
            from quorune.local_ai_profile import profiled_enricher
            self.prepare_view = profiled_enricher(
                service.session.card_db, service.session.engine.semantics, starting_list,
            )
        self.service = service
        self.session = service.session
        self.result = result
        self.attempts_ms = []
        self.decide_ms = []
        self.submitted_ms = []
        self.turn_ms = Counter()
        self.actions = Counter()
        self.seat_actions = {}
        self.seat_latency = {}
        self.tactics = {}
        self.kinds = Counter()
        self.examples = {}
        self.totals = Counter()
        self.task = None

    def __getattr__(self, attr):
        return getattr(self.session, attr)

    def finish_projection(self):
        if self.prepare_view is not None and self.task and self.task.get("principal", "").startswith("pilot:"):
            self.prepare_view(self.task)
        else:
            enrich(self.session, self.task)

    def next_task(self):
        self.start = time.perf_counter()
        self.task = self.session.next_task(full=True)
        self.finish_projection()
        return self.task

    def packet(self, principal):
        self.start = time.perf_counter()
        self.task = self.session.packet(principal, full=True)
        self.finish_projection()
        return self.task

    def act(self, principal, payload):
        from quorune.service import CommandEnvelope

        task = self.task
        envelope = CommandEnvelope.from_mapping({
            "protocol_version": task["v"], "game_id": task["state"]["game"]["id"],
            "command_id": f"evaluation-{len(self.attempts_ms)}", "decision_id": task["decision"]["id"],
            "action_id": payload["action_id"], "capability": task["decision"]["cap"],
            "expected_view_revision": task["state"]["rev"], "choices": self.response.choices,
        })
        before = time.perf_counter()
        turn = self.state.turn_sequence
        self.attempts_ms.append((before - self.start) * 1000)
        self.turn_ms[turn] += self.attempts_ms[-1]
        result = self.service.command(envelope, principal=principal)
        self.submitted_ms.append((time.perf_counter() - self.start) * 1000)
        if result.ok:
            self.actions[self.last["action"]] += 1
            self.seat_actions.setdefault(self.last["seat"], Counter())[self.last["action"]] += 1
            self.examples.setdefault(self.last["action"], self.last)
            self.tactics.setdefault(self.last["seat"], Counter()).update(self.tags)
        else:
            self.result.setdefault("rejections", []).append({**self.last, "code": result.code})
        return result

    def invoke(self, pilot, observation, decision, memory):
        self.result["stage"] = "controller"
        self.kinds[decision["kind"]] += 1
        self.last = {"turn": self.state.turn_sequence, "seat": decision["actor"], "kind": decision["kind"]}
        self.result["last"] = self.last
        begin = time.perf_counter()
        response = pilot.decide(observation, {k: v for k, v in decision.items() if k != "cap"}, memory)
        self.decide_ms.append((time.perf_counter() - begin) * 1000)
        self.seat_latency.setdefault(self.last["seat"], []).append(self.decide_ms[-1])
        self.tags = action_tags(observation, decision, response)
        self.totals["over_budget"] += self.decide_ms[-1] > pilot.milliseconds
        response.validate()
        self.response = response
        offer = next((option for option in decision["legal_actions"] if option["id"] == response.action_id), {})
        action = offer.get("kind") or offer.get("action") or decision["kind"]
        if action in {"attack", "block"} and not response.choices.get({"attack": "attackers", "block": "blocks"}[action]):
            action = "empty_" + action
        self.last.update(action=action, plan=response.plan)
        for metric in ("candidates", "expansions", "fallback", "budget_exhausted"):
            self.totals[metric] += int(pilot.last_metrics[metric])
        self.totals["skipped_candidates"] += pilot.last_metrics.get("skipped", 0)
        for metric in ("alternatives", "continuations", "forecasts", "combat_nodes"):
            self.totals[metric] += pilot.last_metrics.get(metric, 0)
        self.result["stage"] = "engine"
        return response

    def snapshot(self, metrics):
        self.result.update(
            accepted=metrics.accepted_decisions, invalid=metrics.failed_actions, retries=metrics.retries,
            attempts=metrics.action_attempts, skipped=metrics.pass_only_windows_skipped,
            decisions=dict(self.kinds), actions=dict(self.actions), examples=self.examples, **self.totals,
            seat_actions=self.seat_actions, tactics=self.tactics,
            seat_latency_ms={s: [round(t, 4) for t in samples] for s, samples in self.seat_latency.items()},
            turns=self.state.turn_sequence, turn_ms=[round(v, 3) for k, v in self.turn_ms.items() if k],
            attempt_ms=[round(v, 3) for v in self.attempts_ms],
            decide_ms=[round(v, 3) for v in self.decide_ms],
            submitted_ms=[round(v, 3) for v in self.submitted_ms],
            policy_ms=round(metrics.latency_ms, 3), peak_mib=peak_mib(),
        )


class InstrumentedPilot:
    def __init__(self, pilot, measurement):
        self.pilot = pilot
        self.measurement = measurement
        self.provider_id = getattr(pilot, "provider_id", "local")
        self.implementation_id = getattr(pilot, "implementation_id", "local")

    def decide(self, observation, decision, memory):
        return self.measurement.invoke(self.pilot, observation, decision, memory)


def combat_integrity(events):
    """Inspect completed step ordinals only, outside the controller.

    A regular combat has one damage step. First or double strike may create a
    second one. An additional combat has a fresh declaration, even in the same
    turn. State-based choices do not reset an existing combat's step count.
    """
    observed = violations = 0
    turn, seen, split = None, set(), None
    for event in events:
        if event.code not in ("combat.attack", "combat.damage"):
            continue
        if event.code == "combat.attack" or event.turn_sequence != turn:
            turn, seen, split = event.turn_sequence, set(), None
        if event.code == "combat.attack":
            continue
        observed += 1
        position = event.details.get("damage_step")
        first = event.details.get("first_strike_step")
        if (type(first) is not bool or type(position) is not int or position not in (1, 2)
                or position != len(seen) + 1
                or (position == 2 and not first) or (split is not None and first != split)):
            violations += 1
        else:
            seen.add(position)
            split = first
    return {"steps": observed, "violations": violations}


def play(service, pilots, limit, result, path, *, starting_list=None):
    from quorune import SequentialPilotRunner

    session = service.session
    measured = MeasuredSession(service, result, starting_list=starting_list)
    runner = SequentialPilotRunner(
        measured, {f"pilot:{seat}": InstrumentedPilot(pilot, measured) for seat, pilot in pilots.items()},
        max_retries_per_decision=1,  # The browser worker also allows two attempts.
    )
    checkpoint = time.monotonic()
    result["stage"] = "engine"
    try:
        while not session.state.game_over:
            if session.record_status == "paused":
                result["boundary"] = (session.pause_reason or {}).get("kind")
                return "unsupported_engine_failure"
            if runner.metrics.accepted_decisions >= limit:
                return "decision_limit"
            if not runner.step() and not session.state.game_over:
                return "stall"
            if time.monotonic() - checkpoint >= 15:
                measured.snapshot(runner.metrics)
                write_json(path, result, compact=True, atomic=True)
                checkpoint = time.monotonic()
        result["combat_integrity"] = combat_integrity(session.state.events)
        if result["combat_integrity"]["violations"]:
            return "combat_integrity_failure"
        if session.state.draw:
            return "draw"
        if session.state.winner in pilots:
            result["winner"] = session.state.winner
            return "win"
        return "unclassified_terminal"
    except Exception:
        if measured.task and measured.task["principal"] == "arbiter":
            result["stage"] = "unsupported_engine"
        elif runner.metrics.failed_actions > runner.metrics.retries:
            result["stage"] = "controller"
        raise
    finally:
        measured.snapshot(runner.metrics)


def seat_policies(policy, seats):
    """Keep deal, seat, starting player and deck fixed while swapping evaluators."""
    if "-vs-" not in policy:
        return dict.fromkeys(seats, policy)
    return dict(zip(seats, policy.split("-vs-"), strict=True))


LEVELS = ("learner", "standard", "tactical", "strategist")
SELECTABLE = (*LEVELS, "navigator")


def policy_pilot(factory, policy, index):
    if policy == "navigator":
        from quorune.local_ai_next import NextPilot
        return NextPilot()
    if policy == "random":
        return factory(random_seed=index + 1)
    if policy in LEVELS:
        return factory(difficulty=LEVELS.index(policy) + 1)
    if policy not in {"cheap", "enhanced"}:
        raise ValueError("Unrecognized pilot comparison")
    return factory(enhanced=policy == "enhanced")


def worker(trial, path):
    result = {"stage": "preparation", "sources": source_fingerprints()}
    started = time.perf_counter()
    blocked = []
    try:
        with offline(blocked), ExitStack() as resources:
            from quorune import CardDatabase
            from quorune.local_ai import LocalPilot
            from quorune.service import GameService

            db = resources.enter_context(CardDatabase(trial.db))
            policies = seat_policies(trial.policy, trial.decks)
            submitted = {seat: None for seat, role in policies.items() if role == "navigator"}
            session = prepare(db, trial, submitted=submitted)
            result["setup_s"] = round(time.perf_counter() - started, 3)
            result["seat_policies"] = policies
            pilots = {
                seat: policy_pilot(LocalPilot, policy, i)
                for i, (seat, policy) in enumerate(policies.items())
            }
            play_started = time.perf_counter()
            try:
                result["outcome"] = play(GameService(session), pilots, trial.decisions, result, path,
                                         starting_list=submitted.get if submitted else None)
            finally:
                result["play_s"] = round(time.perf_counter() - play_started, 3)
    except AdmissionError as error:
        result.update(outcome="admission_failure", rejected_seat=str(error))
    except Exception as error:
        # Never persist a response body, private packet, raw capability, or exception message.
        result.update(outcome=result["stage"] + "_failure", error=type(error).__name__,
                      where=[f"{Path(row.filename).name}:{row.lineno}" for row in traceback.extract_tb(error.__traceback__)[-6:]])
    if blocked:
        result["outcome"] = "offline_violation"
    result.update(blocked=len(blocked), peak_mib=peak_mib())
    write_json(path, result, compact=True, atomic=True)


def run(trial, path, timeout):
    started = time.perf_counter()
    process = multiprocessing.get_context("spawn").Process(target=worker, args=(trial, path))
    process.start()
    try:
        process.join(timeout)
        timeout_hit = process.is_alive()
    finally:
        if process.is_alive():
            process.kill()
            process.join()
    row = read_json(path) if path.exists() else {}
    if timeout_hit or process.exitcode or "outcome" not in row:
        row["outcome"] = "timeout" if timeout_hit else "worker_failure"
    row.update(seed=trial.seed, policy=trial.policy, wall_s=round(time.perf_counter() - started, 3),
               seats={seat: deck["name"] for seat, deck in trial.decks.items()})
    write_json(path, row, compact=True, atomic=True)
    return row


def summary(rows):
    result = {"outcomes": dict(Counter(row["outcome"] for row in rows)),
              "games": len(rows), "wall_s": distribution(row["wall_s"] for row in rows),
              "peak_mib": max((row["peak_mib"] for row in rows if row.get("peak_mib")), default=None)}
    for key in ("attempt_ms", "submitted_ms", "turn_ms", "decide_ms", "play_s", "setup_s"):
        if key.endswith("_s"):
            result[key] = distribution(row[key] for row in rows if key in row)
            continue
        result[key] = distribution(itertools.chain.from_iterable(row.get(key, ()) for row in rows))
    for key in ("accepted", "invalid", "attempts", "retries", "fallback", "candidates", "expansions",
                "budget_exhausted", "over_budget", "blocked", "turns", "skipped", "skipped_candidates",
                "alternatives", "continuations", "forecasts", "combat_nodes"):
        result[key] = sum(row.get(key, 0) for row in rows)
    for key in ("decisions", "actions"):
        result[key] = dict(sum((Counter(row.get(key, {})) for row in rows), Counter()))
    result["wins"] = dict(Counter(row["seats"][row["winner"]] for row in rows if "winner" in row))
    result["policy_wins"] = dict(Counter(
        row["seat_policies"][row["winner"]] for row in rows if "winner" in row and "seat_policies" in row
    ))
    result["tripwire_reports"] = sum("blocked" in row for row in rows)
    result["invalid_rate"] = result["invalid"] / result["attempts"] if result["attempts"] else None
    invocations = sum(result["decisions"].values())
    result["fallback_rate"] = result["fallback"] / invocations if invocations else None
    return result


def duel_schedule(pool, seed):
    """Every unordered pair twice, reversing initiative on the same seed."""
    for index, (left, right) in enumerate(itertools.combinations(pool, 2)):
        yield seed + index, "ab", {"A": left, "B": right}
        yield seed + index, "ba", {"A": right, "B": left}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--manifest", action="append", type=Path, help="Override preset and held-out JSON arrays")
    parser.add_argument("--out", type=Path, default=ROOT / "local/ai-evaluation")
    parser.add_argument("--policies", nargs="+", choices=(*SELECTABLE, "enhanced", "cheap", "random",
                                                     "enhanced-vs-cheap", "cheap-vs-enhanced"),
                        default=["strategist"])
    parser.add_argument("--seats", type=int, choices=(2, 4), default=4)
    scheduling = parser.add_mutually_exclusive_group()
    scheduling.add_argument("--games", type=int, default=1)
    scheduling.add_argument("--round-robin", action="store_true",
                            help="Play every pair of submitted decks twice, exchanging seats. Requires --seats 2.")
    parser.add_argument("--start-index", type=int, default=0, help="Resume or reproduce a specific rotation")
    parser.add_argument("--seed", type=int, default=29001)
    parser.add_argument("--timeout", type=int, default=600, help="Wall-clock seconds per isolated game")
    parser.add_argument("--max-decisions", type=int, default=4000)
    args = parser.parse_args()
    if args.start_index < 0 or min(args.timeout, args.max_decisions, args.games) < 1 or not args.db.is_file():
        parser.error("Require a local card database and positive limits")
    if args.round_robin and (args.seats != 2 or args.start_index != 0):
        parser.error("Round robin requires two seats and the complete schedule")
    if args.seats != 2 and any("-vs-" in policy for policy in args.policies):
        parser.error("Paired policies require --seats 2")
    if len(set(args.policies)) != len(args.policies):
        parser.error("Choose each policy at most once")
    manifests = args.manifest or DECKS
    pool = [deck for path in manifests for deck in read_json(path)]
    if len(pool) < args.seats:
        parser.error("Provide one list per seat")
    out = args.out / str(time.time_ns())
    out.mkdir(parents=True)
    print(out, flush=True)
    report = {
        "manifests": {path.name: sha256_file(path) for path in manifests},
        "timeout": args.timeout, "decision_limit": args.max_decisions, "start_index": args.start_index,
        "seed": args.seed, "seats": args.seats,
        "sources": source_fingerprints(),
    }
    rows = []
    indices = range(args.start_index, args.start_index + args.games)
    rotation = ((args.seed + i, "", table(pool, args.seats, i)) for i in indices)
    lineups = duel_schedule(pool, args.seed) if args.round_robin else rotation
    report["schedule"] = "round_robin" if args.round_robin else "rotation"
    report["expected_games"] = len(args.policies) * (
        len(pool) * (len(pool) - 1) if args.round_robin else args.games)
    for seed, leg, lineup in lineups:
        for policy in args.policies:
            trial = Trial(seed, policy, lineup, args.db, args.max_decisions)
            suffix = f"-{leg}" if leg else ""
            row = run(trial, out / f"{trial.seed}-{policy}{suffix}.json", args.timeout)
            rows.append(row)
            report["by_policy"] = {
                p: summary([r for r in rows if r["policy"] == p]) for p in args.policies
            }
            write_json(out / "summary.json", report, atomic=True)
            print(trial.seed, policy, row["outcome"], row.get("winner", "-"), row.get("accepted", 0),
                  row["wall_s"], row.get("error", ""), flush=True)
    return int(any(row["outcome"] not in {"win", "draw"} or row["invalid"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
