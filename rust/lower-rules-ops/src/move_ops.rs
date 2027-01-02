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

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection, RecipientRef,
};
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::CardType;
use np_game_types::object::LibraryPosition;
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};

const CAP_FIXED_OWNER_ZONE_MOVE: &str = "zone.single_owner_move.fixed_destination";
const CAP_GRAVEYARD_LIBRARY_TARGET: &str = "zone.single_owner_move.graveyard_library_target";
const CAP_DRAW_SOURCE_OWNER_TOP: &str = "zone.library_top.source_after_private_draw";

const MAX_RANDOM_DISCARD_COUNT: u64 = 4;
const MAX_NAMED_SEARCH_LEN: usize = 200;

use np_lowering_input::context::require_allowed_keys_in_op as require_allowed_keys;

use np_lowering_input::context::require_exact_keys_for_op as require_exact_keys;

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
        TargetRequirement::Object { predicate } => predicate.zones.as_slice() == [Zone::Graveyard],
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
    ability: &np_lowering_input::input::AbilityIR,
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

fn parse_discard_players(
    value: &Value,
    targets: &[TargetRequirement],
    op: &str,
) -> LoweringResult<RecipientRef> {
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
/// Fails closed on mismatched stack or attachment bindings, unknown keys,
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
        "other_controller_spell_return",
        "opponent_spell_or_nonland_return",
        "copied_stack_spell_return",
        "entry_spell_or_permanent_return",
        "mixed_spell_or_nonland_owner_ordinal",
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
            if ctx.schema_version < 6 || !targets.is_empty()
                || !ctx.has_capability(CAP_FIXED_OWNER_ZONE_MOVE)
                || !ctx.has_capability("attachment.reference.current_or_lki")
                || !ctx.current_ability.is_some_and(|ab| ab.event == "activate"
                    && ab.active_zone == "battlefield" && ab.modes.is_empty()
                    && matches!(ab.effects.as_slice(), [node] if node.as_object() == Some(map)))
                || card != &serde_json::json!({
                    "kind":"source_attachment","relation":"enchanted_object",
                    "required_card_type":"creature","schema_version":1
                })
            {
                return Err(err("attachment move requires an untargeted V6 enchanted creature activation"));
            }
            let destination = parse_move_destination(map, "move")?;
            let position = parse_position_for_destination(map, destination, "move")?;
            match (destination, position) {
                (Zone::Hand, None) => require_exact_keys(map, &["op","card","destination"], "move")?,
                (Zone::Library, Some(LibraryPosition::FromTop(3))) =>
                    require_exact_keys(map, &["op","card","destination","position"], "move")?,
                _ => return Err(err("unrepresented attachment move destination")),
            }
            Ok(Operation::MoveEnchantedCreature { destination, position })
        }
        _ => Err(err(
            "`move` requires `card` to be `$target.0` or `$source.zone_object`",
        )),
    }
}

#[cfg(test)]
#[test]
fn mixed_owner_move_rejects_crossing_the_entry_and_spell_target_domains() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::instruction::MixedOwnerDestination;
    use serde_json::json;

    let record = CardRecord::default();
    let program = CardProgram::default();
    for (event, zone, capability, map, schema, wrong_schema, expected) in [
        ("permanent.enter.self", "battlefield", "zone.move.entry_spell_or_permanent_owner_hand",
            json!({"op":"move","card":"$target.0","destination":"hand","entry_spell_or_permanent_return":1}),
            json!({"categories":["spell","permanent"],"count":1,"zones":["stack","battlefield"]}),
            json!({"categories":["spell"],"count":1,"zones":["stack"]}),
            MixedOwnerDestination::Hand),
        ("resolve", "stack", "zone.move.spell_or_nonland_owner_library_ordinal",
            json!({"op":"move","card":"$target.0","destination":"library","position":2,"mixed_spell_or_nonland_owner_ordinal":1}),
            json!({"categories":["spell","permanent"],"count":1,"source_exclusion":true,
                "types_none":["land"],"zones":["stack","battlefield"]}),
            json!({"categories":["spell","permanent"],"count":1,"zones":["stack","battlefield"]}),
            MixedOwnerDestination::LibrarySecondFromTop),
    ] {
        let mut ability = AbilityIR {
            event: event.into(), active_zone: zone.into(),
            capability_dependencies: [CAP_FIXED_OWNER_ZONE_MOVE, "target.revalidate_resolution",
                "zone.change.destination_replacement", capability].map(str::to_owned).to_vec(),
            effects: vec![map.clone()], ..Default::default()
        };
        let lower = |ability: &AbilityIR, schema: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            let targets = vec![np_lower_targets::targets::lower_target_group(&ctx, schema).unwrap().requirement];
            lower_move(&ctx, ability.effects[0].as_object().unwrap(), &targets, &mut Vec::new())
        };
        assert_eq!(lower(&ability, &schema).unwrap(), Operation::MoveSpellOrPermanent { destination: expected });
        assert!(lower(&ability, &wrong_schema).is_err());
        ability.effects[0]["card"] = json!("$target.1");
        assert!(lower(&ability, &schema).is_err());
    }
}

#[cfg(test)]
#[test]
fn copied_spell_return_keeps_the_exact_original_stack_role() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let mut ability = AbilityIR {
        event: "resolve".into(), active_zone: "stack".into(),
        capability_dependencies: ["stack.copy.fixed_instant_or_sorcery",
            "target.revalidate_resolution","zone.change.destination_replacement",CAP_FIXED_OWNER_ZONE_MOVE]
            .into_iter().map(String::from).collect(),
        effects: vec![json!({"op":"copy_stack_item","stack":"$target.0"}),
            json!({"op":"move","card":"$target.0","destination":"hand","copied_stack_spell_return":1})],
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let target = TargetRequirement::StackSpell { exclude_self: true,
        predicate: Some(ObjectPredicate { zones: vec![Zone::Stack],
            types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default() }) };
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(1);
        ctx.current_ability = Some(ability);
        lower_move_target(&ctx, ability.effects[1].as_object().unwrap(), std::slice::from_ref(&target))
    };
    assert_eq!(lower(&ability).unwrap(), Operation::ReturnSpellToHand { or_creature: false });
    ability.effects[0]["stack"] = json!("$target.1");
    assert!(lower(&ability).is_err());
}

fn lower_mixed_owner_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::MixedOwnerDestination;
    use serde_json::json;

    let failure = || err("mixed owner move requires the exact spell-or-permanent declaration and destination");
    let source = ctx.current_ability.ok_or_else(failure)?;
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some() || !source.modes.is_empty()
        || !matches!(source.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || ![CAP_FIXED_OWNER_ZONE_MOVE, "target.revalidate_resolution", "zone.change.destination_replacement"]
            .into_iter().all(|capability| source.has_capability(capability))
    {
        return Err(failure());
    }
    let destination = if json!({
        "op":"move","card":"$target.0","destination":"hand","entry_spell_or_permanent_return":1
    }).as_object() == Some(map)
        && source.event == "permanent.enter.self" && source.active_zone == "battlefield"
        && matches!(targets, [target] if target.is_spell_or_battlefield_permanent())
        && source.has_capability("zone.move.entry_spell_or_permanent_owner_hand")
    {
        MixedOwnerDestination::Hand
    } else if json!({
        "op":"move","card":"$target.0","destination":"library","position":2,
        "mixed_spell_or_nonland_owner_ordinal":1
    }).as_object() == Some(map)
        && np_lowering_input::context::is_spell_source(ctx)
        && matches!(targets, [target] if target.is_spell_or_nonland_permanent())
        && source.has_capability("zone.move.spell_or_nonland_owner_library_ordinal")
    {
        MixedOwnerDestination::LibrarySecondFromTop
    } else {
        return Err(failure());
    };
    Ok(Operation::MoveSpellOrPermanent { destination })
}

