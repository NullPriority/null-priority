//! Strict parser, validator, and typed specs for `casting.cost.splice.v1`.
//!
//! Extracted verbatim from `lowering/w8_cost_addons.rs`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_str, exact_u16, exact_u32, require_v6_version as require_v6,
};
use crate::lowering::costs::additional::{
    expect_exact_keys, expect_obj, expect_string_vec, parse_exact_mana_map,
    validate_cast_cost_envelope, validate_raw_predicate_shape,
};
use crate::lowering::predicates::lower_object_predicate;
use _np_rules_native::game::artifacts::ManaCost;
use _np_rules_native::game::artifacts::cost::{
    SpliceCostSpec as RuntimeSpliceCostSpec, SpliceQuality as RuntimeSpliceQuality,
    SpliceTapCostSpec as RuntimeSpliceTapCostSpec, SpliceZoneChangeOp as RuntimeSpliceZoneChangeOp,
    SpliceZoneChangeSpec as RuntimeSpliceZoneChangeSpec,
};
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::state::Zone;

pub(crate) const SPLICE_HANDLER_ID: &str = "casting.cost.splice.v1";

// ---------------------------------------------------------------------------
// 2. `casting.cost.splice.v1` (29 cards: 28 v1 + 1 v2)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SpliceQuality {
    Arcane,
    InstantOrSorcery,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SpliceZoneChangeOp {
    ExileOneFromGraveyard,
    ReturnOneToOwnerHand,
    SacrificeOne,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpliceZoneChangeSpec {
    pub(crate) choice_field: String,
    pub(crate) count: u16,
    pub(crate) operation: SpliceZoneChangeOp,
    pub(crate) predicate_json: Value,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpliceTapCostSpec {
    pub(crate) colors_all: Vec<String>,
    pub(crate) count: u16,
    pub(crate) permanent_types: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpliceCostSpec {
    pub(crate) quality: SpliceQuality,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) mana: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) zone_change: Option<SpliceZoneChangeSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) tap: Option<SpliceTapCostSpec>,
}

impl SpliceCostSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        let present_count = usize::from(self.mana.is_some())
            + usize::from(self.zone_change.is_some())
            + usize::from(self.tap.is_some());
        if present_count == 0 {
            return Err(err(
                "splice cost must specify at least one of mana, zone_change, or tap",
            ));
        }
        if let Some(ref zc) = self.zone_change {
            if zc.count == 0 {
                return Err(err("splice.zone_change.count must be >= 1"));
            }
            if zc.choice_field.is_empty() {
                return Err(err("splice.zone_change.choice_field must be non-empty"));
            }
            validate_raw_predicate_shape(&zc.predicate_json, "splice.zone_change.predicate")?;
        }
        if let Some(ref tap) = self.tap {
            if tap.count == 0 {
                return Err(err("splice.tap.count must be >= 1"));
            }
            if tap.permanent_types.is_empty() {
                return Err(err("splice.tap.permanent_types must be non-empty"));
            }
        }
        Ok(())
    }
}

fn parse_splice_zone_change(value: &Value, label: &str) -> LoweringResult<SpliceZoneChangeSpec> {
    let map = expect_obj(value, label)?;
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
    if exact_str(&map["kind"], &format!("{label}.kind"))? != "zone_change" {
        return Err(err(format!("{label}.kind must be `zone_change`")));
    }
    let version = exact_u32(&map["schema_version"], &format!("{label}.schema_version"))?;
    if version != 1 {
        // The v6 producer defines one closed battlefield return cost. Its
        // actor-relative live color and type restriction remain on the operand.
        let blue_return = serde_json::json!({
            "schema_version":6,"kind":"zone_change","choice_field":"return_cards",
            "count":1,"operation":"return_one_to_owner_hand","predicate":{
                "zones":["battlefield"],"types_all":["creature"],"types_any":[],"excluded_types":[],
                "controller":"$actor","owner":null,"colors_all":["U"],"colors_any":[],
                "subtypes_all":[],"supertypes_all":[],"keywords_all":[],
                "exclude_ref":null,"include_phased_out":false,"known_to_actor":true,"tapped":null,"token":null,
            },
        });
        if Some(map) != blue_return.as_object() {
            return Err(err(format!("{label} requires the exact v6 blue creature return cost")));
        }
    }
    let operation = match exact_str(&map["operation"], &format!("{label}.operation"))? {
        "exile_one_from_graveyard" => SpliceZoneChangeOp::ExileOneFromGraveyard,
        "return_one_to_owner_hand" => SpliceZoneChangeOp::ReturnOneToOwnerHand,
        "sacrifice_one" => SpliceZoneChangeOp::SacrificeOne,
        other => {
            return Err(err(format!(
                "{label}.operation unsupported value {other:?}"
            )));
        }
    };
    validate_raw_predicate_shape(&map["predicate"], &format!("{label}.predicate"))?;
    Ok(SpliceZoneChangeSpec {
        choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
            .to_string(),
        count: exact_u16(&map["count"], &format!("{label}.count"))?,
        operation,
        predicate_json: map["predicate"].clone(),
    })
}

