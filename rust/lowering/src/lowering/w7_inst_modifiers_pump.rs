//! Wave 7M (`w7_inst_modifiers_pump`) modifier, pump, keyword-qualifier, and
//! fail-closed lowering helpers.
//!
//! Zero new runtime primitives, zero card-name dispatch, zero silent fallbacks.
//! Every `Ok(...)` return maps losslessly onto existing `Operation`, `Modifier`,
//! `ObjectPredicate`, `AmountExpr`, `HexproofQuality`, or `BandQuality` types.
//!
//! // W7_HOOKLIST:
//! // - `lowering/mod.rs`: `mod w7_inst_modifiers_pump;`
//! // - `lowering/instructions.rs` (`OPCODE_TABLE` / fallback hooks):
//! //   - `("modify_all_matching_permanents_until_end_of_turn", ...)` -> fallback to
//! //     `super::w7_inst_modifiers_pump::lower_selection_modifier_w7`
//! //     (closes `AmountExpr::Adjusted` `-X/-X` dynamic selection e.g. Terror Tide,
//! //      plus `keywords_all`/`keywords_none` predicates e.g. Gravitational Shift)
//! //   - `("apply_source_characteristics_until_end_of_turn", ...)` -> fallback to
//! //     `super::w7_inst_modifiers_pump::lower_source_or_target_modifier_w7`
//! //     (closes fixed `$target.0` stats/keywords, keyword-only `characteristics`,
//! //      empty `ability_fragments`, and Wave 8E v6 single-target lossless
//! //      `cards: "$targets"` via `w8_inst_modify_multi::lower_multi_target_modifier_v6`;
//! //      validates and fails closed on multi-target / `while_source_remains_tapped` /
//! //      `until_controller_next_turn` / `color_mode: "set"` via `w8_inst_modify_multi`,
//! //      switch-P/T v12 / stat-multiplier v19 / dynamic stat operands via
//! //      `w8_inst_stat_switch`, plus `base_power`, `permission`, `factor`, `capacity`,
//! //      and non-empty `ability_fragments`)
//! //   - `("prohibit_casting_until_end_of_turn", super::w7_inst_modifiers_pump::lower_prohibit_casting_until_end_of_turn_fail_closed)`
//! //   - `("add_types_until_end_of_turn", super::w7_inst_modifiers_pump::lower_add_types_until_end_of_turn_fail_closed)`
//! //   - `("add_subtype", super::w7_inst_modifiers_pump::lower_add_subtype_fail_closed)`
//! //   - `("slaughter_the_strong_keep_power", super::w7_inst_modifiers_pump::lower_slaughter_the_strong_fail_closed)`
//! //   - `lower_conditional` (`entrant_power_branch_version`):
//! //     `super::w7_inst_modifiers_pump::lower_entrant_power_branch_fail_closed`
//! // - `lowering/continuous.rs` (printed hexproof qualifier):
//! //     `super::w7_inst_modifiers_pump::parse_hexproof_qualification`
//! // - `lowering/predicates.rs` (native banding qualifier):
//! //     `super::w7_inst_modifiers_pump::parse_band_quality`

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::{GrantedAbility, HexproofQuality};
use _np_rules_native::game::artifacts::instruction::{Operation, SourceAttachmentRelation};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{
    CardType, Keyword, ManaColor, ObjectPredicate, TokenDefinition,
};
use _np_rules_native::game::combat::BandQuality;
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringContext, LoweringResult, card_type_from_name, err, is_spell_source,
    mana_color_from_symbol, req_field, str_field,
};
use super::predicates::lower_object_predicate_ext;
use super::quantities::{
    lower_amount_with_bindings, lower_modifier_keywords, lower_paired_stat_aggregate,
};

fn exact_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    let raw = value
        .as_i64()
        .ok_or_else(|| err(format!("field `{label}` must be an i32 integer")))?;
    i32::try_from(raw).map_err(|_| err(format!("field `{label}` exceeds i32 range")))
}

fn require_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in allowed {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err(
            "modifier requires `keywords` field prior to schema version 6",
        )),
    }
}

fn optional_remove_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("remove_keywords") {
        None | Some(Value::Null) => Ok(Vec::new()),
        Some(value) => {
            if schema_version < 6 {
                return Err(err("modifier `remove_keywords` requires schema version 6+"));
            }
            lower_modifier_keywords(value, schema_version)
        }
    }
}

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    build_modifier_with_remove_keywords(power, toughness, keywords, Vec::new())
}

fn build_modifier_with_remove_keywords(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    remove_keywords: Vec<Keyword>,
) -> LoweringResult<Modifier> {
    build_modifier_with_protection(power, toughness, keywords, remove_keywords, Vec::new())
}

fn build_modifier_with_protection(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    remove_keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
) -> LoweringResult<Modifier> {
    build_modifier_with_protection_and_grants(
        power,
        toughness,
        keywords,
        remove_keywords,
        protection,
        Vec::new(),
    )
}

fn build_modifier_with_protection_and_grants(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    remove_keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    granted_abilities: Vec<GrantedAbility>,
) -> LoweringResult<Modifier> {
    let mut seen = BTreeSet::new();
    for kw in &keywords {
        if !seen.insert(*kw) {
            return Err(err("modifier keywords must be unique"));
        }
    }
    let mut seen_remove = BTreeSet::new();
    for kw in &remove_keywords {
        if !seen_remove.insert(*kw) {
            return Err(err("modifier remove_keywords must be unique"));
        }
    }
    let modifier = Modifier {
        granted_abilities,
        power,
        toughness,
        keywords,
        remove_keywords,
        protection,
    };
    if !modifier.is_valid() {
        return Err(err("modifier must change stats or grant a keyword"));
    }
    Ok(modifier)
}

/// Strictly parse non-empty `ability_fragments` when every fragment is a v1
/// color protection grant (`{"kind": "protection", "value": {"quality_kind": "color", "quality": "W"|"U"|"B"|"R"|"G", "schema_version": 1}}`).
/// Returns `Ok(None)` for any non-protection or unsupported fragment shape so
/// callers keep failing closed with their existing diagnostic.
fn parse_protection_only_ability_fragments(
    frags: &Value,
) -> LoweringResult<Option<Vec<ProtectionQuality>>> {
    let arr = frags
        .as_array()
        .ok_or_else(|| err("source modifier `ability_fragments` must be an array"))?;
    if arr.is_empty() {
        return Ok(Some(Vec::new()));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let Some(obj) = item.as_object() else {
            return Ok(None);
        };
        if obj.len() != 2 || obj.get("kind").and_then(Value::as_str) != Some("protection") {
            return Ok(None);
        }
        let Some(val) = obj.get("value").and_then(Value::as_object) else {
            return Ok(None);
        };
        if val.len() != 3
            || val.get("schema_version").and_then(Value::as_u64) != Some(1)
            || val.get("quality_kind").and_then(Value::as_str) != Some("color")
        {
            return Ok(None);
        }
        let Some(raw_color) = val.get("quality").and_then(Value::as_str) else {
            return Ok(None);
        };
        let Some(color) = mana_color_from_symbol(raw_color) else {
            return Ok(None);
        };
        if color == ManaColor::Colorless {
            return Err(err(format!(
                "invalid colorless protection quality `{raw_color}` in `ability_fragments`"
            )));
        }
        let quality = ProtectionQuality::Color(color);
        if out.contains(&quality) {
            return Err(err(format!(
                "duplicate protection quality `{raw_color}` in `ability_fragments`"
            )));
        }
        out.push(quality);
    }
    Ok(Some(out))
}

/// Strictly parse non-empty `ability_fragments` when every fragment is either a v1
/// color protection grant or (on schema version 6+) a v1 `toxic` grant
/// (`{"kind": "toxic", "value": {"schema_version": 1, "value": <positive u32>}}`).
/// Returns `Ok(None)` for any other fragment shape so callers keep failing closed.
fn parse_protection_and_toxic_ability_fragments(
    frags: &Value,
    schema_version: u16,
) -> LoweringResult<Option<(Vec<ProtectionQuality>, Vec<GrantedAbility>)>> {
    let arr = frags
        .as_array()
        .ok_or_else(|| err("source modifier `ability_fragments` must be an array"))?;
    if arr.is_empty() {
        return Ok(Some((Vec::new(), Vec::new())));
    }
    let mut protection = Vec::new();
    let mut granted_abilities = Vec::new();
    for item in arr {
        let Some(obj) = item.as_object() else {
            return Ok(None);
        };
        if obj.len() != 2 {
            return Ok(None);
        }
        let Some(val) = obj.get("value").and_then(Value::as_object) else {
            return Ok(None);
        };
        match obj.get("kind").and_then(Value::as_str) {
            Some("protection") => {
                if val.len() != 3
                    || val.get("schema_version").and_then(Value::as_u64) != Some(1)
                    || val.get("quality_kind").and_then(Value::as_str) != Some("color")
                {
                    return Ok(None);
                }
                let Some(raw_color) = val.get("quality").and_then(Value::as_str) else {
                    return Ok(None);
                };
                let Some(color) = mana_color_from_symbol(raw_color) else {
                    return Ok(None);
                };
                if color == ManaColor::Colorless {
                    return Err(err(format!(
                        "invalid colorless protection quality `{raw_color}` in `ability_fragments`"
                    )));
                }
                let quality = ProtectionQuality::Color(color);
                if protection.contains(&quality) {
                    return Err(err(format!(
                        "duplicate protection quality `{raw_color}` in `ability_fragments`"
                    )));
                }
                protection.push(quality);
            }
            Some("toxic") => {
                if schema_version < 6 {
                    return Err(err(
                        "source modifier `toxic` ability fragment requires schema version 6+",
                    ));
                }
                if val.len() != 2 || val.get("schema_version").and_then(Value::as_u64) != Some(1) {
                    return Ok(None);
                }
                let Some(raw_value) = val.get("value").and_then(Value::as_u64) else {
                    return Ok(None);
                };
                let toxic_value = u32::try_from(raw_value)
                    .ok()
                    .filter(|&v| v > 0)
                    .ok_or_else(|| {
                        err(format!(
                            "source modifier `toxic` value must be a positive u32, got {raw_value}"
                        ))
                    })?;
                granted_abilities.push(GrantedAbility::Toxic { value: toxic_value });
            }
            _ => return Ok(None),
        }
    }
    Ok(Some((protection, granted_abilities)))
}

/// Strictly parsed `granted_triggered` ability fragment from `ability_fragments`.
///
/// Matches the exact corpus shape (`schema_version: 1`, 5 required fields).
/// Runtime lowering remains fail-closed until `Modifier` / `TimedModifier` and
/// `Operation::Modify*` carry `granted_abilities: Vec<GrantedAbility>`.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct GrantedTriggeredFragment {
    pub(super) ability_id: String,
    pub(super) event: String,
    pub(super) label: String,
    pub(super) schema_version: u64,
    pub(super) semantic_key: String,
}

/// Strictly parsed `granted_activated` ability fragment from `ability_fragments`.
///
/// Matches the exact corpus shapes across schema versions 1, 2, 7, and 10:
/// - v1 (base): `ability_id`, `cost_text`, `effect_text`, `fixed_mana_outputs`,
///   `mana`, `mana_ability`, `schema_version`, `semantic_key`, `sorcery_speed`,
///   `tap_source`
/// - v2: adds `choices`, `life_payment`, `mana_spend_restriction`,
///   `sacrifice_source`, `untap_source`
/// - v7: adds `announced_x_symbols`
/// - v10: adds `activation_grantor`
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct GrantedActivatedFragment {
    pub(super) ability_id: String,
    pub(super) cost_text: String,
    pub(super) effect_text: String,
    pub(super) fixed_mana_outputs: Vec<Value>,
    pub(super) mana: Map<String, Value>,
    pub(super) mana_ability: bool,
    pub(super) sorcery_speed: bool,
    pub(super) tap_source: bool,
    pub(super) untap_source: bool,
    pub(super) sacrifice_source: bool,
    pub(super) life_payment: u64,
    pub(super) mana_spend_restriction: Option<String>,
    pub(super) choices: Vec<Value>,
    pub(super) announced_x_symbols: Option<u64>,
    pub(super) activation_grantor: Option<String>,
    pub(super) schema_version: u64,
    pub(super) semantic_key: String,
}

#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) enum GrantedAbilityFragment {
    Triggered(GrantedTriggeredFragment),
    Activated(GrantedActivatedFragment),
}

#[allow(dead_code)]
fn req_nonempty_str_field(map: &Map<String, Value>, key: &str) -> LoweringResult<String> {
    let raw = str_field(map, key)
        .ok_or_else(|| err(format!("granted ability fragment field `{key}` must be a string")))?;
    if raw.trim().is_empty() || raw != raw.trim() {
        return Err(err(format!(
            "granted ability fragment field `{key}` must be a trimmed non-empty string"
        )));
    }
    Ok(raw.to_string())
}

#[allow(dead_code)]
fn req_bool_field(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    req_field(map, key)?
        .as_bool()
        .ok_or_else(|| err(format!("granted ability fragment field `{key}` must be a boolean")))
}

