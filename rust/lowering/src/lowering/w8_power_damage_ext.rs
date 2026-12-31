//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule covering 3 mined failure buckets from
//! `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`
//! (129 total cards, 126 commander-legal, 130 findings, 141 instruction occurrences):
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_power_damage_ext;
//!    ```
//!
//! 2. `creature_power_damage` (63 cards, 60 commander-legal, 64 findings, 71 instruction nodes):
//!    Hook site: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_creature_power_damage`, ~line 1102):
//!    When the existing resolving-spell two-target-role guard returns
//!    `"creature_power_damage requires a V4+ resolving spell with two target roles"` and
//!    `ctx.schema_version >= 6`, dispatch through:
//!    `super::w8_power_damage_ext::parse_creature_power_damage_ext_v6(ctx.schema_version, map)`
//!    once runtime execution supports:
//!    - `$source` + `$context.creature_power_damage_source_lki` (trigger/activated fight & bite)
//!    - `$context.card` + `$context.occurrence_power_damage_lki` (`schema_version: 3` bite / `each_opponent`)
//!    - `recipient_is_original_source: true` (`schema_version: 4` bite `$target.0 -> $source`)
//!    - `source_attachment` (`kind: "source_attachment"`, `relation: "enchanted_object"`, `required_card_type: "creature"`)
//!    - `self_set` (`schema_version: 5`), `controller_set` (`schema_version: 6`),
//!      `target_power_creatures_and_opponents` (`schema_version: 8`)
//!
//! 3. `move_public_zone_set` / filtered `set` with `battlefield_controller` & `battlefield_tapped`
//!    (35 cards, 35 commander-legal, 35 findings, 36 instruction nodes):
//!    Hook sites:
//!    - `rust/rules-runtime/src/game/lowering/instructions.rs`
//!      (`lower_move_public_zone_set` / `lower_move_public_zone_set_base`, ~line 4989)
//!    - `rust/rules-runtime/src/game/lowering/w9_bounce_exile_destroy.rs`
//!      (`lower_filtered_set_spec`, ~line 338)
//!    When `set.schema_version` is in `{3, 7, 14, 17, 78}` and `ctx.schema_version >= 6`, parse via:
//!    `super::w8_power_damage_ext::parse_public_zone_battlefield_set_v6(ctx.schema_version, set)`
//!    once `PublicZoneSelection` gains graveyard-to-battlefield controller/tapped placement and
//!    `sv=78` `cast_spell_names` binding support.
//!
//! 4. `damage` / `damage_fixed_set` with `death_exile_scope`
//!    (31 cards, 31 commander-legal, 31 findings, 34 instruction nodes):
//!    Hook sites:
//!    - `rust/rules-runtime/src/game/lowering/w9_damage_modifiers.rs`
//!      (`lower_damage_w9`, ~line 836)
//!    - `rust/rules-runtime/src/game/lowering/instructions.rs`
//!      (`lower_damage_fixed_set`, ~line 972)
//!    When `map.contains_key("death_exile_scope")` and `ctx.schema_version >= 6`, parse via:
//!    `super::w8_power_damage_ext::parse_death_exile_damage_v6(ctx.schema_version, map)`
//!    once `Operation::Damage` and `Operation::DamageFixedSet` gain death-exile rider support.
//!
//! Strictness guarantees:
//! - Every typed spec carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Exact-key checks reject missing or unknown fields with explicit diagnostics.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero silent fallbacks.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u32, exact_u64,
    exact_keys as has_exact_keys,};

// ---------------------------------------------------------------------------
// Constants & shared strict validation helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const REF_SOURCE: &str = "$source";
pub const REF_TARGET_0: &str = "$target.0";
pub const REF_TARGET_1: &str = "$target.1";
pub const REF_CONTEXT_CARD: &str = "$context.card";
pub const REF_CONTEXT_PLAYER: &str = "$context.player";
pub const REF_CONTEXT_CREATURE_POWER_LKI: &str = "$context.creature_power_damage_source_lki";
pub const REF_CONTEXT_OCCURRENCE_POWER_LKI: &str = "$context.occurrence_power_damage_lki";
pub const REF_CONTEXT_CAST_NAME_GY_RETURN: &str = "$context.cast_name_graveyard_return";

const CREATURE_POWER_BASE_KEYS: &[&str] = &[
    "op",
    "kind",
    "source",
    "source_lki",
    "target",
    "target_must_be_creature",
];
const CREATURE_POWER_SV3_BITE_KEYS: &[&str] = &[
    "op",
    "kind",
    "schema_version",
    "source",
    "source_lki",
    "target",
    "target_must_be_creature",
];
const CREATURE_POWER_SV4_BITE_KEYS: &[&str] = &[
    "op",
    "kind",
    "schema_version",
    "source",
    "source_lki",
    "target",
    "target_must_be_creature",
    "recipient_is_original_source",
];
const CREATURE_POWER_SELF_SET_KEYS: &[&str] = &["op", "kind", "schema_version"];
const CREATURE_POWER_CONTROLLER_SET_KEYS: &[&str] = &["op", "kind", "schema_version", "amount"];
const CREATURE_POWER_EACH_OPPONENT_KEYS: &[&str] =
    &["op", "kind", "schema_version", "source", "source_lki"];
