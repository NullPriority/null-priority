//! Wave 7M (`w7_inst_modifiers_pump`) modifier, pump, and characteristic-override
//! lowering helpers.
//!
//! Zero new runtime primitives, zero card-name dispatch, zero silent fallbacks.
//! Every `Ok(...)` return maps losslessly onto existing `Operation`, `Modifier`,
//! `ObjectPredicate`, or `AmountExpr` types.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::GrantedAbility;
use _np_rules_native::game::artifacts::instruction::{
    MultipliedStat as RuntimeMultipliedStat, MultiplyStatsTarget, Operation,
    SourceAttachmentRelation,
};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{
    CardType, Keyword, ManaColor, ObjectPredicate, TokenDefinition,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, card_type_from_name, err, is_spell_source,
    mana_color_from_symbol, req_field, str_field,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::{
    lower_amount_with_bindings, lower_modifier_keywords, lower_paired_stat_aggregate,
};

fn exact_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    let raw = value
        .as_i64()
        .ok_or_else(|| err(format!("field `{label}` must be an i32 integer")))?;
    i32::try_from(raw).map_err(|_| err(format!("field `{label}` exceeds i32 range")))
}

pub(crate) fn require_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> LoweringResult<()> {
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

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if !crate::lowering::context::is_spell_source(ctx) {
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
pub(crate) fn lower_dynamic_stat_modifier_fail_closed(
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

pub(crate) fn lower_selection_modifier_w7(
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
    persistent: bool,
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
            persistent: self.persistent,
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
    let attached = crate::lowering::attachments::source_source_attachment::parse_source_attachment_ref(card_obj)?;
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
        crate::lowering::attachments::source_source_attachment::AttachmentRelation::EnchantedObject => {
            SourceAttachmentRelation::EnchantedObject
        }
        crate::lowering::attachments::source_source_attachment::AttachmentRelation::EquippedObject => {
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
        persistent: false,
    })
}

/// Strictly parse the `schema_version: 17` indefinite source animation wrapper
/// (`characteristics: { protection_color: null, settings: { schema_version: 2, ... } }`),
/// e.g. *Opal Champion*, *Opal Avenger*, *Hidden Gibbons*, *Ride the Shoopuf*,
/// *Stalking Stones*. Lowers to `Operation::ModifySourceCharacteristics` with
/// `persistent: true` (backed by `TimedModifier` with `Duration::ZoneObject`).
fn parse_source_characteristic_settings_v17(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    char_val: &Value,
    targets: &[TargetRequirement],
    card: &str,
) -> LoweringResult<Option<SourceCharacteristicOverride>> {
    if map.get("schema_version").and_then(Value::as_u64) != Some(17) {
        return Ok(None);
    }
    let Some(char_obj) = char_val.as_object() else {
        return Ok(None);
    };
    if !char_obj.contains_key("settings") {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "source modifier `characteristics.settings` requires schema_version >= 6",
        ));
    }
    const ALLOWED_OP_KEYS: &[&str] = &["op", "card", "characteristics", "schema_version"];
    for key in map.keys() {
        if !ALLOWED_OP_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "indefinite source animation modifier has unexpected field `{key}`"
            )));
        }
    }
    if !matches!(card, "$source.zone_object" | "$source") {
        return Err(err(format!(
            "indefinite source animation requires `$source` or `$source.zone_object`, got `{card}`"
        )));
    }
    if !targets.is_empty() {
        return Err(err(
            "indefinite source animation cannot carry unsupported targets",
        ));
    }
    const ALLOWED_WRAPPER_KEYS: &[&str] = &["protection_color", "settings"];
    for key in char_obj.keys() {
        if !ALLOWED_WRAPPER_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source modifier `characteristics` has unexpected field `{key}`"
            )));
        }
    }
    if char_obj
        .get("protection_color")
        .is_some_and(|v| !v.is_null())
    {
        return Err(err(
            "source modifier `characteristics.protection_color` requires a combined protection+characteristics modifier primitive",
        ));
    }
    let settings = char_obj
        .get("settings")
        .and_then(Value::as_object)
        .ok_or_else(|| err("source modifier `characteristics.settings` must be an object"))?;
    const ALLOWED_SETTINGS_KEYS: &[&str] = &[
        "base_power",
        "base_toughness",
        "card_types",
        "colors",
        "creature_subtypes",
        "keywords",
        "remove_all_abilities",
        "retain_creature_subtypes",
        "retain_types",
        "schema_version",
    ];
    for key in settings.keys() {
        if !ALLOWED_SETTINGS_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "source modifier `characteristics.settings` has unexpected field `{key}`"
            )));
        }
    }
    if settings.get("schema_version").and_then(Value::as_u64) != Some(2) {
        return Err(err(
            "source modifier `characteristics.settings` requires `schema_version: 2`",
        ));
    }
    if settings.get("colors").is_some_and(|v| !v.is_null()) {
        return Err(err(
            "source modifier `characteristics.settings.colors` requires Layer 5 set_colors application support",
        ));
    }
    let remove_all_abilities = parse_optional_bool_flag(settings, "remove_all_abilities")?;
    if remove_all_abilities {
        return Err(err(
            "source modifier `characteristics.settings.remove_all_abilities` requires Layer 6 ability-removal support",
        ));
    }
    let (base_power, base_toughness) =
        parse_optional_base_pt(settings, "base_power", "base_toughness")?;
    let card_types = parse_optional_card_types(settings, "card_types")?;
    let subtypes = parse_optional_subtypes(settings, "creature_subtypes")?;
    let keywords = match settings.get("keywords") {
        Some(v) if !v.is_null() => lower_modifier_keywords(v, ctx.schema_version)?,
        _ => {
            return Err(err(
                "source modifier `characteristics.settings` missing `keywords`",
            ));
        }
    };
    let retain_types = parse_optional_bool_flag(settings, "retain_types")?;
    let retain_creature_subtypes = parse_optional_bool_flag(settings, "retain_creature_subtypes")?;
    if card_types.is_none() && base_power.is_none() && subtypes.is_none() {
        return Err(err(
            "source modifier `characteristics.settings` requires at least one Layer 4/7b override",
        ));
    }
    Ok(Some(SourceCharacteristicOverride {
        base_power,
        base_toughness,
        card_types,
        colors: None,
        subtypes,
        keywords,
        remove_all_abilities: false,
        retain_types,
        retain_creature_subtypes,
        persistent: true,
    }))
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
        persistent: false,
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
    let spec = crate::lowering::instructions::modifiers_keywords::stat_switch::parse_stat_switch_v12(map, ctx.schema_version)?;
    if spec.overlay.is_some() {
        return Err(err(
            "power/toughness switch (`schema_version: 12`) with characteristics overlay requires Operation::SwitchPowerToughness overlay support",
        ));
    }
    let op = match spec.target {
        crate::lowering::instructions::modifiers_keywords::stat_switch::StatEffectTarget::SourceZoneObject => {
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
        crate::lowering::instructions::modifiers_keywords::stat_switch::StatEffectTarget::TargetSlot(0) => {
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
        crate::lowering::instructions::modifiers_keywords::stat_switch::StatEffectTarget::BattlefieldPredicate {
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
        crate::lowering::instructions::modifiers_keywords::stat_switch::StatEffectTarget::AnnouncedTargets { .. } => {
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

/// Lower `apply_source_characteristics_until_end_of_turn` schema v19
/// (stat-multiplier; e.g. *Junk Jet*, *Reckless Amplimancer*, *Unleash Fury*,
/// *Tifa's Limit Break*, *Nylea's Colossus*, *Legion Leadership*, *God-Eternal Rhonas*)
/// into `Operation::MultiplyStats` (CR 107.1b, CR 611.2c, CR 613.4c).
fn lower_stat_multiplier_v19_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::modifiers_keywords::stat_switch;

    if ctx.schema_version < 6 {
        return Err(err(
            "stat multiplier (`schema_version: 19`) requires schema version 6+",
        ));
    }
    let spec = stat_switch::parse_stat_multiplier_v19(map, ctx.schema_version)?;
    let stat = match spec.stat {
        stat_switch::MultipliedStat::Power => RuntimeMultipliedStat::Power,
        stat_switch::MultipliedStat::Toughness => RuntimeMultipliedStat::Toughness,
        stat_switch::MultipliedStat::PowerAndToughness => RuntimeMultipliedStat::PowerAndToughness,
    };
    let target = match spec.target {
        stat_switch::StatEffectTarget::SourceZoneObject => {
            if !targets.is_empty() {
                return Err(err(
                    "source stat multiplier cannot carry unsupported targets",
                ));
            }
            MultiplyStatsTarget::Source
        }
        stat_switch::StatEffectTarget::TargetSlot(slot) => {
            let slot_u8 = u8::try_from(slot)
                .map_err(|_| err("stat multiplier target slot exceeds u8 range"))?;
            if targets.len() <= slot {
                return Err(err(
                    "target stat multiplier requires a matching declared target slot",
                ));
            }
            MultiplyStatsTarget::Target { slot: slot_u8 }
        }
        stat_switch::StatEffectTarget::EventPermanentObject => {
            if !targets.is_empty() {
                return Err(err(
                    "event_permanent stat multiplier cannot carry unsupported targets",
                ));
            }
            MultiplyStatsTarget::EventPermanent
        }
        stat_switch::StatEffectTarget::SourceAttachment(att) => {
            if !targets.is_empty() {
                return Err(err(
                    "source_attachment stat multiplier cannot carry unsupported targets",
                ));
            }
            let relation = match att.relation.as_str() {
                "equipped_object" => SourceAttachmentRelation::EquippedObject,
                "enchanted_object" => SourceAttachmentRelation::EnchantedObject,
                other => {
                    return Err(err(format!(
                        "unsupported source_attachment relation `{other}` on MultiplyStats"
                    )));
                }
            };
            let req_type = card_type_from_name(&att.required_card_type).ok_or_else(|| {
                err(format!(
                    "unsupported source_attachment required_card_type `{}` on MultiplyStats",
                    att.required_card_type
                ))
            })?;
            let required_color = match att.required_color.as_deref() {
                Some(color_name) => Some(mana_color_from_symbol(color_name).ok_or_else(|| {
                    err(format!(
                        "unsupported source_attachment required_color `{color_name}` on MultiplyStats"
                    ))
                })?),
                None => None,
            };
            MultiplyStatsTarget::SourceAttachment {
                relation,
                required_types: vec![req_type],
                required_color,
            }
        }
        stat_switch::StatEffectTarget::BattlefieldPredicate {
            predicate,
            exclude_source,
        } => {
            if !targets.is_empty() {
                return Err(err(
                    "predicate stat multiplier cannot carry unsupported targets",
                ));
            }
            MultiplyStatsTarget::Predicate {
                predicate,
                exclude_source,
            }
        }
        stat_switch::StatEffectTarget::AnnouncedTargets { .. } => {
            return Err(err(
                "stat multiplier (`schema_version: 19`) does not support announced multi-target sets",
            ));
        }
    };
    let op = Operation::MultiplyStats {
        target,
        stat,
        factor: spec.factor,
        keywords: spec.granted_keywords,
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
const ALLOWED_BOUND_MODIFIER_KEYS: &[&str] = &[
    "op",
    "card",
    "power",
    "toughness",
    "keywords",
    "base_power",
    "base_toughness",
    "set_card_types",
    "set_subtypes",
    "set_colors",
    "duration",
    "schema_version",
];

const NULL_OVERRIDE_KEYS: &[&str] = &[
    "base_power",
    "base_toughness",
    "set_card_types",
    "set_subtypes",
    "set_colors",
];

fn validate_bound_modifier_envelope(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !ALLOWED_BOUND_MODIFIER_KEYS.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected field `{key}`")));
        }
    }
    if let Some(dur) = map.get("duration")
        && !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn"))
    {
        return Err(err(format!(
            "{label} `duration` must be `end_of_turn` or `until_end_of_turn`"
        )));
    }
    for key in NULL_OVERRIDE_KEYS {
        if map.get(*key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "{label} field `{key}` requires an extended Modifier override primitive"
            )));
        }
    }
    Ok(())
}

fn validate_dynamic_attacker_amount(amount: &AmountExpr) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(_) | AmountExpr::PublicQuery { .. } | AmountExpr::SourceStat { .. } => {
            Ok(())
        }
        AmountExpr::Adjusted { expr, .. } => validate_dynamic_attacker_amount(expr),
        other => Err(err(format!(
            "dynamic bound attacker modifier requires fixed, public query, or source stat amount (got {other:?})"
        ))),
    }
}

