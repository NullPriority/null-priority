//! Lowering for `scalar_effect_amount` dynamic mana outputs inside
//! `ability.activated.mana.public-quantity.v1`.
//!
//! Supported origins (schema-v6, `mana.production.public_quantity`):
//! - `source_characteristic` (`power` / `toughness`, `schema_version == 1`)
//! - `public_turn_history` (`cards_drawn` / `life_gained`, `schema_version == 1`)
//! - `public_characteristic_aggregate` (`schema_version` 1, 2, or 5;
//!   `schema_version == 5` sets `exclude_source = true` per upstream model)
//! - `paid_sacrifice_mana_value` (`mana_value`, `schema_version == 12`,
//!   requires `mana.production.selected_sacrifice_mana_value` and a single
//!   `sacrifice_one` activation cost choice)

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_str, exact_u32};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_card_program::artifacts::activation::{ManaColorDomain, ManaOutput, ScalarManaAmount};
use np_card_program::artifacts::quantity::{
    EffectiveStat, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
use np_card_program::artifacts::{ControllerRelation, ManaColor, ObjectPredicate};
use np_game_types::object::Zone;

use crate::catalog::COLOR_KEYS;

const PUBLIC_STAT_AGGREGATE_CAPABILITY: &str = "quantity_expression.public_characteristic_aggregate";
const DISTINCT_PUBLIC_STAT_CAPABILITY: &str =
    "quantity_expression.distinct_public_characteristic_count";
const PAID_SACRIFICE_MANA_VALUE_CAPABILITY: &str = "mana.production.selected_sacrifice_mana_value";

fn parse_color_symbol(sym: &str, label: &str) -> LoweringResult<ManaColor> {
    COLOR_KEYS
        .iter()
        .find(|(code, _)| *code == sym)
        .map(|(_, color)| *color)
        .ok_or_else(|| LoweringError::native(format!("{label} has unsupported color {sym:?}")))
}

fn parse_scalar_color_domain(output: &Map<String, Value>) -> LoweringResult<ManaColorDomain> {
    let selection = output.get("selection").and_then(Value::as_str);
    if selection == Some("combination") {
        return Err(LoweringError::native(
            "scalar_effect_amount mana selection \"combination\" is unsupported",
        ));
    }
    let raw_colors = output
        .get("colors")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("scalar_effect_amount mana missing colors array"))?;
    let mut colors = Vec::with_capacity(raw_colors.len());
    for raw_color in raw_colors {
        let sym = exact_str(raw_color, "scalar_effect_amount mana color")?;
        let color = parse_color_symbol(sym, "scalar_effect_amount mana")?;
        if colors.contains(&color) {
            return Err(LoweringError::native(format!(
                "scalar_effect_amount mana contains duplicate color {sym:?}"
            )));
        }
        colors.push(color);
    }
    match selection {
        Some("fixed") => {
            if colors.len() != 1 {
                return Err(LoweringError::native(
                    "scalar_effect_amount fixed mana requires exactly one color",
                ));
            }
        }
        Some("choose_one") => {
            if colors.len() < 2 {
                return Err(LoweringError::native(
                    "scalar_effect_amount choose_one mana requires at least two colors",
                ));
            }
            colors.sort();
        }
        other => {
            return Err(LoweringError::native(format!(
                "scalar_effect_amount mana has unsupported selection {other:?}"
            )));
        }
    }
    let domain = ManaColorDomain::FixedColors(colors);
    domain.validate().map_err(LoweringError::native)?;
    Ok(domain)
}

fn parse_effective_stat(raw: Option<&Value>, label: &str) -> LoweringResult<EffectiveStat> {
    match raw.and_then(Value::as_str) {
        Some("power") => Ok(EffectiveStat::Power),
        Some("toughness") => Ok(EffectiveStat::Toughness),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported characteristic {other:?}"
        ))),
    }
}

fn is_absent_or_null(value: Option<&Value>) -> bool {
    matches!(value, None | Some(Value::Null))
}

