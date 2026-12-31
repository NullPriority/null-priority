//! Dynamic `power`/`toughness` modifier operand lowering for
//! `apply_source_characteristics_until_end_of_turn` and `modify_stats_until_end_of_turn`.
//!
//! Fixed `i32` integers pass at any schema version; all dynamic shapes (`"$x"`, `"$neg_x"`,
//! `public_query_effect_amount`, `cast_x_effect_amount`, `selected_hand_reveal_count`,
//! `current_controller_life_effect_amount`, `controller_experience_counter_count`, and
//! `scalar_effect_amount` with closed origin set) require `schema_version >= 6`.
//!
//! Zero card-name dispatch, zero silent fallbacks.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_i32, exact_keys as has_exact_keys, exact_nonempty_str, exact_str,
    exact_u16, exact_u32, is_version_one, require_v6_version_paren as require_v6,
};
use crate::lowering::instructions::modifiers_keywords::stat_switch::require_exact_object;
use crate::lowering::quantities::lower_public_query;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, QueryQuantity, RoundingMode,
};

const PUBLIC_QUERY_V1_V3_V4_KEYS: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];
const PUBLIC_QUERY_V2_KEYS: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];
const CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const SELECTED_HAND_REVEAL_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const CONTROLLER_LIFE_KEYS: &[&str] = &["binding_id", "coefficient", "kind", "schema_version"];
const CONTROLLER_EXPERIENCE_KEYS: &[&str] = &["kind", "schema_version"];

const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_COUNTER_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_AGGREGATE_KEYS: &[&str] = &[
    "aggregate",
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

fn optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_string()))
}

/// Closed set of observed `scalar_effect_amount` origins for dynamic P/T deltas.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) enum StatScalarOrigin {
    /// sv=1 (characteristic) or sv=2 (counter_name) — *Yew Spirit*, *Hemosymbic Mite*, *Canopy Crawler*.
    SourceCharacteristic {
        characteristic: Option<String>,
        counter_name: Option<String>,
    },
    /// sv=1 — *Keldon Flamesage*, *Arni, Renowned Champion*.
    EventObjectCharacteristic { characteristic: String },
    /// sv=1 — *Subdue*, *Onward // Victory*, *Xenagos, God of Revels*.
    TargetCharacteristic { characteristic: String },
    /// sv=8 — *Erratic Cyclops*, *Manaplasm*, *Livaan, Cultist of Tiamat*.
    CommittedCastSpellManaValue { characteristic: String },
    /// sv=3 with nested `aggregate` object — *Tuya Bearclaw*.
    PublicCharacteristicAggregate { aggregate: Value },
    /// sv=1 with `history_fact` — *Nightmare's Thirst*, *Gumdrop Poisoner*.
    PublicTurnHistory { history_fact: String },
    /// sv=1 — *Field-Tested Frying Pan*.
    CommittedEventAmount,
    /// sv=17 — *Induce Despair*.
    PaidRevealedCreatureCharacteristic { characteristic: String },
    /// sv=13 — *Dina, Soul Steeper*.
    PaidActivationCreatureStat { characteristic: String },
    /// sv=12 — *Demon of Fate's Design*.
    PaidSacrificeManaValue { characteristic: String },
    /// sv=9 — *Call for Blood*.
    PaidSacrificeCreatureStat { characteristic: String },
}

