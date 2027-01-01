use super::*;
use _np_rules_native::game::artifacts::instruction::UpkeepUnitCost;

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let condition = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]});
    if !exact_payment_frame(ctx, map) || !targets.is_empty() || ability.target_schema.is_some()
        || !is_event_zone(ctx, "step.begin", "battlefield") || !ctx.is_current_face(ability)
        || ability.event_condition.as_ref() != Some(&condition)
        || !has_all_caps(ctx, &["counter.producer.fixed_player_effect",
            "trigger.source.fixed_maintenance", "zone.change.destination_replacement"])
    {
        return Err(err("repeated upkeep requires the exact controller upkeep source"));
    }
    use UpkeepUnitCost::*;
    let counter = |name, recipient| serde_json::json!({"op":"offer_optional_mana_payment",
        "player":"$controller","schema_version":8,"source":"$source.zone_object",
        "counter_payment":{"counter_name":name,"recipient_scope":recipient,"schema_version":1}});
    let life = serde_json::json!({"op":"offer_optional_mana_payment",
        "player":"$controller","schema_version":10,"source":"$source.zone_object",
        "upkeep_effect_cost":{"color":null,"kind":"opponent_life_gain","schema_version":1,"unit_amount":1}});
    let cost = if counter("-1/-1","source").as_object() == Some(map) {
        PlaceMinusCounterOnSource
    } else if counter("+1/+1","opponent_creature").as_object() == Some(map) {
        PlacePlusCounterOnOpposingCreature
    } else if life.as_object() == Some(map) {
        OpponentGainsLife
    } else {
        return Err(err("unsupported repeated upkeep unit"));
    };
    let caps = match cost {
        PlaceMinusCounterOnSource | PlacePlusCounterOnOpposingCreature => [
            "cost.counter.placement_resolution", "counter.producer.cumulative_upkeep_counter_costs",
        ],
        OpponentGainsLife => ["life.change.effect", "counter.producer.cumulative_upkeep_effect_costs"],
    };
    if !has_all_caps(ctx, &caps) {
        return Err(err("repeated upkeep lacks its unit payment capabilities"));
    }
    Ok(Operation::CumulativeUpkeepUnits { cost })
}
