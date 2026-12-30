//! Lowering helpers for owner-zone moves, whole/random hand discards, and named zone search.
//!
//! Covers:
//! - `move` (`move_to_owner_library`, `move_source_to_owner_zone`, and targeted hand return)
//! - `discard_whole_hands` / `discard_whole_hand` -> `Operation::DiscardHands`
//! - `discard_random_cards` / `discard_random_hand` -> `Operation::DiscardHands`
//! - `discard_hands` -> `Operation::DiscardHands`
//! - `search_named_library_or_graveyard` -> `Operation::SearchNamedLibraryOrGraveyard`
//!
//! Every helper has the exact `lowering::instructions::Handler` signature so it can be
//! registered directly in `OPCODE_TABLE` with zero glue wrappers.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{Operation, RecipientRef};
use crate::game::artifacts::TokenDefinition;
use crate::game::state::{LibraryPosition, Zone};

use super::context::{LoweringContext, LoweringError, LoweringResult};

const CAP_FIXED_OWNER_ZONE_MOVE: &str = "zone.single_owner_move.fixed_destination";
const CAP_GRAVEYARD_LIBRARY_TARGET: &str = "zone.single_owner_move.graveyard_library_target";
const CAP_DRAW_SOURCE_OWNER_TOP: &str = "zone.library_top.source_after_private_draw";

const MAX_RANDOM_DISCARD_COUNT: u64 = 4;
const MAX_NAMED_SEARCH_LEN: usize = 200;

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_allowed_keys(map: &Map<String, Value>, allowed: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unsupported field `{key}` in `{op}`")));
        }
    }
    Ok(())
}

fn require_exact_keys(map: &Map<String, Value>, required: &[&str], op: &str) -> LoweringResult<()> {
    require_allowed_keys(map, required, op)?;
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_string_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    op: &str,
) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn require_version_one(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<()> {
    match map.get(key).and_then(Value::as_u64) {
        Some(1) => Ok(()),
        _ => Err(err(format!("`{op}` requires `{key}` to be integer 1"))),
    }
}

fn require_capability(ctx: &LoweringContext<'_>, cap: &str, op: &str) -> LoweringResult<()> {
    let Some(ability) = ctx.current_ability else {
        return Err(err(format!("`{op}` requires an active ability context")));
    };
    if ability.capability_dependencies.iter().any(|c| c == cap) {
        Ok(())
    } else {
        Err(err(format!(
            "`{op}` requires capability dependency `{cap}`"
        )))
    }
}

fn is_graveyard_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. } => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Graveyard]
        }
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|p| p.zones.as_slice() == [Zone::Graveyard])
        }
        _ => false,
    }
}

fn value_references_target(value: &Value) -> bool {
    match value {
        Value::String(s) => s == "$targets" || s.starts_with("$target."),
        Value::Array(items) => items.iter().any(value_references_target),
        Value::Object(map) => map.values().any(value_references_target),
        _ => false,
    }
}

fn sibling_effect_references_target(
    ctx: &LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> bool {
    if ability.effects.len() <= 1 {
        return false;
    }
    ability.effects.iter().enumerate().any(|(idx, effect)| {
        Some(idx) != ctx.current_instruction_index && value_references_target(effect)
    })
}

fn is_battlefield_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|p| p.zones.as_slice() == [Zone::Battlefield])
        }
        _ => false,
    }
}

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::TargetController
    )
}

fn parse_move_destination(map: &Map<String, Value>, op: &str) -> LoweringResult<Zone> {
    match require_string_field(map, "destination", op)? {
        "hand" => Ok(Zone::Hand),
        "library" => Ok(Zone::Library),
        other => Err(err(format!(
            "`{op}` does not support destination `{other}`"
        ))),
    }
}

