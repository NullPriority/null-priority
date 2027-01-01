//! Strict parser, validator, typed specs, and lowering for
//! `alternative_additional_cost`.
//!
//! Extracted verbatim from `lowering/w8_cost_addons.rs`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, card_type_from_name, err, exact_str, exact_u16, exact_u32,
    require_v6_version as require_v6,
};
use crate::lowering::costs::additional::{
    expect_exact_keys, expect_obj, expect_string_vec, parse_exact_mana_map,
    validate_raw_predicate_shape,
};
use crate::lowering::costs::other_query_fields_are_default;
use crate::lowering::predicates::lower_object_predicate;
use crate::lowering::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::cost::{AlternativeCostOption, ObjectCost};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use _np_rules_native::game::artifacts::{CardType, ManaCost};
use _np_rules_native::game::state::Zone;

// ---------------------------------------------------------------------------
// 11. `alternative_additional_cost` (40 cards, 7 option kinds)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum AlternativeAdditionalOption {
    FixedManaPayment {
        requirements: ManaCost,
    },
    ZoneChange {
        choice_field: String,
        count: u16,
        operation: String,
        predicate_json: Value,
    },
    RevealFromHand {
        subtype: String,
    },
    Behold {
        subtype: String,
    },
    FixedLifePayment {
        amount: u16,
    },
    CounterPlacement {
        amount: u16,
        choice_field: String,
        counter: String,
        predicate_json: Value,
    },
    FixedTap {
        count: u16,
        permanent_types: Vec<String>,
    },
}

