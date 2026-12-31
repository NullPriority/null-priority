//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile submodule for non-battlefield continuous source scopes
//! (`active_zone` in `{"all", "exile", "graveyard", "stack", "command"}`).
//! Covers all 65 cards (62 commander-legal, 3 non-commander) hitting
//! `"unsupported continuous source scope or additional semantic operands"` in
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_cont_sources;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!    - `require_static_shell_in` (line ~304): keep the strict battlefield default untouched.
//!    - Before falling through to `require_static_shell(ability, EVENT_EVALUATE)` in the
//!      continuous lowering dispatcher, dispatch non-battlefield `characteristics.evaluate`
//!      abilities (`ability.active_zone != "battlefield"`) to:
//!      `w8_cont_sources::lower_continuous_source_scope(ctx.schema_version, ability)`
//!      which returns `Ok(None)` for battlefield abilities and pre-v6 schemas, and strictly
//!      validates all 5 non-battlefield source-zone families at schema v6+.
//!
//! 3. Observed corpus breakdown (65 total cards / 62 commander-legal / 3 non-commander):
//!    - `active_zone = "all"` (27 total, 24 cmd):
//!      * `ability.static.component-scope.v1` / `max-speed-component-scope-v1` (27)
//!    - `active_zone = "exile"` (15 total, 15 cmd):
//!      * `continuous.ability.cipher-encoding.v1` / `cipher-exile-grant-v1` (15)
//!    - `active_zone = "graveyard"` (6 total, 6 cmd):
//!      * `continuous.characteristics.graveyard-public-state.v1` (5: Brawn, Wonder, Filth, Valor, Anger)
//!      * `continuous.ability.graveyard-query-grant.v1` (1: Riftstone Portal)
//!    - `active_zone = "stack"` (5 total, 5 cmd):
//!      * `continuous.ability.conditional-flash.v1` (5: Crashing Tide, Take for a Ride, ...)
//!    - `active_zone = "command"` (12 total, 12 cmd — planeswalker emblems):
//!      * `continuous.anthem.fixed-query.v2` (4: Ajani Resolute, Gideon, Sorin, Kaito)
//!      * `continuous.characteristics.fixed-query-grant.v1` (3: Elspeth SC, Vivien Reid, Garruk CH)
//!      * `continuous.ability.fixed-query-keyword-grant.v1` (3: Domri Rade, Nissa WSW, Elspeth KE)
//!      * `continuous.ability.fixed-query-grant.v1` (1: Liliana of the Dark Realms)
//!      * `continuous.command_spell_storm.v1` (1: Ral, Crackling Wit)
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_str_list, exact_u64,
    is_version_one, require_keys,
};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate_ext;
use super::quantities::{lower_modifier_keywords, lower_public_condition_ext};
use crate::game::artifacts::Keyword;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::quantity::PublicCondition;
use crate::game::state::Zone;

pub const EVENT_EVALUATE: &str = "characteristics.evaluate";

pub const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub const HANDLER_CIPHER_ENCODING: &str = "continuous.ability.cipher-encoding.v1";
pub const HANDLER_GRAVEYARD_PUBLIC_STATE: &str =
    "continuous.characteristics.graveyard-public-state.v1";
pub const HANDLER_GRAVEYARD_QUERY_GRANT: &str = "continuous.ability.graveyard-query-grant.v1";
pub const HANDLER_CONDITIONAL_FLASH: &str = "continuous.ability.conditional-flash.v1";
pub const HANDLER_COMMAND_ANTHEM_V2: &str = "continuous.anthem.fixed-query.v2";
pub const HANDLER_COMMAND_CHAR_GRANT_V1: &str = "continuous.characteristics.fixed-query-grant.v1";
pub const HANDLER_COMMAND_KEYWORD_GRANT_V1: &str =
    "continuous.ability.fixed-query-keyword-grant.v1";
pub const HANDLER_COMMAND_ABILITY_GRANT_V1: &str = "continuous.ability.fixed-query-grant.v1";
pub const HANDLER_COMMAND_SPELL_STORM: &str = "continuous.command_spell_storm.v1";

const CAP_VARIANT_SPEED: &str = "variant.speed.player";
const CAP_CIPHER: &str = "casting.lifecycle.cipher";
const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
const CAP_GRAVEYARD_STATIC_GRANT: &str = "continuous.ability.graveyard_static_grant";
const CAP_GRAVEYARD_TYPED_GRANT: &str = "continuous.ability.graveyard_typed_grant";
const CAP_FIXED_PUBLIC_STATE: &str = "continuous.characteristics.fixed_public_state";
const CAP_CONDITIONAL_SELF_FLASH: &str = "timing.cast.conditional_self_flash";
const CAP_EMBLEM_COMPILED: &str = "object.emblem.compiled_abilities";
const CAP_EMBLEM_STORM: &str = "object.emblem.controlled_instant_sorcery_storm";
const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";