fn parse_library_position(value: &Value, op: &str) -> LoweringResult<LibraryPosition> {
    match value {
        Value::String(s) if s == "top" => Ok(LibraryPosition::Top),
        Value::String(s) if s == "bottom" => Ok(LibraryPosition::Bottom),
        Value::Number(n) => {
            let ordinal = n
                .as_u64()
                .ok_or_else(|| err(format!("`{op}` library position must be an integer")))?;
            if (2..=4).contains(&ordinal) {
                Ok(LibraryPosition::FromTop(ordinal as usize))
            } else {
                Err(err(format!(
                    "`{op}` library ordinal position `{ordinal}` is outside supported range 2..=4"
                )))
            }
        }
        _ => Err(err(format!(
            "`{op}` requires library position `top`, `bottom`, or integer 2..=4"
        ))),
    }
}

fn parse_position_for_destination(
    map: &Map<String, Value>,
    destination: Zone,
    op: &str,
) -> LoweringResult<Option<LibraryPosition>> {
    match (destination, map.get("position")) {
        (Zone::Hand, None) => Ok(None),
        (Zone::Hand, Some(_)) => Err(err(format!(
            "`{op}` with destination `hand` must not specify `position`"
        ))),
        (Zone::Library, Some(value)) => Ok(Some(parse_library_position(value, op)?)),
        (Zone::Library, None) => Err(err(format!(
            "`{op}` with destination `library` requires `position`"
        ))),
        _ => Err(err(format!("`{op}` has unsupported destination zone"))),
    }
}

fn parse_discard_players(value: &Value, targets: &[TargetRequirement], op: &str) -> LoweringResult<RecipientRef> {
    match value {
        Value::String(s) if s == "all" => Ok(RecipientRef::AllPlayers),
        Value::String(s) if s == "opponents" => Ok(RecipientRef::Opponents),
        Value::String(s) if s == "$targets" => Err(err(format!(
            "`{op}` does not yet support multi-target `$targets` players"
        ))),
        Value::Array(items) if items.len() == 1 => match items[0].as_str() {
            Some("$controller") => Ok(RecipientRef::Controller),
            Some("$target.0") => {
                if targets.len() != 1 || !is_player_target(&targets[0]) {
                    return Err(err(format!(
                        "`{op}` with players `[\"$target.0\"]` requires a single player target"
                    )));
                }
                Ok(RecipientRef::AnnouncedTarget { slot: 0 })
            }
            Some(other) => Err(err(format!(
                "`{op}` does not support player binding `{other}`"
            ))),
            None => Err(err(format!(
                "`{op}` requires string entries in `players` array"
            ))),
        },
        _ => Err(err(format!(
            "`{op}` requires `players` to be `\"all\"`, `\"opponents\"`, `[\"$controller\"]`, or `[\"$target.0\"]`"
        ))),
    }
}

fn check_preceded_by_private_draw_one(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    let Some(ability) = ctx.current_ability else {
        return Err(err(format!("`{op}` requires an active ability context")));
    };
    if ctx.current_instruction_index != Some(1) {
        return Err(err(format!(
            "`{op}` with `draw_source_owner_top_version` must be instruction index 1"
        )));
    }
    let Some(prev) = ability.effects.first().and_then(Value::as_object) else {
        return Err(err(format!(
            "`{op}` with `draw_source_owner_top_version` requires a preceding draw effect"
        )));
    };
    let is_draw = prev.get("op").and_then(Value::as_str) == Some("draw");
    let count_one = prev
        .get("count")
        .or_else(|| prev.get("amount"))
        .and_then(Value::as_u64)
        == Some(1);
    let private_player = prev
        .get("player")
        .and_then(Value::as_str)
        .is_none_or(|p| p == "$controller");
    if is_draw && count_one && private_player {
        Ok(())
    } else {
        Err(err(format!(
            "`{op}` with `draw_source_owner_top_version` requires preceding private draw(1)"
        )))
    }
}

// ============================================================================
// Public `OPCODE_TABLE` handlers
// ============================================================================

