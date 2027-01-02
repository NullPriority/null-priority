#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::*;
use np_card_program::artifacts::ManaColor;

pub const HANDLER: &str = "modification.cast-cost.optional-life-color.v1";

pub(super) fn lower(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(row) = closed_carrier(
        ability, &[HANDLER], Some(FIXED_SPELL_COST_REDUCTION_EVENT), Some("battlefield"),
        &["casting.additional_cost.fixed_life_payment", "casting.cost.optional_life_colored_reduction"],
    )? else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        row, &["handler_id", "schema_version", "event", "requires_complete_card_program", "cost"],
        HANDLER, FIXED_SPELL_COST_REDUCTION_EVENT, "optional colored reduction",
    )?;
    let cost = row["cost"].as_object().ok_or_else(|| LoweringError::native("expected an optional life price"))?;
    let invalid = || LoweringError::native("optional life reduction needs the exact printed colored permanent price");
    if !has_exact_keys(cost, &["schema_version", "color", "life", "reduction"])
        || !is_version_one(&cost["schema_version"])
        || cost["life"].as_u64() != Some(2)
        || cost["reduction"].as_u64() != Some(1)
        || !ctx.is_current_face(ability)
    {
        return Err(invalid());
    }
    let color = match cost["color"].as_str() {
        Some("W") => ManaColor::White,
        Some("U") => ManaColor::Blue,
        Some("B") => ManaColor::Black,
        Some("R") => ManaColor::Red,
        Some("G") => ManaColor::Green,
        _ => return Err(invalid()),
    };
    let clause = printed_clause(color).ok_or_else(invalid)?;
    let printed = ctx.face.and_then(|face| {
        ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index as usize))
    });
    if printed.map(str::trim) != Some(clause.as_str()) {
        return Err(invalid());
    }
    let modifier = CastCostModifier::optional_life_colored_reduction(color);
    modifier.validate().map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::CastCost { modifier }))
}

pub fn printed_clause(color: ManaColor) -> Option<String> {
    let (name, symbol) = match color {
        ManaColor::White => ("white", "W"),
        ManaColor::Blue => ("blue", "U"),
        ManaColor::Black => ("black", "B"),
        ManaColor::Red => ("red", "R"),
        ManaColor::Green => ("green", "G"),
        ManaColor::Colorless => return None,
    };
    Some(format!(
        "As an additional cost to cast {name} permanent spells, you may pay 2 life. Those spells cost {{{symbol}}} less to cast if you paid life this way. This effect reduces only the amount of {name} mana you pay."
    ))
}