fn parse_splice_tap(value: &Value, label: &str) -> LoweringResult<SpliceTapCostSpec> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(
        map,
        &[
            "colors_all",
            "count",
            "kind",
            "permanent_types",
            "schema_version",
        ],
        label,
    )?;
    if exact_str(&map["kind"], &format!("{label}.kind"))? != "fixed_tap" {
        return Err(err(format!("{label}.kind must be `fixed_tap`")));
    }
    if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 3 {
        return Err(err(format!("{label}.schema_version must be 3")));
    }
    Ok(SpliceTapCostSpec {
        colors_all: expect_string_vec(&map["colors_all"], &format!("{label}.colors_all"), false)?,
        count: exact_u16(&map["count"], &format!("{label}.count"))?,
        permanent_types: expect_string_vec(
            &map["permanent_types"],
            &format!("{label}.permanent_types"),
            false,
        )?,
    })
}

pub(crate) fn parse_splice_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SpliceCostSpec> {
    require_v6(schema_version, SPLICE_HANDLER_ID)?;
    validate_cast_cost_envelope(map, SPLICE_HANDLER_ID, "splice")?;
    let sp = expect_obj(&map["splice"], "splice")?;
    let inner_sv = exact_u32(
        sp.get("schema_version")
            .ok_or_else(|| err("splice missing required key `schema_version`"))?,
        "splice.schema_version",
    )?;
    let tap = match inner_sv {
        1 => {
            expect_exact_keys(
                sp,
                &["mana", "quality", "schema_version", "zone_change"],
                "splice(v1)",
            )?;
            None
        }
        2 => {
            expect_exact_keys(
                sp,
                &["mana", "quality", "schema_version", "tap", "zone_change"],
                "splice(v2)",
            )?;
            if sp["tap"].is_null() {
                None
            } else {
                Some(parse_splice_tap(&sp["tap"], "splice.tap")?)
            }
        }
        other => return Err(err(format!("splice unsupported schema_version {other}"))),
    };
    let quality = match exact_str(&sp["quality"], "splice.quality")? {
        "arcane" => SpliceQuality::Arcane,
        "instant_or_sorcery" => SpliceQuality::InstantOrSorcery,
        other => return Err(err(format!("splice unsupported quality {other:?}"))),
    };
    let mana = if sp["mana"].is_null() {
        None
    } else {
        Some(parse_exact_mana_map(&sp["mana"], "splice.mana")?)
    };
    let zone_change = if sp["zone_change"].is_null() {
        None
    } else {
        Some(parse_splice_zone_change(
            &sp["zone_change"],
            "splice.zone_change",
        )?)
    };
    let spec = SpliceCostSpec {
        quality,
        mana,
        zone_change,
        tap,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse and lower a `casting.cost.splice.v1` handler into the runtime typed `SpliceCostSpec`.
pub(crate) fn lower_splice_spec(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<RuntimeSpliceCostSpec> {
    let parsed = parse_splice_handler(schema_version, map)?;
    let quality = match parsed.quality {
        SpliceQuality::Arcane => RuntimeSpliceQuality::Arcane,
        SpliceQuality::InstantOrSorcery => RuntimeSpliceQuality::InstantOrSorcery,
    };
    let zone_change = match parsed.zone_change {
        None => None,
        Some(zc) => {
            let (operation, zones) = match zc.operation {
                SpliceZoneChangeOp::ExileOneFromGraveyard => (
                    RuntimeSpliceZoneChangeOp::ExileOneFromGraveyard,
                    &[Zone::Graveyard][..],
                ),
                SpliceZoneChangeOp::ReturnOneToOwnerHand => (
                    RuntimeSpliceZoneChangeOp::ReturnOneToOwnerHand,
                    &[Zone::Battlefield][..],
                ),
                SpliceZoneChangeOp::SacrificeOne => (
                    RuntimeSpliceZoneChangeOp::SacrificeOne,
                    &[Zone::Battlefield][..],
                ),
            };
            let mut raw_predicate = zc.predicate_json;
            // Here the predicate's actor is the splice payer. The shared
            // predicate decoder uses the context controller for that same seat.
            if zones == [Zone::Battlefield] && raw_predicate["controller"] == "$actor" {
                raw_predicate["controller"] = Value::from("$controller");
            }
            let predicate = lower_object_predicate(
                &raw_predicate,
                zones,
                ControllerRelation::ContextController,
                true,
                schema_version,
                true,
                false,
            )?;
            Some(RuntimeSpliceZoneChangeSpec {
                choice_field: zc.choice_field,
                count: zc.count,
                operation,
                predicate,
            })
        }
    };
    let tap = parsed.tap.map(|t| RuntimeSpliceTapCostSpec {
        colors_all: t.colors_all,
        count: t.count,
        permanent_types: t.permanent_types,
    });
    let runtime_spec = RuntimeSpliceCostSpec {
        quality,
        mana: parsed.mana,
        zone_change,
        tap,
    };
    runtime_spec.validate().map_err(|e| err(e.to_string()))?;
    Ok(runtime_spec)
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(val: Value) -> Map<String, Value> {
        val.as_object()
            .expect("test fixture must be object")
            .clone()
    }


    #[test]
    fn splice_sacrifice_binds_actor_and_preserves_mountain_subtype() {
        let mut carrier = as_map(json!({
            "event":"cast.cost", "handler_id":"casting.cost.splice.v1",
            "requires_complete_card_program":true,"schema_version":1,
            "splice":{"mana":null, "quality":"arcane", "schema_version":1,
                "zone_change":{"choice_field":"sacrifice_cards", "count":2,
                    "kind":"zone_change", "operation":"sacrifice_one", "schema_version":1,
                    "predicate":{
                        "colors_all":[], "colors_any":[], "controller":"$actor", "exclude_ref":null,
                        "excluded_types":[], "include_phased_out":false, "keywords_all":[],
                        "known_to_actor":true, "owner":null, "subtypes_all":["mountain"],
                        "supertypes_all":[], "tapped":null, "token":null, "types_all":[],
                        "types_any":[], "zones":["battlefield"]
                    }}}
        }));
        let spec = lower_splice_spec(6, &carrier).unwrap().zone_change.unwrap();
        assert_eq!(spec.count, 2);
        assert_eq!(spec.operation, RuntimeSpliceZoneChangeOp::SacrificeOne);
        assert_eq!(spec.predicate.controller, ControllerRelation::ContextController);
        assert_eq!(spec.predicate.subtypes_all, ["mountain"]);
        let mut missing = carrier.clone();
        missing.get_mut("splice").unwrap()["zone_change"]["predicate"]
            .as_object_mut().unwrap().remove("known_to_actor");
        assert!(lower_splice_spec(6, &missing).is_err());
        carrier.get_mut("splice").unwrap()["zone_change"]["predicate"]["controller"] = json!("$opponent");
        assert!(lower_splice_spec(6, &carrier).is_err());
    }

    #[test]
    fn splice_positive_v2_tap_reject_and_prev6() {
        let mana_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0},
                "quality": "arcane",
                "schema_version": 1,
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(5, &mana_splice).is_err());
        let parsed = parse_splice_handler(6, &mana_splice).expect("valid mana splice");
        assert_eq!(parsed.quality, SpliceQuality::Arcane);
        assert!(parsed.mana.is_some());

        let tap_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 2,
                "tap": {
                    "colors_all": ["W"],
                    "count": 1,
                    "kind": "fixed_tap",
                    "permanent_types": ["creature"],
                    "schema_version": 3
                },
                "zone_change": null
            }
        }));
        assert!(
            parse_splice_handler(6, &tap_splice)
                .expect("valid tap splice")
                .tap
                .is_some()
        );

        let empty_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 1,
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(6, &empty_splice).is_err());
    }

    #[test]
    fn splice_instant_or_sorcery_and_zone_change_variants() {
        let ios_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 1, "W": 0},
                "quality": "instant_or_sorcery",
                "schema_version": 1,
                "zone_change": null
            }
        }));
        let lowered = lower_splice_spec(6, &ios_splice).expect("valid instant_or_sorcery splice");
        assert_eq!(lowered.quality, RuntimeSpliceQuality::InstantOrSorcery);
        assert!(lowered.mana.is_some());
        assert!(lowered.zone_change.is_none());
        assert!(lowered.tap.is_none());

        let bad_tap_schema = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 2,
                "tap": {
                    "colors_all": ["W"],
                    "count": 1,
                    "kind": "fixed_tap",
                    "permanent_types": ["creature"],
                    "schema_version": 2
                },
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(6, &bad_tap_schema).is_err());

        let zero_tap_count = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 2,
                "tap": {
                    "colors_all": ["W"],
                    "count": 0,
                    "kind": "fixed_tap",
                    "permanent_types": ["creature"],
                    "schema_version": 3
                },
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(6, &zero_tap_count).is_err());
    }

}