/// Unified handler for the corpus `"move"` opcode.
///
/// Dispatches:
/// - `card == "$target.0"` with `destination == "library"` -> `Operation::MoveToOwnerLibrary`
/// - `card == "$target.0"` with `destination == "hand"` -> `Operation::ReturnToHand`
/// - `card == "$source.zone_object"` -> `Operation::MoveSourceToOwnerZone`
///
/// Fails closed on `stack_spell_owner_hand_return`, `source_attachment`, unknown keys,
/// unsupported destinations, and invalid positions.
pub fn lower_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const ALLOWED: &[&str] = &[
        "op",
        "card",
        "destination",
        "position",
        "graveyard_library_target_version",
        "draw_source_owner_top_version",
        "stack_spell_owner_hand_return",
    ];
    require_allowed_keys(map, ALLOWED, "move")?;

    let card = map
        .get("card")
        .ok_or_else(|| err("`move` is missing required field `card`"))?;

    match card {
        Value::String(s) if s == "$target.0" => lower_move_target(ctx, map, targets),
        Value::String(s) if s == "$source.zone_object" => {
            lower_move_source_to_owner_zone(ctx, map, targets, derivatives)
        }
        Value::Object(obj)
            if obj.get("kind").and_then(Value::as_str) == Some("source_attachment") =>
        {
            Err(err(
                "`move` with `source_attachment` requires missing variant: MoveAttachedToOwnerZone",
            ))
        }
        _ => Err(err("`move` requires `card` to be `$target.0` or `$source.zone_object`")),
    }
}

fn lower_move_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if map.contains_key("stack_spell_owner_hand_return") {
        return Err(err(
            "`move` with `stack_spell_owner_hand_return` requires missing variant: Zone::Stack -> Zone::Hand",
        ));
    }
    if map.contains_key("draw_source_owner_top_version") {
        return Err(err(
            "`move` cannot combine `draw_source_owner_top_version` with `$target.0`",
        ));
    }

    let destination = parse_move_destination(map, "move")?;
    let position = parse_position_for_destination(map, destination, "move")?;

    match destination {
        Zone::Hand => {
            if map.contains_key("graveyard_library_target_version") {
                return Err(err(
                    "`move` cannot combine `graveyard_library_target_version` with destination `hand`",
                ));
            }
            if targets.len() != 1 || !is_battlefield_target(&targets[0]) {
                return Err(err(
                    "`move` to `hand` requires a single battlefield target",
                ));
            }
            Ok(Operation::ReturnToHand { target: 0 })
        }
        Zone::Library => {
            let position = position.ok_or_else(|| {
                err("`move` with destination `library` requires `position`")
            })?;
            if map.contains_key("graveyard_library_target_version") {
                require_version_one(map, "graveyard_library_target_version", "move")?;
                if !matches!(position, LibraryPosition::Top | LibraryPosition::Bottom) {
                    return Err(err(
                        "`move` with `graveyard_library_target_version` only supports `top` or `bottom`",
                    ));
                }
                if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
                    return Err(err(
                        "`move` with `graveyard_library_target_version` requires a single graveyard target",
                    ));
                }
                require_capability(ctx, CAP_GRAVEYARD_LIBRARY_TARGET, "move")?;
            } else {
                if targets.len() != 1
                    || !(is_battlefield_target(&targets[0]) || is_graveyard_target(&targets[0]))
                {
                    return Err(err(
                        "`move` to `library` requires a single battlefield or graveyard target",
                    ));
                }
                require_capability(ctx, CAP_FIXED_OWNER_ZONE_MOVE, "move")?;
            }
            Ok(Operation::MoveToOwnerLibrary {
                target: 0,
                position,
            })
        }
        _ => Err(err("`move` destination must be `hand` or `library`")),
    }
}

