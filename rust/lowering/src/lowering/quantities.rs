//! Quantity grammar reexports and the spell-price integration boundary.
//!
//! Pure amount/query parsing lives in `np-lower-queries`. These adapters retain
//! the checks that require the complete spell cost compiler before accepting a
//! paid-object quantity; the grammar crate never depends on effect dispatch.

pub use np_lower_queries::quantities::*;

use np_card_program::artifacts::CardType;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
use np_game_types::object::Zone;
use serde_json::Value;
use super::context::{LoweringError, LoweringResult};

/// Only exact spell operands consume the spell price. All other kinds stay
/// with their existing source, event or activation providers.
pub(super) fn spell_creature_stat(
    ctx: &super::context::LoweringContext<'_>,
    raw: &Value,
    coefficient: i32,
) -> LoweringResult<Option<AmountExpr>> {
    if raw.get("origin").and_then(Value::as_str) != Some("paid_sacrifice_creature_stat") {
        return Ok(None);
    }
    if raw.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount")
        || raw.get("coefficient").and_then(Value::as_i64) != Some(i64::from(coefficient))
    {
        return Err(LoweringError::native("unexpected spell creature stat expression"));
    }
    lower_amount_with_paid_object(raw, Some(verified_spell_creature_slot(ctx)?), None, ctx.schema_version)
        .map(Some)
}

/// Only the exact v12 descriptor can read a sacrificed object's mana value.
/// The payment provider and unique slot are authenticated before lowering.
pub(super) fn paid_sacrifice_mana_value(
    ctx: &super::context::LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<Option<AmountExpr>> {
    use np_card_program::artifacts::cost::ObjectCost;
    if raw.get("origin").and_then(Value::as_str) != Some("paid_sacrifice_mana_value") {
        return Ok(None);
    }
    let invalid = || LoweringError::native("invalid paid mana value binding");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !ability.has_capability("quantity_expression.paid_sacrifice_mana_value")
        || !ability.has_capability("quantity_expression.scalar_effect_amount")
        || raw != &serde_json::json!({
            "schema_version": 12, "kind": "scalar_effect_amount", "coefficient": 1,
            "binding_id": null, "history_fact": null, "origin": "paid_sacrifice_mana_value",
            "characteristic": "mana_value"
        })
    {
        return Err(invalid());
    }
    let slot = if super::context::is_spell_source(ctx)
        && ability.has_capability("casting.additional_cost.fixed_sacrifice")
    {
        let verified = resolve_paid_sacrifice_slot(
            ability.cost_schema.as_ref(), PaidObjectProvider::SpellAdditionalSacrifice,
        )?;
        let cost = super::costs::lower_spell_cost(ctx, ability)?.ok_or_else(invalid)?;
        match cost.object(verified.slot()) {
            Some(ObjectCost::Sacrifice { .. }) => {}
            Some(ObjectCost::Selected { term }) if term.is_sacrifice() && term.count == 1 => {}
            _ => return Err(invalid()),
        }
        verified.slot()
    } else if ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("activation.selected_zone_change.fixed")
    {
        paid_object_activation::resolve_verified_activation_paid_slot(ctx)?.slot()
    } else {
        return Err(invalid());
    };
    Ok(Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
        slot, characteristic: PaidObjectCharacteristic::ManaValue,
    })))
}

