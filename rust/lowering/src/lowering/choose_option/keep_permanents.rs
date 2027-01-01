//! APNAP keep-by-power selection and simultaneous sacrifice of the complement.
use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};

pub(crate) fn lower_keep_creatures_by_power(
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
