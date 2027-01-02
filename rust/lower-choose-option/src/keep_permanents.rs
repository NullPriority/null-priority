//! APNAP keep-by-power selection and simultaneous sacrifice of the complement.
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};
use np_card_program::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TokenDefinition,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, is_spell_source};

pub fn lower_keep_creatures_by_power(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
        || !ctx.has_capability("sacrifice.mass.each_player_keep_total_power_limit")
        || !ctx.has_capability("choice.affected_player.fixed_sacrifice")
        || !ctx.has_capability("zone.change.destination_replacement")
        || serde_json::json!({
            "op":"slaughter_the_strong_keep_power", "power_limit":4,
            "schema_version":1, "player":"$controller"
        }).as_object() != Some(map)
    {
        return Err(err("unsupported bounded-power sacrifice shape"));
    }
    let selection = ApnapSelection {
        players: RecipientRef::AllPlayers,
        zone: ApnapZone::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            ..Default::default()
        },
        count: 1, count_expr: None, minimum: Some(0), alternative_discard: None,
        hidden: false,
        action: ApnapAction::KeepCreaturesByPower { limit: 4 },
    };
    selection.validate().map_err(|e| err(e.to_string()))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

pub fn lower_keep_permanents_by_type(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{KeepChoiceActor, KeepPermanentTypes};
    let fail = || err("keep-by-type needs an exact self-choice spell, entry trigger or loyalty ability");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.schema_version < 6 || !targets.is_empty() || !ability.modes.is_empty()
        || !["choice.affected_player.fixed_sacrifice", "choice.affected_player.keep_by_permanent_type",
            "zone.change.destination_replacement"].iter().all(|cap| ctx.has_capability(cap))
        || map.keys().any(|key| !matches!(key.as_str(),
            "op" | "player" | "mode" | "schema_version" | "paid_br_keep_chooser_v1"))
        || map.get("op").and_then(Value::as_str) != Some("choose_permanents_to_keep_by_type")
        || map.get("player").and_then(Value::as_str) != Some("$controller")
    {
        return Err(fail());
    }
    let paid_variant = map.get("paid_br_keep_chooser_v1");
    let mode = match (
        map.get("mode").and_then(Value::as_str),
        map.get("schema_version").and_then(Value::as_u64),
        ability.event.as_str(), ability.active_zone.as_str(),
    ) {
        (Some("nonland_self_choice"), Some(1), "permanent.enter.self", "battlefield")
            if ability.has_capability("trigger.event.normalized_zone_change") =>
            KeepPermanentTypes::FourNonlandTypes,
        (Some("nonland_self_choice"), Some(1), "resolve", "stack") =>
            KeepPermanentTypes::FourNonlandTypes,
        (Some("nonland_controller_choice"), Some(1), "resolve", "stack") =>
            KeepPermanentTypes::FourTypesKeepLands,
        (Some("land_self_choice"), Some(1), "resolve", "stack") =>
            KeepPermanentTypes::ArtifactCreatureEnchantmentLand,
        (Some("opponent_all_types_choice"), Some(2), "activate", "battlefield")
            if ability.has_capability("choice.affected_player.opponent_keep_each_permanent_type") =>
            KeepPermanentTypes::AllPermanentTypes,
        (Some("creature_or_planeswalker_self_choice"), Some(3), "resolve", "stack") =>
            KeepPermanentTypes::OneCreatureOrPlaneswalker,
        _ => return Err(fail()),
    };
    let chooser = match (
        map.get("mode").and_then(Value::as_str), ability.event.as_str(), paid_variant,
    ) {
        (Some("nonland_controller_choice"), "resolve", None) => KeepChoiceActor::Controller,
        (Some("nonland_self_choice"), "resolve", Some(version))
            if version.as_u64() == Some(1)
                && ctx.has_capability("casting.payment.mana_unit_counts")
                && ctx.has_capability("choice.affected_player.mythos_paid_colors_keep_by_type") =>
            KeepChoiceActor::ControllerIfBlackAndRedSpent,
        (Some("nonland_self_choice"), "resolve", _) | (_, _, Some(_)) => return Err(fail()),
        _ => KeepChoiceActor::AffectedPlayer,
    };
    let selection = ApnapSelection {
        players: if mode == KeepPermanentTypes::AllPermanentTypes {
            RecipientRef::Opponents
        } else {
            RecipientRef::AllPlayers
        },
        zone: ApnapZone::Battlefield,
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
        count: 1, count_expr: None, minimum: None, alternative_discard: None,
        hidden: false, action: ApnapAction::KeepByType { mode, chooser },
    };
    selection.validate().map_err(|e| err(e.to_string()))?;
    Ok(Operation::ChooseCardsApnap { selection })
}
