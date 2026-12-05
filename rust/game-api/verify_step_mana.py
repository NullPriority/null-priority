"""Compare native boundary mana loss with the pinned Python player and log owners."""

import argparse
import ast
import copy
from collections.abc import Mapping, MutableMapping, Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import MethodType, ModuleType, SimpleNamespace
from typing import Any, ClassVar

from verify_record_save import source_at


class BoundDependencies(ast.NodeTransformer):
    def visit_ImportFrom(self, node):
        if node.level and [name.name for name in node.names] in (
            ["CREATURE_SUBTYPES"], ["current_mana_retention"],
        ):
            return None
        return node


def pinned_reference(repo, revision):
    module = ModuleType("_null_priority_step_mana_reference")
    sys.modules[module.__name__] = module
    scope = vars(module)
    scope.update(dataclass=dataclass, field=field, asdict=asdict, replace=replace, StrEnum=StrEnum, json=json, copy=copy,
                 Any=Any, ClassVar=ClassVar, Mapping=Mapping, MutableMapping=MutableMapping, Sequence=Sequence)
    owners = {}

    def selected(path, names, methods=None):
        source = source_at(repo, revision, path)
        owners[path] = sha256(source).hexdigest()
        tree = ast.parse(source)
        found = set()
        output = []
        for node in tree.body:
            target = (node.name if isinstance(node, (ast.ClassDef, ast.FunctionDef))
                      else ast.unparse(node.targets[0]) if isinstance(node, ast.Assign) and len(node.targets) == 1
                      else None)
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                output.append(node)
            if target in names:
                output.append(node)
                found.add(target)
            if methods and isinstance(node, ast.ClassDef) and node.name == "CommanderEngine":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name in methods:
                        output.append(item)
                        found.add(item.name)
        if found != names | (methods or set()):
            raise ValueError(f"The pinned mana reference changed in {path}")
        selected_tree = BoundDependencies().visit(ast.Module(body=output, type_ignores=[]))
        exec(compile(selected_tree, path, "exec"), scope)

    selected("quorune/creature_subtypes.py", {"_PINNED_CREATURE_SUBTYPES", "CREATURE_SUBTYPES"})
    selected("quorune/util.py", {"normalize_mana_bundle"})
    selected("quorune/mana_spend_rules.py", {
        "_PREFIX", "_COMMANDER_SCRY_PREFIX", "_COMMANDER_ENTRY_COUNTER_PREFIX", "_CommanderCastMana",
        "CommanderScryMana", "CommanderEntryCounterMana", "decode_source_bound_cast_mana",
        "ManaSpendRuleKind", "PaidManaHasteLifetime", "_HASTE_LIFETIMES", "ManaSpendRule",
        "is_typed_mana_spend_rule", "decode_mana_spend_rule",
    })
    selected("quorune/mana_provenance.py", {
        "MANA_PROVENANCE_KEY", "RETAIN_RED_MANA_UNTIL_CLEANUP", "_RESTRICTED_MANA_KEY",
        "_COLORS", "ManaProvenanceError", "ManaProvenanceLot", "_legacy_restricted_lots",
        "mana_provenance_lots", "_raise_lot_shape", "_restricted_summary", "_store_lots",
        "TURN_POOL_COLOR_STAT", "clear_step_mana",
    })
    selected("quorune/mana_undo.py", {"_STAT_KEY", "clear_mana_undo_stack"})
    selected("quorune/model.py", {"Event"})
    selected("quorune/engine.py", set(), {"_clear_mana", "_log", "_all_visibility"})
    selected("quorune/record.py", {"TRACE_LEVELS", "_STANDARD_OMIT", "_MINIMAL_OMIT", "event_for_trace"})
    scope["current_mana_retention"] = lambda host: host.retained_colors
    return scope, owners


def witness(scope, name, players, boundary, keep):
    records = {seat: SimpleNamespace(**deepcopy(value)) for seat, value in players}
    state = SimpleNamespace(**{key: value for key, value in boundary.items() if key != "reason"},
                            players=records, events=[])
    host = SimpleNamespace(state=state, seats=boundary["turn_order"], retained_colors=keep)
    host._log = MethodType(scope["_log"], host)
    host._all_visibility = MethodType(scope["_all_visibility"], host)

    def only_mana(event):
        assert event.code == "mana.empty"

    host._update_yield_change_epochs = only_mana
    try:
        scope["_clear_mana"](host, reason=boundary["reason"])
    except ValueError:
        expected = None
    else:
        expected = {"players": [(seat, vars(player)) for seat, player in records.items()],
                    "event_sequence": state.event_sequence,
                    "events": [scope["event_for_trace"](event, "debug") for event in state.events]}
    return {"name": name, "boundary": boundary, "players": players, "retained_colors": keep, "expected": expected}


