"""Prepare isolated stock reference records or audit per-field v3 admission.

No authored fixture or full report is stored in Git. The caller supplies the
trusted stock extension's SHA-256 from its verified build receipt.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from collections import Counter
from pathlib import Path
import runpy


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def reference(args) -> None:
    extension = args.stock_extension
    if extension is None:
        # Preserve the earlier CLI for callers already using a verified stock
        # environment. The canonical helper accepts an explicit copied file.
        spec = importlib.util.find_spec("_quorune_rules_native")
        if spec is None or spec.origin is None:
            raise ValueError("supply --stock-extension from the verified stock receipt")
        extension = Path(spec.origin)
    helper = Path(__file__).resolve().parents[2] / ".agents" / "skills" / "native-migration" / "scripts" / "legacy_fixture.py"
    build = runpy.run_path(str(helper))["build_reference"]
    receipt = build(
        repo=args.repo,
        pack=args.pack,
        db=args.db,
        output=args.output,
        extension=extension,
        extension_sha256=args.stock_extension_sha256,
    )
    print(receipt)


TYPED = {
    "GameState": "game_id config players cards turn_order active_player priority_player priority_passes turn_sequence step revision timestamp_sequence",
    "GameConfig": "starting_life opening_hand_size free_mulligans first_player_draws_on_turn_one poison_to_lose commander_damage_to_lose seed",
    "PlayerState": "seat name life poison energy mana_pool zones commander_casts commander_damage_received turns_begun last_upkeep_timestamp land_plays_remaining max_hand_size mulligans_taken attempted_empty_draw",
    "CardInstance": "object_id ref oracle_id printed_name owner controller zone commander_designation_id commander_zone_choice_logical_id zone_change_counter zone_timestamp tapped counters marked_damage deathtouch_damage acquired_control_turn_count acquired_control_timestamp entered_battlefield_turn_sequence revealed_to known_to",
    "DecisionGroup": "decision_id actors created_revision",
    "TurnEntry": "player",
}
CHECKED_BOUNDARY = {
    "GameState": "action_opportunities current_turn pending_decision opportunity_sequence priority_epoch event_sequence ref_counters phase phase_index state_version started commander_oracle_ids",
    "GameConfig": "format_name review_profile profile hidden_information_mode trace_level auto_pass_empty_priority strict_timing strict_mana manual_active_main_phase",
    "PlayerState": "kept_hand in_game",
    "CardInstance": "is_commander is_token object_kind",
    "DecisionGroup": "kind role allowed_actions simultaneous",
}
NEUTRAL_REQUIRED = {
    "GameState": "annotations capabilities combat continuous_effects damage_prevention_shields damage_redirections delayed_triggers draw eliminated_players events extra_turns game_over monarch pending_trigger_batches stack winner",
    "GameConfig": "giant_teams vanguard_modifiers archenemy_seat multiplayer giant_order",
    "PlayerState": "attachments commander_pairing counter_timestamps counters dungeon_journey",
    "CardInstance": "active_face annotations attached_to attachments attacking battle_protector blocking class_level face_down goaded_by harnessed has_left_battlefield keyword_counter_timestamps monstrous_value phased_out phasing_record regeneration_shields renowned shared_type_doors source_continuity suspected_at temporary_keywords transform_count unearthed world_supertype_timestamp",
    "DecisionGroup": "continuation responses",
    "TurnEntry": "skip_steps source extra",
}
WIRE_ONLY = {
    "GameState": "deck_names last_normal_turn_player mulligan_round mandatory_linked_loop spell_resolution_name_ledger turn_history upkeep_completed",
    "GameConfig": "auto_draw auto_resolve_registered_semantics auto_untap max_players priority_optimization realistic_mulligan_guard semantic_policy",
    "PlayerState": "decision_notes draw_history mulligan_penalty mulligan_status rules_seen stats yield_policy",
    "CardInstance": "initial_identity printing",
    "DecisionGroup": "payload_by_actor",
    "TurnEntry": "turn_id created_sequence",
}
REASONS = {
    "typed": "Legacy value builds owned native state needed for the authoritative Game handoff.",
    "checked_boundary": "The decoder validates the one-shot priority boundary or the existing checkpoint/journal verifier owns this value.",
    "neutral_required": "A nondefault or nonempty value needs an unconverted gameplay owner and rejects live import.",
    "wire_only": "Preserved by the verified v3 writer across this nonclosing pass. A later command needs its typed owner before it can change this value.",
    "unavailable": "This live field family is outside the admitted historical priority conversion.",
}


def disposition(model: str, field: str) -> str:
    if model in ("GameState", "GameConfig") and field.endswith("_version"):
        return "wire_only"
    for status, table in (
        ("typed", TYPED), ("checked_boundary", CHECKED_BOUNDARY),
        ("neutral_required", NEUTRAL_REQUIRED), ("wire_only", WIRE_ONLY),
    ):
        if field in table.get(model, "").split():
            return status
    if model == "CombatState":
        return "neutral_required"
    return "unavailable"


def audit(args) -> None:
    source = json.loads(args.census.read_bytes())
    rows = []
    for field in source["fields"]:
        status = disposition(field["model"], field["field"])
        rows.append({
            **field, "legacy_priority_import": status, "admission": REASONS[status],
        })
    if len({(row["model"], row["field"]) for row in rows}) != 370:
        raise ValueError("expected 370 distinct M0 field declarations")
    output = {
        "baseline_commit": source["baseline_commit"],
        "record_profile": "game-record-v3 ordinary nonclosing priority pass",
        "counts": dict(Counter(row["legacy_priority_import"] for row in rows)),
        "fields": rows,
        "supplements": source["supplements"],
        "open_carriers": source["open_carriers"],
    }
    write(args.output, output)
    print(json.dumps(output["counts"], sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="task", required=True)
    ref = commands.add_parser("reference")
    for option in ("repo", "pack", "db", "output"):
        ref.add_argument(f"--{option}", required=True, type=Path)
    ref.add_argument("--stock-extension", type=Path)
    ref.add_argument("--stock-extension-sha256", required=True)
    mapping = commands.add_parser("audit")
    mapping.add_argument("--census", required=True, type=Path)
    mapping.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.task == "reference":
        reference(args)
    else:
        audit(args)


if __name__ == "__main__":
    main()
