//! Wave 6B lowering for targeted-player and target-name library searches with `shuffle_after: true`.
//!
//! Admits the closed CR 701.19 shapes representable on
//! `LibrarySelection::SearchTargetedLibrary` without card-name dispatch or lossy fallback:
//! 1. **Targeted library exile (`library_player: "$target.0"`, `searching_player: "$controller"`,
//!    `destination: "exile"`, `reveal: false`, `optional: false`, `shuffle_after: true`)**
//!    (e.g., *Extract*, `schema_version: 9`).
//!    Explicitly rejects `schema_version: 30` (face-down exile + continuous play permission,
//!    e.g., *Praetor's Grasp*) because face-down exile visibility and play-while-exiled grants
//!    require separate runtime contracts.
//! 2. **Target-object name library search (`name_target: "$target.0"`, `zone: "library"`,
//!    `shuffle_after: true`, `shuffle_before_placement: false`, `destination: "hand" | "battlefield"`)**
//!    (e.g., *Pack Hunt* and *Bifurcate*, `schema_version: 10`).
//!    Enforces CR 701.19b `reveal: true` for `destination: "hand"`.
//!
//! Non-matching `op: "search"` shapes return `Ok(None)` so existing lowerers keep ownership
//! and unsupported shapes (e.g., multizone name exile, opponent pile split, paired-player
//! top-of-library search) continue to fail closed.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{
    CardType, LibraryCardFilter, LibraryInstruction, LibrarySearchDestination, LibrarySelection,
};

use crate::lowering::context::{
    LoweringContext, LoweringResult, card_type_from_name, err, exact_bool, exact_keys, exact_u16,
    exact_u32, str_field,
};

const MIN_SCHEMA_VERSION: u16 = 6;
const TARGETED_EXILE_FACE_DOWN_SCHEMA: u32 = 30;
const TARGET_SLOT_ZERO_REF: &str = "$target.0";
const CONTROLLER_REF: &str = "$controller";

const TARGETED_EXILE_KEYS: &[&str] = &[
    "op",
    "zone",
    "count",
    "selector",
    "destination",
    "library_player",
    "searching_player",
    "optional",
    "reveal",
    "shuffle_after",
    "schema_version",
];

const TARGET_NAME_SEARCH_KEYS: &[&str] = &[
    "op",
    "zone",
    "count",
    "selector",
    "destination",
    "name_target",
    "reveal",
    "shuffle_after",
    "shuffle_before_placement",
    "schema_version",
];

const TARGET_PLAYER_BASIC_LAND_SEARCH_KEYS: &[&str] = &[
    "op",
    "zone",
    "count",
    "selector",
    "destination",
    "enters_tapped_override",
    "searching_player",
    "reveal",
    "shuffle_after",
    "schema_version",
];

const TARGET_PLAYER_BASIC_LAND_SCHEMA: u32 = 21;

/// Lower a Wave 6B targeted-player or target-name library search onto
/// `LibrarySelection::SearchTargetedLibrary`.
///
/// Returns `Ok(None)` when `map` is outside this module's closed shapes so callers
/// preserve existing lowering behavior and error reporting.
pub(crate) fn try_lower_search_shuffle_targeted(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if ctx.schema_version < MIN_SCHEMA_VERSION || str_field(map, "op") != Some("search") {
        return Ok(None);
    }

    if map.contains_key("library_player") && !map.contains_key("name_target") {
        return lower_targeted_library_exile(map, targets).map(Some);
    }

    if map.contains_key("searching_player")
        && !map.contains_key("library_player")
        && !map.contains_key("name_target")
        && !map.contains_key("public_search_chooser")
        && str_field(map, "searching_player") == Some(TARGET_SLOT_ZERO_REF)
        && map.get("schema_version").and_then(Value::as_u64)
            == Some(u64::from(TARGET_PLAYER_BASIC_LAND_SCHEMA))
    {
        return lower_target_player_basic_land_search(map, targets).map(Some);
    }

    if map.contains_key("name_target")
        && map.contains_key("zone")
        && !map.contains_key("target_qualifier")
        && !map.contains_key("public_search_chooser")
    {
        return lower_target_name_library_search(map, targets).map(Some);
    }

    Ok(None)
}

