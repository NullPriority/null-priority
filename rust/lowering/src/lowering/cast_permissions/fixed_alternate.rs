//! Closed source clauses for fixed nonmana and composite alternative prices.

use super::*;
use _np_rules_native::game::artifacts::cast_permissions::FixedAlternatePayment;
use serde_json::json;

fn cost_error() -> LoweringError {
    LoweringError::native(
        "fixed alternate payment differs from its printed clause or payer's hand cost",
    )
}

fn life_amount(value: &Value) -> Option<u32> {
    let amount = u32::try_from(value["amount"].as_u64()?).ok()?;
    (amount > 0
        && i32::try_from(amount).is_ok()
        && *value
            == json!({
                "kind":"fixed_life_payment","schema_version":1,"amount":amount
            }))
    .then_some(amount)
}

fn hand_query(colors: Value) -> Value {
    json!({"colors_all":colors,"colors_any":[],"controller":null,"exclude_ref":null,
        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,
        "owner":"$actor","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
        "types_all":[],"types_any":[],"zones":["hand"]})
}

fn exact_hand_exile(value: &Value) -> Option<(ManaColor, &'static str)> {
    let [color] = value["predicate"]["colors_all"].as_array()?.as_slice() else {
        return None;
    };
    let symbol = color.as_str()?;
    let (color, name) = match symbol {
        "W" => (ManaColor::White, "white"),
        "U" => (ManaColor::Blue, "blue"),
        "B" => (ManaColor::Black, "black"),
        "R" => (ManaColor::Red, "red"),
        "G" => (ManaColor::Green, "green"),
        _ => return None,
    };
    (*value
        == json!({"schema_version":1,"kind":"zone_change","choice_field":"exile_cards",
        "count":1,"operation":"exile_one_from_hand","predicate":hand_query(json!([symbol]))}))
    .then_some((color, name))
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_alt: &Map<String, Value>,
    raw_cond: &Map<String, Value>,
    condition: &AlternativeCastCondition,
    additional: &[Value],
) -> LoweringResult<Option<AbilityKind>> {
    let (payment, clause, capabilities): (_, _, &[&str]) = match (
        raw_alt["schema_version"].as_u64(),
        additional,
        condition,
    ) {
        (Some(1), [life], AlternativeCastCondition::ControlsBasicLandType { subtype })
            if life["kind"] == "fixed_life_payment" =>
        {
            let amount = life_amount(life).ok_or_else(cost_error)?;
            let (article, land) = match subtype.as_str() {
                "plains" => ("a", "Plains"),
                "island" => ("an", "Island"),
                "swamp" => ("a", "Swamp"),
                "mountain" => ("a", "Mountain"),
                "forest" => ("a", "Forest"),
                _ => return Err(cost_error()),
            };
            (
                FixedAlternatePayment::Life { amount },
                format!(
                    "If you control {article} {land}, you may pay {amount} life rather than pay this spell's mana cost."
                ),
                &[
                    FIXED_PUBLIC_ALT_COST_CAPABILITY,
                    "casting.additional_cost.fixed_life_payment",
                ],
            )
        }
        (Some(3), [life, exile], AlternativeCastCondition::Always)
            if life["kind"] == "fixed_life_payment" =>
        {
            let amount = life_amount(life).ok_or_else(cost_error)?;
            let (color, label) = exact_hand_exile(exile).ok_or_else(cost_error)?;
            (
                FixedAlternatePayment::LifeAndHandExile { amount, color },
                format!(
                    "You may pay {amount} life and exile a {label} card from your hand rather than pay this spell's mana cost."
                ),
                &[
                    FIXED_PUBLIC_ALT_COST_CAPABILITY,
                    "casting.additional_cost.fixed_life_payment",
                    "casting.additional_cost.zone_change.fixed_exile",
                ],
            )
        }
        (Some(1), [discard], AlternativeCastCondition::Always)
            if discard["island_pair"] == true =>
        {
            if *discard
                != json!({"schema_version":11,"kind":"zone_change",
                "choice_field":"discard_cards","count":2,"operation":"discard_one","island_pair":true,
                "predicate":hand_query(json!([]))})
            {
                return Err(cost_error());
            }
            (FixedAlternatePayment::DiscardIslandAndAnother,
                "You may discard an Island card and another card rather than pay this spell's mana cost.".to_owned(),
                &[FIXED_PUBLIC_ALT_COST_CAPABILITY, "casting.alternative_cost.fixed_island_pair_discard"])
        }
        _ => return Ok(None),
    };
    ctx.require_version(6, "fixed alternate payment")?;
    if ability.capability_dependencies.len() != capabilities.len() || !ability.modes.is_empty() {
        return Err(cost_error());
    }
    let Some(handler) = closed_carrier(
        ability,
        &[FIXED_PUBLIC_ALT_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        capabilities,
    )?
    else {
        return Err(cost_error());
    };
    validate_complete_card_carrier(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "alternative_cost",
        ],
        FIXED_PUBLIC_ALT_COST_HANDLER_ID,
        "cast.cost",
        "Fixed alternate payment",
    )?;
    if !has_exact_keys(
        raw_alt,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "condition",
            "cost_text",
            "mana_requirements",
            "additional_costs",
        ],
    ) || raw_alt["kind"] != "plain"
        || !raw_alt["cost_text"].is_null()
        || checked_mana_vector(
            &raw_alt["mana_requirements"],
            true,
            "Fixed alternate payment",
        )? != ZERO_MANA
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(cost_error());
    }
    validate_alternative_cast_condition(raw_cond, condition)?;
    let (line, oracle_line) = validate_ab_line(raw_alt, "Fixed alternate payment")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Fixed alternate payment")?;
    if oracle_line != clause {
        return Err(cost_error());
    }
    wrap_permission(CastPermission::AlternativeFixedPayment {
        condition: condition.clone(),
        payment,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn fixed_life_alternate_price_binds_clauses_and_rejects_changed_debit() {
        let line =
            "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost.";
        let record = CardRecord {
            oracle_id: "fixture".into(),
            name: "Test spell".into(),
            layout: "normal".into(),
            type_line: "Instant".into(),
            oracle_text: line.into(),
            ..Default::default()
        };
        let condition =
            json!({"schema_version":1,"kind":"controls_basic_land_type","basic_land_type":"swamp"});
        let alt = json!({"schema_version":1,"kind":"plain","ability_id":"ab1","line_index":0,
            "oracle_line":line,"cost_text":null,
            "mana_requirements":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":0},
            "condition":condition,"additional_costs":[{"schema_version":1,"kind":"fixed_life_payment","amount":4}]});
        let ability = AbilityIR {
            key: "fixture:static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: "cast.cost".into(),
            active_zone: "all".into(),
            trust_level: "trusted".into(),
            capability_dependencies: vec![
                FIXED_PUBLIC_ALT_COST_CAPABILITY.into(),
                "casting.additional_cost.fixed_life_payment".into(),
            ],
            provenance: json!({"source_span":{"line":1,"start":0,"end":line.len()}}),
            handlers: vec![
                json!({"event":"cast.cost","handler_id":FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                "schema_version":1,"requires_complete_card_program":true,"alternative_cost":alt}),
            ],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "fixture".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text: line.into(),
                type_line: "Instant".into(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let base = LoweringContext::new(&record, &program, 6);
        let source = &program.abilities[0];
        let ctx = base.for_ability(source).unwrap();
        let lower = |raw: &Value| {
            let typed = AlternativeCastCondition::ControlsBasicLandType {
                subtype: "swamp".into(),
            };
            super::lower(
                &ctx,
                source,
                raw.as_object().unwrap(),
                raw["condition"].as_object().unwrap(),
                &typed,
                raw["additional_costs"].as_array().unwrap(),
            )
        };
        assert!(matches!(
            lower(&alt).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::AlternativeFixedPayment {
                    payment: FixedAlternatePayment::Life { amount: 4 },
                    ..
                }
            })
        ));
        let mut wrong = alt;
        wrong["additional_costs"][0]["amount"] = json!(3);
        assert!(lower(&wrong).is_err());
        wrong["additional_costs"][0]["amount"] = json!(4);
        wrong["mana_requirements"]["GENERIC"] = json!(1);
        assert!(lower(&wrong).is_err());
    }
}
