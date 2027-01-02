#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::*;

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::ManaColor;

    let ability = require_ability(ctx)?;
    let condition = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]});
    if !exact_payment_frame(ctx, map)
        || !targets.is_empty()
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || ability.event_condition.as_ref() != Some(&condition)
        || !has_all_caps(ctx, &[
            "counter.producer.cumulative_upkeep_alternative_mana",
            "counter.producer.fixed_player_effect",
            "trigger.source.fixed_maintenance",
            "zone.change.destination_replacement",
        ])
    {
        return Err(err("alternative upkeep requires its exact battlefield controller upkeep trigger"));
    }
    let price = map.get("alternative_mana_price").and_then(Value::as_object)
        .ok_or_else(|| err("alternative upkeep missing its two colors"))?;
    let colors = req_array(price, "colors")?;
    let [left, right] = colors.as_slice() else {
        return Err(err("alternative upkeep requires exactly two colors"));
    };
    let color = |value: &Value| match value.as_str() {
        Some("W") => Ok(ManaColor::White),
        Some("U") => Ok(ManaColor::Blue),
        Some("B") => Ok(ManaColor::Black),
        Some("R") => Ok(ManaColor::Red),
        Some("G") => Ok(ManaColor::Green),
        _ => Err(err("alternative upkeep requires colored mana")),
    };
    let closed = serde_json::json!({"op":"offer_optional_mana_payment","player":"$controller",
        "schema_version":9,"source":"$source.zone_object",
        "alternative_mana_price":{"colors":[left,right],"schema_version":1}});
    if closed.as_object() != Some(map) {
        return Err(err("unexpected alternative upkeep price operands"));
    }
    let left_symbol = left.as_str().ok_or_else(|| err("invalid first upkeep color"))?;
    let right_symbol = right.as_str().ok_or_else(|| err("invalid second upkeep color"))?;
    let expected_line = format!("Cumulative upkeep {{{left_symbol}}} or {{{right_symbol}}}");
    let printed_line = ctx.face.and_then(|face| {
        ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index as usize))
    }).map(|line| line.split_once(" (").map_or(line, |(clause, _)| clause));
    if !ctx.is_current_face(ability) || printed_line != Some(expected_line.as_str()) {
        return Err(err("alternative upkeep price differs from its printed face"));
    }
    let mut colors = [color(left)?, color(right)?];
    colors.sort();
    let op = Operation::CumulativeUpkeepHybrid { colors };
    op.validate().map_err(|error| err(error.to_string()))?;
    Ok(op)
}