pub(crate) fn lower_target_player_top_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < MIN_SCHEMA_VERSION
        || !exact_keys(map, &["op", "targeted_players", "targeted_search_round"])
        || str_field(map, "op") != Some("search")
        || str_field(map, "targeted_players") != Some("$targets")
        || map["targeted_search_round"].as_u64() != Some(2)
        || !matches!(targets, [TargetRequirement::Player])
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "activate"
                && ability.active_zone == "battlefield"
                && ability.template_id() == Some("boast-target-player-private-library-top-search-v1")
                && ability.cost_schema.as_ref().is_some_and(|cost| {
                    cost.get("boast") == Some(&Value::Bool(true))
                        && cost.get("activation_limit").and_then(Value::as_str) == Some("once_per_turn")
                })
        })
        || !ctx.has_capability("activation.boast.fixed_restrictions")
        || !ctx.has_capability("activation.usage.once_per_turn")
        || !ctx.has_capability("library.search.target_player_private_top")
        || !ctx.has_capability("target.revalidate_resolution")
    {
        return Err(err("private top search requires one announced player and the exact search round"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchTargetedLibrary {
                filter: LibraryCardFilter::default(),
                min_count: 1,
                max_count: 1,
                destination: LibrarySearchDestination::LibraryTop,
                reveal: false,
                library_player_slot: Some(0),
                name_target_slot: None,
                actor_is_library_player: true,
            },
        },
    })
}

fn lower_targeted_library_exile(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if !exact_keys(map, TARGETED_EXILE_KEYS) {
        return Err(err(
            "targeted library exile search has unexpected or missing keys",
        ));
    }
    let op_schema = exact_u32(&map["schema_version"], "search.schema_version")?;
    if op_schema == TARGETED_EXILE_FACE_DOWN_SCHEMA {
        return Err(err(
            "targeted opponent face-down library exile with play permission requires a dedicated runtime contract",
        ));
    }
    if str_field(map, "zone") != Some("library") {
        return Err(err("targeted library exile requires zone: \"library\""));
    }
    if str_field(map, "destination") != Some("exile") {
        return Err(err(
            "targeted library exile requires destination: \"exile\"",
        ));
    }
    if str_field(map, "searching_player") != Some(CONTROLLER_REF) {
        return Err(err(
            "targeted library exile requires searching_player: \"$controller\"",
        ));
    }
    if str_field(map, "library_player") != Some(TARGET_SLOT_ZERO_REF) {
        return Err(err(
            "targeted library exile requires library_player: \"$target.0\"",
        ));
    }
    if !matches!(
        targets,
        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
    ) {
        return Err(err(
            "targeted library exile requires exactly one declared player target at slot 0",
        ));
    }
    if !exact_bool(&map["shuffle_after"], "search.shuffle_after")? {
        return Err(err(
            "targeted library exile requires shuffle_after: true (CR 701.19)",
        ));
    }
    if exact_bool(&map["optional"], "search.optional")? {
        return Err(err("targeted library exile requires optional: false"));
    }
    if exact_bool(&map["reveal"], "search.reveal")? {
        return Err(err("targeted library exile requires reveal: false"));
    }

    let (min_count, max_count) = parse_count_bounds(&map["count"])?;
    let filter = parse_simple_selector(&map["selector"])?;

    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchTargetedLibrary {
                filter,
                min_count,
                max_count,
                destination: LibrarySearchDestination::Exile,
                reveal: false,
                library_player_slot: Some(0),
                name_target_slot: None,
                actor_is_library_player: false,
            },
        },
    })
}

