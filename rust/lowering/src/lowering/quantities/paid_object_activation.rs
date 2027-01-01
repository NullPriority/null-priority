//! Verified activation-cost sacrifice slot binding for `paid_activation_creature_stat` v13.
//!
//! Bridges `quantities::resolve_paid_sacrifice_slot` and
//! `quantities::lower_amount_with_paid_object` so every effect lowering path
//! (`life`, `draw`, `create_token`, `place_counters`, `choose_cards_apnap`,
//! `apply_source_characteristics_until_end_of_turn`) binds a provider-verified
//! `CostSlotId` from `ability.cost_schema.choices` rather than passing `None`
//! or hardcoding `CostSlotId(0)`.
//!
//! Strictly enforces provider separation: only `event == "activate"` abilities
//! on schema v6+ may bind `PaidObjectSlot::ActivationSacrifice`, and spell
//! additional-cost schemas are always rejected.

use serde_json::Value;

use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

use super::{
    PaidObjectProvider, PaidObjectSlot, lower_amount_with_paid_object, resolve_paid_sacrifice_slot,
};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};

/// Return `true` when `raw` is a `paid_activation_creature_stat` scalar amount
/// (directly or wrapped inside `adjusted_effect_amount`).
pub(crate) fn is_paid_activation_creature_stat_expr(raw: &Value) -> bool {
    let Some(map) = raw.as_object() else {
        return false;
    };
    match map.get("kind").and_then(Value::as_str) {
        Some("scalar_effect_amount") => {
            map.get("origin").and_then(Value::as_str) == Some("paid_activation_creature_stat")
        }
        Some("adjusted_effect_amount") => map
            .get("expr")
            .is_some_and(is_paid_activation_creature_stat_expr),
        _ => false,
    }
}

/// Return `true` when `amount` contains a `BoundAmountRef::PaidObject` binding
/// (directly or nested inside `AmountExpr::Adjusted`).
pub(crate) fn contains_paid_object_binding(amount: &AmountExpr) -> bool {
    match amount {
        AmountExpr::Captured(BoundAmountRef::PaidObject { .. }) => true,
        AmountExpr::Adjusted { expr, .. } => contains_paid_object_binding(expr),
        _ => false,
    }
}

/// Resolve the provider-verified `PaidObjectSlot::ActivationSacrifice` for the
/// current ability context. Fails closed unless `ctx.schema_version >= 6`,
/// `ctx.current_ability` has `event == "activate"`, and `ability.cost_schema`
/// exposes exactly one battlefield single-object sacrifice choice.
pub(crate) fn resolve_verified_activation_paid_slot(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<PaidObjectSlot> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "paid-object activation stat requires schema version 6+",
        ));
    }
    let ability = ctx.current_ability.ok_or_else(|| {
        LoweringError::native("paid-object stat must bind a verified activation-cost slot")
    })?;
    if ability.event != "activate" {
        return Err(LoweringError::native(
            "paid-object stat must bind a verified activation-cost slot",
        ));
    }
    resolve_paid_sacrifice_slot(
        ability.cost_schema.as_ref(),
        PaidObjectProvider::ActivationSacrifice,
    )
}

/// Return the verified `CostSlotId` for `place_counters` / counter-amount
/// planners when `raw_amount` is a `paid_activation_creature_stat`.
///
/// For all other amount descriptors returns `Ok(None)` so non-sacrifice
/// activations continue to lower without requiring a sacrifice slot, while
/// `paid_activation_creature_stat` always fails closed on absent, ambiguous,
/// non-battlefield, multi-object, or cross-provider schemas.
pub(crate) fn resolve_verified_activation_cost_slot_id(
    ctx: &LoweringContext<'_>,
    raw_amount: &Value,
) -> LoweringResult<Option<CostSlotId>> {
    if !is_paid_activation_creature_stat_expr(raw_amount) {
        return Ok(None);
    }
    Ok(Some(resolve_verified_activation_paid_slot(ctx)?.slot()))
}