fn lower_move_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if map.contains_key("entry_spell_or_permanent_return")
        || map.contains_key("mixed_spell_or_nonland_owner_ordinal")
    {
        return lower_mixed_owner_move(ctx, map, targets);
    }
    if map.contains_key("copied_stack_spell_return") {
        use serde_json::json;
        let exact = json!({"op":"move","card":"$target.0","destination":"hand","copied_stack_spell_return":1});
        if ctx.schema_version >= 6 && ctx.current_instruction_index == Some(1)
            && ctx.current_mode.is_none() && !ctx.has_instruction_children()
            && exact.as_object() == Some(map)
            && ["stack.copy.fixed_instant_or_sorcery","target.revalidate_resolution",
                "zone.change.destination_replacement",CAP_FIXED_OWNER_ZONE_MOVE]
                .into_iter().all(|cap| ctx.has_capability(cap))
            && ctx.current_ability.is_some_and(|ability|
                ability.event == "resolve" && ability.active_zone == "stack"
                    && ability.effects == [json!({"op":"copy_stack_item","stack":"$target.0"}), exact])
            && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(predicate) }]
                if predicate == &ObjectPredicate { zones: vec![Zone::Stack],
                    types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default() })
        {
            return Ok(Operation::ReturnSpellToHand { or_creature: false });
        }
        return Err(err("copy followed by return requires the same announced instant or sorcery spell"));
    }
    if map.contains_key("other_controller_spell_return") {
        let exact = serde_json::json!({
            "op":"move","card":"$target.0","destination":"hand","other_controller_spell_return":1
        });
        if ctx.schema_version < 6 || exact.as_object() != Some(map)
            || ctx.current_mode.is_none() || ctx.current_instruction_index != Some(0)
            || ctx.has_instruction_children()
            || !matches!(targets, [target] if target.is_opponent_stack_spell())
            || !ctx.current_ability.is_some_and(|ability|
                ability.event == "spell.cast" && ability.active_zone == "battlefield"
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"controller","op":"eq","value":"$source.controller"
                })))
            || ![CAP_FIXED_OWNER_ZONE_MOVE, "zone.move.other_controller_spell_owner_hand",
                "choice.modal.optional_single_cast_trigger", "zone.change.destination_replacement",
                "target.revalidate_resolution"].into_iter().all(|capability| ctx.has_capability(capability))
        {
            return Err(err("modal spell return requires the exact other-controller spell and owner hand"));
        }
        return Ok(Operation::ReturnSpellToHand { or_creature: false });
    }
    if map.contains_key("opponent_spell_or_nonland_return") {
        let exact = serde_json::json!({
            "op":"move","card":"$target.0","destination":"hand","opponent_spell_or_nonland_return":1
        });
        if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
            || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0)
            || !ctx.current_ability.is_some_and(|ability| ability.effects.as_slice() == std::slice::from_ref(&exact))
            || exact.as_object() != Some(map)
            || !matches!(targets, [target] if target.is_opponent_spell_or_nonland_permanent())
            || ![CAP_FIXED_OWNER_ZONE_MOVE, "zone.move.opponent_spell_or_nonland_owner_hand",
                "zone.change.destination_replacement", "target.revalidate_resolution"]
                .into_iter().all(|capability| ctx.has_capability(capability))
        {
            return Err(err("owner-hand return requires an opposing spell or nonland permanent"));
        }
        return Ok(Operation::ReturnOpponentSpellOrNonlandToHand);
    }
    if map.contains_key("stack_spell_owner_hand_return") {
        require_exact_keys(map, &["op", "card", "destination", "stack_spell_owner_hand_return"], "move")?;
        if ctx.schema_version < 6 || !ctx.current_ability.is_some_and(|ab|
            ab.event == "resolve" && ab.active_zone == "stack")
            || !ctx.has_capability("zone.move.stack_spell_owner_hand")
            || !ctx.has_capability(CAP_FIXED_OWNER_ZONE_MOVE)
            || !ctx.has_capability("zone.change.destination_replacement")
            || map["destination"] != "hand"
        {
            return Err(err("spell return requires a V6 resolving spell and owner hand"));
        }
        return match (map["stack_spell_owner_hand_return"].as_u64(), targets) {
            (Some(1), [TargetRequirement::StackSpell { predicate: None, .. }])
                => Ok(Operation::ReturnSpellToHand { or_creature: false }),
            (Some(2), [target]) if target.is_spell_or_battlefield_creature()
                => Ok(Operation::ReturnSpellToHand { or_creature: true }),
            _ => Err(err("spell return version does not match the exact target domain")),
        };
    }
    if map.contains_key("draw_source_owner_top_version") {
        return Err(err(
            "`move` cannot combine `draw_source_owner_top_version` with `$target.0`",
        ));
    }

    if map.get("destination").and_then(Value::as_str) == Some("graveyard") {
        require_exact_keys(map, &["op", "card", "destination"], "move")?;
        if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(0) || !np_lowering_input::context::is_spell_source(ctx)
            || targets != [TargetRequirement::face_up_exiled_card()]
            || !ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1)
            || !ctx.has_capability(CAP_FIXED_OWNER_ZONE_MOVE)
            || !ctx.has_capability("target.revalidate_resolution")
        {
            return Err(err("owner graveyard move requires one face-up exiled card"));
        }
        return Ok(Operation::PutExiledCardInOwnerGraveyard { target: 0 });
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
            if targets == [TargetRequirement::owned_exiled_flashback_card()] {
                require_exact_keys(map, &["op", "card", "destination"], "move")?;
                if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
                    || ctx.current_mode.is_some() || ctx.has_instruction_children()
                    || ctx.current_instruction_index != Some(0)
                    || map["card"] != "$target.0"
                    || !ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1)
                    || ![CAP_FIXED_OWNER_ZONE_MOVE, "zone.single_owner_move.exiled_flashback_to_hand",
                        "zone.change.destination_replacement", "target.revalidate_resolution"]
                        .into_iter().all(|capability| ctx.has_capability(capability))
                {
                    return Err(err("owner hand return requires one owned face-up exiled flashback card"));
                }
                return Ok(Operation::ReturnToHand { target: 0 });
            }
            if targets.len() != 1 || !is_battlefield_target(&targets[0]) {
                return Err(err("`move` to `hand` requires a single battlefield target"));
            }
            Ok(Operation::ReturnToHand { target: 0 })
        }
        Zone::Library => {
            let position = position
                .ok_or_else(|| err("`move` with destination `library` requires `position`"))?;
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
        return Err(err(
            "`move_to_owner_library` requires `card` to be `$target.0`",
        ));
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
        return Err(err("`move_source_to_owner_zone` must not declare targets"));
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
    ctx: &LoweringContext<'_>,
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
    if players_val == &serde_json::json!(["$context.target"])
        && ctx.schema_version >= 6 && targets.is_empty() && !ctx.has_instruction_children()
        && ctx.has_capability("zone.discard.whole_hand")
        && ctx.has_capability("trigger.event.normalized_damage")
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "damage.dealt.self" && ability.active_zone == "battlefield"
                && ability.effects.as_slice() == [Value::Object(map.clone())]
                && ability.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                    {"field":"target_kind","op":"eq","value":"player"},
                    {"field":"target","op":"ne","value":"$source.controller"},
                    {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
                ]}))
        })
    {
        return Ok(Operation::DiscardHands { players: RecipientRef::ContextPlayer, random_count: None });
    }
    let players = parse_discard_players(players_val, targets, "discard_whole_hands")?;

    Ok(Operation::DiscardHands {
        players,
        random_count: None,
    })
}

