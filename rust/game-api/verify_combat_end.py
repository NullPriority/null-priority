"""Compare native combat cleanup with the pinned Python combat owner."""

import argparse
import ast
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from types import MethodType, SimpleNamespace

from verify_checkpoint_reader import python_reader
from verify_record_save import source_at
from verify_step_mana import pinned_reference
from verify_turn_schedule import reference as turn_reference


def load_combat_reference(repo, revision):
    scope, owners = pinned_reference(repo, revision)
    turn, turn_owners = turn_reference(repo, revision)
    owners.update(turn_owners)
    model = source_at(repo, revision, "quorune/model.py")
    tree = ast.parse(model)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "CombatState")
    # The archived input already carries typed combat facts. Fresh and
    # serialization are the only model behavior exercised by this witness.
    cls.body = [item for item in cls.body if not isinstance(item, ast.FunctionDef) or item.name != "__post_init__"]
    future = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == "__future__"]
    exec(compile(ast.Module(body=[*future, cls], type_ignores=[]), "quorune/model.py", "exec"), scope)
    engine = source_at(repo, revision, "quorune/engine.py")
    cls = next(node for node in ast.parse(engine).body if isinstance(node, ast.ClassDef) and node.name == "CommanderEngine")
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_finish_combat_phase")
    exec(compile(ast.Module(body=[method], type_ignores=[]), "quorune/engine.py", "exec"), scope)
    return scope, turn["TurnStepOwner"]._cancel_main_combat_delays, owners


def witness(scope, cancel, state, name, expiring_grant=None):
    cards = {key: SimpleNamespace(attacking=None, blocking=None, **{
        field: value for field, value in card.items() if field not in {"attacking", "blocking"}
    }) for key, card in state["cards"].items()}
    for key, card in state["cards"].items():
        cards[key].attacking, cards[key].blocking = card.get("attacking"), card.get("blocking")
    delays = [SimpleNamespace(**deepcopy(row)) for row in state["delayed_triggers"]]
    boundary = {key: state[key] for key in ("phase", "step", "turn_sequence", "revision",
                                            "event_sequence", "active_player", "turn_order")}
    boundary["revision"] += 1
    boundary["reason"] = "step or phase ended"
    sequence = state["event_sequence"] + 3
    draft = SimpleNamespace(**{key: value for key, value in boundary.items() if key not in {"reason", "event_sequence"}},
                            cards=cards, delayed_triggers=delays, events=[], event_sequence=sequence,
                            combat=scope["CombatState"].from_dict(deepcopy(state["combat"])))
    host = SimpleNamespace(state=draft, seats=state["turn_order"])
    host._all_visibility = MethodType(scope["_all_visibility"], host)
    host._update_yield_change_epochs = lambda event: None
    host._log = MethodType(scope["_log"], host)
    scope["_finish_combat_phase"](host)
    if expiring_grant is not None:
        cancel(host, {expiring_grant})
    changed = {key: vars(card) for key, card in cards.items()
               if state["cards"][key].get("attacking") is not None or state["cards"][key].get("blocking") is not None}
    expired = {index: vars(value) for index, value in enumerate(delays)
               if value.active != state["delayed_triggers"][index]["active"]}
    return {"name": name, "state": state, "boundary": boundary, "sequence": sequence, "expiring_grant": expiring_grant,
            "expected": {"card_updates": changed, "combat": draft.combat.to_dict(), "delayed_trigger_updates": expired,
                         "event": scope["event_for_trace"](draft.events[0], "debug")}}


def base_state():
    return {"game_id":"combat-fixture","phase":"combat","step":"end_combat","turn_sequence":11,"revision":80,
            "event_sequence":451,"active_player":"B","turn_order":["B", "A", "C"],"events":[],"capabilities":{},
            "cards":{
                "k1":{"object_id":"k1","ref":"z","attacking":"C","blocking":None,"tapped":True},
                "k9":{"object_id":"k9","ref":"a","attacking":None,"blocking":"k1","counter":{"ward":1}},
                "k0":{"object_id":"k0","ref":"new","attacking":None,"blocking":None},
            },
            "combat":{"attackers":{"k1":"C"},"blockers":{"k1":["k9"]},"defending_players":["A","C"],
                      "detached_blocker_ids":["k0"],"damage_sequence_id":"CD3","first_strike_step":True,
                      "damage_step_index":1},
            "delayed_triggers":[
                {"active":True,"condition":{"main_phase_combat_grant":"S2"},"extra":"kept"},
                {"active":True,"condition":{"main_phase_combat_grant":"S9"}},
                {"active":False,"condition":{"main_phase_combat_grant":"S2"}},
                {"active":True,"condition":{"other":"S2"}},
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path, required=True)
    args = parser.parse_args()
    scope, cancel, owners = load_combat_reference(args.repo, args.revision)
    _, state_hash, hash_owners = python_reader(args.repo, args.revision)
    owners.update(hash_owners)
    scheduled = base_state()
    scheduled["main_phase_extra_combats"] = {
        "schema_version": 1, "after_phase": "postcombat_main", "turn_sequence": 11,
        "pending": [], "engaged": True, "combat_grant": "S2",
    }
    cases = [witness(scope, cancel, scheduled, "clear-roles-and-bound-delay", "S2")]
    historical = base_state()
    historical["combat"].pop("detached_blocker_ids")
    cases.append(witness(scope, cancel, historical, "preserve-legacy-combat-shape"))
    for index, source in enumerate(json.loads(args.checkpoints.read_bytes())):
        data = (Path(source["path"]) / "checkpoint.json").read_bytes()
        if sha256(data).hexdigest() != source["checkpoint_sha256"]:
            raise ValueError("An archived combat fixture has changed")
        state = json.loads(data)["state"]
        # Reuse the actual battlefield and delayed-trigger wire shape in a
        # controlled combat exit regardless of the original saved step.
        subset = {key: state[key] for key in ("game_id","revision","turn_sequence","event_sequence","active_player",
                                             "turn_order","cards","combat","delayed_triggers")}
        subset.update(phase="combat", step="end_combat", events=[], capabilities={})
        cases.append(witness(scope, cancel, subset, f"retained-{index}"))
    for case in cases:
        case["state_hash"] = state_hash(case["state"])
        expected = deepcopy(case["state"])
        changed = case["expected"]
        expected["cards"].update(changed["card_updates"])
        expected["combat"] = changed["combat"]
        for index, row in changed["delayed_trigger_updates"].items():
            expected["delayed_triggers"][index] = row
        expected["event_sequence"] = changed["event"]["id"]
        case["after_hash"] = state_hash(expected)
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "combat-end-fixtures.json"
    path.write_text(json.dumps(cases, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path",
                    args.repo / "rust/game-api/Cargo.toml", "--test", "combat_end"),
                   env={**os.environ, "NULL_PRIORITY_COMBAT_END_FIXTURES": str(path)}, check=True)
    receipt = {"source_commit": args.revision, "source_owner_sha256": owners,
               "fixture_sha256": sha256(path.read_bytes()).hexdigest(), "controlled_cases": 2,
               "retained_checkpoint_projections": len(cases)-2,
               "scope": "Combat exit and grant-bound delayed-trigger expiry, before new step entry"}
    (args.output / "combat-end-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