/// Exact typed IR for any `power` or `toughness` operand on
/// `modify_stats_until_end_of_turn` or `apply_source_characteristics_until_end_of_turn`.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum DynamicStatDelta {
    /// Fixed integer delta (allowed pre-v6).
    Fixed(i32),
    /// Legacy string binding `"$x"` (requires v6).
    BoundX,
    /// Legacy string binding `"$neg_x"` (requires v6).
    BoundNegX,
    /// `public_query_effect_amount` (sv=1, 2, 3, 4; e.g. *Magma Sliver*, *Heartlash Cinder*).
    PublicQuery {
        schema_version: u16,
        coefficient: i32,
        binding_id: Option<String>,
        quantity: QueryQuantity,
        arithmetic: Option<AmountArithmetic>,
    },
    /// `cast_x_effect_amount` (sv=1; e.g. *Unwilling Recruit*, *Belbe's Armor*, *Lavaclaw Reaches*).
    CastX { coefficient: i32 },
    /// `selected_hand_reveal_count` (sv=1; e.g. *Scent of Nightshade*).
    SelectedHandRevealCount { coefficient: i32 },
    /// `current_controller_life_effect_amount` (sv=1; e.g. *Loxodon Lifechanter*).
    CurrentControllerLife {
        binding_id: Option<String>,
        coefficient: i32,
    },
    /// `controller_experience_counter_count` (sv=1; e.g. *Azula, Ruthless Firebender*).
    ControllerExperienceCounterCount,
    /// `scalar_effect_amount` with closed origin set (e.g. *Yew Spirit*, *Call for Blood*).
    Scalar {
        schema_version: u16,
        coefficient: i32,
        binding_id: Option<String>,
        origin: StatScalarOrigin,
    },
}

fn require_characteristic(map: &Map<String, Value>, label: &str) -> LoweringResult<String> {
    let ch = exact_nonempty_str(
        map.get("characteristic")
            .ok_or_else(|| err(format!("{label} missing `characteristic`")))?,
        &format!("{label}.characteristic"),
    )?;
    if !matches!(ch, "power" | "toughness" | "mana_value") {
        return Err(err(format!("{label} unsupported characteristic `{ch}`")));
    }
    Ok(ch.to_string())
}

fn parse_scalar_origin(map: &Map<String, Value>) -> LoweringResult<(u16, StatScalarOrigin)> {
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("scalar_effect_amount missing `schema_version`"))?,
        "scalar_effect_amount.schema_version",
    )?;
    let origin = exact_str(
        map.get("origin")
            .ok_or_else(|| err("scalar_effect_amount missing `origin`"))?,
        "scalar_effect_amount.origin",
    )?;

    match (origin, sv) {
        ("source_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "source_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "source_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::SourceCharacteristic {
                    characteristic: Some(ch),
                    counter_name: None,
                },
            ))
        }
        ("source_characteristic", 2) => {
            if !has_exact_keys(map, SCALAR_COUNTER_KEYS) {
                return Err(err(
                    "source_characteristic v2 has unexpected or missing keys",
                ));
            }
            let counter_name =
                exact_nonempty_str(&map["counter_name"], "counter_name")?.to_string();
            Ok((
                sv,
                StatScalarOrigin::SourceCharacteristic {
                    characteristic: None,
                    counter_name: Some(counter_name),
                },
            ))
        }
        ("event_object_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "event_object_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "event_object_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::EventObjectCharacteristic { characteristic: ch },
            ))
        }
        ("target_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "target_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "target_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::TargetCharacteristic { characteristic: ch },
            ))
        }
        ("committed_cast_spell_mana_value", 8) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "committed_cast_spell_mana_value v8 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "committed_cast_spell_mana_value")?;
            Ok((
                sv,
                StatScalarOrigin::CommittedCastSpellManaValue { characteristic: ch },
            ))
        }
        ("public_characteristic_aggregate", 3) => {
            if !has_exact_keys(map, SCALAR_AGGREGATE_KEYS) {
                return Err(err(
                    "public_characteristic_aggregate v3 has unexpected or missing keys",
                ));
            }
            let aggregate = map["aggregate"].clone();
            if !aggregate.is_object() {
                return Err(err(
                    "public_characteristic_aggregate.aggregate must be an object",
                ));
            }
            Ok((
                sv,
                StatScalarOrigin::PublicCharacteristicAggregate { aggregate },
            ))
        }
        ("public_turn_history", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err("public_turn_history v1 has unexpected or missing keys"));
            }
            let history_fact =
                exact_nonempty_str(&map["history_fact"], "history_fact")?.to_string();
            Ok((sv, StatScalarOrigin::PublicTurnHistory { history_fact }))
        }
        ("committed_event_amount", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "committed_event_amount v1 has unexpected or missing keys",
                ));
            }
            Ok((sv, StatScalarOrigin::CommittedEventAmount))
        }
        ("paid_revealed_creature_characteristic", 17) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_revealed_creature_characteristic v17 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_revealed_creature_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::PaidRevealedCreatureCharacteristic { characteristic: ch },
            ))
        }
        ("paid_activation_creature_stat", 13) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_activation_creature_stat v13 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_activation_creature_stat")?;
            Ok((
                sv,
                StatScalarOrigin::PaidActivationCreatureStat { characteristic: ch },
            ))
        }
        ("paid_sacrifice_mana_value", 12) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_sacrifice_mana_value v12 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_sacrifice_mana_value")?;
            Ok((
                sv,
                StatScalarOrigin::PaidSacrificeManaValue { characteristic: ch },
            ))
        }
        ("paid_sacrifice_creature_stat", 9) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_sacrifice_creature_stat v9 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_sacrifice_creature_stat")?;
            Ok((
                sv,
                StatScalarOrigin::PaidSacrificeCreatureStat { characteristic: ch },
            ))
        }
        (other_origin, other_sv) => Err(err(format!(
            "unsupported scalar_effect_amount origin `{other_origin}` at schema_version {other_sv}"
        ))),
    }
}