/// Lower `discard_random_cards` / `discard_random_hand` into `Operation::DiscardHands`
/// with a fixed count or an authenticated announced-X operand.
pub fn lower_discard_random_cards(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    verified_fixed_discard_x: crate::VerifiedFixedDiscardXFn<'_>,
) -> LoweringResult<Operation> {
    const REQUIRED: &[&str] = &["op", "actor", "players", "count"];
    require_exact_keys(map, REQUIRED, "discard_random_cards")?;

    if require_string_field(map, "actor", "discard_random_cards")? != "$controller" {
        return Err(err(
            "`discard_random_cards` requires `actor` to be `$controller`",
        ));
    }
    if ctx.schema_version >= 6 && ctx.instruction_child_depth == 0
        && ctx.has_capability("zone.discard.fixed_random")
        && map.get("op").and_then(Value::as_str) == Some("discard_random_cards")
        && let Some(ab) = ctx.current_ability
        && matches!(ab.effects.as_slice(), [node] if node.as_object() == Some(map))
    {
        let occurrence = match ab.event.as_str() {
            "step.begin" if ab.has_capability("trigger.event.scheduled_player_result")
                && map["players"] == serde_json::json!(["$context.player"])
                && ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                    {"field":"step","op":"eq","value":"upkeep"}
                ]})) => Some(RecipientRef::ContextPlayer),
            "creature.becomes_blocked" if ab.has_capability("trigger.event.normalized_public_action")
                && map["players"] == serde_json::json!(["$context.defending_player"])
                && ab.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"card","op":"eq","value":"$source.ref"
                })) => Some(RecipientRef::DeclaredAttack),
            _ => None,
        };
        if let Some(players) = occurrence
            && targets.is_empty() && ab.target_schema.is_none() && ab.active_zone == "battlefield"
            && ab.modes.is_empty() && map["count"].as_u64() == Some(1)
        {
            return Ok(Operation::DiscardHands { players, random_count: Some(1) });
        }
        if map["players"] == serde_json::json!(["$context.target"]) && targets.is_empty()
            && ab.event == "damage.dealt.self" && ab.active_zone == "battlefield"
            && ab.has_capability("trigger.event.normalized_damage")
            && map["count"].as_u64() == Some(1)
        {
            return Ok(Operation::DiscardHands {
                players: RecipientRef::ContextPlayer, random_count: Some(1),
            });
        }
        if map["players"] == serde_json::json!(["$target.0"])
            && matches!(targets, [TargetRequirement::Player])
            && ab.has_capability("quantity_expression.declared_effect_amount")
            && ((ab.event == "resolve" && ab.active_zone == "stack"
                && ctx.record.mana_cost.as_deref().is_some_and(|cost| cost.matches("{X}").count() == 1))
                || (ctx.current_instruction_index == Some(0) && ab.has_capability("target.revalidate_resolution")
                    && verified_fixed_discard_x(
                        ctx, 2, np_card_program::artifacts::ManaColor::Black,
                    )?))
            && map["count"] == serde_json::json!({
                "kind":"cast_x_effect_amount", "coefficient":1, "schema_version":1
            })
        {
            use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
            return Ok(Operation::DiscardRandomAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            });
        }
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
    verified_fixed_discard_x: crate::VerifiedFixedDiscardXFn<'_>,
) -> LoweringResult<Operation> {
    if map.contains_key("count") {
        lower_discard_random_cards(ctx, map, targets, derivatives, verified_fixed_discard_x)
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
        .ok_or_else(|| err("`search_named_library_or_graveyard` requires object field `search`"))?;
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

fn is_empty_json_array(value: Option<&Value>) -> bool {
    match value {
        None => true,
        Some(Value::Array(items)) => items.is_empty(),
        Some(_) => false,
    }
}

fn is_null_or_false(value: Option<&Value>) -> bool {
    matches!(value, None | Some(Value::Null) | Some(Value::Bool(false)))
}

fn is_null_only(value: Option<&Value>) -> bool {
    matches!(value, None | Some(Value::Null))
}

fn is_source_binding(value: &str) -> bool {
    value == "$source" || value == "$source.zone_object"
}

/// Lower `move_public_zone_set` for `Leadership Vacuum` (`schema_version: 20`,
/// `origin: "battlefield"`, `destination: "command"`, `query.commander: true`,
/// `relation_axis: "controller"`, `seat_relation: "target_player"`, `target_seat: "$target.0"`).
///
/// Uses the existing `Operation::MovePublicZoneSet` / `PublicZoneSelection::Filtered`
/// representation (`Zone::Command` and `ObjectPredicate::commander` are already validated in
/// `rules-runtime`). Fails closed on any extra key, non-empty predicate filter, non-player target,
/// or schema version mismatch.
pub fn lower_move_public_zone_set_command(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`move_public_zone_set` (command) requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "set", "source"], "move_public_zone_set")?;
    if !is_source_binding(require_string_field(map, "source", "move_public_zone_set")?) {
        return Err(err(
            "`move_public_zone_set` requires `source` to be `$source` or `$source.zone_object`",
        ));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move_public_zone_set` requires object field `set`"))?;
    const SET_KEYS: &[&str] = &[
        "schema_version",
        "origin",
        "destination",
        "exclude_source",
        "relation_axis",
        "seat_relation",
        "target_seat",
        "query",
    ];
    require_exact_keys(set, SET_KEYS, "move_public_zone_set.set")?;

    if set.get("schema_version").and_then(Value::as_u64) != Some(20) {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.schema_version == 20`",
        ));
    }
    if require_string_field(set, "origin", "move_public_zone_set.set")? != "battlefield" {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.origin == \"battlefield\"`",
        ));
    }
    if require_string_field(set, "destination", "move_public_zone_set.set")? != "command" {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.destination == \"command\"`",
        ));
    }
    if set.get("exclude_source").and_then(Value::as_bool) != Some(false) {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.exclude_source == false`",
        ));
    }
    if require_string_field(set, "relation_axis", "move_public_zone_set.set")? != "controller" {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.relation_axis == \"controller\"`",
        ));
    }
    if require_string_field(set, "seat_relation", "move_public_zone_set.set")? != "target_player" {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.seat_relation == \"target_player\"`",
        ));
    }
    if require_string_field(set, "target_seat", "move_public_zone_set.set")? != "$target.0" {
        return Err(err(
            "`move_public_zone_set` (command) requires `set.target_seat == \"$target.0\"`",
        ));
    }
    if targets.len() != 1 || !is_player_target(&targets[0]) {
        return Err(err(
            "`move_public_zone_set` (command) requires a single player target",
        ));
    }

    let query = set
        .get("query")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move_public_zone_set.set` requires object field `query`"))?;
    const ALLOWED_QUERY_KEYS: &[&str] = &[
        "colorless",
        "colors_all",
        "colors_any",
        "commander",
        "controller",
        "exclude_ref",
        "excluded_controllers",
        "excluded_subtypes",
        "excluded_types",
        "include_phased_out",
        "keywords_all",
        "keywords_none",
        "known_to_actor",
        "minimum_color_count",
        "owner",
        "state_predicate",
        "subtypes_all",
        "subtypes_any",
        "supertypes_all",
        "tapped",
        "token",
        "types_all",
        "types_any",
        "zones",
    ];
    require_allowed_keys(query, ALLOWED_QUERY_KEYS, "move_public_zone_set.set.query")?;

    if query.get("commander").and_then(Value::as_bool) != Some(true) {
        return Err(err(
            "`move_public_zone_set` (command) requires `query.commander == true`",
        ));
    }
    let zones_ok = match query.get("zones").and_then(Value::as_array) {
        Some(zs) if zs.len() == 1 => zs[0].as_str() == Some("battlefield"),
        _ => false,
    };
    if !zones_ok {
        return Err(err(
            "`move_public_zone_set` (command) requires `query.zones == [\"battlefield\"]`",
        ));
    }
    let arrays_empty = [
        "colors_all",
        "colors_any",
        "excluded_controllers",
        "excluded_subtypes",
        "excluded_types",
        "keywords_all",
        "keywords_none",
        "subtypes_all",
        "subtypes_any",
        "supertypes_all",
        "types_all",
        "types_any",
    ]
    .iter()
    .all(|k| is_empty_json_array(query.get(*k)));
    let nulls_ok = [
        "colorless",
        "controller",
        "exclude_ref",
        "known_to_actor",
        "minimum_color_count",
        "owner",
        "state_predicate",
        "tapped",
        "token",
    ]
    .iter()
    .all(|k| is_null_only(query.get(*k)));
    if !arrays_empty || !nulls_ok || !is_null_or_false(query.get("include_phased_out")) {
        return Err(err(
            "`move_public_zone_set` (command) has unsupported extra filters in `set.query`",
        ));
    }

    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::Filtered {
            origin: Zone::Battlefield,
            destination: Zone::Command,
            axis: PublicZoneRelationAxis::Controller,
            scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
            exclude_source: false,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                commander: Some(true),
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        },
    })
}

