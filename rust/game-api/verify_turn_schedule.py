"""Compare native phase and step scheduling with the pinned Python owner."""

import argparse
import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import MethodType, ModuleType, SimpleNamespace

from verify_record_save import source_at


SCHEDULE_FIELDS = {
    "additional_beginning_phases": "AdditionalBeginningPhases",
    "additional_end_steps": "AdditionalEndSteps",
    "main_phase_extra_combats": "LegacyCombats",
    "main_phase_combat_schedule": "MainPhaseCombatSchedule",
}
COMBAT_FIELDS = {"had_attacking_creature": False, "attackers": {}, "first_strike_step": False, "damage_step_index": 0}


def reference(repo, revision):
    module = ModuleType("_null_priority_turn_reference")
    sys.modules[module.__name__] = module
    scope = vars(module)
    scope.update(dataclass=dataclass, replace=replace, Mapping=Mapping, Sequence=Sequence,
                 StateInvariantError=ValueError, _generated_wire=lambda *args: None, StackItem=object)
    digests = {}

    def load(path, names, methods=None):
        source = source_at(repo, revision, path)
        digests[path] = sha256(source).hexdigest()
        tree = ast.parse(source)
        declarations = []
        for node in tree.body:
            target = (
                node.name if isinstance(node, ast.ClassDef) else
                ast.unparse(node.target) if isinstance(node, ast.AnnAssign) else
                ast.unparse(node.targets[0]) if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
            )
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                declarations.append(node)
            if target in names:
                if target == "TurnStepOwner" and methods is not None:
                    node.body = [item for item in node.body if isinstance(item, ast.FunctionDef) and item.name in methods]
                    if {item.name for item in node.body} != methods:
                        raise ValueError("The turn-step owner no longer matches the reference extraction")
                declarations.append(node)
        exec(compile(ast.Module(body=declarations, type_ignores=[]), path, "exec"), scope)

    load("quorune/additional_beginning_model.py", {"AdditionalBeginningPhases"})
    load("quorune/additional_end_step_model.py", {"AdditionalEndSteps", "EndStepInstance", "END_STEP_BOUNDARY"})
    load("quorune/extra_combat_model.py", {"MainPhaseInsertion", "MainPhaseCombatSchedule",
                                          "MAIN_PHASES", "MAIN_PHASE_COMBAT_GRANT_FIELD"})
    scope["LegacyCombats"] = scope["MainPhaseCombatSchedule"]
    load("quorune/rules/main_phase_combat_model.py", {"MainPhaseCombatSchedule", "MAIN_PHASES", "POSTCOMBAT_MAIN",
                                                    "_EXTRA_COMBAT", "_INSERTED_PHASES"})
    load("quorune/turn_step_owner.py", {"TurnStepOwner", "TURN_STEPS", "_END_STEP_INDEX",
                                       "_COMBAT_START_INDEX", "_COMBAT_END_INDEX"},
         methods={"advance_step", "_advance_main_phase_combat_schedule", "_next_start_or_end_index",
                  "_next_main_phase_insertion", "_phase_index_after_combat", "_cancel_main_combat_delays"})
    model = source_at(repo, revision, "quorune/model.py")
    digests["quorune/model.py"] = sha256(model).hexdigest()
    state = next(node for node in ast.parse(model).body if isinstance(node, ast.ClassDef) and node.name == "GameState")
    complete = next(node for node in state.body if isinstance(node, ast.FunctionDef) and node.name == "complete_upkeep")
    exec(compile(ast.Module(body=[complete], type_ignores=[]), "quorune/model.py", "exec"), scope)
    return scope, digests


def decode_wire(scope, key, data):
    definition = scope[SCHEDULE_FIELDS[key]]
    if key == "additional_end_steps":
        return definition(data["turn_sequence"], tuple(data["entered"]), tuple(data["pending"]))
    return definition.from_dict(data)


def project_scope(data):
    members = {key: data[key] for key in (
        "phase", "step", "phase_index", "turn_sequence", "upkeep_completed", "extra_combat_phases",
        "inserted_main_phase_count", *SCHEDULE_FIELDS,
    ) if data.get(key) is not None}
    members["combat"] = {key: data.get("combat", {}).get(key, default) for key, default in COMBAT_FIELDS.items()}
    return members