fn parse_query_arithmetic(map: &Map<String, Value>) -> LoweringResult<Option<AmountArithmetic>> {
    let multiplier = match map.get("multiplier") {
        None | Some(Value::Null) => 1,
        Some(v) => exact_i32(v, "multiplier")?,
    };
    let offset = match map.get("offset") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "amount.offset")?,
    };
    let round_down = match map.get("divide_round_down") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_down")?),
    };
    let round_up = match map.get("divide_round_up") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_up")?),
    };
    let (divisor, rounding) = match (round_down, round_up) {
        (None, None) => (None, None),
        (Some(d), None) => (Some(d), Some(RoundingMode::Down)),
        (None, Some(d)) => (Some(d), Some(RoundingMode::Up)),
        (Some(_), Some(_)) => {
            return Err(err(
                "amount cannot specify both divide_round_down and divide_round_up",
            ));
        }
    };
    let arithmetic = AmountArithmetic {
        multiplier,
        offset,
        divisor,
        rounding,
    };
    if arithmetic.is_identity() {
        return Ok(None);
    }
    arithmetic
        .validate()
        .map_err(|validation_err| err(validation_err.to_string()))?;
    Ok(Some(arithmetic))
}

fn lower_public_query_with_arithmetic(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<(QueryQuantity, Option<AmountArithmetic>)> {
    if let Some(qmap) = raw.as_object() {
        let is_devotion = matches!(
            qmap.get("reduction").and_then(Value::as_str),
            Some("devotion" | "colored_mana_symbols")
        );
        if !is_devotion
            && (qmap.contains_key("multiplier")
                || qmap.contains_key("offset")
                || qmap.contains_key("divide_round_down")
                || qmap.contains_key("divide_round_up"))
        {
            let arithmetic = parse_query_arithmetic(qmap)?;
            let mut stripped = qmap.clone();
            for key in [
                "multiplier",
                "offset",
                "divide_round_down",
                "divide_round_up",
            ] {
                stripped.remove(key);
            }
            let quantity = lower_public_query(&Value::Object(stripped), schema_version)?;
            return Ok((quantity, arithmetic));
        }
    }
    Ok((lower_public_query(raw, schema_version)?, None))
}

/// Parse and strictly validate a `power` or `toughness` operand on
/// `modify_stats_until_end_of_turn` or `apply_source_characteristics_until_end_of_turn`.
///
/// Fixed `i32` integers pass at any schema version; all dynamic shapes require `schema_version >= 6`.
pub(crate) fn parse_dynamic_stat_delta(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DynamicStatDelta> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(DynamicStatDelta::Fixed(exact_i32(raw, "stat_delta")?));
    }

    require_v6(schema_version, "dynamic stat delta")?;

    if let Some(s) = raw.as_str() {
        return match s {
            "$x" => Ok(DynamicStatDelta::BoundX),
            "$neg_x" => Ok(DynamicStatDelta::BoundNegX),
            other => Err(err(format!("unsupported stat delta string `{other}`"))),
        };
    }

    let map = require_exact_object(raw, "stat_delta")?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err("dynamic stat delta missing `kind`"))?,
        "stat_delta.kind",
    )?;

    match kind {
        "public_query_effect_amount" => {
            let sv = exact_u16(
                map.get("schema_version")
                    .ok_or_else(|| err("public_query_effect_amount missing `schema_version`"))?,
                "public_query_effect_amount.schema_version",
            )?;
            let binding_id = match sv {
                1 | 3 | 4 => {
                    if !has_exact_keys(map, PUBLIC_QUERY_V1_V3_V4_KEYS) {
                        return Err(err(format!(
                            "public_query_effect_amount v{sv} has unexpected or missing keys"
                        )));
                    }
                    None
                }
                2 => {
                    if !has_exact_keys(map, PUBLIC_QUERY_V2_KEYS) {
                        return Err(err(
                            "public_query_effect_amount v2 has unexpected or missing keys",
                        ));
                    }
                    optional_nonempty_str(&map["binding_id"], "binding_id")?
                }
                other => {
                    return Err(err(format!(
                        "unsupported public_query_effect_amount schema_version {other}"
                    )));
                }
            };
            let coefficient = exact_i32(&map["coefficient"], "coefficient")?;
            let (quantity, arithmetic) =
                lower_public_query_with_arithmetic(&map["quantity"], schema_version)?;
            Ok(DynamicStatDelta::PublicQuery {
                schema_version: sv,
                coefficient,
                binding_id,
                quantity,
                arithmetic,
            })
        }
        "cast_x_effect_amount" => {
            if !has_exact_keys(map, CAST_X_KEYS) || !is_version_one(&map["schema_version"]) {
                return Err(err("cast_x_effect_amount must match strict v1 shape"));
            }
            Ok(DynamicStatDelta::CastX {
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "selected_hand_reveal_count" => {
            if !has_exact_keys(map, SELECTED_HAND_REVEAL_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(err("selected_hand_reveal_count must match strict v1 shape"));
            }
            Ok(DynamicStatDelta::SelectedHandRevealCount {
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "current_controller_life_effect_amount" => {
            if !has_exact_keys(map, CONTROLLER_LIFE_KEYS) || !is_version_one(&map["schema_version"])
            {
                return Err(err(
                    "current_controller_life_effect_amount must match strict v1 shape",
                ));
            }
            Ok(DynamicStatDelta::CurrentControllerLife {
                binding_id: optional_nonempty_str(&map["binding_id"], "binding_id")?,
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "controller_experience_counter_count" => {
            if !has_exact_keys(map, CONTROLLER_EXPERIENCE_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(err(
                    "controller_experience_counter_count must match strict v1 shape",
                ));
            }
            Ok(DynamicStatDelta::ControllerExperienceCounterCount)
        }
        "scalar_effect_amount" => {
            let (sv, origin) = parse_scalar_origin(map)?;
            let coefficient = exact_i32(&map["coefficient"], "coefficient")?;
            let binding_id = optional_nonempty_str(&map["binding_id"], "binding_id")?;
            Ok(DynamicStatDelta::Scalar {
                schema_version: sv,
                coefficient,
                binding_id,
                origin,
            })
        }
        other => Err(err(format!(
            "unsupported dynamic stat delta kind `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn dynamic_stat_delta_parses_yew_spirit_and_magma_sliver_and_gates_pre_v6() {
        assert_eq!(
            parse_dynamic_stat_delta(&json!(-2), 1).expect("fixed passes pre-v6"),
            DynamicStatDelta::Fixed(-2)
        );

        let yew_spirit = json!({
            "binding_id": "front:front:n1:scalar:x:361777dc2e4c9081376db1a2",
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 1
        });
        assert!(
            parse_dynamic_stat_delta(&yew_spirit, 5).is_err(),
            "pre-v6 must fail"
        );
        let parsed_yew = parse_dynamic_stat_delta(&yew_spirit, 6).expect("Yew Spirit");
        match parsed_yew {
            DynamicStatDelta::Scalar {
                schema_version: 1,
                coefficient: 1,
                origin:
                    StatScalarOrigin::SourceCharacteristic {
                        characteristic: Some(ref ch),
                        counter_name: None,
                    },
                ..
            } => assert_eq!(ch, "power"),
            other => panic!("unexpected variant: {other:?}"),
        }

        let magma_sliver = json!({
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
                    "subtypes_all": ["sliver"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "all_zones"
            },
            "schema_version": 1
        });
        assert!(parse_dynamic_stat_delta(&magma_sliver, 5).is_err());
        match parse_dynamic_stat_delta(&magma_sliver, 6).expect("Magma Sliver") {
            DynamicStatDelta::PublicQuery {
                schema_version: 1,
                coefficient: 1,
                binding_id: None,
                arithmetic: None,
                ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }
    }

    #[test]
    fn dynamic_stat_delta_public_query_preserves_offset_and_rejects_invalid_arithmetic() {
        let sv7_delta = |literal_name: &str, offset: Value, multiplier: i32| {
            json!({
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "literal_name": literal_name,
                    "mana_colors": [],
                    "multiplier": multiplier,
                    "offset": offset,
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
                        "token": false,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["graveyard"]
                    },
                    "reduction": "object_count",
                    "schema_version": 7,
                    "scope": "all_zones"
                },
                "schema_version": 1
            })
        };

        // Positive offset (Kjeldoran War Cry: +1, Muscle Burst: +3).
        match parse_dynamic_stat_delta(&sv7_delta("Kjeldoran War Cry", json!(1), 1), 6)
            .expect("positive offset 1")
        {
            DynamicStatDelta::PublicQuery {
                schema_version: 1,
                coefficient: 1,
                binding_id: None,
                arithmetic:
                    Some(AmountArithmetic {
                        multiplier: 1,
                        offset: 1,
                        divisor: None,
                        rounding: None,
                    }),
                ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }

        match parse_dynamic_stat_delta(&sv7_delta("Muscle Burst", json!(3), 1), 6)
            .expect("positive offset 3")
        {
            DynamicStatDelta::PublicQuery {
                arithmetic:
                    Some(AmountArithmetic {
                        multiplier: 1,
                        offset: 3,
                        divisor: None,
                        rounding: None,
                    }),
                ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }

        // Negative offset is preserved without semantic loss.
        match parse_dynamic_stat_delta(&sv7_delta("Muscle Burst", json!(-2), 1), 6)
            .expect("negative offset")
        {
            DynamicStatDelta::PublicQuery {
                arithmetic:
                    Some(AmountArithmetic {
                        multiplier: 1,
                        offset: -2,
                        divisor: None,
                        rounding: None,
                    }),
                ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }

        // Identity offset (0) with multiplier 1 collapses to None.
        match parse_dynamic_stat_delta(&sv7_delta("Accumulated Knowledge", json!(0), 1), 6)
            .expect("zero offset")
        {
            DynamicStatDelta::PublicQuery {
                arithmetic: None, ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }

        // Invalid offset type and zero multiplier fail closed.
        assert!(parse_dynamic_stat_delta(&sv7_delta("Muscle Burst", json!("bad"), 1), 6).is_err());
        assert!(parse_dynamic_stat_delta(&sv7_delta("Muscle Burst", json!(3), 0), 6).is_err());
    }

    #[test]
    fn dynamic_stat_delta_supports_bound_x_and_rejects_unknown_origin() {
        assert_eq!(
            parse_dynamic_stat_delta(&json!("$x"), 6).expect("$x"),
            DynamicStatDelta::BoundX
        );
        assert_eq!(
            parse_dynamic_stat_delta(&json!("$neg_x"), 6).expect("$neg_x"),
            DynamicStatDelta::BoundNegX
        );
        assert!(parse_dynamic_stat_delta(&json!("$x"), 5).is_err());
        assert!(parse_dynamic_stat_delta(&json!("$y"), 6).is_err());

        let unknown_origin = json!({
            "binding_id": null,
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "not_a_real_origin",
            "schema_version": 1
        });
        assert!(parse_dynamic_stat_delta(&unknown_origin, 6).is_err());
    }
}