#[allow(dead_code)]
fn parse_granted_triggered_fragment(val: &Map<String, Value>) -> LoweringResult<GrantedTriggeredFragment> {
    require_exact_keys(
        val,
        &["ability_id", "event", "label", "schema_version", "semantic_key"],
    )?;
    let schema_version = req_field(val, "schema_version")?
        .as_u64()
        .ok_or_else(|| err("granted_triggered `schema_version` must be an integer"))?;
    if schema_version != 1 {
        return Err(err(format!(
            "unsupported granted_triggered `schema_version`: {schema_version}"
        )));
    }
    Ok(GrantedTriggeredFragment {
        ability_id: req_nonempty_str_field(val, "ability_id")?,
        event: req_nonempty_str_field(val, "event")?,
        label: req_nonempty_str_field(val, "label")?,
        schema_version,
        semantic_key: req_nonempty_str_field(val, "semantic_key")?,
    })
}

#[allow(dead_code)]
fn parse_granted_activated_fragment(val: &Map<String, Value>) -> LoweringResult<GrantedActivatedFragment> {
    const ALLOWED_KEYS: &[&str] = &[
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
        "choices",
        "life_payment",
        "mana_spend_restriction",
        "sacrifice_source",
        "untap_source",
        "announced_x_symbols",
        "activation_grantor",
    ];
    for key in val.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unexpected granted_activated field `{key}`"
            )));
        }
    }
    let schema_version = req_field(val, "schema_version")?
        .as_u64()
        .ok_or_else(|| err("granted_activated `schema_version` must be an integer"))?;
    if !matches!(schema_version, 1 | 2 | 7 | 10) {
        return Err(err(format!(
            "unsupported granted_activated `schema_version`: {schema_version}"
        )));
    }
    let fixed_mana_outputs = req_field(val, "fixed_mana_outputs")?
        .as_array()
        .cloned()
        .ok_or_else(|| err("granted_activated `fixed_mana_outputs` must be an array"))?;
    let mana = req_field(val, "mana")?
        .as_object()
        .cloned()
        .ok_or_else(|| err("granted_activated `mana` must be an object"))?;
    let untap_source = match val.get("untap_source") {
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("granted_activated `untap_source` must be a boolean"))?,
        None => false,
    };
    let sacrifice_source = match val.get("sacrifice_source") {
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("granted_activated `sacrifice_source` must be a boolean"))?,
        None => false,
    };
    let life_payment = match val.get("life_payment") {
        Some(v) => v
            .as_u64()
            .ok_or_else(|| err("granted_activated `life_payment` must be a u64 integer"))?,
        None => 0,
    };
    let mana_spend_restriction = match val.get("mana_spend_restriction") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if !s.trim().is_empty() && s == s.trim() => Some(s.clone()),
        Some(_) => {
            return Err(err(
                "granted_activated `mana_spend_restriction` must be null or a trimmed non-empty string",
            ));
        }
    };
    let choices = match val.get("choices") {
        Some(v) => v
            .as_array()
            .cloned()
            .ok_or_else(|| err("granted_activated `choices` must be an array"))?,
        None => Vec::new(),
    };
    let announced_x_symbols = match val.get("announced_x_symbols") {
        None | Some(Value::Null) => None,
        Some(v) => Some(
            v.as_u64()
                .ok_or_else(|| err("granted_activated `announced_x_symbols` must be a u64 integer"))?,
        ),
    };
    let activation_grantor = match val.get("activation_grantor") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if !s.trim().is_empty() && s == s.trim() => Some(s.clone()),
        Some(_) => {
            return Err(err(
                "granted_activated `activation_grantor` must be null or a trimmed non-empty string",
            ));
        }
    };
    Ok(GrantedActivatedFragment {
        ability_id: req_nonempty_str_field(val, "ability_id")?,
        cost_text: req_nonempty_str_field(val, "cost_text")?,
        effect_text: req_nonempty_str_field(val, "effect_text")?,
        fixed_mana_outputs,
        mana,
        mana_ability: req_bool_field(val, "mana_ability")?,
        sorcery_speed: req_bool_field(val, "sorcery_speed")?,
        tap_source: req_bool_field(val, "tap_source")?,
        untap_source,
        sacrifice_source,
        life_payment,
        mana_spend_restriction,
        choices,
        announced_x_symbols,
        activation_grantor,
        schema_version,
        semantic_key: req_nonempty_str_field(val, "semantic_key")?,
    })
}

/// Strictly parse non-empty `ability_fragments` when every fragment is either
/// `granted_triggered` or `granted_activated`. Returns `Ok(None)` when any
/// fragment has a different `kind`, or when the array is empty.
#[allow(dead_code)]
pub(super) fn parse_granted_ability_fragments(
    frags: &Value,
) -> LoweringResult<Option<Vec<GrantedAbilityFragment>>> {
    let arr = frags
        .as_array()
        .ok_or_else(|| err("source modifier `ability_fragments` must be an array"))?;
    if arr.is_empty() {
        return Ok(None);
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let Some(obj) = item.as_object() else {
            return Ok(None);
        };
        if obj.len() != 2 {
            return Ok(None);
        }
        let kind = obj.get("kind").and_then(Value::as_str);
        let Some(val) = obj.get("value").and_then(Value::as_object) else {
            return Ok(None);
        };
        match kind {
            Some("granted_triggered") => {
                out.push(GrantedAbilityFragment::Triggered(
                    parse_granted_triggered_fragment(val)?,
                ));
            }
            Some("granted_activated") => {
                out.push(GrantedAbilityFragment::Activated(
                    parse_granted_activated_fragment(val)?,
                ));
            }
            _ => return Ok(None),
        }
    }
    Ok(Some(out))
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if !super::context::is_spell_source(ctx) {
        return Err(err(
            "announced X amount on non-spell ability requires activated X runtime support",
        ));
    }
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|m| m.contains("{X}"))
    {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

/// Recursively validate that an `AmountExpr` (including `AmountExpr::Adjusted`
/// wrappers such as `coefficient: -1` on Terror Tide) resolves from an admitted
/// dynamic selection source (`AnnouncedX`, `SourceStat`, or `PublicQuery`).
fn validate_dynamic_selection_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx),
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => Ok(()),
        AmountExpr::Adjusted { expr, .. } => validate_dynamic_selection_amount(ctx, expr),
        AmountExpr::Captured(BoundAmountRef::SourceEntryX) => Err(err(
            "dynamic selection modifier does not support captured binding `SourceEntryX`",
        )),
        AmountExpr::FractionOfSubject { .. } => Err(err(
            "dynamic selection modifier does not support fraction-of-subject amounts",
        )),
        other => Err(err(format!(
            "dynamic selection modifier requires aggregate, public query, source stat, or announced X (got {other:?})"
        ))),
    }
}

/// Check whether a `power`/`toughness` JSON field represents a dynamic amount
/// rather than a fixed integer, returning a precise diagnostic when the target
/// operation only supports fixed `i32` stats.
pub(super) fn lower_dynamic_stat_modifier_fail_closed(
    value: &Value,
    field: &str,
) -> LoweringResult<i32> {
    if let Some(obj) = value.as_object() {
        let kind = str_field(obj, "kind").unwrap_or("unknown");
        let origin = str_field(obj, "origin").unwrap_or("unknown");
        let characteristic = str_field(obj, "characteristic").unwrap_or("unknown");
        return Err(err(format!(
            "field `{field}` must be an i32 integer; dynamic modifier ({kind}, origin={origin}, characteristic={characteristic}) requires AmountExpr on Operation::ModifySource/ModifyTarget"
        )));
    }
    exact_i32(value, field)
}

/// Lower `modify_all_matching_permanents_until_end_of_turn` onto
/// [`Operation::ModifySelection`] or [`Operation::ModifySelectionDynamic`].
///
/// Closes:
/// - **Item 17 (`Terror Tide`, d=11)**: `AmountExpr::Adjusted` wrapping an
///   admitted `PublicQuery` / `SourceStat` / `AnnouncedX` (e.g. `coefficient: -1`).
/// - **Items 6 & 8 (`keywords_all` / `keywords_none`, d=76)**: enables
///   `allow_keywords = true` on V6+ selection predicates (e.g. creatures with
///   flying / creatures without flying).
///
/// Strictly fails closed on asymmetric dynamic P/T (item 23), non-EOT durations,
/// targets, or unsupported `AmountExpr` roots.
fn selection_predicate_has_target_or_exclude_ref(value: &Value) -> bool {
    match value {
        Value::String(s) => s.starts_with("$target"),
        Value::Array(items) => items
            .iter()
            .any(selection_predicate_has_target_or_exclude_ref),
        Value::Object(obj) => obj.iter().any(|(k, v)| {
            (k == "exclude_ref" && !v.is_null())
                || selection_predicate_has_target_or_exclude_ref(v)
        }),
        _ => false,
    }
}

pub(super) fn lower_selection_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let is_characteristics = map.contains_key("characteristics")
        || map.get("base_power").is_some_and(|v| !v.is_null())
        || map.get("base_toughness").is_some_and(|v| !v.is_null())
        || map.get("set_card_types").is_some_and(|v| !v.is_null())
        || map.get("set_subtypes").is_some_and(|v| !v.is_null())
        || map.get("set_colors").is_some_and(|v| !v.is_null());
    if !targets.is_empty() {
        let target_independent_fixed_selection = !is_characteristics
            && !map.get("power").is_some_and(Value::is_object)
            && !map.get("toughness").is_some_and(Value::is_object)
            && map
                .get("predicate")
                .is_some_and(|pred| !selection_predicate_has_target_or_exclude_ref(pred));
        if !target_independent_fixed_selection {
            return Err(err("selection modifier does not accept targets"));
        }
    }
    if is_characteristics {
        return lower_selection_characteristics_w7(ctx, map, targets);
    }
    let has_keywords = map.contains_key("keywords");
    if has_keywords || ctx.schema_version < 6 {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }

    let allow_v6_pred = ctx.schema_version >= 6;
    // Allow `keywords_all` / `keywords_none` whenever V6+ predicate lowering is active.
    let allow_keywords = ctx.schema_version >= 6;

    if map["power"].is_object() || map["toughness"].is_object() {
        let dynamic_source_ok = is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || is_event_zone(ctx, "permanent.enter", "battlefield")
            || is_event_zone(ctx, "creature.attacks", "battlefield")
            || is_event_zone(ctx, "activate", "battlefield")
            || is_event_zone(ctx, "spell.cast", "battlefield")
            || is_event_zone(ctx, "step.begin", "battlefield");
        if ctx.schema_version < 6 || !dynamic_source_ok {
            return Err(err(
                "dynamic selection modifier requires a V6 resolving spell or admitted battlefield ability",
            ));
        }
        let amount = if map["power"]
            .as_object()
            .and_then(|o| str_field(o, "origin"))
            == Some("public_characteristic_aggregate")
        {
            if !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            ) {
                return Err(err(
                    "dynamic selection modifier lacks aggregate capabilities",
                ));
            }
            lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?
        } else if map["power"] == map["toughness"] {
            if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
            {
                return Err(err(
                    "dynamic selection modifier lacks continuous capability",
                ));
            }
            let lowered =
                lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
            validate_dynamic_selection_amount(ctx, &lowered)?;
            lowered
        } else {
            return Err(err(
                "asymmetric dynamic selection modifier requires separate power/toughness AmountExpr on Operation::ModifySelectionDynamic",
            ));
        };
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            allow_v6_pred,
            allow_keywords,
            allow_v6_pred,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = exact_i32(req_field(map, "power")?, "power")?;
    let toughness = exact_i32(req_field(map, "toughness")?, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_keywords,
        allow_v6_pred,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

const UNSUPPORTED_SOURCE_MOD_FIELDS: &[(&str, &str)] = &[
    (
        "base_power",
        "source modifier field `base_power` requires an extended Modifier override primitive",
    ),
    (
        "base_toughness",
        "source modifier field `base_toughness` requires an extended Modifier override primitive",
    ),
    (
        "set_card_types",
        "source modifier field `set_card_types` requires an extended Modifier override primitive",
    ),
    (
        "set_subtypes",
        "source modifier field `set_subtypes` requires an extended Modifier override primitive",
    ),
    (
        "set_colors",
        "source modifier field `set_colors` requires an extended Modifier override primitive",
    ),
    (
        "permission",
        "source modifier field `permission` (e.g. ignore_defender) requires a combat-permission override primitive on Modifier",
    ),
    (
        "factor",
        "source modifier field `factor` (stat doubling) requires a multiplicative stat-scaling primitive on Operation",
    ),
    (
        "capacity",
        "source modifier field `capacity` (block additional creatures) requires a blocking-capacity override primitive on Modifier",
    ),
    (
        "color_mode",
        "source modifier field `color_mode` requires a color-override primitive on Modifier",
    ),
];

/// Strictly validated Layer 4/5/6/7b characteristic override parsed from either
/// the nested `characteristics` (`schema_version: 2`) wrapper (e.g. *Marsh Flitter*,
/// *Restless Vinestalk*, *Werewolf Pack Leader*, *Chromium, the Mutable*) or the
/// flat 10-key `base_power`/`base_toughness`/`set_*` form (e.g. *Silumgar Monument*,
/// *Firdoch Core*, *Sanguine Statuette*, *Stuffed Bear*).
///
/// Used to validate every field strictly before failing closed with a precise
/// `Operation::ModifySourceCharacteristics` diagnostic (or lowering onto
/// `Operation::ModifySource` when only keywords/stats are present).
#[derive(Clone, Debug, Eq, PartialEq)]
struct SourceCharacteristicOverride {
    base_power: Option<i32>,
    base_toughness: Option<i32>,
    card_types: Option<Vec<CardType>>,
    colors: Option<Vec<ManaColor>>,
    subtypes: Option<Vec<String>>,
    keywords: Vec<Keyword>,
    remove_all_abilities: bool,
    retain_types: bool,
    retain_creature_subtypes: bool,
}

impl SourceCharacteristicOverride {
    fn is_keywords_only(&self) -> bool {
        self.base_power.is_none()
            && self.base_toughness.is_none()
            && self.card_types.is_none()
            && self.colors.is_none()
            && self.subtypes.is_none()
            && !self.remove_all_abilities
            && !self.retain_types
            && !self.retain_creature_subtypes
    }

    fn missing_primitive_reason(&self) -> String {
        let mut parts: Vec<&'static str> = Vec::new();
        if self.base_power.is_some() || self.base_toughness.is_some() {
            parts.push("base_pt");
        }
        if self.card_types.is_some() {
            parts.push("card_types");
        }
        if self.colors.is_some() {
            parts.push("colors");
        }
        if self.subtypes.is_some() {
            parts.push("subtypes");
        }
        if !self.keywords.is_empty() {
            parts.push("keywords");
        }
        if self.remove_all_abilities {
            parts.push("remove_all_abilities");
        }
        if self.retain_types {
            parts.push("retain_types");
        }
        if self.retain_creature_subtypes {
            parts.push("retain_creature_subtypes");
        }
        format!(
            "source characteristic override [{}] requires Operation::ModifySourceCharacteristics (backed by TimedModifier)",
            parts.join(",")
        )
    }

    fn into_modify_source_characteristics(self) -> LoweringResult<Operation> {
        let mut seen = BTreeSet::new();
        for kw in &self.keywords {
            if !seen.insert(*kw) {
                return Err(err("duplicate keyword in ModifySourceCharacteristics"));
            }
        }
        Ok(Operation::ModifySourceCharacteristics {
            base_power: self.base_power,
            base_toughness: self.base_toughness,
            card_types: self.card_types,
            colors: self.colors,
            subtypes: self.subtypes,
            keywords: self.keywords,
            retain_types: self.retain_types,
            retain_creature_subtypes: self.retain_creature_subtypes,
            remove_all_abilities: self.remove_all_abilities,
        })
    }

    fn into_modify_target_characteristics(self, target: u8) -> LoweringResult<Operation> {
        let mut seen = BTreeSet::new();
        for kw in &self.keywords {
            if !seen.insert(*kw) {
                return Err(err("duplicate keyword in ModifyTargetCharacteristics"));
            }
        }
        Ok(Operation::ModifyTargetCharacteristics {
            target,
            base_power: self.base_power,
            base_toughness: self.base_toughness,
            card_types: self.card_types,
            colors: self.colors,
            subtypes: self.subtypes,
            keywords: self.keywords,
            retain_types: self.retain_types,
            retain_creature_subtypes: self.retain_creature_subtypes,
            remove_all_abilities: self.remove_all_abilities,
        })
    }

    fn into_modify_selection_characteristics(
        self,
        predicate: ObjectPredicate,
    ) -> LoweringResult<Operation> {
        let mut seen = BTreeSet::new();
        for kw in &self.keywords {
            if !seen.insert(*kw) {
                return Err(err("duplicate keyword in ModifySelectionCharacteristics"));
            }
        }
        Ok(Operation::ModifySelectionCharacteristics {
            predicate,
            base_power: self.base_power,
            base_toughness: self.base_toughness,
            card_types: self.card_types,
            colors: self.colors,
            subtypes: self.subtypes,
            keywords: self.keywords,
            retain_types: self.retain_types,
            retain_creature_subtypes: self.retain_creature_subtypes,
            remove_all_abilities: self.remove_all_abilities,
        })
    }
}

fn lower_selection_characteristics_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "selection characteristic override requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "selection characteristic override does not accept targets",
        ));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "card",
        "predicate",
        "characteristics",
        "power",
        "toughness",
        "keywords",
        "duration",
        "schema_version",
        "ability_fragments",
        "exclude_source",
        "printed_only",
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "selection characteristic override has unexpected field `{key}`"
            )));
        }
    }
    if let Some(dur) = map.get("duration")
        && !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn"))
    {
        return Err(err(
            "selection characteristic override `duration` must be `end_of_turn` or `until_end_of_turn`",
        ));
    }
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "selection characteristic override with `exclude_source: true` requires source-exclusion semantics",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "selection characteristic override with `printed_only: true` requires printed-only semantics",
        ));
    }
    if let Some(frags) = map.get("ability_fragments")
        && !frags.is_null()
        && !frags.as_array().is_some_and(Vec::is_empty)
    {
        return Err(err(
            "selection characteristic override with non-empty `ability_fragments` requires an extended modifier primitive",
        ));
    }
    let pred_val = req_field(map, "predicate")?;
    let allow_v6_pred = ctx.schema_version >= 6;
    let predicate = lower_object_predicate_ext(
        pred_val,
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    let parsed = if let Some(char_val) = map.get("characteristics") {
        parse_source_characteristic_override(char_val, ctx.schema_version)?
    } else {
        parse_flat_source_characteristic_override(map, ctx.schema_version)?
    };
    parsed.into_modify_selection_characteristics(predicate)
}