/// A paid creature stat must refer to the same single sacrifice in the
/// descriptor and the compiled spell price. Never infer a slot from order alone.
fn verified_spell_creature_slot(
    ctx: &super::context::LoweringContext<'_>,
) -> LoweringResult<PaidObjectSlot> {
    use np_card_program::artifacts::cost::ObjectCost;

    let invalid = || LoweringError::native("paid creature stat requires a verified spell sacrifice");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !super::context::is_spell_source(ctx)
        || !ability.has_capability("casting.additional_cost.fixed_sacrifice")
        || !ability.has_capability("quantity_expression.paid_sacrifice_creature_stat")
    {
        return Err(invalid());
    }
    let slot = resolve_paid_sacrifice_slot(
        ability.cost_schema.as_ref(),
        PaidObjectProvider::SpellAdditionalSacrifice,
    )?;
    let cost = super::costs::lower_spell_cost(ctx, ability)?.ok_or_else(invalid)?;
    let predicate = match cost.object(slot.slot()) {
        Some(ObjectCost::Sacrifice { predicate }) => predicate,
        Some(ObjectCost::Selected { term }) if term.is_sacrifice() && term.count == 1 => {
            term.predicate.as_ref().ok_or_else(invalid)?
        }
        _ => return Err(invalid()),
    };
    if predicate.zones != [Zone::Battlefield]
        || !(predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any == [CardType::Creature])
    {
        return Err(invalid());
    }
    Ok(slot)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_card_program::artifacts::cost::CostSlotId;
    use serde_json::json;

    #[test]
    fn paid_mana_value_needs_a_single_typed_additional_price() {
        use crate::lowering::context::LoweringContext;
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
        let rec = CardRecord { layout:"normal".into(), type_line:"Instant".into(), ..Default::default() };
        let mut prog = CardProgram {
            faces: vec![FaceIR { face_id:"front".into(), type_line:"Instant".into(),
                mana_cost:Some("{1}{B}".into()), ..Default::default() }],
            abilities: vec![AbilityIR {
                key:"spell:front".into(), ability_id:"spell:front".into(),
                face_id:Some("front".into()), event:"resolve".into(),
                active_zone:"stack".into(), trust_level:"trusted".into(),
                capability_dependencies:vec!["casting.additional_cost.fixed_sacrifice".into(),
                    "quantity_expression.paid_sacrifice_mana_value".into(),
                    "quantity_expression.scalar_effect_amount".into()],
                cost_schema:Some(json!({"additional_costs":[{
                    "schema_version":1,"kind":"sacrifice","count":1,"choice_field":"sacrifice_cards",
                    "predicate":{"zones":["battlefield"],"controller":"$actor",
                        "known_to_actor":true,"types_any":["artifact","creature"]}
                }]})), ..Default::default()
            }], ..Default::default()
        };
        let mut raw = json!({"kind":"scalar_effect_amount","origin":"paid_sacrifice_mana_value",
            "schema_version":12,"characteristic":"mana_value","history_fact":null,
            "binding_id":null,"coefficient":1});
        let lower = |program: &CardProgram, raw: &Value, version| {
            let ctx = LoweringContext::new(&rec, program, version).for_ability(&program.abilities[0]).unwrap();
            paid_sacrifice_mana_value(&ctx, raw)
        };
        assert!(matches!(lower(&prog, &raw, 6).unwrap(),
            Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot:CostSlotId(0),characteristic:PaidObjectCharacteristic::ManaValue
            }))));
        assert!(lower(&prog, &raw, 5).is_err());
        raw["coefficient"] = json!(-1);
        assert!(lower(&prog, &raw, 6).is_err());
        raw["coefficient"] = json!(1);
        prog.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]["count"] = json!(2);
        assert!(lower(&prog, &raw, 6).is_err());
    }

    #[test]
    fn spell_creature_stat_requires_verified_single_creature_sacrifice() {
        use crate::lowering::context::LoweringContext;
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let rec = CardRecord {
            layout: "normal".into(),
            type_line: "Sorcery".into(),
            ..CardRecord::default()
        };
        let mut program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(), type_line: "Sorcery".into(),
                mana_cost: Some("{1}{G}".into()), ..FaceIR::default()
            }],
            abilities: vec![AbilityIR {
                key: "spell:front".into(), ability_id: "spell:front".into(),
                face_id: Some("front".into()), event: "resolve".into(),
                active_zone: "stack".into(), trust_level: "trusted".into(),
                capability_dependencies: vec![
                    "casting.additional_cost.fixed_sacrifice".into(),
                    "quantity_expression.paid_sacrifice_creature_stat".into(),
                ],
                cost_schema: Some(json!({
                    "additional_costs": [{
                        "schema_version": 1, "kind": "sacrifice", "count": 1,
                        "choice_field": "sacrifice_cards",
                        "predicate": {
                            "zones": ["battlefield"], "controller": "$actor",
                            "types_any": ["creature"], "known_to_actor": true
                        }
                    }]
                })),
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let raw = json!({
            "kind": "scalar_effect_amount", "schema_version": 9, "coefficient": 1,
            "origin": "paid_sacrifice_creature_stat", "characteristic": "power",
            "binding_id": null, "history_fact": null
        });
        let lower = |prog: &CardProgram, coefficient| {
            let ctx = LoweringContext::new(&rec, prog, 6).for_ability(&prog.abilities[0]).unwrap();
            spell_creature_stat(&ctx, &raw, coefficient)
        };
        assert!(matches!(lower(&program, 1).unwrap(), Some(AmountExpr::Captured(
            BoundAmountRef::PaidObject { slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::Power }
        ))));
        assert!(lower(&program, -1).is_err());
        program.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]
            ["predicate"]["types_any"] = json!(["artifact"]);
        assert!(lower(&program, 1).is_err());
        program.abilities[0].cost_schema = None;
        assert!(lower(&program, 1).is_err());
    }

}
