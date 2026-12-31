"""Compare Rust step skip and entry state with the pinned Python turn owner."""

import argparse
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import MethodType, SimpleNamespace
from unittest.mock import patch

from verify_checkpoint_reader import python_reader
from verify_record_save import source_at


def witness(scope, state, name, static, selected=None, forecast=False):
    from quorune import forecast as forecast_owner, rad_counters, turn_skip_replacements, turn_step_owner, record
    from quorune.additional_end_step_model import AdditionalEndSteps
    from quorune.additional_beginning_model import AdditionalBeginningPhases
    from quorune.extra_combat_model import MainPhaseCombatSchedule as LegacyCombatSchedule
    from quorune.model import CombatState
    from quorune.rules.main_phase_combat_model import MainPhaseCombatSchedule
    from quorune.turn_skip_model import ScheduledTurnSkip

    state = {**state, "combat": CombatState.from_dict(state["combat"]).to_dict()}
    data = deepcopy(state)
    data["combat"] = CombatState.from_dict(data["combat"])
    data["scheduled_turn_skips"] = [ScheduledTurnSkip.from_dict(grant) for grant in data.get("scheduled_turn_skips", ())]
    for key in ("extra_combat_phases", "inserted_main_phase_count"):
        data.setdefault(key, 0)
    legacy = data.get("main_phase_extra_combats")
    data["main_phase_extra_combats"] = LegacyCombatSchedule.from_dict(legacy) if legacy else None
    beginning = data.get("additional_beginning_phases")
    data["additional_beginning_phases"] = AdditionalBeginningPhases.from_dict(beginning) if beginning else None
    schedule = data.get("main_phase_combat_schedule")
    data["main_phase_combat_schedule"] = MainPhaseCombatSchedule.from_dict(schedule) if schedule else None
    additional = data.get("additional_end_steps")
    data["additional_end_steps"] = (AdditionalEndSteps(additional["turn_sequence"], tuple(additional["entered"]),
                                                          tuple(additional["pending"])) if additional else None)
    data["players"] = {seat: SimpleNamespace(in_game=player.get("in_game", True))
                       for seat, player in data["players"].items()}
    data["stack"] = [SimpleNamespace(ref=item["ref"]) for item in data.get("stack", ())]
    data["delayed_triggers"] = [SimpleNamespace(**row) for row in data.get("delayed_triggers", ())]

    current = SimpleNamespace(**data, config=SimpleNamespace(), turn_history=None, continuous_effects=[])
    choices = []
    active_seats = [seat for seat in current.turn_order if current.players[seat].in_game]
    host = SimpleNamespace(state=current, seats=current.turn_order, active_seats=active_seats,
                           apnap_order=lambda: tuple(active_seats),
                           permissions=SimpleNamespace(issue=lambda **kwargs: choices.append(kwargs)),
                           _enter_step=lambda **kwargs: None)
    host.turn_steps = turn_step_owner.TurnStepOwner(host)
    host._combat_sides = MethodType(scope["_combat_sides"], host)
    host._log = MethodType(scope["_log"], host)
    host._all_visibility = MethodType(scope["_all_visibility"], host)
    host._update_yield_change_epochs = lambda event: None

    def next_ref(prefix):
        current.ref_counters[prefix] = current.ref_counters.get(prefix, 0) + 1
        return f"{prefix}{current.ref_counters[prefix]}"

    def applied_sources(_host, _active, step):
        for source in static.get(step, ()):
            yield SimpleNamespace(logical_object_id=source["logical_object_id"], ref=source["reference"]), \
                source["program_key"], source["handler_index"]

    def pre_entry_read(_host):
        if forecast:
            current.event_sequence += 1

    host._next_ref = next_ref
    with ExitStack() as mocks:
        for owner, key, replacement in (
            (turn_skip_replacements, "active_step_skip_sources", applied_sources),
            (turn_skip_replacements, "current_step_is_skipped", lambda h, a, s: bool(static.get(s))),
            (turn_step_owner, "expire_recipient_controller_untap_effects", lambda *_args: None),
            (turn_step_owner, "expire_next_end_step_play_permissions", lambda *_args, **_kwargs: None),
            (forecast_owner, "synchronize_forecast_reveals", pre_entry_read),
            (rad_counters, "collect_rad_trigger", lambda *_args: ()),
        ):
            mocks.enter_context(patch.object(owner, key, replacement))
        host.turn_steps.enter_step(boundary_replacement=selected)
    choice = None
    if choices:
        chosen, = choices
        seat, = chosen["actors"]
        choice = {"chooser": seat, "options": chosen["payload_by_actor"][seat]["options"],
                  "event_id": chosen["continuation"]["replacement_batch"]["events"][0]["event_id"]}
    keys = ("phase", "step", "phase_index", "event_sequence", "ref_counters", "active_player",
            "priority_player", "priority_passes")
    expected = {key: getattr(current, key) for key in keys}
    expected["annotations"] = current.annotations
    expected["combat"] = current.combat.to_dict()
    expected["scheduled_turn_skips"] = [grant.to_dict() for grant in current.scheduled_turn_skips]
    expected["inserted_main_phase_count"] = current.inserted_main_phase_count
    expected["additional_end_steps"] = current.additional_end_steps.to_dict() if current.additional_end_steps else None
    events = [record.event_for_trace(event, "debug") for event in current.events]
    return {"name":name,"input":state,"static_skips":static,"selected":selected,"forecast":forecast,
            "expected":expected,"events":events,"choice":choice}