/// Lower `move_to_owner_library` directly into `Operation::MoveToOwnerLibrary`.
pub fn lower_move_to_owner_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const ALLOWED: &[&str] = &[
        "op",
        "card",
        "destination",
        "position",
        "graveyard_library_target_version",
    ];
    require_allowed_keys(map, ALLOWED, "move_to_owner_library")?;

    if require_string_field(map, "card", "move_to_owner_library")? != "$target.0" {
        return Err(err("`move_to_owner_library` requires `card` to be `$target.0`"));
    }
    if let Some(dest) = map.get("destination") {
        if dest.as_str() != Some("library") {
            return Err(err(
                "`move_to_owner_library` requires destination `library`",
            ));
        }
    }
    let pos_val = map
        .get("position")
        .ok_or_else(|| err("`move_to_owner_library` requires `position`"))?;
    let position = parse_library_position(pos_val, "move_to_owner_library")?;

    if map.contains_key("graveyard_library_target_version") {
        require_version_one(
            map,
            "graveyard_library_target_version",
            "move_to_owner_library",
        )?;
        if !matches!(position, LibraryPosition::Top | LibraryPosition::Bottom) {
            return Err(err(
                "`move_to_owner_library` with `graveyard_library_target_version` only supports `top` or `bottom`",
            ));
        }
        if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
            return Err(err(
                "`move_to_owner_library` with `graveyard_library_target_version` requires a single graveyard target",
            ));
        }
        require_capability(ctx, CAP_GRAVEYARD_LIBRARY_TARGET, "move_to_owner_library")?;
    } else {
        if targets.len() != 1
            || !(is_battlefield_target(&targets[0]) || is_graveyard_target(&targets[0]))
        {
            return Err(err(
                "`move_to_owner_library` requires a single battlefield or graveyard target",
            ));
        }
        require_capability(ctx, CAP_FIXED_OWNER_ZONE_MOVE, "move_to_owner_library")?;
    }

    Ok(Operation::MoveToOwnerLibrary {
        target: 0,
        position,
    })
}

