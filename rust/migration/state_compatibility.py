"""Prepare isolated stock reference records or audit per-field v3 admission.

No authored fixture or full report is stored in Git. The caller supplies the
trusted stock extension's SHA-256 from its verified build receipt.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import runpy


AUDIT_SCHEMA_VERSION = 1
EXPECTED_DECLARED_FIELDS = 370
EXPECTED_SUPPLEMENTS = 8
EXPECTED_OPEN_CARRIERS = 7
EXPECTED_STATE_MARKERS = 72
EXPECTED_CONFIG_MARKERS = 6
EXPECTED_MARKER_SLOTS = EXPECTED_STATE_MARKERS + EXPECTED_CONFIG_MARKERS
EXPECTED_BASE_CARD_TYPES = (
    "land",
    "creature",
    "artifact",
    "enchantment",
    "instant",
    "sorcery",
    "planeswalker",
    "battle",
)
OPTIONAL_CARD_TYPES = ("kindred",)
EXPECTED_BASE_KEYWORDS = (
    "flying",
    "reach",
    "vigilance",
    "haste",
    "defender",
    "first_strike",
    "double_strike",
    "trample",
    "deathtouch",
    "lifelink",
    "menace",
    "hexproof",
    "shroud",
    "indestructible",
    "phasing",
    "banding",
)
EXPECTED_BASE_FACE_DOWN_FORMS = (
    "manifest",
    "morph",
    "disguise",
    "cloak",
    "megamorph",
)
RUST_ROOT = Path(__file__).resolve().parents[1]
RULES_RUNTIME_SRC = RUST_ROOT / "rules-runtime" / "src" / "game"
RULES_PROFILE_PATH = RUST_ROOT / "game-types" / "src" / "markers.rs"
ARTIFACTS_PATH = RUST_ROOT / "game-types" / "src" / "card.rs"
KEYWORDS_PATH = RUST_ROOT / "program-queries" / "src" / "keywords.rs"
OBJECT_FORMS_PATH = RULES_RUNTIME_SRC / "state" / "object_forms.rs"
MARKER_ENTRY_RE = re.compile(r'=> "([^"]+)" => (Some\(\d+\)|None),')
MARKER_VERSION_RE = re.compile(r"^Some\((\d+)\)\Z")
ENUM_VARIANT_RE = re.compile(r"^\s*([A-Z][A-Za-z0-9_]*)\s*(?:,|$)")
PASCAL_TO_SNAKE_RE = re.compile(r"(?<!^)(?=[A-Z])")
TEST_RESULT_OK_RE = re.compile(r"^test result: ok\. [1-9][0-9]* passed; 0 failed; 0 ignored", flags=re.MULTILINE)
TEST_RESULT_FAILED_RE = re.compile(r"^test result: FAILED", flags=re.MULTILINE)


def sha256_bytes(contents: bytes) -> str:
    return sha256(contents).hexdigest()


def is_version_marker(model: str, field: str) -> bool:
    return model in ("GameState", "GameConfig") and field.endswith("_version")


def _camel_to_snake(name: str) -> str:
    return PASCAL_TO_SNAKE_RE.sub("_", name).lower()


def _extract_enum_variants(source: str, enum_name: str, *, path: Path | None = None) -> list[str]:
    # Rule citations in documentation can contain mana symbols such as {2};
    # those comment braces must not terminate the enum before its variants.
    source = "\n".join(line.split("//", 1)[0] for line in source.splitlines())
    match = re.search(rf"\bpub\s+enum\s+{re.escape(enum_name)}\s*\{{(.*?)\}}", source, flags=re.DOTALL)
    if match is None:
        location = f" in {path}" if path else ""
        raise ValueError(f"missing pub enum {enum_name}{location}")
    variants: list[str] = []
    for raw_line in match.group(1).splitlines():
        line = raw_line.split("//", 1)[0].strip()
        if not line or line.startswith("#["):
            continue
        variant = ENUM_VARIANT_RE.match(line)
        if variant is None:
            raise ValueError(f"unexpected line in enum {enum_name}: {raw_line!r}")
        variants.append(_camel_to_snake(variant.group(1)))
    if not variants or len(set(variants)) != len(variants):
        raise ValueError(f"empty or duplicate variants in enum {enum_name}")
    return variants


def load_rules_profile_marker_table(path: Path = RULES_PROFILE_PATH) -> dict[str, int]:
    source = path.read_text(encoding="utf-8")
    try:
        after_state = source.split("markers!(StateMarker,", 1)[1]
        state_block, after_config = after_state.split("markers!(ConfigMarker,", 1)
    except (IndexError, ValueError) as error:
        raise ValueError("rules_profile.rs is missing StateMarker or ConfigMarker table") from error
    # Each entry has a probe(...); expression. Only a standalone closing line
    # terminates the surrounding markers! invocation.
    state_block = re.split(r"^\s*\);", state_block, maxsplit=1, flags=re.MULTILINE)[0]
    config_block = re.split(r"^\s*\);", after_config, maxsplit=1, flags=re.MULTILINE)[0]
    state_entries = MARKER_ENTRY_RE.findall(state_block)
    config_entries = MARKER_ENTRY_RE.findall(config_block)
    if (
        len(state_entries) != EXPECTED_STATE_MARKERS
        or len(config_entries) != EXPECTED_CONFIG_MARKERS
    ):
        raise ValueError(
            f"expected {EXPECTED_STATE_MARKERS} StateMarker and {EXPECTED_CONFIG_MARKERS} ConfigMarker entries"
        )
    all_entries = state_entries + config_entries
    unpinned = sorted(name for name, value in all_entries if value == "None")
    if unpinned:
        raise ValueError(f"unpinned rules_profile.rs marker values: {unpinned}")
    table: dict[str, int] = {}
    for name, value in all_entries:
        version_match = MARKER_VERSION_RE.fullmatch(value)
        if version_match is None:
            raise ValueError(f"invalid rules_profile.rs marker value for {name}: {value!r}")
        if name in table:
            raise ValueError(f"duplicate wire marker names in rules_profile.rs: {name}")
        table[name] = int(version_match.group(1))
    if len(table) != EXPECTED_MARKER_SLOTS:
        raise ValueError("duplicate wire marker names in rules_profile.rs")
    return table


def load_rules_profile_markers(path: Path = RULES_PROFILE_PATH) -> set[str]:
    return set(load_rules_profile_marker_table(path))


def load_native_vocabulary(
    artifacts_path: Path = ARTIFACTS_PATH,
    object_forms_path: Path = OBJECT_FORMS_PATH,
    *,
    keywords_path: Path | None = None,
) -> dict[str, object]:
    # Explicit legacy artifacts files contain both enums. Only the workspace's
    # canonical CardType source needs a separate default keyword owner.
    if keywords_path is None:
        keywords_path = (
            KEYWORDS_PATH if artifacts_path.resolve() == ARTIFACTS_PATH else artifacts_path
        )
    artifacts_src = artifacts_path.read_text(encoding="utf-8")
    keywords_src = keywords_path.read_text(encoding="utf-8")
    object_forms_src = object_forms_path.read_text(encoding="utf-8")
    card_types = _extract_enum_variants(artifacts_src, "CardType", path=artifacts_path)
    missing_types = set(EXPECTED_BASE_CARD_TYPES) - set(card_types)
    if missing_types:
        raise ValueError(f"artifacts.rs CardType is missing base variants: {sorted(missing_types)}")
    extra_types = sorted(set(card_types) - set(EXPECTED_BASE_CARD_TYPES) - set(OPTIONAL_CARD_TYPES))
    keywords = _extract_enum_variants(keywords_src, "Keyword", path=keywords_path)
    missing_keywords = set(EXPECTED_BASE_KEYWORDS) - set(keywords)
    if missing_keywords:
        raise ValueError(f"artifacts.rs Keyword is missing base variants: {sorted(missing_keywords)}")
    expanded_keywords = sorted(set(keywords) - set(EXPECTED_BASE_KEYWORDS))
    face_down_forms = _extract_enum_variants(object_forms_src, "FaceDownForm", path=object_forms_path)
    missing_forms = set(EXPECTED_BASE_FACE_DOWN_FORMS) - set(face_down_forms)
    if missing_forms:
        raise ValueError(f"object_forms.rs FaceDownForm is missing base variants: {sorted(missing_forms)}")
    return {
        "card_types": card_types,
        "kindred_admitted": "kindred" in card_types,
        "extra_card_types": extra_types,
        "keywords": keywords,
        "keyword_count": len(keywords),
        "expanded_keywords": expanded_keywords,
        "face_down_forms": face_down_forms,
        "face_down_form_count": len(face_down_forms),
    }


def rules_profile_sync_report(
    rules_profile_path: Path = RULES_PROFILE_PATH,
    artifacts_path: Path = ARTIFACTS_PATH,
    object_forms_path: Path = OBJECT_FORMS_PATH,
    *,
    keywords_path: Path | None = None,
) -> dict[str, object]:
    table = load_rules_profile_marker_table(rules_profile_path)
    table_bytes = json.dumps(table, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "state_markers": EXPECTED_STATE_MARKERS,
        "config_markers": EXPECTED_CONFIG_MARKERS,
        "total_markers": len(table),
        "unpinned_markers": 0,
        "marker_table_sha256": sha256_bytes(table_bytes),
        "markers": dict(sorted(table.items())),
        "native_vocabulary": load_native_vocabulary(
            artifacts_path, object_forms_path, keywords_path=keywords_path,
        ),
    }


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def reference(args) -> None:
    extension = args.stock_extension
    if extension is None:
        # Preserve the earlier CLI for callers already using a verified stock
        # environment. The canonical helper accepts an explicit copied file.
        spec = importlib.util.find_spec("_np_rules_native")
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
    if is_version_marker(model, field):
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



# Each upgrade describes a scoped conversion, not whole-field behavior for
# unconverted child values. The checked replay is an independent evidence axis.
ORDINARY_TYPED = {
    "GameState": "stack event_sequence phase_index priority_epoch",
    "GameConfig": "format_name review_profile",
    "PlayerState": "in_game",
    "StackItem": "stack_id ref kind controller card_object_id semantic_key targets",
}
ORDINARY_CHECKED = {
    "GameState": "turn_history spell_resolution_name_ledger mandatory_linked_loop",
    "PlayerState": "stats",
    "CardInstance": "annotations",
    "StackItem": "label default_destination visibility context mana_colors_spent mana_spent_counts",
}
ORDINARY_NEUTRAL = {
    "StackItem": "source_object_id modes x_value y_value chosen_face notes referred_object_ids",
}
ORDINARY_EMITTED = {
    "GameState": "action_opportunities cards config event_sequence opportunity_sequence pending_decision phase_index players priority_epoch priority_passes priority_player ref_counters revision spell_resolution_name_ledger stack timestamp_sequence turn_history",
    "PlayerState": "mana_pool stats zones",
    "CardInstance": "annotations acquired_control_timestamp acquired_control_turn_count entered_battlefield_turn_sequence tapped zone zone_change_counter zone_timestamp",
    "DecisionGroup": "actors allowed_actions continuation created_revision decision_id kind payload_by_actor responses role simultaneous",
    "StackItem": "card_object_id chosen_face context controller default_destination kind label mana_colors_spent mana_spent_counts modes notes ref referred_object_ids semantic_key source_object_id stack_id targets visibility x_value y_value",
    "Event": "active_player actor changed_objects changed_players code details event_id importance phase revision step summary turn_sequence visibility",
}
ORDINARY_READ = {
    "GameState": "active_player cards pending_decision players priority_passes priority_player revision stack step turn_order turn_sequence timestamp_sequence",
    "GameConfig": "format_name review_profile strict_mana strict_timing auto_pass_empty_priority",
    "PlayerState": "in_game mana_pool zones",
    "CardInstance": "controller object_id oracle_id owner ref tapped zone zone_change_counter",
    "StackItem": "card_object_id controller kind semantic_key stack_id targets",
    "DecisionGroup": "actors created_revision decision_id kind",
}
ORDINARY_CHANGED = {
    "GameState": "event_sequence opportunity_sequence pending_decision priority_passes priority_player ref_counters revision stack timestamp_sequence",
    "PlayerState": "mana_pool zones",
    "CardInstance": "tapped zone zone_change_counter zone_timestamp",
    "DecisionGroup": "actors created_revision decision_id",
}
ORDINARY_SCOPED = {
    ("GameState", "event_sequence"): "Verified prefix initializes native event IDs. The old trace sequence has its own wire projection.",
    ("GameState", "phase_index"): "Imported as the current typed scheduler step occurrence. No historical step advance is authorized.",
    ("GameState", "priority_epoch"): "Imported into and read from the native scheduler timing anchor.",
    ("GameState", "stack"): "Ordered physical hand spells with paid costs and exact targets. Triggered, activated, copied and resolving frames require additional codecs.",
    ("GameState", "turn_history"): "Known ordinary turn-fact discriminators are checked and re-emitted through cast receipts. Historical mutable usage ledgers are not restored by this codec.",
    ("GameState", "spell_resolution_name_ledger"): "Recognized cast-count ledger is re-emitted. Pending or nonempty resolution history rejects.",
    ("GameState", "mandatory_linked_loop"): "Preserves the checked neutral monitor shape. Active loop tracking rejects.",
    ("PlayerState", "in_game"): "Validated against state.eliminated_players and carried through LegacyPriorityPlayer.in_game onto native player state.",
    ("PlayerState", "stats"): "Closed ordinary mana provenance and reversible stamps build native lots. Trace statistics remain wire output. Unknown active stats reject.",
    ("CardInstance", "annotations"): "Known exact prior activation and commander-zone markers only. Other behavioral annotations reject.",
    ("StackItem", "context"): "Closed ordinary announced target and hand-cast facts. No pending modes, optional cost, changed-zone target, or unsupported subfield grants authority.",
    ("StackItem", "mana_spent_counts"): "Binds the exact paid wire occurrence and actual emitted native debit. A retained historical payment does not impersonate a current native payment event.",
}
ORDINARY_SELECTOR = "historical_cast_and_response_restore_nonempty_stack_and_match_stock"


def ordinary_gate(path: Path | None) -> dict | None:
    if path is None:
        return None
    contents = path.read_bytes()
    log = contents.decode("utf-8-sig", errors="strict")
    accepted = re.search(rf"^test {ORDINARY_SELECTOR} \.\.\. ok\s*$", log, flags=re.MULTILINE)
    if (
        not accepted
        or TEST_RESULT_FAILED_RE.search(log)
        or not TEST_RESULT_OK_RE.search(log)
    ):
        raise ValueError("required ordinary record verification did not pass")
    return {"path": str(path), "sha256": sha256_bytes(contents), "selector": ORDINARY_SELECTOR}


ORDINARY_VOCABULARY_NOTES = {
    "CardType": "Accepts the 8 base variants plus optional CardType::Kindred (CR 308) read directly from artifacts.rs.",
    "Keyword": "Reads the live Keyword enum dynamically from artifacts.rs so expanded keywords stay synced without hardcoding.",
    "FaceDownForm": "Reads Manifest, Morph, Disguise, Cloak, and Megamorph (plus any future variants) from state/object_forms.rs. Legacy v3 admission for face_down remains neutral_required until a dedicated v3 codec exists.",
}


def ordinary_fields(fields: list[dict], gate: dict | None) -> list[dict]:
    markers = set()
    marker_table = load_rules_profile_marker_table()
    marker_names = set(marker_table)
    rows = []
    for row in fields:
        model, field = row["model"], row["field"]
        status = row["legacy_priority_import"]
        for new_status, mapping in (
            ("typed", ORDINARY_TYPED),
            ("checked_boundary", ORDINARY_CHECKED),
            ("neutral_required", ORDINARY_NEUTRAL),
        ):
            if field in mapping.get(model, "").split():
                status = new_status
                break
        generated_wire = field in ORDINARY_EMITTED.get(model, "").split()
        declared_marker = is_version_marker(model, field)
        if declared_marker:
            markers.add(field)
        activity = "no direct exercise claimed"
        if field in ORDINARY_CHANGED.get(model, "").split():
            activity = "native transition changes supported value"
        elif field in ORDINARY_READ.get(model, "").split():
            activity = "native transition reads supported value"
        projection = "existing verified wire/neutral preservation; live emission unproved"
        if generated_wire or declared_marker:
            projection = "exact ordinary fixture projection" if gate else "implemented projection awaiting exact ordinary fixture verification"
        rows.append({
            **row,
            "m2_legacy_priority_import": row["legacy_priority_import"],
            "legacy_priority_import": status,
            "admission": ORDINARY_SCOPED.get((model, field), REASONS[status]),
            "wire_version_marker": declared_marker,
            "ordinary_projection": projection,
            "ordinary_execution": activity if gate else f"unverified: {activity}",
        })
    if len(markers) != EXPECTED_MARKER_SLOTS or marker_names != markers:
        raise ValueError("historical rules_profile.rs and M0 marker census differ")
    return rows


def audit(args) -> None:
    source = json.loads(args.census.read_bytes())
    rows = []
    for field in source["fields"]:
        status = disposition(field["model"], field["field"])
        rows.append({
            **field, "legacy_priority_import": status, "admission": REASONS[status],
        })
    if len({(row["model"], row["field"]) for row in rows}) != EXPECTED_DECLARED_FIELDS:
        raise ValueError(f"expected {EXPECTED_DECLARED_FIELDS} distinct M0 field declarations")
    profile = "game-record-v3 ordinary nonclosing priority pass"
    if args.profile == "m2.1-ordinary":
        gate = ordinary_gate(args.gate_log)
        rows = ordinary_fields(rows, gate)
        profile = "game-record-v3 ordinary priority, reversible activation, paid hand cast and response"
    output = {
        "baseline_commit": source["baseline_commit"],
        "record_profile": profile,
        "counts": dict(Counter(row["legacy_priority_import"] for row in rows)),
        "fields": rows,
        "supplements": source["supplements"],
        "open_carriers": source["open_carriers"],
    }
    if args.profile == "m2.1-ordinary":
        if len(output["supplements"]) != EXPECTED_SUPPLEMENTS or len(output["open_carriers"]) != EXPECTED_OPEN_CARRIERS:
            raise ValueError(f"expected {EXPECTED_SUPPLEMENTS} independent sidecars and {EXPECTED_OPEN_CARRIERS} open carriers")
        sync = rules_profile_sync_report()
        output["schema_version"] = AUDIT_SCHEMA_VERSION
        output["marker_slots"] = EXPECTED_MARKER_SLOTS
        output["marker_table_sha256"] = sync["marker_table_sha256"]
        output["unpinned_markers"] = sync["unpinned_markers"]
        output["native_vocabulary"] = sync["native_vocabulary"]
        output["vocabulary_notes"] = ORDINARY_VOCABULARY_NOTES
        output["ordinary_gate"] = gate
    write(args.output, output)
    print(json.dumps(output["counts"], sort_keys=True))


def markers_command(args) -> None:
    report = rules_profile_sync_report(
        args.rules_profile, args.artifacts, args.object_forms, keywords_path=args.keywords,
    )
    if args.output:
        write(args.output, report)
    summary = {k: v for k, v in report.items() if k != "markers"}
    print(json.dumps(summary, indent=2, sort_keys=True))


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
    mapping.add_argument("--profile", choices=("m2-pass", "m2.1-ordinary"), default="m2-pass")
    mapping.add_argument("--gate-log", type=Path)
    markers = commands.add_parser("markers")
    markers.add_argument("--rules-profile", type=Path, default=RULES_PROFILE_PATH)
    markers.add_argument("--artifacts", type=Path, default=ARTIFACTS_PATH)
    markers.add_argument("--keywords", type=Path,
                         help="Separate Keyword enum source; custom --artifacts files otherwise retain the combined-enum contract")
    markers.add_argument("--object-forms", type=Path, default=OBJECT_FORMS_PATH)
    markers.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.task == "reference":
        reference(args)
    elif args.task == "markers":
        markers_command(args)
    else:
        audit(args)


if __name__ == "__main__":
    main()