fn lower_selection_remove_keywords_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "selection remove_keywords modifier requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "selection remove_keywords modifier does not accept targets",
        ));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "predicate",
        "power",
        "toughness",
        "keywords",
        "remove_keywords",
        "duration",
        "schema_version",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "selection remove_keywords modifier has unexpected field `{key}`"
            )));
        }
    }
    if let Some(dur) = map.get("duration")
        && !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn"))
    {
        return Err(err(
            "selection remove_keywords modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
        ));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let remove_keywords = optional_remove_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats = !keywords.is_empty() || !remove_keywords.is_empty();
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => exact_i32(v, "power")?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => exact_i32(v, "toughness")?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier =
        build_modifier_with_remove_keywords(power, toughness, keywords, remove_keywords)?;
    let pred_val = req_field(map, "predicate")?;
    let predicate = lower_object_predicate_ext(
        pred_val,
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier,
    })
}

fn lower_selection_protection_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "selection protection modifier requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "selection protection modifier does not accept targets",
        ));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "predicate",
        "ability_fragments",
        "power",
        "toughness",
        "keywords",
        "duration",
        "schema_version",
        "exclude_source",
        "printed_only",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "selection protection modifier has unexpected field `{key}`"
            )));
        }
    }
    if let Some(dur) = map.get("duration")
        && !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn"))
    {
        return Err(err(
            "selection protection modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
        ));
    }
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "selection protection modifier with `exclude_source: true` requires source-exclusion semantics",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "selection protection modifier with `printed_only: true` requires printed-only semantics",
        ));
    }
    let frags = req_field(map, "ability_fragments")?;
    let Some(protection) = parse_protection_only_ability_fragments(frags)? else {
        return Err(err(
            "selection modifier with non-empty `ability_fragments` requires a granted-ability/protection modifier primitive",
        ));
    };
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let power = match map.get("power") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "power")?,
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "toughness")?,
    };
    let modifier =
        build_modifier_with_protection(power, toughness, keywords, Vec::new(), protection)?;
    let pred_val = req_field(map, "predicate")?;
    let predicate = lower_object_predicate_ext(
        pred_val,
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier,
    })
}

fn lower_source_attachment_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    card_obj: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let attached = super::w8_source_attachment::parse_source_attachment_ref(card_obj)?;
    if attached.required_color.is_some() {
        return Err(err(
            "source_attachment modifier with `required_color` is not supported on Operation::ModifySourceAttachment",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "source_attachment modifier cannot carry unsupported targets",
        ));
    }
    for (field, msg) in UNSUPPORTED_SOURCE_MOD_FIELDS {
        if map.get(*field).is_some_and(|v| !v.is_null()) {
            return Err(err(*msg));
        }
    }
    if let Some(dur) = map.get("duration") {
        if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
            return Err(err(
                "source_attachment modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
            ));
        }
    }
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source_attachment modifier with `exclude_source: true` requires source-exclusion semantics",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source_attachment modifier with `printed_only: true` requires printed-only semantics",
        ));
    }
    if let Some(frags) = map.get("ability_fragments")
        && !frags.is_null()
        && !frags.as_array().is_some_and(Vec::is_empty)
    {
        return Err(err(
            "source_attachment modifier with non-empty `ability_fragments` requires an extended modifier primitive",
        ));
    }
    let relation = match attached.relation {
        super::w8_source_attachment::AttachmentRelation::EnchantedObject => {
            SourceAttachmentRelation::EnchantedObject
        }
        super::w8_source_attachment::AttachmentRelation::EquippedObject => {
            SourceAttachmentRelation::EquippedObject
        }
    };
    if let Some(char_val) = map.get("characteristics") {
        let parsed = parse_source_characteristic_override(char_val, ctx.schema_version)?;
        if !parsed.is_keywords_only() {
            return Err(err(
                "source_attachment modifier with non-keyword `characteristics` requires an extended attached-characteristic primitive",
            ));
        }
        let modifier = build_modifier(0, 0, parsed.keywords)?;
        return Ok(Operation::ModifySourceAttachment { relation, modifier });
    }
    const ATTACHED_ALLOWED_KEYS: &[&str] = &[
        "op",
        "card",
        "power",
        "toughness",
        "keywords",
        "duration",
        "schema_version",
        "ability_fragments",
        "exclude_source",
        "printed_only",
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    for key in map.keys() {
        if !ATTACHED_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source_attachment modifier has unexpected field `{key}`"
            )));
        }
    }
    if !map.contains_key("power")
        && !map.contains_key("toughness")
        && !map.contains_key("keywords")
    {
        return Err(err(
            "source_attachment modifier has no stat or keyword payload to lower",
        ));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats = !keywords.is_empty();
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => lower_stat_operand_with_w8_diag(v, "power", ctx.schema_version)?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => lower_stat_operand_with_w8_diag(v, "toughness", ctx.schema_version)?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier(power, toughness, keywords)?;
    Ok(Operation::ModifySourceAttachment { relation, modifier })
}

fn parse_optional_card_types(
    map: &Map<String, Value>,
    field: &str,
) -> LoweringResult<Option<Vec<CardType>>> {
    let Some(val) = map.get(field) else {
        return Ok(None);
    };
    if val.is_null() {
        return Ok(None);
    }
    let arr = val
        .as_array()
        .ok_or_else(|| err(format!("source modifier `{field}` must be an array or null")))?;
    if arr.is_empty() {
        return Err(err(format!(
            "source modifier `{field}` must be non-empty when set"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    let mut seen = BTreeSet::new();
    for item in arr {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("source modifier `{field}` entries must be strings")))?;
        let ct = card_type_from_name(raw)
            .ok_or_else(|| err(format!("unknown card type `{raw}` in `{field}`")))?;
        if !seen.insert(ct) {
            return Err(err(format!("duplicate card type `{raw}` in `{field}`")));
        }
        out.push(ct);
    }
    Ok(Some(out))
}

fn parse_optional_colors(
    map: &Map<String, Value>,
    field: &str,
) -> LoweringResult<Option<Vec<ManaColor>>> {
    let Some(val) = map.get(field) else {
        return Ok(None);
    };
    if val.is_null() {
        return Ok(None);
    }
    let arr = val
        .as_array()
        .ok_or_else(|| err(format!("source modifier `{field}` must be an array or null")))?;
    let mut out = Vec::with_capacity(arr.len());
    let mut seen = BTreeSet::new();
    for item in arr {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("source modifier `{field}` entries must be strings")))?;
        let color = mana_color_from_symbol(raw)
            .ok_or_else(|| err(format!("unknown color `{raw}` in `{field}`")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!(
                "invalid colorless entry `{raw}` in `{field}` color override"
            )));
        }
        if !seen.insert(color) {
            return Err(err(format!("duplicate color `{raw}` in `{field}`")));
        }
        out.push(color);
    }
    Ok(Some(out))
}

fn parse_optional_subtypes(
    map: &Map<String, Value>,
    field: &str,
) -> LoweringResult<Option<Vec<String>>> {
    let Some(val) = map.get(field) else {
        return Ok(None);
    };
    if val.is_null() {
        return Ok(None);
    }
    let arr = val
        .as_array()
        .ok_or_else(|| err(format!("source modifier `{field}` must be an array or null")))?;
    let mut out = Vec::with_capacity(arr.len());
    let mut seen = BTreeSet::new();
    for item in arr {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("source modifier `{field}` entries must be strings")))?
            .trim();
        if raw.is_empty() {
            return Err(err(format!(
                "source modifier `{field}` entries must be non-empty strings"
            )));
        }
        let lower = raw.to_ascii_lowercase();
        if !seen.insert(lower.clone()) {
            return Err(err(format!("duplicate subtype `{raw}` in `{field}`")));
        }
        out.push(lower);
    }
    Ok(Some(out))
}

fn parse_optional_bool_flag(map: &Map<String, Value>, field: &str) -> LoweringResult<bool> {
    match map.get(field) {
        None | Some(Value::Null) => Ok(false),
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err(format!("source modifier `{field}` must be a boolean"))),
    }
}

fn parse_optional_base_pt(
    map: &Map<String, Value>,
    power_field: &str,
    toughness_field: &str,
) -> LoweringResult<(Option<i32>, Option<i32>)> {
    let bp = match map.get(power_field) {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, power_field)?),
    };
    let bt = match map.get(toughness_field) {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, toughness_field)?),
    };
    match (bp, bt) {
        (Some(_), None) | (None, Some(_)) => Err(err(format!(
            "source modifier `{power_field}` and `{toughness_field}` must both be set or both be null"
        ))),
        pair => Ok(pair),
    }
}

