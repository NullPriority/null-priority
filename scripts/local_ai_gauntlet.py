"""Matched local Commander trials. Only one seat changes in each replay of the control."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
import gc
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import sys
import time
import traceback

from scripts import local_ai_eval as bench
from scripts.tooling_io import read_json, sha256_file, write_json

ROOT = bench.ROOT
REFERENCE = "strategist"
CHALLENGER = "next"
CONTROL = "control"
TERMINAL = {"win", "draw"}
# These eight files define the frozen opponent. Normalize Git checkout line endings.
STRATEGIST_SOURCES = tuple(
    f"quorune/local_ai{suffix}.py"
    for suffix in ("", "_choices", "_combat", "_forecast", "_observation", "_planning", "_scoring", "_targets")
)
STRATEGIST = "cc3e2b18483ff8d1e72e0663ef07b6ca31059a9b9d95e36b8a4cf824cdc4b9e6"
FINAL = {2: (40601, 32, 39), 4: (40801, 16, 26)}


def strategist_digest():
    digest = hashlib.sha256()
    for source in STRATEGIST_SOURCES:
        path = ROOT / source
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def sources():
    pinned = [
        Path(__file__), ROOT / "quorune/session.py", ROOT / "quorune/service.py",
        ROOT / "quorune/oracle_ir.py", ROOT / "server/deck_readiness.py",
    ]
    return {**bench.source_fingerprints(), **{p.name: sha256_file(p) for p in pinned}}


def lineup(pool, seats, index, presets=()):
    """The anchor goes first. Rotate every deck through every seat across deals."""
    if seats not in (2, 4) or len(pool) < seats or index < 0:
        raise ValueError("Invalid table or deal index")
    size = len(pool)
    if presets:
        # Tuning only. Pair each new list with a previous demonstration opponent.
        width = seats // 2
        rows = []
        for i in range(width * index, width * (index + 1)):
            pair = [pool[i % size], presets[i % len(presets)]]
            rows.extend(reversed(pair) if (index + i // size) % 2 else pair)
    else:
        cycle = index // size
        if seats == 2:
            offsets = (0, 1 + cycle % (size - 1))
        elif size == 8:
            # Two balanced cyclic families, each pair meets three or four times.
            offsets = ((0, 1, 2, 4), (0, 1, 3, 5))[cycle % 2]
        else:
            offsets = range(4)
        rows = [pool[(index + offset) % size] for offset in offsets]
    return dict(zip("ABCD"[:seats], rows, strict=True))


def policies(seats, label):
    if label != CONTROL and label not in seats:
        raise ValueError("Unknown challenger seat")
    return {s: CHALLENGER if s == label else REFERENCE for s in seats}


def deal(pool, seats, index, seed, presets=()):
    decks = lineup(pool, seats, index, presets)
    order = [CONTROL, *decks]
    pivot = index % len(order)
    return dict(index=index, seed=seed + index, decks=decks, order=order[pivot:] + order[:pivot])


def describe(block):
    return {"index": block["index"], "seed": block["seed"], "order": block["order"], "first_player": "A",
            "seats": {s: d["name"] for s, d in block["decks"].items()}}


def prepare_block(db, roster):
    """Prepare once like a checked room. CommanderSession verifies the inputs on each reuse."""
    from quorune import CommanderSession, DeckLoader, parse_deck_text
    from quorune.rules.evidence import _capability_validation_snapshot
    from quorune.semantics import SemanticRegistry
    from quorune.session import PreparedDeckRules
    from server.deck_readiness import assess_deck, programs_ready
    from server.room_rules import BROWSER_REVIEW_PROFILE

    decks, checked = {}, []
    loader = DeckLoader(db)
    with db.pinned_reads(), _capability_validation_snapshot():
        for seat, row in roster.items():
            deck = parse_deck_text(row["list"], commander=row["commander"], name=row["name"], card_db=db)
            loader.resolve_names(deck)
            if loader.validate_commander_deck(deck):
                raise bench.AdmissionError(seat)
            registry, programs = SemanticRegistry(), {}
            report = assess_deck(db, deck, registry=registry, checked_card_programs=programs)
            if not programs_ready(report):
                raise bench.AdmissionError(seat)
            decks[seat] = deck
            checked.append(PreparedDeckRules.from_preflight(db, deck, registry, report, programs))
        rules = CommanderSession.prepare_rules(
            db, decks, review_profile=BROWSER_REVIEW_PROFILE,
            submitted_decks=tuple(checked) if all(checked) else None,
        )
    return decks, rules


def open_game(db, prepared, seed):
    from quorune import CommanderSession, GameConfig
    from server.room_rules import BROWSER_REVIEW_PROFILE

    decks, rules = prepared
    config = GameConfig(
        seed=seed, profile=GameConfig.commander_profile_for_count(len(decks)),
        review_profile=BROWSER_REVIEW_PROFILE, semantic_policy="trusted_only",
        starting_life=20 if len(decks) == 2 else 40, auto_pass_empty_priority=True,
        realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
        manual_active_main_phase=True, trace_level="debug",
    )
    return CommanderSession.create(db, deepcopy(decks), first_player="A", config=config, prepared_rules=rules)


def _receipt(block, label):
    return {**describe(block), "label": label, "seat_policies": policies(block["decks"], label),
            "stage": "preparation"}


def _failure(row, exc):
    # No error bodies, packets or capabilities in measurement artifacts.
    if isinstance(exc, bench.AdmissionError):
        row.update(outcome="admission_failure", rejected_seat=str(exc))
    else:
        row.update(outcome=row["stage"] + "_failure", error=type(exc).__name__,
                   where=[f"{Path(s.filename).name}:{s.lineno}" for s in traceback.extract_tb(exc.__traceback__)[-5:]])


def pilot(role):
    if role == REFERENCE:
        from quorune.local_ai import LocalPilot
        return LocalPilot(difficulty=4)
    if role == CHALLENGER:
        from quorune.local_ai_next import NextPilot
        return NextPilot()
    raise ValueError("Unrecognized policy")


def _game(db, prepared, row, path, limit):
    from quorune.service import GameService

    started = time.perf_counter()
    session = open_game(db, prepared, row["seed"])
    row["stage"] = "controller"
    pilots = {seat: pilot(p) for seat, p in row["seat_policies"].items()}

    def own_list(seat):
        if row["seat_policies"].get(seat) != CHALLENGER:
            return None
        from quorune.local_ai_profile import starting_list
        return starting_list(prepared[0][seat])

    row["setup_s"] = round(time.perf_counter() - started, 3)
    start = time.perf_counter()
    try:
        row["outcome"] = bench.play(GameService(session), pilots, limit, row, path, starting_list=own_list)
    finally:
        row["play_s"] = round(time.perf_counter() - start, 3)


def _worker(block, labels, directory, db_path, plan, sender):
    """One isolated block. Share prepared rules only, no game, pilot or memory reuse."""
    started = time.perf_counter()
    blocked = []
    pending = list(labels)
    try:
        with bench.offline(blocked):
            from quorune import CardDatabase

            if sources() != plan["sources"] or sha256_file(db_path) != plan["database_digest"]:
                raise RuntimeError("Runtime changed since the schedule was frozen")
            with CardDatabase(db_path) as db:
                prepared = prepare_block(db, block["decks"])
                for label in labels:
                    row = _receipt(block, label)
                    row["shared_setup_s"] = round(time.perf_counter() - started, 3) if label == labels[0] else 0
                    path = directory / f"{label}.json"
                    try:
                        _game(db, prepared, row, path, plan["decision_limit"])
                    except Exception as exc:
                        _failure(row, exc)
                    row.update(blocked=len(blocked), peak_mib=bench.peak_mib(),
                               wall_s=round(time.perf_counter() - started, 3))
                    if blocked:
                        row.pop("winner", None)
                        row["outcome"] = "offline_violation"
                    write_json(path, row, compact=True, atomic=True)
                    pending.pop(0)
                    sender.send(label)
                    blocked.clear()
                    started = time.perf_counter()
                    gc.collect()
    except Exception as exc:
        for offset, label in enumerate(pending):
            row = _receipt(block, label)
            _failure(row, exc)
            row.update(blocked=len(blocked) if offset == 0 else 0,
                       wall_s=0 if offset else round(time.perf_counter() - started, 3))
            if blocked:
                row["outcome"] = "offline_violation"
            write_json(directory / f"{label}.json", row, compact=True, atomic=True)
            sender.send(label)
    finally:
        sender.close()


def run_block(block, directory, db_path, plan):
    """Bound even an unresponsive native call. A timeout never awards a win."""
    directory.mkdir(parents=True, exist_ok=True)
    pending = []
    for label in block["order"]:
        path = directory / f"{label}.json"
        if not path.exists():
            pending.append(label)
        elif "outcome" not in (partial := read_json(path)):
            write_json(path, {**partial, "outcome": "interrupted", "wall_s": 0}, compact=True, atomic=True)
    context = multiprocessing.get_context("spawn")
    while pending:
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_worker, args=(block, list(pending), directory, db_path, plan, sender))
        process.start()
        sender.close()
        try:
            while pending:
                start = time.perf_counter()
                try:
                    if not receiver.poll(plan["timeout"]):
                        reason = "timeout"
                        break
                    if receiver.recv() != pending[0]:
                        raise ValueError("Out-of-order trial result")
                except EOFError:
                    reason = "worker_failure"
                    break
                pending.pop(0)
        finally:
            receiver.close()
            if not pending:
                process.join(10)
            if process.is_alive():
                process.kill()
            process.join()
        if pending:
            label = pending.pop(0)
            path = directory / f"{label}.json"
            row = read_json(path) if path.exists() else _receipt(block, label)
            row.pop("winner", None)
            row.update(outcome=reason, wall_s=round(time.perf_counter() - start, 3))
            write_json(path, row, compact=True, atomic=True)
    return {label: read_json(directory / f"{label}.json") for label in block["order"]}


def _pair_summary(rows):
    wins = sum(r["after"] for r in rows)
    controls = sum(r["before"] for r in rows)
    return dict(games=len(rows), wins=wins, control_wins=controls, net=wins - controls,
                gained=sum(r["after"] and not r["before"] for r in rows),
                lost=sum(r["before"] and not r["after"] for r in rows),
                draws=sum(r["draw"] for r in rows), rate=wins / len(rows) if rows else None)


def _validate(deal_spec, label, row):
    if (label not in deal_spec["order"] or row["label"] != label
            or any(row[k] != deal_spec[k] for k in ("index", "seed", "first_player", "seats"))
            or row["seat_policies"] != policies(deal_spec["seats"], label)):
        raise ValueError("Trial does not match the declared deal and policy assignment")
    if row["outcome"] == "win" and row.get("winner") not in row["seats"]:
        raise ValueError("Unrecognized winner")
    if row["outcome"] != "win" and row.get("winner") is not None:
        raise ValueError("Only a win has a winning seat")


def _policy_metrics(games):
    """All operational measurements include failures and repeated responses."""
    totals = defaultdict(Counter)
    tactics = defaultdict(Counter)
    samples = defaultdict(list)
    seats = defaultdict(lambda: defaultdict(list))
    rejected = Counter()
    for game in games:
        for seat, policy in game["seat_policies"].items():
            totals[policy].update(game.get("seat_actions", {}).get(seat, {}))
            tactics[policy].update(game.get("tactics", {}).get(seat, {}))
            times = game.get("seat_latency_ms", {}).get(seat, ())
            samples[policy].extend(times)
            seats[policy][seat].extend(times)
        for rejection in game.get("rejections", ()):
            rejected[game["seat_policies"][rejection["seat"]]] += 1
    return {
        policy: dict(decisions=len(samples[policy]), latency_ms=bench.distribution(samples[policy]),
                     actions=dict(totals[policy]), tactics=dict(tactics[policy]), rejected=rejected[policy],
                     seat_ms={s: bench.distribution(v) for s, v in seats[policy].items()})
        for policy in (REFERENCE, CHALLENGER)
    }


def compare(plan, blocks):
    """One counterfactual per seat. Only fully observed deals enter the paired score."""
    games, pairs, margins = [], [], []
    reused = plan.get("reused_controls", {})
    if reused and (plan.get("split") != "tune" or plan.get("primary")):
        raise ValueError("Every final control must be measured in this run")
    control_receipts = {}
    planned = {case["index"]: case for case in plan["deals"]}
    if set(blocks) - planned.keys():
        raise ValueError("Undeclared comparison block")
    for index, block in sorted(blocks.items()):
        spec = planned[index]
        for label, row in block.items():
            _validate(spec, label, row)
            if label == CONTROL:
                digest = _digest(row)
                if str(index) in reused:
                    if digest != reused[str(index)]:
                        raise ValueError("Tuning control no longer matches the approved receipt")
                    continue
                control_receipts[str(index)] = digest
            # The legacy aggregate expects a missing winner on draws and stops.
            games.append({k: v for k, v in row.items() if k != "winner" or v is not None})
        if set(block) != set(spec["order"]) or any(r["outcome"] not in TERMINAL for r in block.values()):
            continue
        control = block[CONTROL].get("winner")
        matched = [
            dict(index=index, seat=s, deck=name, seed=spec["seed"], control=control,
                 winner=block[s].get("winner"), draw=block[s]["outcome"] == "draw",
                 before=control == s, after=block[s].get("winner") == s)
            for s, name in spec["seats"].items()
        ]
        pairs.extend(matched)
        margins.append(_pair_summary(matched)["net"])

    def groups(field):
        return {key: _pair_summary([r for r in pairs if r[field] == key])
                for key in sorted({r[field] for r in pairs})}

    overall = _pair_summary(pairs)
    decks = groups("deck")
    for name, stats in decks.items():
        stats["net_without_focal_deck"] = overall["net"] - stats["net"]
        other_deals = [r for r in pairs if name not in planned[r["index"]]["seats"].values()]
        stats["net_without_matchups"] = _pair_summary(other_deals)["net"] if other_deals else None
    policy = _policy_metrics(games)
    metrics = bench.summary(games)
    duration = sum(r["wall_s"] for r in games)
    speed = policy[CHALLENGER]["latency_ms"]
    checks = {
        "primary_schedule": plan["primary"],
        "complete": len(margins) == len(planned),
        "clean": not metrics["invalid"] and not metrics["blocked"] and metrics["tripwire_reports"] == len(games),
        "latency": bool(speed and speed["p95"] < 20 and not metrics["over_budget"]),
        "win_target": overall["wins"] >= plan["win_target"],
        "deck_breadth": sum(r["net"] > 0 for r in decks.values()) * 2 > len(decks),
        "multiple_deals": sum(v > 0 for v in margins) > 1,
        "leave_one_deck_out": all(r["net_without_focal_deck"] > 0 for r in decks.values()),
        "leave_one_deal_out": bool(margins and overall["net"] > max(margins)),
    }
    return dict(summary=metrics, paired=overall, by_deck=decks, by_seat=groups("seat"), pairs=pairs,
                by_policy=policy, complete_deals=len(margins), planned_deals=len(planned),
                control_receipts=control_receipts, reused_controls=len(reused),
                positive_deals=sum(v > 0 for v in margins), negative_deals=sum(v < 0 for v in margins),
                neutral_deals=margins.count(0), checks=checks,
                games_per_worker_hour=round(sum(g["outcome"] in TERMINAL for g in games) * 3600 / duration, 3)
                if duration else None)


def render(report):
    scores, metrics = report["paired"], report["summary"]
    lines = [
        "# Matched Commander comparison", "",
        f"{report['complete_deals']} of {report['planned_deals']} deals completed. "
        f"Next won {scores['wins']} of {scores['games']} matched seat trials. "
        f"Strategist won {scores['control_wins']} from those seats in the controls.", "",
        "Each control uses Strategist in every seat. Each comparison replaces only one seat with Next. "
        "Draws give no seat a win. Only complete deals count toward paired scores. "
        "Replays sharing a deal are correlated.", "",
        f"Next gained {scores['gained']} wins and lost {scores['lost']} against matched control seats. "
        f"Across complete deals, {report['positive_deals']} improved, {report['neutral_deals']} tied "
        f"and {report['negative_deals']} declined.", "",
        "| Focal deck | Trials | Next wins | Control wins | Change | Change excluding this deck’s seats |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, row in report["by_deck"].items():
        label = " ".join(name.splitlines()).replace("|", "\\|")
        lines.append(f"| {label} | {row['games']} | {row['wins']} | {row['control_wins']} | "
                     f"{row['net']:+d} | {row['net_without_focal_deck']:+d} |")
    lines += [
        "", "## Reliability and speed", "",
        f"{report['reused_controls']} controls reused from a prior tuning run. "
        "Only fresh games contribute to the operational measurements below.", "",
        f"{metrics['accepted']} accepted commands, {metrics['invalid']} rejected commands, "
        f"{metrics['fallback']} fallbacks, {metrics['over_budget']} policy overruns and "
        f"{metrics['blocked']} blocked external calls. Outcomes across all attempts follow.", "",
        *[f"- {outcome.replace('_', ' ')} ({count})" for outcome, count in metrics["outcomes"].items()],
        "", "Policy timings include retries. Strategist timings cover fresh controls and "
        "opposing seats. The JSON also records per-seat timing, full command latency, "
        "stops, throughput, source checks and the operational and performance targets.", "",
        "| Policy | Calls | p50 ms | p95 ms | Max ms | Rejections |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for policy, row in report["by_policy"].items():
        timing = row["latency_ms"] or dict(p50="—", p95="—", max="—")
        lines.append(f"| {policy.title()} | {row['decisions']} | {timing['p50']} | {timing['p95']} | "
                     f"{timing['max']} | {row['rejected']} |")
    if not report["checks"]["same_source"]:
        lines.extend(["", "**Source changed during this run. Repeat on an unchanged version.**"])
    return "\n".join(lines) + "\n"


def _free_gib():
    if sys.platform == "win32":
        import ctypes

        class Memory(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), ("values", ctypes.c_uint64 * 7)]

        memory = Memory()
        memory.size = ctypes.sizeof(memory)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            return memory.values[1] / (1 << 30)
    elif sys.platform.startswith("linux"):
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / (1 << 20)
    return None


def _run_schedule(out, plan, blocks, args):
    """A fresh child owns each matched deal. Do not fill the machine past its RAM reserve."""
    active, done = {}, {}
    completed = out / "summary.json"
    previous = read_json(completed).get("elapsed_s", 0) if completed.exists() else 0
    start = time.perf_counter()
    waiting = []
    for block in blocks:
        directory = out / f"deal-{block['index']:04d}"
        receipts = {label: read_json(path) for label in block["order"]
                    if (path := directory / f"{label}.json").is_file()}
        if len(receipts) == len(block["order"]) and all("outcome" in row for row in receipts.values()):
            done[block["index"]] = receipts
        else:
            waiting.append((block, directory))
    reason = None
    with ThreadPoolExecutor(args.workers) as pool:
        while True:
            if sources() != plan["sources"]:
                reason = "source_changed"
            if waiting and not reason:
                available = _free_gib()
                slots = args.workers - len(active)
                if available is not None:
                    slots = min(slots, max(0, math.floor(available - args.reserve_gib)))
                for _ in range(slots):
                    if not waiting:
                        break
                    block, directory = waiting.pop(0)
                    future = pool.submit(run_block, block, directory, args.db, plan)
                    active[future] = block["index"]
                if not active:
                    reason = "memory_pause"
            if active:
                ready, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in ready:
                    index = active.pop(future)
                    done[index] = future.result()
                    print(index, {s: r.get("winner") or r["outcome"] for s, r in done[index].items()}, flush=True)
            report = compare(plan, done)
            report["elapsed_s"] = round(previous + time.perf_counter() - start, 3)
            report["stop"] = reason
            report["checks"]["same_source"] = sources() == plan["sources"] and reason != "source_changed"
            if not active and not waiting and plan.get("control_inputs"):
                if plan["control_inputs"] != _control_inputs():
                    report["checks"]["same_source"] = False
                    report["stop"] = reason = "source_changed"
            report["targets_met"] = all(report["checks"].values())
            write_json(completed, report, atomic=True)
            (out / "scorecard.md").write_text(render(report), encoding="utf-8")
            if not active and (reason or not waiting):
                return report


def _digest(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _control_inputs():
    """Only challenger-only modules may vary across repeated tuning runs."""
    exclude = {f"quorune/local_ai_{name}.py" for name in (
        "next", "next_choices", "next_combat", "turn", "value", "weights",
        "dynamics", "branches", "response", "combinations",
    )}
    paths = [Path(__file__), Path(bench.__file__), ROOT / "scripts/tooling_io.py"]
    paths.extend(p for p in ROOT.glob("_quorune_rules_native*") if p.is_file())
    if (ROOT / "run.py").is_file():
        paths.append(ROOT / "run.py")
    for package in ("quorune", "server"):
        paths.extend(p for p in (ROOT / package).rglob("*") if p.suffix in (".py", ".json") and p.is_file())
    files = {rel: sha256_file(p) for p in paths if (rel := p.relative_to(ROOT).as_posix()) not in exclude}
    return _digest([sys.version, sys.platform, files])


def _load_controls(plan, directory):
    """Read a complete, matching, clean tuning run. Never authorize a primary comparison."""
    if plan.get("split") != "tune" or plan.get("primary"):
        raise ValueError("Control reuse is restricted to tuning")
    previous = read_json(directory / "plan.json")
    summary = read_json(directory / "summary.json")
    if ({k: v for k, v in previous.items() if k != "sources"} !=
            {k: v for k, v in plan.items() if k != "sources"}
            or not plan.get("control_inputs") or summary.get("stop")
            or not all(summary["checks"].get(k) for k in ("same_source", "clean", "complete"))):
        raise ValueError("Controls require the same clean tuning schedule, data, budget and source")
    controls = {}
    for spec in plan["deals"]:
        index = spec["index"]
        row = read_json(directory / f"deal-{index:04d}" / "control.json")
        _validate(spec, CONTROL, row)
        if (summary["control_receipts"].get(str(index)) != _digest(row)
                or row["outcome"] not in TERMINAL or row.get("blocked") != 0 or row.get("accepted", 0) < 1
                or any(row.get(k) for k in ("invalid", "retries", "over_budget", "budget_exhausted", "fallback"))):
            raise ValueError(f"Previous control for deal {index} is missing, changed or unreliable")
        controls[index] = row
    return controls


def build_plan(args):
    if strategist_digest() != STRATEGIST:
        raise ValueError("The frozen Strategist source differs from the comparison reference")
    pool = [row for row in read_json(args.manifest) if row["split"] == args.split]
    presets = [d for p in bench.DECKS for d in read_json(p)] if args.with_presets else []
    if args.split == "final" and (len(pool) != 8 or presets):
        raise ValueError("The prespecified final schedule uses eight held-out lists and no presets")
    if len({d["name"] for d in pool + presets}) != len(pool + presets):
        raise ValueError("Comparison deck names must identify one list each")
    seed, deals, target = FINAL[args.seats]
    start = args.start_index
    initial = args.seed if args.seed is not None else seed - (1000 if args.split == "tune" else 0)
    count = args.deals if args.deals is not None else (1 if args.split == "tune" else deals)
    blocks = [deal(pool, args.seats, i, initial, presets) for i in range(start, start + count)]
    plan = {
        "split": args.split, "split_digest": _digest(pool), "presets_digest": _digest(presets) if presets else None,
        "seats": args.seats, "seed": initial, "deals": list(map(describe, blocks)),
        "starting_life": 20 if args.seats == 2 else 40, "decision_limit": args.max_decisions,
        "timeout": args.timeout, "database_digest": sha256_file(args.db),
        "sources": sources(), "reference": STRATEGIST, "win_target": target,
        "primary": args.split == "final" and not start and count == deals and seed == initial
                   and args.timeout == 1800 and args.max_decisions == 4000,
    }
    if args.split == "tune":
        plan["control_inputs"] = _control_inputs()
    return plan, blocks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--manifest", type=Path, default=ROOT / "examples/local-ai-challengers.json")
    parser.add_argument("--split", choices=("tune", "final"), required=True)
    parser.add_argument("--with-presets", action="store_true", help="Interleave previous demo opponents in tune only")
    parser.add_argument("--seats", type=int, choices=(2, 4), required=True)
    parser.add_argument("--deals", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--workers", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--reserve-gib", type=int, default=3)
    parser.add_argument("--max-decisions", type=int, default=4000)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--out", type=Path, default=ROOT / "local/ai-gauntlet")
    parser.add_argument("--resume", type=Path, help="Continue an idle prior run, preserving all terminal and failed receipts")
    parser.add_argument("--controls-from", type=Path,
                        help="Tuning only. Reuse a matched clean run's reference games and exclude their timings")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if (args.deals is not None and args.deals < 1 or args.start_index < 0 or args.reserve_gib < 0
            or min(args.timeout, args.max_decisions) < 1 or not args.db.is_file()):
        parser.error("Provide an existing catalog, positive limits, and nonnegative start index and RAM reserve")
    plan, blocks = build_plan(args)
    controls = _load_controls(plan, args.controls_from) if args.controls_from else {}
    if controls:
        plan["reused_controls"] = {str(i): _digest(row) for i, row in controls.items()}
    if args.dry_run:
        print(json.dumps(plan, sort_keys=True, indent=2))
        return 0
    out = args.resume or args.out / str(time.time_ns())
    if args.resume:
        if read_json(out / "plan.json") != plan:
            parser.error("The source, roster, rules data, budget or schedule differs from the frozen plan")
    else:
        out.mkdir(parents=True)
        write_json(out / "plan.json", plan, atomic=True)
        for index, row in controls.items():
            write_json(out / f"deal-{index:04d}" / "control.json", row, atomic=True)
    print(out, flush=True)
    report = _run_schedule(out, plan, blocks, args)
    print(json.dumps({k: report[k] for k in ("stop", "paired", "checks", "targets_met")}))
    return int(bool(report["stop"] or not all(report["checks"][k] for k in ("same_source", "clean", "complete"))))


if __name__ == "__main__":
    raise SystemExit(main())