const SHELL_KEYS_MINIMAL: &[&str] = &["event", "handler_id", "schema_version"];
const SHELL_KEYS_COMPONENT_SCOPE: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const SHELL_KEYS_GRAVEYARD_PUBLIC_STATE: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "schema_version",
    "source_condition",
    "target",
];
const SHELL_KEYS_CONDITIONAL_FLASH: &[&str] =
    &["event", "handler_id", "schema_version", "source_condition"];
const SHELL_KEYS_CONDITION_MODIFIER: &[&str] =
    &["condition", "event", "handler_id", "modifier", "schema_version"];

const COMPONENT_SCOPE_VALUE_KEYS: &[&str] = &[
    "applicability",
    "child_semantic_keys",
    "keywords",
    "parent_semantic_key",
    "schema_version",
];
const SPEED_APPLICABILITY_KEYS: &[&str] = &["designation", "kind", "minimum"];
const CONDITION_KEYS: &[&str] = &["exclude_source", "predicate", "target_controller"];
const TARGET_FIXED_QUERY_KEYS: &[&str] = &[
    "exclude_source",
    "kind",
    "predicate",
    "target_controller",
    "types_all",
];
const MODIFIER_PT_KEYS: &[&str] = &["power", "toughness"];
const MODIFIER_KEYWORDS_KEYS: &[&str] = &["add_abilities"];
const MODIFIER_CHAR_KEYS: &[&str] = &["add_abilities", "power", "toughness"];
const MODIFIER_FRAGMENTS_KEYS: &[&str] = &["add_ability_fragments"];
const GRANTED_ACTIVATED_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "mana",
    "mana_ability",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
];

/// Verified non-battlefield continuous source-scope specification.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ContinuousSourceSpec {
    /// `active_zone = "all"`: max-speed static component scope (`minimum == 4`).
    MaxSpeedComponentScope(MaxSpeedComponentScopeSpec),
    /// `active_zone = "exile"`: cipher-encoded spell grant on an exiled card.
    CipherEncoding(CipherEncodingSourceSpec),
    /// `active_zone = "graveyard"`: public-state continuous grant (e.g. *Brawn*, *Wonder*).
    GraveyardPublicState(GraveyardPublicStateGrantSpec),
    /// `active_zone = "graveyard"`: granted activated mana ability (e.g. *Riftstone Portal*).
    GraveyardQueryActivated(GraveyardQueryActivatedSpec),
    /// `active_zone = "stack"`: conditional self-flash active while on the stack.
    ConditionalSelfFlash(ConditionalSelfFlashSourceSpec),
    /// `active_zone = "command"`: command-zone emblem continuous effect.
    CommandEmblem(CommandEmblemSpec),
}

impl ContinuousSourceSpec {
    /// Exact source zone required for this continuous ability to apply.
    pub fn source_zone(&self) -> &'static str {
        match self {
            Self::MaxSpeedComponentScope(_) => "all",
            Self::CipherEncoding(_) => "exile",
            Self::GraveyardPublicState(_) | Self::GraveyardQueryActivated(_) => "graveyard",
            Self::ConditionalSelfFlash(_) => "stack",
            Self::CommandEmblem(_) => "command",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct MaxSpeedComponentScopeSpec {
    pub parent_semantic_key: String,
    pub child_semantic_keys: Vec<String>,
    pub minimum_speed: u64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CipherEncodingSourceSpec {
    pub ability_id: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GraveyardPublicStateGrantSpec {
    pub source_condition: PublicCondition,
    pub target_controller: ControllerRelation,
    pub target_predicate: ObjectPredicate,
    pub exclude_source: bool,
    pub power: i32,
    pub toughness: i32,
    pub add_keywords: Vec<Keyword>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GraveyardQueryActivatedSpec {
    pub target_controller: ControllerRelation,
    pub target_predicate: ObjectPredicate,
    pub exclude_source: bool,
    pub granted_abilities: Vec<GrantedActivatedManaSpec>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GrantedActivatedManaSpec {
    pub ability_id: String,
    pub semantic_key: String,
    pub cost_text: String,
    pub effect_text: String,
    pub tap_source: bool,
    pub mana_ability: bool,
    pub sorcery_speed: bool,
    pub fixed_mana_outputs: Vec<BTreeMap<String, u32>>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConditionalSelfFlashSourceSpec {
    pub source_condition: PublicCondition,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CommandEmblemSpec {
    FixedQueryAnthem {
        target_controller: ControllerRelation,
        target_predicate: ObjectPredicate,
        exclude_source: bool,
        power: i32,
        toughness: i32,
    },
    FixedQueryCharGrant {
        target_controller: ControllerRelation,
        target_predicate: ObjectPredicate,
        exclude_source: bool,
        power: i32,
        toughness: i32,
        add_keywords: Vec<Keyword>,
    },
    FixedQueryKeywordGrant {
        target_controller: ControllerRelation,
        target_predicate: ObjectPredicate,
        exclude_source: bool,
        add_keywords: Vec<Keyword>,
    },
    FixedQueryActivatedGrant {
        target_controller: ControllerRelation,
        target_predicate: ObjectPredicate,
        exclude_source: bool,
        granted_abilities: Vec<GrantedActivatedManaSpec>,
    },
    ControlledSpellStorm {
        ability_id: String,
    },
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {schema_version})"
        )));
    }
    Ok(())
}

fn has_exact_keys<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = require_keys(value, expected, label)?;
    if map.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} contains unexpected extra fields"
        )));
    }
    Ok(map)
}

