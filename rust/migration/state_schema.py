"""Generate the exact M0 declared-field census embedded by the native archive.

Reads pinned Git objects, never imports or executes the Python rules engine.
The adjacent declarative contract is the pinned M0 semantic partition.
"""
from __future__ import annotations

import argparse
import ast
import json
import subprocess
from pathlib import Path

M0 = "403081a5a76d11e28db3ef5b862d66ecdfc4e320"
SCHEMA_VERSION = 1

# A prefix here describes the historic storage boundary, not an executed path.
STORAGE = {
    "GameState": "state",
    "GameConfig": "state.config",
    "PlayerState": "state.players.*",
    "CardInstance": "state.cards.*",
    "CombatState": "state.combat",
    "StackItem": "state.stack.*",
    "DelayedTrigger": "state.delayed_triggers.*",
    "DecisionGroup": "state.pending_decision",
    "Capability": "active_capabilities.*",
    "Event": "events.jsonl.*",
    "YieldPolicy": "state.players.*.yield_policy",
    "TurnEntry": "state.current_turn or state.extra_turns.*",
}
OUT_OF_BODY = {
    ("GameState", "_draft_colors"): "private draft setup",
    ("GameState", "_registered_reveals"): "private draft setup",
    ("GameState", "_scheme_registration"): "private scheme setup",
    ("GameState", "planar_table"): "private planar setup",
    ("GameState", "events"): "events.jsonl",
    ("GameState", "capabilities"): "active_capabilities metadata, credentials omitted",
    ("GameState", "action_opportunities"): "state.action_opportunities or opportunities.jsonl",
    ("GameState", "influence_snapshot"): "state.influence_seats / influence_turn_marker / influence_turn_version",
    ("GameState", "turn_reversal_count"): "state.turn_direction",
}
# Exact declaration rows with a writer/reader in the native cohort. The
# remaining rows are preserved verbatim in compatible archives only.
NATIVE = {
    "GameState": "game_id config players cards turn_order stack delayed_triggers damage_prevention_shields damage_redirections continuous_effects pending_trigger_batches combat events pending_decision active_player priority_player priority_passes turn_sequence step game_over winner draw revision timestamp_sequence ref_counters",
    "GameConfig": "starting_life poison_to_lose commander_damage_to_lose opening_hand_size free_mulligans first_player_draws_on_turn_one seed",
    "PlayerState": "seat name life poison in_game mana_pool zones commander_casts commander_damage_received turns_begun land_plays_remaining max_hand_size mulligans_taken kept_hand attempted_empty_draw",
    "CardInstance": "object_id ref oracle_id owner controller zone is_token is_commander commander_designation_id commander_zone_choice_logical_id zone_change_counter zone_timestamp has_left_battlefield tapped counters marked_damage deathtouch_damage acquired_control_turn_count acquired_control_timestamp entered_battlefield_turn_sequence revealed_to known_to object_kind",
    "CombatState": "attackers_declared blockers_declared attackers blockers damage_step_index first_strike_step",
    "StackItem": "stack_id kind controller card_object_id source_object_id semantic_key targets",
    "DecisionGroup": "decision_id kind actors allowed_actions payload_by_actor responses continuation",
    "Event": "event_id actor code details visibility",
    "TurnEntry": "player",
}
# Public/attached/legacy fields or general schedules with deliberately narrow
# native behavior. Values can exist in a snapshot without an admitted producer.
PARTIAL = {
    "GameState": "stack delayed_triggers damage_prevention_shields damage_redirections continuous_effects pending_trigger_batches combat events pending_decision step ref_counters",
    "PlayerState": "poison zones commander_casts commander_damage_received",
    "CardInstance": "ref object_id is_token is_commander commander_zone_choice_logical_id counters object_kind revealed_to known_to acquired_control_turn_count",
    "CombatState": "attackers_declared blockers_declared attackers blockers damage_step_index first_strike_step",
    "StackItem": "kind targets",
    "DecisionGroup": "kind allowed_actions payload_by_actor responses continuation",
    "Event": "actor code details visibility",
}
TYPED_ONLY = {
    "CardInstance": "face_down phased_out attached_to attachments",
    "PlayerState": "energy attachments",
}
NATIVE_PREFIX = {
    "GameState": "state",
    "GameConfig": "state.config",
    "PlayerState": "player",
    "CardInstance": "card",
    "CombatState": "state.combat",
    "StackItem": "state.scheduler.stack[*]",
    "DecisionGroup": "state.scheduler.pending",
    "Event": "state.events.journal[*]",
    "TurnEntry": "state.scheduler.turn",
}
# Python declaration name to current native storage where the spelling or
# owning region differs. Identical ordinary field names need no override.
NATIVE_PATH = {
    ("GameState", "turn_order"): "state.players order",
    ("GameState", "active_player"): "state.scheduler.turn.active",
    ("GameState", "priority_player"): "state.scheduler.turn.priority",
    ("GameState", "priority_passes"): "state.scheduler pass state",
    ("GameState", "step"): "state.scheduler.turn.step",
    ("GameState", "turn_sequence"): "state.scheduler.turn.number",
    ("GameState", "stack"): "state.scheduler.stack",
    ("GameState", "pending_decision"): "state.scheduler pending decision",
    ("GameState", "game_over"): "state.result",
    ("GameState", "winner"): "state.result",
    ("GameState", "draw"): "state.result",
    ("GameState", "timestamp_sequence"): "state.timestamp",
    ("GameState", "ref_counters"): "native object/physical/decision/stack/occurrence counter owners",
    ("GameState", "delayed_triggers"): "state.events.triggers delayed work",
    ("GameState", "pending_trigger_batches"): "state.events.triggers pending occurrences",
    ("GameState", "damage_prevention_shields"): "state.events.damage prevention rules",
    ("GameState", "damage_redirections"): "state.events.damage redirection rules",
    ("GameState", "events"): "state.events.journal",
    ("GameConfig", "seed"): "state.rng.seed",
    ("PlayerState", "seat"): "player.id",
    ("PlayerState", "name"): "player.label",
    ("PlayerState", "mana_pool"): "player.mana",
    ("PlayerState", "commander_damage_received"): "player.commander_damage",
    ("CardInstance", "object_id"): "card.id and card.physical",
    ("CardInstance", "ref"): "card.public_ref",
    ("CardInstance", "oracle_id"): "card.definition",
    ("CardInstance", "is_token"): "card.kind",
    ("CardInstance", "object_kind"): "card.kind",
    ("CardInstance", "is_commander"): "card.commander",
    ("CardInstance", "commander_designation_id"): "card.commander",
    ("CardInstance", "commander_zone_choice_logical_id"): "card.commander_zone_pending and card.incarnation",
    ("CardInstance", "zone_change_counter"): "card.incarnation",
    ("CardInstance", "zone_timestamp"): "card.timestamp",
    ("CardInstance", "acquired_control_turn_count"): "card.control_since",
    ("CardInstance", "acquired_control_timestamp"): "card.control_timestamp",
    ("CardInstance", "entered_battlefield_turn_sequence"): "card.entered_on",
    ("CombatState", "attackers"): "state.combat.attacks",
    ("CombatState", "blockers"): "state.combat.blocks",
    ("CombatState", "damage_step_index"): "state.combat.damage",
    ("CombatState", "first_strike_step"): "state.combat.damage",
    ("StackItem", "stack_id"): "state.scheduler.stack[*].id",
    ("StackItem", "kind"): "state.scheduler.stack[*].object.kind",
    ("StackItem", "controller"): "state.scheduler.stack[*].object.controller",
    ("StackItem", "card_object_id"): "state.scheduler.stack[*].object.source for spells",
    ("StackItem", "source_object_id"): "state.scheduler.stack[*].object.source",
    ("StackItem", "semantic_key"): "state.scheduler.stack[*].object.program",
    ("StackItem", "targets"): "state.scheduler.stack[*].object.targets",
    ("DecisionGroup", "decision_id"): "state.scheduler.pending.id",
    ("DecisionGroup", "actors"): "state.scheduler.pending.actor and scheduler opening/combat queues",
    ("DecisionGroup", "allowed_actions"): "native scheduler and action offer generation",
    ("DecisionGroup", "payload_by_actor"): "native scheduler choice formation",
    ("DecisionGroup", "responses"): "native scheduler typed progression",
    ("DecisionGroup", "continuation"): "state.scheduler.pending.kind typed variants",
    ("Event", "event_id"): "state.events.journal[*].id",
    ("Event", "actor"): "typed fields of state.events.journal[*].kind",
    ("Event", "code"): "state.events.journal[*].kind",
    ("Event", "details"): "state.events.journal[*].kind",
    ("Event", "visibility"): "event projection scoped by viewer and private event form",
    ("TurnEntry", "player"): "state.scheduler.turn.active",
}


