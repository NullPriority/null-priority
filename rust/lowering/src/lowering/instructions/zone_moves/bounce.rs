//! Closed lowering helpers for `return_to_hand`, `return_all`, and `bounce`
//! (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err,
    require_exact_keys_for_op as require_exact_keys,
};

use super::destruction::{
    is_battlefield_object_target, is_graveyard_target, is_source_binding, req_str,
    require_target_slot,
};
use super::exile::lower_filtered_set_spec;

/// Closed lowerer for `"return_to_hand"`.
///
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`.
/// - `card == "$target.<slot>"` on battlefield permanent or V3+ graveyard target ->
///   `Operation::ReturnToHand { target: slot }`.
/// - `target == "$target.<slot>"` with `from_zone: "graveyard" | "battlefield"` and
///   `to_zone: "hand"` (e.g. `p2_siege_designations`) -> `Operation::ReturnToHand { target: slot }`.
pub(crate) fn lower_return_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target") {
        require_exact_keys(
            map,
            &["op", "target", "from_zone", "to_zone"],
            "return_to_hand",
        )?;
        if req_str(map, "to_zone", "return_to_hand")? != "hand" {
            return Err(err("`return_to_hand` requires `to_zone: \"hand\"`"));
        }
        let from_zone = req_str(map, "from_zone", "return_to_hand")?;
        let binding = req_str(map, "target", "return_to_hand")?;
        let (slot, target) = require_target_slot(binding, targets, "return_to_hand")?;
        let ok = match from_zone {
            "battlefield" => is_battlefield_object_target(target),
            "graveyard" => ctx.schema_version >= 3 && is_graveyard_target(target),
            other => {
                return Err(err(format!(
                    "`return_to_hand` does not support `from_zone: \"{other}\"`"
                )));
            }
        };
        if !ok {
            return Err(err(format!(
                "`return_to_hand` target slot {slot} does not match `from_zone: \"{from_zone}\"`"
            )));
        }
        return Ok(Operation::ReturnToHand { target: slot });
    }

    require_exact_keys(map, &["op", "card"], "return_to_hand")?;
    let card = req_str(map, "card", "return_to_hand")?;
    if is_source_binding(card) {
        if !targets.is_empty() {
            return Err(err(
                "`return_to_hand` of `$source` must not require targets",
            ));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    let (slot, target) = require_target_slot(card, targets, "return_to_hand")?;
    let ok = is_battlefield_object_target(target)
        || (ctx.schema_version >= 3 && is_graveyard_target(target));
    if !ok {
        return Err(err(
            "`return_to_hand` requires a battlefield permanent target or V3+ graveyard target",
        ));
    }
    Ok(Operation::ReturnToHand { target: slot })
}

/// Closed lowerer for `"return_all"`.
///
/// Lowers closed `set` descriptors with `origin: battlefield | graveyard` and
/// `destination: hand` into `Operation::MovePublicZoneSet`.
/// Fails closed on non-hand destinations (e.g. `battlefield` mass reanimation,
/// `command` return) and unknown sub-fields.
pub(crate) fn lower_return_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`return_all` requires schema_version >= 6"));
    }
    if !map.contains_key("set") {
        return Err(err(
            "`return_all` without `set` has no native Operation variant (gap: generic mass-return selector)",
        ));
    }
    require_exact_keys(map, &["op", "source", "set"], "return_all")?;
    if !is_source_binding(req_str(map, "source", "return_all")?) {
        return Err(err(
            "`return_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`return_all` requires object field `set`"))?;
    let selection = lower_filtered_set_spec(ctx, set, targets, Some(Zone::Hand), "return_all")?;
    Ok(Operation::MovePublicZoneSet { selection })
}

/// Closed lowerer for `"bounce"`.
///
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`.
/// - `card == "$target.0"` on creature target (any sv) or battlefield permanent target (sv >= 4)
///   -> `Operation::ReturnToHand { target: 0 }`.
/// - Fails closed on `return_artifact_counter_version` and unknown keys.
pub(crate) fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("return_artifact_counter_version") {
        return Err(err(
            "`bounce` with `return_artifact_counter_version` has no native Operation variant",
        ));
    }
    require_exact_keys(map, &["op", "card"], "bounce")?;
    let card = req_str(map, "card", "bounce")?;
    if is_source_binding(card) {
        if !targets.is_empty() {
            return Err(err("`bounce` of `$source` must not require targets"));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    let (slot, target) = require_target_slot(card, targets, "bounce")?;
    if *target == TargetRequirement::Creature
        || (ctx.schema_version >= 4 && is_battlefield_object_target(target))
    {
        return Ok(Operation::ReturnToHand { target: slot });
    }
    Err(err(
        "`bounce` requires a creature target or V4+ battlefield permanent target",
    ))
}


#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::state::LibraryPosition;
    use super::super::destruction::tests::{as_map, make_ctx_data};
    use super::super::sacrifice::{lower_edict, lower_sacrifice, lower_sacrifice_all};
    use super::super::tuck::lower_tuck;
    use serde_json::json;
    #[test]
    fn bounce_return_sacrifice_edict_and_tuck() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let bounce_src = json!({ "op": "bounce", "card": "$source" });
        assert_eq!(
            lower_bounce(&ctx, as_map(&bounce_src), &[], &mut derivs).unwrap(),
            Operation::ReturnSourceToHand
        );

        let rth_tgt = json!({ "op": "return_to_hand", "card": "$target.0" });
        assert_eq!(
            lower_return_to_hand(
                &ctx,
                as_map(&rth_tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        let sac_src = json!({ "op": "sacrifice", "card": "$source" });
        assert_eq!(
            lower_sacrifice(&ctx, as_map(&sac_src), &[], &mut derivs).unwrap(),
            Operation::SacrificeSource
        );

        let sac_other = json!({ "op": "sacrifice", "card": "$target.0" });
        assert!(
            lower_sacrifice(
                &ctx,
                as_map(&sac_other),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_sacrifice_all(
                &ctx,
                as_map(&json!({ "op": "sacrifice_all" })),
                &[],
                &mut derivs
            )
            .is_err()
        );
        assert!(lower_edict(&ctx, as_map(&json!({ "op": "edict" })), &[], &mut derivs).is_err());

        let tuck_bottom = json!({ "op": "tuck", "card": "$target.0", "position": "bottom" });
        assert_eq!(
            lower_tuck(
                &ctx,
                as_map(&tuck_bottom),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );

        let tuck_shuffle = json!({ "op": "tuck", "card": "$target.0", "position": "shuffle" });
        assert_eq!(
            lower_tuck(
                &ctx,
                as_map(&tuck_shuffle),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }
        );

        let tuck_choice = json!({ "op": "tuck", "card": "$target.0", "position": "owner_choice" });
        assert!(
            lower_tuck(
                &ctx,
                as_map(&tuck_choice),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
    }

}