/// Lower an amount descriptor with provider-verified activation-sacrifice
/// binding when `raw` references `paid_activation_creature_stat`, and with
/// `None` otherwise (preserving strict spell/activation separation).
pub(crate) fn lower_verified_paid_object_amount(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<AmountExpr> {
    let paid_object = if is_paid_activation_creature_stat_expr(raw) {
        Some(resolve_verified_activation_paid_slot(ctx)?)
    } else {
        None
    };
    lower_amount_with_paid_object(raw, paid_object, None, ctx.schema_version)
}

/// Verify that a lowered `BoundAmountRef::PaidObject` matches the enclosing
/// ability's unique verified activation-cost sacrifice slot.
pub(crate) fn validate_activation_paid_object_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
    label: &str,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Captured(BoundAmountRef::PaidObject { slot, .. }) => {
            let verified = resolve_verified_activation_paid_slot(ctx)?;
            if verified.slot() != *slot {
                return Err(LoweringError::native(format!(
                    "{label} paid-object slot {} does not match verified activation slot {}",
                    slot.0,
                    verified.slot().0
                )));
            }
            Ok(())
        }
        AmountExpr::Adjusted { expr, .. } => {
            validate_activation_paid_object_amount(ctx, expr, label)
        }
        _ => Ok(()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::quantity::{
        AmountArithmetic, PaidObjectCharacteristic, RoundingMode,
    };
    use serde_json::json;

    fn test_record(name: &str) -> CardRecord {
        CardRecord {
            oracle_id: "oracle-paid-act-test".to_string(),
            name: name.to_string(),
            type_line: "Creature".to_string(),
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            layout: "normal".to_string(),
            commander_legal: true,
            ..CardRecord::default()
        }
    }

    fn test_program(event: &str, cost_schema: Option<Value>) -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Permanent".to_string(),
                type_line: "Creature".to_string(),
                oracle_text_hash: Some("hash".to_string()),
                ..FaceIR::default()
            }],
            abilities: vec![AbilityIR {
                key: "ab1".to_string(),
                ability_id: "ab1".to_string(),
                face_id: Some("front".to_string()),
                event: event.to_string(),
                active_zone: "battlefield".to_string(),
                cost_schema,
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn stat_expr(characteristic: &str) -> Value {
        json!({
            "binding_id": null,
            "characteristic": characteristic,
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "paid_activation_creature_stat",
            "schema_version": 13
        })
    }

    fn activation_sac_schema(kind: &str, count: u32, zone: &str, other: bool) -> Value {
        let mut choice = json!({
            "k": kind,
            "n": count,
            "q": {
                "controller": "$actor",
                "types_any": ["creature"],
                "zones": [zone]
            },
            "z": zone
        });
        if other {
            choice
                .as_object_mut()
                .expect("object")
                .insert("other".to_string(), json!(1));
        }
        json!({ "choices": [choice] })
    }

    #[test]
    fn lowers_activation_paid_power_and_toughness_for_sacrifice_one_and_another() {
        let rec = test_record("Bushmeat Poacher");
        let prog = test_program(
            "activate",
            Some(activation_sac_schema("sacrifice_one", 1, "battlefield", true)),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .expect("ability context");

        let toughness = lower_verified_paid_object_amount(&ctx, &stat_expr("toughness"))
            .expect("toughness lowers");
        assert_eq!(
            toughness,
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Toughness,
            })
        );
        assert!(contains_paid_object_binding(&toughness));
        validate_activation_paid_object_amount(&ctx, &toughness, "life.delta")
            .expect("slot validates");

        let power =
            lower_verified_paid_object_amount(&ctx, &stat_expr("power")).expect("power lowers");
        assert_eq!(
            power,
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Power,
            })
        );
        assert_eq!(
            resolve_verified_activation_cost_slot_id(&ctx, &stat_expr("power"))
                .expect("cost slot resolves"),
            Some(CostSlotId(0))
        );
    }

    #[test]
    fn lowers_adjusted_paid_activation_stat_and_resolves_non_zero_slot() {
        let rec = test_record("Test Multi-Choice");
        let prog = test_program(
            "activate",
            Some(json!({
                "choices": [
                    { "k": "tap", "n": 1, "z": "battlefield" },
                    { "k": "sacrifice_one", "n": 1, "z": "battlefield" }
                ]
            })),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .expect("ability context");

        let adjusted = json!({
            "kind": "adjusted_effect_amount",
            "schema_version": 1,
            "multiplier": 1,
            "offset": 0,
            "divide_round_down": 2,
            "expr": stat_expr("power")
        });
        assert!(is_paid_activation_creature_stat_expr(&adjusted));
        let lowered = lower_verified_paid_object_amount(&ctx, &adjusted).expect("adjusted lowers");
        assert_eq!(
            lowered,
            AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: CostSlotId(1),
                    characteristic: PaidObjectCharacteristic::Power,
                })),
                arithmetic: AmountArithmetic {
                    multiplier: 1,
                    offset: 0,
                    divisor: Some(2),
                    rounding: Some(RoundingMode::Down),
                },
            }
        );
        assert!(contains_paid_object_binding(&lowered));
        validate_activation_paid_object_amount(&ctx, &lowered, "test.adjusted")
            .expect("slot 1 validates");
    }

    #[test]
    fn non_paid_amount_returns_none_cost_slot_and_rejects_cross_provider_spell_stat() {
        let rec = test_record("Test");
        let prog = test_program(
            "activate",
            Some(activation_sac_schema("sacrifice_one", 1, "battlefield", false)),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .expect("ability context");

        let fixed = json!(2);
        assert!(!is_paid_activation_creature_stat_expr(&fixed));
        assert_eq!(
            resolve_verified_activation_cost_slot_id(&ctx, &fixed).expect("fixed ignored"),
            None
        );

        let spell_stat = json!({
            "binding_id": null,
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "paid_sacrifice_creature_stat",
            "schema_version": 9
        });
        assert!(!is_paid_activation_creature_stat_expr(&spell_stat));
        assert!(lower_verified_paid_object_amount(&ctx, &spell_stat).is_err());
    }

    #[test]
    fn rejects_missing_ambiguous_non_battlefield_multi_cross_provider_and_pre_v6() {
        let rec = test_record("Test");
        let expr = stat_expr("toughness");

        // Pre-v6 fails closed.
        let prog_ok = test_program(
            "activate",
            Some(activation_sac_schema("sacrifice_one", 1, "battlefield", false)),
        );
        let ctx_v5 = LoweringContext::new(&rec, &prog_ok, 5)
            .for_ability(&prog_ok.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_v5, &expr).is_err());

        // Non-activate event fails closed.
        let prog_spell = test_program(
            "resolve",
            Some(activation_sac_schema("sacrifice_one", 1, "battlefield", false)),
        );
        let ctx_spell = LoweringContext::new(&rec, &prog_spell, 6)
            .for_ability(&prog_spell.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_spell, &expr).is_err());

        // Missing cost_schema fails closed.
        let prog_none = test_program("activate", None);
        let ctx_none = LoweringContext::new(&rec, &prog_none, 6)
            .for_ability(&prog_none.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_none, &expr).is_err());
        assert!(resolve_verified_activation_cost_slot_id(&ctx_none, &expr).is_err());

        // Multi-sacrifice (n == 2) fails closed.
        let prog_multi = test_program(
            "activate",
            Some(activation_sac_schema("sacrifice_one", 2, "battlefield", false)),
        );
        let ctx_multi = LoweringContext::new(&rec, &prog_multi, 6)
            .for_ability(&prog_multi.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_multi, &expr).is_err());

        // Non-battlefield sacrifice fails closed.
        let prog_gy = test_program(
            "activate",
            Some(activation_sac_schema("sacrifice_one", 1, "graveyard", false)),
        );
        let ctx_gy = LoweringContext::new(&rec, &prog_gy, 6)
            .for_ability(&prog_gy.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_gy, &expr).is_err());

        // Ambiguous double sacrifice slot fails closed.
        let prog_ambig = test_program(
            "activate",
            Some(json!({
                "choices": [
                    { "k": "sacrifice_one", "n": 1, "z": "battlefield" },
                    { "k": "sacrifice", "n": 1, "z": "battlefield" }
                ]
            })),
        );
        let ctx_ambig = LoweringContext::new(&rec, &prog_ambig, 6)
            .for_ability(&prog_ambig.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_ambig, &expr).is_err());

        // Spell additional_costs schema fails closed on activation stat.
        let prog_cross = test_program(
            "activate",
            Some(json!({
                "additional_costs": [{
                    "kind": "sacrifice",
                    "count": 1,
                    "predicate": { "zones": ["battlefield"], "types_any": ["creature"] }
                }]
            })),
        );
        let ctx_cross = LoweringContext::new(&rec, &prog_cross, 6)
            .for_ability(&prog_cross.abilities[0])
            .expect("ability context");
        assert!(lower_verified_paid_object_amount(&ctx_cross, &expr).is_err());

        // Mismatched slot fails validate_activation_paid_object_amount.
        let ctx_ok = LoweringContext::new(&rec, &prog_ok, 6)
            .for_ability(&prog_ok.abilities[0])
            .expect("ability context");
        let wrong_slot = AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(1),
            characteristic: PaidObjectCharacteristic::Toughness,
        });
        assert!(validate_activation_paid_object_amount(&ctx_ok, &wrong_slot, "life.delta").is_err());
    }
}
