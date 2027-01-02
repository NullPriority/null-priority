//! Split from `w8_inst_damage_ext.rs`: `choose_damage_source` instruction parsing
//! (prevention shields and damage redirection).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringError, LoweringResult, exact_bool, exact_keys as has_exact_keys, exact_nonempty_str,
    exact_str, exact_u32, require_keys,
};

const MIN_W8_SCHEMA_VERSION: u16 = 6;
const SOURCE_SELF_TOKEN: &str = "$source";

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_key_set(
    map: &Map<String, Value>,
    expected: &[&str],
    feature: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(LoweringError::native(format!(
            "{feature} requires exact keys {expected:?}"
        )));
    }
    Ok(())
}

fn require_source_self(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
    let val = map
        .get("source")
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `source`")))?;
    let src = exact_str(val, "source")?;
    if src != SOURCE_SELF_TOKEN {
        return Err(LoweringError::native(format!(
            "{feature} expected source `{SOURCE_SELF_TOKEN}`, got `{src}`"
        )));
    }
    Ok(src.to_owned())
}

pub const CHOOSE_DAMAGE_SOURCE_OP: &str = "choose_damage_source";

// ---------------------------------------------------------------------------
// 2. `choose_damage_source` instruction (38 cards: 36 shield, 2 redirection)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEntryDesignationPredicateSpec {
    pub designation: String,
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSourceFilterPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: bool,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageSourcePredicateSpec {
    FilterObject(DamageSourceFilterPredicateSpec),
    EntryDesignation(SourceEntryDesignationPredicateSpec),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageShieldModeSpec {
    NextInstance,
    All,
    Amount(u32),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionShieldSpec {
    pub op: String,
    pub source: String,
    pub subject: Value,
    pub duration: String,
    pub mode: DamageShieldModeSpec,
    pub subject_binding_version: Option<u32>,
    pub aftermath: Option<Vec<Value>>,
    pub triggered_ability: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageRedirectionSpec {
    pub op: String,
    pub source: String,
    pub subject: String,
    pub destination: String,
    pub duration: String,
    pub chosen_source_redirection_version: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ChooseDamageSourceOutcomeSpec {
    Shield(DamagePreventionShieldSpec),
    Redirection(DamageRedirectionSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub source_predicate: DamageSourcePredicateSpec,
    pub outcome: ChooseDamageSourceOutcomeSpec,
}

pub fn parse_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array of strings")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (i, item) in arr.iter().enumerate() {
        out.push(exact_str(item, &format!("{label}[{i}]"))?.to_owned());
    }
    Ok(out)
}

fn parse_opt_str(map: &Map<String, Value>, key: &str) -> LoweringResult<Option<String>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_str(v, key)?.to_owned())),
    }
}

fn parse_opt_bool(map: &Map<String, Value>, key: &str) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_bool(v, key)?)),
    }
}

fn parse_damage_source_predicate(value: &Value) -> LoweringResult<DamageSourcePredicateSpec> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("`source_predicate` must be an object"))?;
    if obj.contains_key("kind") {
        require_exact_key_set(
            obj,
            &["designation", "kind", "schema_version"],
            "source_entry_designation_predicate",
        )?;
        let kind = exact_str(
            obj.get("kind").unwrap_or(&Value::Null),
            "source_predicate.kind",
        )?;
        if kind != "source_entry_designation_predicate" {
            return Err(LoweringError::native(format!(
                "unsupported `source_predicate.kind`: `{kind}`"
            )));
        }
        let sv = exact_u32(
            obj.get("schema_version").unwrap_or(&Value::Null),
            "source_predicate.schema_version",
        )?;
        if sv != 1 {
            return Err(LoweringError::native(format!(
                "expected `source_predicate.schema_version` 1, got {sv}"
            )));
        }
        let designation = exact_nonempty_str(
            obj.get("designation").unwrap_or(&Value::Null),
            "source_predicate.designation",
        )?;
        return Ok(DamageSourcePredicateSpec::EntryDesignation(
            SourceEntryDesignationPredicateSpec {
                designation: designation.to_owned(),
                kind: kind.to_owned(),
                schema_version: sv,
            },
        ));
    }

    require_exact_key_set(
        obj,
        &[
            "colors_all",
            "colors_any",
            "controller",
            "exclude_ref",
            "excluded_types",
            "include_phased_out",
            "keywords_all",
            "known_to_actor",
            "owner",
            "subtypes_all",
            "supertypes_all",
            "tapped",
            "token",
            "types_all",
            "types_any",
            "zones",
        ],
        "source_predicate",
    )?;
    Ok(DamageSourcePredicateSpec::FilterObject(
        DamageSourceFilterPredicateSpec {
            colors_all: parse_string_vec(
                obj.get("colors_all").unwrap_or(&Value::Null),
                "source_predicate.colors_all",
            )?,
            colors_any: parse_string_vec(
                obj.get("colors_any").unwrap_or(&Value::Null),
                "source_predicate.colors_any",
            )?,
            controller: parse_opt_str(obj, "controller")?,
            exclude_ref: parse_opt_str(obj, "exclude_ref")?,
            excluded_types: parse_string_vec(
                obj.get("excluded_types").unwrap_or(&Value::Null),
                "source_predicate.excluded_types",
            )?,
            include_phased_out: exact_bool(
                obj.get("include_phased_out").unwrap_or(&Value::Null),
                "source_predicate.include_phased_out",
            )?,
            keywords_all: parse_string_vec(
                obj.get("keywords_all").unwrap_or(&Value::Null),
                "source_predicate.keywords_all",
            )?,
            known_to_actor: exact_bool(
                obj.get("known_to_actor").unwrap_or(&Value::Null),
                "source_predicate.known_to_actor",
            )?,
            owner: parse_opt_str(obj, "owner")?,
            subtypes_all: parse_string_vec(
                obj.get("subtypes_all").unwrap_or(&Value::Null),
                "source_predicate.subtypes_all",
            )?,
            supertypes_all: parse_string_vec(
                obj.get("supertypes_all").unwrap_or(&Value::Null),
                "source_predicate.supertypes_all",
            )?,
            tapped: parse_opt_bool(obj, "tapped")?,
            token: parse_opt_bool(obj, "token")?,
            types_all: parse_string_vec(
                obj.get("types_all").unwrap_or(&Value::Null),
                "source_predicate.types_all",
            )?,
            types_any: parse_string_vec(
                obj.get("types_any").unwrap_or(&Value::Null),
                "source_predicate.types_any",
            )?,
            zones: parse_string_vec(
                obj.get("zones").unwrap_or(&Value::Null),
                "source_predicate.zones",
            )?,
        },
    ))
}

