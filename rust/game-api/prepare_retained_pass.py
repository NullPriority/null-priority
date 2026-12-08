"""Prepare a same-step priority catalog from a verified opening checkpoint."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def prepare_opening(database, semantics, manifest, events, witness):
    from quorune.mana_undo import clear_mana_undo_stack
    from quorune.model import YieldPolicy
    from quorune.record import _restore_replay_engine, event_from_record
    from quorune.record_checkpoint import authoritative_state_hash
    from quorune.turn_priority_model import priority_window_holds_from_record
    from quorune.turn_priority_owner import current_turn_controller, land_play_permission_options

    # The Python preparation consumes the prior state and input preferences.
    # The recorded resulting state and its offers are kept for comparison.
    reference = json.loads(witness.read_bytes())
    before = reference["states"]["before"]
    command = reference["command"]
    assert command["action"] == "pass"
    preferences = command.get("priority_window_holds", {})
    engine = _restore_replay_engine(database, deepcopy(before["state"]), semantics, manifest)
    state = engine.state
    if authoritative_state_hash(state) != before["state_hash"]:
        raise ValueError("The preparation is outside the verified opening state")
    actor = state.priority_player
    active = state.active_seats()
    if actor not in active or state.game_over:
        raise ValueError("The preparation requires a live priority decision")
    passed = [*state.priority_passes, actor]
    if set(active) <= set(passed) or len(set(passed)) != len(passed):
        raise ValueError("The selected pass needs stack resolution or time advancement")
    target = active[(active.index(actor) + 1) % len(active)]
    holds = priority_window_holds_from_record(preferences, state.turn_order)

    event_boundary = state.event_sequence
    state.events = [event_from_record(deepcopy(row)) for row in events if row["id"] <= event_boundary]
    state.pending_decision = None
    state.capabilities.clear()
    state.priority_player = target
    state.priority_passes = passed
    state.revision += 1
    state.event_sequence += 2
    clear_mana_undo_stack(state.players[actor].stats)
    state.players[actor].yield_policy = YieldPolicy()
    frozen = authoritative_state_hash(state)
    if engine._stabilize() or authoritative_state_hash(state) != frozen:
        raise ValueError("The handoff needs additional state-based actions or triggers")
    player = state.players[target]
    prior_stats = deepcopy(player.stats.get("decision_optimization"))
    offers = engine._priority_action_hints(target)
    optimizations = deepcopy(player.stats.get("decision_optimization", {}))
    if prior_stats is None:
        player.stats.pop("decision_optimization", None)
    else:
        player.stats["decision_optimization"] = prior_stats
    if authoritative_state_hash(state) != frozen:
        raise ValueError("Preparing the catalog modified additional authoritative state")
    controller = current_turn_controller(state, target)
    hold = holds.get(controller or target)
    window = {
        "offers": offers,
        "controller": controller,
        "held": hold is not None and hold.matches(state, controller or target),
        "lands": len(land_play_permission_options(engine, target)),
        "optimization": optimizations,
    }
    return {
        "version": 1,
        "game_id": before["state"]["game_id"],
        "before_hash": before["state_hash"],
        "before_revision": before["revision"],
        "semantics_fingerprint": manifest["semantics_fingerprint"],
        "runtime_trust": manifest["runtime_trust"],
        "holds": preferences,
        "windows": {target: window},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("record", "catalog", "reader", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    parser.add_argument("--witness", type=Path, required=True, action="append",
                        help="Repeat for additional openings of the same saved match")
    args = parser.parse_args()
    started = perf_counter()
    sys.path.insert(0, str(args.reader))
    from quorune.carddb import CardDatabase
    from quorune.record import ENGINE_VERSION, RECORD_SCHEMA_VERSION, _read_jsonl, semantics_fingerprint, verified_replay_inputs
    from quorune.rules.evidence import _capability_validation_snapshot

    with CardDatabase(args.catalog) as database, _capability_validation_snapshot():
        manifest, semantics = verified_replay_inputs(
            args.record, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
            engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
        )
        events = _read_jsonl(args.record / "events.jsonl")
        setup_ms = 1000 * (perf_counter() - started)
        for witness in args.witness:
            begin = perf_counter()
            plan = prepare_opening(database, semantics, manifest, events, witness)
            wire = canonical(plan)
            output = args.output if len(args.witness) == 1 else args.output / f"{witness.stem}-prepared.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(wire)
            window_ms = 1000 * (perf_counter() - begin)
            print(json.dumps({"revision": plan["before_revision"], "prepared_windows": len(plan["windows"]),
                              "bytes": len(wire), "sha256": sha256(wire).hexdigest(),
                              "shared_setup_ms": setup_ms, "opening_preparation_ms": window_ms,
                              "preparation_ms": setup_ms + window_ms}), flush=True)
