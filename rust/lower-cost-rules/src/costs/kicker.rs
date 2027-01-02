//! Face-local selected-object Kicker over the existing selected cast-cost codec.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Value, json};

use super::{
    AbilityIR, AltObjectCostFn, CostSpec, LoweringContext, LoweringError, LoweringResult, ManaCost,
    NONMANA_KICKER_HANDLER_ID, ObjectCost, REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
    checked_mana_vector, closed_carrier, exact_str, has_exact_keys, is_version_one,
    require_matching_ordinary_cost_text, validate_ab_line, validate_complete_card_carrier,
};
use np_lower_cast_perms::cast_permissions::verify_front_source_line;

pub fn selected_kicker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    lower_alt_object_cost: AltObjectCostFn<'_>,
) -> LoweringResult<Option<CostSpec>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let capability = if ability.has_capability("casting.additional_cost.fixed_sacrifice") {
        "casting.additional_cost.fixed_sacrifice"
    } else if ability
        .has_capability("casting.additional_cost.zone_change.fixed_return_to_owner_hand")
    {
        "casting.additional_cost.zone_change.fixed_return_to_owner_hand"
    } else {
        return Ok(None);
    };
    let Some(raw) = closed_carrier(
        ability,
        &[NONMANA_KICKER_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &["casting.kicker.fixed_nonmana", capability],
    )?
    else {
        return Ok(None);
    };
    let error = || LoweringError::native("Selected kicker differs from its exact printed price");
    validate_complete_card_carrier(
        raw,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "kicker",
        ],
        NONMANA_KICKER_HANDLER_ID,
        "cast.cost",
        "Selected kicker",
    )?;
    let spec = raw["kicker"].as_object().ok_or_else(error)?;
    if !has_exact_keys(
        spec,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "additional_costs",
        ],
    ) || !is_version_one(&spec["schema_version"])
        || ability.template_id() != Some("single-fixed-nonmana-kicker-v1")
    {
        return Err(error());
    }
    let (line, oracle_line) = validate_ab_line(spec, "Selected kicker")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Selected kicker")?;
    if usize::try_from(line - 1)
        .ok()
        .and_then(|index| ctx.record.oracle_text.lines().nth(index))
        != Some(oracle_line)
    {
        return Err(error());
    }
    let cost_text = exact_str(&spec["cost_text"], "Selected kicker cost text")?;
    let printed = format!("Kicker—{cost_text}.");
    if !oracle_line
        .strip_prefix(&printed)
        .is_some_and(|tail| tail.is_empty() || (tail.starts_with(" (") && tail.ends_with(')')))
    {
        return Err(error());
    }
    let mana = checked_mana_vector(&spec["mana_cost"], true, "Selected kicker")?;
    let object_text = if let Some((mana_text, object_text)) = cost_text.split_once(", ") {
        require_matching_ordinary_cost_text(mana_text, mana, "Selected kicker")?;
        object_text
    } else {
        if mana
            != (ManaCost {
                generic: 0,
                colored: [0; 6],
            })
        {
            return Err(error());
        }
        cost_text
    };
    let (operation, choice, count, all, any, expected_cap) = match object_text {
        "Sacrifice a creature" => (
            "sacrifice_one",
            "sacrifice_cards",
            1,
            vec!["creature"],
            vec![],
            "casting.additional_cost.fixed_sacrifice",
        ),
        "Sacrifice an artifact or creature" => (
            "sacrifice_one",
            "sacrifice_cards",
            1,
            vec![],
            vec!["artifact", "creature"],
            "casting.additional_cost.fixed_sacrifice",
        ),
        "Sacrifice a land" => (
            "sacrifice_one",
            "sacrifice_cards",
            1,
            vec!["land"],
            vec![],
            "casting.additional_cost.fixed_sacrifice",
        ),
        "Sacrifice two lands" => (
            "sacrifice_one",
            "sacrifice_cards",
            2,
            vec!["land"],
            vec![],
            "casting.additional_cost.fixed_sacrifice",
        ),
        "Return a creature you control to its owner's hand" => (
            "return_one_to_owner_hand",
            "return_cards",
            1,
            vec!["creature"],
            vec![],
            "casting.additional_cost.zone_change.fixed_return_to_owner_hand",
        ),
        _ => return Err(error()),
    };
    let leaf = json!({"schema_version":1,"kind":"zone_change","operation":operation,"choice_field":choice,"count":count,
        "predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],
        "include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],
        "supertypes_all":[],"tapped":null,"token":null,"types_all":all,"types_any":any,"zones":["battlefield"]}});
    if capability != expected_cap || spec["additional_costs"] != Value::Array(vec![leaf.clone()]) {
        return Err(error());
    }
    let term = lower_alt_object_cost(ctx, &leaf)?;
    let price = CostSpec {
        kicker: Some(mana),
        kicker_object: Some(Box::new(ObjectCost::Selected { term })),
        ..Default::default()
    };
    price
        .validate()
        .map_err(|e| LoweringError::native(e.to_string()))?;
    Ok(Some(price))
}