pub fn parse_choose_damage_source_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseDamageSourceSpec> {
    const FEATURE: &str = "choose_damage_source";
    require_schema_v6(schema_version, FEATURE)?;
    let op = exact_str(map.get("op").unwrap_or(&Value::Null), "op")?;
    if op != CHOOSE_DAMAGE_SOURCE_OP {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected op `{CHOOSE_DAMAGE_SOURCE_OP}`, got `{op}`"
        )));
    }
    let prompt =
        exact_nonempty_str(map.get("prompt").unwrap_or(&Value::Null), "prompt")?.to_owned();
    let source_predicate =
        parse_damage_source_predicate(map.get("source_predicate").unwrap_or(&Value::Null))?;

    let has_shield = map.contains_key("shield");
    let has_redir = map.contains_key("redirection");
    let outcome = match (has_shield, has_redir) {
        (true, false) => {
            require_exact_key_set(
                map,
                &["op", "prompt", "shield", "source_predicate"],
                FEATURE,
            )?;
            let sh = map
                .get("shield")
                .and_then(Value::as_object)
                .ok_or_else(|| LoweringError::native("`shield` must be an object"))?;
            require_keys(
                &Value::Object(sh.clone()),
                &["op", "source", "subject", "duration", "mode"],
                "shield",
            )?;
            let sh_op = exact_str(sh.get("op").unwrap_or(&Value::Null), "shield.op")?;
            if sh_op != "create_damage_prevention_shield" {
                return Err(LoweringError::native(format!(
                    "unsupported shield.op `{sh_op}`"
                )));
            }
            let sh_source = require_source_self(sh, "shield")?;
            let duration = exact_str(
                sh.get("duration").unwrap_or(&Value::Null),
                "shield.duration",
            )?;
            if duration != "until_end_of_turn" {
                return Err(LoweringError::native(format!(
                    "unsupported shield.duration `{duration}`"
                )));
            }
            let mode_str = exact_str(sh.get("mode").unwrap_or(&Value::Null), "shield.mode")?;
            let mut subject_binding_version = None;
            let mut aftermath = None;
            let mut triggered_ability = None;
            let mode = match mode_str {
                "next_instance" => {
                    if sh.contains_key("subject_binding_version") {
                        require_exact_key_set(
                            sh,
                            &[
                                "duration",
                                "mode",
                                "op",
                                "source",
                                "subject",
                                "subject_binding_version",
                            ],
                            "shield(subject_binding_version)",
                        )?;
                        subject_binding_version = Some(exact_u32(
                            sh.get("subject_binding_version").unwrap_or(&Value::Null),
                            "shield.subject_binding_version",
                        )?);
                    } else if sh.contains_key("aftermath") {
                        require_exact_key_set(
                            sh,
                            &["aftermath", "duration", "mode", "op", "source", "subject"],
                            "shield(aftermath)",
                        )?;
                        let arr =
                            sh.get("aftermath")
                                .and_then(Value::as_array)
                                .ok_or_else(|| {
                                    LoweringError::native("shield.aftermath must be array")
                                })?;
                        aftermath = Some(arr.clone());
                    } else if sh.contains_key("triggered_ability") {
                        require_exact_key_set(
                            sh,
                            &[
                                "duration",
                                "mode",
                                "op",
                                "source",
                                "subject",
                                "triggered_ability",
                            ],
                            "shield(triggered_ability)",
                        )?;
                        triggered_ability = sh.get("triggered_ability").cloned();
                    } else {
                        require_exact_key_set(
                            sh,
                            &["duration", "mode", "op", "source", "subject"],
                            "shield(next_instance)",
                        )?;
                    }
                    DamageShieldModeSpec::NextInstance
                }
                "all" => {
                    require_exact_key_set(
                        sh,
                        &["duration", "mode", "op", "source", "subject"],
                        "shield(all)",
                    )?;
                    DamageShieldModeSpec::All
                }
                "amount" => {
                    require_exact_key_set(
                        sh,
                        &["amount", "duration", "mode", "op", "source", "subject"],
                        "shield(amount)",
                    )?;
                    let amount =
                        exact_u32(sh.get("amount").unwrap_or(&Value::Null), "shield.amount")?;
                    if amount == 0 {
                        return Err(LoweringError::native("shield.amount must be positive"));
                    }
                    DamageShieldModeSpec::Amount(amount)
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported shield.mode `{other}`"
                    )));
                }
            };
            let subject = sh.get("subject").cloned().unwrap_or(Value::Null);
            ChooseDamageSourceOutcomeSpec::Shield(DamagePreventionShieldSpec {
                op: sh_op.to_owned(),
                source: sh_source,
                subject,
                duration: duration.to_owned(),
                mode,
                subject_binding_version,
                aftermath,
                triggered_ability,
            })
        }
        (false, true) => {
            require_exact_key_set(
                map,
                &["op", "prompt", "redirection", "source_predicate"],
                FEATURE,
            )?;
            let rd = map
                .get("redirection")
                .and_then(Value::as_object)
                .ok_or_else(|| LoweringError::native("`redirection` must be an object"))?;
            require_exact_key_set(
                rd,
                &[
                    "chosen_source_redirection_version",
                    "destination",
                    "duration",
                    "op",
                    "source",
                    "subject",
                ],
                "redirection",
            )?;
            let rd_op = exact_str(rd.get("op").unwrap_or(&Value::Null), "redirection.op")?;
            if rd_op != "create_damage_redirection" {
                return Err(LoweringError::native(format!(
                    "unsupported redirection.op `{rd_op}`"
                )));
            }
            let version = exact_u32(
                rd.get("chosen_source_redirection_version")
                    .unwrap_or(&Value::Null),
                "redirection.chosen_source_redirection_version",
            )?;
            if version != 1 && version != 2 {
                return Err(LoweringError::native(format!(
                    "unsupported chosen_source_redirection_version {version}"
                )));
            }
            let duration = exact_str(
                rd.get("duration").unwrap_or(&Value::Null),
                "redirection.duration",
            )?;
            if duration != "until_end_of_turn" {
                return Err(LoweringError::native(format!(
                    "unsupported redirection.duration `{duration}`"
                )));
            }
            let rd_source = require_source_self(rd, "redirection")?;
            let destination = exact_nonempty_str(
                rd.get("destination").unwrap_or(&Value::Null),
                "redirection.destination",
            )?
            .to_owned();
            let subject = exact_nonempty_str(
                rd.get("subject").unwrap_or(&Value::Null),
                "redirection.subject",
            )?
            .to_owned();
            ChooseDamageSourceOutcomeSpec::Redirection(DamageRedirectionSpec {
                op: rd_op.to_owned(),
                source: rd_source,
                subject,
                destination,
                duration: duration.to_owned(),
                chosen_source_redirection_version: version,
            })
        }
        _ => {
            return Err(LoweringError::native(format!(
                "{FEATURE} requires exactly one of `shield` or `redirection`"
            )));
        }
    };

    Ok(ChooseDamageSourceSpec {
        op: op.to_owned(),
        prompt,
        source_predicate,
        outcome,
    })
}

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn choose_damage_source_parses_shield_and_redirection_strictly() {
        let shield = json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be prevented.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        });
        let parsed = parse_choose_damage_source_v6(6, shield.as_object().unwrap()).unwrap();
        assert!(matches!(
            parsed.source_predicate,
            DamageSourcePredicateSpec::EntryDesignation(_)
        ));
        assert!(matches!(
            parsed.outcome,
            ChooseDamageSourceOutcomeSpec::Shield(DamagePreventionShieldSpec {
                mode: DamageShieldModeSpec::NextInstance,
                ..
            })
        ));

        let redir = json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be redirected.",
            "redirection": {
                "chosen_source_redirection_version": 2,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            }
        });
        let parsed_rd = parse_choose_damage_source_v6(6, redir.as_object().unwrap()).unwrap();
        assert!(matches!(
            parsed_rd.outcome,
            ChooseDamageSourceOutcomeSpec::Redirection(DamageRedirectionSpec {
                chosen_source_redirection_version: 2,
                ..
            })
        ));
        assert!(parse_choose_damage_source_v6(5, redir.as_object().unwrap()).is_err());
    }
}