/// Lower `move_public_zone_set` with `same_name_target` (`Echoing Truth`,
/// `Echoing Return`, `Sever the Bloodline`) into `PublicZoneSelection::SameName`.
pub fn lower_move_public_zone_set_same_name(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "set", "source"], "move_public_zone_set")?;
    if !is_source_binding(require_string_field(map, "source", "move_public_zone_set")?) {
        return Err(err(
            "`move_public_zone_set` requires `source` to be `$source` or `$source.zone_object`",
        ));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move_public_zone_set` requires object field `set`"))?;
    const SET_KEYS: &[&str] = &[
        "schema_version",
        "origin",
        "destination",
        "exclude_source",
        "relation_axis",
        "seat_relation",
        "target_seat",
        "same_name_target",
        "query",
    ];
    require_exact_keys(set, SET_KEYS, "move_public_zone_set.set")?;
    if set.get("schema_version").and_then(Value::as_u64) != Some(6) {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires `set.schema_version == 6`",
        ));
    }
    if require_string_field(set, "same_name_target", "move_public_zone_set.set")? != "$target.0" {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires `same_name_target == \"$target.0\"`",
        ));
    }
    if set.get("exclude_source").and_then(Value::as_bool) != Some(false) {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires `exclude_source == false`",
        ));
    }
    if !set.get("target_seat").is_some_and(Value::is_null) {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires null `target_seat`",
        ));
    }
    if targets.len() != 1 {
        return Err(err(
            "`move_public_zone_set` (same_name_target) requires exactly one target",
        ));
    }
    let origin = match require_string_field(set, "origin", "move_public_zone_set.set")? {
        "battlefield" => Zone::Battlefield,
        "graveyard" => Zone::Graveyard,
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (same_name_target) rejects origin `{other}`"
            )));
        }
    };
    let destination = match require_string_field(set, "destination", "move_public_zone_set.set")? {
        "hand" => Zone::Hand,
        "exile" => Zone::Exile,
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (same_name_target) rejects destination `{other}`"
            )));
        }
    };
    let axis = match require_string_field(set, "relation_axis", "move_public_zone_set.set")? {
        "controller" => PublicZoneRelationAxis::Controller,
        "owner" => PublicZoneRelationAxis::Owner,
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (same_name_target) rejects relation_axis `{other}`"
            )));
        }
    };
    let scope = match require_string_field(set, "seat_relation", "move_public_zone_set.set")? {
        "any" => PublicZoneSeatScope::Any,
        "actor" => PublicZoneSeatScope::Actor,
        "opponents" => PublicZoneSeatScope::Opponents,
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (same_name_target) rejects seat_relation `{other}`"
            )));
        }
    };
    match origin {
        Zone::Battlefield if !is_battlefield_target(&targets[0]) => {
            return Err(err(
                "`move_public_zone_set` (same_name_target) battlefield origin requires a battlefield target",
            ));
        }
        Zone::Graveyard => {
            if axis != PublicZoneRelationAxis::Owner {
                return Err(err(
                    "`move_public_zone_set` (same_name_target) graveyard origin requires `relation_axis == \"owner\"`",
                ));
            }
            if !is_graveyard_target(&targets[0]) {
                return Err(err(
                    "`move_public_zone_set` (same_name_target) graveyard origin requires a graveyard target",
                ));
            }
        }
        _ => {}
    }
    let query = set
        .get("query")
        .ok_or_else(|| err("`move_public_zone_set.set` requires field `query`"))?;
    let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
        query,
        Some(&[origin]),
        None,
        Some(false),
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let op = Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::SameName {
            origin,
            destination,
            axis,
            scope,
            target: 0,
            predicate,
        },
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Entry controller mode for pending `PublicZoneSelection::Filtered` battlefield reanimation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PendingBattlefieldController {
    Actor,
    Owner,
}

/// Parsed lossless payload for pending `PublicZoneSelection::Filtered` moves carrying
/// `battlefield_controller` and `battlefield_tapped` (e.g., *Return of the Nightstalkers*,
/// *Zombie Apocalypse*).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PendingBattlefieldMoveSet {
    pub origin: Zone,
    pub destination: Zone,
    pub axis: PublicZoneRelationAxis,
    pub scope: PublicZoneSeatScope,
    pub exclude_source: bool,
    pub predicate: ObjectPredicate,
    pub battlefield_controller: PendingBattlefieldController,
    pub battlefield_tapped: bool,
}

