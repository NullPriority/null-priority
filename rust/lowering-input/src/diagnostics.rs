//! Shared fail-closed diagnostics for captured schema and instruction fields.
//!
//! These helpers retain their established diagnostic strings across compiler owners.

use std::collections::BTreeSet;
use np_card_program::artifacts::instruction::Operation;
use serde_json::{Map, Value};
use crate::context::{LoweringError, LoweringResult, err, exact_str, exact_keys as has_exact_keys};

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

pub fn require_exact_keys_err(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if has_exact_keys(map, expected) {
        return Ok(());
    }
    let got: BTreeSet<&str> = map.keys().map(String::as_str).collect();
    Err(LoweringError::native(format!(
        "{label} has unexpected instruction fields: got {got:?}, expected {expected:?}"
    )))
}

pub fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

pub fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    exact_str(req_field(map, key, label)?, &format!("{label}.{key}"))
}

pub fn missing_variant(surface: &str, missing: &str) -> LoweringResult<Operation> {
    Err(err(format!(
        "{surface} requires unimplemented runtime variant {missing}"
    )))
}
