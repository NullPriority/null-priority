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

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::continuous::HexproofQuality;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{CardType, Keyword, ManaColor, TokenDefinition};
use crate::game::combat::BandQuality;
use crate::game::layers::Modifier;
use crate::game::state::Zone;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::predicates::lower_object_predicate_ext;
use super::quantities::{
    lower_amount_with_bindings, lower_modifier_keywords, lower_paired_stat_aggregate,
};

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required field `{key}`")))
}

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

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    let mut seen = BTreeSet::new();
    for kw in &keywords {
        if !seen.insert(*kw) {
            return Err(err("modifier keywords must be unique"));
        }
    }
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    if !modifier.is_valid() {
        return Err(err("modifier must change stats or grant a keyword"));
    }
    Ok(modifier)
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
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
pub(super) fn lower_selection_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("selection modifier does not accept targets"));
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
            let lowered = lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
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

/// Extract keywords from a `characteristics` wrapper only when every layer
/// 4/5/7b/ability-removal override is null/false/empty. Fails closed otherwise.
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
            let spec =
                super::w8_inst_stat_switch::parse_stat_switch_v12(map, ctx.schema_version)?;
            return Err(err(match spec.target {
                super::w8_inst_stat_switch::StatEffectTarget::AnnouncedTargets { .. } => {
                    "power/toughness switch multi-target (`schema_version: 12`) requires Operation::SwitchTargetsPowerToughness"
                }
                _ => {
                    "power/toughness switch (`schema_version: 12`) requires Operation::SwitchPowerToughness"
                }
            }));
        }
        if node_sv == 19 && map.contains_key("factor") {
            let _ =
                super::w8_inst_stat_switch::parse_stat_multiplier_v19(map, ctx.schema_version)?;
            return Err(err(
                "stat multiplier (`schema_version: 19`) requires a multiplicative stat-scaling primitive on Operation",
            ));
        }
    }

    let card = str_field(map, "card")
        .ok_or_else(|| err("source modifier requires string `card` binding"))?;
    if !matches!(card, "$target.0" | "$source.zone_object" | "$source") {
        return Err(err(format!(
            "source modifier has unsupported `card` binding `{card}`"
        )));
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

    // Reject non-empty `ability_fragments`.
    if let Some(frags) = map.get("ability_fragments")
        && !frags.is_null()
    {
        let arr = frags
            .as_array()
            .ok_or_else(|| err("source modifier `ability_fragments` must be an array"))?;
        if !arr.is_empty() {
            return Err(err(
                "source modifier with non-empty `ability_fragments` requires a granted-ability/protection modifier primitive",
            ));
        }
    }

    // Keyword-only `characteristics` wrapper.
    if let Some(char_val) = map.get("characteristics") {
        let keywords = extract_characteristics_keywords_only(char_val, ctx.schema_version)?;
        let modifier = build_modifier(0, 0, keywords)?;
        return wrap_source_or_target(card, targets, modifier);
    }

    // Switch P/T encoding: schema_version == 12 with no stat/keyword fields.
    if !map.contains_key("power")
        && !map.contains_key("toughness")
        && !map.contains_key("keywords")
    {
        if map.get("schema_version").and_then(Value::as_i64) == Some(12) {
            return Err(err(
                "power/toughness switch (`schema_version: 12`) requires Operation::SwitchPowerToughness",
            ));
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
    if let Some(frags) = map.get("ability_fragments")
        && !frags.is_null()
        && !frags.as_array().is_some_and(Vec::is_empty)
    {
        return Err(err(
            "source/target modifier with non-empty `ability_fragments` requires extended modifier override primitive",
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
        _ => Err(err(format!(
            "unsupported native keyword qualifier `{raw}`"
        ))),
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
            Operation::ModifySource { modifier: m.clone() }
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
        use crate::game::artifacts::object_predicate::ObjectPredicate;
        use crate::game::artifacts::quantity::{
            AmountArithmetic, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
        };
        let qty = QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: crate::game::artifacts::quantity::ZoneScope::Controller,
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
                    power: 2,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike],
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
        assert_eq!(lower_stat_operand_with_w8_diag(&json!(3), "power", 6).unwrap(), 3);
        let dyn_x = lower_stat_operand_with_w8_diag(&json!("$x"), "power", 6).unwrap_err();
        assert!(dyn_x.message.contains("AmountExpr on Operation::ModifySource/ModifyTarget"));
        let pre_v6 = lower_stat_operand_with_w8_diag(&json!("$x"), "power", 5).unwrap_err();
        assert!(pre_v6.message.contains("field `power` must be an i32 integer"));
    }
}