/// Strict lossless parser for `move_public_zone_set` payloads carrying
/// `battlefield_controller` and `battlefield_tapped` (`origin: "graveyard"`,
/// `destination: "battlefield"`, `set.schema_version` in `1 | 2 | 12 | 15`).
///
/// Fails closed on extended set schema versions (3, 7, 14, 17, 78) that carry history or
/// spell-name clauses, missing/invalid `battlefield_controller` or `battlefield_tapped`,
/// non-graveyard origin, non-battlefield destination, `exclude_source: true`, non-owner
/// `relation_axis`, extra keys, or mismatched target requirements.
pub fn parse_pending_move_public_zone_set_battlefield(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<PendingBattlefieldMoveSet> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`move_public_zone_set` (battlefield reanimate) requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "set", "source"], "move_public_zone_set")?;
    if !is_source_binding(require_string_field(map, "source", "move_public_zone_set")?) {
        return Err(err(
            "`move_public_zone_set` requires `source` to be `$source` or `$source.zone_object`",
        ));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move_public_zone_set` requires object field `set`"))?;
    const SET_KEYS: &[&str] = &[
        "schema_version",
        "origin",
        "destination",
        "exclude_source",
        "relation_axis",
        "seat_relation",
        "target_seat",
        "battlefield_controller",
        "battlefield_tapped",
        "query",
    ];
    require_allowed_keys(set, SET_KEYS, "move_public_zone_set.set")?;

    let set_sv = match set.get("schema_version") {
        None => 1,
        Some(v) => v.as_u64().ok_or_else(|| {
            err("`move_public_zone_set.set` requires integer field `schema_version`")
        })?,
    };
    if !matches!(set_sv, 1 | 2 | 12 | 15) {
        return Err(err(format!(
            "`move_public_zone_set` (battlefield reanimate) rejects unsupported `set.schema_version == {set_sv}` (expected 1, 2, 12, or 15)"
        )));
    }
    if require_string_field(set, "origin", "move_public_zone_set.set")? != "graveyard" {
        return Err(err(
            "`move_public_zone_set` (battlefield reanimate) requires `set.origin == \"graveyard\"`",
        ));
    }
    if require_string_field(set, "destination", "move_public_zone_set.set")? != "battlefield" {
        return Err(err(
            "`move_public_zone_set` (battlefield reanimate) requires `set.destination == \"battlefield\"`",
        ));
    }
    let exclude_source = match set.get("exclude_source") {
        None => false,
        Some(v) => v.as_bool().ok_or_else(|| {
            err("`move_public_zone_set.set` requires boolean field `exclude_source`")
        })?,
    };
    if exclude_source {
        return Err(err(
            "`move_public_zone_set` (battlefield reanimate) requires `set.exclude_source == false`",
        ));
    }
    if require_string_field(set, "relation_axis", "move_public_zone_set.set")? != "owner" {
        return Err(err(
            "`move_public_zone_set` (battlefield reanimate) requires `set.relation_axis == \"owner\"`",
        ));
    }
    let scope = match require_string_field(set, "seat_relation", "move_public_zone_set.set")? {
        "actor" => {
            if !is_null_only(set.get("target_seat")) || !targets.is_empty() {
                return Err(err(
                    "`move_public_zone_set` (battlefield reanimate, `seat_relation: actor`) requires null `target_seat` and no targets",
                ));
            }
            PublicZoneSeatScope::Actor
        }
        "any" => {
            if !is_null_only(set.get("target_seat")) || !targets.is_empty() {
                return Err(err(
                    "`move_public_zone_set` (battlefield reanimate, `seat_relation: any`) requires null `target_seat` and no targets",
                ));
            }
            PublicZoneSeatScope::Any
        }
        "opponents" => {
            if !is_null_only(set.get("target_seat")) || !targets.is_empty() {
                return Err(err(
                    "`move_public_zone_set` (battlefield reanimate, `seat_relation: opponents`) requires null `target_seat` and no targets",
                ));
            }
            PublicZoneSeatScope::Opponents
        }
        "target_player" => {
            if require_string_field(set, "target_seat", "move_public_zone_set.set")? != "$target.0"
                || targets.len() != 1
                || !is_player_target(&targets[0])
            {
                return Err(err(
                    "`move_public_zone_set` (battlefield reanimate, `seat_relation: target_player`) requires `target_seat == \"$target.0\"` and a single player target",
                ));
            }
            PublicZoneSeatScope::TargetPlayer { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (battlefield reanimate) has invalid `set.seat_relation`: `{other}`"
            )));
        }
    };

    let battlefield_controller = match require_string_field(
        set,
        "battlefield_controller",
        "move_public_zone_set.set",
    )? {
        "actor" => PendingBattlefieldController::Actor,
        "owner" => PendingBattlefieldController::Owner,
        other => {
            return Err(err(format!(
                "`move_public_zone_set` (battlefield reanimate) has invalid `set.battlefield_controller`: `{other}`"
            )));
        }
    };
    let battlefield_tapped = set
        .get("battlefield_tapped")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            err("`move_public_zone_set.set` requires boolean field `battlefield_tapped`")
        })?;

    let query = set
        .get("query")
        .ok_or_else(|| err("`move_public_zone_set.set` requires object field `query`"))?;
    let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
        query,
        Some(&[Zone::Graveyard]),
        None,
        Some(false),
        ctx.schema_version,
        false,
        false,
        false,
    )?;

    Ok(PendingBattlefieldMoveSet {
        origin: Zone::Graveyard,
        destination: Zone::Battlefield,
        axis: PublicZoneRelationAxis::Owner,
        scope,
        exclude_source: false,
        predicate,
        battlefield_controller,
        battlefield_tapped,
    })
}

/// Lowers `move_public_zone_set` carrying `battlefield_controller` and `battlefield_tapped`
/// (*Return of the Nightstalkers*, *Zombie Apocalypse*, and solo graveyard-to-battlefield
/// reanimation sets) to `Operation::MovePublicZoneSet`.
pub fn lower_move_public_zone_set_battlefield_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let parsed = parse_pending_move_public_zone_set_battlefield(ctx, map, targets)?;
    let battlefield_controller = match parsed.battlefield_controller {
        PendingBattlefieldController::Actor => Some(RecipientRef::Controller),
        PendingBattlefieldController::Owner => None,
    };
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::Filtered {
            origin: parsed.origin,
            destination: parsed.destination,
            axis: parsed.axis,
            scope: parsed.scope,
            exclude_source: parsed.exclude_source,
            predicate: parsed.predicate,
            battlefield_controller,
            battlefield_tapped: parsed.battlefield_tapped,
        },
    })
}