/// Lower a `public_quantity_mana` descriptor whose `output.amount.kind` is
/// `"scalar_effect_amount"` into `ManaOutput::Scalar`.
pub fn lower_scalar_mana_output(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    output: &Map<String, Value>,
    amount: &Map<String, Value>,
    costs: &Map<String, Value>,
) -> LoweringResult<ManaOutput> {
    if amount.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount") {
        return Err(LoweringError::native(
            "expected scalar_effect_amount dynamic mana payload",
        ));
    }
    if !is_absent_or_null(amount.get("binding_id")) {
        return Err(LoweringError::native(
            "scalar_effect_amount mana does not support binding_id",
        ));
    }
    let per_unit = exact_u32(
        amount.get("coefficient").unwrap_or(&Value::Null),
        "scalar_effect_amount.coefficient",
    )?;
    if per_unit == 0 {
        return Err(LoweringError::native(
            "scalar_effect_amount mana coefficient must be positive",
        ));
    }
    let schema_version = exact_u32(
        amount.get("schema_version").unwrap_or(&Value::Null),
        "scalar_effect_amount.schema_version",
    )?;
    let domain = parse_scalar_color_domain(output)?;

    let scalar_amount = match amount.get("origin").and_then(Value::as_str) {
        Some("source_characteristic") => {
            if schema_version != 1 || !is_absent_or_null(amount.get("history_fact")) {
                return Err(LoweringError::native(
                    "source_characteristic mana requires schema_version 1 and no history_fact",
                ));
            }
            let characteristic =
                parse_effective_stat(amount.get("characteristic"), "source_characteristic mana")?;
            ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceStat { characteristic },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
            }
        }
        Some("public_turn_history") => {
            if schema_version != 1 || !is_absent_or_null(amount.get("characteristic")) {
                return Err(LoweringError::native(
                    "public_turn_history mana requires schema_version 1 and no characteristic",
                ));
            }
            let metric = match amount.get("history_fact").and_then(Value::as_str) {
                Some("cards_drawn") => TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                },
                Some("life_gained") => TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                },
                other => {
                    return Err(LoweringError::native(format!(
                        "public_turn_history mana has unsupported history_fact {other:?}"
                    )));
                }
            };
            ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
            }
        }
        Some("public_characteristic_aggregate") => {
            if schema_version != 3
                || !is_absent_or_null(amount.get("characteristic"))
                || !is_absent_or_null(amount.get("history_fact"))
            {
                return Err(LoweringError::native(
                    "public_characteristic_aggregate mana requires schema_version 3 and no direct characteristic/history_fact",
                ));
            }
            if !ability.has_capability(PUBLIC_STAT_AGGREGATE_CAPABILITY) {
                return Err(LoweringError::native(
                    "public_characteristic_aggregate mana lacks capability proof",
                ));
            }
            let agg = amount
                .get("aggregate")
                .and_then(Value::as_object)
                .ok_or_else(|| {
                    LoweringError::native(
                        "public_characteristic_aggregate mana missing aggregate object",
                    )
                })?;
            if agg.get("controller_relation").and_then(Value::as_str) != Some("source_controller") {
                return Err(LoweringError::native(
                    "public_characteristic_aggregate mana requires controller_relation \"source_controller\"",
                ));
            }
            let agg_version = exact_u32(
                agg.get("schema_version").unwrap_or(&Value::Null),
                "aggregate.schema_version",
            )?;
            let stat = parse_effective_stat(
                agg.get("characteristic"),
                "public_characteristic_aggregate mana",
            )?;
            let (reduction, exclude_source) =
                match (agg_version, agg.get("reduction").and_then(Value::as_str)) {
                    (1, Some("maximum")) => (QueryReduction::Maximum(stat), false),
                    (1, Some("sum")) => (QueryReduction::Sum(stat), false),
                    (2, Some("distinct_count")) => {
                        if !ability.has_capability(DISTINCT_PUBLIC_STAT_CAPABILITY) {
                            return Err(LoweringError::native(
                                "distinct_count public aggregate mana lacks capability proof",
                            ));
                        }
                        (QueryReduction::Distinct(stat), false)
                    }
                    (5, Some("maximum")) if stat == EffectiveStat::Toughness => {
                        // Upstream `PublicCharacteristicAggregateSpec.excludes_source` is true for schema_version 5.
                        (QueryReduction::Maximum(EffectiveStat::Toughness), true)
                    }
                    (ver, red) => {
                        return Err(LoweringError::native(format!(
                            "public_characteristic_aggregate mana unsupported (schema_version={ver}, reduction={red:?}, stat={stat:?})"
                        )));
                    }
                };
            let raw_query = agg.get("query").ok_or_else(|| {
                LoweringError::native("public_characteristic_aggregate mana missing query object")
            })?;
            let predicate = lower_object_predicate_ext(
                raw_query,
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::ContextController),
                Some(exclude_source),
                ctx.schema_version,
                true,
                false,
                false,
            )?;
            ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate,
                    reduction,
                },
            }
        }
        Some("paid_sacrifice_mana_value") => {
            if schema_version != 12
                || amount.get("characteristic").and_then(Value::as_str) != Some("mana_value")
                || !is_absent_or_null(amount.get("history_fact"))
            {
                return Err(LoweringError::native(
                    "paid_sacrifice_mana_value mana requires schema_version 12 and characteristic \"mana_value\"",
                ));
            }
            if !ability.has_capability(PAID_SACRIFICE_MANA_VALUE_CAPABILITY) {
                return Err(LoweringError::native(
                    "paid_sacrifice_mana_value mana lacks capability proof",
                ));
            }
            let choices = costs
                .get("choices")
                .and_then(Value::as_array)
                .ok_or_else(|| {
                    LoweringError::native(
                        "paid_sacrifice_mana_value mana requires a single sacrifice_one cost choice",
                    )
                })?;
            if choices.len() != 1
                || choices[0].get("kind").and_then(Value::as_str) != Some("sacrifice_one")
                || choices[0].get("count").and_then(Value::as_u64) != Some(1)
            {
                return Err(LoweringError::native(
                    "paid_sacrifice_mana_value mana requires exactly one count-1 sacrifice_one choice",
                ));
            }
            ScalarManaAmount::PaidSacrificeManaValue
        }
        other => {
            return Err(LoweringError::native(format!(
                "scalar_effect_amount mana has unsupported origin {other:?}"
            )));
        }
    };

    let mana_output = ManaOutput::Scalar {
        amount: scalar_amount,
        domain,
        per_unit,
    };
    mana_output.validate().map_err(LoweringError::native)?;
    Ok(mana_output)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn make_ability(caps: &[&str]) -> AbilityIR {
        AbilityIR {
            capability_dependencies: caps.iter().map(|cap| (*cap).to_string()).collect(),
            ..AbilityIR::default()
        }
    }

    fn make_ctx() -> (CardRecord, CardProgram) {
        (CardRecord::default(), CardProgram::default())
    }

    #[test]
    fn lowers_source_power_fixed_and_choose_one() {
        let (record, program) = make_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ab = make_ability(&["mana.production.public_quantity"]);
        let costs = Map::new();

        let fixed_val = json!({
            "amount": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
            },
            "colors": ["G"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "fixed"
        });
        let fixed_out = lower_scalar_mana_output(
            &ctx,
            &ab,
            fixed_val.as_object().unwrap(),
            fixed_val["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("fixed source power");
        assert_eq!(
            fixed_out,
            ManaOutput::Scalar {
                amount: ScalarManaAmount::Quantity {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceStat {
                            characteristic: EffectiveStat::Power,
                        },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                },
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Green]),
                per_unit: 1,
            }
        );

        let any_one_val = json!({
            "amount": fixed_val["amount"],
            "colors": ["B", "G", "R", "U", "W"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "choose_one"
        });
        let any_one_out = lower_scalar_mana_output(
            &ctx,
            &ab,
            any_one_val.as_object().unwrap(),
            any_one_val["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("choose_one source power");
        assert_eq!(
            any_one_out.bound_color_domain(),
            Some(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        );
    }

    #[test]
    fn lowers_turn_history_cards_drawn_and_life_gained() {
        let (record, program) = make_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ab = make_ability(&["mana.production.public_quantity"]);
        let costs = Map::new();

        let kydele = json!({
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": "cards_drawn",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            },
            "colors": ["C"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "fixed"
        });
        let out = lower_scalar_mana_output(
            &ctx,
            &ab,
            kydele.as_object().unwrap(),
            kydele["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("kydele cards_drawn");
        assert_eq!(
            out.quantity(),
            Some(&QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            })
        );
        assert_eq!(
            out.bound_color_domain(),
            Some(ManaColorDomain::FixedColors(vec![ManaColor::Colorless]))
        );

        let alchemist = json!({
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": "life_gained",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            },
            "colors": ["B", "G", "R", "U", "W"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "choose_one"
        });
        let out = lower_scalar_mana_output(
            &ctx,
            &ab,
            alchemist.as_object().unwrap(),
            alchemist["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("alchemist life_gained");
        assert_eq!(
            out.quantity(),
            Some(&QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            })
        );
    }

    #[test]
    fn lowers_distinct_power_and_other_creature_max_toughness() {
        let (record, program) = make_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let costs = Map::new();

        let selvala_ab = make_ability(&[
            "mana.production.public_quantity",
            DISTINCT_PUBLIC_STAT_CAPABILITY,
            PUBLIC_STAT_AGGREGATE_CAPABILITY,
        ]);
        let selvala = json!({
            "amount": {
                "aggregate": {
                    "characteristic": "power",
                    "controller_relation": "source_controller",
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
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "reduction": "distinct_count",
                    "schema_version": 2
                },
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate",
                "schema_version": 3
            },
            "colors": ["B", "G", "R", "U", "W"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "choose_one"
        });
        let selvala_out = lower_scalar_mana_output(
            &ctx,
            &selvala_ab,
            selvala.as_object().unwrap(),
            selvala["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("selvala distinct_count");
        let qty = selvala_out.quantity().expect("quantity");
        assert_eq!(qty.reduction, QueryReduction::Distinct(EffectiveStat::Power));
        assert!(!qty.predicate.exclude_source);
        assert_eq!(qty.predicate.controller, ControllerRelation::ContextController);

        let arbor_ab = make_ability(&[
            "mana.production.public_quantity",
            PUBLIC_STAT_AGGREGATE_CAPABILITY,
        ]);
        let arbor = json!({
            "amount": {
                "aggregate": {
                    "characteristic": "toughness",
                    "controller_relation": "source_controller",
                    "query": selvala["amount"]["aggregate"]["query"],
                    "reduction": "maximum",
                    "schema_version": 5
                },
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate",
                "schema_version": 3
            },
            "colors": ["B", "G", "R", "U", "W"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "choose_one"
        });
        let arbor_out = lower_scalar_mana_output(
            &ctx,
            &arbor_ab,
            arbor.as_object().unwrap(),
            arbor["amount"].as_object().unwrap(),
            &costs,
        )
        .expect("arbor other toughness max");
        let qty = arbor_out.quantity().expect("quantity");
        assert_eq!(qty.reduction, QueryReduction::Maximum(EffectiveStat::Toughness));
        assert!(qty.predicate.exclude_source);
    }

    #[test]
    fn lowers_paid_sacrifice_mana_value_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let sac_ab = make_ability(&[
            "activation.selected_zone_change.fixed",
            "mana.production.public_quantity",
            PAID_SACRIFICE_MANA_VALUE_CAPABILITY,
        ]);
        let sac_output = json!({
            "amount": {
                "binding_id": null,
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "paid_sacrifice_mana_value",
                "schema_version": 12
            },
            "colors": ["B"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 3,
            "selection": "fixed"
        });
        let sac_costs = json!({
            "choices": [{
                "another": true,
                "count": 1,
                "kind": "sacrifice_one",
                "zone": "battlefield"
            }]
        });
        let out = lower_scalar_mana_output(
            &ctx,
            &sac_ab,
            sac_output.as_object().unwrap(),
            sac_output["amount"].as_object().unwrap(),
            sac_costs.as_object().unwrap(),
        )
        .expect("paid sacrifice mana value");
        assert_eq!(
            out,
            ManaOutput::Scalar {
                amount: ScalarManaAmount::PaidSacrificeManaValue,
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Black]),
                per_unit: 1,
            }
        );

        // Missing capability fails closed.
        let no_cap_ab = make_ability(&["mana.production.public_quantity"]);
        assert!(
            lower_scalar_mana_output(
                &ctx,
                &no_cap_ab,
                sac_output.as_object().unwrap(),
                sac_output["amount"].as_object().unwrap(),
                sac_costs.as_object().unwrap(),
            )
            .is_err()
        );

        // Missing sacrifice choice fails closed.
        assert!(
            lower_scalar_mana_output(
                &ctx,
                &sac_ab,
                sac_output.as_object().unwrap(),
                sac_output["amount"].as_object().unwrap(),
                &Map::new(),
            )
            .is_err()
        );

        // Unsupported selection "combination" fails closed.
        let mut combo = sac_output.clone();
        combo["selection"] = json!("combination");
        assert!(
            lower_scalar_mana_output(
                &ctx,
                &sac_ab,
                combo.as_object().unwrap(),
                combo["amount"].as_object().unwrap(),
                sac_costs.as_object().unwrap(),
            )
            .is_err()
        );

        // Zero coefficient fails closed.
        let mut zero_coeff = sac_output.clone();
        zero_coeff["amount"]["coefficient"] = json!(0);
        assert!(
            lower_scalar_mana_output(
                &ctx,
                &sac_ab,
                zero_coeff.as_object().unwrap(),
                zero_coeff["amount"].as_object().unwrap(),
                sac_costs.as_object().unwrap(),
            )
            .is_err()
        );

        // sv=5 aggregate with non-toughness fails closed.
        let agg_ab = make_ability(&[
            "mana.production.public_quantity",
            PUBLIC_STAT_AGGREGATE_CAPABILITY,
        ]);
        let bad_v5 = json!({
            "amount": {
                "aggregate": {
                    "characteristic": "power",
                    "controller_relation": "source_controller",
                    "query": { "types_all": ["creature"], "zones": ["battlefield"] },
                    "reduction": "maximum",
                    "schema_version": 5
                },
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate",
                "schema_version": 3
            },
            "colors": ["G"],
            "kind": "public_quantity_mana",
            "restriction": null,
            "schema_version": 1,
            "selection": "fixed"
        });
        assert!(
            lower_scalar_mana_output(
                &ctx,
                &agg_ab,
                bad_v5.as_object().unwrap(),
                bad_v5["amount"].as_object().unwrap(),
                &Map::new(),
            )
            .is_err()
        );
    }
}