fn lower_target_player_basic_land_search(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if !exact_keys(map, TARGET_PLAYER_BASIC_LAND_SEARCH_KEYS) {
        return Err(err(
            "target-player basic land search has unexpected or missing keys",
        ));
    }
    let op_schema = exact_u32(&map["schema_version"], "search.schema_version")?;
    if op_schema != TARGET_PLAYER_BASIC_LAND_SCHEMA {
        return Err(err(
            "target-player basic land search requires schema_version 21",
        ));
    }
    if str_field(map, "zone") != Some("library") {
        return Err(err(
            "target-player basic land search requires zone: \"library\"",
        ));
    }
    if str_field(map, "searching_player") != Some(TARGET_SLOT_ZERO_REF) {
        return Err(err(
            "target-player basic land search requires searching_player: \"$target.0\"",
        ));
    }
    if targets.len() != 1
        || !matches!(
            targets[0],
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        )
    {
        return Err(err(
            "target-player basic land search requires exactly one declared player target at slot 0",
        ));
    }
    if !exact_bool(&map["shuffle_after"], "search.shuffle_after")? {
        return Err(err(
            "target-player basic land search requires shuffle_after: true (CR 701.19)",
        ));
    }
    if exact_bool(&map["reveal"], "search.reveal")? {
        return Err(err(
            "target-player basic land search requires reveal: false",
        ));
    }
    if str_field(map, "destination") != Some("battlefield") {
        return Err(err(
            "target-player basic land search requires destination: \"battlefield\"",
        ));
    }
    let enters_tapped =
        exact_bool(&map["enters_tapped_override"], "search.enters_tapped_override")?;
    let destination = if enters_tapped {
        LibrarySearchDestination::BattlefieldTapped
    } else {
        LibrarySearchDestination::Battlefield
    };
    let (min_count, max_count) = parse_count_bounds(&map["count"])?;
    if min_count != 1 || max_count != 1 {
        return Err(err(
            "target-player basic land search requires count bounds 1..=1",
        ));
    }
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    if !exact_keys(selector, &["supertypes", "types"]) {
        return Err(err(
            "target-player basic land search selector must contain only supertypes and types",
        ));
    }
    let supertypes = selector["supertypes"]
        .as_array()
        .ok_or_else(|| err("search selector.supertypes must be an array"))?;
    let types = selector["types"]
        .as_array()
        .ok_or_else(|| err("search selector.types must be an array"))?;
    if supertypes.len() != 1 || supertypes[0].as_str() != Some("basic") {
        return Err(err(
            "target-player basic land search requires selector.supertypes == [\"basic\"]",
        ));
    }
    if types.len() != 1 || types[0].as_str() != Some("land") {
        return Err(err(
            "target-player basic land search requires selector.types == [\"land\"]",
        ));
    }

    // CR 701.19b: searching a hidden library for a card with a stated quality
    // (basic land) allows failing to find even when count.minimum is 1.
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchTargetedLibrary {
                filter: LibraryCardFilter {
                    supertypes_all: vec!["basic".to_owned()],
                    types_all: vec![CardType::Land],
                    ..LibraryCardFilter::default()
                },
                min_count: 0,
                max_count: 1,
                destination,
                reveal: false,
                library_player_slot: Some(0),
                name_target_slot: None,
                actor_is_library_player: true,
            },
        },
    })
}

fn lower_target_name_library_search(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if !exact_keys(map, TARGET_NAME_SEARCH_KEYS) {
        return Err(err(
            "target-name library search has unexpected or missing keys",
        ));
    }
    let _op_schema = exact_u32(&map["schema_version"], "search.schema_version")?;
    if str_field(map, "zone") != Some("library") {
        return Err(err("target-name library search requires zone: \"library\""));
    }
    if str_field(map, "name_target") != Some(TARGET_SLOT_ZERO_REF) {
        return Err(err(
            "target-name library search requires name_target: \"$target.0\"",
        ));
    }
    if targets.len() != 1
        || matches!(
            targets[0],
            TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::AnyTarget
                | TargetRequirement::StackSpell { .. }
                | TargetRequirement::StackSpellOrAbility { .. }
                | TargetRequirement::StackAbility { .. }
        )
    {
        return Err(err(
            "target-name library search requires exactly one declared permanent target at slot 0",
        ));
    }
    if !exact_bool(&map["shuffle_after"], "search.shuffle_after")? {
        return Err(err(
            "target-name library search requires shuffle_after: true (CR 701.19)",
        ));
    }
    if exact_bool(
        &map["shuffle_before_placement"],
        "search.shuffle_before_placement",
    )? {
        return Err(err(
            "target-name library search requires shuffle_before_placement: false",
        ));
    }

    let reveal = exact_bool(&map["reveal"], "search.reveal")?;
    let destination = match str_field(map, "destination") {
        Some("hand") => {
            // CR 701.19b: searching a hidden library for a card with a stated quality
            // (same name as a target object) and putting it into hand requires revealing it.
            if !reveal {
                return Err(err(
                    "target-name library search to hand requires reveal: true (CR 701.19b)",
                ));
            }
            LibrarySearchDestination::Hand
        }
        Some("battlefield") => LibrarySearchDestination::Battlefield,
        Some(other) => {
            return Err(err(format!(
                "target-name library search has unsupported destination `{other}`"
            )));
        }
        None => {
            return Err(err(
                "target-name library search requires string field `destination`",
            ));
        }
    };

    let (min_count, max_count) = parse_count_bounds(&map["count"])?;
    let filter = parse_simple_selector(&map["selector"])?;

    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchTargetedLibrary {
                filter,
                min_count,
                max_count,
                destination,
                reveal,
                library_player_slot: None,
                name_target_slot: Some(0),
                actor_is_library_player: false,
            },
        },
    })
}