fn require_no_extra_shell_operands(ability: &AbilityIR, expected_zone: &str) -> LoweringResult<()> {
    if ability.event != EVENT_EVALUATE
        || ability.active_zone != expected_zone
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(
            "unsupported continuous source scope or additional semantic operands",
        ));
    }
    Ok(())
}

fn require_handler<'a>(
    handler: &'a Value,
    handler_id: &str,
    schema_version: u64,
    keys: &[&str],
) -> LoweringResult<&'a Map<String, Value>> {
    let label = format!("unsupported continuous source handler envelope for {handler_id}");
    let map = has_exact_keys(handler, keys, &label)?;
    if exact_str(&map["handler_id"], "handler_id")? != handler_id
        || exact_u64(&map["schema_version"], "handler schema_version")? != schema_version
        || exact_str(&map["event"], "handler event")? != EVENT_EVALUATE
    {
        return Err(LoweringError::native(label));
    }
    Ok(map)
}

fn require_capabilities(ability: &AbilityIR, required: &[&str]) -> LoweringResult<()> {
    let missing: Vec<&str> = required
        .iter()
        .copied()
        .filter(|cap| !ability.has_capability(cap))
        .collect();
    if !missing.is_empty() {
        return Err(LoweringError::native(format!(
            "continuous source descriptor lacks required capabilities: {missing:?}"
        )));
    }
    Ok(())
}

fn parse_controller(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "source_controller" => Ok(ControllerRelation::ContextController),
        "source_opponents" => Ok(ControllerRelation::Opponent),
        other => Err(LoweringError::native(format!(
            "unsupported continuous source target_controller {other:?}"
        ))),
    }
}

fn parse_condition_block(
    raw: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<(ControllerRelation, ObjectPredicate, bool)> {
    let map = has_exact_keys(raw, CONDITION_KEYS, label)?;
    let exclude_source = exact_bool(&map["exclude_source"], "condition.exclude_source")?;
    let controller = parse_controller(exact_str(
        &map["target_controller"],
        "condition.target_controller",
    )?)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        schema_version,
        true,
        true,
        false,
    )?;
    Ok((controller, predicate, exclude_source))
}

fn parse_fixed_query_target(
    raw: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<(ControllerRelation, ObjectPredicate, bool)> {
    let map = has_exact_keys(raw, TARGET_FIXED_QUERY_KEYS, label)?;
    if exact_str(&map["kind"], "target.kind")? != "fixed_query" {
        return Err(LoweringError::native(format!(
            "{label}: target.kind must be \"fixed_query\""
        )));
    }
    let types_all = exact_str_list(&map["types_all"], "target.types_all")?;
    if !types_all.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}: non-empty top-level target.types_all is not supported"
        )));
    }
    let exclude_source = exact_bool(&map["exclude_source"], "target.exclude_source")?;
    let controller = parse_controller(exact_str(
        &map["target_controller"],
        "target.target_controller",
    )?)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        schema_version,
        true,
        true,
        false,
    )?;
    Ok((controller, predicate, exclude_source))
}