/// Strict fail-closed validator for LKI `return_graveyard_card_to_owner_hand`
/// (`Spine of Ish Sah` and 27 other `permanent.graveyard.self` / `creature.dies*` cards).
///
/// Validates `schema_version == 2`, `card == "$context.card"`,
/// `expected_zone_change_counter == "$context.card_zone_change_counter"`, and no announced
/// targets, then fails closed because `Operation::ReturnToHand` only supports target slots.
pub fn lower_return_graveyard_context_card_to_owner_hand(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const REQUIRED: &[&str] = &[
        "op",
        "schema_version",
        "card",
        "expected_zone_change_counter",
    ];
    require_exact_keys(map, REQUIRED, "return_graveyard_card_to_owner_hand")?;
    if map.get("schema_version").and_then(Value::as_u64) != Some(2) {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` LKI requires `schema_version == 2`",
        ));
    }
    if require_string_field(map, "card", "return_graveyard_card_to_owner_hand")? != "$context.card" {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` LKI requires `card == \"$context.card\"`",
        ));
    }
    if require_string_field(
        map,
        "expected_zone_change_counter",
        "return_graveyard_card_to_owner_hand",
    )? != "$context.card_zone_change_counter"
    {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` LKI requires `expected_zone_change_counter == \"$context.card_zone_change_counter\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` LKI must not declare announced targets",
        ));
    }
    Err(err(
        "`return_graveyard_card_to_owner_hand` schema_version=2 (`$context.card` + `$context.card_zone_change_counter`) requires missing LKI variant on `Operation::ReturnToHand`",
    ))
}