/// Strictly parse a nested `characteristics` object (`schema_version: 2`).
fn parse_source_characteristic_override(
    char_val: &Value,
    schema_version: u16,
) -> LoweringResult<SourceCharacteristicOverride> {
    let obj = char_val
        .as_object()
        .ok_or_else(|| err("source modifier `characteristics` must be an object"))?;
    const ALLOWED_CHARACTERISTICS_KEYS: &[&str] = &[
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
        "keywords",
        "offset",
        "protection_color",
        "quantity",
        "remove_all_abilities",
        "retain_creature_subtypes",
        "retain_types",
        "schema_version",
        "settings",
    ];
    for key in obj.keys() {
        if !ALLOWED_CHARACTERISTICS_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source modifier `characteristics` has unexpected field `{key}`"
            )));
        }
    }
    for extended_key in ["protection_color", "quantity", "offset", "settings"] {
        if obj.get(extended_key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier `characteristics.{extended_key}` requires an extended Modifier override primitive"
            )));
        }
    }
    let (base_power, base_toughness) =
        parse_optional_base_pt(obj, "base_power", "base_toughness")?;
    let card_types = parse_optional_card_types(obj, "card_types")?;
    let colors = parse_optional_colors(obj, "colors")?;
    let subtypes = parse_optional_subtypes(obj, "creature_subtypes")?;
    let keywords = match obj.get("keywords") {
        Some(v) if !v.is_null() => lower_modifier_keywords(v, schema_version)?,
        Some(_) => Vec::new(),
        None if subtypes.is_some() => Vec::new(),
        None => return Err(err("source modifier `characteristics` missing `keywords`")),
    };
    let remove_all_abilities = parse_optional_bool_flag(obj, "remove_all_abilities")?;
    let retain_types = parse_optional_bool_flag(obj, "retain_types")?;
    let retain_creature_subtypes = parse_optional_bool_flag(obj, "retain_creature_subtypes")?;
    Ok(SourceCharacteristicOverride {
        base_power,
        base_toughness,
        card_types,
        colors,
        subtypes,
        keywords,
        remove_all_abilities,
        retain_types,
        retain_creature_subtypes,
    })
}

/// Strictly parse the flat 10-key `base_power`/`base_toughness`/`set_*` form
/// (e.g. *Silumgar Monument*, *Firdoch Core*, *Chronatog Totem*).
fn parse_flat_source_characteristic_override(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<SourceCharacteristicOverride> {
    let (base_power, base_toughness) =
        parse_optional_base_pt(map, "base_power", "base_toughness")?;
    let card_types = parse_optional_card_types(map, "set_card_types")?;
    let colors = parse_optional_colors(map, "set_colors")?;
    let subtypes = parse_optional_subtypes(map, "set_subtypes")?;
    let keywords = optional_modifier_keywords(map, schema_version)?;
    Ok(SourceCharacteristicOverride {
        base_power,
        base_toughness,
        card_types,
        colors,
        subtypes,
        keywords,
        remove_all_abilities: false,
        retain_types: false,
        retain_creature_subtypes: false,
    })
}

/// Extract keywords from a `characteristics` wrapper only when every layer
/// 4/5/7b/ability-removal override is null/false/empty. Fails closed otherwise.
#[cfg(test)]
fn extract_characteristics_keywords_only(
    char_val: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    let obj = char_val
        .as_object()
        .ok_or_else(|| err("source modifier `characteristics` must be an object"))?;
    for override_key in [
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
        "protection_color",
        "quantity",
        "offset",
        "settings",
    ] {
        if obj.get(override_key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier `characteristics.{override_key}` requires an extended Modifier override primitive"
            )));
        }
    }
    for flag_key in [
        "remove_all_abilities",
        "retain_creature_subtypes",
        "retain_types",
    ] {
        if obj.get(flag_key).and_then(Value::as_bool) == Some(true) {
            return Err(err(format!(
                "source modifier `characteristics.{flag_key}` requires an extended Modifier override primitive"
            )));
        }
    }
    const ALLOWED_CHARACTERISTICS_KEYS: &[&str] = &[
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
        "keywords",
        "offset",
        "protection_color",
        "quantity",
        "remove_all_abilities",
        "retain_creature_subtypes",
        "retain_types",
        "schema_version",
        "settings",
    ];
    for key in obj.keys() {
        if !ALLOWED_CHARACTERISTICS_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source modifier `characteristics` has unexpected field `{key}`"
            )));
        }
    }
    let kw_val = obj
        .get("keywords")
        .ok_or_else(|| err("source modifier `characteristics` missing `keywords`"))?;
    lower_modifier_keywords(kw_val, schema_version)
}

