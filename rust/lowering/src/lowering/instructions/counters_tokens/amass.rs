//! Lowering for `amass` (CR 701.44).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

use crate::lowering::context::{LoweringContext, LoweringResult, err, require_v6};
use crate::lowering::costs::announced_x::parse_announced_x_activation_cost;
use crate::lowering::quantities::{counter_amount::contains_announced_x, lower_amount};

use super::support::require_exact_keys;

/// Lower `amass` (CR 701.44, 56 corpus nodes / 55 distinct cards) into [`Operation::Amass`].
///
/// Supports the 55/56 corpus nodes with exact keys `["op", "amount", "subtype"]`:
/// - `subtype`: non-empty trimmed creature subtype string (corpus: `"Orc"` 23,
///   `"Zombie"` 22, `"Goblin"` 10, `"Sliver"` 1).
/// - `amount`: positive integer (`1..=4`+, lowered to [`AmountExpr::Fixed`]) or a
///   closed scalar/query descriptor admitted by `crate::lowering::quantities::lower_amount`.
///
/// Fails closed on schema versions below 6, `cast_amass_version` (*Saruman, the White Hand*),
/// unexpected fields, empty/untrimmed subtypes, or unsupported amount descriptors.
pub(crate) fn lower_amass(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "amass")?;
    if map.contains_key("cast_amass_version") {
        return Err(err(
            "amass field `cast_amass_version` is unrepresented (fails closed)",
        ));
    }
    require_exact_keys(map, &["op", "amount", "subtype"])?;

    let subtype = map
        .get("subtype")
        .and_then(Value::as_str)
        .ok_or_else(|| err("amass `subtype` must be a string"))?;
    if subtype.is_empty() || subtype.trim() != subtype {
        return Err(err(
            "amass `subtype` must be a non-empty trimmed creature subtype",
        ));
    }

    let raw_amount = map
        .get("amount")
        .ok_or_else(|| err("missing required instruction field `amount`"))?;
    let amount = if raw_amount.is_number() {
        let value = raw_amount
            .as_i64()
            .filter(|n| *n > 0 && *n <= i64::from(i32::MAX))
            .ok_or_else(|| err("amass integer `amount` must be a positive i32"))?;
        AmountExpr::Fixed(value as i32)
    } else if raw_amount.is_object() {
        let lowered = lower_amount(raw_amount, ctx.schema_version)?;
        lowered
            .validate()
            .map_err(|e| err(format!("invalid amass `amount`: {e}")))?;
        if contains_announced_x(&lowered)
            && !ctx.current_ability.is_some_and(|ability| {
                if ability.event == "resolve" && ability.active_zone == "stack" {
                    return true;
                }
                ability.event == "activate"
                    && ability.active_zone == "battlefield"
                    && ability.has_capability("activation.mana_cost.announced_x")
                    && ability.has_capability("quantity_expression.declared_effect_amount")
                    && ability.effects.len() == 1
                    && ability.modes.is_empty()
                    && targets.is_empty()
                    && lowered == AmountExpr::Captured(BoundAmountRef::AnnouncedX)
                    && ability.cost_schema.as_ref().and_then(Value::as_object)
                        .and_then(|cost| parse_announced_x_activation_cost(ctx.schema_version, cost).ok())
                        .is_some_and(|cost| cost.announced_x_symbols > 0)
            })
        {
            return Err(err("amass AnnouncedX requires its own paid activation or spell price"));
        }
        lowered
    } else {
        return Err(err(
            "amass `amount` must be a positive integer or supported amount descriptor",
        ));
    };

    Ok(Operation::Amass {
        amount,
        subtype: subtype.to_string(),
    })
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::support::{as_map, make_ctx_data};
    use serde_json::json;

    #[test]
    fn amass_lowers_fixed_and_rejects_invalid_forms() {
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        for (subtype, n) in [("Orc", 2), ("Zombie", 1), ("Goblin", 3)] {
            let ir = json!({ "op": "amass", "subtype": subtype, "amount": n });
            assert_eq!(
                lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).unwrap(),
                Operation::Amass {
                    amount: AmountExpr::Fixed(n),
                    subtype: subtype.to_string(),
                }
            );
        }

        // v5 rejection
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let orc = json!({ "op": "amass", "subtype": "Orc", "amount": 2 });
        assert!(
            lower_amass(&ctx_v5, as_map(&orc), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema version 6+")
        );

        // Invalid subtypes
        for bad_subtype in [json!(""), json!(" Orc "), json!(1)] {
            let ir = json!({ "op": "amass", "subtype": bad_subtype, "amount": 1 });
            assert!(lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).is_err());
        }

        // Invalid fixed amounts
        for bad_amount in [json!(0), json!(-1), json!(1.5), json!("two")] {
            let ir = json!({ "op": "amass", "subtype": "Orc", "amount": bad_amount });
            assert!(lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).is_err());
        }

        // cast_amass_version (Saruman, the White Hand) fails closed
        let saruman = json!({
            "op": "amass",
            "subtype": "Orc",
            "amount": 2,
            "cast_amass_version": 1
        });
        assert!(
            lower_amass(&ctx_v6, as_map(&saruman), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cast_amass_version")
        );

        // Unexpected key fails closed
        let extra = json!({ "op": "amass", "subtype": "Orc", "amount": 1, "extra": true });
        assert!(lower_amass(&ctx_v6, as_map(&extra), &[], &mut derivs).is_err());

        // Dynamic AmountExpr forms verified across the 5 non-Saruman dynamic corpus cards:
        // 1. scalar_effect_amount (source_characteristic v1, Rhovanion Rampager)
        let rampager = json!({
            "op": "amass",
            "subtype": "Goblin",
            "amount": {
                "binding_id": "front:front:n2:scalar:x:ce80c5b87d6b69b35ec589c8",
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&rampager), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::SourceStat { .. },
                subtype
            } if subtype == "Goblin"
        ));

        // 2. cast_x_effect_amount (v1, Barad-dûr / Assault on Osgiliath)
        let cast_x = json!({
            "op": "amass",
            "subtype": "Orc",
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&cast_x), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::Captured(
                    _np_rules_native::game::artifacts::quantity::BoundAmountRef::AnnouncedX
                ),
                subtype
            } if subtype == "Orc"
        ));

        // Non-spell AnnouncedX fails closed
        let (rec_ns, prog_ns) = make_ctx_data("permanent.enter.self", "battlefield", None, vec![]);
        let base_ns = LoweringContext::new(&rec_ns, &prog_ns, 6);
        let ctx_ns = base_ns
            .for_ability(&prog_ns.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_amass(&ctx_ns, as_map(&cast_x), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("AnnouncedX")
        );

        // 3. public_query_effect_amount (v2, Invade the City / Commence the Endgame)
        let invade = json!({
            "op": "amass",
            "subtype": "Zombie",
            "amount": {
                "binding_id": "front:front:n1:x:b2955666a4dbb7bfd2acc58b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": ["instant", "sorcery"],
                        "zones": ["graveyard"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&invade), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::PublicQuery { .. },
                subtype
            } if subtype == "Zombie"
        ));
    }
}
