//! Strict parser, validator, and typed spec for
//! `casting.additional.paid-entry-copy.v1`.
//!
//! Extracted verbatim from `lowering/w8_cost_addons.rs`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::cast_permissions::is_valid_instance_id;
use crate::lowering::context::{
    LoweringResult, err, exact_str, exact_u16, exact_u32, require_v6_version as require_v6,
};
use crate::lowering::costs::additional::{
    expect_exact_keys, expect_instance_id, expect_obj, parse_exact_mana_map,
    validate_cast_cost_envelope,
};
use _np_rules_native::game::artifacts::ManaCost;

pub(crate) const PAID_ENTRY_COPY_HANDLER_ID: &str = "casting.additional.paid-entry-copy.v1";

// ---------------------------------------------------------------------------
// 1. `casting.additional.paid-entry-copy.v1` (35 v1 + 1 v2)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PaidEntryCopyKeyword {
    Offspring,
    Squad,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PaidEntryCopySpec {
    pub(crate) instance_id: String,
    pub(crate) keyword: PaidEntryCopyKeyword,
    pub(crate) requirements: ManaCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) exile_graveyard_per_payment: Option<u16>,
}

impl PaidEntryCopySpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "paid_copy.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        if let Some(count) = self.exile_graveyard_per_payment {
            if count == 0 {
                return Err(err("paid_copy.exile_graveyard_per_payment must be >= 1"));
            }
        }
        Ok(())
    }
}

pub(crate) fn parse_paid_entry_copy_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PaidEntryCopySpec> {
    require_v6(schema_version, PAID_ENTRY_COPY_HANDLER_ID)?;
    validate_cast_cost_envelope(map, PAID_ENTRY_COPY_HANDLER_ID, "paid_copy")?;
    let pc = expect_obj(&map["paid_copy"], "paid_copy")?;
    let inner_sv = exact_u32(
        pc.get("schema_version")
            .ok_or_else(|| err("paid_copy missing required key `schema_version`"))?,
        "paid_copy.schema_version",
    )?;
    let exile_graveyard_per_payment = match inner_sv {
        1 => {
            expect_exact_keys(
                pc,
                &["instance_id", "keyword", "requirements", "schema_version"],
                "paid_copy(v1)",
            )?;
            None
        }
        2 => {
            expect_exact_keys(
                pc,
                &[
                    "exile_graveyard_per_payment",
                    "instance_id",
                    "keyword",
                    "requirements",
                    "schema_version",
                ],
                "paid_copy(v2)",
            )?;
            Some(exact_u16(
                &pc["exile_graveyard_per_payment"],
                "paid_copy.exile_graveyard_per_payment",
            )?)
        }
        other => {
            return Err(err(format!("paid_copy unsupported schema_version {other}")));
        }
    };
    let keyword = match exact_str(&pc["keyword"], "paid_copy.keyword")? {
        "offspring" => PaidEntryCopyKeyword::Offspring,
        "squad" => PaidEntryCopyKeyword::Squad,
        other => return Err(err(format!("paid_copy unsupported keyword {other:?}"))),
    };
    let spec = PaidEntryCopySpec {
        instance_id: expect_instance_id(&pc["instance_id"], "paid_copy.instance_id")?,
        keyword,
        requirements: parse_exact_mana_map(&pc["requirements"], "paid_copy.requirements")?,
        exile_graveyard_per_payment,
    };
    spec.validate()?;
    Ok(spec)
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
    fn paid_entry_copy_positive_reject_and_prev6() {
        let v1 = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "instance_id": "front:n1",
                "keyword": "offspring",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_paid_entry_copy_handler(5, &v1).is_err());
        let parsed = parse_paid_entry_copy_handler(6, &v1).expect("valid offspring");
        assert_eq!(parsed.keyword, PaidEntryCopyKeyword::Offspring);
        assert_eq!(parsed.requirements.generic, 1);
        assert_eq!(parsed.requirements.colored[1], 1);

        let v2 = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "exile_graveyard_per_payment": 4,
                "instance_id": "front:n1",
                "keyword": "squad",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
                "schema_version": 2
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        let parsed_v2 = parse_paid_entry_copy_handler(6, &v2).expect("valid squad v2");
        assert_eq!(parsed_v2.exile_graveyard_per_payment, Some(4));

        let bad_kw = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "instance_id": "front:n1",
                "keyword": "replicate",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_paid_entry_copy_handler(6, &bad_kw).is_err());
    }

}