fn parse_granted_activated_mana_fragments(
    raw_modifier: &Value,
    label: &str,
) -> LoweringResult<Vec<GrantedActivatedManaSpec>> {
    let mod_map = has_exact_keys(raw_modifier, MODIFIER_FRAGMENTS_KEYS, label)?;
    let arr = mod_map["add_ability_fragments"]
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}: fragments must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}: add_ability_fragments must not be empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for entry in arr {
        let frag = has_exact_keys(entry, &["kind", "value"], label)?;
        if exact_str(&frag["kind"], "fragment.kind")? != "granted_activated" {
            return Err(LoweringError::native(format!(
                "{label}: unsupported fragment.kind"
            )));
        }
        let val = has_exact_keys(&frag["value"], GRANTED_ACTIVATED_VALUE_KEYS, label)?;
        if !is_version_one(&val["schema_version"]) {
            return Err(LoweringError::native(format!(
                "{label}: granted_activated schema_version must be 1"
            )));
        }
        let ability_id = exact_str(&val["ability_id"], "granted_activated.ability_id")?.to_string();
        let semantic_key =
            exact_str(&val["semantic_key"], "granted_activated.semantic_key")?.to_string();
        let cost_text = exact_str(&val["cost_text"], "granted_activated.cost_text")?.to_string();
        let effect_text =
            exact_str(&val["effect_text"], "granted_activated.effect_text")?.to_string();
        if ability_id.is_empty() || semantic_key.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}: ability_id and semantic_key must be non-empty"
            )));
        }
        let mana_map = val["mana"]
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label}: mana must be an object")))?;
        if !mana_map.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}: non-empty activation mana cost is not yet supported"
            )));
        }
        let mana_ability = exact_bool(&val["mana_ability"], "granted_activated.mana_ability")?;
        let sorcery_speed = exact_bool(&val["sorcery_speed"], "granted_activated.sorcery_speed")?;
        let tap_source = exact_bool(&val["tap_source"], "granted_activated.tap_source")?;
        if !mana_ability {
            return Err(LoweringError::native(format!(
                "{label}: only granted mana abilities are supported"
            )));
        }
        let outputs_arr = val["fixed_mana_outputs"].as_array().ok_or_else(|| {
            LoweringError::native(format!("{label}: fixed_mana_outputs must be an array"))
        })?;
        if outputs_arr.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}: fixed_mana_outputs must not be empty"
            )));
        }
        let mut fixed_mana_outputs = Vec::with_capacity(outputs_arr.len());
        for option in outputs_arr {
            let opt_map = option.as_object().ok_or_else(|| {
                LoweringError::native(format!("{label}: mana output option must be an object"))
            })?;
            if opt_map.is_empty() {
                return Err(LoweringError::native(format!(
                    "{label}: mana output option must not be empty"
                )));
            }
            let mut parsed = BTreeMap::new();
            for (symbol, amount) in opt_map {
                let count = exact_u64(amount, "fixed_mana_outputs.amount")?;
                if count == 0 || count > u32::MAX as u64 {
                    return Err(LoweringError::native(format!(
                        "{label}: mana output amount out of range"
                    )));
                }
                parsed.insert(symbol.clone(), count as u32);
            }
            fixed_mana_outputs.push(parsed);
        }
        out.push(GrantedActivatedManaSpec {
            ability_id,
            semantic_key,
            cost_text,
            effect_text,
            tap_source,
            mana_ability,
            sorcery_speed,
            fixed_mana_outputs,
        });
    }
    Ok(out)
}

/// Strictly parse and validate a non-battlefield continuous source-scope ability.
///
/// Returns `Ok(None)` when `schema_version < 6` or when `ability.active_zone == "battlefield"`
/// (or `ability.event != "characteristics.evaluate"`).
pub fn lower_continuous_source_scope(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<ContinuousSourceSpec>> {
    if schema_version < 6
        || ability.event != EVENT_EVALUATE
        || ability.active_zone == "battlefield"
    {
        return Ok(None);
    }
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "non-battlefield continuous source requires exactly one handler",
        ));
    }
    let handler = &ability.handlers[0];
    let handler_id = handler
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("continuous source handler missing handler_id"))?;

    match (ability.active_zone.as_str(), handler_id) {
        ("all", HANDLER_COMPONENT_SCOPE) => {
            lower_max_speed_component_scope(schema_version, ability, handler)
                .map(|spec| Some(ContinuousSourceSpec::MaxSpeedComponentScope(spec)))
        }
        ("exile", HANDLER_CIPHER_ENCODING) => {
            lower_cipher_encoding(schema_version, ability, handler)
                .map(|spec| Some(ContinuousSourceSpec::CipherEncoding(spec)))
        }
        ("graveyard", HANDLER_GRAVEYARD_PUBLIC_STATE) => {
            lower_graveyard_public_state(schema_version, ability, handler)
                .map(|spec| Some(ContinuousSourceSpec::GraveyardPublicState(spec)))
        }
        ("graveyard", HANDLER_GRAVEYARD_QUERY_GRANT) => {
            lower_graveyard_query_grant(schema_version, ability, handler)
                .map(|spec| Some(ContinuousSourceSpec::GraveyardQueryActivated(spec)))
        }
        ("stack", HANDLER_CONDITIONAL_FLASH) => {
            lower_conditional_self_flash(schema_version, ability, handler)
                .map(|spec| Some(ContinuousSourceSpec::ConditionalSelfFlash(spec)))
        }
        ("command", HANDLER_COMMAND_ANTHEM_V2)
        | ("command", HANDLER_COMMAND_CHAR_GRANT_V1)
        | ("command", HANDLER_COMMAND_KEYWORD_GRANT_V1)
        | ("command", HANDLER_COMMAND_ABILITY_GRANT_V1)
        | ("command", HANDLER_COMMAND_SPELL_STORM) => {
            lower_command_emblem(schema_version, ability, handler, handler_id)
                .map(|spec| Some(ContinuousSourceSpec::CommandEmblem(spec)))
        }
        _ => Err(LoweringError::native(
            "unsupported continuous source scope or additional semantic operands",
        )),
    }
}