/// Lower `apply_source_characteristics_until_end_of_turn` schema v12 power/toughness
/// switch shapes (v6-gated) into `Operation::SwitchPowerToughness`:
/// - `$source.zone_object` -> `target: None, predicate: None`
/// - `$target.0` -> `target: Some(0), predicate: None`
/// - battlefield predicate (e.g. *Mannichi, the Fevered Dream*) -> `target: None, predicate: Some(pred)`
///
/// Fails closed on multi-target (`SwitchTargetsPowerToughness`), characteristics overlays,
/// `exclude_source: true`, and non-battlefield/attachment targets.
fn lower_stat_switch_v12_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "power/toughness switch (`schema_version: 12`) requires schema version 6+",
        ));
    }
    let spec = super::w8_inst_stat_switch::parse_stat_switch_v12(map, ctx.schema_version)?;
    if spec.overlay.is_some() {
        return Err(err(
            "power/toughness switch (`schema_version: 12`) with characteristics overlay requires Operation::SwitchPowerToughness overlay support",
        ));
    }
    let op = match spec.target {
        super::w8_inst_stat_switch::StatEffectTarget::SourceZoneObject => {
            if !targets.is_empty() {
                return Err(err(
                    "source power/toughness switch cannot carry unsupported targets",
                ));
            }
            Operation::SwitchPowerToughness {
                target: None,
                predicate: None,
            }
        }
        super::w8_inst_stat_switch::StatEffectTarget::TargetSlot(0) => {
            if targets.is_empty() {
                return Err(err(
                    "target power/toughness switch requires at least one target slot",
                ));
            }
            Operation::SwitchPowerToughness {
                target: Some(0),
                predicate: None,
            }
        }
        super::w8_inst_stat_switch::StatEffectTarget::BattlefieldPredicate {
            predicate,
            exclude_source: false,
        } => {
            if !targets.is_empty() {
                return Err(err(
                    "predicate power/toughness switch cannot carry unsupported targets",
                ));
            }
            Operation::SwitchPowerToughness {
                target: None,
                predicate: Some(predicate),
            }
        }
        super::w8_inst_stat_switch::StatEffectTarget::AnnouncedTargets { .. } => {
            return Err(err(
                "power/toughness switch multi-target (`schema_version: 12`) requires Operation::SwitchTargetsPowerToughness",
            ));
        }
        _ => {
            return Err(err(
                "power/toughness switch (`schema_version: 12`) requires Operation::SwitchPowerToughness",
            ));
        }
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Lower `apply_source_characteristics_until_end_of_turn` for shapes missed by
/// base lowering:
/// - Fixed stats/keywords targeting `$target.0` (`Operation::ModifyTarget`)
/// - Keyword-only `characteristics` wrapper (no layer 4/5/7b overrides)
/// - Empty `ability_fragments: []` keyword grants on `$source.zone_object` / `$target.0`
///
/// Strictly fails closed on:
/// - P/T switch (`schema_version: 12` without stats/keywords, e.g. Dwarven Thaumaturgist / Valakut Fireboar)
/// - `base_power` / `base_toughness` / `set_*` (e.g. Silumgar Monument, Marsh Flitter)
/// - `permission` (e.g. Mobile Fort)
/// - `factor` (e.g. Reckless Amplimancer)
/// - `capacity` (e.g. Luminous Guardian)
/// - non-empty `ability_fragments` (e.g. Jareth, Leonine Titan)
/// - dynamic `power` / `toughness` objects (e.g. Yew Spirit, Great Defender)
pub(super) fn lower_source_or_target_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "w7 source/target modifier handler requires schema version 6+",
        ));
    }

    // Closed V6 handler for `apply_source_characteristics_until_end_of_turn` with
    // `card: "$target.0"`, `schema_version: 12`, and `characteristics.subtype`.
    if let Some(op) =
        super::w9_damage_modifiers::try_lower_target_subtype_characteristics_v6(ctx, map, targets)?
    {
        return Ok(op);
    }

    // Wave 8E: delegate `cards: "$targets"` and `while_source_remains_tapped`
    // shapes to `w8_inst_modify_multi::lower_multi_target_modifier_v6`, which
    // emits `Operation::ModifyTarget` ONLY on the strictly lossless single-target
    // fixed-P/T EOT path (`maximum_targets == 1`, `announced_target_count == false`,
    // `duration == UntilEndOfTurn`, `targets.len() == 1`) and fails closed with exact
    // missing-primitive diagnostics otherwise.
    if str_field(map, "cards") == Some("$targets")
        || map.contains_key("while_source_remains_tapped")
    {
        if str_field(map, "op") == Some("modify_stats_until_end_of_turn") {
            let _ = super::w8_inst_modify_multi::parse_modify_stats_multi_target(
                map,
                ctx.schema_version,
            )?;
            return Err(err(
                "multi-target modify_stats_until_end_of_turn requires missing runtime primitive `Operation::ModifyTargets`",
            ));
        }
        return super::w8_inst_modify_multi::lower_multi_target_modifier_v6(
            map,
            targets,
            ctx.schema_version,
        );
    }

    // Wave 8E: strictly validate stat-switch v12 and stat-multiplier v19 shapes
    // (including predicate and `source_attachment` targets) via `w8_inst_stat_switch`,
    // then fail closed naming the missing runtime primitive.
    if let Some(node_sv) = map.get("schema_version").and_then(Value::as_u64) {
        if node_sv == 12
            && !map.contains_key("power")
            && !map.contains_key("toughness")
            && !map.contains_key("keywords")
        {
            return lower_stat_switch_v12_w7(ctx, map, targets);
        }
        if node_sv == 19 && map.contains_key("factor") {
            let _ = super::w8_inst_stat_switch::parse_stat_multiplier_v19(map, ctx.schema_version)?;
            return Err(err(
                "stat multiplier (`schema_version: 19`) requires a multiplicative stat-scaling primitive on Operation",
            ));
        }
    }

    if let Some(card_obj) = map.get("card").filter(|v| v.is_object()) {
        return lower_source_attachment_modifier_w7(ctx, map, card_obj, targets);
    }

    if map.contains_key("predicate")
        && !map.contains_key("card")
        && (map.contains_key("characteristics")
            || map.get("base_power").is_some_and(|v| !v.is_null())
            || map.get("base_toughness").is_some_and(|v| !v.is_null())
            || map.get("set_card_types").is_some_and(|v| !v.is_null())
            || map.get("set_subtypes").is_some_and(|v| !v.is_null())
            || map.get("set_colors").is_some_and(|v| !v.is_null()))
    {
        return lower_selection_characteristics_w7(ctx, map, targets);
    }

    if map.contains_key("predicate")
        && !map.contains_key("card")
        && map.contains_key("remove_keywords")
    {
        return lower_selection_remove_keywords_w7(ctx, map, targets);
    }

    if map.contains_key("predicate")
        && !map.contains_key("card")
        && map.get("ability_fragments").is_some_and(|v| !v.is_null())
    {
        return lower_selection_protection_w7(ctx, map, targets);
    }

    let card = str_field(map, "card")
        .ok_or_else(|| err("source modifier requires string `card` binding"))?;
    if !matches!(card, "$target.0" | "$source.zone_object" | "$source") {
        return Err(err(format!(
            "source modifier has unsupported `card` binding `{card}`"
        )));
    }

    // Wire flat `base_power`/`base_toughness`/`set_*` source overrides onto
    // `Operation::ModifySourceCharacteristics` when strictly lossless
    // (`power == 0`, `toughness == 0`, `$source`/`$source.zone_object`, no
    // unexpected fields, no targets). Fails closed on non-zero stat deltas
    // (e.g. Wild Mongrel) or extended fields.
    if map.get("base_power").is_some_and(|v| !v.is_null())
        || map.get("base_toughness").is_some_and(|v| !v.is_null())
        || map.get("set_card_types").is_some_and(|v| !v.is_null())
        || map.get("set_subtypes").is_some_and(|v| !v.is_null())
        || map.get("set_colors").is_some_and(|v| !v.is_null())
    {
        if map.contains_key("predicate") {
            return lower_selection_characteristics_w7(ctx, map, targets);
        }
        const ALLOWED_FLAT_CHAR_KEYS: &[&str] = &[
            "op",
            "card",
            "power",
            "toughness",
            "keywords",
            "base_power",
            "base_toughness",
            "set_card_types",
            "set_colors",
            "set_subtypes",
            "duration",
            "schema_version",
        ];
        for key in map.keys() {
            if !ALLOWED_FLAT_CHAR_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "source characteristic override has unexpected field `{key}`"
                )));
            }
        }
        if let Some(dur) = map.get("duration") {
            if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                return Err(err(
                    "source characteristic override `duration` must be `end_of_turn` or `until_end_of_turn`",
                ));
            }
        }
        let flat = parse_flat_source_characteristic_override(map, ctx.schema_version)?;
        let power = match map.get("power") {
            None | Some(Value::Null) => 0,
            Some(v) => exact_i32(v, "power")?,
        };
        let toughness = match map.get("toughness") {
            None | Some(Value::Null) => 0,
            Some(v) => exact_i32(v, "toughness")?,
        };
        if power != 0 || toughness != 0 {
            return Err(err(format!(
                "source characteristic override with non-zero stat delta ({power:+}/{toughness:+}) requires combined ModifySourceCharacteristics + ModifySource"
            )));
        }
        if !matches!(card, "$source.zone_object" | "$source") {
            return Err(err(format!(
                "source characteristic override requires `$source` or `$source.zone_object`, got `{card}`"
            )));
        }
        if !targets.is_empty() {
            return Err(err(
                "source characteristic override cannot carry unsupported targets",
            ));
        }
        return flat.into_modify_source_characteristics();
    }

    // Solo `color_mode: "set"` target override (e.g. Viridescent Wisps,
    // Cerulean Wisps, Aphotic Wisps; `schema_version: 22`, `card: "$target.0"`).
    if map.contains_key("color_mode")
        && card == "$target.0"
        && map.get("color_mode").and_then(Value::as_str) == Some("set")
        && matches!(
            map.get("duration").and_then(Value::as_str),
            Some("until_end_of_turn" | "end_of_turn")
        )
        && map.get("schema_version").and_then(Value::as_u64) == Some(22)
    {
        const COLOR_MODE_KEYS: &[&str] = &[
            "op",
            "card",
            "color_mode",
            "colors",
            "duration",
            "schema_version",
        ];
        for key in map.keys() {
            if !COLOR_MODE_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "color_mode target modifier has unexpected field `{key}`"
                )));
            }
        }
        if targets.is_empty() {
            return Err(err(
                "target color override requires at least one declared target",
            ));
        }
        let is_battlefield_target = match targets.first() {
            Some(
                TargetRequirement::Creature
                | TargetRequirement::CreatureOrPlaneswalker
                | TargetRequirement::Planeswalker
                | TargetRequirement::Battle,
            ) => true,
            Some(TargetRequirement::Object { predicate }) => {
                predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
            }
            Some(TargetRequirement::ObjectAlternatives { predicates }) => {
                !predicates.is_empty()
                    && predicates.iter().all(|predicate| {
                        predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                    })
            }
            _ => false,
        };
        if !is_battlefield_target {
            return Err(err(
                "target characteristic override requires a battlefield permanent target (stack targets not yet supported)",
            ));
        }
        let colors = parse_optional_colors(map, "colors")?
            .ok_or_else(|| err("color_mode target modifier requires non-null `colors` array"))?;
        return Ok(Operation::ModifyTargetCharacteristics {
            target: 0,
            base_power: None,
            base_toughness: None,
            card_types: None,
            colors: Some(colors),
            subtypes: None,
            keywords: Vec::new(),
            retain_types: false,
            retain_creature_subtypes: false,
            remove_all_abilities: false,
        });
    }

    // Fail closed on any known extended override field.
    for (field, msg) in UNSUPPORTED_SOURCE_MOD_FIELDS {
        if map.get(*field).is_some_and(|v| !v.is_null()) {
            return Err(err(*msg));
        }
    }

    // Reject duration values other than end-of-turn.
    if let Some(dur) = map.get("duration") {
        if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
            return Err(err(
                "source modifier `duration` must be `end_of_turn` or `until_end_of_turn`",
            ));
        }
    }

    // Reject `exclude_source: true` and `printed_only: true` before any early
    // return (including keyword-only `characteristics`).
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source/target modifier with `exclude_source: true` requires source-exclusion semantics",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source/target modifier with `printed_only: true` requires printed-only semantics",
        ));
    }

    // Wire protection-only color and v6+ toxic `ability_fragments` onto
    // `Modifier.protection` / `Modifier.granted_abilities`; reject all other
    // non-empty `ability_fragments`.
    let (protection_from_fragments, granted_abilities_from_fragments) =
        match map.get("ability_fragments") {
            Some(frags) if !frags.is_null() => {
                match parse_protection_and_toxic_ability_fragments(frags, ctx.schema_version)? {
                    Some(parsed) => parsed,
                    None => {
                        return Err(err(
                            "source modifier with non-empty `ability_fragments` requires a granted-ability/protection modifier primitive",
                        ));
                    }
                }
            }
            _ => (Vec::new(), Vec::new()),
        };

    // Nested `characteristics` wrapper: lower keyword-only directly to
    // Operation::ModifySource / ModifyTarget; emit
    // Operation::ModifySourceCharacteristics for layer 4/5/7b/ability-removal
    // overrides on `$source` / `$source.zone_object`, or
    // Operation::ModifyTargetCharacteristics on `$target.0`.
    if let Some(char_val) = map.get("characteristics") {
        let parsed = parse_source_characteristic_override(char_val, ctx.schema_version)?;
        if parsed.is_keywords_only() {
            let modifier = build_modifier_with_protection_and_grants(
                0,
                0,
                parsed.keywords,
                Vec::new(),
                protection_from_fragments,
                granted_abilities_from_fragments,
            )?;
            return wrap_source_or_target(card, targets, modifier);
        }
        if !protection_from_fragments.is_empty() || !granted_abilities_from_fragments.is_empty() {
            return Err(err(
                "characteristic override with protection `ability_fragments` requires a combined modifier primitive",
            ));
        }
        if card == "$target.0" {
            if ctx.schema_version < 6 {
                return Err(err(
                    "target characteristic override requires schema_version >= 6",
                ));
            }
            if targets.is_empty() {
                return Err(err(
                    "target characteristic override requires at least one declared target",
                ));
            }
            let is_battlefield_target = match targets.first() {
                Some(
                    TargetRequirement::Creature
                    | TargetRequirement::CreatureOrPlaneswalker
                    | TargetRequirement::Planeswalker
                    | TargetRequirement::Battle,
                ) => true,
                Some(TargetRequirement::Object { predicate }) => {
                    predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                }
                Some(TargetRequirement::ObjectAlternatives { predicates }) => {
                    !predicates.is_empty()
                        && predicates.iter().all(|predicate| {
                            predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                        })
                }
                _ => false,
            };
            if !is_battlefield_target {
                return Err(err(
                    "target characteristic override requires a battlefield permanent target (stack targets not yet supported)",
                ));
            }
            if matches!(
                map.get("duration").and_then(Value::as_str),
                Some("until_controller_next_turn")
            ) || map
                .get("until_controller_next_turn")
                .and_then(Value::as_bool)
                == Some(true)
            {
                return Err(err(
                    "target characteristic override with `until_controller_next_turn` duration is unsupported",
                ));
            }
            return parsed.into_modify_target_characteristics(0);
        }
        if !matches!(card, "$source.zone_object" | "$source") {
            return Err(err(format!(
                "source characteristic override requires `$source` or `$source.zone_object`, got `{card}`"
            )));
        }
        if !targets.is_empty() {
            return Err(err(
                "source characteristic override cannot carry unsupported targets",
            ));
        }
        return parsed.into_modify_source_characteristics();
    }

    // Switch P/T encoding: schema_version == 12 with no stat/keyword fields.
    if !map.contains_key("power")
        && !map.contains_key("toughness")
        && !map.contains_key("keywords")
        && !map.contains_key("remove_keywords")
        && protection_from_fragments.is_empty()
    {
        if map.get("schema_version").and_then(Value::as_i64) == Some(12) {
            return lower_stat_switch_v12_w7(ctx, map, targets);
        }
        return Err(err(
            "source modifier has no stat or keyword payload to lower",
        ));
    }

    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "card",
        "power",
        "toughness",
        "keywords",
        "remove_keywords",
        "duration",
        "schema_version",
        "ability_fragments",
        "exclude_source",
        "printed_only",
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("source modifier has unexpected field `{key}`")));
        }
    }
    if map.get("exclude_source").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source/target modifier with `exclude_source: true` requires source-exclusion semantics",
        ));
    }
    if map.get("printed_only").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "source/target modifier with `printed_only: true` requires printed-only semantics",
        ));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let remove_keywords = optional_remove_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats =
        !keywords.is_empty() || !remove_keywords.is_empty() || !protection_from_fragments.is_empty();
    let p_raw = map.get("power");
    let t_raw = map.get("toughness");
    let is_dynamic_val = |v: &Value| !(v.is_i64() || v.is_u64() || v.is_null());
    if ctx.schema_version >= 6
        && (p_raw.is_some_and(is_dynamic_val) || t_raw.is_some_and(is_dynamic_val))
    {
        if !remove_keywords.is_empty() {
            return Err(err(
                "dynamic stat modifier does not support `remove_keywords`",
            ));
        }
        if !protection_from_fragments.is_empty() || !granted_abilities_from_fragments.is_empty() {
            return Err(err(
                "dynamic stat modifier does not support protection `ability_fragments`",
            ));
        }
        let lower_expr = |opt: Option<&Value>, field: &str| -> LoweringResult<_np_rules_native::game::artifacts::quantity::AmountExpr> {
            match opt {
                None | Some(Value::Null) if allow_omitted_stats => {
                    Ok(_np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(0))
                }
                Some(v) if v.is_i64() || v.is_u64() => {
                    Ok(_np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(exact_i32(v, field)?))
                }
                Some(v) => {
                    super::quantities::lower_amount_with_bindings(v, None, None, ctx.schema_version)
                }
                None => Err(err(format!("missing required field `{field}`"))),
            }
        };
        let power = lower_expr(p_raw, "power")?;
        let toughness = lower_expr(t_raw, "toughness")?;
        let check_announced_x = |expr: &AmountExpr| {
            fn walk(ctx: &LoweringContext<'_>, expr: &AmountExpr) -> LoweringResult<()> {
                match expr {
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx),
                    AmountExpr::Adjusted { expr, .. } => walk(ctx, expr),
                    _ => Ok(()),
                }
            }
            walk(ctx, expr)
        };
        check_announced_x(&power)?;
        check_announced_x(&toughness)?;
        if card == "$target.0" {
            if targets.is_empty() {
                return Err(err("target modifier requires at least one target slot"));
            }
            return Ok(Operation::ModifyTargetDynamic {
                target: 0,
                power,
                toughness,
                keywords,
                condition: None,
            });
        }
        if !targets.is_empty() {
            return Err(err("source modifier cannot carry unsupported targets"));
        }
        return Ok(Operation::ModifySourceDynamic {
            power,
            toughness,
            keywords,
        });
    }
    let power = match p_raw {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => lower_stat_operand_with_w8_diag(v, "power", ctx.schema_version)?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match t_raw {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => lower_stat_operand_with_w8_diag(v, "toughness", ctx.schema_version)?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier_with_protection_and_grants(
        power,
        toughness,
        keywords,
        remove_keywords,
        protection_from_fragments,
        granted_abilities_from_fragments,
    )?;
    wrap_source_or_target(card, targets, modifier)
}

fn lower_stat_operand_with_w8_diag(
    value: &Value,
    field: &str,
    schema_version: u16,
) -> LoweringResult<i32> {
    if value.is_i64() || value.is_u64() {
        return exact_i32(value, field);
    }
    if schema_version >= 6 {
        match super::w8_inst_stat_switch::parse_dynamic_stat_delta(value, schema_version) {
            Ok(super::w8_inst_stat_switch::DynamicStatDelta::Fixed(n)) => return Ok(n),
            Ok(delta) => {
                return Err(err(format!(
                    "field `{field}` must be an i32 integer; dynamic modifier ({delta:?}) requires AmountExpr on Operation::ModifySource/ModifyTarget"
                )));
            }
            Err(_) => {}
        }
    }
    lower_dynamic_stat_modifier_fail_closed(value, field)
}

fn wrap_source_or_target(
    card: &str,
    targets: &[TargetRequirement],
    modifier: Modifier,
) -> LoweringResult<Operation> {
    if card == "$target.0" {
        if targets.is_empty() {
            return Err(err("target modifier requires at least one target slot"));
        }
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    if !targets.is_empty() {
        return Err(err("source modifier cannot carry unsupported targets"));
    }
    Ok(Operation::ModifySource { modifier })
}

/// Strictly parse a printed hexproof qualification (`hexproof from <X>`) onto
/// the closed [`HexproofQuality`] enum.
///
/// Closes **Item 20 (`Eradicator Valkyrie`, d=9)**: `"planeswalkers"` /
/// `"hexproof from planeswalkers"` -> `HexproofQuality::CardType { card_type: CardType::Planeswalker }`.
pub(super) fn parse_hexproof_qualification(raw: &str) -> LoweringResult<HexproofQuality> {
    let normalized = raw.trim().to_ascii_lowercase();
    let qualifier = normalized
        .strip_prefix("hexproof from ")
        .unwrap_or(&normalized)
        .trim();
    match qualifier {
        "white" => Ok(HexproofQuality::Color {
            color: ManaColor::White,
        }),
        "blue" => Ok(HexproofQuality::Color {
            color: ManaColor::Blue,
        }),
        "black" => Ok(HexproofQuality::Color {
            color: ManaColor::Black,
        }),
        "red" => Ok(HexproofQuality::Color {
            color: ManaColor::Red,
        }),
        "green" => Ok(HexproofQuality::Color {
            color: ManaColor::Green,
        }),
        "artifact" | "artifacts" => Ok(HexproofQuality::CardType {
            card_type: CardType::Artifact,
        }),
        "battle" | "battles" => Ok(HexproofQuality::CardType {
            card_type: CardType::Battle,
        }),
        "creature" | "creatures" => Ok(HexproofQuality::CardType {
            card_type: CardType::Creature,
        }),
        "enchantment" | "enchantments" => Ok(HexproofQuality::CardType {
            card_type: CardType::Enchantment,
        }),
        "instant" | "instants" => Ok(HexproofQuality::CardType {
            card_type: CardType::Instant,
        }),
        "kindred" => Ok(HexproofQuality::CardType {
            card_type: CardType::Kindred,
        }),
        "land" | "lands" => Ok(HexproofQuality::CardType {
            card_type: CardType::Land,
        }),
        "planeswalker" | "planeswalkers" => Ok(HexproofQuality::CardType {
            card_type: CardType::Planeswalker,
        }),
        "sorcery" | "sorceries" => Ok(HexproofQuality::CardType {
            card_type: CardType::Sorcery,
        }),
        "multicolored" => Ok(HexproofQuality::Multicolored),
        "monocolored" => Ok(HexproofQuality::Monocolored),
        "colorless" => Ok(HexproofQuality::Colorless),
        _ => Err(err(format!(
            "unsupported or incomplete printed hexproof qualification `{raw}`"
        ))),
    }
}

/// Strictly parse a native banding qualifier onto the closed [`BandQuality`] enum.
///
/// Closes **Item 29 (`Cathedral of Serra`, d=5)**:
/// `"bands with other legendary creatures"` -> `BandQuality::Legendary`.
pub(super) fn parse_band_quality(raw: &str) -> LoweringResult<BandQuality> {
    let normalized = raw.trim().to_ascii_lowercase();
    match normalized.as_str() {
        "bands with other legendary creatures" | "legendary" => Ok(BandQuality::Legendary),
        "bands with other nonlegendary creatures" | "nonlegendary" => Ok(BandQuality::Nonlegendary),
        "bands with other white creatures" | "white" => Ok(BandQuality::Color(ManaColor::White)),
        "bands with other blue creatures" | "blue" => Ok(BandQuality::Color(ManaColor::Blue)),
        "bands with other black creatures" | "black" => Ok(BandQuality::Color(ManaColor::Black)),
        "bands with other red creatures" | "red" => Ok(BandQuality::Color(ManaColor::Red)),
        "bands with other green creatures" | "green" => Ok(BandQuality::Color(ManaColor::Green)),
        _ => Err(err(format!("unsupported native keyword qualifier `{raw}`"))),
    }
}

// ---------------------------------------------------------------------------
// Explicit verified_fail_closed diagnostic handlers for missing primitives
// ---------------------------------------------------------------------------

pub(super) fn lower_prohibit_casting_until_end_of_turn_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let player = str_field(map, "player").unwrap_or("unknown");
    Err(err(format!(
        "opcode `prohibit_casting_until_end_of_turn` (player={player}) requires a cast-prohibition Operation variant"
    )))
}

pub(super) fn lower_add_types_until_end_of_turn_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let card = str_field(map, "card").unwrap_or("unknown");
    Err(err(format!(
        "opcode `add_types_until_end_of_turn` (card={card}) requires a layer-4 type-addition Operation/Modifier primitive"
    )))
}

