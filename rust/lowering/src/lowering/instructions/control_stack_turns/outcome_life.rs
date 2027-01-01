//! Outcome, upkeep, APNAP, and non-instruction gap handlers split from `w7_inst_life.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

pub(crate) fn lower_cumulative_upkeep_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let condition = serde_json::json!({"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "upkeep"}
    ]});
    let valid_ability = ctx.current_ability.is_some_and(|ability| {
        ability.event == "step.begin"
            && ability.active_zone == "battlefield"
            && ability.event_condition.as_ref() == Some(&condition)
            && ability.effects.len() == 1
            && ability.effects[0].as_object() == Some(map)
    });
    if ctx.schema_version < 6
        || !valid_ability
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || !ctx.has_capability("counter.producer.cumulative_upkeep_fixed_life")
        || map.len() != 4
        || req_str(map, "op", "cumulative_upkeep_life")? != "cumulative_upkeep_life"
        || req_str(map, "player", "cumulative_upkeep_life")? != "$controller"
        || req_str(map, "source", "cumulative_upkeep_life")? != "$source"
    {
        return Err(err("cumulative upkeep life requires a closed controller upkeep trigger"));
    }
    let life_per_counter = map.get("life_per_counter")
        .and_then(Value::as_u64)
        .and_then(|life| u16::try_from(life).ok())
        .filter(|life| *life > 0)
        .ok_or_else(|| err("cumulative upkeep life price must be a positive integer"))?;
    Ok(Operation::CumulativeUpkeepLife { life_per_counter })
}

pub(crate) fn lower_choose_cards_apnap_declined_life_loss_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("declined_life_loss") {
        return Err(err(
            "choose_cards_apnap_declined_life_loss_gap_w7 called without `declined_life_loss`",
        ));
    }
    Err(err(
        "choose_cards_apnap has unsupported field `declined_life_loss`: requires `ApnapSelection` declined-life-loss variant (10 corpus occ)",
    ))
}

pub(crate) fn lower_lose_game(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let admitted_source = ctx.current_ability.is_some_and(|ability|
        ability.event == "activate" && ability.active_zone == "battlefield"
        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map)));
    if ctx.schema_version < 6 || !admitted_source || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !ctx.has_capability("game.loss.effect") || !ctx.has_capability("target.revalidate_resolution")
        || !matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
        || map.len() != 2 || req_str(map, "op", "lose_game")? != "lose_game"
        || req_str(map, "player", "lose_game")? != "$target.0"
    {
        return Err(err("lose_game requires one announced player on a closed activation"));
    }
    Ok(Operation::LoseTargetPlayer)
}

/// Returns the canonical gap diagnostic for non-instruction items in `w7_inst_life.json`.
pub(crate) fn classify_w7_inst_life_non_instruction_gap(key: &str) -> Option<&'static str> {
    match key {
        "web-slinging" => Some(
            "lifecycle kind `web-slinging` has no `CastPermission` variant in `artifacts/cast_permissions.rs`",
        ),
        "controller_life_above_starting" => {
            Some("unrepresented turn-history/public-state metric `controller_life_above_starting`")
        }
        "controller_life_at_most" => Some(
            "upkeep intervening condition `controller_life_at_most` requires a new `events::InterveningCondition` variant",
        ),
        "controller_life_at_least" => Some(
            "upkeep intervening condition `controller_life_at_least` requires a new `events::InterveningCondition` variant",
        ),
        "life" => Some("unrepresented public quantity scope `life`"),
        _ => None,
    }
}