def state(index, **extra):
    return {
        "game_id":"fixture-step-entry","phase":"precombat_main","step":"main","phase_index":index,
        "turn_sequence":12,"revision":91,"event_sequence":611,"active_player":"A",
        "turn_order":["A","C","B"],"players":{"A":{"in_game":True},"B":{"in_game":True},"C":{"in_game":False}},
        "combat":{},"events":[],"capabilities":{},"stack":[],"delayed_triggers":[],"annotations":[],
        "priority_player":None,"priority_passes":[],"ref_counters":{"CD":6},"scheduled_turn_skips":[],
        **extra,
    }


def grants(*rows):
    return [{"grant_id": key, "player": "A", "spec": {"boundary": boundary, "scope": scope, "count": 1},
             "turn_sequence": None if scope == "next" else 12}
            for key, boundary, scope in rows]


def controlled():
    scoped = {"upkeep": [{"logical_object_id":"p17.1","reference":"p17","program_key":"static_test","handler_index":1}]}
    skip_upkeep = state(1, phase="beginning", step="untap", scheduled_turn_skips=grants(("s2","upkeep","next")))
    repeating = "all_of_this_turn"
    draw = state(2, phase="beginning", step="upkeep", scheduled_turn_skips=grants(("s2", "draw", repeating)))
    repeated_draw = {**draw, "annotations": [{"kind": "turn.insert_steps", "turn": 12,
                                              "anchor": "upkeep", "entered": True, "pending": []}]}
    draw_sources = {"draw": scoped["upkeep"]}
    return [
        ("current-turn-draw", draw, {}, None, False),
        ("current-turn-precombat-main", state(3, phase="beginning", step="draw",
            scheduled_turn_skips=grants(("s3", "main", repeating))), {}, None, False),
        ("current-turn-postcombat-main", state(9, phase="combat", step="end_combat",
            scheduled_turn_skips=grants(("s3", "main", repeating))), {}, None, False),
        ("current-turn-extra-combat", state(4, extra_combat_phases=1,
            scheduled_turn_skips=grants(("s3", "combat", repeating))), {}, None, False),
        ("current-turn-first-draw-offer", repeated_draw, draw_sources, None, False),
        ("current-turn-second-draw-offer", repeated_draw, draw_sources, "s2", False),
        ("current-turn-static-then-repeat", repeated_draw, draw_sources, "static-skip:p17.1:static_test:1", False),
        ("legacy-combat-entry", state(4), {}, None, False),
        ("modern-combat-entry-with-forecast-event", state(4, combat={"detached_blocker_ids":[]}), {}, None, True),
        ("additional-end-step-instance", state(10, phase="ending", step="end_step",
            additional_end_steps={"schema_version":1,"turn_sequence":12,"entered":[0,2],"pending":[1]}), {}, None, False),
        ("cleanup-discards-end-step-queue", state(11, phase="ending", step="end_step",
            additional_end_steps={"schema_version":1,"turn_sequence":12,"entered":[0,1],"pending":[]}), {}, None, False),
        ("inserted-main-enters", state(9, phase="combat", step="end_combat",
            main_phase_combat_schedule={"main_phase":"precombat_main","pending":[],"active_phase":"postcombat_main",
                                        "reached_inserted_main":True}), {}, None, False),
        ("single-scheduled-skip", skip_upkeep, {}, None, False),
        ("static-only-skip", state(1, phase="beginning", step="untap"), scoped, None, False),
        ("scheduled-versus-static-choice", skip_upkeep, scoped, None, False),
        ("choose-static-preserves-scheduled-grant", skip_upkeep, scoped, "static-skip:p17.1:static_test:1", False),
        ("choose-scheduled-consumes-grant", skip_upkeep, scoped, "s2", False),
        ("all-of-next-turn-combat-skip", state(4, scheduled_turn_skips=grants(("s3","combat","all_of_next_turn"))), {}, None, False),
        ("departed-active-player-keeps-turn", state(4, players={"A":{"in_game":False},"B":{"in_game":True},"C":{"in_game":True}}),
            {}, None, False),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--checkpoints", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo))
    owners = {}
    for path in ("quorune/turn_step_owner.py","quorune/turn_skip_replacements.py","quorune/turn_skip_model.py",
                 "quorune/engine.py","quorune/team.py","quorune/rules/team_combat.py",
                 "quorune/rules/combat_window.py","quorune/turn_history.py","quorune/native_rules.py",
                 "quorune/replacement/model.py","quorune/replacement/ordering.py","quorune/model.py","quorune/record.py"):
        source = source_at(args.repo, args.revision, path)
        if (args.repo / path).read_bytes().replace(b"\r\n", b"\n") != source.replace(b"\r\n", b"\n"):
            raise ValueError(f"Source owner differs from the pinned reference: {path}")
        owners[path] = sha256(source).hexdigest()
    from quorune.engine import CommanderEngine
    scope = {key: getattr(CommanderEngine, key) for key in ("_log", "_all_visibility", "_combat_sides")}
    _, state_hash, hash_owners = python_reader(args.repo, args.revision)
    owners.update(hash_owners)
    cases = []
    for name, original, static, selected, forecast in controlled():
        observed = witness(scope, original, name, static, selected, forecast)
        observed["state_hash"] = state_hash(observed["input"])
        cases.append(observed)
    controlled_count = len(cases)
    offers = {case["name"]: case["choice"] for case in cases}
    for name, cursor in (("current-turn-first-draw-offer", 0), ("current-turn-second-draw-offer", 612),
                         ("current-turn-static-then-repeat", 612)):
        assert offers[name]["event_id"] == f"turn-boundary:12:2:after:{cursor}"
    assert offers["scheduled-versus-static-choice"]["event_id"] == "turn-boundary:12:1"
    if args.checkpoints:
        for index, record in enumerate(json.loads(args.checkpoints.read_bytes())):
            contents = (Path(record["path"]) / "checkpoint.json").read_bytes()
            if sha256(contents).hexdigest() != record["checkpoint_sha256"]:
                raise ValueError("An archived step-entry checkpoint changed")
            archived = json.loads(contents)["state"]
            original = {key: archived[key] for key in (
                "game_id", "phase", "step", "phase_index", "turn_sequence", "revision", "event_sequence",
                "active_player", "turn_order", "players", "combat", "stack", "priority_player", "priority_passes",
                "ref_counters", "additional_end_steps", "additional_beginning_phases", "main_phase_combat_schedule",
                "main_phase_extra_combats", "inserted_main_phase_count", "extra_combat_phases", "scheduled_turn_skips",
            ) if key in archived}
            original.update(events=[], capabilities={}, annotations=[], delayed_triggers=[])
            observed = witness(scope, original, f"archived-step-{index}", {}, None)
            observed["state_hash"] = state_hash(observed["input"])
            cases.append(observed)
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "step-entry-fixtures.json"
    path.write_text(json.dumps(cases, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path",
                    args.repo / "rust/game-api/Cargo.toml", "--test", "step_entry"),
                   env={**os.environ, "NULL_PRIORITY_STEP_ENTRY_FIXTURES": str(path)}, check=True)
    receipt = {"source_commit": args.revision, "sources": owners, "fixture_sha256": sha256(path.read_bytes()).hexdigest(),
               "controlled_cases": controlled_count, "retained_checkpoint_projections": len(cases) - controlled_count,
               "scope": "Step skip and identity, ordered entry event, and combat initialization"}
    (args.output / "step-entry-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