def witness(scope, name, data):
    original = project_scope(data)
    initial = {**original, "extra_combat_phases": original.get("extra_combat_phases", 0),
               "inserted_main_phase_count": original.get("inserted_main_phase_count", 0),
               "upkeep_completed": original.get("upkeep_completed")}
    for key in SCHEDULE_FIELDS:
        initial[key] = decode_wire(scope, key, original[key]) if key in original else None
    initial["combat"] = SimpleNamespace(**initial["combat"])
    state = SimpleNamespace(**initial)
    state.complete_upkeep = MethodType(scope["complete_upkeep"], state)
    legacy = state.main_phase_extra_combats
    state.delayed_triggers = [SimpleNamespace(active=True, condition={"main_phase_combat_grant": legacy.combat_grant})] \
        if legacy and legacy.combat_grant else []
    owner = scope["TurnStepOwner"]()
    owner.state = state
    calls = []
    held_triggers = (object(),)

    def enter(*, held_triggers=()):
        phase, step = scope["TURN_STEPS"][state.phase_index]
        calls.append({"kind": "enter", "phase": phase, "step": step, "carry_held_triggers": bool(held_triggers)})

    def finish_combat():
        calls.append("finish_combat")
        state.combat = SimpleNamespace(**COMBAT_FIELDS)

    owner._host = SimpleNamespace(
        _clear_mana=lambda *, reason: calls.append(reason),
        _finish_combat_phase=finish_combat,
    )
    owner.enter_step = enter
    owner.finish_cleanup = lambda: calls.append({"kind": "finish_cleanup"})
    owner.advance_step(held_triggers=held_triggers)
    assert calls[0] == "step or phase ended"
    projected = project_scope(vars(state) | {
        "combat": vars(state.combat),
        **{key: getattr(state, key).to_dict() if getattr(state, key) is not None else None
           for key in SCHEDULE_FIELDS},
    })
    for key in ("extra_combat_phases", "inserted_main_phase_count"):
        if not projected.get(key):
            projected.pop(key, None)
    cancelled = next((trigger.condition["main_phase_combat_grant"] for trigger in state.delayed_triggers
                      if not trigger.active), None)
    return {"name": name, "input": original, "expected": {"schedule": projected, "entry": calls[-1],
            "finish_combat": "finish_combat" in calls, "cancel_combat_grant": cancelled}}