impl AlternativeAdditionalOption {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::FixedManaPayment { .. } => Ok(()),
            Self::ZoneChange {
                choice_field,
                count,
                operation,
                predicate_json,
            } => {
                if choice_field.is_empty() || operation.is_empty() || *count == 0 {
                    return Err(err(
                        "alternative_additional_cost zone_change requires non-empty choice_field/operation and count >= 1",
                    ));
                }
                validate_raw_predicate_shape(
                    predicate_json,
                    "alternative_additional_cost.zone_change.predicate",
                )
            }
            Self::RevealFromHand { subtype } | Self::Behold { subtype } => {
                if subtype.is_empty() {
                    return Err(err("alternative_additional_cost subtype must be non-empty"));
                }
                Ok(())
            }
            Self::FixedLifePayment { amount } => {
                if *amount == 0 {
                    return Err(err(
                        "alternative_additional_cost fixed_life_payment.amount must be >= 1",
                    ));
                }
                Ok(())
            }
            Self::CounterPlacement {
                amount,
                choice_field,
                counter,
                predicate_json,
            } => {
                if *amount == 0 || choice_field.is_empty() || counter.is_empty() {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires amount >= 1 and non-empty choice_field/counter",
                    ));
                }
                validate_raw_predicate_shape(
                    predicate_json,
                    "alternative_additional_cost.counter_placement.predicate",
                )
            }
            Self::FixedTap {
                count,
                permanent_types,
            } => {
                if *count == 0 || permanent_types.is_empty() {
                    return Err(err(
                        "alternative_additional_cost fixed_tap requires count >= 1 and non-empty permanent_types",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AlternativeAdditionalCostSpec {
    pub(crate) options: [AlternativeAdditionalOption; 2],
}

fn parse_alternative_option(
    value: &Value,
    label: &str,
) -> LoweringResult<AlternativeAdditionalOption> {
    let map = expect_obj(value, label)?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err(format!("{label} missing required key `kind`")))?,
        &format!("{label}.kind"),
    )?;
    let opt = match kind {
        "fixed_mana_payment" => {
            expect_exact_keys(map, &["kind", "requirements", "schema_version"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedManaPayment {
                requirements: parse_exact_mana_map(
                    &map["requirements"],
                    &format!("{label}.requirements"),
                )?,
            }
        }
        "zone_change" => {
            expect_exact_keys(
                map,
                &[
                    "choice_field",
                    "count",
                    "kind",
                    "operation",
                    "predicate",
                    "schema_version",
                ],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::ZoneChange {
                choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
                    .to_string(),
                count: exact_u16(&map["count"], &format!("{label}.count"))?,
                operation: exact_str(&map["operation"], &format!("{label}.operation"))?.to_string(),
                predicate_json: map["predicate"].clone(),
            }
        }
        "reveal_from_hand" => {
            expect_exact_keys(map, &["kind", "schema_version", "subtype"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::RevealFromHand {
                subtype: exact_str(&map["subtype"], &format!("{label}.subtype"))?.to_string(),
            }
        }
        "behold" => {
            expect_exact_keys(map, &["kind", "schema_version", "subtype"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::Behold {
                subtype: exact_str(&map["subtype"], &format!("{label}.subtype"))?.to_string(),
            }
        }
        "fixed_life_payment" => {
            expect_exact_keys(map, &["amount", "kind", "schema_version"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedLifePayment {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            }
        }
        "counter_placement" => {
            expect_exact_keys(
                map,
                &[
                    "amount",
                    "choice_field",
                    "counter",
                    "kind",
                    "predicate",
                    "schema_version",
                ],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 2 {
                return Err(err(format!("{label}.schema_version must be 2")));
            }
            AlternativeAdditionalOption::CounterPlacement {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
                choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
                    .to_string(),
                counter: exact_str(&map["counter"], &format!("{label}.counter"))?.to_string(),
                predicate_json: map["predicate"].clone(),
            }
        }
        "fixed_tap" => {
            expect_exact_keys(
                map,
                &["count", "kind", "permanent_types", "schema_version"],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedTap {
                count: exact_u16(&map["count"], &format!("{label}.count"))?,
                permanent_types: expect_string_vec(
                    &map["permanent_types"],
                    &format!("{label}.permanent_types"),
                    false,
                )?,
            }
        }
        other => {
            return Err(err(format!(
                "{label} unsupported alternative_additional_cost option kind {other:?}"
            )));
        }
    };
    opt.validate()?;
    Ok(opt)
}

impl AlternativeAdditionalCostSpec {
    /// Convert this parsed alternative additional cost spec into a validated
    /// `ObjectCost::Alternative` artifact matching `artifacts/cost.rs`.
    pub(crate) fn to_object_cost(&self, schema_version: u16) -> LoweringResult<ObjectCost> {
        require_v6(schema_version, "alternative_additional_cost")?;
        let opt0 = self.options[0].to_artifact_option(schema_version)?;
        let opt1 = self.options[1].to_artifact_option(schema_version)?;
        if opt0 == opt1 {
            return Err(err(
                "alternative_additional_cost options must be distinct",
            ));
        }
        let cost = ObjectCost::Alternative {
            options: Box::new([opt0, opt1]),
        };
        cost.validate(false).map_err(|e| err(e.to_string()))?;
        Ok(cost)
    }
}

fn validate_alt_subtype(subtype: &str) -> LoweringResult<String> {
    if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != subtype {
        return Err(err(
            "alternative_additional_cost subtype must be a nonempty normalized lowercase string",
        ));
    }
    Ok(subtype.to_string())
}

fn lower_alt_zone_change_object_cost(
    choice_field: &str,
    count: u16,
    operation: &str,
    predicate_json: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if count == 0 {
        return Err(err(
            "alternative_additional_cost zone_change requires count >= 1",
        ));
    }
    let raw_pred = expect_obj(
        predicate_json,
        "alternative_additional_cost.zone_change.predicate",
    )?;
    match (operation, choice_field) {
        ("sacrifice_one", "sacrifice_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
            let controller = raw_pred.get("controller").and_then(Value::as_str);
            let types_any = raw_pred
                .get("types_any")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if count == 1
                && zones.is_some()
                && controller == Some("$actor")
                && types_any.is_some()
                && known == Some(true)
                && other_query_fields_are_default(
                    raw_pred,
                    &["zones", "controller", "types_any", "known_to_actor"],
                )
            {
                return Ok(ObjectCost::Sacrifice {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                });
            }
            if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost sacrifice requires controlled permanents on the battlefield",
                ));
            }
            let mut cleaned = raw_pred.clone();
            cleaned.remove("known_to_actor");
            cleaned.remove("controller");
            let predicate = lower_object_predicate(
                &Value::Object(cleaned),
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?;
            let term = SelectedCost {
                operation: SelectedOperation::Sacrifice,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: Some(predicate),
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        ("discard_one", "discard_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
            let owner = raw_pred.get("owner").and_then(Value::as_str);
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost discard requires cards in the payer's hand",
                ));
            }
            let is_default = other_query_fields_are_default(
                raw_pred,
                &["zones", "owner", "known_to_actor"],
            );
            if count == 1 && is_default {
                return Ok(ObjectCost::Discard);
            }
            let predicate = if is_default {
                None
            } else {
                let mut cleaned = raw_pred.clone();
                cleaned.remove("owner");
                cleaned.remove("known_to_actor");
                Some(lower_object_predicate(
                    &Value::Object(cleaned),
                    &[Zone::Hand],
                    ControllerRelation::Any,
                    false,
                    schema_version,
                    false,
                    false,
                )?)
            };
            let term = SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count,
                predicate,
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        (
            op @ ("exile_one_from_graveyard"
            | "exile_one_from_hand"
            | "exile_one_from_battlefield"),
            _,
        ) => {
            let (access, expected_zone, expected_zone_name, source_relation, requires_controller) =
                match op {
                    "exile_one_from_graveyard" => (
                        PayerAccess::OwnGraveyard,
                        Zone::Graveyard,
                        "graveyard",
                        SourceRelation::Another,
                        false,
                    ),
                    "exile_one_from_hand" => (
                        PayerAccess::OwnHand,
                        Zone::Hand,
                        "hand",
                        SourceRelation::Another,
                        false,
                    ),
                    _ => (
                        PayerAccess::ControlledBattlefield,
                        Zone::Battlefield,
                        "battlefield",
                        SourceRelation::Eligible,
                        true,
                    ),
                };
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone_name));
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            let predicate = if requires_controller {
                let controller = raw_pred.get("controller").and_then(Value::as_str);
                if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                    return Err(err(
                        "alternative_additional_cost exile requires controlled permanents on the battlefield",
                    ));
                }
                let mut cleaned = raw_pred.clone();
                cleaned.remove("controller");
                cleaned.remove("known_to_actor");
                Some(lower_object_predicate(
                    &Value::Object(cleaned),
                    &[expected_zone],
                    ControllerRelation::Any,
                    false,
                    schema_version,
                    false,
                    false,
                )?)
            } else {
                let owner = raw_pred.get("owner").and_then(Value::as_str);
                if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                    return Err(err(format!(
                        "alternative_additional_cost exile requires cards in the payer's own {expected_zone_name}"
                    )));
                }
                if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
                    None
                } else {
                    let mut cleaned = raw_pred.clone();
                    cleaned.remove("owner");
                    cleaned.remove("known_to_actor");
                    Some(lower_object_predicate(
                        &Value::Object(cleaned),
                        &[expected_zone],
                        ControllerRelation::Any,
                        false,
                        schema_version,
                        false,
                        false,
                    )?)
                }
            };
            let term = SelectedCost {
                operation: SelectedOperation::Exile,
                access,
                source_relation,
                count,
                predicate,
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        ("return_one_to_owner_hand", "return_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
            let controller = raw_pred.get("controller").and_then(Value::as_str);
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost return_one_to_owner_hand requires controlled permanents on the battlefield",
                ));
            }
            let mut cleaned = raw_pred.clone();
            cleaned.remove("controller");
            cleaned.remove("known_to_actor");
            let predicate = lower_object_predicate(
                &Value::Object(cleaned),
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?;
            let term = SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: Some(predicate),
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        _ => Err(err(format!(
            "alternative_additional_cost unsupported zone_change operation/choice_field ({operation:?}, {choice_field:?})"
        ))),
    }
}

impl AlternativeAdditionalOption {
    /// Convert a single parsed alternative option into the typed
    /// `AlternativeCostOption` branch expected by `ObjectCost::Alternative`.
    pub(crate) fn to_artifact_option(
        &self,
        schema_version: u16,
    ) -> LoweringResult<AlternativeCostOption> {
        require_v6(schema_version, "alternative_additional_cost")?;
        match self {
            Self::FixedManaPayment { requirements } => {
                if requirements.generic == 0 && requirements.colored.iter().all(|&c| c == 0) {
                    return Err(err(
                        "alternative_additional_cost fixed_mana_payment must be nonzero",
                    ));
                }
                Ok(AlternativeCostOption::Mana(*requirements))
            }
            Self::ZoneChange {
                choice_field,
                count,
                operation,
                predicate_json,
            } => Ok(AlternativeCostOption::Object(
                lower_alt_zone_change_object_cost(
                    choice_field,
                    *count,
                    operation,
                    predicate_json,
                    schema_version,
                )?,
            )),
            Self::RevealFromHand { subtype } => Ok(AlternativeCostOption::RevealFromHand {
                subtype: validate_alt_subtype(subtype)?,
            }),
            Self::Behold { subtype } => Ok(AlternativeCostOption::Behold {
                subtype: validate_alt_subtype(subtype)?,
            }),
            Self::FixedLifePayment { amount } => {
                if *amount == 0 {
                    return Err(err(
                        "alternative_additional_cost fixed_life_payment.amount must be >= 1",
                    ));
                }
                Ok(AlternativeCostOption::Object(ObjectCost::LifePayment {
                    amount: u32::from(*amount),
                }))
            }
            Self::CounterPlacement {
                amount,
                choice_field,
                counter,
                predicate_json,
            } => {
                if *amount == 0 || choice_field.is_empty() || counter.is_empty() {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires amount >= 1 and non-empty choice_field/counter",
                    ));
                }
                let counter_kind = lower_counter_kind(counter, schema_version)?;
                let raw_pred = expect_obj(
                    predicate_json,
                    "alternative_additional_cost.counter_placement.predicate",
                )?;
                let zones = raw_pred
                    .get("zones")
                    .and_then(Value::as_array)
                    .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
                let controller = raw_pred.get("controller").and_then(Value::as_str);
                let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires controlled permanents on the battlefield",
                    ));
                }
                let mut cleaned = raw_pred.clone();
                cleaned.remove("controller");
                cleaned.remove("known_to_actor");
                let predicate = lower_object_predicate(
                    &Value::Object(cleaned),
                    &[Zone::Battlefield],
                    ControllerRelation::ContextController,
                    false,
                    schema_version,
                    false,
                    false,
                )?;
                Ok(AlternativeCostOption::CounterPlacement {
                    amount: *amount,
                    counter: counter_kind,
                    predicate,
                })
            }
            Self::FixedTap {
                count,
                permanent_types,
            } => {
                if *count == 0 || permanent_types.is_empty() {
                    return Err(err(
                        "alternative_additional_cost fixed_tap requires count >= 1 and non-empty permanent_types",
                    ));
                }
                let mut parsed_types = Vec::with_capacity(permanent_types.len());
                for name in permanent_types {
                    let card_type = card_type_from_name(name).ok_or_else(|| {
                        err(format!(
                            "alternative_additional_cost fixed_tap unsupported permanent type {name:?}"
                        ))
                    })?;
                    if !matches!(
                        card_type,
                        CardType::Artifact
                            | CardType::Battle
                            | CardType::Creature
                            | CardType::Enchantment
                            | CardType::Land
                            | CardType::Planeswalker
                    ) {
                        return Err(err(format!(
                            "alternative_additional_cost fixed_tap permanent type {name:?} is not a permanent card type"
                        )));
                    }
                    parsed_types.push(card_type);
                }
                let (types_all, types_any) = if parsed_types.len() == 1 {
                    (parsed_types, Vec::new())
                } else {
                    (Vec::new(), parsed_types)
                };
                let predicate = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_all,
                    types_any,
                    ..ObjectPredicate::default()
                };
                let term = SelectedCost {
                    operation: SelectedOperation::Tap,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: *count,
                    predicate: Some(predicate),
                };
                term.validate().map_err(|e| err(e.to_string()))?;
                Ok(AlternativeCostOption::Object(ObjectCost::Selected { term }))
            }
        }
    }
}

/// Parse and lower a schema-v6 `alternative_additional_cost` descriptor directly
/// into a validated `ObjectCost::Alternative`.
pub(crate) fn lower_alternative_additional_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ObjectCost> {
    parse_alternative_additional_cost(schema_version, map)?.to_object_cost(schema_version)
}

#[cfg(test)]
#[test]
fn legendary_sacrifice_or_mana_keeps_the_supertype_and_price() {
    let mut raw = serde_json::json!({
        "kind":"alternative_additional_cost","schema_version":1,
        "options":[
            {"kind":"zone_change","schema_version":1,"operation":"sacrifice_one",
             "choice_field":"sacrifice_cards","count":1,
             "predicate":{"zones":["battlefield"],"controller":"$actor","owner":null,
                 "exclude_ref":null,"include_phased_out":false,"known_to_actor":true,
                 "types_any":[],"types_all":["creature"],"excluded_types":[],
                 "supertypes_all":["legendary"],"subtypes_all":[],"colors_all":[],
                 "colors_any":[],"keywords_all":[],"token":null,"tapped":null}},
            {"kind":"fixed_mana_payment","schema_version":1,
             "requirements":{"GENERIC":2,"R":0,"C":0,"G":0,"W":0,"U":0,"B":0}}
        ]
    });
    assert!(lower_alternative_additional_cost(5, raw.as_object().unwrap()).is_err());
    let cost = lower_alternative_additional_cost(6, raw.as_object().unwrap()).unwrap();
    let [AlternativeCostOption::Object(ObjectCost::Selected { term }), AlternativeCostOption::Mana(mana)] =
        cost.alternative_options().unwrap() else { panic!("expected sacrifice or mana") };
    assert_eq!(term.operation, SelectedOperation::Sacrifice);
    assert_eq!(term.access, PayerAccess::ControlledBattlefield);
    let pred = term.predicate.as_ref().unwrap();
    assert_eq!(pred.types_all, [CardType::Creature]);
    assert_eq!(pred.legendary, Some(true));
    assert_eq!(mana.generic, 2);
    raw["options"][0]["predicate"]["controller"] = serde_json::json!("$opponent");
    assert!(lower_alternative_additional_cost(6, raw.as_object().unwrap()).is_err());
}

pub(crate) fn parse_alternative_additional_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<AlternativeAdditionalCostSpec> {
    require_v6(schema_version, "alternative_additional_cost")?;
    expect_exact_keys(
        map,
        &["kind", "options", "schema_version"],
        "alternative_additional_cost",
    )?;
    if exact_str(&map["kind"], "alternative_additional_cost.kind")? != "alternative_additional_cost"
    {
        return Err(err(
            "alternative_additional_cost.kind must be `alternative_additional_cost`",
        ));
    }
    if exact_u32(
        &map["schema_version"],
        "alternative_additional_cost.schema_version",
    )? != 1
    {
        return Err(err("alternative_additional_cost.schema_version must be 1"));
    }
    let opts = map["options"]
        .as_array()
        .ok_or_else(|| err("alternative_additional_cost.options must be an array"))?;
    if opts.len() != 2 {
        return Err(err(format!(
            "alternative_additional_cost.options requires exactly 2 options, got {}",
            opts.len()
        )));
    }
    Ok(AlternativeAdditionalCostSpec {
        options: [
            parse_alternative_option(&opts[0], "alternative_additional_cost.options[0]")?,
            parse_alternative_option(&opts[1], "alternative_additional_cost.options[1]")?,
        ],
    })
}

