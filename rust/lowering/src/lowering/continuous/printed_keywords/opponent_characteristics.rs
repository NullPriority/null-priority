//! Exact CDA source operands for public opponent values.
use super::*;
use _np_rules_native::game::artifacts::quantity::OpponentCharacteristicMetric as Metric;
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    value: &Value,
) -> LoweringResult<Option<QueryQuantity>> {
    let invalid = || {
        LoweringError::native(
            "opponent characteristic definition differs from the exact public operand",
        )
    };
    let scope = value["scope"].as_str();
    let (metric, expected, capability) = match (scope, value["reduction"].as_str()) {
        (Some("opponent_zones"), Some("maximum_zone_size")) => {
            let hand = json!({"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":[],"types_any":[],"zones":["hand"]});
            (
                Metric::LargestHand,
                json!({"counter_name":null,"exclude_attached_object":false,
                "exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,"query":hand,
                "reduction":"maximum_zone_size","schema_version":5,"scope":"opponent_zones"}),
                "quantity_expression.zone_cardinality",
            )
        }
        (Some("defining_half_maximum_opponent_life"), _) => (
            Metric::HalfHighestLifeRoundedUp,
            json!({"counter_name":null,"exclude_attached_object":false,"exclude_source":false,
                "query":null,"schema_version":11,"scope":"defining_half_maximum_opponent_life"}),
            "quantity_expression.current_player_value",
        ),
        (Some("opponent_chosen_color_permanents"), _) => {
            require_capabilities(ability, &["zone.entry.public_designation"])?;
            let companion = ctx.program.abilities.iter().filter(|source| {
                ctx.is_current_face(source)
                    && source.event == "zone.change" && source.active_zone == "all"
                    && source.has_capability("zone.entry.public_designation")
                    && source.handlers.as_slice() == [json!({
                        "designation":"color","event":"zone.change",
                        "handler_id":"replacement.zone.entry-designation.v1","schema_version":1
                    })]
            }).count();
            if companion != 1 {
                return Err(invalid());
            }
            (
                Metric::PermanentsOfSourceChosenColor,
                json!({"counter_name":null,"exclude_attached_object":false,"exclude_source":false,
                    "query":null,"schema_version":14,"scope":"opponent_chosen_color_permanents"}),
                "quantity_expression.opponent_chosen_color_permanents",
            )
        }
        _ => return Ok(None),
    };
    ctx.require_version(6, "opponent characteristic definition")?;
    require_capabilities(ability, &[capability])?;
    if *value != expected {
        return Err(invalid());
    }
    Ok(Some(QueryQuantity {
        domain: QueryDomain::OpponentCharacteristicValue(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    }))
}