pub fn lower_max_speed_component_scope(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<MaxSpeedComponentScopeSpec> {
    require_v6(schema_version, HANDLER_COMPONENT_SCOPE)?;
    require_no_extra_shell_operands(ability, "all")?;
    require_capabilities(ability, &[CAP_VARIANT_SPEED])?;
    let map = require_handler(handler, HANDLER_COMPONENT_SCOPE, 1, SHELL_KEYS_COMPONENT_SCOPE)?;
    let frag = has_exact_keys(
        &map["fragment"],
        &["kind", "value"],
        "static_component_scope fragment",
    )?;
    if exact_str(&frag["kind"], "fragment.kind")? != "static_component_scope" {
        return Err(LoweringError::native(
            "expected static_component_scope fragment kind",
        ));
    }
    let val = has_exact_keys(
        &frag["value"],
        COMPONENT_SCOPE_VALUE_KEYS,
        "static_component_scope.value",
    )?;
    if !is_version_one(&val["schema_version"]) {
        return Err(LoweringError::native(
            "static_component_scope schema_version must be 1",
        ));
    }
    let keywords = exact_str_list(&val["keywords"], "static_component_scope.keywords")?;
    if !keywords.is_empty() {
        return Err(LoweringError::native(
            "non-empty static_component_scope.keywords is not supported",
        ));
    }
    let parent_semantic_key =
        exact_str(&val["parent_semantic_key"], "parent_semantic_key")?.to_string();
    let child_semantic_keys: Vec<String> =
        exact_str_list(&val["child_semantic_keys"], "child_semantic_keys")?
            .into_iter()
            .map(str::to_string)
            .collect();
    if parent_semantic_key.is_empty() || child_semantic_keys.is_empty() {
        return Err(LoweringError::native(
            "static_component_scope requires non-empty parent and child semantic keys",
        ));
    }
    let app = has_exact_keys(
        &val["applicability"],
        SPEED_APPLICABILITY_KEYS,
        "static_component_scope.applicability",
    )?;
    if exact_str(&app["kind"], "applicability.kind")? != "controller_speed_equals"
        || exact_str(&app["designation"], "applicability.designation")? != "controller_speed"
    {
        return Err(LoweringError::native(
            "unsupported static_component_scope applicability",
        ));
    }
    let minimum_speed = exact_u64(&app["minimum"], "applicability.minimum")?;
    if minimum_speed != 4 {
        return Err(LoweringError::native(format!(
            "max-speed component scope requires minimum == 4 (got {minimum_speed})"
        )));
    }
    Ok(MaxSpeedComponentScopeSpec {
        parent_semantic_key,
        child_semantic_keys,
        minimum_speed,
    })
}

pub fn lower_cipher_encoding(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<CipherEncodingSourceSpec> {
    require_v6(schema_version, HANDLER_CIPHER_ENCODING)?;
    require_no_extra_shell_operands(ability, "exile")?;
    require_capabilities(ability, &[CAP_CIPHER, CAP_FIXED_QUERY_GRANT])?;
    let _ = require_handler(handler, HANDLER_CIPHER_ENCODING, 1, SHELL_KEYS_MINIMAL)?;
    Ok(CipherEncodingSourceSpec {
        ability_id: ability.ability_id.clone(),
    })
}

pub fn lower_graveyard_public_state(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<GraveyardPublicStateGrantSpec> {
    require_v6(schema_version, HANDLER_GRAVEYARD_PUBLIC_STATE)?;
    require_no_extra_shell_operands(ability, "graveyard")?;
    require_capabilities(
        ability,
        &[CAP_GRAVEYARD_STATIC_GRANT, CAP_FIXED_PUBLIC_STATE],
    )?;
    let map = require_handler(
        handler,
        HANDLER_GRAVEYARD_PUBLIC_STATE,
        1,
        SHELL_KEYS_GRAVEYARD_PUBLIC_STATE,
    )?;
    let source_condition =
        lower_public_condition_ext(&map["source_condition"], schema_version, false)?;
    let (target_controller, target_predicate, exclude_source) =
        parse_fixed_query_target(&map["target"], schema_version, "graveyard public-state target")?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        MODIFIER_CHAR_KEYS,
        "graveyard public-state modifier",
    )?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
    let add_keywords = lower_modifier_keywords(&mod_map["add_abilities"], schema_version)?;
    if power == 0 && toughness == 0 && add_keywords.is_empty() {
        return Err(LoweringError::native(
            "graveyard public-state modifier must affect p/t or grant keywords",
        ));
    }
    Ok(GraveyardPublicStateGrantSpec {
        source_condition,
        target_controller,
        target_predicate,
        exclude_source,
        power,
        toughness,
        add_keywords,
    })
}

pub fn lower_graveyard_query_grant(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<GraveyardQueryActivatedSpec> {
    require_v6(schema_version, HANDLER_GRAVEYARD_QUERY_GRANT)?;
    require_no_extra_shell_operands(ability, "graveyard")?;
    require_capabilities(
        ability,
        &[CAP_GRAVEYARD_STATIC_GRANT, CAP_GRAVEYARD_TYPED_GRANT],
    )?;
    let map = require_handler(
        handler,
        HANDLER_GRAVEYARD_QUERY_GRANT,
        1,
        SHELL_KEYS_CONDITION_MODIFIER,
    )?;
    let (target_controller, target_predicate, exclude_source) =
        parse_condition_block(&map["condition"], schema_version, "graveyard query condition")?;
    let granted_abilities =
        parse_granted_activated_mana_fragments(&map["modifier"], "graveyard query modifier")?;
    Ok(GraveyardQueryActivatedSpec {
        target_controller,
        target_predicate,
        exclude_source,
        granted_abilities,
    })
}

pub fn lower_conditional_self_flash(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ConditionalSelfFlashSourceSpec> {
    require_v6(schema_version, HANDLER_CONDITIONAL_FLASH)?;
    require_no_extra_shell_operands(ability, "stack")?;
    require_capabilities(
        ability,
        &[CAP_FIXED_PUBLIC_STATE, CAP_CONDITIONAL_SELF_FLASH],
    )?;
    let map = require_handler(
        handler,
        HANDLER_CONDITIONAL_FLASH,
        1,
        SHELL_KEYS_CONDITIONAL_FLASH,
    )?;
    let source_condition =
        lower_public_condition_ext(&map["source_condition"], schema_version, false)?;
    Ok(ConditionalSelfFlashSourceSpec { source_condition })
}

pub fn lower_command_emblem(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
    handler_id: &str,
) -> LoweringResult<CommandEmblemSpec> {
    require_v6(schema_version, handler_id)?;
    require_no_extra_shell_operands(ability, "command")?;
    require_capabilities(ability, &[CAP_EMBLEM_COMPILED])?;

    match handler_id {
        HANDLER_COMMAND_ANTHEM_V2 => {
            require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
            let map = require_handler(
                handler,
                HANDLER_COMMAND_ANTHEM_V2,
                2,
                SHELL_KEYS_CONDITION_MODIFIER,
            )?;
            let (target_controller, target_predicate, exclude_source) =
                parse_condition_block(&map["condition"], schema_version, "command anthem condition")?;
            let mod_map = has_exact_keys(
                &map["modifier"],
                MODIFIER_PT_KEYS,
                "command anthem modifier",
            )?;
            let power = exact_i32(&mod_map["power"], "modifier.power")?;
            let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
            if power == 0 && toughness == 0 {
                return Err(LoweringError::native(
                    "command anthem modifier must be non-zero",
                ));
            }
            Ok(CommandEmblemSpec::FixedQueryAnthem {
                target_controller,
                target_predicate,
                exclude_source,
                power,
                toughness,
            })
        }
        HANDLER_COMMAND_CHAR_GRANT_V1 => {
            require_capabilities(ability, &[CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT])?;
            let map = require_handler(
                handler,
                HANDLER_COMMAND_CHAR_GRANT_V1,
                1,
                SHELL_KEYS_CONDITION_MODIFIER,
            )?;
            let (target_controller, target_predicate, exclude_source) = parse_condition_block(
                &map["condition"],
                schema_version,
                "command characteristic grant condition",
            )?;
            let mod_map = has_exact_keys(
                &map["modifier"],
                MODIFIER_CHAR_KEYS,
                "command characteristic grant modifier",
            )?;
            let power = exact_i32(&mod_map["power"], "modifier.power")?;
            let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
            let add_keywords = lower_modifier_keywords(&mod_map["add_abilities"], schema_version)?;
            if power == 0 && toughness == 0 && add_keywords.is_empty() {
                return Err(LoweringError::native(
                    "command characteristic grant modifier must affect p/t or grant keywords",
                ));
            }
            Ok(CommandEmblemSpec::FixedQueryCharGrant {
                target_controller,
                target_predicate,
                exclude_source,
                power,
                toughness,
                add_keywords,
            })
        }
        HANDLER_COMMAND_KEYWORD_GRANT_V1 => {
            require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
            let map = require_handler(
                handler,
                HANDLER_COMMAND_KEYWORD_GRANT_V1,
                1,
                SHELL_KEYS_CONDITION_MODIFIER,
            )?;
            let (target_controller, target_predicate, exclude_source) = parse_condition_block(
                &map["condition"],
                schema_version,
                "command keyword grant condition",
            )?;
            let mod_map = has_exact_keys(
                &map["modifier"],
                MODIFIER_KEYWORDS_KEYS,
                "command keyword grant modifier",
            )?;
            let add_keywords = lower_modifier_keywords(&mod_map["add_abilities"], schema_version)?;
            if add_keywords.is_empty() {
                return Err(LoweringError::native(
                    "command keyword grant modifier must list at least one keyword",
                ));
            }
            Ok(CommandEmblemSpec::FixedQueryKeywordGrant {
                target_controller,
                target_predicate,
                exclude_source,
                add_keywords,
            })
        }
        HANDLER_COMMAND_ABILITY_GRANT_V1 => {
            require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
            let map = require_handler(
                handler,
                HANDLER_COMMAND_ABILITY_GRANT_V1,
                1,
                SHELL_KEYS_CONDITION_MODIFIER,
            )?;
            let (target_controller, target_predicate, exclude_source) = parse_condition_block(
                &map["condition"],
                schema_version,
                "command ability grant condition",
            )?;
            let granted_abilities = parse_granted_activated_mana_fragments(
                &map["modifier"],
                "command ability grant modifier",
            )?;
            Ok(CommandEmblemSpec::FixedQueryActivatedGrant {
                target_controller,
                target_predicate,
                exclude_source,
                granted_abilities,
            })
        }
        HANDLER_COMMAND_SPELL_STORM => {
            require_capabilities(ability, &[CAP_EMBLEM_STORM])?;
            let _ = require_handler(handler, HANDLER_COMMAND_SPELL_STORM, 1, SHELL_KEYS_MINIMAL)?;
            Ok(CommandEmblemSpec::ControlledSpellStorm {
                ability_id: ability.ability_id.clone(),
            })
        }
        _ => Err(LoweringError::native(format!(
            "unsupported command-zone emblem handler {handler_id:?}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn shell(
        ability_id: &str,
        active_zone: &str,
        capabilities: &[&str],
        handler: Value,
    ) -> AbilityIR {
        AbilityIR {
            ability_id: ability_id.to_string(),
            event: EVENT_EVALUATE.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn graveyard_public_state_brawn_parses_and_gates_v6() {
        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_GRAVEYARD_PUBLIC_STATE,
            "modifier": {"add_abilities": ["Trample"], "power": 0, "toughness": 0},
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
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
                        "subtypes_all": ["forest"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "fixed_query",
                "predicate": {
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
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "target_controller": "source_controller",
                "types_all": []
            }
        });
        let ab = shell(
            "static:front:n2",
            "graveyard",
            &[CAP_GRAVEYARD_STATIC_GRANT, CAP_FIXED_PUBLIC_STATE],
            handler,
        );
        assert!(lower_continuous_source_scope(5, &ab).unwrap().is_none());
        let parsed = lower_continuous_source_scope(6, &ab).unwrap().unwrap();
        match parsed {
            ContinuousSourceSpec::GraveyardPublicState(spec) => {
                assert_eq!(spec.add_keywords, vec![Keyword::Trample]);
                assert_eq!(spec.target_controller, ControllerRelation::ContextController);
                assert_eq!(spec.power, 0);
                assert_eq!(spec.toughness, 0);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
    }

    #[test]
    fn command_emblem_elspeth_suns_champion_and_variants_parse() {
        let elspeth = shell(
            "static:granted:front:n3:emblem:1",
            "command",
            &[CAP_EMBLEM_COMPILED, CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT],
            json!({
                "condition": {
                    "exclude_source": false,
                    "predicate": {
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
                        "token": null,
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "target_controller": "source_controller"
                },
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_COMMAND_CHAR_GRANT_V1,
                "modifier": {"add_abilities": ["Flying"], "power": 2, "toughness": 2},
                "schema_version": 1
            }),
        );
        match lower_continuous_source_scope(6, &elspeth).unwrap().unwrap() {
            ContinuousSourceSpec::CommandEmblem(CommandEmblemSpec::FixedQueryCharGrant {
                power,
                toughness,
                add_keywords,
                ..
            }) => {
                assert_eq!((power, toughness), (2, 2));
                assert_eq!(add_keywords, vec![Keyword::Flying]);
            }
            other => panic!("unexpected variant: {other:?}"),
        }

        let ral = shell(
            "static:granted:front:n4:emblem:1",
            "command",
            &[CAP_EMBLEM_COMPILED, CAP_EMBLEM_STORM],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_COMMAND_SPELL_STORM,
                "schema_version": 1
            }),
        );
        assert!(matches!(
            lower_continuous_source_scope(6, &ral).unwrap().unwrap(),
            ContinuousSourceSpec::CommandEmblem(CommandEmblemSpec::ControlledSpellStorm { .. })
        ));
    }

    #[test]
    fn max_speed_component_scope_parses_and_rejects_bad_minimum() {
        let ok_ab = shell(
            "static:front:n4:max-speed-scope",
            "all",
            &[CAP_VARIANT_SPEED],
            json!({
                "event": "characteristics.evaluate",
                "fragment": {
                    "kind": "static_component_scope",
                    "value": {
                        "applicability": {
                            "designation": "controller_speed",
                            "kind": "controller_speed_equals",
                            "minimum": 4
                        },
                        "child_semantic_keys": ["k:static:front:n4"],
                        "keywords": [],
                        "parent_semantic_key": "k:static:front:n4:max-speed-scope",
                        "schema_version": 1
                    }
                },
                "handler_id": HANDLER_COMPONENT_SCOPE,
                "schema_version": 1
            }),
        );
        assert!(matches!(
            lower_continuous_source_scope(6, &ok_ab).unwrap().unwrap(),
            ContinuousSourceSpec::MaxSpeedComponentScope(MaxSpeedComponentScopeSpec {
                minimum_speed: 4,
                ..
            })
        ));

        let mut bad_ab = ok_ab;
        bad_ab.handlers[0]["fragment"]["value"]["applicability"]["minimum"] = json!(3);
        assert!(lower_continuous_source_scope(6, &bad_ab).is_err());
    }

    #[test]
    fn cipher_exile_and_conditional_flash_and_riftstone_parse() {
        let cipher = shell(
            "static:front:n2",
            "exile",
            &[CAP_CIPHER, CAP_FIXED_QUERY_GRANT],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_CIPHER_ENCODING,
                "schema_version": 1
            }),
        );
        assert!(matches!(
            lower_continuous_source_scope(6, &cipher).unwrap().unwrap(),
            ContinuousSourceSpec::CipherEncoding(_)
        ));

        let flash = shell(
            "static:front:n1:flash-stack",
            "stack",
            &[CAP_FIXED_PUBLIC_STATE, CAP_CONDITIONAL_SELF_FLASH],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_CONDITIONAL_FLASH,
                "schema_version": 1,
                "source_condition": {
                    "amount": 1,
                    "counter_name": null,
                    "fact": "controller_life_gained_this_turn",
                    "fact_parameter": null,
                    "kind": "public_fact_at_least",
                    "predicate": null,
                    "quantity": null,
                    "schema_version": 4
                }
            }),
        );
        assert!(matches!(
            lower_continuous_source_scope(6, &flash).unwrap().unwrap(),
            ContinuousSourceSpec::ConditionalSelfFlash(_)
        ));

        let riftstone = shell(
            "static:front:n2",
            "graveyard",
            &[CAP_GRAVEYARD_STATIC_GRANT, CAP_GRAVEYARD_TYPED_GRANT],
            json!({
                "condition": {
                    "exclude_source": false,
                    "predicate": {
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
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "target_controller": "source_controller"
                },
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_GRAVEYARD_QUERY_GRANT,
                "modifier": {
                    "add_ability_fragments": [{
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n2",
                            "cost_text": "{T}",
                            "effect_text": "Add {G} or {W}.",
                            "fixed_mana_outputs": [{"G": 1}, {"W": 1}],
                            "mana": {},
                            "mana_ability": true,
                            "schema_version": 1,
                            "semantic_key": "riftstone:ability:granted:front:n2",
                            "sorcery_speed": false,
                            "tap_source": true
                        }
                    }]
                },
                "schema_version": 1
            }),
        );
        match lower_continuous_source_scope(6, &riftstone).unwrap().unwrap() {
            ContinuousSourceSpec::GraveyardQueryActivated(spec) => {
                assert_eq!(spec.granted_abilities.len(), 1);
                assert_eq!(spec.granted_abilities[0].fixed_mana_outputs.len(), 2);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
    }

    #[test]
    fn strict_rejects_extra_keys_and_semantic_operands() {
        let mut cipher = shell(
            "static:front:n2",
            "exile",
            &[CAP_CIPHER, CAP_FIXED_QUERY_GRANT],
            json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_CIPHER_ENCODING,
                "schema_version": 1,
                "extra": true
            }),
        );
        assert!(lower_continuous_source_scope(6, &cipher).is_err());

        cipher.handlers[0] = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_CIPHER_ENCODING,
            "schema_version": 1
        });
        cipher.trigger_limit = Some(json!({"per_turn": 1}));
        assert!(lower_continuous_source_scope(6, &cipher).is_err());
    }
}