def controlled_witnesses(scope):
    table = scope["TURN_STEPS"]

    def state(phase, step, **overrides):
        return {"phase_index": table.index((phase, step)), "phase": phase, "step": step,
                "turn_sequence": 14, **overrides}

    for phase, step in table:
        yield witness(scope, f"ordinary-{phase}-{step}", state(phase, step))
    cases = [
        ("completes-upkeep", state("beginning", "upkeep", upkeep_completed=False)),
        ("attack-disappeared", state("combat", "declare_attackers", combat={"had_attacking_creature":True})),
        ("current-attacker", state("combat", "declare_attackers", combat={"attackers":{"a":"B"}})),
        ("first-strike", state("combat", "combat_damage", combat={"first_strike_step":True})),
        ("second-damage", state("combat", "combat_damage", combat={"first_strike_step":True,"damage_step_index":1})),
        ("extra-combat", state("combat", "end_combat", extra_combat_phases=2,
                              combat={"had_attacking_creature":True,"attackers":{"a":"B"}})),
        ("repeat-end-step", state("ending", "end_step", additional_end_steps={
            "schema_version":1,"turn_sequence":14,"entered":[0],"pending":[2,1]})),
        ("end-step-queue-exhausted", state("ending", "end_step", additional_end_steps={
            "schema_version":1,"turn_sequence":14,"entered":[0,2,1],"pending":[]})),
        ("begin-queued-beginning", state("postcombat_main", "main",
            additional_beginning_phases={"pending":2,"active":False,"draws_completed":0})),
        ("begin-again", state("beginning", "draw",
            additional_beginning_phases={"pending":1,"active":True,"draws_completed":3})),
        ("finish-final-beginning", state("beginning", "draw",
            additional_beginning_phases={"pending":0,"active":True,"draws_completed":2})),
        ("inserted-combat-before-first-combat", state("precombat_main", "main", main_phase_combat_schedule={
            "main_phase":"precombat_main","active_phase":None,"pending":["combat","postcombat_main"]})),
        ("inserted-main-after-combat", state("combat", "end_combat", main_phase_combat_schedule={
            "main_phase":"precombat_main","active_phase":"combat","pending":["postcombat_main"]})),
        ("inserted-main-resumes-original-combat", state("postcombat_main", "main", main_phase_combat_schedule={
            "main_phase":"precombat_main","active_phase":"postcombat_main","pending":[],"reached_inserted_main":True})),
        ("inserted-beginning-after-main", state("postcombat_main", "main", main_phase_combat_schedule={
            "main_phase":"postcombat_main","active_phase":None,"pending":["beginning","combat"]},
            additional_beginning_phases={"pending":1,"active":False,"draws_completed":0})),
        ("inserted-beginning-to-combat", state("beginning", "draw", main_phase_combat_schedule={
            "main_phase":"postcombat_main","active_phase":"beginning","pending":["combat"]},
            additional_beginning_phases={"pending":1,"active":True,"draws_completed":2})),
        ("legacy-extra-combat", state("precombat_main", "main", main_phase_extra_combats={
            "schema_version":1,"after_phase":"precombat_main","turn_sequence":14,
            "pending":[{"kind":"combat","grant":"s1"},{"kind":"main","grant":None}],"engaged":False,"combat_grant":None})),
        ("legacy-finish-combat", state("combat", "end_combat", main_phase_extra_combats={
            "schema_version":1,"after_phase":"postcombat_main","turn_sequence":14,
            "pending":[{"kind":"main","grant":None}],"engaged":True,"combat_grant":"s1"})),
        ("legacy-finish-extra-before-normal-combat", state("combat", "end_combat", main_phase_extra_combats={
            "schema_version":1,"after_phase":"precombat_main","turn_sequence":14,
            "pending":[],"engaged":True,"combat_grant":"s1"}, extra_combat_phases=1)),
        ("legacy-beginning", state("postcombat_main", "main", main_phase_extra_combats={
            "schema_version":1,"after_phase":"precombat_main","turn_sequence":14,
            "pending":[{"kind":"beginning","grant":None}],"engaged":True,
            "combat_grant":None,"reached_added_main":True},
            additional_beginning_phases={"pending":2,"active":False,"draws_completed":0})),
        ("legacy-end-extra-schedule", state("combat", "end_combat", main_phase_extra_combats={
            "schema_version":1,"after_phase":"postcombat_main","turn_sequence":14,
            "pending":[],"engaged":True,"combat_grant":"s1"})),
    ]
    for name, data in cases:
        yield witness(scope, name, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    scope, owners = reference(args.repo, args.revision)
    cases = list(controlled_witnesses(scope))
    original_count = len(cases)
    retained = []
    if args.checkpoints:
        for index, row in enumerate(json.loads(args.checkpoints.read_bytes())):
            path = Path(row["path"]) / "checkpoint.json"
            snapshot = path.read_bytes()
            if sha256(snapshot).hexdigest() != row["checkpoint_sha256"]:
                raise ValueError("An archived turn checkpoint changed")
            state = json.loads(snapshot)["state"]
            cases.append(witness(scope, f"retained-{index}", state))
            retained.append({"checkpoint_sha256": row["checkpoint_sha256"], "revision": state["revision"]})
    fixtures = args.output / "turn-schedule-fixtures.json"
    fixtures.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path",
                    args.repo / "rust/game-api/Cargo.toml", "--test", "turn_schedule"),
                   env={**os.environ, "NULL_PRIORITY_TURN_SCHEDULE_FIXTURES": str(fixtures)}, check=True)
    receipt = {"source_commit": args.revision, "source_owner_sha256": owners,
               "fixture_sha256": sha256(fixtures.read_bytes()).hexdigest(),
               "controlled_cases": original_count, "retained_checkpoints": retained,
               "scope": "Scheduling through selection of the next step, before its entry actions"}
    (args.output / "turn-schedule-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
