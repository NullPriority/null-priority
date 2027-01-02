//! Library manipulation (scry, surveil, mill, explore, search, impulse, reveal) and hand/discard ops.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod arrival_hand;
pub mod connive;
pub mod death_combat_draw;
pub mod discard;
pub mod discard_draw_hand;
pub mod discard_draw_up_to;
pub mod discard_lib_impulsive;
pub mod explore;
pub mod inspection;
pub mod inspection_draw_hand;
pub mod inspection_hand_inspection;
pub mod kinship;
pub mod optional_whole_hand;
pub use optional_whole_hand::lower as lower_optional_whole_hand_redraw;
pub mod parley;
pub mod persistent_hand_size;
pub mod selection;
pub mod selection_hand_inspection;
pub mod selection_lib_impulsive;

use serde_json::{Map, Value};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::{
    ControllerRelation,
    MAX_ANY_OF_BRANCHES,
    ObjectPredicate,
};
use np_card_program::artifacts::recipient::OptionalControlled;
use np_card_program::artifacts::{
    AlternativeDiscardSpec,
    ApnapAction,
    ApnapSelection,
    ApnapZone,
    BasicLandDestination,
    CardType,
    HandSelection,
    ImpulseDuration,
    LandPlacement,
    LandSearch,
    LandSelector,
    LibraryCardFilter,
    LibraryInstruction,
    LibraryRestDestination,
    LibrarySelection,
    MillPlayer,
    TokenDefinition,
};
use np_game_types::object::Zone;
use np_lowering_input::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    as_u16,
    err,
    exact_keys,
    is_spell_source,
    req_field,
    str_field,
};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_targets::targets::is_creature_target_list;

use np_lower_inst_helpers::helpers::*;

use crate::{
    ChooseApnapCallbacks, LowerOpFallbackFn, LowerTriggerFn,
    MillSearchCallbacks, ParseCountOrDynamicGapFn, RequireLibraryEventZoneFn,
    SearchSearchCallbacks, TokenCallbacks, TopOrderHelperCallbacks,
};

fn fail_missing_variant(
    opcode: impl std::fmt::Display,
    variant: &str,
) -> LoweringResult<Operation> {
    Err(err(format!(
        "`{opcode}` requires missing native artifact variant `{variant}`"
    )))
}

pub fn lower_discard_whole_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_whole_hand_then_fixed_draw: fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    lower_move_ops_discard_whole_hands: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    if str_field(map, "players") == Some("$targets") {
        return lower_whole_hand_then_fixed_draw(ctx, map, targets);
    }
    match lower_move_ops_discard_whole_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => discard::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

pub fn lower_discard_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_move_ops_discard_hands: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    match lower_move_ops_discard_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => discard::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

const LIBRARY_ACTION_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("saga.chapter.1", "battlefield"),
    ("saga.chapter.2", "battlefield"),
    ("saga.chapter.3", "battlefield"),
    ("saga.chapter.4", "battlefield"),
    ("saga.chapter.5", "battlefield"),
    ("saga.chapter.6", "battlefield"),
];

const LIBRARY_SPLIT_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
];

pub fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    top_order_scry: LowerOpFallbackFn,
    lower_trigger: LowerTriggerFn,
) -> LoweringResult<Operation> {
    if map.get("count").is_some_and(Value::is_object) {
        return lower_scry_amount(ctx, map, targets);
    }
    match lower_scry_base(ctx, map, targets, derivatives, lower_trigger) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            top_order_scry(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn is_linked_exert_result(ctx: &LoweringContext<'_>, lower_trigger: LowerTriggerFn) -> LoweringResult<bool> {
    let Some(ab) = ctx.current_ability.filter(|ab| ab.event == "permanent.exerted") else {
        return Ok(false);
    };
    Ok(matches!(lower_trigger(ctx, ab)?,
        Some(np_card_program::artifacts::AbilityKind::Triggered {
            event: np_card_program::artifacts::TriggerEvent::Subscription(
                np_card_program::event_spec::Subscription {
                    timing: np_card_program::event_spec::Timing::SelfExerted { .. }, ..
                }
            )
        })))
}

fn lower_scry_amount(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::AmountExpr;

    require_exact_keys(map, &["op", "player", "count"])?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || str_field(map, "op") != Some("scry")
        || str_field(map, "player") != Some("$controller")
        || !ctx.has_capability("library.scry.fixed_controller")
        || !ctx.has_capability("quantity_expression.declared_effect_amount")
        || np_lower_queries::quantities::amount_binding_id(&map["count"])?.is_none()
    {
        return Err(err("dynamic scry requires an untargeted controller look and declared amount"));
    }

    let amount = np_lower_queries::quantities::lower_amount(&map["count"], ctx.schema_version)?;
    match &amount {
        AmountExpr::PublicQuery { .. }
            if ctx.has_capability("quantity_expression.public_query_effect_amount") =>
        {
            require_event_zone_or_v6_damage(ctx, &[
                ("resolve", "stack"),
                ("step.begin", "battlefield"),
                ("creature.attacks", "battlefield"),
            ])?;
        }
        AmountExpr::SourceStat { .. }
            if ctx.has_capability("quantity_expression.scalar_effect_amount")
                && is_event_zone(ctx, "permanent.enter.self", "battlefield") => {}
        _ => return Err(err("dynamic scry has no declared public quantity for this ability")),
    }
    let instruction = LibraryInstruction::ScryAmount { amount };
    instruction.clone().validate().map_err(|error| err(error.to_string()))?;
    Ok(Operation::Library { instruction })
}

fn lower_scry_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: LowerTriggerFn,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    if is_linked_exert_result(ctx, lower_trigger)? {
        if !_targets.is_empty() || !ctx.has_capability("library.scry.fixed_controller") {
            return Err(err("exert scry requires the controller's fixed untargeted result"));
        }
    } else {
        require_event_zone_or_v6_damage(ctx, &[("resolve", "stack"), ("activate", "battlefield")])?;
    }
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count =
        as_positive_u16(&map["count"]).ok_or_else(|| err("scry count must be a positive u16"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

pub fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    top_order_surveil: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    if let Some(count) = map.get("count").and_then(Value::as_object) {
        require_exact_keys(map, &["op", "player", "count"])?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map, "op") != Some("surveil") || str_field(map, "player") != Some("$controller")
            || !ctx.has_capability("library.surveil.fixed_controller")
            || !ctx.has_capability("quantity_expression.public_query_effect_amount")
            || str_field(count, "kind") != Some("public_query_effect_amount")
            || count.get("coefficient").and_then(as_u16) != Some(1)
        {
            return Err(err("dynamic surveil requires a single controller query"));
        }
        let instruction = match count.get("schema_version").and_then(as_u16) {
            Some(1) if is_event_zone(ctx, "step.begin", "battlefield") => {
                let ability = require_ability(ctx)?;
                let condition = serde_json::json!({"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"end_step"}
                ]});
                if ability.event_condition.as_ref() != Some(&condition)
                    || !ctx.has_capability("trigger.effect.fixed_event")
                    || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                {
                    return Err(err("surveil subtype count needs the controller's exact end step"));
                }
                let amount = np_lower_queries::quantities::lower_amount(&map["count"], ctx.schema_version)?;
                let instruction = LibraryInstruction::SurveilAmount { amount };
                instruction.clone().validate().map_err(|error| err(error.to_string()))?;
                instruction
            }
            Some(1) if is_spell_source(ctx) => {
                require_exact_keys(count, &["schema_version", "kind", "coefficient", "quantity"])?;
                let q = count["quantity"].as_object().ok_or_else(|| err("missing surveil quantity"))?;
                require_exact_keys(q, &["schema_version", "scope", "query", "counter_name", "exclude_attached_object", "exclude_source"])?;
                if as_u16(&q["schema_version"]) != Some(1) || str_field(q, "scope") != Some("controller_zone")
                    || !q["counter_name"].is_null() || q["exclude_attached_object"].as_bool() != Some(false)
                    || q["exclude_source"].as_bool() != Some(false)
                    || lower_object_predicate_ext(
                        &q["query"], Some(&[Zone::Battlefield]), None, None, ctx.schema_version, false, false, false,
                    )? != (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact], ..Default::default()
                    })
                {
                    return Err(err("surveil count must query only controlled artifacts"));
                }
                LibraryInstruction::SurveilControlledArtifacts
            }
            Some(2) if is_event_zone(ctx, "creature.attacks", "battlefield") => {
                require_exact_keys(count, &["schema_version", "kind", "coefficient", "quantity", "binding_id"])?;
                if !ctx.has_capability("quantity_expression.opponents_being_attacked")
                    || !ctx.has_capability("quantity_expression.declared_effect_amount")
                    || np_lower_queries::quantities::amount_binding_id(&map["count"])?.is_none()
                    || count["quantity"] != serde_json::json!({"kind":"opponents_being_attacked","schema_version":1})
                {
                    return Err(err("surveil requires the current distinct attacked opponents"));
                }
                LibraryInstruction::SurveilAttackedOpponents
            }
            _ => return Err(err("unsupported surveil query frame")),
        };
        return Ok(Operation::Library { instruction });
    }
    match lower_surveil_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            top_order_surveil(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_surveil_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    let exile_time_surveil = ctx.schema_version >= 6 && targets.is_empty()
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            np_lower_triggers_core::entry_and_zone::counters::exile_owner_time_surveil(ability)
                && ability.effects[0].as_object() == Some(map)
        });
    if !(exile_time_surveil || np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
        || (targets.is_empty()
            && np_lower_triggers_core::targeting::controller_crime_effect(ctx, "battlefield", false)
            && serde_json::json!({"op":"surveil","count":2,"player":"$controller"}).as_object() == Some(map)))
    {
        require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    }
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err(
            "surveil lacks library.surveil.fixed_controller capability",
        ));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("surveil count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && str_field(map, "player") == Some("$controller")
        && map["optional"].as_bool() == Some(true)
        && targets.is_empty()
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count },
                }],
            },
        });
    }
    Err(err(
        "surveil shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

pub fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    mill_search: &MillSearchCallbacks,
) -> LoweringResult<Operation> {
    if map.get("player") == Some(&serde_json::json!({
        "kind":"occurrence_controller_information","schema_version":1
    })) && ctx.current_ability.is_some_and(|ability| matches!(ability.event.as_str(), "permanent.tap" | "permanent.untap"))
    {
        return (mill_search.lower_tap_subject_mill)(ctx, map, targets);
    }
    if is_event_zone(ctx, "creature.becomes_blocked", "battlefield")
        && str_field(map, "player") == Some("$context.defending_player")
    {
        return (mill_search.lower_blocked_defending_mill)(ctx, map, targets);
    }
    if map.get("followup") == Some(&serde_json::json!({
        "kind":"required_owned_land_after_mill","schema_version":1
    })) {
        return (mill_search.lower_enter_or_attack_land_return)(ctx, map, targets);
    }
    if map.contains_key("enchanted_player_graveyard_mill_version") {
        return (mill_search.lower_enchanted_player_turn_graveyard_mill)(ctx, map, targets);
    }
    if map.contains_key("upkeep_hand_count_mill") {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        require_exact_keys(map, &["op", "player", "count", "upkeep_hand_count_mill"])?;
        let ability = require_ability(ctx)?;
        let upkeep = serde_json::json!({"all":[{"field":"step","op":"eq","value":"upkeep"}]});
        if ctx.schema_version < 6 || !targets.is_empty()
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || !ctx.has_capability("trigger.event.scheduled_player_result")
            || !ctx.has_capability("zone.mill.opponent_hand_count")
            || ability.event_condition.as_ref() != Some(&upkeep)
            || str_field(map, "op") != Some("mill")
            || str_field(map, "player") != Some("$context.player")
            || as_u16(&map["upkeep_hand_count_mill"]) != Some(1)
            || map["count"] != serde_json::json!({"kind":"mill_upkeep_player_current_hand_count","schema_version":1})
        {
            return Err(err("upkeep mill requires the current upkeep player's hand count"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::MillAmount {
            player: MillPlayer::EventRecipient,
            amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount),
        }});
    }
    match lower_mill_base(ctx, map, targets, derivatives, mill_search.lower_mill_w8) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            (mill_search.lower_mill_fallback)(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_mill_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_mill_w8: fn(u16, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    if !(targets.is_empty()
        && np_lower_triggers_core::targeting::controller_crime_effect(ctx, "battlefield", false)
        && serde_json::json!({"op":"mill","count":3,"scope":"controller_opponents"}).as_object() == Some(map))
    {
        require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    }
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    let count_val = req_field(map, "count")?;
    use np_lower_queries::quantities::paid_object_activation::{
        is_paid_activation_creature_stat_expr, lower_verified_paid_object_amount,
    };
    if is_paid_activation_creature_stat_expr(count_val) {
        if !exact_keys(map, &["op", "player", "count"])
            || str_field(map, "op") != Some("mill")
            || str_field(map, "player") != Some("$target.0")
            || targets != [TargetRequirement::Player]
            || !ctx.has_capability("quantity_expression.scalar_effect_amount")
            || !ctx.has_capability("quantity_expression.paid_activation_creature_stat")
            || count_val.get("characteristic").and_then(Value::as_str) != Some("power")
        {
            return Err(err("paid sacrifice mill requires one player target and verified power"));
        }
        return Ok(Operation::Library {
            instruction: LibraryInstruction::MillAmount {
                player: MillPlayer::Target { slot: 0 },
                amount: lower_verified_paid_object_amount(ctx, count_val)?,
            },
        });
    }
    let count = match as_positive_u16(count_val) {
        Some(n) => n,
        None if ctx.schema_version >= 6
            && (count_val.is_object() || count_val.as_str() == Some("$context.amount")) =>
        {
            return lower_mill_w8(ctx.schema_version, map, targets);
        }
        None => return Err(err("mill count must be a positive u16")),
    };
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Mill {
                count,
                player: MillPlayer::Controller,
            },
        });
    }
    if ctx.schema_version >= 6 {
        if exact_keys(map, &["op", "player", "count"]) {
            if str_field(map, "player") == Some("$target.0") && is_player_target_list(targets) {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Target { slot: 0 },
                    },
                });
            }
            if str_field(map, "player") == Some("$target.current_controller.0")
                && is_non_player_target_slot0(targets)
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::TargetCurrentController { slot: 0 },
                    },
                });
            }
            if str_field(map, "player") == Some("$context.defending_player")
                && targets.is_empty()
                && is_mill_attack_trigger(ctx)
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::DefendingPlayer,
                    },
                });
            }
        }
        if exact_keys(map, &["op", "scope", "count"]) && targets.is_empty() {
            let player = match str_field(map, "scope") {
                Some("all_active_players") => MillPlayer::AllActive,
                Some("controller_opponents") => MillPlayer::Opponents,
                _ => {
                    return Err(err(
                        "mill shape or target binding is outside the closed LibraryInstruction contract",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Mill { count, player },
            });
        }
    }
    Err(err(
        "mill shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

fn is_non_player_target_slot0(targets: &[TargetRequirement]) -> bool {
    targets.len() == 1
        && !matches!(
            targets[0],
            TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::TargetController
        )
}

fn is_mill_attack_trigger(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ab| {
        matches!(
            ab.event.as_str(),
            "creature.attacks" | "creature.attacks.self" | "trigger.attack" | "self.attacks"
        )
    })
}

pub fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_explore_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => explore::lower_explore(ctx, map, targets, derivatives)
            .map_err(|_| existing_err),
    }
}

fn lower_explore_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    if exact_keys(map, &["op", "player", "card"]) {
        if str_field(map, "player") == Some("$source.controller")
            && str_field(map, "card") == Some("$source")
            && targets.is_empty()
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if str_field(map, "player") == Some("$target.controller.0")
            && str_field(map, "card") == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }
    Err(err(
        "explore shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

pub fn lower_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    search_cb: &SearchSearchCallbacks,
) -> LoweringResult<Operation> {
    if let Some(op @ ("search_opp_lib_onto_bf" | "search_lib_any_number_exile")) = str_field(map, "op") {
        use np_card_program::artifacts::LibrarySearchDestination;
        let foreign = op == "search_opp_lib_onto_bf";
        let version = if foreign { "search_opp_lib_onto_bf_version" } else { "search_lib_any_number_exile_version" };
        let field = if foreign { "card_type" } else { "card_filter" };
        require_exact_keys(map, &["op", op, version])?;
        let spec = map[op].as_object().ok_or_else(|| err("missing library search operand"))?;
        require_exact_keys(spec, &[field, "controller"])?;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || as_u16(&map[version]) != Some(1)
            || str_field(spec, "controller") != Some("$controller")
            || !ctx.has_capability("library.shuffle.fixed_controller")
            || !ctx.has_capability("zone.change.destination_replacement")
        {
            return Err(err("library search requires a resolving controller spell and shuffle"));
        }
        let selection = if foreign {
            if !matches!(targets, [TargetRequirement::OpponentPlayer])
                || !ctx.has_capability("library.search.opponent_control_and_exile")
                || !ctx.has_capability("target.revalidate_resolution")
            {
                return Err(err("foreign search requires exactly one opponent"));
            }
            let kind = match str_field(spec, field) {
                Some("creature") => CardType::Creature,
                Some("artifact") => CardType::Artifact,
                _ => return Err(err("unsupported opponent search type")),
            };
            LibrarySelection::SearchTargetedLibrary {
                filter: LibraryCardFilter { types_all: vec![kind], ..Default::default() },
                min_count: 0, max_count: 1, destination: LibrarySearchDestination::Battlefield,
                reveal: false, library_player_slot: Some(0), name_target_slot: None,
                actor_is_library_player: false,
            }
        } else {
            if !targets.is_empty() || !ctx.has_capability("library.search.fixed_counted")
                || !ctx.has_capability("library.search.restriction.static")
            {
                return Err(err("filtered exile search requires the controller's own library"));
            }
            let mut filter = LibraryCardFilter::default();
            match str_field(spec, field) {
                Some("land") => filter.types_all.push(CardType::Land),
                Some("nonland") => filter.excluded_types.push(CardType::Land),
                _ => return Err(err("unsupported exile search filter")),
            }
            LibrarySelection::SearchLibrary {
                filter, max_count: u16::MAX, max_count_expr: None,
                destination: LibrarySearchDestination::Exile, ordered: false, reveal: false,
                exile_free_cast_this_turn: false,
            }
        };
        selection.validate().map_err(|_| err("invalid typed search"))?;
        return Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection } });
    }
    if map.get("schema_version").and_then(as_u16) == Some(27)
        && map.contains_key("optional")
        && ctx.has_capability("library.search.dragon_graveyard_self_copy")
    {
        return lower_graveyard_search_copy(ctx, map, targets);
    }
    if map.contains_key("legendary_permanent_source_power_search") {
        return (search_cb.lower_legendary_permanent_below_source_power)(ctx, map, targets);
    }
    if map.contains_key("targeted_search_round") {
        return (search_cb.lower_target_player_top_search)(ctx, map, targets);
    }
    // Never let a malformed allocation fall through a single-destination handler.
    if map.contains_key("allocation") || (search_cb.has_search_rule)(map) {
        return (search_cb.lower_search_w9)(ctx, map, targets, derivatives);
    }
    if map.contains_key("public_search_chooser") {
        return (search_cb.lower_search_partition)(ctx, map, targets);
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(19)
        && map.contains_key("name_target")
    {
        return (search_cb.lower_search_named_exile)(ctx, map, targets);
    }
    match lower_search_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => match (search_cb.lower_search_w9)(ctx, map, targets, derivatives) {
            Ok(op) => Ok(op),
            Err(existing_err) => {
                match (search_cb.try_lower_search_shuffle_targeted)(
                    ctx, map, targets,
                ) {
                    Ok(Some(op)) => return Ok(op),
                    Ok(None) => {}
                    Err(e) => return Err(e),
                }
                let sibling_err = match (search_cb.lower_targeted_sibling_land_search)(
                    u32::from(ctx.schema_version),
                    map,
                ) {
                    Ok(op) => return Ok(op),
                    Err(e) => e,
                };
                let partner_err = match (search_cb.lower_partner_with_entry_search)(
                    u32::from(ctx.schema_version),
                    map,
                    targets,
                ) {
                    Ok(op) => return Ok(op),
                    Err(e) => e,
                };
                Err(surface_search_ext_error(
                    existing_err,
                    sibling_err,
                    partner_err,
                    search_cb.is_unmatched_search_ext_err,
                    search_cb.is_wrong_search_ext_variant_err,
                ))
            }
        },
    }
}

fn surface_search_ext_error(
    existing_err: LoweringError,
    sibling_err: LoweringError,
    partner_err: LoweringError,
    is_unmatched: fn(&LoweringError) -> bool,
    is_wrong_variant: fn(&LoweringError) -> bool,
) -> LoweringError {
    if is_unmatched(&sibling_err) && is_unmatched(&partner_err) {
        return existing_err;
    }
    if !is_wrong_variant(&sibling_err) && !is_unmatched(&sibling_err) {
        return sibling_err;
    }
    if !is_wrong_variant(&partner_err) && !is_unmatched(&partner_err) {
        return partner_err;
    }
    existing_err
}

fn lower_graveyard_search_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::LibrarySearchRule;
    let ability = require_ability(ctx)?;
    let expected = serde_json::json!({
        "op":"search","schema_version":27,"searching_player":"$controller","zone":"library",
        "count":{"minimum":1,"maximum":1},"destination":"graveyard","optional":false,
        "reveal":false,"shuffle_after":true,
        "selector":{"subtypes_any":["dragon"],
            "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]},
    });
    if ctx.schema_version != 6 || !targets.is_empty() || !is_event_zone(ctx, "activate", "battlefield")
        || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || ability.effects.len() != 1 || !ability.modes.is_empty()
        || !["continuous.resolution.temporary_self_copy", "library.search.dragon_graveyard_self_copy",
            "library.search.fixed_counted", "library.search.restriction.static",
            "zone.change.destination_replacement"].iter().all(|cap| ctx.has_capability(cap))
        || Some(map) != expected.as_object()
    {
        return Err(err("search and self-copy requires its exact battlefield activation"));
    }
    let selection = LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies {
        subtype: "dragon".into(),
    }.selection();
    Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection } })
}

fn lower_search_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("search requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_SPLIT_EVENTS)?;
    if !targets.is_empty()
        || str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
    {
        return Err(err(
            "search requires untargeted library search with shuffle_after: true",
        ));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min = as_u16(&count["minimum"]).ok_or_else(|| err("search minimum must be u16"))?;
    let max = as_u16(&count["maximum"]).ok_or_else(|| err("search maximum must be u16"))?;
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let dest = req_str(map, "destination")?;

    // Single basic land -> battlefield tapped (classic ramp).
    if is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "battlefield"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "enters_tapped_override",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["enters_tapped_override"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        });
    }

    // Single basic land -> hand revealed (e.g. Bushwhack mode 1).
    if ctx.schema_version >= 6
        && is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "hand"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "reveal",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["reveal"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        });
    }

    // Single subtyped or any land search (V5: Forest/Plains -> battlefield;
    // V6: Forest/Plains/Island/Swamp/Mountain/AnyLand -> battlefield, tapped, or hand revealed).
    if ctx.schema_version >= 5
        && min == 1
        && max == 1
        && is_single_str_array(selector.get("types").unwrap_or(&Value::Null), "land")
    {
        let land_selector = if exact_keys(selector, &["types", "subtypes_any"]) {
            match single_str_array(&selector["subtypes_any"]) {
                Some("forest") => LandSelector::Forest,
                Some("plains") => LandSelector::Plains,
                Some("island") if ctx.schema_version >= 6 => LandSelector::Island,
                Some("swamp") if ctx.schema_version >= 6 => LandSelector::Swamp,
                Some("mountain") if ctx.schema_version >= 6 => LandSelector::Mountain,
                _ => {
                    return Err(err(
                        "land search subtype selector is outside admitted land types",
                    ));
                }
            }
        } else if ctx.schema_version >= 6 && exact_keys(selector, &["types"]) {
            LandSelector::AnyLand
        } else {
            return Err(err("land search selector is unsupported"));
        };

        let placement = if dest == "battlefield"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "shuffle_after",
                ],
            )
            && (ctx.schema_version >= 6
                || matches!(land_selector, LandSelector::Forest | LandSelector::Plains))
        {
            Some(LandPlacement::Battlefield)
        } else if ctx.schema_version >= 6
            && dest == "battlefield"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "enters_tapped_override",
                    "shuffle_after",
                ],
            )
            && map["enters_tapped_override"].as_bool() == Some(true)
        {
            Some(LandPlacement::BattlefieldTapped)
        } else if ctx.schema_version >= 6
            && dest == "hand"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "reveal",
                    "shuffle_after",
                ],
            )
            && map["reveal"].as_bool() == Some(true)
        {
            Some(LandPlacement::HandRevealed)
        } else {
            None
        };

        if let Some(placement) = placement {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: land_selector,
                            placement,
                        },
                    },
                },
            });
        }
    }

    // 0..=2 basic lands: first tapped to battlefield, second to hand (V5+).
    if ctx.schema_version >= 5
        && is_basic_land_selector(selector)
        && min == 0
        && max == 2
        && dest == "hand"
        && map.get("reveal").and_then(Value::as_bool) == Some(true)
        && map.get("shuffle_before_placement").and_then(Value::as_bool) == Some(false)
        && as_u16(&map["schema_version"]) == Some(5)
    {
        if let Some(alloc) = map.get("allocation").and_then(Value::as_object) {
            if exact_keys(
                alloc,
                &[
                    "first_count",
                    "first_destination",
                    "first_tapped",
                    "remainder_destination",
                ],
            ) && as_u16(&alloc["first_count"]) == Some(1)
                && str_field(alloc, "first_destination") == Some("battlefield")
                && alloc["first_tapped"].as_bool() == Some(true)
                && str_field(alloc, "remainder_destination") == Some("hand")
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: LandSelector::Basic,
                                placement: LandPlacement::FirstTappedSecondToHand,
                            },
                        },
                    },
                });
            }
        }
    }

    Err(err(
        "land search selector, split destination, reveal or shuffle timing is unsupported",
    ))
}

pub fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    top_order_order_library_top: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_top_order") {
        require_exact_keys(map, &["op", "player", "count", "announced_top_order"])?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || !is_event_zone(ctx, "activate", "battlefield")
            || !ctx.has_capability("activation.announced_x.look_top_x_reorder")
            || !ctx.has_capability("activation.mana_cost.announced_x")
            || !ctx.has_capability("library.order.fixed_controller")
            || !ctx.has_capability("quantity_expression.declared_effect_amount")
            || !ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1)
            || ctx.current_instruction_index != Some(0)
            || ctx.has_instruction_children()
            || str_field(map, "op") != Some("order_library_top")
            || str_field(map, "player") != Some("$controller")
            || as_u16(&map["announced_top_order"]) != Some(1)
            || map["count"] != serde_json::json!({
                "schema_version": 1, "kind": "cast_x_effect_amount", "coefficient": 1
            })
        {
            return Err(err("controller's variable top order requires an exact paid X activation"));
        }
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::OrderTopByPaidX,
            },
        });
    }
    match lower_order_library_top_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            top_order_order_library_top(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_order_library_top_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err(
            "order_library_top requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(3)
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err(
            "order_library_top requires exact count 3 at instruction index 0",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count: 3 },
        },
    })
}