def controlled(scope):
    def run(name, seats, *, phase="combat", step="combat_damage", preserve=None):
        return witness(scope, name, seats, {
            "phase":phase, "step":step, "turn_sequence":7, "revision":71, "event_sequence":91,
            "active_player":"A", "turn_order":[seat for seat, _ in seats], "reason":"step or phase ended",
        }, preserve or {})

    def player(pool, *, stats=None):
        return {"mana_pool":pool, "stats":stats or {}, "in_game":True, "unrelated":{"preserve": ["data", 19]}}

    def lot(bundle, *, snow=False, restriction=None, retention=None, treasure=False):
        return {"bundle":bundle, "snow":snow, "restriction":restriction,
                **({"retention":retention} if retention else {}),
                **({"treasure":True} if treasure else {})}

    def tracked(*lots, restricted=None, **extra):
        return {"mana_provenance_v1":list(lots), **({"restricted_mana":restricted} if restricted else {}), **extra}

    samples = [
        run("ordinary-loss-and-undo", [("B", player({"R":1}, stats={"reversible_mana_activations":[{}]})),
                                       ("A", player({"G":2}, stats={"unrelated":"kept"}))]),
        run("fixed-combat-and-turn-retention", [("A", player({"R":3, "U":2, "G":1},
            stats=tracked(lot({"R":2}, retention="end_of_combat"), lot({"U":1}, retention="end_of_turn"))))]),
        run("end-combat-expiration", [("A", player({"R":3, "U":2},
            stats=tracked(lot({"R":2}, retention="end_of_combat"), lot({"U":1}, retention="end_of_turn"))))], step="end_combat"),
        run("cleanup-expiration", [("A", player({"U":2, "R":1},
            stats=tracked(lot({"U":1}, retention="end_of_turn"), retain_red_through_turn=7)))], phase="ending", step="cleanup"),
        run("red-marker-current", [("A", player({"R":4, "U":1}, stats={"retain_red_through_turn":7}))]),
        run("red-marker-stale", [("A", player({"R":4, "U":1}, stats={"retain_red_through_turn":6}))]),
        run("legacy-red-marker", [("A", player({"R":2, "U":1}, stats={"retain_red_mana_until_cleanup":1}))]),
        run("legacy-bool-is-not-int", [("A", player({"R":2, "U":1}, stats={"retain_red_mana_until_cleanup":True}))]),
        run("retained-color-filters-restriction", [("A", player({"R":3, "G":2, "U":1}, stats=tracked(
            lot({"G":1,"U":1}, restriction="cast creatures", retention="end_of_combat"),
            restricted={"cast creatures":{"G":1,"U":1}})))], step="end_combat", preserve={"A":["G","R"]}),
        run("legacy-restriction", [("A", player({"G":2,"R":1}, stats={"restricted_mana":{"abilities":{"g":"1","R":1}}}))],
            preserve={"A":["G"]}),
        run("treasure-and-snow-retained", [("A", player({"R":2,"G":1},
            stats=tracked(lot({"R":1, "G":1}, snow=True, treasure=True))))], preserve={"A":["R"]}),
        run("bound-creature-subtype", [("A", player({"R":1}, stats=tracked(
            lot({"R":1}, restriction="mana-spend-rule-v2|chosen_creature|goblin"),
            restricted={"mana-spend-rule-v2|chosen_creature|goblin":{"R":1}})))], preserve={"A":["R"]}),
        run("canonical-bound-source", [("A", player({"R":1}, stats=tracked(
            lot({"R":1}, restriction=r'mana-cast-commander-scry-v1|["A","x\u00e7","obj"]'),
            restricted={r'mana-cast-commander-scry-v1|["A","x\u00e7","obj"]':{"R":1}})))], preserve={"A":["R"]}),
        run("typed-template-is-not-produced-mana", [("A", player({"R":1}, stats=tracked(
            lot({"R":1}, restriction="mana-spend-rule-v2|chosen_creature"),
            restricted={"mana-spend-rule-v2|chosen_creature":{"R":1}})))]),
        run("stale-restriction-summary", [("A", player({"R":1}, stats=tracked(lot({"R":1}, restriction="creatures"))))]),
        run("overdrawn-lot", [("A", player({"W":1})), ("B", player({"R":1}, stats=tracked(lot({"R":2}, snow=True))))]),
        run("invalid-unrestricted-lot-after-expiry", [("A", player({"R":1},
            stats=tracked(lot({"R":1}, retention="end_of_combat"))))], step="end_combat", preserve={"A":["R"]}),
    ]
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    scope, owners = pinned_reference(args.repo, args.revision)
    cases = controlled(scope)
    controlled_count = len(cases)
    for index, record in enumerate(json.loads(args.checkpoints.read_bytes())):
        source = (Path(record["path"]) / "checkpoint.json").read_bytes()
        if sha256(source).hexdigest() != record["checkpoint_sha256"]:
            raise ValueError("An archived mana checkpoint changed")
        state = json.loads(source)["state"]
        boundary = {key: state[key] for key in ("phase","step","turn_sequence","revision",
                                                "event_sequence","active_player","turn_order")}
        boundary["reason"] = "step or phase ended"
        cases.append(witness(scope, f"retained-{index}", list(state["players"].items()), boundary, {}))
    fixtures = args.output / "step-mana-fixtures.json"
    fixtures.write_text(json.dumps(cases, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path",
                    args.repo / "rust/game-api/Cargo.toml", "--test", "step_mana"),
                   env={**os.environ, "NULL_PRIORITY_STEP_MANA_FIXTURES": str(fixtures)}, check=True)
    receipt = {"source_commit": args.revision, "source_owner_sha256": owners,
               "fixture_sha256": sha256(fixtures.read_bytes()).hexdigest(),
               "controlled_cases": controlled_count, "retained_checkpoints": len(cases) - controlled_count,
               "witnesses_with_mana_loss_events": sum(bool(row["expected"] and row["expected"]["events"]) for row in cases),
               "rejected_witnesses": sum(row["expected"] is None for row in cases),
               "scope": "Mana retention and loss using supplied trusted static colors, before step entry"}
    (args.output / "step-mana-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
