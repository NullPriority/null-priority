//! Split from `w8_power_damage_ext.rs`:
//! - Bucket 2: `move_public_zone_set` filtered set w/ `battlefield_controller` & `battlefield_tapped`
//!   (35 cards, 35 commander-legal, 36 nodes)
//!
//! Strictness guarantees:
//! - Every typed spec carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Exact-key checks reject missing or unknown fields with explicit diagnostics.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero silent fallbacks.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringError, LoweringResult, exact_bool, exact_str, exact_u64};
use crate::lowering::instructions::damage_life::creature_power_power_damage_ext::{
    req_field, req_str, require_exact_keys_err, require_schema_v6,
};

pub(crate) const REF_CONTEXT_CAST_NAME_GY_RETURN: &str = "$context.cast_name_graveyard_return";

const PUBLIC_ZONE_SET_BASE_KEYS: &[&str] = &[
    "schema_version",
    "origin",
    "destination",
    "relation_axis",
    "seat_relation",
    "target_seat",
    "exclude_source",
    "battlefield_controller",
    "battlefield_tapped",
    "query",
];
const PUBLIC_ZONE_SET_SV78_KEYS: &[&str] = &[
    "schema_version",
    "origin",
    "destination",
    "relation_axis",
    "seat_relation",
    "target_seat",
    "exclude_source",
    "battlefield_controller",
    "battlefield_tapped",
    "cast_spell_names",
    "query",
];