def git_source(repo: Path, path: str) -> str:
    return subprocess.check_output(
        ["git", "show", f"{M0}:{path}"], cwd=repo, encoding="utf-8",
    )


def declarations(repo: Path, model_map: dict):
    paths = {name.rsplit(".", 1)[0].replace(".", "/") + ".py" for name in model_map}
    trees = {path: ast.parse(git_source(repo, path), filename=path) for path in paths}
    for name, groups in model_map.items():
        module, model = name.rsplit(".", 1)
        path = module.replace(".", "/") + ".py"
        kind = next(node for node in trees[path].body if isinstance(node, ast.ClassDef) and node.name == model)
        fields = {entry.target.id: entry for entry in kind.body
                  if isinstance(entry, ast.AnnAssign) and isinstance(entry.target, ast.Name)}
        families = {}
        for family, selector in groups.items():
            if selector.startswith("@suffix:"):
                names = [key for key in fields if key.endswith(selector.removeprefix("@suffix:"))]
            else:
                names = selector.split()
            for field in names:
                assert field in fields and field not in families, (model, field)
                families[field] = family
        assert set(families) == set(fields), model
        native_slots = set(NATIVE.get(model, "").split())
        partial_slots = set(PARTIAL.get(model, "").split())
        typed_slots = set(TYPED_ONLY.get(model, "").split())
        assert partial_slots <= native_slots, (model, partial_slots - native_slots)
        assert not typed_slots.intersection(native_slots), model
        assert native_slots | typed_slots <= set(fields), (model, (native_slots | typed_slots) - set(fields))
        for field, entry in fields.items():
            wire = OUT_OF_BODY.get((model, field), f"{STORAGE[model]}.{field}")
            status = "archive"
            if field in partial_slots:
                status = "native_subset"
            elif field in native_slots:
                status = "native"
            elif field in typed_slots:
                status = "typed_only"
            yield {
                "model": model,
                "field": field,
                "family": families[field],
                "origin": f"{path}:{entry.lineno}",
                "python_type": ast.unparse(entry.annotation),
                "legacy_location": wire,
                "native_status": status,
                "native_location": (
                    NATIVE_PATH.get((model, field), f"{NATIVE_PREFIX[model]}.{field}")
                    if status != "archive" else None
                ),
            }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--contract", default=Path(__file__).with_name("state_contract.json"), type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    contract = json.loads(args.contract.read_text(encoding="utf-8-sig"))
    if contract["commit"] != M0:
        raise ValueError("incorrectly pinned State contract")
    rows = list(declarations(args.repo, contract["models"]))
    if len(rows) != 370:
        raise ValueError(f"expected all 370 declared State fields, found {len(rows)}")
    data = {
        "version": SCHEMA_VERSION,
        "baseline_commit": M0,
        "notice": "Legacy locations are attribution paths. Raw bytes preserve all historical keys, including aliases. Native status describes the implementation scope of a field, not fixture execution evidence. Typed-only fields exist in a native state shape but supported creation or restore for their full behavior remains unavailable.",
        "fields": rows,
        "supplements": contract["supplemental_state_roots"],
        "open_carriers": contract["open_carrier_contracts"],
    }
    result = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if args.output.read_text(encoding="utf-8-sig") != result:
            raise ValueError("stale generated State schema")
    else:
        args.output.write_text(result, encoding="utf-8")
    print(f"State schema v{SCHEMA_VERSION}: {len(rows)} declarations from {M0}")


if __name__ == "__main__":
    main()
