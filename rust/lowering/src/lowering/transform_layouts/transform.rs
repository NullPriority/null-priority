//! Lower the one-way change to a flip permanent's status (CR 710).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

/// Bind a self-flip to the original source occurrence on its front face.
pub(crate) fn lower_flip_source_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "flip_source_permanent")?;
    require_exact_keys(map, &["op", "card"], "flip_source_permanent")?;
    if str_field(map, "card") != Some("$source.zone_object") {
        return Err(err(
            "flip_source_permanent requires `card: \"$source.zone_object\"`",
        ));
    }
    let ability = ctx.current_ability.ok_or_else(|| err("self-flip requires its ability"))?;
    let pair = super::resolve_two_face_pair(ctx.record, ctx.program)?;
    if ctx.record.layout != "flip" || !targets.is_empty()
        || ability.resolved_face_id() != Some(pair.primary_program.face_id.as_str())
        || ability.active_zone != "battlefield" || ability.event != "step.begin"
        || !ctx.has_capability("permanent.flip.original_source")
        || !ctx.has_capability("effect.choice.optional_fixed")
        || !matches!(ability.effects.as_slice(), [optional] if
            optional.get("op").and_then(Value::as_str) == Some("offer_optional_effect")
            && optional.get("player").and_then(Value::as_str) == Some("$controller")
            && matches!(optional["effects"].as_array().map(Vec::as_slice),
                Some([child]) if child.as_object() == Some(map)))
    {
        return Err(err("self-flip requires the front face's optional battlefield step effect"));
    }
    Ok(Operation::FlipSourcePermanent)
}
