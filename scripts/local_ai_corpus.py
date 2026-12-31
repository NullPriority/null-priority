"""Audit the coverage of a deck pool without exporting rosters or game traces.

Only the supplied definitions are read. Each allowed definition is used in an
independent mirror opening with fresh seat-local state. These are coverage
probes and have no interpretation as estimates of competitiveness.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import time

from scripts import local_ai_eval as bench
from scripts.tooling_io import read_json, write_json


def definitions(path, include_removed=False):
    """Materialize only definitions from a single read-only SQLite snapshot."""
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as conn:
        conn.execute("PRAGMA query_only=ON")
        where = "" if include_removed else " WHERE library_removed_at IS NULL"
        rows = conn.execute("SELECT definition_json, library_removed_at IS NULL FROM decks" + where).fetchall()
    return rows


def inventory(rows, decode):
    totals, unique, copies = Counter(), {}, {}
    for row, active in rows:
        totals["records"] += 1
        totals["active"] += int(active)
        try:
            deck = decode(row)
            slots = tuple(sorted((r.board, r.name, r.quantity) for r in deck.entries))
            if not slots:
                totals["empty"] += 1
                continue
            key = tuple(sorted(deck.commanders)), slots
            unique.setdefault(key, deck)
            copies.setdefault(key, Counter())["active" if active else "removed"] += 1
        except (TypeError, LookupError, ValueError, AttributeError):
            totals["unreadable"] += 1
    totals["distinct"] = len(unique)
    totals["distinct_active"] = sum(c["active"] > 0 for c in copies.values())
    return totals, [(unique[k], copies[k]) for k in sorted(unique)]


def load(args, db):
    from quorune import parse_deck_text
    from quorune.deck import DeckDefinition

    if args.store:
        return inventory(definitions(args.store, args.include_removed),
                         lambda row: DeckDefinition.from_dict(json.loads(row)))
    return inventory(((r, True) for r in read_json(args.manifest)), lambda r: parse_deck_text(
        r["list"], commander=r["commander"], name="Probe", card_db=db,
    ))


def assess(db, deck, seats, report, counts, play):
    from quorune import CommanderSession, DeckLoader
    from quorune.commander_pairing import validated_commander_counts
    from quorune.local_ai_profile import compile_profile, starting_list
    from quorune.semantics import SemanticRegistry
    from quorune.session import PreparedDeckRules
    from server.deck_readiness import assess_deck, programs_ready
    from server.room_rules import BROWSER_REVIEW_PROFILE

    loader = DeckLoader(db)
    loader.resolve_names(deck)
    registry, programs = SemanticRegistry(), {}
    result = assess_deck(db, deck, registry=registry, checked_card_programs=programs)
    flags = dict(rules=result.get("card_rules_ready") is True, programs=programs_ready(result),
                 legal=not loader.validate_commander_deck(deck), registration=True)
    try:
        validated_commander_counts(db, registry, deck, strict_profile=BROWSER_REVIEW_PROFILE,
                                   registration_seat="A", mainboard_only=True)
    except ValueError:
        flags["registration"] = False
    admitted = all(flags.values())
    report["eligibility"].update({key: int(flag) for key, flag in flags.items()})
    report["eligibility"]["strict"] += int(result.get("trusted_only_ready") is True)
    report["eligibility"]["admitted"] += int(admitted)
    report["eligibility"]["admitted_active"] += int(admitted and counts["active"] > 0)
    report["eligibility"]["admitted_records"] += admitted * sum(counts.values())
    profile = compile_profile(starting_list(deck), db, registry)
    plans = [name for name, weight in profile.get("plans", {}).items() if weight >= .5]
    report["plans"].update(plans)
    report["profiles"]["compiled"] += 1
    report["profiles"]["no_strong_plan"] += int(not plans)
    report["profiles"]["mixed"] += int(len(plans) >= 2)
    if not admitted:
        return None
    report["admitted_plans"].update(plans)
    if not play:
        return None
    decks = {s: deepcopy(deck) for s in "ABCD"[:seats]}
    checked = PreparedDeckRules.from_preflight(db, deck, registry, result, programs)
    prepared = CommanderSession.prepare_rules(db, decks, review_profile=BROWSER_REVIEW_PROFILE,
                                             submitted_decks=(checked,) * seats if checked else None)
    return decks, prepared


def opening(db, prepared, seed, limit, report, latency):
    from quorune import SequentialPilotRunner
    from quorune.local_ai_next import NextPilot
    from quorune.local_ai_profile import starting_list
    from quorune.service import GameService
    from scripts.local_ai_gauntlet import open_game

    session = open_game(db, prepared, seed)
    details = {}
    meter = bench.MeasuredSession(GameService(session), details, starting_list=lambda s: starting_list(prepared[0][s]))
    runner = SequentialPilotRunner(
        meter, {f"pilot:{s}": bench.InstrumentedPilot(NextPilot(), meter) for s in prepared[0]},
        max_retries_per_decision=1,
    )
    try:
        while not session.state.game_over:
            if session.record_status == "paused":
                return "engine_pause"
            if runner.metrics.accepted_decisions >= limit:
                return "opening_bound"
            if not runner.step() and not session.state.game_over:
                return "stall"
        return "terminal"
    except Exception:
        if meter.task and meter.task.get("principal") == "arbiter":
            return "unresolved_rules"
        if runner.metrics.failed_actions > runner.metrics.retries:
            return "rejected"
        return "controller_failure" if details.get("stage") == "controller" else "engine_failure"
    finally:
        latency.extend(meter.decide_ms)
        report["decisions"].update(meter.kinds)
        report["actions"].update({k: meter.actions[k] for k in ("cast", "activate", "attack", "block", "pass",
                                                                   "land", "play_land")})
        report["policy"].update(meter.totals)
        report["policy"].update(accepted=runner.metrics.accepted_decisions, rejected=runner.metrics.failed_actions,
                                retries=runner.metrics.retries, seats_moved=len(meter.seat_actions))
        report["openings"]["played_nonpass"] += int(any(
            k in meter.actions for k in ("attack", "cast", "activate", "land", "play_land")
        ))
        report["openings"]["planned"] += int(meter.totals["continuations"] > 0)


def examine(args, db, blocked, directory):
    from quorune.rules.evidence import _capability_validation_snapshot
    from quorune.local_ai_next import NextPilot

    started, latency = time.monotonic(), []
    totals, decks = load(args, db)
    report = {k: Counter() for k in ("profiles", "plans", "admitted_plans", "eligibility", "openings",
                                      "outcomes", "decisions", "actions", "policy")}
    report.update(inventory=totals, seed=args.seed, seats=args.seats, actions_per_opening=args.commands,
                  controller=NextPilot.implementation_id, minimum_plan_weight=.5, checked=0)
    with db.pinned_reads(), _capability_validation_snapshot():
        for index, (deck, counts) in enumerate(decks):
            stage = "preparation"
            try:
                prepared = assess(db, deck, args.seats, report, counts, args.commands)
                if prepared:
                    stage = "initialization"
                    outcome = opening(db, prepared, args.seed + index, args.commands, report, latency)
                    report["outcomes"][outcome] += 1
            except Exception:
                # Exception strings may contain names or deck fragments. Only count failures.
                report["outcomes"][stage + "_failure"] += 1
            report.update(checked=index + 1, blocked=len(blocked), policy_ms=bench.distribution(latency),
                          elapsed_s=round(time.monotonic() - started, 2))
            if index % 5 == 0:
                print("Definitions checked", index + 1, "of", len(decks), "openings", sum(report["outcomes"].values()),
                      flush=True)
            write_json(directory / "progress.json", report, atomic=True)
    finished = report["outcomes"]["opening_bound"] + report["outcomes"]["terminal"]
    report.update(blocked=len(blocked), complete=True, clean=bool(
        decks and not blocked and not totals["unreadable"] and not totals["empty"]
        and not report["policy"]["rejected"] and not report["policy"]["fallback"]
        and report["profiles"]["compiled"] == len(decks)
        and sum(report["outcomes"].values()) == finished == (report["eligibility"]["admitted"] if args.commands else 0)
    ))
    write_json(directory / "summary.json", report, atomic=True)
    return report


def main(argv=None):
    from quorune import CardDatabase

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--store", type=Path)
    source.add_argument("--manifest", type=Path)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB"))
    parser.add_argument("--include-removed", action="store_true")
    parser.add_argument("--commands", type=int, default=36, help="Zero for a profile-only inventory")
    parser.add_argument("--seats", type=int, choices=(2, 4), default=2)
    parser.add_argument("--seed", type=int, default=118701)
    parser.add_argument("--out", type=Path, default=Path("local/ai-corpus"))
    args = parser.parse_args(argv)
    if not args.db or not args.db.is_file() or not 0 <= args.commands <= 4000 or (args.include_removed and not args.store):
        parser.error("Supply an installed card DB and a command limit between 0 and 4000. Only stores have removed rows.")
    folder = args.out.resolve() / str(time.time_ns())
    folder.mkdir(parents=True)
    print(folder, flush=True)
    with bench.offline(blocked := []), CardDatabase(args.db) as db:
        report = examine(args, db, blocked, folder)
    print("Completed", report["checked"], "admitted", report["eligibility"]["admitted"],
          "results", dict(report["outcomes"]), flush=True)
    return int(not report["clean"])


if __name__ == "__main__":
    raise SystemExit(main())