pub fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_predefined_treasure_token: fn(&LoweringContext<'_>, &mut Vec<TokenDefinition>) -> LoweringResult<np_card_program::artifacts::CardId>,
    top_order_helpers: &TopOrderHelperCallbacks,
) -> LoweringResult<Operation> {
    if map.contains_key("committed_graveyard_treasure") {
        return lower_revealed_graveyard_treasure(ctx, map, targets, derivatives, lower_predefined_treasure_token);
    }
    if map.contains_key("saddled_opponent_life_branch") {
        use np_card_program::artifacts::RevealedTopLife;
        use serde_json::json;
        let ability = require_ability(ctx)?;
        if ctx.schema_version != 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
            || ctx.current_mode.is_some() || !is_event_zone(ctx, "creature.attacks", "battlefield")
            || ability.effects.len() != 1 || !ability.modes.is_empty()
            || !has_all_caps(ctx, &["library.reveal.top_mana_value_opponent_life", "library.select.fixed_controller",
                "life.change.effect", "trigger.combat.source_attacks_while_saddled", "trigger.effect.fixed_event",
                "trigger.event.normalized_self_attack", "trigger.placement.apnap"])
            || ability.event_condition.as_ref() != Some(&json!({
                "field":"card","op":"eq","value":"$source.ref"
            }))
            || Some(map) != json!({
                "op":"fixed_library_selection","schema_version":13,"player":"$controller",
                "life_loss":"revealed_top_mana_value","saddled_opponent_life_branch":1
            }).as_object()
        {
            return Err(err("saddled reveal requires its exact untargeted source attack"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::RevealTopToHandLife {
            result: RevealedTopLife::SaddledOpponentsOtherwiseControllerLoses,
        }});
    }
    if map.get("predicate_groups").and_then(Value::as_array).is_some_and(|groups| {
        groups.iter().filter_map(Value::as_array).flatten().any(|predicate|
            predicate.get("kind").and_then(Value::as_str) == Some("source_entry_designation_library_filter"))
    }) {
        return lower_source_chosen_type_window(ctx, map, targets);
    }
    if map.get("predicate_groups").and_then(Value::as_array).is_some_and(|groups| {
        groups.iter().filter_map(Value::as_array)
            .flatten().any(|predicate| predicate.get("double_faced_card").is_some())
    }) {
        return lower_land_or_double_faced_window(ctx, map, targets);
    }
    if map.get("schema_version").and_then(as_u16) == Some(9)
        && str_field(map, "remainder_destination") == Some("hand")
    {
        return lower_top_land_tapped_or_hand(ctx, map, targets);
    }
    if matches!(map.get("schema_version").and_then(as_u16), Some(7 | 45)) {
        use np_card_program::artifacts::quantity::AmountExpr;
        use np_card_program::artifacts::{
            LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
        };
        let land = map.get("schema_version").and_then(as_u16) == Some(7);
        let mut keys = vec![
            "op", "schema_version", "player", "predicate_groups", "minimum", "maximum",
            "look_count", "selection_policy", "selected_destination", "public_reveal",
            "selected_reveal", "remainder_destination", "remainder_order",
        ];
        if land { keys.push("entry_tapped"); }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map, "op") != Some("fixed_library_selection")
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "selection_policy") != Some("up_to_matching")
            || as_u16(&map["minimum"]) != Some(0) || as_u16(&map["maximum"]) != Some(1)
            || map["public_reveal"].as_bool() != Some(false)
            || map["selected_reveal"].as_bool() != Some(!land)
        {
            return Err(err("unsupported private top-card choice"));
        }
        let raw = map["predicate_groups"].as_array().filter(|g| g.len() == 1)
            .and_then(|g| g[0].as_array()).filter(|g| g.len() == 1)
            .ok_or_else(|| err("private top choice requires one predicate"))?;
        let predicate = lower_object_predicate_ext(
            &raw[0], Some(&[Zone::Library]), None, None, ctx.schema_version, false, false, false,
        )?;
        let mut expected = ObjectPredicate { zones: vec![Zone::Library], ..ObjectPredicate::default() };
        if land {
            expected.types_all.push(CardType::Land);
            if !is_event_zone(ctx, "creature.attacks", "battlefield")
                || as_u16(&map["look_count"]) != Some(1) || predicate != expected
                || map["entry_tapped"].as_bool() != Some(true)
                || str_field(map, "selected_destination") != Some("battlefield")
                || str_field(map, "remainder_destination") != Some("keep_top")
                || str_field(map, "remainder_order") != Some("chosen")
            {
                return Err(err("attack look must leave the unselected land on top"));
            }
            return Ok(Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopLandTapped,
            }});
        }
        expected.types_any = vec![CardType::Creature, CardType::Land];
        if !is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || as_u16(&map["look_count"]) != Some(4) || predicate != expected
            || str_field(map, "selected_destination") != Some("library_top")
            || str_field(map, "remainder_destination") != Some("library_bottom")
            || str_field(map, "remainder_order") != Some("random")
        {
            return Err(err("top choice must reveal one matching card and randomize the remainder"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::VariableSelection {
            look_count: AmountExpr::Fixed(4), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
            predicate_groups: vec![vec![predicate]], selection_policy: VariableSelectionPolicy::UpToMatching,
            selected_destination: VariableSelectedDestination::LibraryTop, entry_tapped: false,
            public_reveal: false, selected_reveal: true, remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        }});
    }
    if str_field(map, "selected_destination") == Some("battlefield")
        && matches!(map.get("schema_version").and_then(as_u16), Some(3 | 28 | 30 | 49))
    {
        return lower_fixed_battlefield_window(ctx, map, targets);
    }
    match lower_fixed_library_selection_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            selection::lower_fixed_library_selection(
                ctx,
                map,
                targets,
                derivatives,
                top_order_helpers,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_top_land_tapped_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &[
        "op", "player", "schema_version", "look_count", "minimum", "maximum",
        "predicate_groups", "selection_policy", "selected_destination", "entry_tapped",
        "public_reveal", "selected_reveal", "remainder_destination", "remainder_order",
    ])?;
    if ctx.schema_version < 6 || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter", "battlefield")
        || !ctx.has_capability("library.select.battlefield_controller")
        || !ctx.has_capability("library.select.fixed_controller")
        || !ctx.has_capability("zone.entry.tapped_state")
        || str_field(map, "op") != Some("fixed_library_selection")
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["look_count"]) != Some(1)
        || as_u16(&map["minimum"]) != Some(0)
        || as_u16(&map["maximum"]) != Some(1)
        || str_field(map, "selection_policy") != Some("up_to_matching")
        || str_field(map, "selected_destination") != Some("battlefield")
        || map["entry_tapped"].as_bool() != Some(true)
        || map["public_reveal"].as_bool() != Some(false)
        || map["selected_reveal"].as_bool() != Some(false)
        || str_field(map, "remainder_order") != Some("chosen")
    {
        return Err(err("private top land or hand requires one optional tapped land on an entry trigger"));
    }
    let raw = map["predicate_groups"].as_array().filter(|group| group.len() == 1)
        .and_then(|group| group[0].as_array()).filter(|group| group.len() == 1)
        .ok_or_else(|| err("top land or hand requires one land predicate"))?;
    let predicate = lower_object_predicate_ext(
        &raw[0], Some(&[Zone::Library]), None, None, ctx.schema_version, false, false, false,
    )?;
    if !matches!(predicate,
        ObjectPredicate { ref types_all, ref types_any, .. }
            if (types_all.as_slice() == [CardType::Land] && types_any.is_empty())
                || (types_any.as_slice() == [CardType::Land] && types_all.is_empty()))
        || predicate != (ObjectPredicate {
            zones: vec![Zone::Library],
            types_all: predicate.types_all.clone(),
            types_any: predicate.types_any.clone(),
            ..ObjectPredicate::default()
        })
    {
        return Err(err("top land or hand cannot use another filter"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::TopLandTappedOtherwiseHand,
        },
    })
}

fn lower_revealed_graveyard_treasure(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_predefined_treasure_token: fn(&LoweringContext<'_>, &mut Vec<TokenDefinition>) -> LoweringResult<np_card_program::artifacts::CardId>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op","player","look_count","minimum","maximum","predicate_groups",
        "selection_policy","public_reveal","selected_reveal","remainder_destination",
        "remainder_order","committed_graveyard_treasure"])?;
    let look_count = as_positive_u16(&map["look_count"]).ok_or_else(|| err("invalid legendary look count"))?;
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some() || ability.effects.len() != 1 || !ability.modes.is_empty()
        || !is_event_zone(ctx, "activate", "battlefield")
        || !has_all_caps(ctx, &["library.select.fixed_controller", "library.select.revealed_legendary_graveyard_treasure",
            "mana.activated.fixed_output", "token.creation.fixed_definition", "zone.change.destination_replacement"])
        || Some(map) != json!({
            "op":"fixed_library_selection","player":"$controller","look_count":look_count,"minimum":0,"maximum":look_count,
            "predicate_groups":[[{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":["legendary"],"tapped":null,"token":null,
                "types_all":[],"types_any":[],"zones":["library"]}]],
            "selection_policy":"up_to_matching","public_reveal":true,"selected_reveal":false,
            "remainder_destination":"graveyard","remainder_order":"chosen","committed_graveyard_treasure":1,
        }).as_object()
    {
        return Err(err("Treasure window requires one exact public legendary partition"));
    }
    let treasure_token = lower_predefined_treasure_token(ctx, derivatives)?;
    Ok(Operation::Library { instruction: LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure {
        look_count, treasure_token,
    }})
}

fn lower_source_chosen_type_window(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::AmountExpr;
    use np_card_program::artifacts::{
        LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
    };
    use serde_json::json;
    require_exact_keys(map, &[
        "op","player","schema_version","look_count","minimum","maximum","predicate_groups",
        "selection_policy","remainder_destination","remainder_order","public_reveal","selected_reveal",
    ])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some() || ability.effects.len() != 1 || !ability.modes.is_empty()
        || !ctx.has_capability("library.select.fixed_controller")
        || str_field(map, "op") != Some("fixed_library_selection")
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "selection_policy") != Some("up_to_matching")
        || as_u16(&map["minimum"]) != Some(0) || as_u16(&map["maximum"]) != Some(1)
        || map["public_reveal"].as_bool() != Some(false) || map["selected_reveal"].as_bool() != Some(true)
    {
        return Err(err("chosen creature type window requires its exact controller selection"));
    }
    let keep_remainder_top = as_u16(&map["schema_version"]) == Some(6);
    let look = as_positive_u16(&map["look_count"]).ok_or_else(|| err("invalid chosen type look count"))?;
    let kind = "source_entry_designation_library_filter";
    let order = if keep_remainder_top
        && look == 1
        && is_event_zone(ctx, "step.begin", "battlefield")
        && has_all_caps(ctx, &["library.top.source_chosen_creature_type","trigger.effect.fixed_event","trigger.placement.apnap"])
        && ability.event_condition.as_ref() == Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"},
        ]}))
        && map["predicate_groups"] == json!([[{
            "kind":kind,"schema_version":2,"designation":"creature_type","creatures_only":true
        }]])
        && str_field(map, "remainder_destination") == Some("keep_top")
        && str_field(map, "remainder_order") == Some("chosen")
    {
        RemainderOrder::Chosen
    } else if as_u16(&map["schema_version"]) == Some(5)
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("library.select.source_chosen_creature_type")
        && map["predicate_groups"] == json!([[{
            "kind":kind,"schema_version":1,"designation":"creature_type"
        }]])
        && str_field(map, "remainder_destination") == Some("library_bottom")
        && str_field(map, "remainder_order") == Some("random")
    {
        RemainderOrder::Random
    } else {
        return Err(err("unsupported chosen creature type window or remainder"));
    };
    Ok(Operation::Library { instruction: LibraryInstruction::VariableSelection {
        look_count: AmountExpr::Fixed(i32::from(look)), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
        predicate_groups: vec![vec![ObjectPredicate {
            zones: vec![Zone::Library], types_all: vec![CardType::Creature], ..Default::default()
        }]],
        selection_policy: VariableSelectionPolicy::UpToSourceChosenCreatureType { keep_remainder_top },
        selected_destination: VariableSelectedDestination::Hand, entry_tapped: false,
        public_reveal: false, selected_reveal: true, remainder_destination: LibraryRestDestination::Bottom,
        remainder_order: order,
    } })
}

fn lower_land_or_double_faced_window(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::AmountExpr;
    use np_card_program::artifacts::{
        LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
    };
    require_exact_keys(map, &[
        "op", "player", "look_count", "minimum", "maximum", "predicate_groups",
        "selection_policy", "public_reveal", "selected_reveal", "remainder_destination", "remainder_order",
    ])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.instruction_child_depth != 0 || ability.effects.len() != 1 || !ability.modes.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !["library.select.fixed_controller", "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
            .iter().all(|cap| ctx.has_capability(cap))
        || str_field(map, "op") != Some("fixed_library_selection")
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "selection_policy") != Some("up_to_matching")
        || str_field(map, "remainder_destination") != Some("library_bottom")
        || str_field(map, "remainder_order") != Some("random")
        || map["public_reveal"].as_bool() != Some(false) || map["selected_reveal"].as_bool() != Some(true)
        || as_u16(&map["minimum"]) != Some(0) || as_u16(&map["maximum"]) != Some(1)
    {
        return Err(err("land or double-faced window requires its exact private self-entry role"));
    }
    let groups = map["predicate_groups"].as_array().ok_or_else(|| err("invalid top window predicates"))?;
    let [group] = groups.as_slice() else { return Err(err("expected one top window group")); };
    let Some([land, double_faced]) = group.as_array().map(Vec::as_slice) else {
        return Err(err("expected land and double-faced alternatives"));
    };
    let land = lower_object_predicate_ext(
        land, Some(&[Zone::Library]), None, None, ctx.schema_version, false, false, false,
    )?;
    if land != (ObjectPredicate { zones: vec![Zone::Library], types_any: vec![CardType::Land], ..Default::default() })
        || *double_faced != serde_json::json!({"double_faced_card":true})
    {
        return Err(err("unsupported land or double-faced predicate"));
    }
    let look = as_positive_u16(&map["look_count"]).ok_or_else(|| err("invalid look count"))?;
    Ok(Operation::Library { instruction: LibraryInstruction::VariableSelection {
        look_count: AmountExpr::Fixed(i32::from(look)), minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
        predicate_groups: vec![vec![land]], selection_policy: VariableSelectionPolicy::UpToMatchingOrDoubleFaced,
        selected_destination: VariableSelectedDestination::Hand, entry_tapped: false,
        public_reveal: false, selected_reveal: true, remainder_destination: LibraryRestDestination::Bottom,
        remainder_order: RemainderOrder::Random,
    } })
}

/// A fixed prefix uses the private window owner for selection and bottom ordering.
fn lower_fixed_battlefield_window(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::object_predicate::ManaValueFilter;
    use np_card_program::artifacts::quantity::AmountExpr;
    use np_card_program::artifacts::{
        LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
    };
    let mut keys = vec![
        "op", "player", "schema_version", "look_count", "minimum", "maximum",
        "predicate_groups", "selection_policy", "selected_destination", "entry_tapped",
        "mana_value_limit", "public_reveal", "selected_reveal", "remainder_destination",
        "remainder_order",
    ];
    let counts_on_entry = as_u16(&map["schema_version"]) == Some(49);
    if counts_on_entry {
        keys.push("entry_followup");
    }
    require_exact_keys(map, &keys)?;
    let ability = require_ability(ctx)?;
    let entry_counts = if counts_on_entry {
        if !is_event_zone(ctx, "resolve", "stack") || ctx.instruction_child_depth != 0
            || ctx.current_mode.is_some() || ability.effects.len() != 1 || !ability.modes.is_empty()
            || !map["mana_value_limit"].is_null()
            || !["counter.producer.effect_entry", "library.select.battlefield_controller",
                "library.select.fixed_controller", "zone.change.destination_replacement"]
                .iter().all(|cap| ctx.has_capability(cap))
        {
            return Err(err("entry counters require one exact resolving library window"));
        }
        let rule = map["entry_followup"].as_object()
            .ok_or_else(|| err("invalid library entry counter plan"))?;
        require_exact_keys(rule, &["schema_version", "counters", "mana_value_max"])?;
        if as_u16(&rule["schema_version"]) != Some(3) {
            return Err(err("unsupported library entry counter plan version"));
        }
        Some((as_u16(&rule["mana_value_max"]).ok_or_else(|| err("invalid entry mana bound"))?,
            as_positive_u16(&rule["counters"]).ok_or_else(|| err("invalid entry counter count"))?))
    } else {
        None
    };
    let random_matching = as_u16(&map["schema_version"]) == Some(28);
    if random_matching && (!is_event_zone(ctx, "permanent.graveyard.self", "battlefield")
        || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || ability.effects.len() != 1 || !ability.modes.is_empty()
        || ability.event_condition.as_ref().is_some_and(|value| !value.is_null())
        || !map["mana_value_limit"].is_null()
        || !has_all_caps(ctx, &["library.select.battlefield_controller", "library.select.fixed_controller",
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap"]))
    {
        return Err(err("random creature window requires a controller battlefield departure trigger"));
    }
    let controlled_lands = as_u16(&map["schema_version"]) == Some(30);
    if controlled_lands
        && (!is_event_zone(ctx, "activate", "battlefield")
            || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
            || ability.effects.len() != 1 || !ability.modes.is_empty()
            || str_field(map, "mana_value_limit") != Some("controlled_land_count")
            || !["library.select.battlefield_controller", "library.select.fixed_controller",
                "library.select.creature_up_to_controlled_lands"].iter().all(|cap| ctx.has_capability(cap)))
    {
        return Err(err("controlled-land creature window requires its exact activation"));
    }
    let creature_cast_land_window = ctx.current_mode.is_some()
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("spell.cast", "battlefield")
        && ability.event_condition.as_ref() == Some(&serde_json::json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["creature"]}
        ]}))
        && ["choice.modal.fixed_nonrepeating", "library.select.battlefield_controller",
            "library.select.fixed_controller", "trigger.event.normalized_spell_cast",
            "zone.entry.tapped_state"].iter().all(|cap| ctx.has_capability(cap))
        && as_u16(&map["look_count"]) == Some(5) && as_u16(&map["maximum"]) == Some(1)
        && map["entry_tapped"].as_bool() == Some(true)
        && map["public_reveal"].as_bool() == Some(false)
        && map["mana_value_limit"].is_null();
    if ctx.schema_version < 6
        || !targets.is_empty()
        || !(matches!((ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack")
                | ("activate" | "permanent.enter.self" | "permanent.enter"
                    | "creature.attacks" | "step.begin", "battlefield"))
            || random_matching || creature_cast_land_window
            || (np_lower_triggers_core::targeting::controller_crime_effect(ctx, "battlefield", false)
                && ctx.has_capability("library.select.battlefield_controller")
                && ctx.has_capability("library.select.fixed_controller")
                && ctx.has_capability("zone.entry.tapped_state")
                && as_u16(&map["look_count"]) == Some(5)
                && as_u16(&map["maximum"]) == Some(1)
                && map["entry_tapped"].as_bool() == Some(true)
                && map["public_reveal"].as_bool() == Some(false)
                && map["mana_value_limit"].is_null()))
        || str_field(map, "op") != Some("fixed_library_selection")
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["minimum"]) != Some(u16::from(random_matching))
        || str_field(map, "remainder_destination") != Some("library_bottom")
        || map["selected_reveal"].as_bool() != Some(controlled_lands)
    {
        return Err(err("fixed battlefield window requires controller selection and library bottom"));
    }
    let remainder_order = match str_field(map, "remainder_order") {
        Some("random") => RemainderOrder::Random,
        Some("chosen")
            if ctx.current_mode.is_none()
                && ctx.instruction_child_depth == 0
                && is_event_zone(ctx, "resolve", "stack")
                && ability.effects.len() == 1
                && ["library.select.battlefield_controller", "library.select.fixed_controller"]
                    .iter().all(|cap| ctx.has_capability(cap)) =>
            RemainderOrder::ControllerChosen,
        _ => return Err(err("fixed battlefield window has an unsupported bottom order")),
    };
    let look = as_positive_u16(&map["look_count"]).ok_or_else(|| err("invalid look count"))?;
    let maximum = as_positive_u16(&map["maximum"])
        .filter(|n| *n <= look)
        .ok_or_else(|| err("invalid battlefield selection maximum"))?;
    let entry_tapped = map["entry_tapped"].as_bool().ok_or_else(|| err("invalid entry_tapped"))?;
    let public_reveal = map["public_reveal"].as_bool().ok_or_else(|| err("invalid public_reveal"))?;
    let selection_policy = match (str_field(map, "selection_policy"), entry_counts) {
        (Some("random_matching"), None) if random_matching => VariableSelectionPolicy::RandomMatching,
        _ if random_matching => return Err(err("random window requires its exact automatic selection")),
        (Some("up_to_matching"), Some((mana_value_max, count))) =>
            VariableSelectionPolicy::UpToMatchingWithEntryCounters { mana_value_max, count },
        (_, Some(_)) => return Err(err("entry counter plan requires optional matching selection")),
        (Some("up_to_matching"), None) if controlled_lands => VariableSelectionPolicy::UpToMatchingControlledLands,
        (Some("up_to_matching"), None) if !public_reveal => VariableSelectionPolicy::UpToMatching,
        (Some("all_matching"), None) if public_reveal && maximum == look && !controlled_lands =>
            VariableSelectionPolicy::AllMatching,
        _ => return Err(err("unsupported battlefield window selection policy")),
    };
    let limit = match &map["mana_value_limit"] {
        Value::Null => None,
        Value::String(measure) if controlled_lands && measure == "controlled_land_count" => None,
        Value::Object(limit) if exact_keys(limit, &["schema_version", "maximum"])
            && as_u16(&limit["schema_version"]) == Some(1) => {
                let cap = as_u16(&limit["maximum"]).ok_or_else(|| err("invalid mana value limit"))?;
                Some(ManaValueFilter::AtMost(u32::from(cap)))
            }
        _ => return Err(err("unsupported battlefield window mana value limit")),
    };
    let group = map["predicate_groups"].as_array()
        .filter(|groups| groups.len() == 1)
        .and_then(|groups| groups[0].as_array())
        .filter(|group| (1..=MAX_ANY_OF_BRANCHES).contains(&group.len()))
        .ok_or_else(|| err("battlefield window requires one bounded predicate group"))?;
    let mut predicates = Vec::new();
    for raw in group {
        let mut predicate = lower_object_predicate_ext(
            raw, Some(&[Zone::Library]), None, None, ctx.schema_version, true, true, false,
        )?;
        if !matches!(predicate.types_any.as_slice(),
            [CardType::Creature | CardType::Land | CardType::Planeswalker])
            || predicate != (ObjectPredicate {
                zones: vec![Zone::Library],
                types_any: predicate.types_any.clone(),
                subtypes_any: predicate.subtypes_any.clone(),
                subtypes_none: predicate.subtypes_none.clone(),
                ..ObjectPredicate::default()
            })
        {
            return Err(err("battlefield window requires a permanent type and a single mana limit"));
        }
        predicate.mana_value = limit;
        predicate.validate().map_err(|_| err("invalid battlefield window predicate"))?;
        predicates.push(predicate);
    }
    if (ability.event == "player.committed_crime" || creature_cast_land_window)
        && (predicates.len() != 1 || predicates[0].types_any != [CardType::Land]
            || !predicates[0].subtypes_any.is_empty() || !predicates[0].subtypes_none.is_empty())
    {
        return Err(err("triggered battlefield selection requires a single land predicate"));
    }
    let instruction = LibraryInstruction::VariableSelection {
        look_count: AmountExpr::Fixed(i32::from(look)),
        minimum: u16::from(random_matching),
        maximum: LibrarySelectionMax::Fixed(maximum),
        predicate_groups: vec![predicates],
        selection_policy,
        selected_destination: VariableSelectedDestination::Battlefield,
        entry_tapped,
        public_reveal,
        selected_reveal: controlled_lands,
        remainder_destination: LibraryRestDestination::Bottom,
        remainder_order,
    };
    instruction.clone().validate().map_err(|_| err("invalid fixed battlefield window"))?;
    Ok(Operation::Library { instruction })
}

fn lower_fixed_library_selection_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || (np_lower_triggers_core::targeting::controller_crime_effect(ctx, "battlefield", true)
                && ctx.has_capability("library.select.fixed_controller")
                && map.get("look_count").and_then(as_u16) == Some(2)
                && map.get("minimum").and_then(as_u16) == Some(1)
                && map.get("maximum").and_then(as_u16) == Some(1)
                && str_field(map, "remainder_destination") == Some("graveyard"))
            || (ab.event == "permanent.class_level_changed.self"
                && ctx.current_mode.is_none() && !ctx.has_instruction_children()
                && has_all_caps(ctx, &["permanent.class.fixed_lifecycle", "trigger.effect.fixed_event",
                    "trigger.placement.apnap", "library.select.fixed_controller"])
                && matches!(ab.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                && Some(map) == serde_json::json!({"op":"fixed_library_selection","player":"$controller",
                    "look_count":3,"minimum":1,"maximum":1,"predicate_groups":[],
                    "selection_policy":"fixed_any","remainder_destination":"graveyard",
                    "remainder_order":"chosen","public_reveal":false,"selected_reveal":false}).as_object()
                && matches!(np_lower_layouts::layouts_extra::lower_class_level_change_trigger(ctx, ab)?,
                    Some(np_card_program::artifacts::AbilityKind::Triggered {
                        event: np_card_program::artifacts::TriggerEvent::SelfClassLevelChanged { level: 2 },
                    })))
            || is_v6_damage_trigger(ctx)
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield")
            );
        if !allowed {
            return Err(err(
                "fixed_library_selection requires an untargeted V5+ resolving spell",
            ));
        }
    } else if !is_spell_source(ctx) {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "look_count",
            "minimum",
            "maximum",
            "predicate_groups",
            "selection_policy",
            "remainder_destination",
            "remainder_order",
            "public_reveal",
            "selected_reveal",
        ],
    )?;
    let look = as_positive_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be positive u16"))?;
    let min = as_u16(&map["minimum"])
        .ok_or_else(|| err("fixed_library_selection minimum must be u16"))?;
    let max = as_positive_u16(&map["maximum"])
        .ok_or_else(|| err("fixed_library_selection maximum must be positive u16"))?;
    let rest = match str_field(map, "remainder_destination") {
        Some("library_bottom") => LibraryRestDestination::Bottom,
        Some("graveyard") if ctx.schema_version >= 6 => LibraryRestDestination::Graveyard,
        _ => {
            return Err(err(
                "fixed_library_selection has unsupported remainder_destination",
            ));
        }
    };
    if min == 0 {
        if ctx.schema_version < 6 {
            return Err(err(
                "fixed_library_selection minimum 0 requires schema version 6+",
            ));
        }
        if str_field(map, "player") != Some("$controller")
            || max > look
            || str_field(map, "selection_policy") != Some("up_to_matching")
        {
            return Err(err(
                "fixed_library_selection minimum 0 requires `$controller`, max <= look, and `up_to_matching`",
            ));
        }
        let random_remainder = match str_field(map, "remainder_order") {
            Some("chosen") => false,
            Some("random") => true,
            _ => {
                return Err(err(
                    "fixed_library_selection has unsupported remainder_order",
                ));
            }
        };
        let public_reveal = req_bool(map, "public_reveal")?;
        let selected_reveal = req_bool(map, "selected_reveal")?;
        let groups = req_array(map, "predicate_groups")?;
        if groups.len() != 1 {
            return Err(err(
                "fixed_library_selection minimum 0 requires exactly one predicate group",
            ));
        }
        let group = groups[0]
            .as_array()
            .ok_or_else(|| err("fixed_library_selection predicate group must be an array"))?;
        if group.is_empty() || group.len() > MAX_ANY_OF_BRANCHES {
            return Err(err(
                "fixed_library_selection predicate group must have 1..=MAX_ANY_OF_BRANCHES entries",
            ));
        }
        let predicate = if group.len() == 1 {
            lower_object_predicate_ext(
                &group[0],
                Some(&[Zone::Library]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                false,
            )?
        } else {
            let mut any_of = Vec::with_capacity(group.len());
            for entry in group {
                any_of.push(lower_object_predicate_ext(
                    entry,
                    Some(&[Zone::Library]),
                    None,
                    None,
                    ctx.schema_version,
                    true,
                    true,
                    false,
                )?);
            }
            let pred = ObjectPredicate {
                zones: vec![Zone::Library],
                any_of,
                ..ObjectPredicate::default()
            };
            pred.validate().map_err(|e| err(e.to_string()))?;
            pred
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopFilteredToHandAndRest {
                    look_count: look,
                    minimum: 0,
                    maximum: max,
                    predicate,
                    rest,
                    random_remainder,
                    selected_reveal,
                    public_reveal,
                },
            },
        });
    }
    if str_field(map, "player") != Some("$controller")
        || min != max
        || min > look
        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
        || str_field(map, "selection_policy") != Some("fixed_any")
        || str_field(map, "remainder_order") != Some("chosen")
        || map["public_reveal"].as_bool() != Some(false)
        || map["selected_reveal"].as_bool() != Some(false)
    {
        return Err(err(
            "fixed_library_selection lacks exact private top-to-hand policy",
        ));
    }
    let selection = if rest == LibraryRestDestination::Bottom
        && min == 1
        && ((ctx.schema_version >= 6 && matches!(look, 2 | 3)) || look == 2)
    {
        LibrarySelection::TopToHand { look }
    } else if ctx.schema_version >= 6 {
        LibrarySelection::TopToHandAndRest {
            look,
            take: min,
            rest,
        }
    } else {
        return Err(err(
            "fixed_library_selection TopToHandAndRest requires schema version 6+",
        ));
    };
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    })
}