#[cfg(test)]
mod tests {
    const NO_DISCARD_X: crate::VerifiedFixedDiscardXFn<'_> = &|_ctx, _n, _c| Ok(false);

    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::CardType;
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
    fn move_from_exile_requires_the_exact_face_up_target_and_owner_graveyard() {
        let effect = json!({"op":"move","card":"$target.0","destination":"graveyard"});
        let (record, program) = make_ctx_data(
            "resolve", "stack", vec![CAP_FIXED_OWNER_ZONE_MOVE, "target.revalidate_resolution"],
            vec![effect.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let lower = |target| lower_move(&ctx, as_map(&effect), &[target], &mut Vec::new());
        assert_eq!(lower(TargetRequirement::face_up_exiled_card()).unwrap(),
            Operation::PutExiledCardInOwnerGraveyard { target: 0 });
        assert!(lower(graveyard_target()).is_err());
        let mut wrong_position = effect;
        wrong_position["position"] = json!("top");
        assert!(lower_move(
            &ctx, as_map(&wrong_position), &[TargetRequirement::face_up_exiled_card()], &mut Vec::new(),
        ).is_err());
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
                lower_move(
                    &ctx,
                    as_map(&ord),
                    &[TargetRequirement::Creature],
                    &mut derivs
                )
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
            lower_move(
                &ctx,
                as_map(&hand),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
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
            lower_move(
                &ctx,
                as_map(&bottom),
                &[gy_object_target.clone()],
                &mut derivs
            )
            .unwrap(),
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
            lower_move(
                &gy_ctx,
                as_map(&gylib_top),
                &[gy_object_target],
                &mut derivs
            )
            .unwrap(),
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
        assert!(
            lower_move(
                &gy_ctx,
                as_map(&gylib_top),
                &[mixed_alt_target],
                &mut derivs
            )
            .is_err()
        );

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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
    fn enchanted_creature_move_accepts_hand_and_third_from_top_only() {
        let mut effect = json!({"op":"move","destination":"hand","card":{
            "kind":"source_attachment","relation":"enchanted_object",
            "required_card_type":"creature","schema_version":1
        }});
        let check = |effect: &Value, version| {
            let (record, program) = make_ctx_data("activate","battlefield",
                vec![CAP_FIXED_OWNER_ZONE_MOVE, "attachment.reference.current_or_lki"], vec![effect.clone()]);
            let ctx = LoweringContext::new(&record,&program,version).for_ability(&program.abilities[0]).unwrap();
            lower_move(&ctx, as_map(effect), &[], &mut Vec::new())
        };
        assert!(matches!(check(&effect,6), Ok(Operation::MoveEnchantedCreature {
            destination:Zone::Hand, position:None
        })));
        assert!(check(&effect,5).is_err());
        effect["position"] = json!(3);
        assert!(check(&effect,6).is_err());
        effect["destination"] = json!("library");
        assert!(matches!(check(&effect,6), Ok(Operation::MoveEnchantedCreature {
            destination:Zone::Library, position:Some(LibraryPosition::FromTop(3))
        })));
        effect["position"] = json!(2);
        assert!(check(&effect,6).is_err());
        effect["position"] = json!(3);
        effect["card"]["relation"] = json!("equipped_object");
        assert!(check(&effect,6).is_err());
    }

    #[test]
    fn modal_cast_trigger_spell_return_requires_the_opposing_spell_role() {
        let (record, mut program) = make_ctx_data("spell.cast", "battlefield", vec![], vec![]);
        let exact = json!({"op":"move","card":"$target.0","destination":"hand","other_controller_spell_return":1});
        let ability = &mut program.abilities[0];
        ability.event = "spell.cast".into();
        ability.active_zone = "battlefield".into();
        ability.destination = None;
        ability.event_condition = Some(json!({"field":"controller","op":"eq","value":"$source.controller"}));
        ability.capability_dependencies = [CAP_FIXED_OWNER_ZONE_MOVE, "zone.move.other_controller_spell_owner_hand",
            "choice.modal.optional_single_cast_trigger", "zone.change.destination_replacement",
            "target.revalidate_resolution"].map(str::to_owned).to_vec();
        let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(0);
        ctx.current_ability = Some(&program.abilities[0]);
        ctx.current_mode = Some(0);
        let map=exact.as_object().unwrap();
        assert!(matches!(lower_move(&ctx,map,&[TargetRequirement::opponent_stack_spell()],&mut vec![]).unwrap(),
            Operation::ReturnSpellToHand { or_creature:false }));
        assert!(lower_move(&ctx,map,&[TargetRequirement::StackSpell { exclude_self:true,predicate:None }],&mut vec![]).is_err());
        ctx.current_mode = None;
        assert!(lower_move(&ctx,map,&[TargetRequirement::opponent_stack_spell()],&mut vec![]).is_err());
    }

    #[test]
    fn spell_return_versions_match_only_their_exact_domains() {
        let (record, program) = make_ctx_data("resolve", "stack",
            vec!["zone.move.stack_spell_owner_hand", CAP_FIXED_OWNER_ZONE_MOVE,
                "zone.change.destination_replacement"], vec![]);
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let spell = TargetRequirement::StackSpell { exclude_self: false, predicate: None };
        let mixed = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield], exclude_source: true,
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                ObjectPredicate { zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    ..Default::default() },
            ], ..Default::default()
        }};
        for (version, target, expected) in [(1, &spell, Some(false)), (2, &mixed, Some(true)),
            (1, &mixed, None), (2, &spell, None), (3, &spell, None)] {
            let effect = json!({"op":"move","card":"$target.0","destination":"hand",
                "stack_spell_owner_hand_return":version});
            let actual = lower_move(&ctx, as_map(&effect), std::slice::from_ref(target), &mut Vec::new());
            assert_eq!(actual.ok(), expected.map(|or_creature| Operation::ReturnSpellToHand { or_creature }));
        }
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Unknown key
        let bad_key = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
            "extra": true,
        });
        assert!(
            lower_move(
                &ctx,
                as_map(&bad_key),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Hand with position
        let hand_pos = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "hand",
            "position": "top",
        });
        assert!(
            lower_move(
                &ctx,
                as_map(&hand_pos),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Library missing position / invalid ordinal 1 and 5
        for bad in [
            json!({ "op": "move", "card": "$target.0", "destination": "library" }),
            json!({ "op": "move", "card": "$target.0", "destination": "library", "position": 1 }),
            json!({ "op": "move", "card": "$target.0", "destination": "library", "position": 5 }),
            json!({ "op": "move", "card": "$target.0", "destination": "exile" }),
        ] {
            assert!(
                lower_move(
                    &ctx,
                    as_map(&bad),
                    &[TargetRequirement::Creature],
                    &mut derivs
                )
                .is_err()
            );
        }

        // Missing capabilities and mismatched target domains fail closed.
        let stack_return = json!({
            "op": "move",
            "card": "$target.0",
            "destination": "hand",
            "stack_spell_owner_hand_return": 1,
        });
        assert!(
            lower_move(
                &ctx,
                as_map(&stack_return),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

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
    fn occurrence_discard_keeps_upkeep_and_defender_roles_distinct() {
        for (event, player, condition, recipient) in [
            ("step.begin","$context.player",json!({"all":[{"field":"step","op":"eq","value":"upkeep"}]}),
                RecipientRef::ContextPlayer),
            ("creature.becomes_blocked","$context.defending_player",json!({"field":"card","op":"eq","value":"$source.ref"}),
                RecipientRef::DeclaredAttack),
        ] {
            let effect = json!({"op":"discard_random_cards","actor":"$controller","players":[player],"count":1});
            let (record, mut program) = make_ctx_data(event,"battlefield",vec![
                "zone.discard.fixed_random","trigger.event.scheduled_player_result","trigger.event.normalized_public_action",
            ],vec![effect.clone()]);
            program.abilities[0].event_condition = Some(condition);
            let lower = |program: &CardProgram| {
                let ctx = LoweringContext::new(&record,program,6)
                    .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
                lower_discard_random_cards(&ctx,as_map(&effect),&[],&mut vec![], NO_DISCARD_X)
            };
            assert_eq!(lower(&program).unwrap(),Operation::DiscardHands { players:recipient, random_count:Some(1) });
            program.abilities[0].event_condition = Some(json!({"all":[]}));
            assert!(lower(&program).is_err());
        }
    }

    #[test]
    fn whole_hand_discard_requires_original_opposing_damage_recipient() {
        let raw = json!({"op":"discard_whole_hands","actor":"$controller","players":["$context.target"]});
        let (record, mut program) = make_ctx_data("damage.dealt.self","battlefield",vec![
            "zone.discard.whole_hand","trigger.event.normalized_damage",
        ],vec![raw.clone()]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"target","op":"ne","value":"$source.controller"},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]}));
        let lower = |program:&CardProgram| {
            let ctx = LoweringContext::new(&record,program,6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_discard_whole_hands(&ctx,as_map(&raw),&[],&mut vec![])
        };
        assert_eq!(lower(&program).unwrap(),Operation::DiscardHands {
            players:RecipientRef::ContextPlayer, random_count:None,
        });
        program.abilities[0].event_condition.as_mut().unwrap()["all"][1]["value"] = json!("$opponent");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn random_discard_requires_exact_damage_context_or_announced_x() {
        let triggered = json!({"op":"discard_random_cards","players":["$context.target"],
            "actor":"$controller","count":1});
        let (record, program) = make_ctx_data("damage.dealt.self", "battlefield",
            vec!["zone.discard.fixed_random","trigger.event.normalized_damage"], vec![triggered.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        assert!(matches!(lower_discard_random_cards(&ctx, as_map(&triggered), &[], &mut vec![], NO_DISCARD_X),
            Ok(Operation::DiscardHands { players: RecipientRef::ContextPlayer, random_count: Some(1) })));
        assert!(lower_discard_random_cards(&ctx, as_map(&triggered), &[TargetRequirement::Player], &mut vec![], NO_DISCARD_X).is_err());
        let x = json!({"op":"discard_random_cards","players":["$target.0"],"actor":"$controller",
            "count":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}});
        let (mut record, program) = make_ctx_data("resolve", "stack",
            vec!["zone.discard.fixed_random","quantity_expression.declared_effect_amount"], vec![x.clone()]);
        let lower = |record: &CardRecord, version| {
            let ctx = LoweringContext::new(record, &program, version).for_ability(&program.abilities[0]).unwrap();
            lower_discard_random_cards(&ctx, as_map(&x), &[TargetRequirement::Player], &mut vec![], NO_DISCARD_X)
        };
        assert!(lower(&record, 6).is_err());
        record.mana_cost = Some("{X}{B}".into());
        assert!(matches!(lower(&record, 6), Ok(Operation::DiscardRandomAmount { .. })));
        assert!(lower(&record, 5).is_err());
    }

    #[test]
    fn discard_whole_and_random_hands_lower_and_reject_bad_shapes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
                &mut derivs, NO_DISCARD_X)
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
                    &mut derivs, NO_DISCARD_X)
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
                &mut derivs, NO_DISCARD_X)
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
            assert!(lower_discard_random_cards(&ctx, as_map(&bad), &[], &mut derivs, NO_DISCARD_X).is_err());
        }
    }

    #[test]
    fn search_named_library_or_graveyard_lowers_and_rejects_bad_shapes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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

    #[test]
    fn move_public_zone_set_command_lowers_leadership_vacuum_and_rejects_bad_shapes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let lv = json!({
            "op": "move_public_zone_set",
            "set": {
                "destination": "command",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "commander": true,
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_controllers": [],
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "keywords_none": [],
                    "known_to_actor": null,
                    "minimum_color_count": null,
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "relation_axis": "controller",
                "schema_version": 20,
                "seat_relation": "target_player",
                "target_seat": "$target.0"
            },
            "source": "$source"
        });
        assert_eq!(
            lower_move_public_zone_set_command(
                &ctx,
                as_map(&lv),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Battlefield,
                    destination: Zone::Command,
                    axis: PublicZoneRelationAxis::Controller,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: false,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        commander: Some(true),
                        ..ObjectPredicate::default()
                    },
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            }
        );

        // Non-player target rejected
        assert!(
            lower_move_public_zone_set_command(
                &ctx,
                as_map(&lv),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // commander: false rejected
        let mut bad = lv.clone();
        bad["set"]["query"]["commander"] = json!(false);
        assert!(
            lower_move_public_zone_set_command(
                &ctx,
                as_map(&bad),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Extra query filter rejected
        let mut extra_filter = lv.clone();
        extra_filter["set"]["query"]["types_all"] = json!(["creature"]);
        assert!(
            lower_move_public_zone_set_command(
                &ctx,
                as_map(&extra_filter),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
    }

    #[test]
    fn move_public_zone_set_same_name_and_context_lki_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Echoing Truth shape fails closed citing missing same_name_target
        let echoing_truth = json!({
            "op": "move_public_zone_set",
            "set": {
                "destination": "hand",
                "exclude_source": false,
                "origin": "battlefield",
                "query": { "zones": ["battlefield"] },
                "relation_axis": "controller",
                "same_name_target": "$target.0",
                "schema_version": 6,
                "seat_relation": "any",
                "target_seat": null
            },
            "source": "$source"
        });
        let et_op = lower_move_public_zone_set_same_name(
            &ctx,
            as_map(&echoing_truth),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            et_op,
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::SameName {
                    origin: Zone::Battlefield,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Controller,
                    scope: PublicZoneSeatScope::Any,
                    target: 0,
                    ..
                },
            }
        ));
        let echoing_return = json!({
            "op": "move_public_zone_set",
            "set": {
                "destination": "hand",
                "exclude_source": false,
                "origin": "graveyard",
                "query": { "zones": ["graveyard"], "token": false },
                "relation_axis": "owner",
                "same_name_target": "$target.0",
                "schema_version": 6,
                "seat_relation": "actor",
                "target_seat": null
            },
            "source": "$source"
        });
        assert!(matches!(
            lower_move_public_zone_set_same_name(
                &ctx,
                as_map(&echoing_return),
                &[graveyard_target()],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::SameName {
                    origin: Zone::Graveyard,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    target: 0,
                    ..
                },
            }
        ));
        // Wrong target zone fails closed.
        assert!(
            lower_move_public_zone_set_same_name(
                &ctx,
                as_map(&echoing_return),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Spine of Ish Sah LKI shape fails closed citing missing LKI variant
        let spine = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2
        });
        let sp_err =
            lower_return_graveyard_context_card_to_owner_hand(&ctx, as_map(&spine), &[], &mut derivs)
                .unwrap_err();
        assert!(format!("{sp_err:?}").contains("LKI"));

        // LKI validator rejects non-empty targets, wrong schema_version, and wrong bindings
        assert!(
            lower_return_graveyard_context_card_to_owner_hand(
                &ctx,
                as_map(&spine),
                &[graveyard_target()],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_sv = spine.clone();
        bad_sv["schema_version"] = json!(3);
        assert!(
            lower_return_graveyard_context_card_to_owner_hand(
                &ctx,
                as_map(&bad_sv),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_card = spine.clone();
        bad_card["card"] = json!("$target.0");
        assert!(
            lower_return_graveyard_context_card_to_owner_hand(
                &ctx,
                as_map(&bad_card),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn move_public_zone_set_battlefield_reanimate_parses_losslessly_and_fails_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Return of the Nightstalkers: actor graveyard -> battlefield untapped, actor controller
        let nightstalkers = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "battlefield",
                "exclude_source": false,
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "battlefield_controller": "actor",
                "battlefield_tapped": false,
                "query": {
                    "zones": ["graveyard"],
                    "subtypes_all": ["nightstalker"]
                }
            }
        });
        let parsed_ns =
            parse_pending_move_public_zone_set_battlefield(&ctx, as_map(&nightstalkers), &[])
                .unwrap();
        assert_eq!(parsed_ns.origin, Zone::Graveyard);
        assert_eq!(parsed_ns.destination, Zone::Battlefield);
        assert_eq!(parsed_ns.axis, PublicZoneRelationAxis::Owner);
        assert_eq!(parsed_ns.scope, PublicZoneSeatScope::Actor);
        assert!(!parsed_ns.exclude_source);
        assert_eq!(
            parsed_ns.battlefield_controller,
            PendingBattlefieldController::Actor
        );
        assert!(!parsed_ns.battlefield_tapped);
        assert_eq!(parsed_ns.predicate.zones, vec![Zone::Graveyard]);
        assert_eq!(parsed_ns.predicate.subtypes_all, vec!["nightstalker"]);

        let ns_op = lower_move_public_zone_set_battlefield_reanimate(
            &ctx,
            as_map(&nightstalkers),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            ns_op,
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Battlefield,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    predicate: parsed_ns.predicate.clone(),
                    battlefield_controller: Some(RecipientRef::Controller),
                    battlefield_tapped: false,
                },
            }
        );

        // Zombie Apocalypse: actor graveyard -> battlefield tapped, actor controller
        let zombie_apoc = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "battlefield",
                "exclude_source": false,
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "battlefield_controller": "actor",
                "battlefield_tapped": true,
                "query": {
                    "zones": ["graveyard"],
                    "types_all": ["creature"],
                    "subtypes_all": ["zombie"]
                }
            }
        });
        let parsed_za =
            parse_pending_move_public_zone_set_battlefield(&ctx, as_map(&zombie_apoc), &[])
                .unwrap();
        assert_eq!(
            parsed_za.battlefield_controller,
            PendingBattlefieldController::Actor
        );
        assert!(parsed_za.battlefield_tapped);
        assert_eq!(parsed_za.predicate.types_all, vec![CardType::Creature]);
        assert_eq!(parsed_za.predicate.subtypes_all, vec!["zombie"]);

        // target_player + battlefield_controller: owner
        let target_owner = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "battlefield",
                "exclude_source": false,
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "query": { "zones": ["graveyard"] }
            }
        });
        let parsed_to = parse_pending_move_public_zone_set_battlefield(
            &ctx,
            as_map(&target_owner),
            &[TargetRequirement::Player],
        )
        .unwrap();
        assert_eq!(parsed_to.scope, PublicZoneSeatScope::TargetPlayer { slot: 0 });
        assert_eq!(
            parsed_to.battlefield_controller,
            PendingBattlefieldController::Owner
        );

        // Negatives: extended sv=3, wrong origin, invalid controller, missing tapped, non-player target
        for bad in [
            json!({
                "op": "move_public_zone_set",
                "source": "$source",
                "set": {
                    "schema_version": 3,
                    "origin": "graveyard",
                    "destination": "battlefield",
                    "exclude_source": false,
                    "relation_axis": "owner",
                    "seat_relation": "actor",
                    "target_seat": null,
                    "battlefield_controller": "owner",
                    "battlefield_tapped": false,
                    "query": {}
                }
            }),
            json!({
                "op": "move_public_zone_set",
                "source": "$source",
                "set": {
                    "schema_version": 2,
                    "origin": "battlefield",
                    "destination": "battlefield",
                    "exclude_source": false,
                    "relation_axis": "owner",
                    "seat_relation": "actor",
                    "target_seat": null,
                    "battlefield_controller": "actor",
                    "battlefield_tapped": false,
                    "query": {}
                }
            }),
            json!({
                "op": "move_public_zone_set",
                "source": "$source",
                "set": {
                    "schema_version": 2,
                    "origin": "graveyard",
                    "destination": "battlefield",
                    "exclude_source": false,
                    "relation_axis": "owner",
                    "seat_relation": "actor",
                    "target_seat": null,
                    "battlefield_controller": "opponent",
                    "battlefield_tapped": false,
                    "query": {}
                }
            }),
            json!({
                "op": "move_public_zone_set",
                "source": "$source",
                "set": {
                    "schema_version": 2,
                    "origin": "graveyard",
                    "destination": "battlefield",
                    "exclude_source": false,
                    "relation_axis": "owner",
                    "seat_relation": "actor",
                    "target_seat": null,
                    "battlefield_controller": "actor",
                    "battlefield_tapped": null,
                    "query": {}
                }
            }),
        ] {
            assert!(
                parse_pending_move_public_zone_set_battlefield(&ctx, as_map(&bad), &[]).is_err()
            );
        }
        assert!(
            parse_pending_move_public_zone_set_battlefield(
                &ctx,
                as_map(&target_owner),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }
}