fn parse_count_bounds(value: &Value) -> LoweringResult<(u16, u16)> {
    let map = value
        .as_object()
        .ok_or_else(|| err("search count bounds must be an object"))?;
    if !exact_keys(map, &["minimum", "maximum"]) {
        return Err(err("search count bounds must contain only minimum and maximum"));
    }
    let minimum = exact_u16(&map["minimum"], "search.count.minimum")?;
    let maximum = exact_u16(&map["maximum"], "search.count.maximum")?;
    if maximum == 0 {
        return Err(err("search maximum must be positive"));
    }
    if minimum > maximum {
        return Err(err("search minimum cannot exceed maximum"));
    }
    Ok((minimum, maximum))
}

fn parse_simple_selector(value: &Value) -> LoweringResult<LibraryCardFilter> {
    let map = value
        .as_object()
        .ok_or_else(|| err("search selector must be an object"))?;
    if map.is_empty() {
        return Ok(LibraryCardFilter::default());
    }
    if !exact_keys(map, &["types_any"]) {
        return Err(err(
            "search selector shape is outside the closed targeted-search contract",
        ));
    }
    let items = map["types_any"]
        .as_array()
        .ok_or_else(|| err("search selector.types_any must be an array"))?;
    if items.is_empty() {
        return Err(err("search selector.types_any must not be empty"));
    }
    let mut types_any: Vec<CardType> = Vec::with_capacity(items.len());
    for item in items {
        let name = item
            .as_str()
            .ok_or_else(|| err("search selector.types_any entries must be strings"))?;
        let card_type = card_type_from_name(name)
            .ok_or_else(|| err(format!("unsupported search card type `{name}`")))?;
        types_any.push(card_type);
    }
    Ok(LibraryCardFilter {
        types_any,
        ..LibraryCardFilter::default()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_record_program(schema_version: u16) -> (CardRecord, CardProgram, u16) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Synthetic Test Sorcery".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program, schema_version)
    }

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().expect("object").clone()
    }

    #[test]
    fn lowers_targeted_library_exile_shape() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "exile",
            "library_player": "$target.0",
            "searching_player": "$controller",
            "optional": false,
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 9
        }));
        let targets = [TargetRequirement::Player];
        let op = try_lower_search_shuffle_targeted(&ctx, &node, &targets)
            .expect("should lower")
            .expect("should match");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchTargetedLibrary {
                        filter: LibraryCardFilter::default(),
                        min_count: 1,
                        max_count: 1,
                        destination: LibrarySearchDestination::Exile,
                        reveal: false,
                        library_player_slot: Some(0),
                        name_target_slot: None,
                        actor_is_library_player: false,
                    }
                }
            }
        );
    }

    #[test]
    fn rejects_face_down_targeted_exile_schema_30() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "exile",
            "library_player": "$target.0",
            "searching_player": "$controller",
            "optional": false,
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 30
        }));
        let err = try_lower_search_shuffle_targeted(&ctx, &node, &[TargetRequirement::OpponentPlayer])
            .expect_err("schema 30 face-down exile must fail closed");
        assert!(err.message.contains("face-down"));
    }

    #[test]
    fn lowers_target_name_search_to_hand_revealed() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": {},
            "destination": "hand",
            "name_target": "$target.0",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 10
        }));
        let targets = [TargetRequirement::Creature];
        let op = try_lower_search_shuffle_targeted(&ctx, &node, &targets)
            .expect("should lower")
            .expect("should match");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchTargetedLibrary {
                        filter: LibraryCardFilter::default(),
                        min_count: 0,
                        max_count: 3,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        library_player_slot: None,
                        name_target_slot: Some(0),
                        actor_is_library_player: false,
                    }
                }
            }
        );
    }

    #[test]
    fn lowers_target_name_permanent_search_to_battlefield() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 1 },
            "selector": {
                "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]
            },
            "destination": "battlefield",
            "name_target": "$target.0",
            "reveal": false,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 10
        }));
        let targets = [TargetRequirement::Creature];
        let op = try_lower_search_shuffle_targeted(&ctx, &node, &targets)
            .expect("should lower")
            .expect("should match");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchTargetedLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![
                                CardType::Artifact,
                                CardType::Battle,
                                CardType::Creature,
                                CardType::Enchantment,
                                CardType::Land,
                                CardType::Planeswalker,
                            ],
                            ..LibraryCardFilter::default()
                        },
                        min_count: 0,
                        max_count: 1,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        library_player_slot: None,
                        name_target_slot: Some(0),
                        actor_is_library_player: false,
                    }
                }
            }
        );
    }

    #[test]
    fn rejects_unrevealed_target_name_search_to_hand() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": {},
            "destination": "hand",
            "name_target": "$target.0",
            "reveal": false,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 10
        }));
        let err = try_lower_search_shuffle_targeted(&ctx, &node, &[TargetRequirement::Creature])
            .expect_err("CR 701.19b requires reveal: true to hand");
        assert!(err.message.contains("reveal: true"));
    }

    #[test]
    fn rejects_shuffle_after_false_and_wrong_target_categories() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let bad_shuffle = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "exile",
            "library_player": "$target.0",
            "searching_player": "$controller",
            "optional": false,
            "reveal": false,
            "shuffle_after": false,
            "schema_version": 9
        }));
        assert!(
            try_lower_search_shuffle_targeted(&ctx, &bad_shuffle, &[TargetRequirement::Player])
                .is_err()
        );
        let wrong_target = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "exile",
            "library_player": "$target.0",
            "searching_player": "$controller",
            "optional": false,
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 9
        }));
        assert!(
            try_lower_search_shuffle_targeted(&ctx, &wrong_target, &[TargetRequirement::Creature])
                .is_err()
        );
    }

    #[test]
    fn ignores_out_of_scope_search_shapes() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);

        let multizone = as_map(json!({
            "op": "search",
            "name_target": "$target.0",
            "searching_player": "$controller",
            "target_qualifier": "nonbasic land",
            "schema_version": 19
        }));
        assert!(try_lower_search_shuffle_targeted(&ctx, &multizone, &[]).unwrap().is_none());

        let opponent_split = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 3, "maximum": 3 },
            "selector": {},
            "destination": "hand",
            "public_search_chooser": "$target.0",
            "reveal": true,
            "shuffle_after": true,
            "schema_version": 31
        }));
        assert!(
            try_lower_search_shuffle_targeted(&ctx, &opponent_split, &[])
                .unwrap()
                .is_none()
        );

        let paired = as_map(json!({
            "op": "search",
            "targeted_players": "$targets",
            "targeted_search_round": 1
        }));
        assert!(try_lower_search_shuffle_targeted(&ctx, &paired, &[]).unwrap().is_none());
    }

    #[test]
    fn lowers_target_player_basic_land_search_tapped() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let node = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "searching_player": "$target.0",
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 21
        }));
        let op = try_lower_search_shuffle_targeted(&ctx, &node, &[TargetRequirement::Player])
            .expect("should lower")
            .expect("should match");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchTargetedLibrary {
                        filter: LibraryCardFilter {
                            supertypes_all: vec!["basic".to_owned()],
                            types_all: vec![CardType::Land],
                            ..LibraryCardFilter::default()
                        },
                        min_count: 0,
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        library_player_slot: Some(0),
                        name_target_slot: None,
                        actor_is_library_player: true,
                    }
                }
            }
        );
    }

    #[test]
    fn rejects_invalid_target_player_basic_land_search_shapes() {
        let (record, program, schema) = make_record_program(6);
        let ctx = LoweringContext::new(&record, &program, schema);
        let bad_target = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "searching_player": "$target.0",
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 21
        }));
        assert!(
            try_lower_search_shuffle_targeted(&ctx, &bad_target, &[TargetRequirement::Creature])
                .is_err()
        );
        let bad_selector = as_map(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "supertypes": ["snow"], "types": ["land"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "searching_player": "$target.0",
            "reveal": false,
            "shuffle_after": true,
            "schema_version": 21
        }));
        assert!(
            try_lower_search_shuffle_targeted(&ctx, &bad_selector, &[TargetRequirement::Player])
                .is_err()
        );
    }
}