pub fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    top_order_shuffle_controller_library: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    if map.contains_key("target_library_shuffle_version") {
        require_exact_keys(map, &["op", "player", "target_library_shuffle_version"])?;
        if ctx.schema_version < 6
            || !is_event_zone(ctx, "activate", "battlefield")
            || !matches!(targets, [TargetRequirement::Player])
            || str_field(map, "op") != Some("shuffle_controller_library")
            || str_field(map, "player") != Some("$target.0")
            || as_u16(&map["target_library_shuffle_version"]) != Some(1)
            || !ctx.has_capability("library.shuffle.fixed_target_player")
        {
            return Err(err("target library shuffle needs the activated player binding"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::ShuffleTargetPlayer });
    }
    match lower_shuffle_controller_library_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            top_order_shuffle_controller_library(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_shuffle_controller_library_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err(
            "shuffle_controller_library requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") || ctx.current_instruction_index != Some(1) {
        return Err(err(
            "optional shuffle lost its checked top-order and draw frame",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

pub fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    tokens: &TokenCallbacks,
    lower_trigger: LowerTriggerFn,
    require_library_event_zone: RequireLibraryEventZoneFn,
    parse_count_or_dynamic_gap: ParseCountOrDynamicGapFn,
) -> LoweringResult<Operation> {
    if map.get("schema_version").and_then(as_u16) == Some(22) {
        return selection::lower_upkeep_impulse_with_source_power(ctx, map, targets);
    }
    if let Some(version @ (7 | 8 | 20)) = map.get("schema_version").and_then(as_u16) {
        use np_card_program::artifacts::CombatImpulse;
        let mut fields = vec!["op", "player", "count", "duration", "schema_version"];
        if version == 20 {
            fields.push("combat_player_hit_result");
        }
        require_exact_keys(map, &fields)?;
        let (mode, cap) = match version {
            7 if str_field(map, "player") == Some("$context.target")
                && as_u16(&map["count"]) == Some(2) => (
                CombatImpulse::PlayHitPlayerTopWithoutBaseManaCost { count: 2 },
                "zone.impulse_access.combat_damage_recipient_free",
            ),
            8 if str_field(map, "player") == Some("$context.target")
                && as_u16(&map["count"]) == Some(1) => (
                CombatImpulse::CastHitPlayerTop { count: 1 },
                "zone.impulse_access.combat_damage_recipient_cast",
            ),
            20 if str_field(map, "player") == Some("$controller")
                && str_field(map, "count") == Some("$context.amount")
                && str_field(map, "combat_player_hit_result")
                    == Some("trigger.result.self_combat_hit_controller_cast")
                && ctx.has_capability("zone.impulse_access.declared_count") => (
                CombatImpulse::CastOwnTopPerDamage,
                "trigger.result.self_combat_hit_controller_cast",
            ),
            _ => return Err(err("combat impulse player or amount differs from its declared binding")),
        };
        if ctx.schema_version < 6 || !targets.is_empty()
            || !is_event_zone(ctx, "damage.dealt.self", "battlefield")
            || ![cap, "trigger.event.normalized_damage", "zone.impulse_access.fixed",
                "zone.change.destination_replacement"].iter().all(|cap| ctx.has_capability(cap))
            || str_field(map, "op") != Some("fixed_impulse_access")
            || str_field(map, "duration") != Some("until_end_of_turn")
        {
            return Err(err("combat impulse requires an untargeted committed self-hit"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::ExileTopForCombatImpulse { mode } });
    }
    if let Some(version @ (9 | 18)) = map.get("schema_version").and_then(as_u16) {
        require_exact_keys(map, &["op", "player", "count", "duration", "schema_version"])?;
        let ability = require_ability(ctx)?;
        let cap = match version {
            9 if is_event_zone(ctx, "activate", "battlefield") =>
                "activation.resolution.shuffled_top_free_play",
            18 if is_event_zone(ctx, "resolve", "stack") =>
                "resolution.spell.shuffled_top_free_play",
            _ => return Err(err("shuffled top free play requires its exact source")),
        };
        if ctx.schema_version < 6 || !targets.is_empty()
            || ctx.current_instruction_index != Some(1)
            || ability.effects.len() != 2
            || ability.effects[0] != serde_json::json!({
                "op":"shuffle_controller_library","player":"$controller"
            })
            || ![cap, "library.shuffle.fixed_controller", "zone.impulse_access.fixed"]
                .iter().all(|cap| ctx.has_capability(cap))
            || str_field(map, "op") != Some("fixed_impulse_access")
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "duration") != Some("until_end_of_turn")
            || as_u16(&map["count"]) != Some(1)
        {
            return Err(err("free play requires the controller's immediately preceding shuffle"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay });
    }
    if map.get("schema_version").and_then(as_u16) == Some(17) {
        let exact = serde_json::json!({
            "op":"fixed_impulse_access","schema_version":17,"player":"$target.0",
            "count":3,"duration":"until_end_of_next_turn",
        });
        let ability = require_ability(ctx)?;
        let oracle = "Target opponent exiles the top three cards of their library. Until the end of your next turn, you may play those cards. If you cast a spell this way, mana of any type can be spent to cast it.";
        if ctx.schema_version < 6 || targets != [TargetRequirement::OpponentPlayer]
            || exact.as_object() != Some(map) || ability.effects != [exact]
            || !ability.modes.is_empty() || !is_event_zone(ctx, "resolve", "stack")
            || !ctx.has_capability("zone.exile.target_opponent_top_three_next_turn")
            || !ctx.face.is_some_and(|face| face.oracle_text.lines().last() == Some(oracle))
        {
            return Err(err("foreign library prefix differs from the verified opponent spell"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::PlayOpponentTopThreeNextOwnTurn });
    }
    if map.get("schema_version").and_then(as_u16) == Some(6) {
        let exact = serde_json::json!({
            "op":"fixed_impulse_access","schema_version":6,"player":"$context.controller",
            "count":2,"duration":null,
        });
        let draw = serde_json::json!({"op":"draw","player":"$controller","count":2,"private":true});
        let condition = serde_json::json!({"field":"controller","op":"ne","value":"$source.controller"});
        if ctx.schema_version >= 6 && targets.is_empty() && exact.as_object() == Some(map)
            && ctx.current_instruction_index == Some(0) && ctx.instruction_child_depth == 0
            && ctx.has_capability("zone.exile.fixed_land_entry_controller_top")
            && is_event_zone(ctx, "land.enter", "battlefield")
            && require_ability(ctx)?.effects == [exact, draw]
            && require_ability(ctx)?.event_condition.as_ref() == Some(&condition)
        {
            return Ok(Operation::Library { instruction: LibraryInstruction::ExileTop {
                count: 2, player: MillPlayer::EntrantController, face_down: false,
            } });
        }
    }
    if matches!(map.get("schema_version").and_then(as_u16), Some(3 | 4))
        && map.get("duration").is_some_and(Value::is_null)
    {
        require_exact_keys(map, &["op", "player", "count", "duration", "schema_version"])?;
        if ctx.schema_version < 6 || str_field(map, "op") != Some("fixed_impulse_access") {
            return Err(err("plain top exile requires an exact V6 effect"));
        }
        let (count, player) = match (
            as_u16(&map["schema_version"]), str_field(map, "player"), as_u16(&map["count"]),
        ) {
            (Some(3), Some("$target.0"), Some(1))
                if matches!(targets, [TargetRequirement::OpponentPlayer])
                    && is_event_zone(ctx, "spell.cast", "battlefield") =>
            {
                (1, MillPlayer::Target { slot: 0 })
            }
            (Some(4), Some("$context.defending_player"), Some(20))
                if targets.is_empty() && is_event_zone(ctx, "creature.attacks", "battlefield") =>
            {
                (20, MillPlayer::DefendingPlayer)
            }
            _ => return Err(err("plain top exile lacks its player and occurrence binding")),
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTop { count, player, face_down: false },
        });
    }
    if map.get("schema_version").and_then(as_u16) == Some(3)
        && str_field(map, "player") == Some("$target.0")
        && str_field(map, "duration") == Some("until_end_of_turn")
    {
        require_exact_keys(map, &["op", "count", "schema_version", "duration", "player"])?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "activate", "battlefield")
            || str_field(map, "op") != Some("fixed_impulse_access")
            || !ctx.has_capability("zone.exile.fixed_target_opponent_top")
            || !matches!(targets, [TargetRequirement::OpponentPlayer])
            || as_u16(&map["count"]) != Some(1)
        {
            return Err(err("foreign impulse requires one opponent and this turn's exact top card"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::PlayOpponentTopThisTurn });
    }
    if map.get("schema_version").and_then(as_u16) == Some(15) {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let lower_fixed_token = tokens.lower_fixed_token;
        let lower_predefined_treasure_token = tokens.lower_predefined_treasure_token;
        require_exact_keys(map, &["op", "schema_version", "player", "count", "duration"])?;
        let upkeep = serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]});
        if ctx.schema_version < 6 || !targets.is_empty()
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || require_ability(ctx)?.event_condition.as_ref() != Some(&upkeep)
            || str_field(map, "op") != Some("fixed_impulse_access")
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "duration") != Some("until_end_of_turn")
            || as_u16(&map["count"]) != Some(2)
            || !["zone.impulse_access.upkeep_exile_type_tokens", "zone.impulse_access.fixed",
                "token.creation.fixed_definition", "mana.activated.fixed_output",
                "zone.change.destination_replacement"].iter().all(|cap| ctx.has_capability(cap))
        {
            return Err(err("typed exile rewards require the exact controller upkeep and this-turn permission"));
        }
        let dinosaur = lower_fixed_token(
            &ctx.with_instruction_child(InstructionBranch::Then, 0),
            &serde_json::json!({
                "op":"create_token", "controller":"$controller", "quantity":1, "name":"Dinosaur Token",
                "characteristics":{"type_line":"Token Creature \u{2014} Dinosaur","colors":["R"],
                    "power":"3","toughness":"1","literal_token_name_version":1}
            }),
        )?;
        let first = dinosaur.id.clone();
        let mut derived = vec![dinosaur];
        let second = lower_predefined_treasure_token(
            &ctx.with_instruction_child(InstructionBranch::Then, 1), &mut derived,
        )?;
        let rewards = [first, second].into_iter().map(|token| Operation::CreateToken {
            token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
        }).collect();
        derivatives.extend(derived);
        return Ok(Operation::ExileTopWithTypeRewards { rewards });
    }
    if let Some(count) = map.get("count").and_then(Value::as_object)
        && (str_field(count, "kind") == Some("source_entry_x_amount")
            || count.get("quantity").and_then(Value::as_object)
                .is_some_and(|quantity| str_field(quantity, "kind") == Some("opponents_attacked_this_turn")))
    {
        require_exact_keys(map, &["op", "player", "count", "duration", "schema_version"])?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map, "op") != Some("fixed_impulse_access")
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "duration") != Some("until_end_of_next_turn")
            || as_u16(&map["schema_version"]) != Some(2)
            || as_u16(&count["coefficient"]) != Some(1)
            || !["quantity_expression.declared_effect_amount", "zone.impulse_access.declared_count",
                "zone.impulse_access.fixed"].iter().all(|cap| ctx.has_capability(cap))
        {
            return Err(err("variable impulse requires the controller's declared one-factor count"));
        }
        if str_field(count, "kind") == Some("source_entry_x_amount") {
            np_lower_queries::quantities::require_source_entry_x(ctx)?;
        } else if !is_event_zone(ctx, "creature.attacks", "battlefield")
            || !ctx.has_capability("quantity_expression.opponents_attacked_this_turn")
            || !ctx.has_capability("quantity_expression.public_query_effect_amount")
            || np_lower_queries::quantities::amount_binding_id(&map["count"])?.is_none()
        {
            return Err(err("turn-history impulse needs its declared attack result"));
        }
        let amount = np_lower_queries::quantities::lower_amount(&map["count"], ctx.schema_version)?;
        let instruction = LibraryInstruction::ExileAmountAndPermit { amount };
        instruction.clone().validate().map_err(|error| err(error.to_string()))?;
        return Ok(Operation::Library { instruction });
    }
    // A dynamic count has no fixed-count fallback. Bind its exact spell price
    // before delegating execution to the ordinary impulse permission owner.
    if let Some(count) = map.get("count").and_then(Value::as_object)
        && str_field(count, "kind") == Some("cast_x_effect_amount")
    {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6
            || !is_event_zone(ctx, "resolve", "stack")
            || !targets.is_empty()
            || !ability.has_capability("quantity_expression.declared_effect_amount")
            || !ability.has_capability("zone.impulse_access.declared_count")
            || !ability.has_capability("zone.impulse_access.fixed")
            || !ctx.record.mana_cost.as_deref().is_some_and(|cost| cost.contains("{X}"))
            || !exact_keys(map, &["op", "player", "count", "duration", "schema_version"])
            || str_field(map, "op") != Some("fixed_impulse_access")
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "duration") != Some("until_end_of_next_turn")
            || as_u16(&map["schema_version"]) != Some(2)
            || !exact_keys(count, &["kind", "coefficient", "schema_version"])
            || as_u16(&count["schema_version"]) != Some(1)
            || as_u16(&count["coefficient"]) != Some(1)
        {
            return Err(err("impulse X requires the declared untargeted controller spell shape"));
        }
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileAmountAndPermit {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
        });
    }
    match lower_fixed_impulse_access_base(ctx, map, targets, derivatives, lower_trigger) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            selection::lower_fixed_impulse_access(
                ctx,
                map,
                targets,
                derivatives,
                require_library_event_zone,
                parse_count_or_dynamic_gap,
            )
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_fixed_impulse_access_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: LowerTriggerFn,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || is_v6_damage_trigger(ctx)
            || np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
            || (ab.event == "permanent.transforms" && ab.active_zone == "battlefield"
                && ctx.current_mode.is_none() && !ctx.has_instruction_children()
                && has_all_caps(ctx, &["permanent.transform.face_change", "trigger.effect.fixed_event",
                    "trigger.event.normalized_public_action", "trigger.placement.apnap", "zone.impulse_access.fixed"])
                && matches!(ab.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                && Some(map) == serde_json::json!({"op":"fixed_impulse_access","player":"$controller",
                    "count":1,"duration":"until_end_of_next_turn"}).as_object()
                && matches!(lower_trigger(ctx, ab)?,
                    Some(np_card_program::artifacts::AbilityKind::Triggered {
                        event: np_card_program::artifacts::TriggerEvent::Subscription(
                            np_card_program::event_spec::Subscription {
                                timing: np_card_program::event_spec::Timing::SourceTransformedInto { .. },
                                ..
                            })
                    })))
            || (ab.event == "permanent.exerted" && ab.active_zone == "battlefield"
                && has_all_caps(ctx, &["combat.attack.exert", "untap.step.exert_player",
                    "trigger.placement.apnap", "zone.impulse_access.fixed"])
                && matches!(ab.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                && Some(map) == serde_json::json!({"op":"fixed_impulse_access","player":"$controller",
                    "count":2,"duration":"until_end_of_next_turn"}).as_object())
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield")
                    | ("spell.cast", "battlefield")
                    | ("permanent.enter", "battlefield")
                    | ("creature.dies", "battlefield")
            );
        if !allowed {
            return Err(err(
                "fixed_impulse_access requires an untargeted V5+ resolving spell",
            ));
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err("fixed_impulse_access requires controller player"));
        }
        let count = as_u16(req_field(map, "count")?)
            .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
        if exact_keys(map, &["op", "player", "count", "duration"]) && matches!(count, 1 | 2) {
            let duration = match str_field(map, "duration") {
                Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
                Some("until_end_of_turn") => ImpulseDuration::ThisTurn,
                _ => {
                    return Err(err(
                        "fixed_impulse_access requires until_end_of_turn or until_end_of_next_turn",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count,
                    graveyard_free: false,
                    duration,
                },
            });
        }
        if is_spell_source(ctx)
            && exact_keys(
                map,
                &["op", "player", "count", "duration", "schema_version"],
            )
            && count == 3
            && str_field(map, "duration") == Some("until_end_of_next_turn")
            && as_u16(&map["schema_version"]) == Some(21)
            && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 3,
                    graveyard_free: true,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            });
        }
        return Err(err(
            "fixed_impulse_access has an unsupported count or version",
        ));
    }
    if !is_spell_source(ctx) {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "duration") != Some("until_end_of_next_turn")
    {
        return Err(err(
            "fixed_impulse_access requires controller until_end_of_next_turn",
        ));
    }
    let count = as_u16(req_field(map, "count")?)
        .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
    if exact_keys(map, &["op", "player", "count", "duration"]) && count == 2 {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    if exact_keys(
        map,
        &["op", "player", "count", "duration", "schema_version"],
    ) && count == 3
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    Err(err(
        "fixed_impulse_access has an unsupported count or version",
    ))
}