const CREATURE_POWER_TARGET_POWER_ALL_KEYS: &[&str] = &["op", "kind", "schema_version", "source"];
const SOURCE_ATTACHMENT_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];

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

const DEATH_EXILE_DAMAGE_KEYS: &[&str] = &["op", "source", "target", "amount", "death_exile_scope"];
const DEATH_EXILE_FIXED_SET_KEYS: &[&str] =
    &["op", "source", "amount", "death_exile_scope", "groups"];
const DEATH_EXILE_GROUP_KEYS: &[&str] =
    &["controller_relation", "kind", "query", "target_controller"];

const AMOUNT_CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const AMOUNT_PUBLIC_QUERY_KEYS: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];
const AMOUNT_SCALAR_AGGREGATE_KEYS: &[&str] = &[
    "aggregate",
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_keys_err(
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

fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    exact_str(req_field(map, key, label)?, &format!("{label}.{key}"))
}

// ---------------------------------------------------------------------------
// Bucket 1: creature_power_damage (63 cards, 60 commander-legal, 71 nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerDamageKind {
    Fight,
    Bite,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAttachmentRef {
    pub schema_version: u64,
    pub relation: String,
    pub required_card_type: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PowerDamageSourceRef {
    SelfSource,
    Target0,
    ContextCard,
    SourceAttachment(SourceAttachmentRef),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerDamageSourceLki {
    CreaturePowerDamageSourceLki,
    OccurrencePowerDamageLki,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerDamageTargetRef {
    Target0,
    Target1,
    SelfSource,
    ContextPlayer,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedPowerDamageSpec {
    pub kind: PowerDamageKind,
    pub schema_version: Option<u64>,
    pub source: PowerDamageSourceRef,
    pub source_lki: Option<PowerDamageSourceLki>,
    pub target: PowerDamageTargetRef,
    pub target_must_be_creature: bool,
    pub recipient_is_original_source: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case", deny_unknown_fields)]
pub enum CreaturePowerDamageExtSpec {
    Targeted(TargetedPowerDamageSpec),
    SelfSet {
        schema_version: u64,
    },
    ControllerSet {
        schema_version: u64,
        amount: u32,
    },
    EachOpponent {
        schema_version: u64,
        source: PowerDamageSourceRef,
        source_lki: PowerDamageSourceLki,
    },
    TargetPowerCreaturesAndOpponents {
        schema_version: u64,
        source: PowerDamageSourceRef,
    },
}

fn parse_power_damage_source(value: &Value, label: &str) -> LoweringResult<PowerDamageSourceRef> {
    match value {
        Value::String(s) => match s.as_str() {
            REF_SOURCE => Ok(PowerDamageSourceRef::SelfSource),
            REF_TARGET_0 => Ok(PowerDamageSourceRef::Target0),
            REF_CONTEXT_CARD => Ok(PowerDamageSourceRef::ContextCard),
            other => Err(LoweringError::native(format!(
                "{label} has unsupported source reference `{other}`"
            ))),
        },
        Value::Object(obj) => {
            require_exact_keys_err(obj, SOURCE_ATTACHMENT_KEYS, &format!("{label}.source"))?;
            let kind = req_str(obj, "kind", &format!("{label}.source"))?;
            if kind != "source_attachment" {
                return Err(LoweringError::native(format!(
                    "{label}.source expected kind `source_attachment`, got `{kind}`"
                )));
            }
            let sv = exact_u64(
                req_field(obj, "schema_version", &format!("{label}.source"))?,
                "source.schema_version",
            )?;
            if sv != 1 {
                return Err(LoweringError::native(format!(
                    "{label}.source schema_version must be 1 (got {sv})"
                )));
            }
            let relation = req_str(obj, "relation", &format!("{label}.source"))?;
            if relation != "enchanted_object" {
                return Err(LoweringError::native(format!(
                    "{label}.source relation must be `enchanted_object`, got `{relation}`"
                )));
            }
            let required_card_type =
                req_str(obj, "required_card_type", &format!("{label}.source"))?;
            if required_card_type != "creature" {
                return Err(LoweringError::native(format!(
                    "{label}.source required_card_type must be `creature`, got `{required_card_type}`"
                )));
            }
            Ok(PowerDamageSourceRef::SourceAttachment(
                SourceAttachmentRef {
                    schema_version: sv,
                    relation: relation.to_owned(),
                    required_card_type: required_card_type.to_owned(),
                },
            ))
        }
        _ => Err(LoweringError::native(format!(
            "{label}.source must be a string reference or source_attachment object"
        ))),
    }
}

fn parse_power_damage_lki(
    value: &Value,
    label: &str,
) -> LoweringResult<Option<PowerDamageSourceLki>> {
    if value.is_null() {
        return Ok(None);
    }
    match exact_str(value, &format!("{label}.source_lki"))? {
        REF_CONTEXT_CREATURE_POWER_LKI => {
            Ok(Some(PowerDamageSourceLki::CreaturePowerDamageSourceLki))
        }
        REF_CONTEXT_OCCURRENCE_POWER_LKI => {
            Ok(Some(PowerDamageSourceLki::OccurrencePowerDamageLki))
        }
        other => Err(LoweringError::native(format!(
            "{label}.source_lki has unsupported value `{other}`"
        ))),
    }
}

fn parse_power_damage_target(value: &Value, label: &str) -> LoweringResult<PowerDamageTargetRef> {
    match exact_str(value, &format!("{label}.target"))? {
        REF_TARGET_0 => Ok(PowerDamageTargetRef::Target0),
        REF_TARGET_1 => Ok(PowerDamageTargetRef::Target1),
        REF_SOURCE => Ok(PowerDamageTargetRef::SelfSource),
        REF_CONTEXT_PLAYER => Ok(PowerDamageTargetRef::ContextPlayer),
        other => Err(LoweringError::native(format!(
            "{label}.target has unsupported target reference `{other}`"
        ))),
    }
}

/// Strict Wave 8G parser for extended `creature_power_damage` instructions.
pub fn parse_creature_power_damage_ext_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CreaturePowerDamageExtSpec> {
    const LABEL: &str = "creature_power_damage";
    require_schema_v6(schema_version, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    if op != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op `creature_power_damage`, got `{op}`"
        )));
    }
    let kind = req_str(map, "kind", LABEL)?;
    match kind {
        "self_set" => {
            require_exact_keys_err(map, CREATURE_POWER_SELF_SET_KEYS, LABEL)?;
            let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
            if sv != 5 {
                return Err(LoweringError::native(format!(
                    "{LABEL} `self_set` requires schema_version 5 (got {sv})"
                )));
            }
            Ok(CreaturePowerDamageExtSpec::SelfSet { schema_version: sv })
        }
        "controller_set" => {
            require_exact_keys_err(map, CREATURE_POWER_CONTROLLER_SET_KEYS, LABEL)?;
            let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
            if sv != 6 {
                return Err(LoweringError::native(format!(
                    "{LABEL} `controller_set` requires schema_version 6 (got {sv})"
                )));
            }
            let amount = exact_u32(req_field(map, "amount", LABEL)?, "amount")?;
            if amount == 0 {
                return Err(LoweringError::native(
                    "creature_power_damage `controller_set` amount must be positive",
                ));
            }
            Ok(CreaturePowerDamageExtSpec::ControllerSet {
                schema_version: sv,
                amount,
            })
        }
        "each_opponent" => {
            require_exact_keys_err(map, CREATURE_POWER_EACH_OPPONENT_KEYS, LABEL)?;
            let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
            if sv != 3 {
                return Err(LoweringError::native(format!(
                    "{LABEL} `each_opponent` requires schema_version 3 (got {sv})"
                )));
            }
            let source = parse_power_damage_source(req_field(map, "source", LABEL)?, LABEL)?;
            if source != PowerDamageSourceRef::ContextCard {
                return Err(LoweringError::native(
                    "creature_power_damage `each_opponent` requires source `$context.card`",
                ));
            }
            let source_lki = parse_power_damage_lki(req_field(map, "source_lki", LABEL)?, LABEL)?
                .ok_or_else(|| {
                LoweringError::native(
                    "creature_power_damage `each_opponent` requires non-null occurrence LKI",
                )
            })?;
            if source_lki != PowerDamageSourceLki::OccurrencePowerDamageLki {
                return Err(LoweringError::native(
                    "creature_power_damage `each_opponent` requires `$context.occurrence_power_damage_lki`",
                ));
            }
            Ok(CreaturePowerDamageExtSpec::EachOpponent {
                schema_version: sv,
                source,
                source_lki,
            })
        }
        "target_power_creatures_and_opponents" => {
            require_exact_keys_err(map, CREATURE_POWER_TARGET_POWER_ALL_KEYS, LABEL)?;
            let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
            if sv != 8 {
                return Err(LoweringError::native(format!(
                    "{LABEL} `target_power_creatures_and_opponents` requires schema_version 8 (got {sv})"
                )));
            }
            let source = parse_power_damage_source(req_field(map, "source", LABEL)?, LABEL)?;
            if source != PowerDamageSourceRef::Target0 {
                return Err(LoweringError::native(
                    "creature_power_damage `target_power_creatures_and_opponents` requires source `$target.0`",
                ));
            }
            Ok(
                CreaturePowerDamageExtSpec::TargetPowerCreaturesAndOpponents {
                    schema_version: sv,
                    source,
                },
            )
        }
        "fight" | "bite" => {
            let parsed_kind = if kind == "fight" {
                PowerDamageKind::Fight
            } else {
                PowerDamageKind::Bite
            };
            let (sv_opt, recip_orig) = if map.contains_key("recipient_is_original_source") {
                require_exact_keys_err(map, CREATURE_POWER_SV4_BITE_KEYS, LABEL)?;
                if parsed_kind != PowerDamageKind::Bite {
                    return Err(LoweringError::native(
                        "recipient_is_original_source is only valid for `bite`",
                    ));
                }
                let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
                if sv != 4 {
                    return Err(LoweringError::native(format!(
                        "{LABEL} with recipient_is_original_source requires schema_version 4 (got {sv})"
                    )));
                }
                let flag = exact_bool(
                    req_field(map, "recipient_is_original_source", LABEL)?,
                    "recipient_is_original_source",
                )?;
                if !flag {
                    return Err(LoweringError::native(
                        "recipient_is_original_source must be `true` when present",
                    ));
                }
                (Some(sv), flag)
            } else if map.contains_key("schema_version") {
                require_exact_keys_err(map, CREATURE_POWER_SV3_BITE_KEYS, LABEL)?;
                if parsed_kind != PowerDamageKind::Bite {
                    return Err(LoweringError::native(
                        "schema_version 3 form is only valid for `bite`",
                    ));
                }
                let sv = exact_u64(req_field(map, "schema_version", LABEL)?, "schema_version")?;
                if sv != 3 {
                    return Err(LoweringError::native(format!(
                        "{LABEL} bite with schema_version requires 3 (got {sv})"
                    )));
                }
                (Some(sv), false)
            } else {
                require_exact_keys_err(map, CREATURE_POWER_BASE_KEYS, LABEL)?;
                (None, false)
            };

            let source = parse_power_damage_source(req_field(map, "source", LABEL)?, LABEL)?;
            let source_lki = parse_power_damage_lki(req_field(map, "source_lki", LABEL)?, LABEL)?;
            let target = parse_power_damage_target(req_field(map, "target", LABEL)?, LABEL)?;
            let target_must_be_creature = exact_bool(
                req_field(map, "target_must_be_creature", LABEL)?,
                "target_must_be_creature",
            )?;

            // Enforce source/LKI pairing invariants mined from the corpus.
            match (&source, source_lki) {
                (
                    PowerDamageSourceRef::SelfSource,
                    Some(PowerDamageSourceLki::CreaturePowerDamageSourceLki),
                ) => {}
                (
                    PowerDamageSourceRef::ContextCard,
                    Some(PowerDamageSourceLki::OccurrencePowerDamageLki),
                ) if sv_opt == Some(3) => {}
                (PowerDamageSourceRef::Target0, None) => {}
                (PowerDamageSourceRef::SourceAttachment(_), None)
                    if parsed_kind == PowerDamageKind::Fight => {}
                _ => {
                    return Err(LoweringError::native(format!(
                        "{LABEL} has invalid (kind, schema_version, source, source_lki) combination"
                    )));
                }
            }

            if target == PowerDamageTargetRef::ContextPlayer && target_must_be_creature {
                return Err(LoweringError::native(
                    "creature_power_damage with target `$context.player` requires `target_must_be_creature: false`",
                ));
            }
            if parsed_kind == PowerDamageKind::Fight && !target_must_be_creature {
                return Err(LoweringError::native(
                    "creature_power_damage `fight` requires `target_must_be_creature: true`",
                ));
            }
            if recip_orig
                && (source != PowerDamageSourceRef::Target0
                    || target != PowerDamageTargetRef::SelfSource
                    || !target_must_be_creature)
            {
                return Err(LoweringError::native(
                    "creature_power_damage sv=4 recipient_is_original_source requires `$target.0 -> $source` with target_must_be_creature=true",
                ));
            }

            Ok(CreaturePowerDamageExtSpec::Targeted(
                TargetedPowerDamageSpec {
                    kind: parsed_kind,
                    schema_version: sv_opt,
                    source,
                    source_lki,
                    target,
                    target_must_be_creature,
                    recipient_is_original_source: recip_orig,
                },
            ))
        }
        other => Err(LoweringError::native(format!(
            "{LABEL} has unsupported kind `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Bucket 2: move_public_zone_set filtered set w/ battlefield_controller+tapped
// (35 cards, 35 commander-legal, 36 nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicZoneOrigin {
    Graveyard,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicZoneDestination {
    Battlefield,
    Hand,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BattlefieldControllerMode {
    Owner,
    Actor,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SeatRelationMode {
    Actor,
    Any,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneBattlefieldSetSpec {
    pub schema_version: u64,
    pub origin: PublicZoneOrigin,
    pub destination: PublicZoneDestination,
    pub relation_axis: String,
    pub seat_relation: SeatRelationMode,
    pub exclude_source: bool,
    pub battlefield_controller: Option<BattlefieldControllerMode>,
    pub battlefield_tapped: bool,
    pub cast_spell_names: Option<String>,
    pub query: Map<String, Value>,
}

/// Strict Wave 8G parser for `move_public_zone_set.set` payloads carrying
/// `battlefield_controller` and `battlefield_tapped`.
pub fn parse_public_zone_battlefield_set_v6(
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
// Bucket 3: damage / damage_fixed_set with death_exile_scope
// (31 cards, 31 commander-legal, 34 nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DeathExileScope {
    TargetIncarnation,
    DealtCreatureIncarnations,
    TargetCreatureOrPlaneswalkerIncarnation,
    DealtPermanentIncarnations,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeathExileAmountSpec {
    Fixed {
        value: u32,
    },
    CastXEffectAmount {
        schema_version: u64,
        coefficient: u32,
    },
    PublicQueryEffectAmount {
        schema_version: u64,
        coefficient: u32,
        quantity: Map<String, Value>,
    },
    ScalarEffectAmount {
        schema_version: u64,
        coefficient: u32,
        binding_id: String,
        origin: String,
        aggregate: Map<String, Value>,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeathExileGroupSpec {
    pub kind: String,
    pub controller_relation: String,
    pub target_controller: Option<String>,
    pub query: Map<String, Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeathExileDamageSpec {
    Damage {
        source: String,
        target: String,
        amount: DeathExileAmountSpec,
        death_exile_scope: DeathExileScope,
    },
    DamageFixedSet {
        source: String,
        amount: DeathExileAmountSpec,
        death_exile_scope: DeathExileScope,
        groups: Vec<DeathExileGroupSpec>,
    },
}

fn parse_death_exile_scope(value: &Value, label: &str) -> LoweringResult<DeathExileScope> {
    match exact_str(value, &format!("{label}.death_exile_scope"))? {
        "target_incarnation" => Ok(DeathExileScope::TargetIncarnation),
        "dealt_creature_incarnations" => Ok(DeathExileScope::DealtCreatureIncarnations),
        "target_creature_or_planeswalker_incarnation" => {
            Ok(DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation)
        }
        "dealt_permanent_incarnations" => Ok(DeathExileScope::DealtPermanentIncarnations),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported death_exile_scope `{other}`"
        ))),
    }
}

fn parse_death_exile_amount(value: &Value, label: &str) -> LoweringResult<DeathExileAmountSpec> {
    match value {
        Value::Number(_) => {
            let n = exact_u32(value, &format!("{label}.amount"))?;
            if n == 0 {
                return Err(LoweringError::native(format!(
                    "{label}.amount must be positive"
                )));
            }
            Ok(DeathExileAmountSpec::Fixed { value: n })
        }
        Value::Object(obj) => {
            let kind = req_str(obj, "kind", &format!("{label}.amount"))?;
            match kind {
                "cast_x_effect_amount" => {
                    require_exact_keys_err(obj, AMOUNT_CAST_X_KEYS, &format!("{label}.amount"))?;
                    let sv = exact_u64(
                        req_field(obj, "schema_version", &format!("{label}.amount"))?,
                        "amount.schema_version",
                    )?;
                    if sv != 2 {
                        return Err(LoweringError::native(format!(
                            "{label}.amount cast_x_effect_amount requires schema_version 2 (got {sv})"
                        )));
                    }
                    let coefficient = exact_u32(
                        req_field(obj, "coefficient", &format!("{label}.amount"))?,
                        "amount.coefficient",
                    )?;
                    if coefficient == 0 {
                        return Err(LoweringError::native(
                            "cast_x_effect_amount coefficient must be positive",
                        ));
                    }
                    Ok(DeathExileAmountSpec::CastXEffectAmount {
                        schema_version: sv,
                        coefficient,
                    })
                }
                "public_query_effect_amount" => {
                    require_exact_keys_err(
                        obj,
                        AMOUNT_PUBLIC_QUERY_KEYS,
                        &format!("{label}.amount"),
                    )?;
                    let sv = exact_u64(
                        req_field(obj, "schema_version", &format!("{label}.amount"))?,
                        "amount.schema_version",
                    )?;
                    if sv != 1 {
                        return Err(LoweringError::native(format!(
                            "{label}.amount public_query_effect_amount requires schema_version 1 (got {sv})"
                        )));
                    }
                    let coefficient = exact_u32(
                        req_field(obj, "coefficient", &format!("{label}.amount"))?,
                        "amount.coefficient",
                    )?;
                    let quantity = req_field(obj, "quantity", &format!("{label}.amount"))?
                        .as_object()
                        .cloned()
                        .ok_or_else(|| {
                            LoweringError::native(format!(
                                "{label}.amount.quantity must be an object"
                            ))
                        })?;
                    Ok(DeathExileAmountSpec::PublicQueryEffectAmount {
                        schema_version: sv,
                        coefficient,
                        quantity,
                    })
                }
                "scalar_effect_amount" => {
                    require_exact_keys_err(
                        obj,
                        AMOUNT_SCALAR_AGGREGATE_KEYS,
                        &format!("{label}.amount"),
                    )?;
                    let sv = exact_u64(
                        req_field(obj, "schema_version", &format!("{label}.amount"))?,
                        "amount.schema_version",
                    )?;
                    if sv != 3 {
                        return Err(LoweringError::native(format!(
                            "{label}.amount scalar_effect_amount requires schema_version 3 (got {sv})"
                        )));
                    }
                    if !req_field(obj, "characteristic", &format!("{label}.amount"))?.is_null() {
                        return Err(LoweringError::native(
                            "scalar_effect_amount aggregate form requires null `characteristic`",
                        ));
                    }
                    if !req_field(obj, "history_fact", &format!("{label}.amount"))?.is_null() {
                        return Err(LoweringError::native(
                            "scalar_effect_amount aggregate form requires null `history_fact`",
                        ));
                    }
                    let coefficient = exact_u32(
                        req_field(obj, "coefficient", &format!("{label}.amount"))?,
                        "amount.coefficient",
                    )?;
                    let binding_id = exact_nonempty_str(
                        req_field(obj, "binding_id", &format!("{label}.amount"))?,
                        "amount.binding_id",
                    )?
                    .to_owned();
                    let origin = req_str(obj, "origin", &format!("{label}.amount"))?;
                    if origin != "public_characteristic_aggregate" {
                        return Err(LoweringError::native(format!(
                            "scalar_effect_amount expected origin `public_characteristic_aggregate`, got `{origin}`"
                        )));
                    }
                    let aggregate = req_field(obj, "aggregate", &format!("{label}.amount"))?
                        .as_object()
                        .cloned()
                        .ok_or_else(|| {
                            LoweringError::native(format!(
                                "{label}.amount.aggregate must be an object"
                            ))
                        })?;
                    Ok(DeathExileAmountSpec::ScalarEffectAmount {
                        schema_version: sv,
                        coefficient,
                        binding_id,
                        origin: origin.to_owned(),
                        aggregate,
                    })
                }
                other => Err(LoweringError::native(format!(
                    "{label}.amount has unsupported kind `{other}`"
                ))),
            }
        }
        _ => Err(LoweringError::native(format!(
            "{label}.amount must be a positive integer or typed amount object"
        ))),
    }
}

/// Strict Wave 8G parser for `damage` and `damage_fixed_set` instructions
/// carrying `death_exile_scope`.
pub fn parse_death_exile_damage_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<DeathExileDamageSpec> {
    const LABEL: &str = "death_exile_damage";
    require_schema_v6(schema_version, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    match op {
        "damage" => {
            require_exact_keys_err(map, DEATH_EXILE_DAMAGE_KEYS, LABEL)?;
            let source = req_str(map, "source", LABEL)?;
            if source != REF_SOURCE {
                return Err(LoweringError::native(format!(
                    "{LABEL} requires source `{REF_SOURCE}`, got `{source}`"
                )));
            }
            let target = req_str(map, "target", LABEL)?;
            if target != REF_TARGET_0 {
                return Err(LoweringError::native(format!(
                    "{LABEL} requires target `{REF_TARGET_0}`, got `{target}`"
                )));
            }
            let amount = parse_death_exile_amount(req_field(map, "amount", LABEL)?, LABEL)?;
            let death_exile_scope =
                parse_death_exile_scope(req_field(map, "death_exile_scope", LABEL)?, LABEL)?;
            Ok(DeathExileDamageSpec::Damage {
                source: source.to_owned(),
                target: target.to_owned(),
                amount,
                death_exile_scope,
            })
        }
        "damage_fixed_set" => {
            require_exact_keys_err(map, DEATH_EXILE_FIXED_SET_KEYS, LABEL)?;
            let source = req_str(map, "source", LABEL)?;
            if source != REF_SOURCE {
                return Err(LoweringError::native(format!(
                    "{LABEL} requires source `{REF_SOURCE}`, got `{source}`"
                )));
            }
            let amount = parse_death_exile_amount(req_field(map, "amount", LABEL)?, LABEL)?;
            let death_exile_scope =
                parse_death_exile_scope(req_field(map, "death_exile_scope", LABEL)?, LABEL)?;
            let raw_groups = req_field(map, "groups", LABEL)?
                .as_array()
                .ok_or_else(|| LoweringError::native(format!("{LABEL}.groups must be an array")))?;
            if raw_groups.is_empty() {
                return Err(LoweringError::native(format!(
                    "{LABEL}.groups must be non-empty"
                )));
            }
            let mut groups = Vec::with_capacity(raw_groups.len());
            for (idx, item) in raw_groups.iter().enumerate() {
                let g_label = format!("{LABEL}.groups[{idx}]");
                let g_obj = item
                    .as_object()
                    .ok_or_else(|| LoweringError::native(format!("{g_label} must be an object")))?;
                require_exact_keys_err(g_obj, DEATH_EXILE_GROUP_KEYS, &g_label)?;
                let kind = req_str(g_obj, "kind", &g_label)?;
                if kind != "permanents" {
                    return Err(LoweringError::native(format!(
                        "{g_label} expected kind `permanents`, got `{kind}`"
                    )));
                }
                let controller_relation = req_str(g_obj, "controller_relation", &g_label)?;
                if controller_relation != "any" {
                    return Err(LoweringError::native(format!(
                        "{g_label} expected controller_relation `any`, got `{controller_relation}`"
                    )));
                }
                let tc_val = req_field(g_obj, "target_controller", &g_label)?;
                let target_controller = if tc_val.is_null() {
                    None
                } else {
                    Some(
                        exact_nonempty_str(tc_val, &format!("{g_label}.target_controller"))?
                            .to_owned(),
                    )
                };
                let query = req_field(g_obj, "query", &g_label)?
                    .as_object()
                    .cloned()
                    .ok_or_else(|| {
                        LoweringError::native(format!("{g_label}.query must be an object"))
                    })?;
                groups.push(DeathExileGroupSpec {
                    kind: kind.to_owned(),
                    controller_relation: controller_relation.to_owned(),
                    target_controller,
                    query,
                });
            }
            Ok(DeathExileDamageSpec::DamageFixedSet {
                source: source.to_owned(),
                amount,
                death_exile_scope,
                groups,
            })
        }
        other => Err(LoweringError::native(format!(
            "{LABEL} expected op `damage` or `damage_fixed_set`, got `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test fixture must be a JSON object")
    }

    #[test]
    fn gates_all_entrypoints_on_schema_version_6() {
        let p1 = json!({
            "op": "creature_power_damage",
            "kind": "self_set",
            "schema_version": 5
        });
        assert!(parse_creature_power_damage_ext_v6(5, as_map(&p1)).is_err());

        let p2 = json!({
            "schema_version": 3,
            "origin": "graveyard",
            "destination": "battlefield",
            "relation_axis": "owner",
            "seat_relation": "actor",
            "target_seat": null,
            "exclude_source": false,
            "battlefield_controller": "owner",
            "battlefield_tapped": false,
            "query": {}
        });
        assert!(parse_public_zone_battlefield_set_v6(5, as_map(&p2)).is_err());

        let p3 = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 3,
            "death_exile_scope": "target_incarnation"
        });
        assert!(parse_death_exile_damage_v6(5, as_map(&p3)).is_err());
    }

    #[test]
    fn parses_creature_power_damage_ext_variants_and_rejects_bad_keys() {
        let fight = json!({
            "op": "creature_power_damage",
            "kind": "fight",
            "source": "$source",
            "source_lki": "$context.creature_power_damage_source_lki",
            "target": "$target.0",
            "target_must_be_creature": true
        });
        let parsed = parse_creature_power_damage_ext_v6(6, as_map(&fight)).unwrap();
        assert!(matches!(
            parsed,
            CreaturePowerDamageExtSpec::Targeted(TargetedPowerDamageSpec {
                kind: PowerDamageKind::Fight,
                source: PowerDamageSourceRef::SelfSource,
                source_lki: Some(PowerDamageSourceLki::CreaturePowerDamageSourceLki),
                target: PowerDamageTargetRef::Target0,
                target_must_be_creature: true,
                recipient_is_original_source: false,
                ..
            })
        ));

        let sv4 = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "schema_version": 4,
            "source": "$target.0",
            "source_lki": null,
            "target": "$source",
            "target_must_be_creature": true,
            "recipient_is_original_source": true
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&sv4)).is_ok());

        let extra_key = json!({
            "op": "creature_power_damage",
            "kind": "self_set",
            "schema_version": 5,
            "extra": true
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&extra_key)).is_err());
    }

    #[test]
    fn parses_creature_power_damage_source_attachment_and_set_variants() {
        let attach = json!({
            "op": "creature_power_damage",
            "kind": "fight",
            "source": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "source_lki": null,
            "target": "$target.0",
            "target_must_be_creature": true
        });
        assert!(matches!(
            parse_creature_power_damage_ext_v6(6, as_map(&attach)).unwrap(),
            CreaturePowerDamageExtSpec::Targeted(TargetedPowerDamageSpec {
                source: PowerDamageSourceRef::SourceAttachment(_),
                ..
            })
        ));

        let ctrl = json!({
            "op": "creature_power_damage",
            "kind": "controller_set",
            "schema_version": 6,
            "amount": 1
        });
        assert!(matches!(
            parse_creature_power_damage_ext_v6(6, as_map(&ctrl)).unwrap(),
            CreaturePowerDamageExtSpec::ControllerSet {
                schema_version: 6,
                amount: 1
            }
        ));

        let each_opp = json!({
            "op": "creature_power_damage",
            "kind": "each_opponent",
            "schema_version": 3,
            "source": "$context.card",
            "source_lki": "$context.occurrence_power_damage_lki"
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&each_opp)).is_ok());

        let ignition = json!({
            "op": "creature_power_damage",
            "kind": "target_power_creatures_and_opponents",
            "schema_version": 8,
            "source": "$target.0"
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&ignition)).is_ok());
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

    #[test]
    fn parses_death_exile_damage_and_fixed_set_variants() {
        let single = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": {
                "kind": "cast_x_effect_amount",
                "schema_version": 2,
                "coefficient": 2
            },
            "death_exile_scope": "target_incarnation"
        });
        assert!(matches!(
            parse_death_exile_damage_v6(6, as_map(&single)).unwrap(),
            DeathExileDamageSpec::Damage {
                death_exile_scope: DeathExileScope::TargetIncarnation,
                amount: DeathExileAmountSpec::CastXEffectAmount {
                    schema_version: 2,
                    coefficient: 2
                },
                ..
            }
        ));

        let sweep = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 3,
            "death_exile_scope": "dealt_creature_incarnations",
            "groups": [{
                "kind": "permanents",
                "controller_relation": "any",
                "target_controller": null,
                "query": { "types_all": ["creature"] }
            }]
        });
        assert!(matches!(
            parse_death_exile_damage_v6(6, as_map(&sweep)).unwrap(),
            DeathExileDamageSpec::DamageFixedSet {
                death_exile_scope: DeathExileScope::DealtCreatureIncarnations,
                ..
            }
        ));

        let bad_scope = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 3,
            "death_exile_scope": "unknown_scope"
        });
        assert!(parse_death_exile_damage_v6(6, as_map(&bad_scope)).is_err());
    }

    #[test]
    fn parses_all_death_exile_scope_values_and_rejects_invalid() {
        let cases = [
            ("target_incarnation", DeathExileScope::TargetIncarnation),
            (
                "dealt_creature_incarnations",
                DeathExileScope::DealtCreatureIncarnations,
            ),
            (
                "target_creature_or_planeswalker_incarnation",
                DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation,
            ),
            (
                "dealt_permanent_incarnations",
                DeathExileScope::DealtPermanentIncarnations,
            ),
        ];

        for (raw, expected) in cases {
            let parsed = parse_death_exile_scope(&json!(raw), "death_exile_damage")
                .unwrap_or_else(|err| panic!("expected scope `{raw}` to parse: {err:?}"));
            assert_eq!(parsed, expected);
        }

        let dmg = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 3,
            "death_exile_scope": "dealt_permanent_incarnations"
        });
        assert!(matches!(
            parse_death_exile_damage_v6(6, as_map(&dmg)).unwrap(),
            DeathExileDamageSpec::Damage {
                death_exile_scope: DeathExileScope::DealtPermanentIncarnations,
                ..
            }
        ));

        let err = parse_death_exile_scope(&json!("invalid_scope"), "death_exile_damage")
            .expect_err("invalid death_exile_scope must be rejected");
        assert!(err.message.contains("death_exile_scope"));
    }

    #[test]
    fn validates_context_player_and_self_target_bite_variants() {
        let context_player_bite = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$source",
            "source_lki": "$context.creature_power_damage_source_lki",
            "target": "$context.player",
            "target_must_be_creature": false
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&context_player_bite)).is_ok());

        let bad_context_player = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$source",
            "source_lki": "$context.creature_power_damage_source_lki",
            "target": "$context.player",
            "target_must_be_creature": true
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&bad_context_player)).is_err());

        let self_target_bite = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.0",
            "target_must_be_creature": true
        });
        assert!(parse_creature_power_damage_ext_v6(6, as_map(&self_target_bite)).is_ok());
    }
}