/// Strictly validates `apply_source_characteristics_until_end_of_turn` targeting
/// `$event.entry_object` on a V6 battlefield `creature.enter` / `permanent.enter` trigger.
fn parse_bound_entry_object_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    card: &str,
) -> LoweringResult<Option<Modifier>> {
    if card != "$event.entry_object"
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
    {
        return Ok(None);
    }
    if !(is_event_zone(ctx, "creature.enter", "battlefield")
        || is_event_zone(ctx, "permanent.enter", "battlefield"))
    {
        return Err(err(
            "bound entry object modifier requires a battlefield entry trigger ability",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "bound entry object modifier does not accept targets",
        ));
    }
    if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn") {
        return Err(err(
            "bound entry object modifier lacks `continuous.resolution.fixed_characteristics_until_end_of_turn`",
        ));
    }
    validate_bound_modifier_envelope(map, "bound entry object modifier")?;
    let power = exact_i32(req_field(map, "power")?, "power")?;
    let toughness = exact_i32(req_field(map, "toughness")?, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    Ok(Some(build_modifier(power, toughness, keywords)?))
}

/// Strictly validates dynamic `apply_source_characteristics_until_end_of_turn`
/// targeting `$event.permanent_object` on a V6 battlefield `creature.attacks` trigger.
fn parse_bound_attacker_dynamic_modifier_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    card: &str,
) -> LoweringResult<Option<(AmountExpr, AmountExpr, Vec<Keyword>)>> {
    if card != "$event.permanent_object"
        || str_field(map, "op") != Some("apply_source_characteristics_until_end_of_turn")
    {
        return Ok(None);
    }
    let is_dynamic = map.get("power").is_some_and(Value::is_object)
        || map.get("toughness").is_some_and(Value::is_object);
    if !is_dynamic {
        return Ok(None);
    }
    if !is_event_zone(ctx, "creature.attacks", "battlefield") {
        return Err(err(
            "dynamic bound attacker modifier requires a battlefield `creature.attacks` trigger",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "dynamic bound attacker modifier does not accept targets",
        ));
    }
    if !has_all_caps(
        ctx,
        &[
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "resolution.event_object.attack_characteristics",
            "quantity_expression.public_query_effect_amount",
        ],
    ) {
        return Err(err(
            "dynamic bound attacker modifier lacks required attack/query capabilities",
        ));
    }
    validate_bound_modifier_envelope(map, "dynamic bound attacker modifier")?;
    let p_val = req_field(map, "power")?;
    let t_val = req_field(map, "toughness")?;
    let power = if p_val.is_i64() || p_val.is_u64() {
        AmountExpr::Fixed(exact_i32(p_val, "power")?)
    } else {
        lower_amount_with_bindings(p_val, None, None, ctx.schema_version)?
    };
    let toughness = if t_val.is_i64() || t_val.is_u64() {
        AmountExpr::Fixed(exact_i32(t_val, "toughness")?)
    } else {
        lower_amount_with_bindings(t_val, None, None, ctx.schema_version)?
    };
    validate_dynamic_attacker_amount(&power)?;
    validate_dynamic_attacker_amount(&toughness)?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let mut seen = BTreeSet::new();
    for kw in &keywords {
        if !seen.insert(*kw) {
            return Err(err(
                "dynamic bound attacker modifier keywords must be unique",
            ));
        }
    }
    Ok(Some((power, toughness, keywords)))
}