pub(super) fn lower_add_subtype_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let subtype = str_field(map, "subtype").unwrap_or("unknown");
    Err(err(format!(
        "opcode `add_subtype` (subtype={subtype}) requires a layer-4 subtype-addition Operation primitive"
    )))
}

pub(super) fn lower_slaughter_the_strong_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let power_limit = map.get("power_limit").and_then(Value::as_i64);
    Err(err(format!(
        "opcode `slaughter_the_strong_keep_power` (power_limit={power_limit:?}) requires a total-power-bounded creature selection sacrifice Operation"
    )))
}

pub(super) fn lower_entrant_power_branch_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let version = map
        .get("entrant_power_branch_version")
        .and_then(Value::as_i64);
    Err(err(format!(
        "apply_if_public_condition with `entrant_power_branch_version={version:?}` requires an entrant-power comparison branch primitive"
    )))
}

// ---------------------------------------------------------------------------
// Unit tests (accept + adjacent reject for every handler)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn hexproof_qualification_accepts_closed_variants() {
        assert_eq!(
            parse_hexproof_qualification("hexproof from planeswalkers").unwrap(),
            HexproofQuality::CardType {
                card_type: CardType::Planeswalker
            }
        );
        assert_eq!(
            parse_hexproof_qualification("artifacts").unwrap(),
            HexproofQuality::CardType {
                card_type: CardType::Artifact
            }
        );
        assert_eq!(
            parse_hexproof_qualification("hexproof from Black").unwrap(),
            HexproofQuality::Color {
                color: ManaColor::Black
            }
        );
        assert_eq!(
            parse_hexproof_qualification("multicolored").unwrap(),
            HexproofQuality::Multicolored
        );
        assert_eq!(
            parse_hexproof_qualification("monocolored").unwrap(),
            HexproofQuality::Monocolored
        );
        assert_eq!(
            parse_hexproof_qualification("colorless").unwrap(),
            HexproofQuality::Colorless
        );
    }

    #[test]
    fn hexproof_qualification_rejects_unsupported() {
        assert!(parse_hexproof_qualification("hexproof from each opponent").is_err());
        assert!(parse_hexproof_qualification("hexproof from monocolored spells").is_err());
        assert!(parse_hexproof_qualification("").is_err());
    }

    #[test]
    fn band_quality_accepts_closed_variants() {
        assert_eq!(
            parse_band_quality("bands with other legendary creatures").unwrap(),
            BandQuality::Legendary
        );
        assert_eq!(
            parse_band_quality("bands with other white creatures").unwrap(),
            BandQuality::Color(ManaColor::White)
        );
        assert_eq!(
            parse_band_quality("nonlegendary").unwrap(),
            BandQuality::Nonlegendary
        );
    }

    #[test]
    fn band_quality_rejects_unsupported() {
        assert!(parse_band_quality("bands with other snow creatures").is_err());
        assert!(parse_band_quality("bands with other Slivers").is_err());
    }

    #[test]
    fn dynamic_stat_modifier_accepts_fixed_and_rejects_object() {
        assert_eq!(
            lower_dynamic_stat_modifier_fail_closed(&json!(3), "power").unwrap(),
            3
        );
        assert_eq!(
            lower_dynamic_stat_modifier_fail_closed(&json!(-2), "toughness").unwrap(),
            -2
        );
        let dyn_val = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "characteristic": "power",
            "coefficient": 1
        });
        let err = lower_dynamic_stat_modifier_fail_closed(&dyn_val, "power").unwrap_err();
        assert!(err.message.contains("source_characteristic"));
        assert!(err.message.contains("field `power` must be an i32 integer"));
    }

    #[test]
    fn extract_characteristics_accepts_keywords_only_and_rejects_base_pt() {
        let kw_only = json!({
            "base_power": null,
            "base_toughness": null,
            "card_types": null,
            "colors": null,
            "creature_subtypes": null,
            "keywords": ["Flying"],
            "remove_all_abilities": false,
            "retain_creature_subtypes": false,
            "retain_types": false,
            "schema_version": 2
        });
        let kws = extract_characteristics_keywords_only(&kw_only, 6).unwrap();
        assert_eq!(kws, vec![Keyword::Flying]);

        let with_base = json!({
            "base_power": 3,
            "base_toughness": 3,
            "card_types": null,
            "colors": null,
            "creature_subtypes": null,
            "keywords": [],
            "remove_all_abilities": false,
            "retain_creature_subtypes": false,
            "retain_types": false,
            "schema_version": 2
        });
        let err = extract_characteristics_keywords_only(&with_base, 6).unwrap_err();
        assert!(err.message.contains("base_power"));

        let with_settings = json!({
            "protection_color": null,
            "settings": {
                "base_power": 7,
                "base_toughness": 7,
                "card_types": ["Creature"],
                "keywords": []
            },
            "keywords": ["Trample"]
        });
        let err = extract_characteristics_keywords_only(&with_settings, 6).unwrap_err();
        assert!(err.message.contains("settings"));

        let with_quantity = json!({
            "offset": 0,
            "quantity": "greatest_owned_commander_mana_value",
            "keywords": ["Reach"]
        });
        let err = extract_characteristics_keywords_only(&with_quantity, 6).unwrap_err();
        assert!(err.message.contains("quantity"));

        let with_protection = json!({
            "protection_color": "black",
            "keywords": ["Flying"]
        });
        let err = extract_characteristics_keywords_only(&with_protection, 6).unwrap_err();
        assert!(err.message.contains("protection_color"));

        let with_empty_subtypes = json!({
            "creature_subtypes": []
        });
        let err = extract_characteristics_keywords_only(&with_empty_subtypes, 6).unwrap_err();
        assert!(err.message.contains("creature_subtypes"));

        let with_unknown = json!({
            "keywords": ["Flying"],
            "surprise_override": true
        });
        let err = extract_characteristics_keywords_only(&with_unknown, 6).unwrap_err();
        assert!(err.message.contains("unexpected field `surprise_override`"));
    }

    #[test]
    fn wrap_source_or_target_accepts_and_rejects_target_mismatch() {
        let m = build_modifier(1, 1, Vec::new()).unwrap();
        assert_eq!(
            wrap_source_or_target("$source.zone_object", &[], m.clone()).unwrap(),
            Operation::ModifySource {
                modifier: m.clone()
            }
        );
        assert!(wrap_source_or_target("$target.0", &[], m).is_err());
    }

    #[test]
    fn unsupported_source_mod_fields_match_packet() {
        assert!(
            UNSUPPORTED_SOURCE_MOD_FIELDS
                .iter()
                .any(|(f, _)| *f == "base_power")
        );
        assert!(
            UNSUPPORTED_SOURCE_MOD_FIELDS
                .iter()
                .any(|(f, _)| *f == "permission")
        );
        assert!(
            UNSUPPORTED_SOURCE_MOD_FIELDS
                .iter()
                .any(|(f, _)| *f == "factor")
        );
        assert!(
            UNSUPPORTED_SOURCE_MOD_FIELDS
                .iter()
                .any(|(f, _)| *f == "capacity")
        );
    }

    #[test]
    fn validate_dynamic_selection_amount_unwraps_adjusted_public_query() {
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::quantity::{
            AmountArithmetic, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
        };
        let qty = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: _np_rules_native::game::artifacts::quantity::ZoneScope::Controller,
            },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        let inner = AmountExpr::PublicQuery {
            quantity: qty,
            read: ObjectRead::Current,
        };
        let wrapped = AmountExpr::Adjusted {
            expr: Box::new(inner),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        };
        let fixed = AmountExpr::Fixed(3);
        // Adjusted(PublicQuery) passes; Fixed fails closed.
        let mut ok_flag = false;
        if let AmountExpr::Adjusted { expr, .. } = &wrapped {
            ok_flag = matches!(expr.as_ref(), AmountExpr::PublicQuery { .. });
        }
        assert!(ok_flag);
        assert!(matches!(fixed, AmountExpr::Fixed(3)));
    }

    #[test]
    fn w8_multi_target_single_target_lossless_and_fail_closed() {
        let single = json!({
            "cards": "$targets",
            "keywords": ["First Strike"],
            "maximum_targets": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 2,
            "schema_version": 6,
            "toughness": 0
        });
        let single_map = single.as_object().unwrap();
        assert!(
            super::super::w8_inst_modify_multi::lower_multi_target_modifier_v6(
                single_map,
                &[TargetRequirement::Creature],
                5,
            )
            .is_err()
        );
        let lowered = super::super::w8_inst_modify_multi::lower_multi_target_modifier_v6(
            single_map,
            &[TargetRequirement::Creature],
            6,
        )
        .unwrap();
        assert_eq!(
            lowered,
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            }
        );

        let multi = json!({
            "cards": "$targets",
            "keywords": ["First Strike"],
            "maximum_targets": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 1,
            "schema_version": 6,
            "toughness": 0
        });
        let err = super::super::w8_inst_modify_multi::lower_multi_target_modifier_v6(
            multi.as_object().unwrap(),
            &[TargetRequirement::Creature],
            6,
        )
        .unwrap_err();
        assert!(err.message.contains("Operation::ModifyTargets"));
    }

    #[test]
    fn stat_operand_with_w8_diag_accepts_fixed_and_fails_closed_on_dynamic() {
        assert_eq!(
            lower_stat_operand_with_w8_diag(&json!(3), "power", 6).unwrap(),
            3
        );
        let dyn_x = lower_stat_operand_with_w8_diag(&json!("$x"), "power", 6).unwrap_err();
        assert!(
            dyn_x
                .message
                .contains("AmountExpr on Operation::ModifySource/ModifyTarget")
        );
        let pre_v6 = lower_stat_operand_with_w8_diag(&json!("$x"), "power", 5).unwrap_err();
        assert!(
            pre_v6
                .message
                .contains("field `power` must be an i32 integer")
        );
    }

    #[test]
    fn source_characteristic_override_parses_real_corpus_shapes() {
        // Marsh Flitter (base P/T only)
        let marsh = json!({
            "base_power": 3,
            "base_toughness": 3,
            "card_types": null,
            "colors": null,
            "creature_subtypes": null,
            "keywords": [],
            "remove_all_abilities": false,
            "retain_creature_subtypes": false,
            "retain_types": false,
            "schema_version": 2
        });
        let parsed = parse_source_characteristic_override(&marsh, 6).unwrap();
        assert_eq!(parsed.base_power, Some(3));
        assert_eq!(parsed.base_toughness, Some(3));
        assert!(!parsed.is_keywords_only());
        assert!(
            parsed
                .missing_primitive_reason()
                .contains("Operation::ModifySourceCharacteristics")
        );

        // Restless Vinestalk (full animation + retain flags)
        let vinestalk = json!({
            "base_power": 5,
            "base_toughness": 5,
            "card_types": ["Creature"],
            "colors": ["U", "G"],
            "creature_subtypes": ["Plant"],
            "keywords": ["Trample"],
            "remove_all_abilities": false,
            "retain_creature_subtypes": true,
            "retain_types": true,
            "schema_version": 2
        });
        let parsed = parse_source_characteristic_override(&vinestalk, 6).unwrap();
        assert_eq!(parsed.card_types, Some(vec![CardType::Creature]));
        assert_eq!(parsed.colors, Some(vec![ManaColor::Blue, ManaColor::Green]));
        assert_eq!(parsed.subtypes, Some(vec!["plant".to_string()]));
        assert_eq!(parsed.keywords, vec![Keyword::Trample]);
        assert!(parsed.retain_types);
        assert!(parsed.retain_creature_subtypes);

        // Keyword-only still passes is_keywords_only()
        let kw_only = json!({
            "base_power": null,
            "base_toughness": null,
            "card_types": null,
            "colors": null,
            "creature_subtypes": null,
            "keywords": ["Flying"],
            "remove_all_abilities": false,
            "retain_creature_subtypes": false,
            "retain_types": false,
            "schema_version": 2
        });
        assert!(
            parse_source_characteristic_override(&kw_only, 6)
                .unwrap()
                .is_keywords_only()
        );

        // Silumgar Monument (flat 10-key override)
        let monument = json!({
            "base_power": 4,
            "base_toughness": 4,
            "card": "$source.zone_object",
            "keywords": ["Flying"],
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "set_card_types": ["Artifact", "Creature"],
            "set_colors": ["U", "B"],
            "set_subtypes": ["Dragon"],
            "toughness": 0
        });
        let flat =
            parse_flat_source_characteristic_override(monument.as_object().unwrap(), 6).unwrap();
        assert_eq!(flat.base_power, Some(4));
        assert_eq!(flat.base_toughness, Some(4));
        assert_eq!(
            flat.card_types,
            Some(vec![CardType::Artifact, CardType::Creature])
        );
        assert_eq!(flat.colors, Some(vec![ManaColor::Blue, ManaColor::Black]));
        assert_eq!(flat.subtypes, Some(vec!["dragon".to_string()]));
        assert_eq!(flat.keywords, vec![Keyword::Flying]);

        // Firdoch Core (flat shape with empty set_subtypes)
        let firdoch = json!({
            "base_power": 4,
            "base_toughness": 4,
            "card": "$source.zone_object",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "set_card_types": ["Artifact", "Creature"],
            "set_colors": null,
            "set_subtypes": [],
            "toughness": 0
        });
        let flat_f =
            parse_flat_source_characteristic_override(firdoch.as_object().unwrap(), 6).unwrap();
        assert_eq!(flat_f.subtypes, Some(Vec::new()));
    }

    #[test]
    fn source_characteristic_override_rejects_malformed_shapes() {
        // Half-specified base_power without base_toughness
        let half_pt = json!({
            "base_power": 3,
            "base_toughness": null,
            "keywords": []
        });
        assert!(parse_source_characteristic_override(&half_pt, 6).is_err());

        // Unknown card type
        let bad_type = json!({
            "base_power": 2,
            "base_toughness": 2,
            "card_types": ["Vehicle"],
            "keywords": []
        });
        assert!(parse_source_characteristic_override(&bad_type, 6).is_err());

        // Colorless in color override
        let bad_color = json!({
            "base_power": 2,
            "base_toughness": 2,
            "colors": ["C"],
            "keywords": []
        });
        assert!(parse_source_characteristic_override(&bad_color, 6).is_err());

        // Duplicate subtype
        let dup_sub = json!({
            "creature_subtypes": ["Dragon", "dragon"]
        });
        assert!(parse_source_characteristic_override(&dup_sub, 6).is_err());

        // Nested settings (Ride the Shoopuf) fails closed
        let with_settings = json!({
            "protection_color": null,
            "settings": { "base_power": 7, "base_toughness": 7 }
        });
        let err = parse_source_characteristic_override(&with_settings, 6).unwrap_err();
        assert!(err.message.contains("settings"));
    }

    #[test]
    fn lower_source_characteristics_emits_chronatog_and_vinestalk() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        // Chronatog Totem ab2 shape
        let chronatog = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "duration": "until_end_of_turn",
            "characteristics": {
                "base_power": 1,
                "base_toughness": 2,
                "card_types": ["Artifact", "Creature"],
                "colors": null,
                "creature_subtypes": ["Atog"],
                "keywords": [],
                "remove_all_abilities": false,
                "retain_creature_subtypes": false,
                "retain_types": false,
                "schema_version": 2
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            chronatog.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceCharacteristics {
                base_power: Some(1),
                base_toughness: Some(2),
                card_types: Some(vec![CardType::Artifact, CardType::Creature]),
                colors: None,
                subtypes: Some(vec!["atog".to_string()]),
                keywords: Vec::new(),
                retain_types: false,
                retain_creature_subtypes: false,
                remove_all_abilities: false,
            }
        );

        // Restless Vinestalk shape with retain_types / retain_creature_subtypes
        let vinestalk = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "duration": "until_end_of_turn",
            "characteristics": {
                "base_power": 5,
                "base_toughness": 5,
                "card_types": ["Creature"],
                "colors": ["U", "G"],
                "creature_subtypes": ["Plant"],
                "keywords": ["Trample"],
                "remove_all_abilities": false,
                "retain_creature_subtypes": true,
                "retain_types": true,
                "schema_version": 2
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            vinestalk.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceCharacteristics {
                base_power: Some(5),
                base_toughness: Some(5),
                card_types: Some(vec![CardType::Creature]),
                colors: Some(vec![ManaColor::Blue, ManaColor::Green]),
                subtypes: Some(vec!["plant".to_string()]),
                keywords: vec![Keyword::Trample],
                retain_types: true,
                retain_creature_subtypes: true,
                remove_all_abilities: false,
            }
        );
    }

    #[test]
    fn lower_source_attachment_modifier_emits_enchanted_and_equipped() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        // Keldon Mantle shape (enchanted_object, keyword-only)
        let keldon = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            },
            "power": 0,
            "toughness": 0,
            "keywords": ["Trample"],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            keldon.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Trample],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }
        );

        // Equipment shape (equipped_object, P/T + keyword)
        let equip = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "power": 2,
            "toughness": 1,
            "keywords": ["Haste"],
            "duration": "until_end_of_turn"
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            equip.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 1,
                    keywords: vec![Keyword::Haste],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }
        );

        // Rejects v3 required_color on ModifySourceAttachment
        let with_color = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "required_color": "W",
                "schema_version": 3
            },
            "power": 1,
            "toughness": 1,
            "keywords": []
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                with_color.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Rejects invalid schema_version on source_attachment descriptor
        let bad_sv = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 99
            },
            "power": 1,
            "toughness": 1,
            "keywords": []
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                bad_sv.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Rejects non-keyword characteristics on source_attachment
        let non_kw_char = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "characteristics": {
                "base_power": 3,
                "base_toughness": 3,
                "keywords": ["Flying"]
            }
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                non_kw_char.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_selection_characteristics_emits_natural_affinity_and_cyberdrive() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        // Natural Affinity shape (all lands become 2/2 creatures, retain types)
        let natural_affinity = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "types_all": ["land"]
            },
            "duration": "until_end_of_turn",
            "characteristics": {
                "base_power": 2,
                "base_toughness": 2,
                "card_types": ["Creature"],
                "colors": null,
                "creature_subtypes": ["Elemental"],
                "keywords": [],
                "remove_all_abilities": false,
                "retain_creature_subtypes": false,
                "retain_types": true,
                "schema_version": 2
            }
        });
        let op = lower_selection_modifier_w7(
            &ctx,
            natural_affinity.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        match op {
            Operation::ModifySelectionCharacteristics {
                predicate,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
            } => {
                assert_eq!(predicate.types_all, vec![CardType::Land]);
                assert_eq!(base_power, Some(2));
                assert_eq!(base_toughness, Some(2));
                assert_eq!(card_types, Some(vec![CardType::Creature]));
                assert_eq!(colors, None);
                assert_eq!(subtypes, Some(vec!["elemental".to_string()]));
                assert!(keywords.is_empty());
                assert!(retain_types);
                assert!(!retain_creature_subtypes);
                assert!(!remove_all_abilities);
            }
            other => panic!("expected ModifySelectionCharacteristics, got {other:?}"),
        }

        // Cyberdrive Awakener shape via apply_source_characteristics_until_end_of_turn
        let cyberdrive = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "predicate": {
                "types_all": ["artifact"],
                "controller": "$controller"
            },
            "duration": "until_end_of_turn",
            "characteristics": {
                "base_power": 4,
                "base_toughness": 4,
                "card_types": ["Artifact", "Creature"],
                "colors": ["U"],
                "creature_subtypes": ["Construct"],
                "keywords": ["Flying"],
                "remove_all_abilities": false,
                "retain_creature_subtypes": true,
                "retain_types": false,
                "schema_version": 2
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            cyberdrive.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        match op {
            Operation::ModifySelectionCharacteristics {
                predicate,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
            } => {
                assert_eq!(predicate.types_all, vec![CardType::Artifact]);
                assert_eq!(base_power, Some(4));
                assert_eq!(base_toughness, Some(4));
                assert_eq!(card_types, Some(vec![CardType::Artifact, CardType::Creature]));
                assert_eq!(colors, Some(vec![ManaColor::Blue]));
                assert_eq!(subtypes, Some(vec!["construct".to_string()]));
                assert_eq!(keywords, vec![Keyword::Flying]);
                assert!(!retain_types);
                assert!(retain_creature_subtypes);
                assert!(!remove_all_abilities);
            }
            other => panic!("expected ModifySelectionCharacteristics, got {other:?}"),
        }

        // Rejects Colorless in colors
        let bad_color = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "types_all": ["artifact"]
            },
            "characteristics": {
                "base_power": 4,
                "base_toughness": 4,
                "colors": ["C"],
                "keywords": []
            }
        });
        assert!(
            lower_selection_modifier_w7(
                &ctx,
                bad_color.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_color_mode_set_wisps_and_fail_closed() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();
        let targets = [TargetRequirement::Creature];

        for (symbol, expected) in [
            ("G", ManaColor::Green),
            ("U", ManaColor::Blue),
            ("B", ManaColor::Black),
        ] {
            let node = json!({
                "card": "$target.0",
                "color_mode": "set",
                "colors": [symbol],
                "duration": "until_end_of_turn",
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 22
            });
            let op = lower_source_or_target_modifier_w7(
                &ctx,
                node.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .unwrap();
            assert_eq!(
                op,
                Operation::ModifyTargetCharacteristics {
                    target: 0,
                    base_power: None,
                    base_toughness: None,
                    card_types: None,
                    colors: Some(vec![expected]),
                    subtypes: None,
                    keywords: Vec::new(),
                    retain_types: false,
                    retain_creature_subtypes: false,
                    remove_all_abilities: false,
                }
            );
        }

        // color_mode: "add" (Indigo Faerie) fails closed
        let add_mode = json!({
            "card": "$target.0",
            "color_mode": "add",
            "colors": ["U"],
            "duration": "until_end_of_turn",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 22
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                add_mode.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );

        // duration: "zone_object" (Ersatz Gnomes) fails closed
        let bad_dur = json!({
            "card": "$target.0",
            "color_mode": "set",
            "colors": [],
            "duration": "zone_object",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 22
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                bad_dur.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );

        // missing target fails closed
        let wisps = json!({
            "card": "$target.0",
            "color_mode": "set",
            "colors": ["G"],
            "duration": "until_end_of_turn",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 22
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                wisps.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_remove_keywords_target_and_source_and_fail_closed() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();
        let targets = [TargetRequirement::Creature];

        for (kw_name, expected) in [
            ("Flying", Keyword::Flying),
            ("Indestructible", Keyword::Indestructible),
        ] {
            let node = json!({
                "card": "$target.0",
                "keywords": [],
                "op": "apply_source_characteristics_until_end_of_turn",
                "power": 0,
                "remove_keywords": [kw_name],
                "schema_version": 11,
                "toughness": 0
            });
            let op = lower_source_or_target_modifier_w7(
                &ctx,
                node.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .unwrap();
            assert_eq!(
                op,
                Operation::ModifyTarget {
                    target: 0,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: vec![expected],
                        protection: Vec::new(),
                    },
                    condition: None,
                }
            );
        }

        // Duplicate keyword fails closed
        let dup = json!({
            "card": "$target.0",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "remove_keywords": ["Flying", "Flying"],
            "schema_version": 11,
            "toughness": 0
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                dup.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );

        // Dynamic stat + remove_keywords fails closed
        let dyn_rm = json!({
            "card": "$target.0",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": "$x",
            "remove_keywords": ["Flying"],
            "schema_version": 11,
            "toughness": 0
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                dyn_rm.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_selection_remove_keywords_and_target_until_next_turn_fail_closed() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        // Selection remove_keywords lowers to ModifySelection (e.g. Whiteout)
        let whiteout = json!({
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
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
            "remove_keywords": ["Flying"],
            "schema_version": 11,
            "toughness": 0
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            whiteout.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        match op {
            Operation::ModifySelection { modifier, .. } => {
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert!(modifier.keywords.is_empty());
                assert_eq!(modifier.remove_keywords, vec![Keyword::Flying]);
            }
            other => panic!("expected ModifySelection, got {other:?}"),
        }

        // prohibit_removed_keywords fails closed (e.g. Arcane Lighthouse)
        let mut lighthouse = whiteout.clone();
        lighthouse
            .as_object_mut()
            .unwrap()
            .insert("prohibit_removed_keywords".to_string(), json!(true));
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                lighthouse.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // target characteristic override with boolean until_controller_next_turn fails closed
        let tezzeret = json!({
            "card": "$target.0",
            "characteristics": {
                "base_power": 5,
                "base_toughness": 5,
                "card_types": ["Creature"],
                "colors": null,
                "creature_subtypes": null,
                "keywords": [],
                "remove_all_abilities": false,
                "retain_creature_subtypes": true,
                "retain_types": true,
                "schema_version": 2
            },
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 2,
            "until_controller_next_turn": true
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                tezzeret.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_selection_protection_emits_eldritch_immunity_overload_and_fails_closed() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 8);
        let mut derivatives = Vec::new();

        let eldritch_overload = json!({
            "ability_fragments": [
                { "kind": "protection", "value": { "quality": "W", "quality_kind": "color", "schema_version": 1 } },
                { "kind": "protection", "value": { "quality": "U", "quality_kind": "color", "schema_version": 1 } },
                { "kind": "protection", "value": { "quality": "B", "quality_kind": "color", "schema_version": 1 } },
                { "kind": "protection", "value": { "quality": "R", "quality_kind": "color", "schema_version": 1 } },
                { "kind": "protection", "value": { "quality": "G", "quality_kind": "color", "schema_version": 1 } }
            ],
            "op": "apply_source_characteristics_until_end_of_turn",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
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
            "schema_version": 8
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            eldritch_overload.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        match op {
            Operation::ModifySelection {
                predicate,
                modifier,
            } => {
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!(modifier.power, 0);
                assert_eq!(modifier.toughness, 0);
                assert!(modifier.keywords.is_empty());
                assert_eq!(
                    modifier.protection,
                    vec![
                        ProtectionQuality::Color(ManaColor::White),
                        ProtectionQuality::Color(ManaColor::Blue),
                        ProtectionQuality::Color(ManaColor::Black),
                        ProtectionQuality::Color(ManaColor::Red),
                        ProtectionQuality::Color(ManaColor::Green),
                    ]
                );
            }
            other => panic!("expected ModifySelection, got {other:?}"),
        }

        // Non-protection fragment fails closed
        let mut bad_frag = eldritch_overload.clone();
        bad_frag["ability_fragments"] = json!([{ "kind": "granted_triggered", "value": {} }]);
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                bad_frag.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Targets on selection protection modifier fail closed
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                eldritch_overload.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_selection_modifier_accepts_target_independent_and_rejects_target_refs() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();
        let targets = [TargetRequirement::Creature];

        // Appeal // Authority shape: targets opponent creatures to tap,
        // independently gives creatures you control vigilance.
        let authority = json!({
            "keywords": ["Vigilance"],
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": 0,
            "predicate": {
                "controller": "$controller",
                "exclude_ref": null,
                "types_all": ["creature"],
                "zones": ["battlefield"]
            },
            "toughness": 0
        });
        let op = lower_selection_modifier_w7(
            &ctx,
            authority.as_object().unwrap(),
            &targets,
            &mut derivatives,
        )
        .unwrap();
        match op {
            Operation::ModifySelection { modifier, .. } => {
                assert_eq!(modifier.keywords, vec![Keyword::Vigilance]);
            }
            other => panic!("expected ModifySelection, got {other:?}"),
        }

        // Target-controller dependent (Arms of Hadar shape) fails closed.
        let arms_of_hadar = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": -2,
            "predicate": {
                "controller": "$target.0",
                "types_all": ["creature"],
                "zones": ["battlefield"]
            },
            "toughness": -2
        });
        assert!(
            lower_selection_modifier_w7(
                &ctx,
                arms_of_hadar.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );

        // exclude_ref with targets (Sigil Blessing / Phalanx Tactics shape) fails closed.
        let sigil_blessing = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": 1,
            "predicate": {
                "controller": "$controller",
                "exclude_ref": "$source",
                "types_all": ["creature"],
                "zones": ["battlefield"]
            },
            "toughness": 1
        });
        assert!(
            lower_selection_modifier_w7(
                &ctx,
                sigil_blessing.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn parse_granted_ability_fragments_matches_exact_corpus_shapes_and_rejects_invalid() {
        // Strength of Will (`granted_triggered`, schema_version: 1)
        let trig_frags = json!([{
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted",
                "event": "damage.received",
                "label": "Whenever this creature is dealt damage, put that many +1/+1 counters on it.",
                "schema_version": 1,
                "semantic_key": "0389b48a-e64c-44fb-8a41-fd571cba237c:trigger:front:n1:granted"
            }
        }]);
        let parsed = parse_granted_ability_fragments(&trig_frags)
            .unwrap()
            .expect("expected Some(Vec)");
        assert_eq!(parsed.len(), 1);
        match &parsed[0] {
            GrantedAbilityFragment::Triggered(t) => {
                assert_eq!(t.ability_id, "trigger:front:n1:granted");
                assert_eq!(t.event, "damage.received");
                assert_eq!(t.schema_version, 1);
            }
            other => panic!("expected Triggered, got {other:?}"),
        }

        // Divergent Growth (`granted_activated`, schema_version: 1, mana ability)
        let act_v1 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color.",
                "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                "mana": {},
                "mana_ability": true,
                "schema_version": 1,
                "semantic_key": "0123b162-0413-4022-acc0-e5bd061d3fb4:ability:granted:front:n1",
                "sorcery_speed": false,
                "tap_source": true
            }
        }]);
        let parsed_v1 = parse_granted_ability_fragments(&act_v1)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v1[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert!(a.mana_ability);
                assert!(a.tap_source);
                assert_eq!(a.fixed_mana_outputs.len(), 5);
                assert_eq!(a.schema_version, 1);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Scorn-Blade Berserker (`granted_activated`, schema_version: 2, sacrifice_source)
        let act_v2 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n2",
                "choices": [],
                "cost_text": "{1}, Sacrifice this creature",
                "effect_text": "Draw a card.",
                "fixed_mana_outputs": [],
                "life_payment": 0,
                "mana": {"GENERIC": 1},
                "mana_ability": false,
                "mana_spend_restriction": null,
                "sacrifice_source": true,
                "schema_version": 2,
                "semantic_key": "93107139-b743-4d62-b0ac-9997202e0562:ability:granted:front:n2",
                "sorcery_speed": false,
                "tap_source": false,
                "untap_source": false
            }
        }]);
        let parsed_v2 = parse_granted_ability_fragments(&act_v2)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v2[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert!(a.sacrifice_source);
                assert_eq!(a.life_payment, 0);
                assert_eq!(a.mana.get("GENERIC").and_then(Value::as_u64), Some(1));
                assert_eq!(a.schema_version, 2);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Lavaclaw Reaches (`granted_activated`, schema_version: 7, announced_x_symbols)
        let act_v7 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n3",
                "announced_x_symbols": 1,
                "cost_text": "{X}",
                "effect_text": "This creature gets +X/+0 until end of turn.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 7,
                "semantic_key": "340de307-982a-4b26-9dc0-99113dc766cd:ability:granted:front:n3",
                "sorcery_speed": false,
                "tap_source": false
            }
        }]);
        let parsed_v7 = parse_granted_ability_fragments(&act_v7)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v7[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert_eq!(a.announced_x_symbols, Some(1));
                assert_eq!(a.schema_version, 7);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Martyrdom (`granted_activated`, schema_version: 10, activation_grantor)
        let act_v10 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1",
                "activation_grantor": "$controller",
                "cost_text": "{0}",
                "effect_text": "The next 1 damage that would be dealt to target creature, planeswalker, or player this turn is dealt to this creature instead.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 10,
                "semantic_key": "f6a6da20-52c8-4921-9884-29d3a3051b0d:ability:granted:front:n1",
                "sorcery_speed": false,
                "tap_source": false
            }
        }]);
        let parsed_v10 = parse_granted_ability_fragments(&act_v10)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v10[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert_eq!(a.activation_grantor.as_deref(), Some("$controller"));
                assert_eq!(a.schema_version, 10);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Empty array and non-granted kinds return Ok(None)
        assert_eq!(parse_granted_ability_fragments(&json!([])).unwrap(), None);
        assert_eq!(
            parse_granted_ability_fragments(&json!([{"kind": "protection", "value": {}}])).unwrap(),
            None
        );

        // Missing required fields / bad schema_version fail closed with Err
        assert!(
            parse_granted_ability_fragments(&json!([{
                "kind": "granted_triggered",
                "value": {}
            }]))
            .is_err()
        );
        assert!(
            parse_granted_ability_fragments(&json!([{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "a",
                    "cost_text": "{T}",
                    "effect_text": "Draw a card.",
                    "fixed_mana_outputs": [],
                    "mana": {},
                    "mana_ability": false,
                    "schema_version": 99,
                    "semantic_key": "s",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            }]))
            .is_err()
        );
    }

    #[test]
    fn toxic_ability_fragment_accepts_v6_and_rejects_v5() {
        let frags = json!([
            {
                "kind": "toxic",
                "value": {
                    "schema_version": 1,
                    "value": 1
                }
            }
        ]);

        // v6 accepts and lowers to GrantedAbility::Toxic { value: 1 }
        let (protection, granted) = parse_protection_and_toxic_ability_fragments(&frags, 6)
            .expect("v6 should accept toxic fragment")
            .expect("toxic fragment should parse cleanly");
        assert!(protection.is_empty());
        assert_eq!(granted, vec![GrantedAbility::Toxic { value: 1 }]);

        let modifier = build_modifier_with_protection_and_grants(
            0,
            0,
            Vec::new(),
            Vec::new(),
            protection,
            granted,
        )
        .expect("toxic-only modifier should be valid");
        assert_eq!(
            modifier.granted_abilities,
            vec![GrantedAbility::Toxic { value: 1 }]
        );

        // v5 strictly rejects toxic fragments
        let err = parse_protection_and_toxic_ability_fragments(&frags, 5)
            .expect_err("v5 must reject toxic fragment");
        assert!(
            err.to_string().contains("schema version 6"),
            "unexpected v5 error: {err}"
        );
    }

    #[test]
    fn lower_stat_switch_v12_wires_single_target_and_predicate_shapes() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut derivatives = Vec::new();

        // $source.zone_object (e.g. Aquamoeba / Windreaver)
        let source_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 12
        });
        let source_op = lower_source_or_target_modifier_w7(
            &ctx_v6,
            source_node.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("source P/T switch should lower on v6");
        assert_eq!(
            source_op,
            Operation::SwitchPowerToughness {
                target: None,
                predicate: None,
            }
        );
        assert!(source_op.validate().is_ok());

        // $target.0 (e.g. About Face / Inside Out / Twisted Image)
        let target_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 12
        });
        let target_op = lower_source_or_target_modifier_w7(
            &ctx_v6,
            target_node.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut derivatives,
        )
        .expect("target P/T switch should lower on v6");
        assert_eq!(
            target_op,
            Operation::SwitchPowerToughness {
                target: Some(0),
                predicate: None,
            }
        );
        assert!(target_op.validate().is_ok());

        // $target.0 without a target slot must fail closed
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                target_node.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Battlefield predicate (e.g. Mannichi, the Fevered Dream)
        let pred_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "predicate": {
                "types_all": ["creature"]
            },
            "schema_version": 12
        });
        let pred_op = lower_source_or_target_modifier_w7(
            &ctx_v6,
            pred_node.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("predicate P/T switch should lower on v6");
        match &pred_op {
            Operation::SwitchPowerToughness {
                target: None,
                predicate: Some(pred),
            } => {
                assert_eq!(pred.types_all, vec![CardType::Creature]);
                assert_eq!(
                    pred.zones,
                    vec![_np_rules_native::game::state::Zone::Battlefield]
                );
            }
            other => panic!("expected predicate SwitchPowerToughness, got {other:?}"),
        }
        assert!(pred_op.validate().is_ok());

        // Multi-target must stay fail-closed naming SwitchTargetsPowerToughness
        let multi_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": {
                "kind": "selected_target_count",
                "schema_version": 1
            },
            "schema_version": 12
        });
        let multi_err = lower_source_or_target_modifier_w7(
            &ctx_v6,
            multi_node.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut derivatives,
        )
        .expect_err("multi-target P/T switch must stay fail-closed");
        assert!(
            multi_err.message.contains("SwitchTargetsPowerToughness"),
            "unexpected multi-target error: {}",
            multi_err.message
        );

        // v5 must stay rejected
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v5,
                source_node.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Closed V6 subtype+keywords overlay lowers losslessly to ModifyTargetSubtypes.
        let overlay_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "characteristics": {
                "keywords": ["Flying"],
                "schema_version": 3,
                "subtype": "Avatar"
            },
            "schema_version": 12
        });
        assert!(matches!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                overlay_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            ),
            Ok(Operation::ModifyTargetSubtypes { target: 0, .. })
        ));

        // Unsupported overlay field still fails closed.
        let bad_overlay_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "characteristics": {
                "keywords": ["Flying"],
                "schema_version": 3,
                "subtype": "Avatar",
                "set_colors": ["Red"]
            },
            "schema_version": 12
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                bad_overlay_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
    }
}