// ---------------------------------------------------------------------------
// Bucket 2: move_public_zone_set filtered set w/ battlefield_controller+tapped
// (35 cards, 35 commander-legal, 36 nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PublicZoneOrigin {
    Graveyard,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PublicZoneDestination {
    Battlefield,
    Hand,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BattlefieldControllerMode {
    Owner,
    Actor,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SeatRelationMode {
    Actor,
    Any,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PublicZoneBattlefieldSetSpec {
    pub(crate) schema_version: u64,
    pub(crate) origin: PublicZoneOrigin,
    pub(crate) destination: PublicZoneDestination,
    pub(crate) relation_axis: String,
    pub(crate) seat_relation: SeatRelationMode,
    pub(crate) exclude_source: bool,
    pub(crate) battlefield_controller: Option<BattlefieldControllerMode>,
    pub(crate) battlefield_tapped: bool,
    pub(crate) cast_spell_names: Option<String>,
    pub(crate) query: Map<String, Value>,
}

/// Strict Wave 8G parser for `move_public_zone_set.set` payloads carrying
/// `battlefield_controller` and `battlefield_tapped`.
pub(crate) fn parse_public_zone_battlefield_set_v6(
    schema_version: u16,
    set: &Map<String, Value>,
) -> LoweringResult<PublicZoneBattlefieldSetSpec> {
    const LABEL: &str = "move_public_zone_set.set";
    require_schema_v6(schema_version, LABEL)?;

    let set_sv = exact_u64(
        req_field(set, "schema_version", LABEL)?,
        "set.schema_version",
    )?;
    let cast_spell_names = if set_sv == 78 {
        require_exact_keys_err(set, PUBLIC_ZONE_SET_SV78_KEYS, LABEL)?;
        let binding = req_str(set, "cast_spell_names", LABEL)?;
        if binding != REF_CONTEXT_CAST_NAME_GY_RETURN {
            return Err(LoweringError::native(format!(
                "{LABEL} `cast_spell_names` must be `{REF_CONTEXT_CAST_NAME_GY_RETURN}`, got `{binding}`"
            )));
        }
        Some(binding.to_owned())
    } else if matches!(set_sv, 3 | 7 | 14 | 17) {
        require_exact_keys_err(set, PUBLIC_ZONE_SET_BASE_KEYS, LABEL)?;
        None
    } else {
        return Err(LoweringError::native(format!(
            "{LABEL} has unsupported schema_version `{set_sv}` (expected 3, 7, 14, 17, or 78)"
        )));
    };

    let origin = match req_str(set, "origin", LABEL)? {
        "graveyard" => PublicZoneOrigin::Graveyard,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL} expected origin `graveyard`, got `{other}`"
            )));
        }
    };
    let destination = match req_str(set, "destination", LABEL)? {
        "battlefield" => PublicZoneDestination::Battlefield,
        "hand" => PublicZoneDestination::Hand,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL} expected destination `battlefield` or `hand`, got `{other}`"
            )));
        }
    };

    let relation_axis = req_str(set, "relation_axis", LABEL)?;
    if relation_axis != "owner" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected relation_axis `owner`, got `{relation_axis}`"
        )));
    }
    let seat_relation = match req_str(set, "seat_relation", LABEL)? {
        "actor" => SeatRelationMode::Actor,
        "any" => SeatRelationMode::Any,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL} expected seat_relation `actor` or `any`, got `{other}`"
            )));
        }
    };

    if !req_field(set, "target_seat", LABEL)?.is_null() {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `target_seat: null`"
        )));
    }

    let exclude_source = exact_bool(req_field(set, "exclude_source", LABEL)?, "exclude_source")?;
    if exclude_source {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `exclude_source: false`"
        )));
    }

    let bf_ctrl_val = req_field(set, "battlefield_controller", LABEL)?;
    let battlefield_controller = if bf_ctrl_val.is_null() {
        None
    } else {
        match exact_str(bf_ctrl_val, "battlefield_controller")? {
            "owner" => Some(BattlefieldControllerMode::Owner),
            "actor" => Some(BattlefieldControllerMode::Actor),
            other => {
                return Err(LoweringError::native(format!(
                    "{LABEL} has invalid battlefield_controller `{other}`"
                )));
            }
        }
    };

    let battlefield_tapped = exact_bool(
        req_field(set, "battlefield_tapped", LABEL)?,
        "battlefield_tapped",
    )?;

    match destination {
        PublicZoneDestination::Battlefield => {
            if battlefield_controller.is_none() {
                return Err(LoweringError::native(format!(
                    "{LABEL} destination `battlefield` requires non-null battlefield_controller"
                )));
            }
        }
        PublicZoneDestination::Hand => {
            if battlefield_controller.is_some() || battlefield_tapped {
                return Err(LoweringError::native(format!(
                    "{LABEL} destination `hand` requires null battlefield_controller and battlefield_tapped=false"
                )));
            }
        }
    }

    let query = req_field(set, "query", LABEL)?
        .as_object()
        .cloned()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.query must be an object")))?;

    Ok(PublicZoneBattlefieldSetSpec {
        schema_version: set_sv,
        origin,
        destination,
        relation_axis: relation_axis.to_owned(),
        seat_relation,
        exclude_source,
        battlefield_controller,
        battlefield_tapped,
        cast_spell_names,
        query,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (1 test)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test fixture must be a JSON object")
    }

    #[test]
    fn parses_battlefield_zone_set_variants_and_enforces_hand_invariants() {
        let bf = json!({
            "schema_version": 78,
            "origin": "graveyard",
            "destination": "battlefield",
            "relation_axis": "owner",
            "seat_relation": "any",
            "target_seat": null,
            "exclude_source": false,
            "battlefield_controller": "owner",
            "battlefield_tapped": false,
            "cast_spell_names": "$context.cast_name_graveyard_return",
            "query": {}
        });
        let parsed = parse_public_zone_battlefield_set_v6(6, as_map(&bf)).unwrap();
        assert_eq!(parsed.schema_version, 78);
        assert_eq!(
            parsed.cast_spell_names.as_deref(),
            Some(REF_CONTEXT_CAST_NAME_GY_RETURN)
        );

        let bad_hand = json!({
            "schema_version": 17,
            "origin": "graveyard",
            "destination": "hand",
            "relation_axis": "owner",
            "seat_relation": "actor",
            "target_seat": null,
            "exclude_source": false,
            "battlefield_controller": "owner",
            "battlefield_tapped": false,
            "query": {}
        });
        assert!(parse_public_zone_battlefield_set_v6(6, as_map(&bad_hand)).is_err());

        let valid_hand = json!({
            "schema_version": 17,
            "origin": "graveyard",
            "destination": "hand",
            "relation_axis": "owner",
            "seat_relation": "actor",
            "target_seat": null,
            "exclude_source": false,
            "battlefield_controller": null,
            "battlefield_tapped": false,
            "query": {}
        });
        assert!(parse_public_zone_battlefield_set_v6(6, as_map(&valid_hand)).is_ok());
    }
}