/// Lower `move_source_to_owner_zone` (or `"move"` with `card == "$source.zone_object"`)
/// into `Operation::MoveSourceToOwnerZone`.
pub fn lower_move_source_to_owner_zone(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const ALLOWED: &[&str] = &[
        "op",
        "card",
        "destination",
        "position",
        "draw_source_owner_top_version",
    ];
    require_allowed_keys(map, ALLOWED, "move_source_to_owner_zone")?;

    if require_string_field(map, "card", "move_source_to_owner_zone")? != "$source.zone_object" {
        return Err(err(
            "`move_source_to_owner_zone` requires `card` to be `$source.zone_object`",
        ));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("`move_source_to_owner_zone` requires an active ability context"))?;
    if !targets.is_empty() && !sibling_effect_references_target(ctx, ability) {
        return Err(err(
            "`move_source_to_owner_zone` must not declare targets",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(err(
            "`move_source_to_owner_zone` requires `active_zone == \"battlefield\"`",
        ));
    }

    let destination = parse_move_destination(map, "move_source_to_owner_zone")?;
    let position = parse_position_for_destination(map, destination, "move_source_to_owner_zone")?;

    if map.contains_key("draw_source_owner_top_version") {
        require_version_one(
            map,
            "draw_source_owner_top_version",
            "move_source_to_owner_zone",
        )?;
        if destination != Zone::Library || position != Some(LibraryPosition::Top) {
            return Err(err(
                "`draw_source_owner_top_version` requires destination `library` and position `top`",
            ));
        }
        check_preceded_by_private_draw_one(ctx, "move_source_to_owner_zone")?;
        require_capability(ctx, CAP_DRAW_SOURCE_OWNER_TOP, "move_source_to_owner_zone")?;
    } else {
        require_capability(ctx, CAP_FIXED_OWNER_ZONE_MOVE, "move_source_to_owner_zone")?;
    }

    Ok(Operation::MoveSourceToOwnerZone {
        destination,
        position,
    })
}

/// Lower `discard_whole_hands` / `discard_whole_hand` into `Operation::DiscardHands`
/// with `random_count: None`.
pub fn lower_discard_whole_hands(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const REQUIRED: &[&str] = &["op", "actor", "players"];
    require_exact_keys(map, REQUIRED, "discard_whole_hands")?;

    if require_string_field(map, "actor", "discard_whole_hands")? != "$controller" {
        return Err(err(
            "`discard_whole_hands` requires `actor` to be `$controller`",
        ));
    }
    let players_val = map
        .get("players")
        .ok_or_else(|| err("`discard_whole_hands` requires `players`"))?;
    let players = parse_discard_players(players_val, targets, "discard_whole_hands")?;

    Ok(Operation::DiscardHands {
        players,
        random_count: None,
    })
}

/// Lower `discard_random_cards` / `discard_random_hand` into `Operation::DiscardHands`
/// with `random_count: Some(1..=4)`.
pub fn lower_discard_random_cards(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const REQUIRED: &[&str] = &["op", "actor", "players", "count"];
    require_exact_keys(map, REQUIRED, "discard_random_cards")?;

    if require_string_field(map, "actor", "discard_random_cards")? != "$controller" {
        return Err(err(
            "`discard_random_cards` requires `actor` to be `$controller`",
        ));
    }
    let count = map
        .get("count")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("`discard_random_cards` requires integer `count` in 1..=4"))?;
    if !(1..=MAX_RANDOM_DISCARD_COUNT).contains(&count) {
        return Err(err(format!(
            "`discard_random_cards` count `{count}` is outside supported range 1..={MAX_RANDOM_DISCARD_COUNT}"
        )));
    }
    let players_val = map
        .get("players")
        .ok_or_else(|| err("`discard_random_cards` requires `players`"))?;
    let players = parse_discard_players(players_val, targets, "discard_random_cards")?;

    Ok(Operation::DiscardHands {
        players,
        random_count: Some(count as u8),
    })
}

/// Lower `discard_hands` (unified whole/random hand discard) into `Operation::DiscardHands`.
pub fn lower_discard_hands(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("count") {
        lower_discard_random_cards(ctx, map, targets, derivatives)
    } else {
        lower_discard_whole_hands(ctx, map, targets, derivatives)
    }
}

/// Lower `search_named_library_or_graveyard` into `Operation::SearchNamedLibraryOrGraveyard`.
///
/// Accepts `schema_version: 1` only; fails closed on `schema_version: 2` (`basic_land: true`),
/// extra keys, wrong `player`, and invalid card names.
pub fn lower_search_named_library_or_graveyard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const REQUIRED: &[&str] = &["op", "player", "search"];
    require_exact_keys(map, REQUIRED, "search_named_library_or_graveyard")?;

    if require_string_field(map, "player", "search_named_library_or_graveyard")? != "$controller" {
        return Err(err(
            "`search_named_library_or_graveyard` requires `player` to be `$controller`",
        ));
    }

    let search = map
        .get("search")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            err("`search_named_library_or_graveyard` requires object field `search`")
        })?;
    const SEARCH_REQUIRED: &[&str] = &["schema_version", "name", "optional"];
    require_exact_keys(
        search,
        SEARCH_REQUIRED,
        "search_named_library_or_graveyard.search",
    )?;
    require_version_one(
        search,
        "schema_version",
        "search_named_library_or_graveyard.search",
    )?;

    let name = require_string_field(search, "name", "search_named_library_or_graveyard.search")?;
    if name.is_empty()
        || name != name.trim()
        || name.len() > MAX_NAMED_SEARCH_LEN
        || name.contains('\n')
        || name.contains('\r')
        || name.starts_with('$')
    {
        return Err(err(
            "`search_named_library_or_graveyard` requires a valid literal card `name`",
        ));
    }

    let optional = search
        .get("optional")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            err("`search_named_library_or_graveyard.search` requires boolean field `optional`")
        })?;

    Ok(Operation::SearchNamedLibraryOrGraveyard {
        name: name.to_string(),
        optional,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::object_predicate::ObjectPredicate;
    use crate::game::artifacts::CardType;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{U}".to_string()),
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
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn graveyard_target() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn move_to_owner_library_lowers_positions_and_graveyard_version() {
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_FIXED_OWNER_ZONE_MOVE],
            vec![],
        );
        let base = LoweringContext::new(&rec, &prog, 3);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // Academy Ruins: graveyard artifact -> library top
        let top = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
        });
        assert_eq!(
            lower_move(&ctx, as_map(&top), &[graveyard_target()], &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }
        );

        // Barkform Harvester: graveyard -> library bottom
        let bottom = json!({
            "op": "move_to_owner_library",
            "card": "$target.0",
            "destination": "library",
            "position": "bottom",
        });
        assert_eq!(
            lower_move_to_owner_library(&ctx, as_map(&bottom), &[graveyard_target()], &mut derivs)
                .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );

        // Isolation at Orthanc (2) and Lost to Legend (4)
        for ordinal in [2u64, 3, 4] {
            let ord = json!({
                "op": "move",
                "card": "$target.0",
                "destination": "library",
                "position": ordinal,
            });
            assert_eq!(
                lower_move(&ctx, as_map(&ord), &[TargetRequirement::Creature], &mut derivs)
                    .unwrap(),
                Operation::MoveToOwnerLibrary {
                    target: 0,
                    position: LibraryPosition::FromTop(ordinal as usize),
                }
            );
        }

        // Bounce Off: battlefield -> hand
        let hand = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "hand",
        });
        assert_eq!(
            lower_move(&ctx, as_map(&hand), &[TargetRequirement::Creature], &mut derivs).unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // graveyard_library_target_version: 1
        let (gy_rec, gy_prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec![CAP_GRAVEYARD_LIBRARY_TARGET],
            vec![],
        );
        let gy_base = LoweringContext::new(&gy_rec, &gy_prog, 6);
        let gy_ctx = gy_base
            .for_ability(&gy_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let gylib = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "library",
            "position": "bottom",
            "graveyard_library_target_version": 1,
        });
        // graveyard_library_target_version: 1 with Object graveyard target (owner_relation: any)
        let gy_object_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let gy_alt_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert_eq!(
            lower_move(&ctx, as_map(&bottom), &[gy_object_target.clone()], &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );
        assert_eq!(
            lower_move(&ctx, as_map(&top), &[gy_alt_target], &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }
        );
        let gylib_top = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
            "graveyard_library_target_version": 1,
        });
        assert_eq!(
            lower_move(&gy_ctx, as_map(&gylib_top), &[gy_object_target], &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }
        );

        // Non-graveyard Object targets and mixed ObjectAlternatives are rejected
        let exile_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Exile],
                ..ObjectPredicate::default()
            },
        };
        let mixed_alt_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert!(lower_move(&ctx, as_map(&bottom), &[exile_target], &mut derivs).is_err());
        assert!(lower_move(&gy_ctx, as_map(&gylib_top), &[mixed_alt_target], &mut derivs).is_err());

        // graveyard_library_target_version: 1
        assert_eq!(
            lower_move(&gy_ctx, as_map(&gylib), &[graveyard_target()], &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );
    }

    #[test]
    fn move_source_to_owner_zone_lowers_hand_library_and_divining_top() {
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_FIXED_OWNER_ZONE_MOVE],
            vec![],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // Crovax: source -> hand
        let to_hand = json!({
            "op": "move",
            "card": "$source.zone_object",
            "destination": "hand",
        });
        assert_eq!(
            lower_move(&ctx, as_map(&to_hand), &[], &mut derivs).unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Hand,
                position: None,
            }
        );

        // Cromat: source -> library top
        let to_top = json!({
            "op": "move_source_to_owner_zone",
            "card": "$source.zone_object",
            "destination": "library",
            "position": "top",
        });
        assert_eq!(
            lower_move_source_to_owner_zone(&ctx, as_map(&to_top), &[], &mut derivs).unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Top),
            }
        );

        // Sensei's Divining Top: [draw(1), move($source.zone_object, library, top, draw_source_owner_top_version: 1)]
        let (sdt_rec, sdt_prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_DRAW_SOURCE_OWNER_TOP],
            vec![
                json!({ "op": "draw", "count": 1, "player": "$controller" }),
                json!({
                    "op": "move",
                    "card": "$source.zone_object",
                    "destination": "library",
                    "position": "top",
                    "draw_source_owner_top_version": 1,
                }),
            ],
        );
        let sdt_base = LoweringContext::new(&sdt_rec, &sdt_prog, 6);
        let sdt_ctx = sdt_base
            .for_ability(&sdt_prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        assert_eq!(
            lower_move(
                &sdt_ctx,
                as_map(&sdt_prog.abilities[0].effects[1]),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Top),
            }
        );
    }

    #[test]
    fn move_rejects_invalid_and_unsupported_shapes() {
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_FIXED_OWNER_ZONE_MOVE],
            vec![],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // Unknown key
        let bad_key = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
            "extra": true,
        });
        assert!(lower_move(&ctx, as_map(&bad_key), &[TargetRequirement::Creature], &mut derivs).is_err());

        // Hand with position
        let hand_pos = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "hand",
            "position": "top",
        });
        assert!(lower_move(&ctx, as_map(&hand_pos), &[TargetRequirement::Creature], &mut derivs).is_err());

        // Library missing position / invalid ordinal 1 and 5
        for bad in [
            json!({ "op": "move", "card": "$target.0", "destination": "library" }),
            json!({ "op": "move", "card": "$target.0", "destination": "library", "position": 1 }),
            json!({ "op": "move", "card": "$target.0", "destination": "library", "position": 5 }),
            json!({ "op": "move", "card": "$target.0", "destination": "exile" }),
        ] {
            assert!(lower_move(&ctx, as_map(&bad), &[TargetRequirement::Creature], &mut derivs).is_err());
        }

        // Deferred variants fail closed
        let stack_return = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "hand",
            "stack_spell_owner_hand_return": 1,
        });
        assert!(lower_move(&ctx, as_map(&stack_return), &[TargetRequirement::Creature], &mut derivs).is_err());

        let attachment = json!({
            "op": "move",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
            },
            "destination": "hand",
        });
        assert!(lower_move(&ctx, as_map(&attachment), &[], &mut derivs).is_err());

        // Source move with non-empty targets fails closed when no sibling consumes $target.*
        let src_targeted = json!({
            "op": "move_source_to_owner_zone",
            "card": "$source.zone_object",
            "destination": "hand",
        });
        assert!(
            lower_move_source_to_owner_zone(
                &ctx,
                as_map(&src_targeted),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Cyclopean Titan shape: [tap($target.0), move($source.zone_object, hand)]
        let (ct_rec, ct_prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_FIXED_OWNER_ZONE_MOVE],
            vec![
                json!({ "op": "tap", "card": "$target.0" }),
                json!({ "op": "move", "card": "$source.zone_object", "destination": "hand" }),
            ],
        );
        let ct_base = LoweringContext::new(&ct_rec, &ct_prog, 6);
        let ct_ctx = ct_base
            .for_ability(&ct_prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        assert_eq!(
            lower_move(
                &ct_ctx,
                as_map(&ct_prog.abilities[0].effects[1]),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Hand,
                position: None,
            }
        );

        // Two-effect ability where sibling does NOT reference a target still fails closed
        let (ns_rec, ns_prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![CAP_FIXED_OWNER_ZONE_MOVE],
            vec![
                json!({ "op": "draw", "count": 1, "player": "$controller" }),
                json!({ "op": "move", "card": "$source.zone_object", "destination": "hand" }),
            ],
        );
        let ns_base = LoweringContext::new(&ns_rec, &ns_prog, 6);
        let ns_ctx = ns_base
            .for_ability(&ns_prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        assert!(
            lower_move(
                &ns_ctx,
                as_map(&ns_prog.abilities[0].effects[1]),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn discard_whole_and_random_hands_lower_and_reject_bad_shapes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // discard_whole_hands
        assert_eq!(
            lower_discard_whole_hands(
                &ctx,
                as_map(&json!({ "op": "discard_whole_hands", "actor": "$controller", "players": ["$controller"] })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::DiscardHands {
                players: RecipientRef::Controller,
                random_count: None,
            }
        );
        assert_eq!(
            lower_discard_hands(
                &ctx,
                as_map(&json!({ "op": "discard_hands", "actor": "$controller", "players": "all" })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: None,
            }
        );
        assert_eq!(
            lower_discard_whole_hands(
                &ctx,
                as_map(&json!({ "op": "discard_whole_hands", "actor": "$controller", "players": "opponents" })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::DiscardHands {
                players: RecipientRef::Opponents,
                random_count: None,
            }
        );
        assert_eq!(
            lower_discard_whole_hands(
                &ctx,
                as_map(&json!({ "op": "discard_whole_hands", "actor": "$controller", "players": ["$target.0"] })),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: None,
            }
        );

        // discard_random_cards / discard_hands with count
        for count in 1u64..=4 {
            assert_eq!(
                lower_discard_random_cards(
                    &ctx,
                    as_map(&json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$target.0"], "count": count })),
                    &[TargetRequirement::OpponentPlayer],
                    &mut derivs,
                )
                .unwrap(),
                Operation::DiscardHands {
                    players: RecipientRef::AnnouncedTarget { slot: 0 },
                    random_count: Some(count as u8),
                }
            );
        }
        assert_eq!(
            lower_discard_hands(
                &ctx,
                as_map(&json!({ "op": "discard_hands", "actor": "$controller", "players": "all", "count": 2 })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: Some(2),
            }
        );

        // Fail-closed negatives
        for bad in [
            json!({ "op": "discard_whole_hands", "actor": "$controller", "players": "$targets" }),
            json!({ "op": "discard_whole_hands", "actor": "$controller", "players": ["$context.target"] }),
            json!({ "op": "discard_whole_hands", "actor": "$target.0", "players": ["$controller"] }),
            json!({ "op": "discard_whole_hands", "actor": "$controller", "players": ["$controller"], "extra": 1 }),
        ] {
            assert!(lower_discard_whole_hands(&ctx, as_map(&bad), &[], &mut derivs).is_err());
        }
        for bad in [
            json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$controller"], "count": 0 }),
            json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$controller"], "count": 5 }),
            json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$controller"], "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 } }),
            json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$controller"], "count": 1, "balor_modal_trigger_version": 1 }),
            json!({ "op": "discard_random_cards", "actor": "$controller", "players": ["$context.defending_player"], "count": 1 }),
        ] {
            assert!(lower_discard_random_cards(&ctx, as_map(&bad), &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn search_named_library_or_graveyard_lowers_and_rejects_bad_shapes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // optional: true
        assert_eq!(
            lower_search_named_library_or_graveyard(
                &ctx,
                as_map(&json!({
                    "op": "search_named_library_or_graveyard",
                    "player": "$controller",
                    "search": { "schema_version": 1, "name": "Teferi, Timebender", "optional": true },
                })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SearchNamedLibraryOrGraveyard {
                name: "Teferi, Timebender".to_string(),
                optional: true,
            }
        );

        // optional: false
        assert_eq!(
            lower_search_named_library_or_graveyard(
                &ctx,
                as_map(&json!({
                    "op": "search_named_library_or_graveyard",
                    "player": "$controller",
                    "search": { "schema_version": 1, "name": "Monk of the Open Hand", "optional": false },
                })),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SearchNamedLibraryOrGraveyard {
                name: "Monk of the Open Hand".to_string(),
                optional: false,
            }
        );

        // Fail-closed negatives
        for bad in [
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "schema_version": 2, "name": "Starship Enterprise", "optional": false, "basic_land": true },
            }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$target.0",
                "search": { "schema_version": 1, "name": "Monk of the Open Hand", "optional": false },
            }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "schema_version": 1, "name": "", "optional": false },
            }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "schema_version": 1, "name": "  Trimmed  ", "optional": false },
            }),
            json!({
                "op": "search_named_library_or_graveyard",
                "player": "$controller",
                "search": { "schema_version": 1, "name": "$target.0", "optional": false },
            }),
        ] {
            assert!(
                lower_search_named_library_or_graveyard(&ctx, as_map(&bad), &[], &mut derivs)
                    .is_err()
            );
        }
    }
}