pub fn lower_reveal_land_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    is_opponent_top_reveal: fn(&np_lowering_input::input::AbilityIR) -> bool,
) -> LoweringResult<Operation> {
    let activation = is_event_zone(ctx, "activate", "battlefield");
    if ctx.schema_version == 6 && targets.is_empty()
        && ctx.current_ability.is_some_and(|ability|
            is_opponent_top_reveal(ability) && ability.effects[0].as_object() == Some(map))
        && ctx.instruction_child_depth == 0 && ctx.current_mode.is_none()
    {
        return Ok(Operation::Library { instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom });
    }
    if ctx.schema_version < 6
        || !(activation || is_event_zone(ctx, "permanent.enter.self", "battlefield"))
        || !targets.is_empty()
    {
        return Err(err(
            "top placement requires an untargeted V6 self-entry trigger or battlefield activation",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "required_type",
            "entry_optional",
            "fallback",
        ],
    )?;
    if str_field(map, "op") != Some("reveal_controller_library_top_for_placement")
        || str_field(map, "player") != Some("$controller")
        || map["entry_optional"].as_bool() != Some(false)
    {
        return Err(err("top placement requires a mandatory controller reveal"));
    }
    let instruction = match (
        as_u16(&map["schema_version"]),
        str_field(map, "required_type"),
        str_field(map, "fallback"),
    ) {
        (Some(3), Some("land"), Some("draw")) if activation
            && ctx.current_instruction_index == Some(1) && !ctx.has_instruction_children()
            && ctx.current_mode.is_none()
            && has_all_caps(ctx, &["library.top.scry_revealed_land_or_draw",
                "library.select.battlefield_controller","library.scry.fixed_controller","zone.draw.library_to_hand"])
            && matches!(require_ability(ctx)?.effects.as_slice(), [scry, revealed]
                if *scry == serde_json::json!({"op":"scry","player":"$controller","count":1})
                    && revealed.as_object() == Some(map)) =>
        {
            LibraryInstruction::RevealLandTappedOtherwiseDraw
        }
        (Some(2), Some("land"), Some("hand")) => LibraryInstruction::RevealLandOrHand,
        (Some(1), Some("creature"), Some("graveyard")) if activation => {
            LibraryInstruction::RevealCreatureOrGraveyard
        }
        _ => return Err(err("unsupported top placement type or fallback")),
    };
    Ok(Operation::Library { instruction })
}

pub fn lower_choose_cards_apnap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    apnap_cb: &ChooseApnapCallbacks,
) -> LoweringResult<Operation> {
    if let Some(operation) = (apnap_cb.lower_scoped_sacrifice)(ctx, map, targets)? {
        return Ok(operation);
    }
    if str_field(map, "players") == Some("$targets") {
        return (apnap_cb.lower_max_permanent_mana_discard)(ctx, map, targets);
    }
    if map.get("count").and_then(|count| count.get("kind")).and_then(Value::as_str) == Some("third_quantity") {
        return (apnap_cb.lower_rounded_third_choice)(ctx, map, targets);
    }
    if is_event_zone(ctx, "creature.becomes_blocked", "battlefield")
        && map.get("players").and_then(Value::as_array).is_some_and(|players| {
            players.len() == 1 && players[0].as_str() == Some("$context.defending_player")
        })
    {
        let discard = str_field(map, "then") == Some("discard");
        let mut keys = vec!["op", "players", "actor", "zone", "then", "count", "predicate", "prompt"];
        if discard {
            keys.push("hidden");
        }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || as_u16(&map["count"]) != Some(1)
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
        {
            return Err(err("blocked attacker requires one defending-player choice"));
        }
        let (zone, action, types_all) = match (str_field(map, "zone"), str_field(map, "then")) {
            (Some("hand"), Some("discard")) if map["hidden"].as_bool() == Some(true) =>
                (ApnapZone::Hand, ApnapAction::Discard, vec![]),
            (Some("battlefield"), Some("sacrifice")) =>
                (ApnapZone::Battlefield, ApnapAction::Sacrifice, vec![CardType::Land]),
            _ => return Err(err("unsupported blocked-attacker choice")),
        };
        let predicate = lower_object_predicate_ext(
            &map["predicate"], Some(&[zone.as_zone()]), None, None, ctx.schema_version, false, false, false,
        )?;
        if predicate != (ObjectPredicate { zones: vec![zone.as_zone()], types_all, ..ObjectPredicate::default() }) {
            return Err(err("blocked-attacker choice changed the authorized domain"));
        }
        let selection = ApnapSelection {
            players: RecipientRef::DeclaredAttack, zone, predicate, count: 1,
            count_expr: None, alternative_discard: None, minimum: None, hidden: discard, action,
        };
        selection.validate().map_err(|_| err("invalid defending-player choice"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if map.contains_key("entry_sacrifice_power_life_draw") || map.contains_key("committed_sacrifice_token") {
        use np_card_program::artifacts::{
            CommittedSacrificeSpec, SacrificeDomain, SacrificeFollowup,
        };
        let entry_power = map.contains_key("entry_sacrifice_power_life_draw");
        let mut keys = vec!["op", "actor", "players", "count", "predicate", "prompt", "zone", "then"];
        if entry_power {
            keys.extend(["entry_sacrifice_power_life_draw", "exclude_ref"]);
        } else {
            keys.push("committed_sacrifice_token");
        }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || str_field(map, "then") != Some("sacrifice")
            || str_field(map, "zone") != Some("battlefield")
            || str_field(map, "prompt").is_none_or(|s| s.trim().is_empty())
            || as_u16(&map["count"]) != Some(1)
            || !ctx.has_capability("choice.affected_player.fixed_sacrifice")
            || lower_object_predicate_ext(
                &map["predicate"], Some(&[Zone::Battlefield]), None, None, ctx.schema_version, false, false, false,
            )? != (ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            })
        {
            return Err(err("sacrifice follow-up requires an untargeted single creature choice"));
        }
        let spec = if entry_power {
            let raw = map["entry_sacrifice_power_life_draw"].as_object().ok_or_else(|| err("missing power result"))?;
            require_exact_keys(raw, &["schema_version", "optional"])?;
            if !is_event_zone(ctx, "permanent.enter", "battlefield")
                || map["players"] != serde_json::json!(["$controller"])
                || str_field(map, "exclude_ref") != Some("$source.zone_object")
                || as_u16(&raw["schema_version"]) != Some(1)
                || !ctx.has_capability("choice.affected_player.source_exclusion")
                || !ctx.has_capability("zone.draw.library_to_hand")
                || !ctx.has_capability("life.change.effect")
            {
                return Err(err("power follow-up requires the source-excluding entry trigger"));
            }
            CommittedSacrificeSpec {
                players: RecipientRef::Controller, domain: SacrificeDomain::OtherCreatures, any_number: false,
                followup: SacrificeFollowup::PowerLifeDraw { optional: req_bool(raw, "optional")? },
            }
        } else {
            let raw = map["committed_sacrifice_token"].as_object().ok_or_else(|| err("missing token result"))?;
            require_exact_keys(raw, &["schema_version", "token"])?;
            if as_u16(&raw["schema_version"]) != Some(1)
                || !ctx.has_capability("token.creation.committed_sacrifice_count")
                || !ctx.has_capability("token.creation.fixed_definition")
                || !((str_field(map, "players") == Some("opponents") && is_event_zone(ctx, "permanent.enter.self", "battlefield"))
                    || (str_field(map, "players") == Some("other_players") && is_spell_source(ctx)))
            {
                return Err(err("token follow-up lacks its opponents and committed count"));
            }
            let token_node = raw["token"].as_object().ok_or_else(|| err("missing derived token"))?;
            require_exact_keys(token_node, &["op", "controller", "name", "quantity", "characteristics"])?;
            if str_field(token_node, "op") != Some("create_token")
                || str_field(token_node, "controller") != Some("$controller")
                || as_u16(&token_node["quantity"]) != Some(1)
            {
                return Err(err("committed token requires one controller token per sacrifice"));
            }
            let mut derived = Vec::new();
            let Operation::CreateToken { token, count: 1, recipient: None | Some(RecipientRef::Controller),
                tapped: false, attacking: false, cleanup: None } =
                (apnap_cb.lower_create_token)(ctx, token_node, &[], &mut derived)?
            else {
                return Err(err("unsupported committed token rider"));
            };
            derivatives.extend(derived);
            CommittedSacrificeSpec {
                players: RecipientRef::Opponents, domain: SacrificeDomain::Creatures, any_number: false,
                followup: SacrificeFollowup::TokenPerSacrifice { token },
            }
        };
        spec.validate().map_err(|_| err("invalid committed sacrifice result"))?;
        return Ok(Operation::CommittedSacrifice { spec });
    }
    if let Some(policy) = map.get("selected_discard_draw_result") {
        require_exact_keys(map, &[
            "op", "actor", "players", "zone", "then", "count", "predicate", "prompt",
            "selected_discard_draw_result", "hidden",
        ])?;
        let action = match as_u16(policy) {
            Some(1) if is_spell_source(ctx)
                && ctx.has_capability("zone.discard.opponent_choice_committed_draw") => ApnapAction::DiscardDrawCount,
            Some(3) if is_event_zone(ctx, "damage.dealt.self", "battlefield")
                && ctx.has_capability("life.change.effect") => ApnapAction::DiscardGreatestLifeLoss,
            _ => return Err(err("unsupported committed discard result or timing")),
        };
        if ctx.schema_version < 6 || !targets.is_empty()
            || !ctx.has_capability("choice.affected_player.fixed_discard")
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller") || str_field(map, "players") != Some("opponents")
            || str_field(map, "zone") != Some("hand") || str_field(map, "then") != Some("discard")
            || as_u16(&map["count"]) != Some(1) || map["hidden"].as_bool() != Some(true)
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
        {
            return Err(err("committed discard needs one private opponent hand choice"));
        }
        let selection = ApnapSelection {
            players: RecipientRef::Opponents, zone: ApnapZone::Hand, action,
            predicate: lower_object_predicate_ext(
                &map["predicate"], Some(&[Zone::Hand]), None, None, ctx.schema_version, false, false, false,
            )?,
            count: 1, count_expr: None, minimum: None, alternative_discard: None, hidden: true,
        };
        selection.validate().map_err(|_| err("unrepresented discard predicate"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if let Some(version) = map.get("apnap_counter_attack_truce_version") {
        require_exact_keys(map, &[
            "op", "actor", "players", "zone", "then", "count", "predicate", "prompt",
            "apnap_counter_attack_truce_version",
        ])?;
        let goad = match as_u16(version) {
            Some(1) if ctx.has_capability("choice.apnap.optional_counter_attack_truce")
                && ctx.has_capability("combat.attack.restriction.until_protected_turn") => false,
            Some(2) if ctx.has_capability("choice.apnap.optional_counter_goad")
                && ctx.has_capability("combat.goad.fixed_instruction") => true,
            _ => return Err(err("unknown APNAP attack follow-up")),
        };
        let step = if goad { "end_step" } else { "upkeep" };
        let expected = serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":step}
        ]});
        if ctx.schema_version < 6 || !targets.is_empty()
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || require_ability(ctx)?.event_condition.as_ref() != Some(&expected)
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller") || str_field(map, "players") != Some("all")
            || str_field(map, "zone") != Some("battlefield") || str_field(map, "then") != Some("counter_attack_truce")
            || as_u16(&map["count"]) != Some(1)
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
        {
            return Err(err("counter follow-up requires an exact controller step trigger"));
        }
        let selection = ApnapSelection {
            players: RecipientRef::AllPlayers, zone: ApnapZone::Battlefield,
            predicate: lower_object_predicate_ext(
                &map["predicate"], Some(&[Zone::Battlefield]), None, None, ctx.schema_version, false, false, false,
            )?,
            count: 1, count_expr: None, minimum: Some(0), alternative_discard: None, hidden: false,
            action: ApnapAction::CounterAttackChoice { goad },
        };
        selection.validate().map_err(|_| err("counter choice must offer one controlled creature"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    let combat_discard = str_field(map, "count") == Some("$context.amount");
    let keep_three = map.contains_key("keep_three_then_sacrifice");
    let exile_greatest = map.contains_key("opponent_exile_greatest_mv");
    if combat_discard || keep_three || exile_greatest {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let mut keys = vec!["op", "actor", "count", "players", "predicate", "prompt", "then", "zone"];
        if combat_discard {
            keys.push("hidden");
        } else if keep_three {
            keys.push("keep_three_then_sacrifice");
        } else {
            keys.extend(["target", "opponent_exile_greatest_mv"]);
        }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6 || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
        {
            return Err(err("selection requires a complete V6 controller instruction"));
        }
        let zone = if combat_discard { ApnapZone::Hand } else { ApnapZone::Battlefield };
        let predicate = lower_object_predicate_ext(
            &map["predicate"], Some(&[zone.as_zone()]), None, None, ctx.schema_version, false, false, false,
        )?;
        let mut expected = ObjectPredicate { zones: vec![zone.as_zone()], ..Default::default() };
        let (action, players, count, count_expr) = if combat_discard {
            if !targets.is_empty() || !is_event_zone(ctx, "damage.dealt.self", "battlefield")
                || str_field(map, "then") != Some("discard") || str_field(map, "zone") != Some("hand")
                || map["players"] != serde_json::json!(["$context.target"])
                || map["hidden"].as_bool() != Some(true)
                || !ctx.has_capability("trigger.result.fixed_context_player_discard")
            {
                return Err(err("damage discard requires the damaged player's own hidden hand"));
            }
            (ApnapAction::Discard, RecipientRef::ContextPlayer, 1,
                Some(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)))
        } else if keep_three {
            if !targets.is_empty() || as_u16(&map["keep_three_then_sacrifice"]) != Some(1)
                || as_u16(&map["count"]) != Some(3) || str_field(map, "players") != Some("all")
                || str_field(map, "zone") != Some("battlefield") || str_field(map, "then") != Some("sacrifice")
            {
                return Err(err("keep-three requires each player to keep three from their battlefield"));
            }
            if is_event_zone(ctx, "permanent.enter.self", "battlefield") {
                expected.types_all.push(CardType::Land);
            } else if !is_spell_source(ctx) {
                return Err(err("unsupported keep-three source"));
            }
            (ApnapAction::KeepThreeSacrificeRest, RecipientRef::AllPlayers, 3, None)
        } else {
            if !is_spell_source(ctx) || !matches!(targets, [TargetRequirement::OpponentPlayer])
                || str_field(map, "target") != Some("$target.0") || map["players"] != serde_json::json!(["$target.0"])
                || str_field(map, "zone") != Some("battlefield") || str_field(map, "then") != Some("exile")
                || as_u16(&map["count"]) != Some(1)
                || map["opponent_exile_greatest_mv"] != serde_json::json!({
                    "metric":"mana_value","schema_version":1,"target_opponent_only":true
                })
            {
                return Err(err("greatest mana value exile requires one opponent target"));
            }
            expected.types_any = vec![CardType::Creature, CardType::Planeswalker];
            (ApnapAction::ExileGreatestManaValue, RecipientRef::AnnouncedTarget { slot: 0 }, 1, None)
        };
        if predicate != expected {
            return Err(err("selection has an unsupported controller, type or zone scope"));
        }
        let selection = ApnapSelection {
            players, zone, predicate, count, count_expr, alternative_discard: None, minimum: None,
            hidden: combat_discard, action,
        };
        selection.validate().map_err(|_| err("selection failed its exact APNAP contract"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if let Some(spec) = map.get("greatest_power_sacrifice") {
        let targeted = map.contains_key("target");
        let mut keys = vec![
            "op", "actor", "players", "count", "predicate", "prompt",
            "zone", "then", "greatest_power_sacrifice",
        ];
        if targeted { keys.push("target"); }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || if targeted {
                !is_spell_source(ctx) || str_field(map, "target") != Some("$target.0")
                    || map["players"] != serde_json::json!(["$target.0"])
                    || !has_all_caps(ctx, &["choice.affected_player.fixed_sacrifice",
                        "target.revalidate_resolution", "zone.change.destination_replacement"])
            } else {
                !targets.is_empty() || str_field(map, "players") != Some("opponents")
            }
            || str_field(map, "zone") != Some("battlefield")
            || str_field(map, "then") != Some("sacrifice")
            || as_u16(&map["count"]) != Some(1)
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
        {
            return Err(err("ranked sacrifice requires each opponent to sacrifice one permanent"));
        }
        let spec = spec.as_object().ok_or_else(|| err("missing sacrifice comparison"))?;
        let action = match spec.get("schema_version").and_then(as_u16) {
            Some(1) if !targeted && exact_keys(spec, &["schema_version", "lost_life_only"]) => {
                let lost_life_only = spec["lost_life_only"].as_bool()
                    .ok_or_else(|| err("lost_life_only requires a boolean"))?;
                ApnapAction::SacrificeGreatestPower { lost_life_only }
            }
            Some(3) if !targeted && exact_keys(spec, &["schema_version", "metric"])
                && str_field(spec, "metric") == Some("mana_value") => {
                ApnapAction::SacrificeGreatestManaValue
            }
            Some(2) if targeted && targets == [TargetRequirement::Player]
                && ctx.current_mode.is_none()
                && has_all_caps(ctx, &["life.change.effect","quantity_expression.public_characteristic_aggregate"])
                && serde_json::json!({"schema_version":2,"gain_life":true}).as_object() == Some(spec)
                => ApnapAction::SacrificeGreatestPowerGainLife,
            Some(5) if targeted && targets == [TargetRequirement::OpponentPlayer]
                && ctx.current_mode.is_some()
                && ctx.has_capability("choice.affected_player.target_opponent_greatest_mana_sacrifice")
                && serde_json::json!({"schema_version":5,"metric":"mana_value","target_opponent_only":true})
                    .as_object() == Some(spec)
                => ApnapAction::SacrificeGreatestManaValue,
            _ => return Err(err("unsupported sacrifice metric or additional result")),
        };
        let selection = ApnapSelection {
            players: if targeted { RecipientRef::AnnouncedTarget { slot: 0 } } else { RecipientRef::Opponents },
            zone: ApnapZone::Battlefield,
            predicate: lower_object_predicate_ext(
                &map["predicate"], Some(&[Zone::Battlefield]), None, None,
                ctx.schema_version, true, true, true,
            )?,
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action,
        };
        selection.validate().map_err(|_| err("sacrifice comparison and predicate disagree"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if map.contains_key("declined_life_loss") {
        let discard = str_field(map, "then") == Some("discard");
        let original_caster = map.contains_key("original_caster_discard_payment_version");
        let mut keys = vec!["op", "actor", "players", "count", "predicate", "prompt", "then", "zone", "declined_life_loss"];
        if discard { keys.push("hidden"); }
        if original_caster { keys.push("original_caster_discard_payment_version"); }
        require_exact_keys(map, &keys)?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || !ctx.has_capability("choice.apnap.optional_object_payment_or_life_loss")
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || str_field(map, "prompt").is_none_or(|s| s.trim().is_empty())
            || (discard && map["hidden"].as_bool() != Some(true))
        {
            return Err(err("life-loss choice lacks a complete private or battlefield payment"));
        }
        let count = as_positive_u16(&map["count"]).ok_or_else(|| err("invalid payment count"))?;
        let loss = as_positive_u16(&map["declined_life_loss"]).ok_or_else(|| err("invalid decline amount"))?;
        let (players, zone, action) = match (
            str_field(map, "then"), str_field(map, "zone"), count, loss, original_caster
        ) {
            (Some("discard"), Some("hand"), 1, 5, true)
                if is_event_zone(ctx, "spell.cast", "battlefield")
                    && map["players"] == serde_json::json!(["$context.controller"])
                    && as_u16(&map["original_caster_discard_payment_version"]) == Some(1)
                    && ctx.has_capability("choice.apnap.original_caster_discard_or_life_loss") =>
                (RecipientRef::ContextPlayer, ApnapZone::Hand, ApnapAction::DiscardOrLoseLife { loss }),
            (Some("discard"), Some("hand"), 1, 3, false)
            | (Some("discard"), Some("hand"), 2, 6, false)
                if is_event_zone(ctx, "step.begin", "battlefield")
                    && str_field(map, "players") == Some("opponents")
                    && ctx.has_capability("choice.apnap.optional_two_card_discard_or_life_loss") =>
                (RecipientRef::Opponents, ApnapZone::Hand, ApnapAction::DiscardOrLoseLife { loss }),
            (Some("sacrifice"), Some("battlefield"), 1, 4, false)
                if is_event_zone(ctx, "step.begin", "battlefield")
                    && str_field(map, "players") == Some("all") =>
                (RecipientRef::AllPlayers, ApnapZone::Battlefield, ApnapAction::SacrificeOrLoseFour),
            _ => return Err(err("unrepresented payment recipient, price, or timing")),
        };
        let selection = ApnapSelection {
            players, zone, action, count, count_expr: None, minimum: None,
            hidden: discard, alternative_discard: None,
            predicate: lower_object_predicate_ext(
                &map["predicate"], Some(&[zone.as_zone()]), None, None,
                ctx.schema_version, true, false, false,
            )?,
        };
        selection.validate().map_err(|_| err("life payment has an unsupported choice domain"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if let Some(spec) = map.get("target_sacrifice_toughness_life") {
        require_exact_keys(map, &[
            "op", "actor", "count", "players", "predicate", "prompt", "target",
            "target_sacrifice_toughness_life", "then", "zone",
        ])?;
        let spec = spec.as_object().ok_or_else(|| err("missing sacrifice result"))?;
        require_exact_keys(spec, &["recipient", "relation", "schema_version"])?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "resolve", "stack")
            || !ctx.has_capability("choice.affected_player.target_sacrifice_toughness_life")
            || str_field(map, "op") != Some("choose_cards_apnap")
            || str_field(map, "actor") != Some("$controller")
            || str_field(map, "target") != Some("$target.0")
            || !map["players"].as_array().is_some_and(|players| {
                players.len() == 1 && players[0].as_str() == Some("$target.0")
            })
            || str_field(map, "prompt").is_none_or(|text| text.trim().is_empty())
            || str_field(map, "zone") != Some("battlefield")
            || str_field(map, "then") != Some("sacrifice")
            || as_u16(&map["count"]) != Some(1)
            || as_u16(&spec["schema_version"]) != Some(1)
        {
            return Err(err("unsupported sacrifice result bindings"));
        }
        let (target_gains, opponent_only) = match (
            str_field(spec, "recipient"), str_field(spec, "relation"), targets,
        ) {
            (Some("target"), Some("any"), [TargetRequirement::Player]) => (true, false),
            (Some("controller"), Some("any"), [TargetRequirement::Player]) => (false, false),
            (Some("controller"), Some("opponent"), [TargetRequirement::OpponentPlayer]) => (false, true),
            _ => return Err(err("sacrifice life recipient or target relation is unsupported")),
        };
        let selection = ApnapSelection {
            action: ApnapAction::SacrificeForLife { target_gains, opponent_only },
            players: RecipientRef::AnnouncedTarget { slot: 0 }, zone: ApnapZone::Battlefield,
            predicate: lower_object_predicate_ext(
                &map["predicate"], Some(&[Zone::Battlefield]), None, None,
                ctx.schema_version, false, false, false,
            )?,
            count: 1, count_expr: None, alternative_discard: None, minimum: None, hidden: false,
        };
        selection.validate().map_err(|_| err("sacrifice life requires a creature"))?;
        return Ok(Operation::ChooseCardsApnap { selection });
    }
    if str_field(map, "then") == Some("library_top") {
        // Do not let a rejected private placement fall through to another action.
        return lower_choose_cards_apnap_base(ctx, map, targets, derivatives, apnap_cb.lower_created_token_fights);
    }
    if map.contains_key("any_number_sacrifice_result") {
        return (apnap_cb.lower_any_number_sacrifice_result)(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    match lower_choose_cards_apnap_base(ctx, map, targets, derivatives, apnap_cb.lower_created_token_fights) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            (apnap_cb.lower_choose_cards_apnap_w7)(ctx, map, targets, derivatives)
                .or_else(|_| {
                    (apnap_cb.lower_choose_cards_apnap_target_info)(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_choose_cards_apnap_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_created_token_fights: LowerOpFallbackFn,
) -> LoweringResult<Operation> {
    // Ezuri's Predation: created_token_fights payload is encoded on choose_cards_apnap.
    if map.contains_key("created_token_fights") {
        return lower_created_token_fights(ctx, map, targets, derivatives);
    }
    if ctx.schema_version < 5 {
        return Err(err("choose_cards_apnap requires schema version 5+"));
    }

    // Still-unsupported sub-shapes fail closed with exact missing variant names.
    match (str_field(map, "zone"), str_field(map, "then")) {
        (Some("library"), Some("hand" | "battlefield" | "top" | "tutor")) => {
            return fail_missing_variant(
                "choose_cards_apnap tutor",
                "LibrarySelection::TutorPredicate",
            );
        }
        (Some("hand"), Some("reveal" | "inspect" | "view")) => {
            return fail_missing_variant(
                "choose_cards_apnap hand inspection",
                "Operation::InspectHand",
            );
        }
        _ => {}
    }

    // V6 discard-all shorthand for controller's hand.
    if ctx.schema_version >= 6
        && str_field(map, "zone") == Some("hand")
        && str_field(map, "then") == Some("discard_all")
    {
        if !targets.is_empty() {
            return Err(err("choose_cards_apnap discard_all requires no targets"));
        }
        let is_controller = match map.get("players") {
            Some(Value::String(s)) => s == "$controller",
            Some(Value::Array(arr)) => arr.len() == 1 && arr[0].as_str() == Some("$controller"),
            _ => false,
        };
        if !is_controller {
            return Err(err("choose_cards_apnap discard_all requires `$controller`"));
        }
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::DiscardAll,
        });
    }

    // Preserve the V5 closed private one-player controller hand discard fast path.
    // On schema v6+, this closed target-independent controller discard may also
    // follow a targeted instruction in the same ability (e.g. Statute of Denial).
    if (targets.is_empty() || ctx.schema_version >= 6)
        && !(ctx.schema_version >= 6 && map.get("count").is_some_and(Value::is_object))
        && exact_keys(
            map,
            &[
                "actor",
                "count",
                "hidden",
                "op",
                "players",
                "predicate",
                "prompt",
                "then",
                "zone",
            ],
        )
        && str_field(map, "actor") == Some("$controller")
        && str_field(map, "zone") == Some("hand")
        && map["hidden"].as_bool() == Some(true)
        && str_field(map, "then") == Some("discard")
        && map["prompt"].is_string()
        && map["players"]
            .as_array()
            .is_some_and(|p| p.len() == 1 && p[0].as_str() == Some("$controller"))
    {
        let count = as_u16(&map["count"]).ok_or_else(|| err("discard count must be u16"))?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            None,
            None,
            None,
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        let hand_only = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        if predicate == hand_only && matches!(count, 1 | 2) {
            return Ok(Operation::SelectFromHand {
                instruction: HandSelection::Discard { count },
            });
        }
    }

    // General V6 lowering to Operation::ChooseCardsApnap.
    if ctx.schema_version < 6 {
        return Err(err("general choose_cards_apnap requires schema version 6+"));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "hidden",
        "prompt",
        "target",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }
    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err(
                "choose_cards_apnap `prompt` must be a non-empty string",
            ));
        }
    }
    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };
    let action = match str_field(map, "then") {
        Some("library_top") => {
            let targeted = map.get("players").and_then(Value::as_array).is_some_and(|players| {
                players.len() == 1 && players[0].as_str() == Some("$target.0")
            }) && str_field(map, "target") == Some("$target.0")
                && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer]);
            let all = str_field(map, "players") == Some("all")
                && !map.contains_key("target")
                && targets.is_empty();
            if !(targeted || all)
                || str_field(map, "op") != Some("choose_cards_apnap")
                || str_field(map, "actor") != Some("$controller")
                || !map.contains_key("prompt")
                || zone != ApnapZone::Hand
                || map.get("hidden").and_then(Value::as_bool) != Some(true)
                || !matches!(map.get("count").and_then(as_u16), Some(1 | 3))
            {
                return Err(err("library top requires a private hand selection by the affected player"));
            }
            ApnapAction::LibraryTop
        }
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };
    let players = match req_field(map, "players")? {
        Value::String(s) if s == "all" => RecipientRef::AllPlayers,
        Value::String(s) if s == "opponents" => RecipientRef::Opponents,
        Value::String(s) if s == "$controller" => RecipientRef::Controller,
        Value::String(s) if s == "$context.target" => {
            let ab = require_ability(ctx)?;
            if matches!(ab.event.as_str(), "resolve" | "activate") {
                return Err(err(
                    "choose_cards_apnap `$context.target` requires a triggered occurrence context",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some("$context.target") {
                    return Err(err(
                        "choose_cards_apnap `target` must match `$context.target`",
                    ));
                }
            }
            RecipientRef::ContextPlayer
        }
        Value::String(s) if s == "$context.defending_player" => {
            let ab = require_ability(ctx)?;
            if !matches!(ab.event.as_str(), "creature.attacks" | "creature.attacks.self")
                    && !(ab.event == "creature.unblocked"
                        && ab.has_capability("trigger.event.unblocked_attacker")
                        && ab.has_capability("trigger.result.fixed_context_player_discard")
                        && ab.has_capability("choice.affected_player.fixed_discard")
                        && zone == ApnapZone::Hand && action == ApnapAction::Discard
                        && map.get("hidden").and_then(Value::as_bool) == Some(true)
                        && map.get("count").and_then(as_u16).is_some_and(|n| matches!(n, 1 | 3))
                        && np_lower_triggers::combat::unblocked::lower_unblocked_subscription(
                            ctx.schema_version, ab,
                        )?.is_some())
                {
                return Err(err(
                    "choose_cards_apnap `$context.defending_player` requires an attack trigger event",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some("$context.defending_player") {
                    return Err(err(
                        "choose_cards_apnap `target` must match `$context.defending_player`",
                    ));
                }
            }
            RecipientRef::DeclaredAttack
        }
        other @ Value::String(s) => {
            let ab = require_ability(ctx)?;
            let recipient = np_lower_layouts::layouts_extra::type_lines::resolve_apnap_player_entry_lossless(
                other,
                &ab.event,
                ctx.schema_version,
            )?;
            if recipient == (RecipientRef::TargetController { slot: 0 }) && targets.len() != 1 {
                return Err(err(
                    "target-controller choose_cards_apnap requires exactly one target",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some(s.as_str()) {
                    return Err(err(format!(
                        "choose_cards_apnap `target` must match `{s}`"
                    )));
                }
            }
            recipient
        }
        Value::Array(arr) if arr.len() == 1 => match arr[0].as_str() {
            Some("all") => RecipientRef::AllPlayers,
            Some("opponents") => RecipientRef::Opponents,
            Some("$controller") => RecipientRef::Controller,
            Some("$context.controller") if targets.is_empty() && !ctx.has_instruction_children()
                && ctx.current_mode.is_none()
                && ctx.current_ability.is_some_and(|ability|
                    np_lower_triggers_core::entry_and_zone::entrant_sacrifice::matches(ctx.schema_version, ability, map)) =>
            {
                RecipientRef::OccurrenceController
            }
            Some("$context.controller") => {
                let ability = require_ability(ctx)?;
                let expected = serde_json::json!({"actor":"$controller","count":1,"op":"choose_cards_apnap","players":["$context.controller"],"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["land"],"types_any":[],"zones":["battlefield"]},"prompt":"Choose the required permanent(s) to return.","then":"return_owner_hand","zone":"battlefield"});
                if ability.event != "land.enter" || ability.active_zone != "battlefield"
                    || !ability.has_coverage("opponent-land-entry-history")
                    || !ability.has_coverage("intervening_condition")
                    || expected.as_object() != Some(map)
                {
                    return Err(err("land return requires the exact entering controller selection"));
                }
                RecipientRef::ContextPlayer
            }
            Some("$context.target") => {
                let ab = require_ability(ctx)?;
                if matches!(ab.event.as_str(), "resolve" | "activate") {
                    return Err(err(
                        "choose_cards_apnap `$context.target` requires a triggered occurrence context",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$context.target") {
                        return Err(err(
                            "choose_cards_apnap `target` must match `$context.target`",
                        ));
                    }
                }
                RecipientRef::ContextPlayer
            }
            Some("$context.defending_player") => {
                let ab = require_ability(ctx)?;
                if !matches!(ab.event.as_str(), "creature.attacks" | "creature.attacks.self")
                    && !(ab.event == "creature.unblocked"
                        && ab.has_capability("trigger.event.unblocked_attacker")
                        && ab.has_capability("trigger.result.fixed_context_player_discard")
                        && ab.has_capability("choice.affected_player.fixed_discard")
                        && zone == ApnapZone::Hand && action == ApnapAction::Discard
                        && map.get("hidden").and_then(Value::as_bool) == Some(true)
                        && map.get("count").and_then(as_u16).is_some_and(|n| matches!(n, 1 | 3))
                        && np_lower_triggers::combat::unblocked::lower_unblocked_subscription(
                            ctx.schema_version, ab,
                        )?.is_some())
                {
                    return Err(err(
                        "choose_cards_apnap `$context.defending_player` requires an attack trigger event",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$context.defending_player") {
                        return Err(err(
                            "choose_cards_apnap `target` must match `$context.defending_player`",
                        ));
                    }
                }
                RecipientRef::DeclaredAttack
            }
            Some("$target.0") => {
                if targets.len() != 1 {
                    return Err(err(
                        "targeted choose_cards_apnap requires exactly one target",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$target.0") {
                        return Err(err("choose_cards_apnap `target` must match `$target.0`"));
                    }
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            other => {
                let ab = require_ability(ctx)?;
                let recipient = np_lower_layouts::layouts_extra::type_lines::resolve_apnap_player_entry_lossless(
                    &arr[0],
                    &ab.event,
                    ctx.schema_version,
                )?;
                if recipient == (RecipientRef::TargetController { slot: 0 }) && targets.len() != 1 {
                    return Err(err(
                        "target-controller choose_cards_apnap requires exactly one target",
                    ));
                }
                if let (Some(t), Some(entry_str)) = (map.get("target"), other) {
                    if t.as_str() != Some(entry_str) {
                        return Err(err(format!(
                            "choose_cards_apnap `target` must match `{entry_str}`"
                        )));
                    }
                }
                recipient
            }
        },
        _ => return Err(err("choose_cards_apnap has unsupported `players` selector")),
    };
    if !matches!(
        players,
        RecipientRef::AnnouncedTarget { slot: 0 } | RecipientRef::TargetController { slot: 0 }
    ) && !targets.is_empty()
    {
        return Err(err("untargeted choose_cards_apnap does not accept targets"));
    }
    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };
    let (count, count_expr, alternative_discard) = {
        let count_val = req_field(map, "count")?;
        if count_val.is_object() {
            match count_val.get("kind").and_then(Value::as_str) {
                Some("cast_x_effect_amount") if ctx.schema_version >= 6 && ctx.instruction_child_depth == 0
                    && ctx.current_mode.is_none() && targets.is_empty()
                    && players == RecipientRef::AllPlayers
                    && matches!((zone,action,hidden), (ApnapZone::Hand,ApnapAction::Discard,true)
                        | (ApnapZone::Battlefield,ApnapAction::Sacrifice,false))
                    && ctx.current_ability.is_some_and(|ability| ability.event == "resolve"
                        && ability.active_zone == "stack" && ability.effects.len() == 4)
                    && ["quantity_expression.declared_effect_amount","resolution.effect_program.announced_player_rounds",
                        "choice.affected_player.fixed_discard","choice.affected_player.fixed_sacrifice"]
                        .iter().all(|cap| ctx.has_capability(cap))
                    && count_val == &serde_json::json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}) =>
                    (1u16, Some(
                        np_card_program::artifacts::quantity::AmountExpr::Captured(
                            np_card_program::artifacts::quantity::BoundAmountRef::AnnouncedX
                        )), None),
                Some("half_quantity") => {
                    let expr =
                        np_lower_queries::quantities::lower_amount(count_val, ctx.schema_version)?;
                    (1u16, Some(expr), None)
                }
                Some("alternative_discard_count") => {
                    let alt = lower_alternative_discard_count(
                        count_val,
                        zone,
                        action,
                        hidden,
                        ctx.schema_version,
                    )?;
                    (1u16, None, Some(alt))
                }
                _ => {
                    let expr = np_lower_queries::quantities::paid_object_activation::lower_verified_paid_object_amount(
                        ctx, count_val,
                    )?;
                    if !np_lower_queries::quantities::paid_object_activation::contains_paid_object_binding(&expr) {
                        return Err(err(
                            "choose_cards_apnap dynamic `count` supports only verified paid-object bindings, half_quantity, or alternative_discard_count",
                        ));
                    }
                    (1u16, Some(expr), None)
                }
            }
        } else {
            let fixed = as_positive_u16(count_val)
                .ok_or_else(|| err("choose_cards_apnap `count` must be a positive u16"))?;
            (fixed, None, None)
        }
    };
    let predicate = lower_object_predicate_ext(
        req_field(map, "predicate")?,
        Some(&[zone.as_zone()]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        count_expr,
        alternative_discard,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

fn lower_alternative_discard_count(
    value: &Value,
    zone: ApnapZone,
    action: ApnapAction,
    hidden: bool,
    schema_version: u16,
) -> LoweringResult<AlternativeDiscardSpec> {
    if schema_version < 6 {
        return Err(err(
            "alternative_discard_count requires schema version 6+",
        ));
    }
    if zone != ApnapZone::Hand || action != ApnapAction::Discard || !hidden {
        return Err(err(
            "alternative_discard_count requires hidden hand discard",
        ));
    }
    let map = value
        .as_object()
        .ok_or_else(|| err("alternative_discard_count must be an object"))?;
    if !exact_keys(
        map,
        &["fallback_count", "kind", "qualifying_queries", "schema_version"],
    ) {
        return Err(err(
            "alternative_discard_count has missing or unexpected fields",
        ));
    }
    if as_u16(&map["schema_version"]) != Some(1) {
        return Err(err("alternative_discard_count requires schema_version 1"));
    }
    let fallback_count = as_positive_u16(&map["fallback_count"]).ok_or_else(|| {
        err("alternative_discard_count `fallback_count` must be a positive u16")
    })?;
    let raw_queries = map["qualifying_queries"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            err("alternative_discard_count requires non-empty `qualifying_queries`")
        })?;
    let mut qualifying_queries = Vec::with_capacity(raw_queries.len());
    for raw in raw_queries {
        qualifying_queries.push(lower_object_predicate_ext(
            raw,
            Some(&[Zone::Hand]),
            None,
            None,
            schema_version,
            true,
            true,
            true,
        )?);
    }
    let spec = AlternativeDiscardSpec {
        fallback_count,
        qualifying_queries,
    };
    spec.validate()
        .map_err(|_| err("alternative_discard_count failed validation"))?;
    Ok(spec)
}

pub fn lower_discard_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("discard_all requires V6 and no targets"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_SPLIT_EVENTS)?;
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("discard_all requires `$controller`"));
    }
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::DiscardAll,
    })
}

/// A collection is one optional private selection and one simultaneous entry batch.
pub fn lower_put_cards_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "player", "selection"])?;
    let ability = require_ability(ctx)?;
    let exhaust_permanents = is_event_zone(ctx,"activate","battlefield")
        && ctx.has_capability("activation.exhaust.once_per_object")
        && map["selection"].get("maximum").is_some_and(Value::is_null);
    if ctx.schema_version < 6
        || !targets.is_empty()
        || str_field(map, "op") != Some("put_cards_from_hand")
        || str_field(map, "player") != Some("$controller")
        || !ability.has_capability("zone.move.private_hand_collection")
        || (!ability.has_capability("zone.move.fixed_private_hand_choice") && !exhaust_permanents)
        || !ability.has_capability("zone.change.destination_replacement")
        || !matches!(
            (ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack")
                | ("activate" | "permanent.enter.self" | "damage.dealt.self" | "saga.chapter.3", "battlefield")
        )
    {
        return Err(err("hand collection requires a V6 untargeted controller effect"));
    }
    let selection = map["selection"].as_object().ok_or_else(|| err("missing hand collection"))?;
    require_exact_keys(selection, &["schema_version", "maximum", "query", "tapped"])?;
    let maximum = match &selection["maximum"] {
        Value::Null => None,
        n => Some(as_positive_u16(n).ok_or_else(|| err("invalid hand collection maximum"))?),
    };
    let predicate = lower_object_predicate_ext(
        &selection["query"], Some(&[Zone::Hand]), None, None, ctx.schema_version, false, false, false,
    )?;
    let expected = |types_all, types_any| ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all,
        types_any,
        ..ObjectPredicate::default()
    };
    let instruction = match (
        as_u16(&selection["schema_version"]),
        maximum,
        req_bool(selection, "tapped")?,
    ) {
        (Some(1), None | Some(2), false)
            if predicate == expected(vec![CardType::Creature], vec![]) =>
        {
            HandSelection::PutCreatures { up_to_two: maximum.is_some() }
        }
        (Some(4), Some(3), true)
            if is_event_zone(ctx, "permanent.enter.self", "battlefield")
                && ctx.has_capability("trigger.etb.draw_three_optional_put_up_to_three_lands_tapped")
                && ctx.has_capability("attachment.aura.typed_restriction")
                && ctx.current_instruction_index == Some(1)
                && matches!(ability.effects.as_slice(), [draw, selection]
                    if *draw == serde_json::json!({"op":"draw","player":"$controller","count":3,"private":true})
                        && selection.as_object() == Some(map))
                && predicate == expected(vec![CardType::Land], vec![]) =>
        {
            HandSelection::PutFilteredCards { predicate, maximum, tapped: true }
        }
        (Some(1), None | Some(2), false)
            if ((maximum.is_none() && is_event_zone(ctx,"activate","battlefield")
                    && ctx.has_capability("activation.exhaust.once_per_object"))
                || (maximum == Some(2) && is_event_zone(ctx,"saga.chapter.3","battlefield")
                    && ctx.has_capability("counter.producer.saga_lore")))
                && ctx.has_capability("attachment.aura.typed_restriction")
                && ability.effects.as_slice() == [Value::Object(map.clone())] =>
        {
            HandSelection::PutFilteredCards { predicate, maximum, tapped: false }
        }
        (Some(1), Some(2), true) if predicate == expected(vec![CardType::Land], vec![]) => {
            HandSelection::PutUpToTwoLandsTapped
        }
        (Some(2), Some(2), false)
            if ability.has_capability("zone.move.private_hand_type_slots")
                && predicate == expected(vec![], vec![CardType::Creature, CardType::Land]) =>
        {
            HandSelection::PutCreatureAndLand
        }
        _ => return Err(err("unsupported hand collection predicate, limit, or entry policy")),
    };
    instruction.validate().map_err(|error| err(error.to_string()))?;
    Ok(Operation::SelectFromHand { instruction })
}

pub fn lower_entry_clash(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
) -> Option<Operation> {
    use np_card_program::artifacts::ClashReward;
    use serde_json::json;
    (ctx.schema_version >= 6 && ability.event == "permanent.enter.self"
        && ability.active_zone == "battlefield" && ability.target_schema.is_none()
        && ability.event_condition.is_none() && ability.trigger_limit.is_none()
        && ability.handlers.is_empty() && ability.modes.is_empty() && ability.cost_schema.is_none()
        && ability.has_coverage("current_ability_fragment_required")
        && ["counter.producer.fixed_effect", "trigger.effect.fixed_event",
            "trigger.entry.opponent_clash_self_counter", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
        && ability.effects.as_slice() == [
            json!({"entry_clash":1,"if_win":"source_counter","op":"choose_cards_apnap","player":"$controller"}),
            json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                "counter":"+1/+1","amount":1}),
        ]).then_some(Operation::Library {
            instruction: LibraryInstruction::Clash { reward: ClashReward::SourcePlusOneCounter },
        })
}


pub fn lower_put_card_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_put_card_from_hand_targeted: LowerOpFallbackFn,
    helper_hooks: &np_lower_inst_helpers::InstHelperHooks,
) -> LoweringResult<Operation> {
    if let Some(operation) = arrival_hand::lower(ctx, map, targets)? {
        return Ok(operation);
    }
    match lower_put_card_from_hand_base(ctx, map, targets, derivatives, helper_hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) if !targets.is_empty() => {
            lower_put_card_from_hand_targeted(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn object_predicate_to_library_card_filter(
    predicate: &ObjectPredicate,
) -> LoweringResult<LibraryCardFilter> {
    let ObjectPredicate {
        zones,
        controller,
        controller_seat,
        owner,
        excluded_controllers,
        types_all,
        types_any,
        types_none,
        kindred,
        token,
        commander,
        tapped,
        combat_state,
        include_phased_out,
        known_to_actor,
        controlled_by_nonowner,
        subtypes_all,
        subtypes_any,
        subtypes_none,
        supertypes_all,
        supertypes_none,
        colors_all,
        colors_any,
        colors_none,
        colorless,
        minimum_color_count,
        keywords_all,
        keywords_none,
        legendary,
        power,
        toughness,
        equal_power_toughness,
        mana_value,
        counter_absence,
        state_predicate,
        any_of,
        exclude_source,
        is_source,
        exclude_attached_object,
        is_source_attached_object,
        damage_history,
        literal_name,
        target_predicate,
    } = predicate;

    if zones != &[Zone::Hand] {
        return Err(err(
            "put_card_from_hand requires a Zone::Hand query",
        ));
    }
    if *controller != ControllerRelation::Any {
        return Err(err(
            "put_card_from_hand does not support controller relation filters",
        ));
    }
    if controller_seat.is_some()
        || owner.is_some()
        || !excluded_controllers.is_empty()
        || !kindred.is_empty()
        || *token == Some(true)
        || commander.is_some()
        || tapped.is_some()
        || combat_state.is_some()
        || *include_phased_out
        || known_to_actor.is_some()
        || *controlled_by_nonowner
        || !subtypes_none.is_empty()
        || !colors_all.is_empty()
        || !colors_none.is_empty()
        || !keywords_none.is_empty()
        || legendary.is_some()
        || power.is_some()
        || toughness.is_some()
        || *equal_power_toughness
        || counter_absence.is_some()
        || state_predicate.is_some()
        || *exclude_source
        || *is_source
        || *exclude_attached_object
        || is_source_attached_object.is_some()
        || damage_history.is_some()
        || target_predicate.is_some()
    {
        return Err(err(
            "put_card_from_hand predicate uses a field not representable by LibraryCardFilter",
        ));
    }

    let mut lowered_any_of = Vec::with_capacity(any_of.len());
    for branch in any_of {
        lowered_any_of.push(object_predicate_to_library_card_filter(branch)?);
    }

    let names = literal_name
        .iter()
        .cloned()
        .collect::<Vec<_>>();

    Ok(LibraryCardFilter {
        types_all: types_all.clone(),
        types_any: types_any.clone(),
        subtypes_all: subtypes_all.clone(),
        subtypes_any: subtypes_any.clone(),
        supertypes_all: supertypes_all.clone(),
        colors_any: colors_any.clone(),
        colorless: *colorless,
        minimum_color_count: *minimum_color_count,
        names,
        mana_value: mana_value.clone(),
        mana_value_at_most_announced_x: false,
        search_rule: None,
        mana_value_equal_discarded_source: false,
        any_of: lowered_any_of,
        excluded_types: types_none.clone(),
        excluded_supertypes: supertypes_none.clone(),
        keywords_all: keywords_all
            .iter()
            .map(|keyword| keyword.label().to_lowercase())
            .collect(),
        keywords_any: Vec::new(),
    })
}

/// Translate only the closed hand-entry envelopes whose entire semantics
/// fit a single optional, private, one-card selection.
fn hand_entry_filter(
    ctx: &LoweringContext<'_>,
    query: &Map<String, Value>,
    helper_hooks: &np_lower_inst_helpers::InstHelperHooks,
) -> LoweringResult<LibraryCardFilter> {
    if ctx.schema_version < 6
        || query.get("schema_version").and_then(Value::as_u64) != Some(1)
        || !ctx.has_capability("zone.move.fixed_private_hand_choice")
        || !ctx.has_capability("zone.change.destination_replacement")
    {
        return Err(err("hand entry requires a typed V6 private choice and replacement handling"));
    }
    let permanent_types = vec![
        CardType::Artifact, CardType::Battle, CardType::Creature,
        CardType::Enchantment, CardType::Land, CardType::Planeswalker,
    ];
    let kind = str_field(query, "kind");
    if kind == Some("cast_x_bounded_hand_permanent") {
        require_exact_keys(query, &["kind", "schema_version", "limit"])?;
        if str_field(query, "limit") != Some("$context.announced_x")
            || !ctx.has_capability("state_query.permanent.mana_value_filter")
        {
            return Err(err("hand entry requires an announced X mana value bound"));
        }
        require_announced_x(ctx, helper_hooks)?;
        return Ok(LibraryCardFilter {
            types_any: permanent_types,
            mana_value_at_most_announced_x: true,
            ..LibraryCardFilter::default()
        });
    }
    require_exact_keys(query, &["kind", "schema_version", "alternatives"])?;
    let alternatives = query["alternatives"].as_array()
        .ok_or_else(|| err("hand entry alternatives must be an array"))?;
    let expected = match kind {
        Some("hand_entry_creature_or_land") => vec![
            LibraryCardFilter { types_all: vec![CardType::Creature], ..Default::default() },
            LibraryCardFilter { types_all: vec![CardType::Land], ..Default::default() },
        ],
        Some("hand_entry_creature_or_spacecraft_distinct_land_counters") => vec![
            LibraryCardFilter { types_all: vec![CardType::Creature], ..Default::default() },
            LibraryCardFilter { subtypes_all: vec!["spacecraft".into()], ..Default::default() },
        ],
        Some("hand_entry_query_union") => vec![
            LibraryCardFilter { types_all: vec![CardType::Artifact], ..Default::default() },
            LibraryCardFilter {
                types_any: permanent_types,
                supertypes_all: vec!["legendary".into()],
                ..Default::default()
            },
            LibraryCardFilter {
                types_all: vec![CardType::Enchantment],
                subtypes_all: vec!["saga".into()],
                ..Default::default()
            },
        ],
        _ => return Err(err("unrepresented hand entry query or additional entry effect")),
    };
    if alternatives.len() != expected.len() {
        return Err(err("hand entry alternative count does not match the typed query"));
    }
    for (branch, filter) in alternatives.iter().zip(&expected) {
        let mut predicate = lower_object_predicate_ext(
            branch, None, None, None, ctx.schema_version, false, false, false,
        )?;
        // ObjectPredicate stores legendary separately; LibraryCardFilter uses supertypes.
        if predicate.legendary == Some(true) {
            predicate.legendary = None;
            predicate.supertypes_all.push("legendary".into());
        }
        let lowered = object_predicate_to_library_card_filter(&predicate)?;
        if &lowered != filter {
            return Err(err("hand entry alternative differs from the typed query"));
        }
    }
    Ok(LibraryCardFilter { any_of: expected, ..Default::default() })
}

fn lower_put_card_from_hand_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    helper_hooks: &np_lower_inst_helpers::InstHelperHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("put_card_from_hand requires V5+ and no targets"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("creature.dies.self", "battlefield"),
            ("permanent.turned_face_up", "battlefield"),
            ("permanent.enter", "battlefield"),
            ("creature.attacks", "battlefield"),
            ("land.played", "battlefield"),
            ("land.enter", "battlefield"),
            ("spell.cast", "battlefield"),
            ("step.begin", "battlefield"),
            ("card.second_draw", "battlefield"),
            ("activate", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    if ctx.schema_version >= 6 && ctx.current_ability.is_some_and(|ability| {
        ability.event == "activate" && ability.active_zone == "graveyard"
            && ability.cost_schema.as_ref().is_some_and(|cost| cost["exile_source"].as_bool() == Some(true))
    }) {
        let ability = require_ability(ctx)?;
        let land = ObjectPredicate {
            zones: vec![Zone::Hand], types_all: vec![CardType::Land], ..Default::default()
        };
        if ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
            || ctx.current_instruction_index != Some(1)
            || !has_all_caps(ctx, &[
                "activation.source_zone_change.fixed", "resolution.effect_program.closed_components",
                "zone.change.destination_replacement", "zone.draw.library_to_hand",
                "zone.move.fixed_private_hand_choice",
            ])
            || !matches!(ability.effects.as_slice(), [draw, entry] if entry.as_object() == Some(map)
                && draw == &serde_json::json!({"op":"draw","count":1,"player":"$controller","private":true}))
            || !exact_keys(map, &["op","player","query","tapped"])
            || str_field(map, "player") != Some("$controller") || map["tapped"].as_bool() != Some(false)
            || lower_object_predicate_ext(&map["query"], None, None, None,
                ctx.schema_version, false, false, false)? != land
        {
            return Err(err("graveyard exile payment needs the exact draw and optional untapped land entry"));
        }
        return Ok(Operation::SelectFromHand { instruction: HandSelection::PutLand });
    }
    if is_linked_exert_result(ctx, helper_hooks.lower_trigger)? {
        if !ctx.has_capability("zone.move.fixed_private_hand_choice")
            || !ctx.has_capability("zone.change.destination_replacement")
            || !exact_keys(map, &["op","query","player","tapped"])
            || map["tapped"].as_bool() != Some(false)
            || lower_object_predicate_ext(&map["query"], None, None, None,
                ctx.schema_version, false, false, false)? != (ObjectPredicate {
                    zones: vec![Zone::Hand], types_all: vec![CardType::Creature],
                    ..Default::default()
                })
        {
            return Err(err("exert hand selection requires an untapped creature from hand"));
        }
    } else if ctx.current_mode.is_some()
        && ctx.current_ability.is_some_and(|ability| {
            ability.has_capability("choice.modal.fixed_nonrepeating")
                && ability.has_capability("zone.move.fixed_private_hand_choice")
                && ability.has_capability("zone.change.destination_replacement")
                && np_lower_triggers_core::tap_mana::is_self_tap_transition(ctx.schema_version, ability, true)
        })
    {
        if !exact_keys(map, &["op", "player", "query", "tapped"]) || map["tapped"].as_bool() != Some(true) {
            return Err(err("modal tap hand entry requires its exact tapped destination"));
        }
    } else {
        require_event_zone_or_v6_damage(ctx, allowed)?;
    }
    if ctx.schema_version >= 6 && str_field(map, "destination") == Some("library_top") {
        require_exact_keys(map, &["op", "player", "destination", "count"])?;
        if str_field(map, "player") != Some("$controller") {
            return Err(err("put_card_from_hand library_top requires `$controller`"));
        }
        let count = as_positive_u16(&map["count"])
            .ok_or_else(|| err("put_card_from_hand library_top count must be positive u16"))?;
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::PutCardToLibraryTop { count },
        });
    }
    require_exact_keys(map, &["op", "player", "query", "tapped"])?;
    let tapped = req_bool(map, "tapped")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand with `tapped: true` requires schema version 6+",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("put_card_from_hand requires the controller's hand"));
    }
    if let Some(query) = map["query"].as_object()
        && matches!(str_field(query, "kind"), Some(
            "hand_entry_query_union" | "hand_entry_creature_or_land" | "cast_x_bounded_hand_permanent"
                | "hand_entry_creature_or_spacecraft_distinct_land_counters"
        ))
    {
        let filter = hand_entry_filter(ctx, query, helper_hooks)?;
        filter.validate().map_err(|e| err(e.to_string()))?;
        if str_field(query, "kind") == Some("hand_entry_creature_or_spacecraft_distinct_land_counters") {
            if tapped || !ctx.current_ability.is_some_and(|a| {
                a.event == "activate" && a.active_zone == "battlefield" && a.effects.len() == 1
            }) || ![
                "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters",
                "counter.placement.quantity_replacement", "counter.producer.distinct_land_hand_entry",
                "quantity_expression.distinct_public_names",
            ].iter().all(|cap| ctx.has_capability(cap)) {
                return Err(err("distinct-land entry requires its untapped private activation"));
            }
            return Ok(Operation::SelectFromHand {
                instruction: HandSelection::PutCreatureOrSpacecraftWithLandCounters,
            });
        }
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::PutCard { filter, tapped },
        });
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        ctx.schema_version >= 6,
    )?;
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if predicate == hand_land {
        return Ok(Operation::SelectFromHand {
            instruction: if tapped {
                HandSelection::PutLandTapped
            } else {
                HandSelection::PutLand
            },
        });
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand requires controller's hand land query",
        ));
    }
    let filter = object_predicate_to_library_card_filter(&predicate)?;
    filter.validate().map_err(|e| err(e.to_string()))?;
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::PutCard { filter, tapped },
    })
}

#[cfg(test)]
mod tests {
    #[test]
    fn clash_lowering_consumes_the_exact_entry_and_counter_pair() {
        use super::*;
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
        use serde_json::json;
        let (record, program) = (CardRecord::default(), CardProgram::default());
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = AbilityIR {
            event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: ["counter.producer.fixed_effect", "trigger.effect.fixed_event",
                "trigger.entry.opponent_clash_self_counter", "trigger.event.normalized_zone_change",
                "trigger.placement.apnap"].into_iter().map(str::to_string).collect(),
            effects: vec![
                json!({"entry_clash":1,"if_win":"source_counter","op":"choose_cards_apnap","player":"$controller"}),
                json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                    "counter":"+1/+1","amount":1}),
            ],
            ..Default::default()
        };
        assert!(matches!(lower_entry_clash(&ctx, &ability),
            Some(Operation::Library { instruction: LibraryInstruction::Clash { .. } })));
        ability.effects[1]["amount"] = json!(2);
        assert!(lower_entry_clash(&ctx, &ability).is_none());
        ability.effects[1]["amount"] = json!(1);
        ability.target_schema = Some(json!({"categories":["player"],"zones":["player"],"count":1}));
        assert!(lower_entry_clash(&ctx, &ability).is_none());
    }

    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn private_order_requires_paid_x_operand_and_exact_actor() {
        let (record, mut program) = make_mill_ctx_data("activate", "battlefield");
        let effect = json!({
            "op": "order_library_top", "player": "$controller", "announced_top_order": 1,
            "count": { "schema_version": 1, "kind": "cast_x_effect_amount", "coefficient": 1 },
        });
        let ability = &mut program.abilities[0];
        ability.effects = vec![effect.clone()];
        ability.capability_dependencies = [
            "activation.announced_x.look_top_x_reorder",
            "activation.mana_cost.announced_x",
            "library.order.fixed_controller",
            "quantity_expression.declared_effect_amount",
        ].map(str::to_string).to_vec();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(lower_order_library_top(&ctx, effect.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_fallback).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::OrderTopByPaidX,
            }});
        let mut wrong = effect;
        wrong["player"] = json!("$target.0");
        assert!(lower_order_library_top(&ctx, wrong.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_fallback).is_err());
        wrong["player"] = json!("$controller");
        wrong["count"]["coefficient"] = json!(2);
        assert!(lower_order_library_top(&ctx, wrong.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_fallback).is_err());
    }

    #[test]
    fn exerted_impulse_requires_the_owned_linked_trigger_and_duration() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event:"permanent.exerted".into(), active_zone:"battlefield".into(),
            capability_dependencies: [
                "combat.attack.exert", "untap.step.exert_player", "trigger.placement.apnap",
                "zone.impulse_access.fixed",
            ].into_iter().map(str::to_owned).collect(),
            effects:vec![serde_json::json!({"op":"fixed_impulse_access","count":2,
                "player":"$controller","duration":"until_end_of_next_turn"})],
            ..Default::default()
        };
        let check = |ability:&AbilityIR| {
            let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_fixed_impulse_access_base(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_trigger)
        };
        assert!(matches!(check(&ability).unwrap(), Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count:2, graveyard_free:false, duration:ImpulseDuration::UntilEndOfNextTurn
            }
        }));
        ability.effects[0]["duration"] = serde_json::json!("until_end_of_turn");
        assert!(check(&ability).is_err());
    }

    #[test]
    fn named_transform_impulse_binds_face_and_next_turn() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "permanent.transforms".into(), active_zone: "battlefield".into(),
            face_id: Some("Changed Face".into()),
            event_condition: Some(json!({"all":[
                {"field":"card","op":"eq","value":"$source.ref"},
                {"field":"transformed_name","op":"eq","value":"Changed Face"}
            ]})),
            capability_dependencies: ["permanent.transform.face_change", "trigger.effect.fixed_event",
                "trigger.event.normalized_public_action", "trigger.placement.apnap", "zone.impulse_access.fixed"]
                .into_iter().map(str::to_owned).collect(),
            effects: vec![json!({"op":"fixed_impulse_access","player":"$controller","count":1,
                "duration":"until_end_of_next_turn"})],
            ..Default::default()
        };
        let check = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_fixed_impulse_access_base(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_trigger)
        };
        assert!(matches!(check(&ability).unwrap(), Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 1, graveyard_free: false, duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        }));
        ability.face_id = Some("Different Face".into());
        assert!(check(&ability).is_err());
    }

    #[test]
    fn class_level_two_selects_one_private_card_and_graveyards_rest() {
        let record = CardRecord { layout: "class".into(), ..Default::default() };
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "permanent.class_level_changed.self".into(), active_zone: "battlefield".into(),
            event_condition: Some(json!({"field":"level","op":"eq","value":2})),
            capability_dependencies: ["permanent.class.fixed_lifecycle", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "library.select.fixed_controller"]
                .into_iter().map(str::to_owned).collect(),
            effects: vec![json!({"op":"fixed_library_selection","player":"$controller","look_count":3,
                "minimum":1,"maximum":1,"predicate_groups":[],"selection_policy":"fixed_any",
                "remainder_destination":"graveyard","remainder_order":"chosen","public_reveal":false,
                "selected_reveal":false})],
            ..Default::default()
        };
        let check = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_fixed_library_selection_base(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![])
        };
        assert!(matches!(check(&ability).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopToHandAndRest {
                    look: 3, take: 1, rest: LibraryRestDestination::Graveyard,
                },
            },
        }));
        ability.event_condition = Some(json!({"field":"level","op":"eq","value":3}));
        assert!(check(&ability).is_err());
    }

    #[test]
    fn combat_impulse_binds_each_exact_player_and_count() {
        use np_card_program::artifacts::CombatImpulse;
        for (version, player, count, cap, mode) in [
            (7, "$context.target", json!(2), "zone.impulse_access.combat_damage_recipient_free",
                CombatImpulse::PlayHitPlayerTopWithoutBaseManaCost { count: 2 }),
            (8, "$context.target", json!(1), "zone.impulse_access.combat_damage_recipient_cast",
                CombatImpulse::CastHitPlayerTop { count: 1 }),
            (20, "$controller", json!("$context.amount"), "trigger.result.self_combat_hit_controller_cast",
                CombatImpulse::CastOwnTopPerDamage),
        ] {
            let (record, mut program) = make_mill_ctx_data("damage.dealt.self", "battlefield");
            program.abilities[0].capability_dependencies = [cap, "zone.impulse_access.fixed",
                "trigger.event.normalized_damage", "zone.change.destination_replacement",
                "zone.impulse_access.declared_count"].map(str::to_string).to_vec();
            let context = LoweringContext::new(&record, &program, 6);
            let context = context.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let mut node = json!({"op":"fixed_impulse_access","player":player,"count":count,
                "duration":"until_end_of_turn","schema_version":version});
            if version == 20 {
                node["combat_player_hit_result"] = json!(cap);
            }
            let lower = |node: &Value| lower_fixed_impulse_access(
                &context, node.as_object().unwrap(), &[], &mut vec![],
             &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap,);
            assert_eq!(lower(&node).unwrap(), Operation::Library {
                instruction: LibraryInstruction::ExileTopForCombatImpulse { mode },
            });
            node["player"] = json!("$target.0");
            assert!(lower(&node).is_err());
        }
    }

    #[test]
    fn shuffled_free_play_requires_the_authored_controller_shuffle() {
        for (event, zone, version, cap) in [
            ("resolve", "stack", 18, "resolution.spell.shuffled_top_free_play"),
            ("activate", "battlefield", 9, "activation.resolution.shuffled_top_free_play"),
        ] {
            let (record, mut program) = make_mill_ctx_data(event, zone);
            let node = json!({"op":"fixed_impulse_access","player":"$controller","count":1,
                "duration":"until_end_of_turn","schema_version":version});
            program.abilities[0].effects = vec![
                json!({"op":"shuffle_controller_library","player":"$controller"}), node.clone(),
            ];
            program.abilities[0].capability_dependencies =
                [cap,"zone.impulse_access.fixed","library.shuffle.fixed_controller"]
                    .map(str::to_string).to_vec();
            let test = |program: &CardProgram| {
                let ctx = LoweringContext::new(&record, program, 6);
                let ctx = ctx.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
                lower_fixed_impulse_access(&ctx,node.as_object().unwrap(),&[],&mut vec![], &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap)
            };
            assert_eq!(test(&program).unwrap(), Operation::Library {
                instruction: LibraryInstruction::ExileTopForFreePlay,
            });
            program.abilities[0].effects[0]["player"] = json!("$target.0");
            assert!(test(&program).is_err());
        }
    }

    #[test]
    fn live_impulse_matches_bound_entry_x_or_attack_history_and_rejects_other_query() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, QueryDomain, TurnMetric};
        for (event, extra_cap, count) in [
            ("permanent.enter.self", "quantity_expression.source_entry_x",
                json!({"coefficient":1,"kind":"source_entry_x_amount","schema_version":1})),
            ("creature.attacks", "quantity_expression.opponents_attacked_this_turn", json!({
                "coefficient":1,"kind":"public_query_effect_amount","schema_version":2,"binding_id":"test-x",
                "quantity":{"kind":"opponents_attacked_this_turn","schema_version":1}
            })),
        ] {
            let (record, mut program) = make_mill_ctx_data(event,"battlefield");
            program.abilities[0].capability_dependencies = [extra_cap,
                "quantity_expression.declared_effect_amount","quantity_expression.public_query_effect_amount",
                "zone.impulse_access.declared_count","zone.impulse_access.fixed"]
                    .map(str::to_string).to_vec();
            let ctx = LoweringContext::new(&record,&program,6);
            let ctx = ctx.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let mut node = json!({"op":"fixed_impulse_access","player":"$controller","count":count,
                "duration":"until_end_of_next_turn","schema_version":2});
            let lower = |node: &Value| lower_fixed_impulse_access(&ctx,node.as_object().unwrap(),&[],&mut vec![], &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap);
            let Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit { amount } } =
                lower(&node).unwrap() else { panic!("expected bound impulse"); };
            if event == "permanent.enter.self" {
                assert_eq!(amount, AmountExpr::Captured(BoundAmountRef::SourceEntryX));
            } else {
                assert!(matches!(amount, AmountExpr::PublicQuery { quantity, .. }
                    if quantity.domain == QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked)));
            }
            node["count"]["coefficient"] = json!(2);
            assert!(lower(&node).is_err());
        }
    }

    #[test]
    fn parley_token_reward_preserves_nonland_basis_and_controller() {
        use np_card_program::artifacts::ParleyReward;
        let mut node = json!({
            "op":"reveal_each_library_top",
            "followup":{"schema_version":1,"instructions":[{"kind":"nonland","effect":{
                "op":"create_token","controller":"$controller","quantity":1,"name":"Elephant Token",
                "characteristics":{"type_line":"Token Creature \u{2014} Elephant","literal_token_name_version":1,
                    "colors":["G"],"power":"3","toughness":"3"}
            }}]}
        });
        let (record, mut program) = make_mill_ctx_data("resolve","stack");
        program.abilities[0].capability_dependencies = vec![
            "library.top.reveal_each_player_result".into(),"zone.draw.library_to_hand".into(),
            "token.creation.fixed_definition".into(),
        ];
        let lower = |node: &Value| {
            let mut program = program.clone();
            program.abilities[0].effects = vec![node.clone()];
            let base = LoweringContext::new(&record,&program,6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let mut tokens = Vec::new();
            let op = parley::lower(&ctx,node.as_object().unwrap(),&[],&mut tokens, crate::test_support::test_fixed_token)?;
            Ok::<_, LoweringError>((op,tokens))
        };
        let (op, tokens) = lower(&node).unwrap();
        assert!(matches!(op,Operation::Library { instruction:LibraryInstruction::Parley {
            reward:ParleyReward::NonlandTokens { token, tapped:false },
        }} if tokens.iter().any(|definition| definition.id == token)));
        node["followup"]["instructions"][0]["effect"]["controller"] = json!("$opponent");
        assert!(lower(&node).is_err());
        node["followup"]["instructions"][0]["effect"]["controller"] = json!("$controller");
        node["followup"]["instructions"][0]["kind"] = json!("land");
        assert!(lower(&node).is_err());
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn occurrence_mill_requires_its_distinct_controller_or_defender_binding() {
        let caps = [
            "resolution.target_controller_information", "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "zone.mill.fixed", "zone.mill.event_recipient",
        ].map(str::to_owned).to_vec();
        for (event, condition, player, count, expected) in [
            ("permanent.untap",json!({"all":[]}),
                json!({"kind":"occurrence_controller_information","schema_version":1}),1,MillPlayer::TapSubjectController),
            ("creature.becomes_blocked",json!({"field":"card","op":"eq","value":"$source.ref"}),
                json!("$context.defending_player"),3,MillPlayer::DefendingPlayer),
        ] {
            let mut effect = json!({"op":"mill","player":player,"count":count});
            let (record, mut program) = make_mill_ctx_data(event,"battlefield");
            program.abilities[0].capability_dependencies = caps.clone();
            program.abilities[0].event_condition = Some(condition);
            let lower = |effect:&Value| {
                let mut program = program.clone();
                program.abilities[0].effects = vec![effect.clone()];
                let base = LoweringContext::new(&record,&program,6);
                let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
                lower_mill(&ctx,effect.as_object().unwrap(),&[],&mut vec![], &crate::test_support::test_mill_search_callbacks())
            };
            assert_eq!(lower(&effect).unwrap(),Operation::Library {
                instruction:LibraryInstruction::Mill { count, player:expected },
            });
            effect["player"] = json!("$target.0");
            assert!(lower(&effect).is_err());
        }
    }

    #[test]
    fn end_step_surveil_requires_the_exact_tapped_subtype_query() {
        let mut node = json!({"op":"surveil","player":"$controller","count":{
            "kind":"public_query_effect_amount","schema_version":1,"coefficient":1,
            "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
                "exclude_attached_object":false,"exclude_source":false,
                "query":{"zones":["battlefield"],"tapped":true,"subtypes_all":["assassin"]}}
        }});
        let (record, mut program) = make_mill_ctx_data("step.begin","battlefield");
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end_step"}
        ]}));
        program.abilities[0].capability_dependencies = vec![
            "library.surveil.fixed_controller".into(),"quantity_expression.public_query_effect_amount".into(),
            "trigger.effect.fixed_event".into(),
        ];
        let lower = |node:&Value| {
            let mut program = program.clone();
            program.abilities[0].effects = vec![node.clone()];
            let base = LoweringContext::new(&record,&program,6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_surveil(&ctx,node.as_object().unwrap(),&[],&mut vec![], crate::test_support::test_noop_fallback)
        };
        assert!(matches!(lower(&node).unwrap(),Operation::Library {
            instruction:LibraryInstruction::SurveilAmount { .. },
        }));
        node["count"]["quantity"]["query"]["tapped"] = json!(false);
        assert!(lower(&node).is_err());
    }

    #[test]
    fn creature_cast_land_window_preserves_private_selection_and_random_bottom() {
        let (record, mut program) = make_mill_ctx_data("spell.cast","battlefield");
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["creature"]}
        ]}));
        program.abilities[0].capability_dependencies = [
            "choice.modal.fixed_nonrepeating","library.select.fixed_controller",
            "library.select.battlefield_controller","trigger.event.normalized_spell_cast",
            "zone.entry.tapped_state",
        ].map(str::to_owned).to_vec();
        let base = LoweringContext::new(&record,&program,6);
        let mut ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        ctx.current_mode = Some(0);
        let mut node = json!({
            "op":"fixed_library_selection","schema_version":3,"player":"$controller",
            "look_count":5,"minimum":0,"maximum":1,
            "predicate_groups":[[{"zones":["library"],"types_any":["land"]}]],
            "mana_value_limit":null,"entry_tapped":true,"selected_destination":"battlefield",
            "selection_policy":"up_to_matching","public_reveal":false,"selected_reveal":false,
            "remainder_destination":"library_bottom","remainder_order":"random"
        });
        let lower = |node:&Value| lower_fixed_library_selection(&ctx,node.as_object().unwrap(),&[],&mut vec![], crate::test_support::test_treasure_token, &crate::test_support::test_top_order_helpers());
        assert!(matches!(lower(&node).unwrap(),Operation::Library {
            instruction:LibraryInstruction::VariableSelection { entry_tapped:true, public_reveal:false,.. }
        }));
        node["remainder_order"] = json!("chosen");
        assert!(lower(&node).is_err());
        node["remainder_order"] = json!("random");
        node["predicate_groups"][0][0]["types_any"] = json!(["creature"]);
        assert!(lower(&node).is_err());
    }

    #[test]
    fn targeted_ranked_sacrifice_preserves_player_and_power_receipt() {
        let mut node = json!({
            "op":"choose_cards_apnap","actor":"$controller","players":["$target.0"],
            "target":"$target.0","count":1,"zone":"battlefield","then":"sacrifice","prompt":"Choose",
            "predicate":{"zones":["battlefield"],"types_all":["creature"]},
            "greatest_power_sacrifice":{"schema_version":2,"gain_life":true},
        });
        let (record, mut program) = make_mill_ctx_data("resolve","stack");
        program.abilities[0].capability_dependencies = [
            "choice.affected_player.fixed_sacrifice","life.change.effect",
            "quantity_expression.public_characteristic_aggregate","target.revalidate_resolution",
            "zone.change.destination_replacement",
        ].map(str::to_owned).to_vec();
        let base = LoweringContext::new(&record,&program,6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let lower = |node:&Value, targets:&[TargetRequirement]| {
            lower_choose_cards_apnap(&ctx,node.as_object().unwrap(),targets,&mut vec![], &crate::test_support::test_choose_apnap_callbacks())
        };
        assert!(matches!(lower(&node,&[TargetRequirement::Player]).unwrap(),
            Operation::ChooseCardsApnap { selection:ApnapSelection {
                players:RecipientRef::AnnouncedTarget {slot:0}, action:ApnapAction::SacrificeGreatestPowerGainLife,..
            }}));
        assert!(lower(&node,&[TargetRequirement::Creature]).is_err());
        node["target"] = json!("$target.1");
        assert!(lower(&node,&[TargetRequirement::Player]).is_err());
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn self_entry_or_attack_mill_holds_required_land_from_the_full_graveyard() {
        let raw = json!({"op":"mill","player":"$controller","count":3,
            "followup":{"kind":"required_owned_land_after_mill","schema_version":1}});
        let (record, mut program) = make_mill_ctx_data("permanent.enter","battlefield");
        let ability = &mut program.abilities[0];
        ability.capability_dependencies = [
            "trigger.effect.fixed_event","trigger.subscription.fixed_multi_event",
            "trigger.event.normalized_public_action","trigger.event.normalized_zone_change",
            "zone.mill.fixed","zone.mill.required_land_from_current_owned_graveyard",
            "zone.reanimate.fixed_target","zone.change.destination_replacement",
        ].map(str::to_owned).to_vec();
        ability.coverage.extend(["current_ability_fragment_required".into(),"multi-event-subscription".into()]);
        ability.effects = vec![raw.clone()];
        let condition = json!({"all":[{"field":"card","op":"eq","value":"$source.ref"}]});
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"permanent.enter","condition":condition},
            {"event":"creature.attacks","condition":condition},
        ]}));
        let lower = |program:&CardProgram| {
            let ctx = LoweringContext::new(&record,program,6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_mill(&ctx,raw.as_object().unwrap(),&[],&mut vec![], &crate::test_support::test_mill_search_callbacks())
        };
        assert!(matches!(lower(&program).unwrap(),Operation::Library {
            instruction:LibraryInstruction::MillAndFollowup { count:3,player:MillPlayer::Controller,
                followup:np_card_program::artifacts::MillFollowup::ReturnFromOwnGraveyard {
                    minimum:1, maximum:1, tapped:true, ..
                }
            }
        }));
        program.abilities[0].event_condition.as_mut().unwrap()["event_subscriptions"][1]["event"] = json!("step.begin");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn revealed_land_entry_or_actual_draw_requires_preceding_scry() {
        let (record, mut program) = make_mill_ctx_data("activate","battlefield");
        let node = json!({"op":"reveal_controller_library_top_for_placement","player":"$controller",
            "schema_version":3,"required_type":"land","entry_optional":false,"fallback":"draw"});
        program.abilities[0].effects = vec![json!({"op":"scry","player":"$controller","count":1}),node.clone()];
        program.abilities[0].capability_dependencies = [
            "library.top.scry_revealed_land_or_draw","library.select.battlefield_controller",
            "library.scry.fixed_controller","zone.draw.library_to_hand",
        ].map(str::to_owned).to_vec();
        let lower = |program:&CardProgram| {
            let ctx = LoweringContext::new(&record,program,6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(1);
            lower_reveal_land_or_hand(&ctx,node.as_object().unwrap(),&[],&mut vec![], |_| false)
        };
        assert_eq!(lower(&program).unwrap(),Operation::Library {instruction:LibraryInstruction::RevealLandTappedOtherwiseDraw});
        program.abilities[0].effects[0]["count"] = json!(2);
        assert!(lower(&program).is_err());
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn revealed_partition_lowering_preserves_search_bounds_and_opponent_target() {
        use np_card_program::artifacts::RevealedSearchPartition;
        for (version, minimum, maximum, partition) in [
            (31,3,3,RevealedSearchPartition::ThreeChooseOneForHand),
            (32,0,4,RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard),
        ] {
            let mut node = json!({"op":"search","public_search_chooser":"$target.0",
                "schema_version":version,"count":{"minimum":minimum,"maximum":maximum},
                "destination":"hand","reveal":true,"selector":{},"shuffle_after":true,"zone":"library"
            });
            let (record, mut program) = make_mill_ctx_data("resolve","stack");
            program.abilities[0].capability_dependencies = [
                "library.search.fixed_counted","library.search.distinct_up_to_four_opponent_split",
                "library.select.public_piles","target.revalidate_resolution","zone.change.destination_replacement",
            ].map(str::to_owned).to_vec();
            let lower = |node:&Value, target| {
                let mut program = program.clone();
                program.abilities[0].effects = vec![node.clone()];
                let ctx = LoweringContext::new(&record,&program,6)
                    .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
                lower_search(&ctx,node.as_object().unwrap(),&[target],&mut Vec::new(), &crate::test_support::test_search_search_callbacks())
            };
            assert_eq!(lower(&node,TargetRequirement::OpponentPlayer).unwrap(),Operation::Library {
                instruction:LibraryInstruction::SearchAndPartition { partition }
            });
            assert!(lower(&node,TargetRequirement::Player).is_err());
            node["count"]["maximum"] = json!(2);
            assert!(lower(&node,TargetRequirement::OpponentPlayer).is_err());
        }
    }

    fn make_mill_ctx_data(event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("mill-card:{event}:front:n1"),
            ability_id: format!("mill-card:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["zone.mill.fixed".to_string()],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "mill-card".to_string(),
            name: "Mill Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "mill-card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line,
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn upkeep_mill_preserves_the_current_event_player_and_hand_count() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let (rec, mut prog) = make_mill_ctx_data("step.begin", "battlefield");
        prog.abilities[0].capability_dependencies.extend([
            "trigger.event.scheduled_player_result".to_string(), "zone.mill.opponent_hand_count".to_string()
        ]);
        let node = json!({"op":"mill","player":"$context.player","upkeep_hand_count_mill":1,
            "count":{"kind":"mill_upkeep_player_current_hand_count","schema_version":1}});
        for step in ["upkeep", "end_step"] {
            prog.abilities[0].event_condition = Some(json!({"all":[{"field":"step","op":"eq","value":step}]}));
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let lower = |v: &Value| lower_mill(&ctx, v.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_mill_search_callbacks());
            if step == "upkeep" {
                assert_eq!(lower(&node).unwrap(), Operation::Library { instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::EventRecipient,
                    amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount),
                }});
            } else {
                assert!(lower(&node).is_err());
            }
            let mut bad = node.clone();
            bad["player"] = json!("$controller");
            assert!(lower(&bad).is_err());
            let mut extra = node.clone();
            extra["followup"] = json!("draw");
            assert!(lower(&extra).is_err());
        }
    }

    #[test]
    fn surveil_query_rejects_historical_attacks_and_unbound_counts() {
        let (record, mut program) = make_mill_ctx_data("creature.attacks", "battlefield");
        program.abilities[0].capability_dependencies = [
            "library.surveil.fixed_controller", "quantity_expression.public_query_effect_amount",
            "quantity_expression.opponents_being_attacked", "quantity_expression.declared_effect_amount",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut node = json!({"op":"surveil","player":"$controller","count":{
            "schema_version":2,"kind":"public_query_effect_amount","coefficient":1,
            "binding_id":"front:quantity:x","quantity":{"kind":"opponents_being_attacked","schema_version":1}
        }});
        let lower = |v: &Value| lower_surveil(&ctx, v.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_noop_fallback);
        assert!(matches!(lower(&node).unwrap(), Operation::Library {
            instruction: LibraryInstruction::SurveilAttackedOpponents
        }));
        node["count"]["binding_id"] = json!("");
        assert!(lower(&node).is_err());
        node["count"]["binding_id"] = json!("front:quantity:x");
        node["count"]["quantity"]["kind"] = json!("opponents_attacked_this_turn");
        assert!(lower(&node).is_err());
    }

    #[test]
    fn lower_mill_base_lowers_fixed_defending_player_and_target_current_controller() {
        let (atk_rec, atk_prog) = make_mill_ctx_data("creature.attacks", "battlefield");
        let atk_base = LoweringContext::new(&atk_rec, &atk_prog, 6);
        let atk_ctx = atk_base
            .for_ability(&atk_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let atk_json = json!({
            "op": "mill",
            "player": "$context.defending_player",
            "count": 3
        });
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill_base(&atk_ctx, atk_json.as_object().unwrap(), &[], &mut derivs, crate::test_support::test_mill_search_callbacks().lower_mill_w8).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::DefendingPlayer,
                },
            }
        );

        let (res_rec, res_prog) = make_mill_ctx_data("resolve", "stack");
        let res_base = LoweringContext::new(&res_rec, &res_prog, 6);
        let res_ctx = res_base
            .for_ability(&res_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        // Non-attack event rejects defending_player in lower_mill_base.
        assert!(lower_mill_base(&res_ctx, atk_json.as_object().unwrap(), &[], &mut derivs, crate::test_support::test_mill_search_callbacks().lower_mill_w8).is_err());

        // Fixed target.current_controller.0 lowers for non-player target at slot 0.
        let tc_json = json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 2
        });
        assert_eq!(
            lower_mill_base(
                &res_ctx,
                tc_json.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
             crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::TargetCurrentController { slot: 0 },
                },
            }
        );
        // Player target is rejected for target.current_controller.0.
        assert!(
            lower_mill_base(
                &res_ctx,
                tc_json.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
             crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
            .is_err()
        );
    }

    #[test]
    fn mill_uses_the_verified_sacrifice_slot_and_bound_player_target() {
        use np_card_program::artifacts::cost::CostSlotId;
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
        let (record, mut program) = make_mill_ctx_data("activate", "battlefield");
        let ability = &mut program.abilities[0];
        ability.capability_dependencies.extend([
            "quantity_expression.scalar_effect_amount".into(),
            "quantity_expression.paid_activation_creature_stat".into(),
        ]);
        ability.cost_schema = Some(json!({"choices":[
            {"k":"sacrifice_one","n":1,"z":"battlefield","q":{
                "controller":"$actor","types_any":["creature"],"zones":["battlefield"]
            }}
        ]}));
        let effect = json!({
            "op":"mill","player":"$target.0",
            "count":{"binding_id":null,"characteristic":"power","coefficient":1,
                "history_fact":null,"kind":"scalar_effect_amount",
                "origin":"paid_activation_creature_stat","schema_version":13}
        });
        let lower = |program: &CardProgram, effect: &Value, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_mill(&ctx, effect.as_object().unwrap(), targets, &mut Vec::new(), &crate::test_support::test_mill_search_callbacks())
        };
        let player = [TargetRequirement::Player];
        assert_eq!(lower(&program, &effect, &player).unwrap(), Operation::Library {
            instruction: LibraryInstruction::MillAmount {
                player:MillPlayer::Target { slot:0 },
                amount:AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot:CostSlotId(0), characteristic:PaidObjectCharacteristic::Power,
                }),
            },
        });
        assert!(lower(&program, &effect, &[TargetRequirement::Creature]).is_err());
        let mut wrong = effect.clone();
        wrong["player"] = json!("$controller");
        assert!(lower(&program, &wrong, &player).is_err());
        let mut wrong = program.clone();
        wrong.abilities[0].cost_schema.as_mut().unwrap()["choices"][0]["n"] = json!(2);
        assert!(lower(&wrong, &effect, &player).is_err());
        let mut wrong = program;
        wrong.abilities[0].event = "resolve".into();
        wrong.abilities[0].active_zone = "stack".into();
        assert!(lower(&wrong, &effect, &player).is_err());
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn lower_mill_base_routes_dynamic_counts_into_w8_inst_mill_draw_life() {
        let (rec, prog) = make_mill_ctx_data("resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let half_down = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "down", "schema_version": 1 }
        });
        let mut half_derivs = Vec::new();
        assert_eq!(
            lower_mill_base(
                &ctx,
                half_down.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut half_derivs,
             crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
            .expect("half_quantity mill lowers"),
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    amount: np_card_program::artifacts::quantity::AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: np_card_program::artifacts::quantity::RoundingMode::Down,
                    },
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );

        let life_count = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "current_controller_life_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let mut life_derivs = Vec::new();
        assert_eq!(
            lower_mill_base(
                &ctx,
                life_count.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut life_derivs,
             crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
            .expect("current_controller_life_effect_amount mill lowers"),
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    amount: np_card_program::artifacts::quantity::AmountExpr::PublicQuery {
                        quantity: np_card_program::artifacts::quantity::QueryQuantity {
                            domain: np_card_program::artifacts::quantity::QueryDomain::ControllerLifeTotal,
                            predicate: np_card_program::artifacts::object_predicate::ObjectPredicate::default(),
                            reduction: np_card_program::artifacts::quantity::QueryReduction::Count,
                        },
                        read: np_card_program::artifacts::quantity::ObjectRead::Current,
                    },
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );

        let dynamic_counts = [
            json!({ "kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power", "coefficient": 1, "schema_version": 1 }),
            json!({ "kind": "public_query_effect_amount", "coefficient": 1, "quantity": { "kind": "count" }, "schema_version": 1 }),
            json!("$context.amount"),
        ];
        for count in dynamic_counts {
            let map = json!({
                "op": "mill",
                "player": "$target.0",
                "count": count
            });
            let mut derivs = Vec::new();
            let err_msg = lower_mill_base(
                &ctx,
                map.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
             crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
            .unwrap_err()
            .to_string();
            assert!(
                err_msg.contains("mill amount lowering failed")
                    || err_msg.contains("requires LibraryInstruction::Mill dynamic/followup extension"),
                "unexpected error for dynamic count {count}: {err_msg}"
            );
        }

        // cast_x_effect_amount lowers directly via w8_inst_mill_draw_life into MillAmount.
        let cast_x = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let mut derivs = Vec::new();
        let lowered = lower_mill_base(
            &ctx,
            cast_x.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
         crate::test_support::test_mill_search_callbacks().lower_mill_w8,)
        .expect("cast_x_effect_amount mill lowers");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount { .. }
            }
        ));

        // Malformed dynamic count fails closed via w8 parser rather than generic u16 error.
        let bad_dyn = json!({
            "op": "mill",
            "player": "$controller",
            "count": { "kind": "unknown_dynamic_kind", "schema_version": 1 }
        });
        let mut derivs = Vec::new();
        let bad_msg = lower_mill_base(&ctx, bad_dyn.as_object().unwrap(), &[], &mut derivs, crate::test_support::test_mill_search_callbacks().lower_mill_w8)
            .unwrap_err()
            .to_string();
        assert!(
            bad_msg.contains("unsupported mill.count.kind"),
            "unexpected error for malformed dynamic count: {bad_msg}"
        );

        // Zero count still returns the existing positive-u16 error.
        let zero = json!({
            "op": "mill",
            "player": "$controller",
            "count": 0
        });
        let zero_msg = lower_mill_base(&ctx, zero.as_object().unwrap(), &[], &mut derivs, crate::test_support::test_mill_search_callbacks().lower_mill_w8)
            .unwrap_err()
            .to_string();
        assert!(zero_msg.contains("mill count must be a positive u16"));

        // Schema v5 does not route dynamic counts into w8 (v6+ gated).
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_dyn = json!({
            "op": "mill",
            "player": "$controller",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let v5_msg = lower_mill_base(&v5_ctx, v5_dyn.as_object().unwrap(), &[], &mut derivs, crate::test_support::test_mill_search_callbacks().lower_mill_w8)
            .unwrap_err()
            .to_string();
        assert!(v5_msg.contains("mill count must be a positive u16"));
    }

    #[test]
    fn upkeep_exile_registers_both_rewards_and_rejects_delayed_settlement() {
        let (rec, mut prog) = make_mill_ctx_data("step.begin", "battlefield");
        prog.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}));
        prog.abilities[0].capability_dependencies = [
            "zone.impulse_access.upkeep_exile_type_tokens", "zone.impulse_access.fixed",
            "token.creation.fixed_definition", "mana.activated.fixed_output", "zone.change.destination_replacement",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut node = json!({"op":"fixed_impulse_access","schema_version":15,"count":2,
            "player":"$controller","duration":"until_end_of_turn"});
        let mut derived = Vec::new();
        let operation = lower_fixed_impulse_access(&ctx, node.as_object().unwrap(), &[], &mut derived, &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap).unwrap();
        assert!(matches!(operation, Operation::ExileTopWithTypeRewards { .. }));
        assert_eq!(derived.len(), 2);
        assert_ne!(derived[0].id, derived[1].id);
        assert_eq!(derived[0].power, Some(3));
        assert_eq!(derived[1].subtypes, vec!["treasure"]);
        node["count"] = json!(3);
        assert!(lower_fixed_impulse_access(&ctx, node.as_object().unwrap(), &[], &mut derived, &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap).is_err());
        node["schema_version"] = json!(13);
        assert!(lower_fixed_impulse_access(&ctx, node.as_object().unwrap(), &[], &mut derived, &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap).is_err());
        assert_eq!(derived.len(), 2);
    }

    #[test]
    fn target_shuffle_and_plain_top_exile_require_exact_event_and_player() {
        let (rec, mut prog) = make_mill_ctx_data("activate", "battlefield");
        prog.abilities[0].capability_dependencies.push("library.shuffle.fixed_target_player".into());
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut shuffle = json!({"op":"shuffle_controller_library", "player":"$target.0",
            "target_library_shuffle_version":1});
        let lower = |v: &Value, targets: &[TargetRequirement]| {
            lower_shuffle_controller_library(&ctx, v.as_object().unwrap(), targets, &mut vec![], crate::test_support::test_noop_fallback)
        };
        assert!(matches!(lower(&shuffle, &[TargetRequirement::Player]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::ShuffleTargetPlayer }));
        assert!(lower(&shuffle, &[]).is_err());
        shuffle["target_library_shuffle_version"] = json!(2);
        assert!(lower(&shuffle, &[TargetRequirement::Player]).is_err());

        for (event, version, subject, count, targets, player) in [
            ("spell.cast", 3, "$target.0", 1, vec![TargetRequirement::OpponentPlayer], MillPlayer::Target { slot: 0 }),
            ("creature.attacks", 4, "$context.defending_player", 20, vec![], MillPlayer::DefendingPlayer),
        ] {
            let (rec, prog) = make_mill_ctx_data(event, "battlefield");
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let mut node = json!({"op":"fixed_impulse_access", "schema_version":version,
                "player":subject, "duration":null, "count":count});
            let lower = |v: &Value| lower_fixed_impulse_access(&ctx, v.as_object().unwrap(), &targets, &mut vec![], &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap);
            assert_eq!(lower(&node).unwrap(), Operation::Library {
                instruction: LibraryInstruction::ExileTop { count, player, face_down: false },
            });
            node["followup"] = json!("cast");
            assert!(lower(&node).is_err());
        }
    }

    #[test]
    fn becomes_blocked_selection_rejects_foreign_hand_and_wrong_sacrifice_type() {
        let (rec, prog) = make_mill_ctx_data("creature.becomes_blocked", "battlefield");
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut node = json!({
            "op":"choose_cards_apnap", "players":["$context.defending_player"], "actor":"$controller",
            "count":1, "zone":"hand", "hidden":true, "then":"discard", "prompt":"Discard a card",
            "predicate":{"zones":["hand"], "controller":null, "owner":null, "types_all":[], "types_any":[],
                "colors_all":[], "colors_any":[], "exclude_ref":null, "excluded_types":[],
                "include_phased_out":false, "keywords_all":[], "known_to_actor":null, "subtypes_all":[],
                "supertypes_all":[], "tapped":null, "token":null}
        });
        let lower = |v: &Value| lower_choose_cards_apnap(&ctx, v.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_choose_apnap_callbacks());
        assert!(matches!(lower(&node).unwrap(), Operation::ChooseCardsApnap {
            selection: ApnapSelection { players: RecipientRef::DeclaredAttack, hidden: true, .. }
        }));
        node["hidden"] = json!(false);
        assert!(lower(&node).is_err());
        node.as_object_mut().unwrap().remove("hidden");
        node["then"] = json!("sacrifice");
        node["zone"] = json!("battlefield");
        node["predicate"]["zones"] = json!(["battlefield"]);
        node["predicate"]["types_all"] = json!(["creature"]);
        assert!(lower(&node).is_err());
        node["predicate"]["types_all"] = json!(["land"]);
        assert!(lower(&node).is_ok());
    }

    #[test]
    fn opponent_exile_requires_an_opponent_and_an_activated_single_card() {
        let (rec, mut prog) = make_mill_ctx_data("activate", "battlefield");
        prog.abilities[0].capability_dependencies.push("zone.exile.fixed_target_opponent_top".into());
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut node = json!({"op":"fixed_impulse_access","player":"$target.0","schema_version":3,
            "duration":"until_end_of_turn","count":1});
        let lower = |v: &Value, target| lower_fixed_impulse_access(
            &ctx, v.as_object().unwrap(), &[target], &mut vec![],
         &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap,);
        assert_eq!(lower(&node, TargetRequirement::OpponentPlayer).unwrap(),
            Operation::Library { instruction: LibraryInstruction::PlayOpponentTopThisTurn });
        assert!(lower(&node, TargetRequirement::Player).is_err());
        node["count"] = json!(2);
        assert!(lower(&node, TargetRequirement::OpponentPlayer).is_err());
    }

    #[test]
    fn impulse_x_binds_only_the_declared_spell_count() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let node = json!({
            "op": "fixed_impulse_access", "player": "$controller", "schema_version": 2,
            "duration": "until_end_of_next_turn",
            "count": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
        });
        for (version, price, declared, allowed) in [
            (6, "{X}{R}", true, true),
            (5, "{X}{R}", true, false),
            (6, "{1}{R}", true, false),
            (6, "{X}{R}", false, false),
        ] {
            let (mut rec, mut prog) = make_mill_ctx_data("resolve", "stack");
            rec.mana_cost = Some(price.into());
            prog.abilities[0].capability_dependencies = vec![
                "zone.impulse_access.declared_count".into(),
                "zone.impulse_access.fixed".into(),
            ];
            if declared {
                prog.abilities[0].capability_dependencies.push(
                    "quantity_expression.declared_effect_amount".into(),
                );
            }
            let base = LoweringContext::new(&rec, &prog, version);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let lower = |value: &Value, targets: &[TargetRequirement]| {
                lower_fixed_impulse_access(&ctx, value.as_object().unwrap(), targets, &mut Vec::new(), &crate::test_support::test_token_callbacks(), crate::test_support::test_noop_trigger, crate::test_support::test_require_library_event_zone, crate::test_support::test_parse_count_or_dynamic_gap)
            };
            let result = lower(&node, &[]);
            if allowed {
                assert_eq!(result.unwrap(), Operation::Library {
                    instruction: LibraryInstruction::ExileAmountAndPermit {
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    },
                });
            } else {
                assert!(result.is_err());
            }
            assert!(lower(&node, &[TargetRequirement::Player]).is_err());
            for pointer in ["/count/coefficient", "/count/schema_version", "/schema_version"] {
                let mut bad = node.clone();
                *bad.pointer_mut(pointer).unwrap() = json!(3);
                assert!(lower(&bad, &[]).is_err());
            }
            let mut extra = node.clone();
            extra["count"]["then"] = json!("damage");
            assert!(lower(&extra, &[]).is_err());
            let mut short = node.clone();
            short["duration"] = json!("until_end_of_turn");
            assert!(lower(&short, &[]).is_err());
        }
    }

    #[test]
    fn reveal_top_placement_checks_event_schema_and_fallback() {
        for (event, version, land, creature) in [
            ("activate", 6, true, true),
            ("permanent.enter.self", 6, true, false),
            ("step.begin", 6, false, false),
            ("activate", 5, false, false),
        ] {
            let (rec, prog) = make_mill_ctx_data(event, "battlefield");
            let base = LoweringContext::new(&rec, &prog, version);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            for (schema, required, fallback, allowed, expected) in [
                (2, "land", "hand", land, LibraryInstruction::RevealLandOrHand),
                (1, "creature", "graveyard", creature, LibraryInstruction::RevealCreatureOrGraveyard),
                (1, "land", "hand", false, LibraryInstruction::RevealLandOrHand),
                (2, "land", "draw", false, LibraryInstruction::RevealLandOrHand),
                (1, "creature", "optional_bottom", false, LibraryInstruction::RevealCreatureOrGraveyard),
            ] {
                let node = json!({
                    "op": "reveal_controller_library_top_for_placement",
                    "player": "$controller",
                    "schema_version": schema,
                    "required_type": required,
                    "entry_optional": false,
                    "fallback": fallback
                });
                let lower = |node: &Value, targets: &[TargetRequirement]| {
                    lower_reveal_land_or_hand(&ctx, node.as_object().unwrap(), targets, &mut Vec::new(), |_| false)
                };
                let result = lower(&node, &[]);
                if allowed {
                    assert_eq!(result.unwrap(), Operation::Library { instruction: expected });
                } else {
                    assert!(result.is_err());
                }
                assert!(lower(&node, &[TargetRequirement::Player]).is_err());
                for (key, value) in [
                    ("entry_optional", json!(true)),
                    ("player", json!("$target.0")),
                    ("then", json!("shuffle")),
                ] {
                    let mut bad = node.clone();
                    bad[key] = value;
                    assert!(lower(&bad, &[]).is_err());
                }
            }
        }
    }

    #[test]
    fn filtered_hand_collection_keeps_permanent_shape_count_and_tap_state() {
        let permanents = ["artifact","battle","creature","enchantment","land","planeswalker"];
        for (event, schema, maximum, tapped, query, additional_cap) in [
            ("activate",1,json!(null),false,json!({"zones":["hand"],"types_any":permanents}),
                "activation.exhaust.once_per_object"),
            ("saga.chapter.3",1,json!(2),false,json!({"zones":["hand"],"types_any":permanents,"excluded_subtypes":["saga"]}),
                "counter.producer.saga_lore"),
            ("permanent.enter.self",4,json!(3),true,json!({"zones":["hand"],"types_all":["land"]}),
                "trigger.etb.draw_three_optional_put_up_to_three_lands_tapped"),
        ] {
            let raw = json!({"op":"put_cards_from_hand","player":"$controller",
                "selection":{"schema_version":schema,"maximum":maximum,"tapped":tapped,"query":query}});
            let (record, mut program) = make_mill_ctx_data(event,"battlefield");
            let index = if tapped {1} else {0};
            program.abilities[0].capability_dependencies = [
                "zone.move.private_hand_collection","zone.move.fixed_private_hand_choice",
                "zone.change.destination_replacement","attachment.aura.typed_restriction",additional_cap
            ].map(str::to_owned).to_vec();
            let lower = |raw:&Value| {
                let mut program = program.clone();
                if tapped {
                    program.abilities[0].effects = vec![json!({"op":"draw","player":"$controller","count":3,"private":true}),raw.clone()];
                } else {
                    program.abilities[0].effects = vec![raw.clone()];
                }
                let ctx = LoweringContext::new(&record,&program,6)
                    .for_ability(&program.abilities[0]).unwrap().for_instruction(index);
                lower_put_cards_from_hand(&ctx,raw.as_object().unwrap(),&[],&mut vec![])
            };
            assert!(matches!(lower(&raw).unwrap(),Operation::SelectFromHand {
                instruction:HandSelection::PutFilteredCards { tapped: actual,.. },
            } if actual == tapped));
            let mut forged = raw;
            forged["selection"]["query"]["zones"] = json!(["graveyard"]);
            assert!(lower(&forged).is_err());
        }
    }

    #[test]
    fn hand_collection_requires_exact_limit_entry_policy_and_type_slots() {
        let (record, mut program) = make_mill_ctx_data("activate", "battlefield");
        program.abilities[0].capability_dependencies = vec![
            "zone.move.private_hand_collection".into(),
            "zone.move.fixed_private_hand_choice".into(),
            "zone.change.destination_replacement".into(),
            "zone.move.private_hand_type_slots".into(),
        ];
        let mut node = json!({
            "op": "put_cards_from_hand", "player": "$controller",
            "selection": {"schema_version": 1, "maximum": null, "tapped": false,
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                    "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null, "subtypes_all": [],
                    "supertypes_all": [], "tapped": null, "token": null,
                    "types_all": ["creature"], "types_any": [], "zones": ["hand"]
                }
            }
        });
        let lower = |program: &CardProgram, version, v: &Value, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, program, version)
                .for_ability(&program.abilities[0]).unwrap();
            lower_put_cards_from_hand(&ctx, v.as_object().unwrap(), targets, &mut Vec::new())
        };
        for (maximum, up_to_two) in [(json!(null), false), (json!(2), true)] {
            node["selection"]["maximum"] = maximum;
            assert_eq!(lower(&program, 6, &node, &[]).unwrap(), Operation::SelectFromHand {
                instruction: HandSelection::PutCreatures { up_to_two },
            });
        }
        assert!(lower(&program, 5, &node, &[]).is_err());
        assert!(lower(&program, 6, &node, &[TargetRequirement::Player]).is_err());
        for (key, value) in [
            ("maximum", json!(0)), ("maximum", json!(3)), ("maximum", json!("2")),
            ("tapped", json!(true)), ("followup", json!("draw")),
        ] {
            let mut bad = node.clone();
            bad["selection"][key] = value;
            assert!(lower(&program, 6, &bad, &[]).is_err());
        }
        node["selection"]["query"]["types_all"] = json!(["land"]);
        node["selection"]["tapped"] = json!(true);
        assert_eq!(lower(&program, 6, &node, &[]).unwrap(), Operation::SelectFromHand {
            instruction: HandSelection::PutUpToTwoLandsTapped,
        });
        node["selection"]["query"]["types_all"] = json!([]);
        node["selection"]["query"]["types_any"] = json!(["creature", "land"]);
        node["selection"]["tapped"] = json!(false);
        assert!(lower(&program, 6, &node, &[]).is_err());
        node["selection"]["schema_version"] = json!(2);
        assert_eq!(lower(&program, 6, &node, &[]).unwrap(), Operation::SelectFromHand {
            instruction: HandSelection::PutCreatureAndLand,
        });
        program.abilities[0].capability_dependencies.pop();
        assert!(lower(&program, 6, &node, &[]).is_err());
    }

    #[test]
    fn linked_exert_scry_and_private_hand_require_live_link() {
        let (record, mut prog) = make_mill_ctx_data("permanent.exerted", "battlefield");
        let scry = json!({"op":"scry","count":1,"player":"$controller"});
        let hand = json!({"op":"put_card_from_hand","player":"$controller","tapped":false,
            "query":{"types_all":["creature"],"zones":["hand"]}});
        prog.abilities[0].capability_dependencies = [
            "combat.attack.exert","untap.step.exert_player","trigger.placement.apnap",
            "library.scry.fixed_controller","zone.move.fixed_private_hand_choice","zone.change.destination_replacement",
        ].into_iter().map(str::to_owned).collect();
        prog.abilities[0].effects = vec![scry.clone(),hand.clone()];
        for valid in [true,false] {
            let link = if valid { prog.abilities[0].key.clone() } else { "wrong-link".into() };
            prog.abilities[0].event_condition = Some(json!({"all":[
                {"field":"card","op":"eq","value":"$source.ref"},
                {"field":"linked_exert_program","op":"eq","value":link}
            ]}));
            let base = LoweringContext::new(&record,&prog,6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(lower_scry_base(&ctx,scry.as_object().unwrap(),&[],&mut vec![], crate::test_support::test_noop_trigger).is_ok(),valid);
            assert_eq!(lower_put_card_from_hand_base(&ctx,hand.as_object().unwrap(),&[],&mut vec![], &crate::test_support::test_helper_hooks()).is_ok(),valid);
        }
    }

    #[test]
    fn private_hand_card_filter_preserves_minimum_number_of_distinct_colors() {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Hand], types_all: vec![CardType::Creature],
            minimum_color_count: Some(2), ..ObjectPredicate::default()
        };
        let filter = object_predicate_to_library_card_filter(&predicate).unwrap();
        assert_eq!(filter.minimum_color_count, Some(2));
        assert!(filter.validate().is_ok());
        assert!(LibraryCardFilter { minimum_color_count: Some(6), ..filter }.validate().is_err());
    }

    #[test]
    fn modal_source_tap_admits_only_optional_controller_hand_land_entering_tapped() {
        let (record, mut program) = make_mill_ctx_data("permanent.tap", "battlefield");
        let ability = &mut program.abilities[0];
        ability.effects.clear();
        ability.target_schema = Some(json!({"modes":{}}));
        ability.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        ability.coverage.push("current_ability_fragment_required".into());
        ability.capability_dependencies = ["choice.modal.fixed_nonrepeating",
            "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement"]
            .map(str::to_owned).to_vec();
        let body = json!({"op":"put_card_from_hand", "player":"$controller", "tapped":true,
            "query":{"zones":["hand"], "types_all":["land"]}});
        let lower = |program: &np_lowering_input::input::CardProgram, body: &Value, mode| {
            let base = LoweringContext::new(&record, program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let mut ctx = ctx.for_instruction(0);
            if mode { ctx.current_mode = Some(0); }
            lower_put_card_from_hand_base(&ctx, body.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_helper_hooks())
        };
        assert_eq!(lower(&program, &body, true).unwrap(), Operation::SelectFromHand {
            instruction: HandSelection::PutLandTapped,
        });
        assert!(lower(&program, &body, false).is_err());
        let mut forged = body.clone();
        forged["tapped"] = json!(false);
        assert!(lower(&program, &forged, true).is_err());
        program.abilities[0].event_condition = Some(json!({"all":[]}));
        assert!(lower(&program, &body, true).is_err());
    }

    #[test]
    fn lower_put_card_from_hand_base_admits_v6_battlefield_triggers() {
        let hand_land_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": ["hand"]
        });

        for event in [
            "permanent.enter",
            "creature.dies.self",
            "permanent.turned_face_up",
            "creature.attacks",
            "land.played",
            "land.enter",
            "spell.cast",
            "step.begin",
            "card.second_draw",
        ] {
            let (rec, prog) = make_mill_ctx_data(event, "battlefield");
            let v6_base = LoweringContext::new(&rec, &prog, 6);
            let v6_ctx = v6_base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);

            for (tapped, expected) in [
                (false, HandSelection::PutLand),
                (true, HandSelection::PutLandTapped),
            ] {
                let node = json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": hand_land_query,
                    "tapped": tapped
                });
                let mut derivs = Vec::new();
                assert_eq!(
                    lower_put_card_from_hand_base(
                        &v6_ctx,
                        node.as_object().unwrap(),
                        &[],
                        &mut derivs,
                     &crate::test_support::test_helper_hooks(),)
                    .unwrap(),
                    Operation::SelectFromHand {
                        instruction: expected
                    },
                    "event {event} tapped={tapped} should lower"
                );
            }

            // Schema v5 remains gated to resolve@stack.
            let v5_base = LoweringContext::new(&rec, &prog, 5);
            let v5_ctx = v5_base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let node = json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": hand_land_query,
                "tapped": false
            });
            let mut derivs = Vec::new();
            assert!(
                lower_put_card_from_hand_base(
                    &v5_ctx,
                    node.as_object().unwrap(),
                    &[],
                    &mut derivs,
                 &crate::test_support::test_helper_hooks(),)
                .is_err(),
                "event {event} must stay rejected under schema v5"
            );
        }

        // Non-land queries and followup shapes remain fail-closed under v6.
        let (rec, prog) = make_mill_ctx_data("step.begin", "battlefield");
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let creature_node = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["hand"]
            },
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &v6_ctx,
                creature_node.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );
        let followup_node = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_land_query,
            "tapped": true,
            "followup": { "kind": "draw_and_repeat" }
        });
        assert!(
            lower_put_card_from_hand_base(
                &v6_ctx,
                followup_node.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .is_err()
        );
    }

    #[test]
    fn distinct_land_hand_entry_requires_both_branches_and_untapped_activation() {
        let (rec, mut prog) = make_mill_ctx_data("activate", "battlefield");
        let mut effect = json!({"op":"put_card_from_hand","player":"$controller","tapped":false,
            "query":{"kind":"hand_entry_creature_or_spacecraft_distinct_land_counters",
                "schema_version":1,"alternatives":[
                    {"zones":["hand"],"types_all":["creature"]},
                    {"zones":["hand"],"subtypes_all":["spacecraft"]}
                ]}});
        prog.abilities[0].effects = vec![effect.clone()];
        prog.abilities[0].capability_dependencies = [
            "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement",
            "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters",
            "counter.placement.quantity_replacement", "counter.producer.distinct_land_hand_entry",
            "quantity_expression.distinct_public_names",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let run = |v: &Value| lower_put_card_from_hand_base(&ctx, v.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_helper_hooks());
        assert!(matches!(run(&effect), Ok(Operation::SelectFromHand {
            instruction: HandSelection::PutCreatureOrSpacecraftWithLandCounters,
        })));
        effect["tapped"] = json!(true);
        assert!(run(&effect).is_err());
        effect["tapped"] = json!(false);
        effect["query"]["alternatives"][1]["subtypes_all"] = json!(["vehicle"]);
        assert!(run(&effect).is_err());
    }

    #[test]
    fn hand_entry_unions_and_announced_x_preserve_all_restrictions() {
        let (mut rec, mut prog) = make_mill_ctx_data("resolve", "stack");
        rec.mana_cost = Some("{X}{G}{U}".into());
        prog.abilities[0].capability_dependencies = vec![
            "zone.move.fixed_private_hand_choice".into(),
            "zone.change.destination_replacement".into(),
            "state_query.permanent.mana_value_filter".into(),
        ];
        let run = |query: Value, version: u16| {
            let base = LoweringContext::new(&rec, &prog, version);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let effect = json!({"op":"put_card_from_hand","player":"$controller","query":query,"tapped":true});
            lower_put_card_from_hand_base(&ctx, effect.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_helper_hooks())
        };
        let historic = json!({"kind":"hand_entry_query_union","schema_version":1,"alternatives":[
            {"zones":["hand"],"types_all":["artifact"]},
            {"zones":["hand"],"supertypes_all":["legendary"],
             "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]},
            {"zones":["hand"],"types_all":["enchantment"],"subtypes_all":["saga"]}
        ]});
        let either = json!({"kind":"hand_entry_creature_or_land","schema_version":1,"alternatives":[
            {"zones":["hand"],"types_all":["creature"]},
            {"zones":["hand"],"types_all":["land"]}
        ]});
        let bounded = json!({"kind":"cast_x_bounded_hand_permanent","schema_version":1,
            "limit":"$context.announced_x"});
        for (query, branches) in [(historic.clone(),3), (either.clone(),2), (bounded.clone(),0)] {
            assert!(run(query.clone(), 5).is_err());
            let Operation::SelectFromHand { instruction: HandSelection::PutCard { filter, tapped: true } }
                = run(query.clone(),6).unwrap() else { panic!("expected private hand choice"); };
            assert_eq!(filter.any_of.len(), branches);
            assert_eq!(filter.mana_value_at_most_announced_x, branches == 0);
            if branches == 0 {
                assert!(filter.types_any.contains(&CardType::Land));
                assert!(!filter.types_any.contains(&CardType::Instant));
            }
            let mut extra = query;
            extra["unknown"] = json!(true);
            assert!(run(extra,6).is_err());
        }
        let mut nonpermanent = historic;
        nonpermanent["alternatives"][1]["types_any"] = json!([]);
        assert!(run(nonpermanent,6).is_err());
        let mut wrong_zone = either;
        wrong_zone["alternatives"][0]["zones"] = json!(["graveyard"]);
        assert!(run(wrong_zone,6).is_err());
        let mut bad_bound = bounded;
        bad_bound["limit"] = json!(4);
        assert!(run(bad_bound,6).is_err());
    }

    #[test]
    fn graveyard_exile_activation_keeps_only_the_exact_optional_land_clause() {
        let node = json!({"op":"put_card_from_hand","player":"$controller","tapped":false,
            "query":{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["land"],"types_any":[],"zones":["hand"]
            }
        });
        let mut ability = np_lowering_input::input::AbilityIR {
            event: "activate".into(), active_zone: "graveyard".into(),
            cost_schema: Some(json!({"exile_source":true})),
            effects: vec![json!({"op":"draw","count":1,"player":"$controller","private":true}), node.clone()],
            capability_dependencies: [
                "activation.source_zone_change.fixed","resolution.effect_program.closed_components",
                "zone.change.destination_replacement","zone.draw.library_to_hand","zone.move.fixed_private_hand_choice",
            ].into_iter().map(str::to_owned).collect(),
            ..Default::default()
        };
        let record = np_lowering_input::input::CardRecord::default();
        let program = np_lowering_input::input::CardProgram::default();
        let lower = |ability: &np_lowering_input::input::AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx.current_instruction_index = Some(1);
            lower_put_card_from_hand_base(&ctx, node.as_object().unwrap(), &[], &mut Vec::new(), &crate::test_support::test_helper_hooks())
        };
        assert_eq!(lower(&ability).unwrap(), Operation::SelectFromHand { instruction: HandSelection::PutLand });
        ability.cost_schema = Some(json!({"exile_source":false}));
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn lower_put_card_from_hand_base_lowers_put_card_filters_and_keeps_land_fast_path() {
        let mut derivs = Vec::new();
        let hand_query = |types_all: Value, subtypes_all: Value| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": subtypes_all,
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": ["hand"]
            })
        };

        // Stoneforge Mystic: equipment card from hand onto battlefield.
        let (sf_rec, sf_prog) = make_mill_ctx_data("activate", "battlefield");
        let sf_base = LoweringContext::new(&sf_rec, &sf_prog, 6);
        let sf_ctx = sf_base
            .for_ability(&sf_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let stoneforge = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["artifact"]), json!(["equipment"])),
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &sf_ctx,
                stoneforge.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Artifact],
                        subtypes_all: vec!["equipment".to_string()],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );

        // Elvish Piper: creature card from hand onto battlefield.
        let piper = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["creature"]), json!([])),
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &sf_ctx,
                piper.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );

        // Elvish Pioneer: land card from hand onto battlefield tapped (preserves PutLandTapped).
        let (ep_rec, ep_prog) = make_mill_ctx_data("permanent.enter.self", "battlefield");
        let ep_base = LoweringContext::new(&ep_rec, &ep_prog, 6);
        let ep_ctx = ep_base
            .for_ability(&ep_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let pioneer = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["land"]), json!([])),
            "tapped": true
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &ep_ctx,
                pioneer.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutLandTapped,
            }
        );

        // Goblin Lackey: permanent_subtype_hand_query lowers into PutCard.
        let (gl_rec, gl_prog) = make_mill_ctx_data("creature.attacks", "battlefield");
        let gl_base = LoweringContext::new(&gl_rec, &gl_prog, 6);
        let gl_ctx = gl_base
            .for_ability(&gl_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let lackey = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": {
                "kind": "permanent_subtype_hand_query",
                "schema_version": 1,
                "subtype": "goblin"
            },
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &gl_ctx,
                lackey.as_object().unwrap(),
                &[],
                &mut derivs,
             &crate::test_support::test_helper_hooks(),)
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_any: vec![
                            CardType::Land,
                            CardType::Creature,
                            CardType::Artifact,
                            CardType::Enchantment,
                            CardType::Planeswalker,
                            CardType::Battle,
                        ],
                        subtypes_any: vec!["goblin".to_string()],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );
    }

    #[test]
    fn private_search_bindings_keep_opponent_and_exile_domains_distinct() {
        let (rec, mut prog) = make_mill_ctx_data("resolve", "stack");
        prog.abilities[0].capability_dependencies = [
            "library.search.opponent_control_and_exile", "library.shuffle.fixed_controller",
            "target.revalidate_resolution", "zone.change.destination_replacement",
            "library.search.fixed_counted", "library.search.restriction.static",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_search(&ctx, node.as_object().unwrap(), targets, &mut Vec::new(), &crate::test_support::test_search_search_callbacks())
        };
        for kind in ["creature", "artifact"] {
            let mut node = json!({"op":"search_opp_lib_onto_bf","search_opp_lib_onto_bf_version":1,
                "search_opp_lib_onto_bf":{"card_type":kind,"controller":"$controller"}});
            assert!(matches!(lower(&node, &[TargetRequirement::OpponentPlayer]).unwrap(),
                Operation::Library { instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchTargetedLibrary {
                        min_count: 0, max_count: 1, actor_is_library_player: false, ..
                    }
                }}
            ));
            assert!(lower(&node, &[TargetRequirement::Player]).is_err());
            node["search_opp_lib_onto_bf"]["controller"] = json!("$target.0");
            assert!(lower(&node, &[TargetRequirement::OpponentPlayer]).is_err());
        }
        for kind in ["land", "nonland"] {
            let mut node = json!({"op":"search_lib_any_number_exile","search_lib_any_number_exile_version":1,
                "search_lib_any_number_exile":{"card_filter":kind,"controller":"$controller"}});
            let Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary { filter, max_count: u16::MAX,
                    exile_free_cast_this_turn: false, .. },
            }} = lower(&node, &[]).unwrap() else { panic!("expected an exile search") };
            assert_eq!(filter.types_all.contains(&CardType::Land), kind == "land");
            assert_eq!(filter.excluded_types.contains(&CardType::Land), kind == "nonland");
            node["followup"] = json!("play");
            assert!(lower(&node, &[]).is_err());
        }
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn target_player_top_search_binds_the_declared_player_and_rejects_extra_operands() {
        let (rec, mut prog) = make_mill_ctx_data("activate", "battlefield");
        prog.abilities[0].capability_dependencies = [
            "library.search.target_player_private_top", "target.revalidate_resolution",
            "activation.boast.fixed_restrictions", "activation.usage.once_per_turn",
        ].into_iter().map(str::to_owned).collect();
        prog.abilities[0].provenance = json!({"template_id":"boast-target-player-private-library-top-search-v1"});
        prog.abilities[0].cost_schema = Some(json!({"boast":true,"activation_limit":"once_per_turn"}));
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut node = json!({"op":"search", "targeted_players":"$targets", "targeted_search_round":2});
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_search(&ctx, node.as_object().unwrap(), targets, &mut Vec::new(), &crate::test_support::test_search_search_callbacks())
        };
        assert!(matches!(lower(&node, &[TargetRequirement::Player]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchTargetedLibrary {
                    min_count: 1, max_count: 1, library_player_slot: Some(0),
                    destination: np_card_program::artifacts::LibrarySearchDestination::LibraryTop,
                    actor_is_library_player: true, reveal: false, name_target_slot: None, ..
                }
            }}
        ));
        assert!(lower(&node, &[TargetRequirement::Creature]).is_err());
        assert!(lower(&node, &[TargetRequirement::Player, TargetRequirement::Player]).is_err());
        node["targeted_search_round"] = json!(1);
        assert!(lower(&node, &[TargetRequirement::Player]).is_err());
        node["targeted_search_round"] = json!(2);
        node["shuffle_after"] = json!(true);
        assert!(lower(&node, &[TargetRequirement::Player]).is_err());
    }

    #[test]
    #[ignore = "requires np-lower-inst-lib-search callback; covered by np-lowering integration suite"]
    fn lower_search_surfaces_search_ext_errors_without_masking_unmatched() {
        let (rec, prog) = make_mill_ctx_data("resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // Sibling land search with unsupported subtype surfaces the real ext error.
        let bad_sibling = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"subtypes_any": ["gate"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        let sibling_err = lower_search(
            &ctx,
            bad_sibling.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
         &crate::test_support::test_search_search_callbacks(),)
        .unwrap_err();
        assert_eq!(
            sibling_err.message,
            "targeted-sibling land search subtype \"gate\" is outside admitted LandSelector variants"
        );

        // Partner-with entry search with wrong/missing target surfaces the real ext error.
        let bad_partner = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library"
        });
        let partner_err = lower_search(
            &ctx,
            bad_partner.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_search_search_callbacks(),)
        .unwrap_err();
        assert_eq!(
            partner_err.message,
            "partner-with entry search requires one player or opponent target and one exact card name"
        );

        // Unmatched shape preserves lower_search_w9's error.
        let unmatched = json!({
            "op": "search",
            "zone": "graveyard",
            "shuffle_after": false
        });
        let unmatched_err = lower_search(
            &ctx,
            unmatched.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_search_search_callbacks(),)
        .unwrap_err();
        assert_eq!(
            unmatched_err.message,
            "search requires untargeted library search with shuffle_after: true"
        );

        // Direct selector check: partner-with wrong-variant error does not mask sibling error.
        let chosen = surface_search_ext_error(
            LoweringError::native("w9 err"),
            LoweringError::native("sibling detail"),
            LoweringError::native("partner wrong variant"),
            |e| e.message == "unmatched search ext",
            |e| e.message == "partner wrong variant",
        );
        assert_eq!(chosen.message, "sibling detail");
    }

    #[test]
    fn crime_library_effects_preserve_actor_and_once_per_turn_scope() {
        for node in [json!({"op":"surveil","count":2,"player":"$controller"}),
                     json!({"op":"mill","count":3,"scope":"controller_opponents"})] {
            let (record, mut program) = make_mill_ctx_data("player.committed_crime", "battlefield");
            let ab = &mut program.abilities[0];
            ab.effects = vec![node.clone()];
            ab.trigger_limit = Some(json!({"kind":"once_per_turn","schema_version":1}));
            ab.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
            ab.capability_dependencies = ["player.action.crime","trigger.event.normalized_public_action",
                "trigger.usage.once_per_turn","library.surveil.fixed_controller","zone.mill.fixed"]
                .into_iter().map(String::from).collect();
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0])
                .unwrap().for_instruction(0);
            let lower = |v:&Value| {
                if v["op"] == "surveil" {
                    lower_surveil_base(&ctx, v.as_object().unwrap(), &[], &mut vec![])
                } else { lower_mill_base(&ctx, v.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_mill_search_callbacks().lower_mill_w8) }
            };
            assert!(matches!(lower(&node).unwrap(), Operation::Library {
                instruction: LibraryInstruction::Surveil { count: 2 }
                    | LibraryInstruction::Mill { count: 3, player: MillPlayer::Opponents }
            }));
            let mut bad = node;
            bad["count"] = json!(4);
            assert!(lower(&bad).is_err());
        }
    }

    #[test]
    fn crime_selection_requires_paid_controller_and_private_graveyard_rest() {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let (record, mut program) = make_mill_ctx_data("player.committed_crime", "battlefield");
        let node = json!({
            "op": "fixed_library_selection", "player": "$controller", "look_count": 2,
            "minimum": 1, "maximum": 1, "predicate_groups": [], "selection_policy": "fixed_any",
            "public_reveal": false, "selected_reveal": false, "remainder_destination": "graveyard",
            "remainder_order": "chosen"
        });
        let ab = &mut program.abilities[0];
        ab.capability_dependencies = ["player.action.crime", "trigger.event.normalized_public_action",
            "library.select.fixed_controller", "effect.choice.optional_fixed_mana_payment"]
            .into_iter().map(String::from).collect();
        ab.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        ab.effects = vec![json!({"op":"offer_optional_mana_payment", "player":"$controller",
            "cost":{"GENERIC":1,"W":0,"B":0,"U":0,"G":0,"R":0,"C":0}, "effects":[node]})];
        let base = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let lower = |branch| lower_fixed_library_selection_base(
            &base.with_instruction_child(branch, 0), node.as_object().unwrap(), &[], &mut Vec::new());
        assert!(matches!(lower(InstructionBranch::Then).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopToHandAndRest {
                    look: 2, take: 1, rest: LibraryRestDestination::Graveyard
                }
            }
        }));
        assert!(lower(InstructionBranch::Else).is_err());
    }

    #[test]
    fn private_top_choices_preserve_visibility_and_unselected_destination() {
        let mut node = json!({
            "op":"fixed_library_selection","schema_version":7,"player":"$controller",
            "look_count":1,"minimum":0,"maximum":1,"selection_policy":"up_to_matching",
            "entry_tapped":true,"public_reveal":false,"selected_reveal":false,
            "selected_destination":"battlefield","remainder_destination":"keep_top","remainder_order":"chosen",
            "predicate_groups":[[{"zones":["library"],"types_all":["land"],"types_any":[],
                "controller":null,"owner":null,"colors_all":[],"colors_any":[],"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null}]]
        });
        let lower = |event: &str, v: &Value| {
            let (rec, prog) = make_mill_ctx_data(event, "battlefield");
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            lower_fixed_library_selection(&ctx, v.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_treasure_token, &crate::test_support::test_top_order_helpers())
        };
        assert!(matches!(lower("creature.attacks", &node).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection { selection: LibrarySelection::TopLandTapped }
        }));
        node["remainder_destination"] = json!("optional_bottom");
        assert!(lower("creature.attacks", &node).is_err());
        node.as_object_mut().unwrap().remove("entry_tapped");
        node["schema_version"] = json!(45);
        node["look_count"] = json!(4);
        node["selected_reveal"] = json!(true);
        node["selected_destination"] = json!("library_top");
        node["remainder_destination"] = json!("library_bottom");
        node["remainder_order"] = json!("random");
        node["predicate_groups"][0][0]["types_all"] = json!([]);
        node["predicate_groups"][0][0]["types_any"] = json!(["creature","land"]);
        assert!(lower("permanent.enter.self", &node).is_ok());
        node["selected_reveal"] = json!(false);
        assert!(lower("permanent.enter.self", &node).is_err());
    }

    #[test]
    fn battlefield_window_admits_exact_private_controller_order() {
        use np_card_program::artifacts::{LibrarySelectionMax, RemainderOrder};
        use np_card_program::artifacts::object_predicate::ManaValueFilter;
        use np_card_program::artifacts::quantity::AmountExpr;
        let mut node = json!({
            "op":"fixed_library_selection","schema_version":3,"player":"$controller",
            "look_count":6,"minimum":0,"maximum":2,"selection_policy":"up_to_matching",
            "selected_destination":"battlefield","entry_tapped":false,
            "public_reveal":false,"selected_reveal":false,
            "remainder_destination":"library_bottom","remainder_order":"chosen",
            "mana_value_limit":{"maximum":3,"schema_version":1},
            "predicate_groups":[[{"zones":["library"],"types_all":[],"types_any":["creature"],
                "controller":null,"owner":null,"colors_all":[],"colors_any":[],"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null}]]
        });
        let lower = |node: &Value, event, zone| {
            let (record, mut program) = make_mill_ctx_data(event, zone);
            program.abilities[0].capability_dependencies = vec![
                "library.select.battlefield_controller".into(),
                "library.select.fixed_controller".into(),
            ];
            program.abilities[0].effects = vec![node.clone()];
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            lower_fixed_library_selection(&ctx, node.as_object().unwrap(), &[], &mut vec![], crate::test_support::test_treasure_token, &crate::test_support::test_top_order_helpers())
        };
        let Operation::Library { instruction: LibraryInstruction::VariableSelection {
            look_count: AmountExpr::Fixed(6), maximum: LibrarySelectionMax::Fixed(2),
            predicate_groups, remainder_order: RemainderOrder::ControllerChosen, ..
        }} = lower(&node, "resolve", "stack").unwrap() else {
            panic!("expected a closed controller-ordered window");
        };
        assert_eq!(predicate_groups[0][0].mana_value, Some(ManaValueFilter::AtMost(3)));
        assert!(lower(&node, "permanent.enter.self", "battlefield").is_err());
        node["public_reveal"] = json!(true);
        assert!(lower(&node, "resolve", "stack").is_err());
    }

    #[test]
    fn battlefield_window_preserves_random_bottom_type_limit_and_visibility() {
        use np_card_program::artifacts::object_predicate::ManaValueFilter;
        use np_card_program::artifacts::quantity::AmountExpr;
        use np_card_program::artifacts::{
            LibrarySelectionMax, RemainderOrder, VariableSelectedDestination, VariableSelectionPolicy,
        };
        let (record, program) = make_mill_ctx_data("permanent.enter.self", "battlefield");
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut node = json!({
            "op": "fixed_library_selection", "schema_version": 3, "player": "$controller",
            "look_count": 5, "maximum": 1, "minimum": 0, "entry_tapped": true,
            "selection_policy": "up_to_matching", "selected_destination": "battlefield",
            "remainder_destination": "library_bottom", "remainder_order": "random",
            "public_reveal": false, "selected_reveal": false, "mana_value_limit": null,
            "predicate_groups": [[{
                "zones": ["library"], "types_any": ["land"], "types_all": [],
                "colorless": null, "colors_all": [], "colors_any": [], "controller": null,
                "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [],
                "include_phased_out": false, "keywords_all": [], "known_to_actor": null,
                "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [],
                "supertypes_all": [], "tapped": null, "token": null
            }]]
        });
        let lower = |v: &Value| lower_fixed_library_selection(&ctx, v.as_object().unwrap(), &[], &mut Vec::new(), crate::test_support::test_treasure_token, &crate::test_support::test_top_order_helpers());
        assert!(matches!(lower(&node).unwrap(), Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(5), maximum: LibrarySelectionMax::Fixed(1),
                selection_policy: VariableSelectionPolicy::UpToMatching,
                selected_destination: VariableSelectedDestination::Battlefield,
                entry_tapped: true, public_reveal: false, remainder_order: RemainderOrder::Random, ..
            }
        }));
        for (key, value) in [
            ("remainder_order", json!("chosen")), ("minimum", json!(1)),
            ("maximum", json!(6)), ("player", json!("$target.0")),
            ("mana_value_limit", json!("controlled_land_count")), ("followup", json!("draw")),
        ] {
            let mut bad = node.clone();
            bad[key] = value;
            assert!(lower(&bad).is_err());
        }
        node["predicate_groups"][0][0]["types_any"] = json!(["instant"]);
        assert!(lower(&node).is_err());
        node["predicate_groups"][0][0]["types_any"] = json!(["creature"]);
        node["predicate_groups"][0][0]["subtypes_any"] = json!(["goblin"]);
        node["selection_policy"] = json!("all_matching");
        node["public_reveal"] = json!(true);
        node["entry_tapped"] = json!(false);
        node["mana_value_limit"] = json!({"schema_version": 1, "maximum": 5});
        assert!(lower(&node).is_err());
        node["maximum"] = json!(5);
        let Operation::Library { instruction: LibraryInstruction::VariableSelection {
            selection_policy: VariableSelectionPolicy::AllMatching, public_reveal: true,
            predicate_groups, ..
        }} = lower(&node).unwrap() else { panic!("expected public matching selection") };
        assert_eq!(predicate_groups[0][0].mana_value, Some(ManaValueFilter::AtMost(5)));
        assert_eq!(predicate_groups[0][0].subtypes_any, vec!["goblin"]);
    }

    #[test]
    fn affected_players_require_the_exact_choice_result_and_zone() {
        let lower = |event: &str, node: &Value, targets: &[TargetRequirement]| {
            let (rec, mut prog) = make_mill_ctx_data(event, if event == "resolve" { "stack" } else { "battlefield" });
            prog.abilities[0].capability_dependencies.push("trigger.result.fixed_context_player_discard".into());
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            lower_choose_cards_apnap(&ctx, node.as_object().unwrap(), targets, &mut vec![], &crate::test_support::test_choose_apnap_callbacks())
        };
        let mut node = json!({
            "op":"choose_cards_apnap","actor":"$controller","players":["$context.target"],
            "count":"$context.amount","zone":"hand","then":"discard","prompt":"Choose cards","hidden":true,
            "predicate":{"zones":["hand"],"types_all":[],"types_any":[],"colors_all":[],"colors_any":[],
                "controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,
                "keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null}
        });
        assert!(matches!(lower("damage.dealt.self", &node, &[]).unwrap(), Operation::ChooseCardsApnap {
            selection: ApnapSelection { players: RecipientRef::ContextPlayer, count_expr: Some(_), hidden: true, .. }
        }));
        assert!(lower("resolve", &node, &[]).is_err());
        node["hidden"] = json!(false);
        assert!(lower("damage.dealt.self", &node, &[]).is_err());
        node.as_object_mut().unwrap().remove("hidden");
        node["players"] = json!("all");
        node["count"] = json!(3);
        node["zone"] = json!("battlefield");
        node["predicate"]["zones"] = json!(["battlefield"]);
        node["then"] = json!("sacrifice");
        node["keep_three_then_sacrifice"] = json!(1);
        assert!(lower("resolve", &node, &[]).is_ok());
        node["predicate"]["types_all"] = json!(["land"]);
        assert!(lower("resolve", &node, &[]).is_err());
        assert!(lower("permanent.enter.self", &node, &[]).is_ok());
        node.as_object_mut().unwrap().remove("keep_three_then_sacrifice");
        node["players"] = json!(["$target.0"]);
        node["target"] = json!("$target.0");
        node["count"] = json!(1);
        node["predicate"]["types_all"] = json!([]);
        node["predicate"]["types_any"] = json!(["creature","planeswalker"]);
        node["opponent_exile_greatest_mv"] = json!({"metric":"mana_value","schema_version":1,"target_opponent_only":true});
        node["then"] = json!("exile");
        assert!(lower("resolve", &node, &[TargetRequirement::Player]).is_err());
        assert!(matches!(lower("resolve", &node, &[TargetRequirement::OpponentPlayer]).unwrap(),
            Operation::ChooseCardsApnap { selection: ApnapSelection {
                action: ApnapAction::ExileGreatestManaValue, ..
            }}
        ));
        node["opponent_exile_greatest_mv"]["metric"] = json!("power");
        assert!(lower("resolve", &node, &[TargetRequirement::OpponentPlayer]).is_err());
    }

    #[test]
    fn object_payment_rejects_mismatched_recipient_price_and_private_scope() {
        let (record, mut program) = make_mill_ctx_data("step.begin", "battlefield");
        program.abilities[0].capability_dependencies.extend([
            "choice.apnap.optional_object_payment_or_life_loss".to_string(),
            "choice.apnap.optional_two_card_discard_or_life_loss".to_string(),
        ]);
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut node = json!({"op":"choose_cards_apnap","actor":"$controller","count":2,
            "players":"opponents","then":"discard","zone":"hand","hidden":true,
            "declined_life_loss":6,"prompt":"Discard two or lose six life",
            "predicate":{"zones":["hand"],"types_all":[],"types_any":[],
                "controller":null,"owner":null,"colors_all":[],"colors_any":[],"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null}});
        let lower = |v: &Value| lower_choose_cards_apnap(&ctx, v.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_choose_apnap_callbacks());
        assert!(lower(&node).is_ok());
        for (key, value) in [("players",json!("all")),("hidden",json!(false)),("count",json!(1))] {
            let mut bad = node.clone();
            bad[key] = value;
            assert!(lower(&bad).is_err());
        }
        node.as_object_mut().unwrap().remove("hidden");
        node["players"] = json!("all");
        node["then"] = json!("sacrifice");
        node["zone"] = json!("battlefield");
        node["count"] = json!(1);
        node["declined_life_loss"] = json!(4);
        node["predicate"]["zones"] = json!(["battlefield"]);
        node["predicate"]["types_all"] = json!(["creature"]);
        assert!(lower(&node).is_err());
        node["predicate"]["token"] = json!(false);
        assert!(lower(&node).is_ok());
    }

    #[test]
    fn sacrifice_life_bindings_reject_crossed_target_relations_and_soldier_output() {
        let (record, mut program) = make_mill_ctx_data("resolve", "stack");
        program.abilities[0].capability_dependencies.push(
            "choice.affected_player.target_sacrifice_toughness_life".into(),
        );
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut node = json!({
            "op":"choose_cards_apnap","actor":"$controller","players":["$target.0"],"target":"$target.0",
            "prompt":"Sacrifice one creature","then":"sacrifice","zone":"battlefield","count":1,
            "target_sacrifice_toughness_life":{"schema_version":1,"recipient":"target","relation":"any"},
            "predicate":{"zones":["battlefield"],"types_all":["creature"],"types_any":[],
                "controller":null,"owner":null,"colors_all":[],"colors_any":[],"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null}
        });
        let lower = |v: &Value, target| lower_choose_cards_apnap(&ctx, v.as_object().unwrap(), &[target], &mut vec![], &crate::test_support::test_choose_apnap_callbacks());
        assert!(matches!(lower(&node, TargetRequirement::Player).unwrap(), Operation::ChooseCardsApnap {
            selection: ApnapSelection { action: ApnapAction::SacrificeForLife { target_gains: true, .. }, .. }
        }));
        node["target_sacrifice_toughness_life"]["recipient"] = json!("controller");
        assert!(lower(&node, TargetRequirement::Player).is_ok());
        assert!(lower(&node, TargetRequirement::OpponentPlayer).is_err());
        node["target_sacrifice_toughness_life"]["relation"] = json!("opponent");
        assert!(lower(&node, TargetRequirement::OpponentPlayer).is_ok());
        node["target_sacrifice_toughness_life"]["recipient"] = json!("soldiers");
        assert!(lower(&node, TargetRequirement::OpponentPlayer).is_err());
    }

    #[test]
    fn ranked_sacrifice_preserves_metric_filter_and_life_condition() {
        let (record, program) = make_mill_ctx_data("resolve", "stack");
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut node = json!({
            "op": "choose_cards_apnap", "actor": "$controller", "players": "opponents",
            "then": "sacrifice", "zone": "battlefield", "count": 1, "prompt": "Choose one.",
            "greatest_power_sacrifice": {"schema_version": 1, "lost_life_only": true},
            "predicate": {
                "zones": ["battlefield"], "types_all": ["creature"], "types_any": [],
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [],
                "supertypes_all": [], "tapped": null, "token": null
            }
        });
        let lower = |v: &Value| lower_choose_cards_apnap(&ctx, v.as_object().unwrap(), &[], &mut Vec::new(), &crate::test_support::test_choose_apnap_callbacks());
        assert!(matches!(lower(&node).unwrap(), Operation::ChooseCardsApnap {
            selection: ApnapSelection { action: ApnapAction::SacrificeGreatestPower { lost_life_only: true }, .. }
        }));
        node["greatest_power_sacrifice"] = json!({"schema_version": 3, "metric": "mana_value"});
        assert!(lower(&node).is_err());
        node["predicate"]["types_all"] = json!([]);
        node["predicate"]["types_any"] = json!(["creature", "planeswalker"]);
        assert!(matches!(lower(&node).unwrap(), Operation::ChooseCardsApnap {
            selection: ApnapSelection { action: ApnapAction::SacrificeGreatestManaValue, .. }
        }));
        node["greatest_power_sacrifice"]["gain_life"] = json!(true);
        assert!(lower(&node).is_err());
    }

    #[test]
    fn defending_player_discard_accepts_only_sealed_unblocked_attackers() {
        let (record, mut program) = make_mill_ctx_data("creature.unblocked", "battlefield");
        let ability = &mut program.abilities[0];
        ability.capability_dependencies = vec![
            "trigger.event.unblocked_attacker".into(),
            "trigger.result.fixed_context_player_discard".into(),
            "choice.affected_player.fixed_discard".into(),
        ];
        ability.event_condition = Some(json!({"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
        ]}));
        let effect = json!({"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": ["$context.defending_player"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"});
        let run = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_choose_cards_apnap(&ctx, effect.as_object().unwrap(), &[], &mut vec![], &crate::test_support::test_choose_apnap_callbacks())
        };
        assert!(matches!(run(&program), Ok(Operation::ChooseCardsApnap { selection })
            if selection.players == RecipientRef::DeclaredAttack && selection.hidden));
        program.abilities[0].event_condition = None;
        assert!(run(&program).is_err());
    }

    #[test]
    fn apnap_library_top_requires_exact_private_hand_and_player_binding() {
        let (record, program) = make_mill_ctx_data("resolve", "stack");
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut node = json!({
            "op": "choose_cards_apnap", "actor": "$controller", "players": ["$target.0"],
            "target": "$target.0", "then": "library_top", "zone": "hand", "count": 3,
            "hidden": true, "prompt": "Choose cards, top first.", "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"]
            }
        });
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_choose_cards_apnap(&ctx, node.as_object().unwrap(), targets, &mut Vec::new(), &crate::test_support::test_choose_apnap_callbacks())
        };
        assert!(matches!(
            lower(&node, &[TargetRequirement::Player]).unwrap(),
            Operation::ChooseCardsApnap { selection: ApnapSelection {
                action: ApnapAction::LibraryTop, count: 3, hidden: true, ..
            }}
        ));
        assert!(lower(&node, &[]).is_err());
        for (key, value) in [
            ("hidden", json!(false)),
            ("target", json!("$target.1")),
            ("count", json!(2)),
            ("after", json!("discard")),
        ] {
            let mut bad = node.clone();
            bad[key] = value;
            assert!(lower(&bad, &[TargetRequirement::Player]).is_err());
        }
        node["players"] = json!("all");
        node["count"] = json!(1);
        node.as_object_mut().unwrap().remove("target");
        assert!(lower(&node, &[]).is_ok());
        node["predicate"]["types_all"] = json!(["creature"]);
        assert!(lower(&node, &[]).is_err());
    }

    #[test]
    fn lower_choose_cards_apnap_lowers_alternative_discard_and_felothar_shapes() {
        use np_card_program::artifacts::Keyword;
        use np_card_program::artifacts::cost::CostSlotId;
        use np_card_program::artifacts::quantity::{
            AmountExpr, BoundAmountRef, PaidObjectCharacteristic,
        };

        let (record, program) = make_mill_ctx_data("permanent.enter.self", "battlefield");
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let hand_pred = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["hand"]
        });

        // Steamcore Scholar shape: instant OR sorcery OR creature with flying.
        let scholar = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [
                    { "types_any": ["instant"], "token": false, "zones": ["hand"] },
                    { "types_any": ["sorcery"], "token": false, "zones": ["hand"] },
                    { "keywords_all": ["flying"], "types_any": ["creature"], "token": false, "zones": ["hand"] }
                ],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection } = lower_choose_cards_apnap(
            &ctx,
            scholar.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_choose_apnap_callbacks(),)
        .expect("Steamcore Scholar alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        let alt = selection.alternative_discard.expect("alternative_discard set");
        assert_eq!(alt.fallback_count, 2);
        assert_eq!(alt.qualifying_queries.len(), 3);
        assert_eq!(alt.qualifying_queries[2].keywords_all, vec![Keyword::Flying]);
        assert_eq!(alt.qualifying_queries[2].token, Some(false));

        for hidden in [json!(false), json!("true")] {
            let mut bad = scholar.clone();
            bad["hidden"] = hidden;
            assert!(
                lower_choose_cards_apnap(&ctx, bad.as_object().unwrap(), &[], &mut derivs, &crate::test_support::test_choose_apnap_callbacks()).is_err()
            );
        }

        // Arm-Mounted Anchor shape: subtype pirate with nullable/empty fields.
        let anchor = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": ["pirate"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": false,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["hand"]
                }],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: anchor_sel } = lower_choose_cards_apnap(
            &ctx,
            anchor.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_choose_apnap_callbacks(),)
        .expect("Arm-Mounted Anchor alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        assert_eq!(
            anchor_sel.alternative_discard.unwrap().qualifying_queries[0].subtypes_any,
            vec!["pirate".to_string()]
        );

        // Thirst for Discovery shape: basic land.
        let discovery = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{
                    "supertypes_all": ["basic"],
                    "types_any": ["land"],
                    "token": false,
                    "zones": ["hand"]
                }],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: disc_sel } = lower_choose_cards_apnap(
            &ctx,
            discovery.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_choose_apnap_callbacks(),)
        .expect("Thirst for Discovery alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        assert_eq!(
            disc_sel.alternative_discard.unwrap().qualifying_queries[0].supertypes_all,
            vec!["basic".to_string()]
        );

        // Schema v5 rejects alternative_discard_count.
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(lower_choose_cards_apnap(
            &ctx_v5,
            scholar.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_choose_apnap_callbacks(),)
        .is_err());

        // Malformed alternative_discard_count fails closed.
        for bad_count in [
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 2
            }),
            json!({
                "fallback_count": 0,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 1
            }),
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [],
                "schema_version": 1
            }),
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 1,
                "extra": true
            }),
        ] {
            let mut bad = scholar.clone();
            bad["count"] = bad_count;
            assert!(lower_choose_cards_apnap(&ctx, bad.as_object().unwrap(), &[], &mut derivs, &crate::test_support::test_choose_apnap_callbacks()).is_err());
        }

        // Felothar the Steadfast shape: dynamic paid_activation_creature_stat falls
        // through the V5 closed fast path on schema v6+.
        let mut act_program = program.clone();
        act_program.abilities[0].event = "activate".to_string();
        act_program.abilities[0].cost_schema = Some(json!({
            "choices": [{
                "k": "sacrifice_one",
                "n": 1,
                "other": 1,
                "q": {
                    "controller": "$actor",
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                },
                "z": "battlefield"
            }]
        }));
        let act_ctx = LoweringContext::new(&record, &act_program, 6)
            .for_ability(&act_program.abilities[0])
            .unwrap();
        let felothar = json!({
            "actor": "$controller",
            "count": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "paid_activation_creature_stat",
                "schema_version": 13
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: fel_sel } = lower_choose_cards_apnap(
            &act_ctx,
            felothar.as_object().unwrap(),
            &[],
            &mut derivs,
         &crate::test_support::test_choose_apnap_callbacks(),)
        .expect("Felothar dynamic discard count lowers on v6") else {
            panic!("expected ChooseCardsApnap");
        };
        assert!(fel_sel.alternative_discard.is_none());
        assert_eq!(fel_sel.count, 1);
        assert_eq!(
            fel_sel.count_expr,
            Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Power,
            }))
        );
    }
}