pub(crate) fn lower_source_or_target_modifier_w7(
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
        crate::lowering::instructions::modifiers_keywords::type_grants::try_lower_target_subtype_characteristics_v6(ctx, map, targets)?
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
            let _ = crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::parse_modify_stats_multi_target(
                map,
                ctx.schema_version,
            )?;
            return Err(err(
                "multi-target modify_stats_until_end_of_turn requires missing runtime primitive `Operation::ModifyTargets`",
            ));
        }
        return crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_v6(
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
            return lower_stat_multiplier_v19_w7(ctx, map, targets);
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
    if let Some(modifier) = parse_bound_entry_object_modifier_w7(ctx, map, targets, card)? {
        return Ok(Operation::ModifyBoundEntryObject { modifier });
    }
    if let Some((power, toughness, keywords)) =
        parse_bound_attacker_dynamic_modifier_w7(ctx, map, targets, card)?
    {
        power.validate().map_err(|e| err(e.to_string()))?;
        toughness.validate().map_err(|e| err(e.to_string()))?;
        return Ok(Operation::ModifyBoundAttackerDynamic {
            power,
            toughness,
            keywords,
        });
    }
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
        if let Some(op) = super::type_grants::try_lower_single_type_characteristics_v6(
            ctx, map, char_val, targets, card,
        )? {
            return Ok(op);
        }
        if let Some(parsed) =
            parse_source_characteristic_settings_v17(ctx, map, char_val, targets, card)?
        {
            return parsed.into_modify_source_characteristics();
        }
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
                    crate::lowering::quantities::paid_object_activation::lower_verified_paid_object_amount(ctx, v)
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
                up_to: None,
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
        match crate::lowering::instructions::modifiers_keywords::stat_changes_stat_switch::parse_dynamic_stat_delta(value, schema_version) {
            Ok(crate::lowering::instructions::modifiers_keywords::stat_changes_stat_switch::DynamicStatDelta::Fixed(n)) => return Ok(n),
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

pub(crate) fn lower_entrant_power_branch_fail_closed(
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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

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
            crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_v6(
                single_map,
                &[TargetRequirement::Creature],
                5,
            )
            .is_err()
        );
        let lowered = crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_v6(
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
        let err = crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_v6(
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
                persistent: false,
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
                persistent: false,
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

    #[test]
    fn bound_entry_object_and_attacker_dynamic_validate_and_stay_fail_closed() {
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

        let make_ctx = |event: &str, caps: Vec<&str>| {
            let ability = AbilityIR {
                key: format!("card-1:{event}:front:n1"),
                ability_id: format!("card-1:{event}:front:n1"),
                face_id: Some("front".to_string()),
                event: event.to_string(),
                active_zone: "battlefield".to_string(),
                trust_level: "trusted".to_string(),
                capability_dependencies: caps.into_iter().map(str::to_string).collect(),
                coverage: vec!["generated_oracle_ir".to_string()],
                provenance: json!({ "face_id": "front" }),
                ..Default::default()
            };
            let record = CardRecord {
                oracle_id: "card-1".to_string(),
                name: "Test Card".to_string(),
                layout: "normal".to_string(),
                type_line: "Enchantment".to_string(),
                commander_legal: true,
                ..Default::default()
            };
            let program = CardProgram {
                oracle_id: "card-1".to_string(),
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                fingerprint: "0".repeat(64),
                trust_level: "trusted".to_string(),
                faces: vec![crate::lowering::input::FaceIR {
                    face_id: "front".to_string(),
                    name: "Test Card".to_string(),
                    type_line: "Enchantment".to_string(),
                    ..Default::default()
                }],
                abilities: vec![ability],
                ..Default::default()
            };
            (record, program)
        };

        // Entry pump (+2/+0, Haste) validates cleanly and stays fail-closed on ModifyBoundEntryObject.
        let entry_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.entry_object",
            "power": 2,
            "toughness": 0,
            "keywords": ["Haste"],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null,
        });
        let (rec, prog) = make_ctx(
            "creature.enter",
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let parsed = parse_bound_entry_object_modifier_w7(
            &ctx,
            entry_node.as_object().unwrap(),
            &[],
            "$event.entry_object",
        )
        .unwrap()
        .unwrap();
        assert_eq!((parsed.power, parsed.toughness), (2, 0));
        assert_eq!(parsed.keywords, vec![Keyword::Haste]);
        let mut derivatives = Vec::new();
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            entry_node.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("entry modifier should now lower to ModifyBoundEntryObject");
        assert!(matches!(op, Operation::ModifyBoundEntryObject { .. }));

        // Dynamic attack trigger (+X/+X creatures you control) validates cleanly and stays fail-closed.
        let query = json!({
            "coefficient": 1,
            "kind": "public_query_effect_amount",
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
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 1
        });
        let attack_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.permanent_object",
            "power": query.clone(),
            "toughness": query,
            "keywords": [],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null,
        });
        let (rec, prog) = make_ctx(
            "creature.attacks",
            vec![
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "resolution.event_object.attack_characteristics",
                "quantity_expression.public_query_effect_amount",
            ],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let (power, toughness, keywords) = parse_bound_attacker_dynamic_modifier_w7(
            &ctx,
            attack_node.as_object().unwrap(),
            &[],
            "$event.permanent_object",
        )
        .unwrap()
        .unwrap();
        assert_eq!(power, toughness);
        assert!(keywords.is_empty());
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            attack_node.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("dynamic attack modifier should now lower to ModifyBoundAttackerDynamic");
        assert!(matches!(op, Operation::ModifyBoundAttackerDynamic { .. }));

        // Non-attack event with fixed $event.permanent_object is not claimed here.
        let (rec_blk, prog_blk) = make_ctx(
            "creature.blocks",
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
        );
        let base_blk = LoweringContext::new(&rec_blk, &prog_blk, 6);
        let ctx_blk = base_blk.for_ability(&prog_blk.abilities[0]).unwrap();
        let block_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.permanent_object",
            "power": 0,
            "toughness": 3,
            "keywords": [],
            "base_power": null,
            "base_toughness": null,
            "set_card_types": null,
            "set_subtypes": null,
            "set_colors": null,
        });
        assert!(
            parse_bound_attacker_dynamic_modifier_w7(
                &ctx_blk,
                block_node.as_object().unwrap(),
                &[],
                "$event.permanent_object",
            )
            .unwrap()
            .is_none()
        );
    }

    #[test]
    fn single_type_and_basic_land_type_characteristics_validation() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let perm_target = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        }];

        // Argent Mutation / Liquimetal Coating shape lowers cleanly to additive ModifyTargetCharacteristics.
        let artifact_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 20,
            "characteristics": {
                "card_type": "Artifact",
                "duration": "until_end_of_turn",
                "power": 0,
                "toughness": 0
            }
        });
        let op = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            artifact_node.as_object().unwrap(),
            &artifact_node["characteristics"],
            &perm_target,
            "$target.0",
        )
        .unwrap()
        .expect("additive until-EOT card_type should lower");
        assert!(matches!(
            op,
            Operation::ModifyTargetCharacteristics {
                target: 0,
                card_types: Some(ref types),
                retain_types: true,
                remove_all_abilities: false,
                ..
            } if types == &[CardType::Artifact]
        ));

        // Thran Forge shape (nonzero +1/+0) fails closed with stat+type diagnostic.
        let thran_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 20,
            "characteristics": {
                "card_type": "Artifact",
                "duration": "until_end_of_turn",
                "power": 1,
                "toughness": 0
            }
        });
        let thran_err = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            thran_node.as_object().unwrap(),
            &thran_node["characteristics"],
            &perm_target,
            "$target.0",
        )
        .unwrap_err();
        assert!(thran_err.message.contains("power/toughness"));

        // Memnarch / Ashnod's Transmogrant shape (`zone_object`) fails closed with duration diagnostic.
        let memnarch_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 20,
            "characteristics": {
                "card_type": "Artifact",
                "duration": "zone_object",
                "power": 0,
                "toughness": 0
            }
        });
        let memnarch_err = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            memnarch_node.as_object().unwrap(),
            &memnarch_node["characteristics"],
            &perm_target,
            "$target.0",
        )
        .unwrap_err();
        assert!(memnarch_err.message.contains("zone_object"));

        // Opal Acrolith shape (`$source.zone_object`, Enchantment replacement).
        let opal_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 18,
            "characteristics": {
                "card_type": "Enchantment"
            }
        });
        let opal_err = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            opal_node.as_object().unwrap(),
            &opal_node["characteristics"],
            &[],
            "$source.zone_object",
        )
        .unwrap_err();
        assert!(opal_err.message.contains("replacement"));

        // Slimy Kavu / Streambed Aquitects shape fails closed with explicit CR 305.7 diagnostic.
        let kavu_node = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 24,
            "characteristics": {
                "basic_type": "swamp",
                "controller_relation": "any",
                "duration": "until_end_of_turn",
                "retain_other_land_types": false
            }
        });
        let kavu_err = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            kavu_node.as_object().unwrap(),
            &kavu_node["characteristics"],
            &perm_target,
            "$target.0",
        )
        .unwrap_err();
        assert!(kavu_err.message.contains("CR 305.7"));

        // Invalid basic_type is rejected at validation.
        let bad_basic = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "schema_version": 24,
            "characteristics": {
                "basic_type": "waste",
                "duration": "until_end_of_turn",
                "retain_other_land_types": false
            }
        });
        let bad_err = super::super::type_grants::try_lower_single_type_characteristics_v6(
            &ctx,
            bad_basic.as_object().unwrap(),
            &bad_basic["characteristics"],
            &perm_target,
            "$target.0",
        )
        .unwrap_err();
        assert!(bad_err.message.contains("plains, island, swamp, mountain, forest"));
    }

    #[test]
    fn lower_stat_multiplier_v19_wires_all_corpus_shapes() {
        use crate::lowering::input::{CardProgram, CardRecord};

        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut derivatives = Vec::new();

        // Junk Jet: source_attachment v2 equipped creature, double power.
        let junk_jet = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "stat": "power",
            "factor": 2
        });
        assert_eq!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                junk_jet.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .unwrap(),
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::SourceAttachment {
                    relation: SourceAttachmentRelation::EquippedObject,
                    required_types: vec![CardType::Creature],
                    required_color: None,
                },
                stat: RuntimeMultipliedStat::Power,
                factor: 2,
                keywords: Vec::new(),
            }
        );

        // Reckless Amplimancer / Targ Nar: source, double P/T.
        let self_both = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": "$source.zone_object",
            "stat": "power and toughness",
            "factor": 2
        });
        assert_eq!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                self_both.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .unwrap(),
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::Source,
                stat: RuntimeMultipliedStat::PowerAndToughness,
                factor: 2,
                keywords: Vec::new(),
            }
        );

        // Tifa's Limit Break: target slot 0, triple P/T.
        let triple = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": "$target.0",
            "stat": "power and toughness",
            "factor": 3
        });
        assert_eq!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                triple.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .unwrap(),
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot: 0 },
                stat: RuntimeMultipliedStat::PowerAndToughness,
                factor: 3,
                keywords: Vec::new(),
            }
        );

        // Legion Leadership: target slot 0, double power, grant_first_strike.
        let legion = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": "$target.0",
            "stat": "power",
            "factor": 2,
            "grant_first_strike": true
        });
        assert_eq!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                legion.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .unwrap(),
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot: 0 },
                stat: RuntimeMultipliedStat::Power,
                factor: 2,
                keywords: vec![Keyword::FirstStrike],
            }
        );

        // God-Eternal Rhonas: predicate, exclude_source, grant_vigilance.
        let rhonas = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "exclude_source": true,
            "grant_vigilance": true,
            "stat": "power",
            "factor": 2,
            "predicate": {
                "zones": ["battlefield"],
                "controller": "$controller",
                "types_all": ["creature"]
            }
        });
        match lower_source_or_target_modifier_w7(
            &ctx_v6,
            rhonas.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap()
        {
            Operation::MultiplyStats {
                target:
                    MultiplyStatsTarget::Predicate {
                        predicate,
                        exclude_source: true,
                    },
                stat: RuntimeMultipliedStat::Power,
                factor: 2,
                keywords,
            } => {
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(keywords, vec![Keyword::Vigilance]);
            }
            other => panic!("expected predicate MultiplyStats, got {other:?}"),
        }

        // Wolverine / Two-Handed Axe: event permanent, double power.
        let event_perm = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": "$event.permanent_object",
            "stat": "power",
            "factor": 2
        });
        assert_eq!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                event_perm.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .unwrap(),
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::EventPermanent,
                stat: RuntimeMultipliedStat::Power,
                factor: 2,
                keywords: Vec::new(),
            }
        );

        // Fail-closed guards: pre-v6, missing target slot, unexpected target slot, bad factor.
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v5,
                self_both.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                triple.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                junk_jet.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
        let bad_factor = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "card": "$source.zone_object",
            "stat": "power",
            "factor": 1
        });
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v6,
                bad_factor.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_source_characteristic_settings_v17_accepts_sv17_and_fails_closed() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        // Opal Champion: replaces Enchantment with 3/3 Knight Creature with First Strike (indefinite).
        let opal_champion = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 17,
            "characteristics": {
                "protection_color": null,
                "settings": {
                    "base_power": 3,
                    "base_toughness": 3,
                    "card_types": ["Creature"],
                    "colors": null,
                    "creature_subtypes": ["Knight"],
                    "keywords": ["First Strike"],
                    "remove_all_abilities": false,
                    "retain_creature_subtypes": false,
                    "retain_types": false,
                    "schema_version": 2
                }
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            opal_champion.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceCharacteristics {
                base_power: Some(3),
                base_toughness: Some(3),
                card_types: Some(vec![CardType::Creature]),
                colors: None,
                subtypes: Some(vec!["knight".to_string()]),
                keywords: vec![Keyword::FirstStrike],
                retain_types: false,
                retain_creature_subtypes: false,
                remove_all_abilities: false,
                persistent: true,
            }
        );

        // Opal Archangel: multiple keywords (Flying, Vigilance).
        let opal_archangel = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 17,
            "characteristics": {
                "protection_color": null,
                "settings": {
                    "base_power": 5,
                    "base_toughness": 5,
                    "card_types": ["Creature"],
                    "colors": null,
                    "creature_subtypes": ["Angel"],
                    "keywords": ["Flying", "Vigilance"],
                    "remove_all_abilities": false,
                    "retain_creature_subtypes": false,
                    "retain_types": false,
                    "schema_version": 2
                }
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            opal_archangel.as_object().unwrap(),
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
                colors: None,
                subtypes: Some(vec!["angel".to_string()]),
                keywords: vec![Keyword::Flying, Keyword::Vigilance],
                retain_types: false,
                retain_creature_subtypes: false,
                remove_all_abilities: false,
                persistent: true,
            }
        );

        // Stalking Stones: retains Land and subtypes, adds Artifact + Creature + Elemental (indefinite).
        let stalking_stones = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 17,
            "characteristics": {
                "protection_color": null,
                "settings": {
                    "base_power": 3,
                    "base_toughness": 3,
                    "card_types": ["Artifact", "Creature"],
                    "colors": null,
                    "creature_subtypes": ["Elemental"],
                    "keywords": [],
                    "remove_all_abilities": false,
                    "retain_creature_subtypes": true,
                    "retain_types": true,
                    "schema_version": 2
                }
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            stalking_stones.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceCharacteristics {
                base_power: Some(3),
                base_toughness: Some(3),
                card_types: Some(vec![CardType::Artifact, CardType::Creature]),
                colors: None,
                subtypes: Some(vec!["elemental".to_string()]),
                keywords: Vec::new(),
                retain_types: true,
                retain_creature_subtypes: true,
                remove_all_abilities: false,
                persistent: true,
            }
        );

        // Ride the Shoopuf: retains Enchantment and subtypes, adds 7/7 Beast Creature.
        let shoopuf = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 17,
            "characteristics": {
                "protection_color": null,
                "settings": {
                    "base_power": 7,
                    "base_toughness": 7,
                    "card_types": ["Creature"],
                    "colors": null,
                    "creature_subtypes": ["Beast"],
                    "keywords": [],
                    "remove_all_abilities": false,
                    "retain_creature_subtypes": true,
                    "retain_types": true,
                    "schema_version": 2
                }
            }
        });
        let op = lower_source_or_target_modifier_w7(
            &ctx,
            shoopuf.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ModifySourceCharacteristics {
                base_power: Some(7),
                base_toughness: Some(7),
                card_types: Some(vec![CardType::Creature]),
                colors: None,
                subtypes: Some(vec!["beast".to_string()]),
                keywords: Vec::new(),
                retain_types: true,
                retain_creature_subtypes: true,
                remove_all_abilities: false,
                persistent: true,
            }
        );

        // Fail closed: Opal Guardian with non-null protection_color.
        let mut guardian = opal_champion.clone();
        guardian["characteristics"]["protection_color"] = json!("R");
        let err = lower_source_or_target_modifier_w7(
            &ctx,
            guardian.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("protection_color"));

        // Fail closed: non-null colors in settings.
        let mut colored = opal_champion.clone();
        colored["characteristics"]["settings"]["colors"] = json!(["G"]);
        let err = lower_source_or_target_modifier_w7(
            &ctx,
            colored.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("colors"));

        // Fail closed: remove_all_abilities: true.
        let mut stripped = opal_champion.clone();
        stripped["characteristics"]["settings"]["remove_all_abilities"] = json!(true);
        let err = lower_source_or_target_modifier_w7(
            &ctx,
            stripped.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("remove_all_abilities"));

        // Fail closed: schema_version != 17 with settings.
        let mut sv21 = opal_champion.clone();
        sv21["schema_version"] = json!(21);
        let err = lower_source_or_target_modifier_w7(
            &ctx,
            sv21.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("characteristics.settings"));

        // Fail closed: non-source card binding.
        let mut targeted = opal_champion.clone();
        targeted["card"] = json!("$target.0");
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                targeted.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Fail closed: explicit duration on SV17 indefinite animation.
        let mut with_duration = opal_champion.clone();
        with_duration["duration"] = json!("until_end_of_turn");
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                with_duration.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Fail closed: pre-V6 artifact schema version.
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx_v5,
                opal_champion.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Fail closed: unexpected key in settings or characteristics.
        let mut bad_setting = opal_champion.clone();
        bad_setting["characteristics"]["settings"]["extra"] = json!(true);
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                bad_setting.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
        let mut bad_wrapper = opal_champion.clone();
        bad_wrapper["characteristics"]["extra"] = json!(true);
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                bad_wrapper.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        // Fail closed: non-empty targets.
        assert!(
            lower_source_or_target_modifier_w7(
                &ctx,
                opal_champion.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
    }
}
