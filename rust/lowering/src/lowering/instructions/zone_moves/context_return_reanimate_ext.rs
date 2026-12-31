//! Context-card LKI and death-enchantment-return extended `reanimate` specs
//! extracted verbatim from `w8_reanimate_ext.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_keys as has_exact_keys, exact_nonempty_str,
    exact_str, exact_u32, require_v6_version_paren as require_v6,
};
use crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::{
    REF_CONTROLLER, parse_inner_sv, require_sentinel,
};
use crate::lowering::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::instruction::CounterKind;

pub(crate) const REF_CONTEXT_CARD: &str = "$context.card";
pub(crate) const REF_CONTEXT_OWNER: &str = "$context.owner";
pub(crate) const REF_CONTEXT_ZCC: &str = "$context.card_zone_change_counter";
pub(crate) const REF_STACK: &str = "$stack";

const CTX_CARD_LKI_KEYS: &[&str] = &[
    "card",
    "controller",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
];
const CTX_CARD_LKI_TRANSFORMED_KEYS: &[&str] = &[
    "card",
    "controller",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
    "transformed_entry",
];
const DEATH_ENCHANTMENT_RETURN_KEYS: &[&str] = &[
    "card",
    "controller",
    "death_enchantment_return_version",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ContextCardController {
    ContextOwner,
    Controller,
}

/// Strict entry counter field on `$context.card` LKI `reanimate` (`null` or `"+1/+1"`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ContextEntryCounter {
    None,
    Named(CounterKind),
}

/// Strict parsed `reanimate` instruction bound to `$context.card` + `$context.card_zone_change_counter`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct ContextCardLkiSpec {
    pub(crate) inner_schema_version: u16,
    pub(crate) controller: ContextCardController,
    pub(crate) entry_counter: ContextEntryCounter,
    pub(crate) tapped: bool,
    pub(crate) transformed_entry: bool,
}

/// Strict parsed `reanimate` instruction carrying `death_enchantment_return_version = 1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct DeathEnchantmentReturnSpec {
    pub(crate) version: u32,
    pub(crate) inner_schema_version: u16,
    pub(crate) controller: ContextCardController,
    pub(crate) entry_counter: ContextEntryCounter,
    pub(crate) tapped: bool,
}

fn parse_context_controller(value: &Value, label: &str) -> LoweringResult<ContextCardController> {
    match exact_str(value, label)? {
        REF_CONTEXT_OWNER => Ok(ContextCardController::ContextOwner),
        REF_CONTROLLER => Ok(ContextCardController::Controller),
        other => Err(LoweringError::native(format!(
            "{label} must be `$context.owner` or `$controller` (got `{other}`)"
        ))),
    }
}

fn parse_context_entry_counter(
    value: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<ContextEntryCounter> {
    if value.is_null() {
        return Ok(ContextEntryCounter::None);
    }
    let name = exact_nonempty_str(value, label)?;
    let kind = lower_counter_kind(name, schema_version)?;
    Ok(ContextEntryCounter::Named(kind))
}

/// Strictly parse a `$context.card` LKI `reanimate` instruction.
pub(crate) fn parse_context_card_lki(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ContextCardLkiSpec> {
    require_v6(schema_version, "reanimate.$context.card")?;
    let has_transformed = if has_exact_keys(map, CTX_CARD_LKI_KEYS) {
        false
    } else if has_exact_keys(map, CTX_CARD_LKI_TRANSFORMED_KEYS) {
        true
    } else {
        return Err(LoweringError::native(
            "reanimate.$context.card instruction keys do not match expected LKI shape",
        ));
    };

    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["card"], REF_CONTEXT_CARD, "reanimate.card")?;
    require_sentinel(
        &map["expected_zone_change_counter"],
        REF_CONTEXT_ZCC,
        "reanimate.expected_zone_change_counter",
    )?;
    require_sentinel(&map["source"], REF_STACK, "reanimate.source")?;

    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 2 {
        return Err(LoweringError::native(format!(
            "reanimate.$context.card requires schema_version 2 (got {inner_sv})"
        )));
    }
    let controller = parse_context_controller(&map["controller"], "reanimate.controller")?;
    let entry_counter = parse_context_entry_counter(
        &map["entry_counter"],
        schema_version,
        "reanimate.entry_counter",
    )?;
    let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
    let transformed_entry = if has_transformed {
        exact_bool(&map["transformed_entry"], "reanimate.transformed_entry")?
    } else {
        false
    };

    Ok(ContextCardLkiSpec {
        inner_schema_version: inner_sv,
        controller,
        entry_counter,
        tapped,
        transformed_entry,
    })
}

/// Strictly parse a `death_enchantment_return_version` `reanimate` instruction.
pub(crate) fn parse_death_enchantment_return(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<DeathEnchantmentReturnSpec> {
    require_v6(schema_version, "reanimate.death_enchantment_return_version")?;
    if !has_exact_keys(map, DEATH_ENCHANTMENT_RETURN_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.death_enchantment_return_version must have exact keys {DEATH_ENCHANTMENT_RETURN_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["card"], REF_CONTEXT_CARD, "reanimate.card")?;
    require_sentinel(
        &map["expected_zone_change_counter"],
        REF_CONTEXT_ZCC,
        "reanimate.expected_zone_change_counter",
    )?;
    require_sentinel(&map["source"], REF_STACK, "reanimate.source")?;

    let version = exact_u32(
        &map["death_enchantment_return_version"],
        "reanimate.death_enchantment_return_version",
    )?;
    if version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported death_enchantment_return_version {version} (expected 1)"
        )));
    }
    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 2 {
        return Err(LoweringError::native(format!(
            "reanimate.death_enchantment_return_version requires schema_version 2 (got {inner_sv})"
        )));
    }
    let controller = parse_context_controller(&map["controller"], "reanimate.controller")?;
    let entry_counter = parse_context_entry_counter(
        &map["entry_counter"],
        schema_version,
        "reanimate.entry_counter",
    )?;
    let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;

    Ok(DeathEnchantmentReturnSpec {
        version,
        inner_schema_version: inner_sv,
        controller,
        entry_counter,
        tapped,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().expect("test JSON object").clone()
    }

    #[test]
    fn context_card_lki_and_death_enchantment_return_parse_strictly() {
        let demonic_gifts = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        let parsed = parse_context_card_lki(&demonic_gifts, 6).unwrap();
        assert_eq!(parsed.controller, ContextCardController::ContextOwner);
        assert_eq!(parsed.entry_counter, ContextEntryCounter::None);
        assert!(!parsed.transformed_entry);

        let ojer_taq = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true,
            "transformed_entry": true
        }));
        assert!(
            parse_context_card_lki(&ojer_taq, 6)
                .unwrap()
                .transformed_entry
        );

        let undying_malice = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true
        }));
        assert!(matches!(
            parse_context_card_lki(&undying_malice, 6)
                .unwrap()
                .entry_counter,
            ContextEntryCounter::Named(_)
        ));

        let enduring = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 1,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        assert_eq!(
            parse_death_enchantment_return(&enduring, 6)
                .unwrap()
                .version,
            1
        );

        let bad_ver = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 2,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        assert!(parse_death_enchantment_return(&bad_ver, 6).is_err());
    }
}
