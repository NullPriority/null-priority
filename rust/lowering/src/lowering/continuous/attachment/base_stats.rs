//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule for the four modifier / base-stat /
//! attached-characteristic / continuous-predicate blocker classes mined from
//! `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_mod_base_stats;
//!    ```
//!
//! 2. Exact hook sites:
//!    - `rust/rules-runtime/src/game/lowering/continuous.rs` (lines ~5336-5342, ~7398-7404):
//!      Before returning `"unsupported attached characteristic descriptor or attachment form"`
//!      when `!is_attached_source(ctx)?` on `(HANDLER_ATTACHED, 1)`, call
//!      `w8_mod_base_stats::validate_attached_characteristic_handler(ctx.schema_version, handler, &attachment_ctx)`
//!      to validate Role-token, Licid, Aura-animation, Equipment/Fortification-token, and Bestow
//!      attachment descriptors at `schema_version >= 6`.
//!    - `rust/rules-runtime/src/game/lowering/instructions.rs` (line ~3519) and
//!      `rust/rules-runtime/src/game/lowering/w7_inst_modifiers_pump.rs` (lines ~295-311):
//!      Before returning `"source modifier field `base_power` requires an extended Modifier override primitive"`,
//!      call `w8_mod_base_stats::parse_source_base_stat_override(ctx.schema_version, instruction)`
//!      for `apply_source_characteristics_until_end_of_turn` instructions to obtain a typed
//!      Layer 4/5/7b override payload (`BaseStatOverrideSpec`) ready for extended `Modifier` lowering.
//!    - `rust/rules-runtime/src/game/lowering/continuous.rs` (lines ~825-846):
//!      Before returning `"fixed modifier needs an earlier-stage creature predicate"`,
//!      call `w8_mod_base_stats::validate_earlier_stage_creature_predicate(ctx.schema_version, &map["predicate"], is_pure_pt_anthem)`
//!      to classify subtype-only and `any_of` branch-uniform creature predicates vs genuinely
//!      late-stage predicates (e.g. `power` bounds) that must remain fail-closed.
//!    - `rust/rules-runtime/src/game/artifacts/continuous.rs` (lines ~747-753, ~1881, ~1896) and
//!      `rust/rules-runtime/src/game/lowering/continuous.rs` (fixed-query anthem/grant lowering):
//!      Before returning `"live continuous recipients cannot depend on completed characteristics"`,
//!      call `w8_mod_base_stats::classify_completed_fact_recipient(ctx.schema_version, handler)`
//!      to surface the exact completed-characteristic dependency (`keywords_all`, `keywords_none`,
//!      or declaration-rule fragment) for staged Layer 6 -> Layer 7c evaluation.
//!
//! 3. Observed corpus counts (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//!    - `unsupported attached characteristic descriptor or attachment form`:
//!      44 cards (44 cmd, 16 primary `card_issue`, 37 cited in Wave 8G brief)
//!    - `source modifier field \`base_power\` requires an extended Modifier override primitive`:
//!      36 cards (36 cmd, 34 primary `card_issue`, 35 cited in Wave 8G brief)
//!    - `fixed modifier needs an earlier-stage creature predicate`:
//!      30 cards (28 cmd, 18 primary `card_issue`, 24 cited in Wave 8G brief)
//!    - `live continuous recipients cannot depend on completed characteristics`:
//!      26 cards (26 cmd, 25 primary `card_issue`, 27 cited in Wave 8G brief)
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`,
//! zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, has_exact_keys, require_version_one,
};

pub(crate) const MIN_SCHEMA_VERSION: u16 = 6;

pub(crate) const HANDLER_ATTACHED_FIXED: &str = "continuous.attached.fixed-characteristics.v1";
pub(crate) const HANDLER_ANTHEM_V2: &str = "continuous.anthem.fixed-query.v2";
pub(crate) const HANDLER_CHAR_GRANT_V1: &str = "continuous.characteristics.fixed-query-grant.v1";
pub(crate) const HANDLER_CHAR_PROT_GRANT_V2: &str =
    "continuous.characteristics.fixed-query-protection-grant.v2";
pub(crate) const HANDLER_CHAR_PUBLIC_STATE_V1: &str = "continuous.characteristics.fixed-public-state.v1";
pub(crate) const HANDLER_LIVE_QTY_ANTHEM_V1: &str = "continuous.anthem.live-quantity.v1";
pub(crate) const HANDLER_KEYWORD_GRANT_V1: &str = "continuous.ability.fixed-query-keyword-grant.v1";
pub(crate) const HANDLER_ABILITY_GRANT_V1: &str = "continuous.ability.fixed-query-grant.v1";
pub(crate) const HANDLER_DISJOINT_NEG_GRANT_V1: &str =
    "continuous.ability.disjoint-negative-keyword-grant.v1";
pub(crate) const HANDLER_BOUND_DECL_RULES_V1: &str = "ability.static.bound-declaration-rules.v1";
pub(crate) const HANDLER_TOUGHNESS_ASSIGN_V1: &str = "ability.static.toughness-assignment.v1";

pub(crate) const OP_APPLY_SOURCE_CHARS_EOT: &str = "apply_source_characteristics_until_end_of_turn";

pub(crate) const ATTACHED_HANDLER_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "modifier",
    "schema_version",
];

pub(crate) const ATTACHED_MODIFIER_KEYS: &[&str] = &[
    "add_abilities",
    "add_ability_fragments",
    "add_rules_text",
    "base_power",
    "base_toughness",
    "color_operations",
    "power",
    "quantity",
    "quantity_power",
    "quantity_toughness",
    "remove_abilities",
    "remove_all_abilities",
    "toughness",
    "type_operations",
];

pub(crate) const SOURCE_BASE_STAT_OP_KEYS: &[&str] = &[
    "base_power",
    "base_toughness",
    "card",
    "keywords",
    "op",
    "power",
    "set_card_types",
    "set_colors",
    "set_subtypes",
    "toughness",
];

pub(crate) const CONTINUOUS_ENVELOPE_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "modifier",
    "schema_version",
];

pub(crate) const DECL_FRAGMENT_ENVELOPE_KEYS: &[&str] =
    &["event", "fragment", "handler_id", "schema_version"];

pub(crate) const PUBLIC_STATE_ENVELOPE_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "schema_version",
    "source_condition",
    "target",
];

/// Require `schema_version >= 6` before accepting any Wave 8G spec.
fn require_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema-v{MIN_SCHEMA_VERSION} (got v{schema_version})"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. Attached characteristic descriptors (44 corpus cards / 37c wave7 brief)
// ---------------------------------------------------------------------------

/// Structural form explaining why an attached-characteristic static handler is
/// not a printed Aura/Equipment card directly on the battlefield.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttachmentSourceForm {
    /// Created Role Aura token (e.g. Wicked, Cursed, Monster, Royal, Sorcerer, Young Hero).
    RoleAuraToken,
    /// Permanent with activated ability that turns it into an Aura attached to a target.
    LicidAnimation,
    /// Non-Aura enchantment whose text grants attachment or animates into an Aura.
    EnchantmentBecomesAura,
    /// Created Equipment or Fortification token / type-granted permanent.
    GrantedEquipmentOrFortification,
    /// Creature cast via bestow entering as an Aura.
    BestowAura,
}

/// Strictly typed descriptor for `continuous.attached.fixed-characteristics.v1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttachedCharacteristicSpec {
    pub(crate) source_form: AttachmentSourceForm,
    pub(crate) power: i32,
    pub(crate) toughness: i32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) base_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) base_toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) quantity_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) quantity_toughness: Option<i32>,
    pub(crate) has_quantity: bool,
    pub(crate) add_abilities_count: usize,
    pub(crate) add_ability_fragments_count: usize,
    pub(crate) has_add_rules_text: bool,
    pub(crate) remove_abilities_count: usize,
    pub(crate) remove_all_abilities: bool,
    pub(crate) type_operations_count: usize,
    pub(crate) color_operations_count: usize,
}

impl AttachedCharacteristicSpec {
    /// Return true if this descriptor uses Layer 7b base P/T setting (e.g. Cursed Role 1/1).
    pub(crate) fn sets_base_pt(&self) -> bool {
        self.base_power.is_some() || self.base_toughness.is_some()
    }

    /// Return true if any Layer 4/5/6/7 operation is present on the modifier.
    pub(crate) fn is_nonempty(&self) -> bool {
        self.power != 0
            || self.toughness != 0
            || self.sets_base_pt()
            || self.quantity_power.is_some()
            || self.quantity_toughness.is_some()
            || self.has_quantity
            || self.add_abilities_count > 0
            || self.add_ability_fragments_count > 0
            || self.has_add_rules_text
            || self.remove_abilities_count > 0
            || self.remove_all_abilities
            || self.type_operations_count > 0
            || self.color_operations_count > 0
    }
}

fn require_optional_i32(map: &Map<String, Value>, key: &str) -> LoweringResult<Option<i32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(v) => exact_i32(v, key).map(Some),
        None => Err(LoweringError::native(format!(
            "missing required key `{key}` in attached modifier"
        ))),
    }
}

fn require_array_len(map: &Map<String, Value>, key: &str) -> LoweringResult<usize> {
    match map.get(key) {
        Some(Value::Array(items)) => Ok(items.len()),
        Some(Value::Null) => Ok(0),
        Some(_) => Err(LoweringError::native(format!(
            "attached modifier field `{key}` must be an array or null"
        ))),
        None => Err(LoweringError::native(format!(
            "missing required key `{key}` in attached modifier"
        ))),
    }
}

/// Strictly validate a `continuous.attached.fixed-characteristics.v1` handler envelope
/// and modifier payload for non-printed attachment sources at `schema_version >= 6`.
pub(crate) fn validate_attached_characteristic_handler(
    schema_version: u16,
    handler: &Value,
    source_form: AttachmentSourceForm,
) -> LoweringResult<AttachedCharacteristicSpec> {
    require_v6(schema_version, "attached characteristic descriptor")?;
    let map = has_exact_keys(
        handler,
        ATTACHED_HANDLER_KEYS,
        "unsupported attached characteristic handler envelope",
    )?;
    let handler_id = exact_str(&map["handler_id"], "handler_id")?;
    if handler_id != HANDLER_ATTACHED_FIXED {
        return Err(LoweringError::native(format!(
            "unexpected handler_id `{handler_id}` for attached characteristic descriptor"
        )));
    }
    require_version_one(&map["schema_version"], "schema_version")?;
    let event = exact_str(&map["event"], "event")?;
    if event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "attached characteristic descriptor requires event `characteristics.evaluate`, got `{event}`"
        )));
    }

    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHED_MODIFIER_KEYS,
        "unsupported attached characteristic modifier keys",
    )?;

    let power = exact_i32(&mod_map["power"], "power")?;
    let toughness = exact_i32(&mod_map["toughness"], "toughness")?;
    let base_power = require_optional_i32(mod_map, "base_power")?;
    let base_toughness = require_optional_i32(mod_map, "base_toughness")?;
    if base_power.is_some() != base_toughness.is_some() {
        return Err(LoweringError::native(
            "attached modifier must specify both `base_power` and `base_toughness` or neither",
        ));
    }
    let quantity_power = require_optional_i32(mod_map, "quantity_power")?;
    let quantity_toughness = require_optional_i32(mod_map, "quantity_toughness")?;
    let has_quantity = !mod_map["quantity"].is_null();
    if has_quantity && quantity_power.is_none() && quantity_toughness.is_none() {
        return Err(LoweringError::native(
            "attached modifier specifies `quantity` without `quantity_power` or `quantity_toughness`",
        ));
    }

    let add_abilities_count = require_array_len(mod_map, "add_abilities")?;
    let add_ability_fragments_count = require_array_len(mod_map, "add_ability_fragments")?;
    let has_add_rules_text = match &mod_map["add_rules_text"] {
        Value::Null => false,
        Value::Array(items) => !items.is_empty(),
        Value::String(s) => !s.trim().is_empty(),
        _ => {
            return Err(LoweringError::native(
                "attached modifier field `add_rules_text` must be null, array, or string",
            ));
        }
    };
    let remove_abilities_count = require_array_len(mod_map, "remove_abilities")?;
    let remove_all_abilities = match &mod_map["remove_all_abilities"] {
        Value::Bool(b) => *b,
        Value::Null => false,
        _ => {
            return Err(LoweringError::native(
                "attached modifier field `remove_all_abilities` must be bool or null",
            ));
        }
    };
    let type_operations_count = require_array_len(mod_map, "type_operations")?;
    let color_operations_count = require_array_len(mod_map, "color_operations")?;

    let spec = AttachedCharacteristicSpec {
        source_form,
        power,
        toughness,
        base_power,
        base_toughness,
        quantity_power,
        quantity_toughness,
        has_quantity,
        add_abilities_count,
        add_ability_fragments_count,
        has_add_rules_text,
        remove_abilities_count,
        remove_all_abilities,
        type_operations_count,
        color_operations_count,
    };
    if !spec.is_nonempty() {
        return Err(LoweringError::native(
            "attached characteristic modifier carries no effect",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. Source `base_power` / `base_toughness` override primitive (36c / 35c brief)
// ---------------------------------------------------------------------------

/// Strictly typed payload for `apply_source_characteristics_until_end_of_turn`
/// instructions that require an extended Layer 4/5/7b `Modifier` override primitive.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BaseStatOverrideSpec {
    pub(crate) card_ref: String,
    pub(crate) base_power: i32,
    pub(crate) base_toughness: i32,
    pub(crate) power_delta: i32,
    pub(crate) toughness_delta: i32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) set_card_types: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) set_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) set_colors: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) keywords: Vec<String>,
}

impl BaseStatOverrideSpec {
    /// Return true when the animation makes the source a creature in Layer 4.
    pub(crate) fn grants_creature_type(&self) -> bool {
        self.set_card_types
            .iter()
            .any(|t| t.eq_ignore_ascii_case("creature"))
    }
}

/// Parse and strictly validate an `apply_source_characteristics_until_end_of_turn`
/// instruction requiring `base_power` / `base_toughness` override support.
pub(crate) fn parse_source_base_stat_override(
    schema_version: u16,
    instruction: &Value,
) -> LoweringResult<BaseStatOverrideSpec> {
    require_v6(schema_version, "source base_power/base_toughness override")?;
    let map = has_exact_keys(
        instruction,
        SOURCE_BASE_STAT_OP_KEYS,
        "unsupported `apply_source_characteristics_until_end_of_turn` instruction keys",
    )?;
    let op = exact_str(&map["op"], "op")?;
    if op != OP_APPLY_SOURCE_CHARS_EOT {
        return Err(LoweringError::native(format!(
            "expected op `{OP_APPLY_SOURCE_CHARS_EOT}`, got `{op}`"
        )));
    }
    let card_ref = exact_nonempty_str(&map["card"], "card")?.to_string();
    let base_power = exact_i32(&map["base_power"], "base_power")?;
    let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
    let power_delta = exact_i32(&map["power"], "power")?;
    let toughness_delta = exact_i32(&map["toughness"], "toughness")?;

    if base_power < 0 || base_toughness < 0 {
        return Err(LoweringError::native(
            "source base_power and base_toughness overrides must be non-negative",
        ));
    }

    let set_card_types = exact_str_list(&map["set_card_types"], "set_card_types")?
        .into_iter()
        .map(str::to_string)
        .collect::<Vec<_>>();
    let set_subtypes = exact_str_list(&map["set_subtypes"], "set_subtypes")?
        .into_iter()
        .map(str::to_string)
        .collect::<Vec<_>>();
    let set_colors = exact_str_list(&map["set_colors"], "set_colors")?
        .into_iter()
        .map(str::to_string)
        .collect::<Vec<_>>();
    let keywords = exact_str_list(&map["keywords"], "keywords")?
        .into_iter()
        .map(str::to_string)
        .collect::<Vec<_>>();

    if set_card_types.is_empty() && set_subtypes.is_empty() && set_colors.is_empty() {
        return Err(LoweringError::native(
            "source base stat override must declare at least one Layer 4/5 override",
        ));
    }

    Ok(BaseStatOverrideSpec {
        card_ref,
        base_power,
        base_toughness,
        power_delta,
        toughness_delta,
        set_card_types,
        set_subtypes,
        set_colors,
        keywords,
    })
}

// ---------------------------------------------------------------------------
// 3. Earlier-stage creature predicate classification (30c / 24c brief)
// ---------------------------------------------------------------------------

/// Classification of a recipient predicate that currently trips
/// `"fixed modifier needs an earlier-stage creature predicate"`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EarlierStagePredicateKind {
    /// Already explicitly constrained to `Creature` (or every `any_of` branch is `Creature`).
    AlreadyCreature,
    /// Pure Layer 7c P/T modifier with subtype-only filter; CR 208.3 / 613.4 makes narrowing to `Creature` lossless.
    LosslessSubtypeNarrowing,
    /// `any_of` union where every branch is subtype-only and modifier is pure P/T.
    LosslessAnyOfSubtypeNarrowing,
    /// Cannot narrow losslessly (e.g. grants keywords/protection/abilities, or has a late-stage `power` bound).
    RequiresEarlierStageRefactor,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EarlierStagePredicateAudit {
    pub(crate) kind: EarlierStagePredicateKind,
    pub(crate) is_pure_pt_modifier: bool,
    pub(crate) has_power_bound: bool,
    pub(crate) any_of_branches: usize,
    pub(crate) subtype_only_branches: usize,
}

fn predicate_has_type_creature(map: &Map<String, Value>) -> bool {
    for key in ["types_all", "card_types_all"] {
        if let Some(Value::Array(items)) = map.get(key) {
            if items.iter().any(|v| {
                v.as_str()
                    .is_some_and(|s| s.eq_ignore_ascii_case("creature"))
            }) {
                return true;
            }
        }
    }
    false
}

fn predicate_has_any_type_filter(map: &Map<String, Value>) -> bool {
    for key in ["types_all", "types_any", "card_types_all", "card_types_any"] {
        if let Some(Value::Array(items)) = map.get(key) {
            if !items.is_empty() {
                return true;
            }
        }
    }
    false
}

fn predicate_has_subtype_filter(map: &Map<String, Value>) -> bool {
    for key in ["subtypes_all", "subtypes_any"] {
        if let Some(Value::Array(items)) = map.get(key) {
            if !items.is_empty() {
                return true;
            }
        }
    }
    false
}

fn predicate_excludes_creature(map: &Map<String, Value>) -> bool {
    for key in ["types_none", "excluded_types"] {
        if let Some(Value::Array(items)) = map.get(key) {
            if items.iter().any(|v| {
                v.as_str()
                    .is_some_and(|s| s.eq_ignore_ascii_case("creature"))
            }) {
                return true;
            }
        }
    }
    false
}

fn predicate_has_power_bound(map: &Map<String, Value>) -> bool {
    matches!(map.get("power"), Some(v) if !v.is_null())
}

/// Audit a continuous recipient predicate against CR 208.3 / 613.4 earlier-stage
/// creature narrowing rules at `schema_version >= 6`.
pub(crate) fn audit_earlier_stage_creature_predicate(
    schema_version: u16,
    predicate: &Value,
    is_pure_pt_modifier: bool,
) -> LoweringResult<EarlierStagePredicateAudit> {
    require_v6(schema_version, "earlier-stage creature predicate audit")?;
    let map = predicate.as_object().ok_or_else(|| {
        LoweringError::native("continuous recipient predicate must be a JSON object")
    })?;

    if let Some(Value::Bool(phased)) = map.get("include_phased_out") {
        if *phased {
            return Err(LoweringError::native(
                "earlier-stage creature predicate audit rejects `include_phased_out: true`",
            ));
        }
    }

    let has_power_bound = predicate_has_power_bound(map);
    if has_power_bound {
        return Ok(EarlierStagePredicateAudit {
            kind: EarlierStagePredicateKind::RequiresEarlierStageRefactor,
            is_pure_pt_modifier,
            has_power_bound: true,
            any_of_branches: 0,
            subtype_only_branches: 0,
        });
    }

    if let Some(Value::Array(branches)) = map.get("any_of") {
        if !branches.is_empty() {
            let mut all_creature = true;
            let mut subtype_only_count = 0usize;
            for branch in branches {
                let bmap = branch.as_object().ok_or_else(|| {
                    LoweringError::native("`any_of` branch in predicate must be a JSON object")
                })?;
                if predicate_has_power_bound(bmap) {
                    return Ok(EarlierStagePredicateAudit {
                        kind: EarlierStagePredicateKind::RequiresEarlierStageRefactor,
                        is_pure_pt_modifier,
                        has_power_bound: true,
                        any_of_branches: branches.len(),
                        subtype_only_branches: subtype_only_count,
                    });
                }
                if !predicate_has_type_creature(bmap) {
                    all_creature = false;
                }
                if !predicate_has_any_type_filter(bmap)
                    && !predicate_excludes_creature(bmap)
                    && predicate_has_subtype_filter(bmap)
                {
                    subtype_only_count += 1;
                }
            }
            let kind = if all_creature {
                EarlierStagePredicateKind::AlreadyCreature
            } else if is_pure_pt_modifier && subtype_only_count == branches.len() {
                EarlierStagePredicateKind::LosslessAnyOfSubtypeNarrowing
            } else {
                EarlierStagePredicateKind::RequiresEarlierStageRefactor
            };
            return Ok(EarlierStagePredicateAudit {
                kind,
                is_pure_pt_modifier,
                has_power_bound: false,
                any_of_branches: branches.len(),
                subtype_only_branches: subtype_only_count,
            });
        }
    }

    if predicate_has_type_creature(map) {
        return Ok(EarlierStagePredicateAudit {
            kind: EarlierStagePredicateKind::AlreadyCreature,
            is_pure_pt_modifier,
            has_power_bound: false,
            any_of_branches: 0,
            subtype_only_branches: 0,
        });
    }

    let kind = if is_pure_pt_modifier
        && !predicate_has_any_type_filter(map)
        && !predicate_excludes_creature(map)
        && predicate_has_subtype_filter(map)
    {
        EarlierStagePredicateKind::LosslessSubtypeNarrowing
    } else {
        EarlierStagePredicateKind::RequiresEarlierStageRefactor
    };

    Ok(EarlierStagePredicateAudit {
        kind,
        is_pure_pt_modifier,
        has_power_bound: false,
        any_of_branches: 0,
        subtype_only_branches: usize::from(
            kind == EarlierStagePredicateKind::LosslessSubtypeNarrowing,
        ),
    })
}

// ---------------------------------------------------------------------------
// 4. Completed-characteristics live recipients (26c / 27c brief)
// ---------------------------------------------------------------------------

/// Completed-characteristic dependency kind mined from
/// `"live continuous recipients cannot depend on completed characteristics"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CompletedFactDependency {
    KeywordsAll(Vec<String>),
    KeywordsNone(Vec<String>),
    KeywordsBoth { all: Vec<String>, none: Vec<String> },
    DeclarationRuleFragment { handler_id: String },
}

/// Strictly typed classification record for a continuous handler whose live
/// recipient predicate depends on Layer 6 completed characteristics.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CompletedFactRecipientSpec {
    pub(crate) handler_id: String,
    pub(crate) dependency: CompletedFactDependency,
    pub(crate) requires_layer6_snapshot: bool,
}

fn read_keyword_list(map: &Map<String, Value>, key: &str) -> LoweringResult<Vec<String>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(Vec::new()),
        Some(v) => exact_str_list(v, key).map(|xs| xs.into_iter().map(str::to_string).collect()),
    }
}

/// Strictly classify a continuous handler whose recipient filter depends on
/// Layer 6 completed characteristics at `schema_version >= 6`.
pub(crate) fn classify_completed_fact_recipient(
    schema_version: u16,
    handler: &Value,
) -> LoweringResult<CompletedFactRecipientSpec> {
    require_v6(schema_version, "completed-characteristics recipient check")?;
    let obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("continuous handler must be a JSON object"))?;
    let handler_id = match obj.get("handler_id") {
        Some(v) => exact_str(v, "handler_id")?,
        None => {
            return Err(LoweringError::native(
                "continuous handler missing `handler_id`",
            ));
        }
    };

    if matches!(
        handler_id,
        HANDLER_BOUND_DECL_RULES_V1 | HANDLER_TOUGHNESS_ASSIGN_V1
    ) {
        let map = has_exact_keys(
            handler,
            DECL_FRAGMENT_ENVELOPE_KEYS,
            "unsupported declaration fragment envelope",
        )?;
        require_version_one(&map["schema_version"], "schema_version")?;
        let _event = exact_str(&map["event"], "event")?;
        return Ok(CompletedFactRecipientSpec {
            handler_id: handler_id.to_string(),
            dependency: CompletedFactDependency::DeclarationRuleFragment {
                handler_id: handler_id.to_string(),
            },
            requires_layer6_snapshot: true,
        });
    }

    let pred_val = if handler_id == HANDLER_CHAR_PUBLIC_STATE_V1 {
        let map = has_exact_keys(
            handler,
            PUBLIC_STATE_ENVELOPE_KEYS,
            "unsupported public-state continuous handler envelope",
        )?;
        require_version_one(&map["schema_version"], "schema_version")?;
        map["target"]
            .get("predicate")
            .ok_or_else(|| LoweringError::native("public-state target missing `predicate`"))?
    } else if matches!(
        handler_id,
        HANDLER_ANTHEM_V2
            | HANDLER_KEYWORD_GRANT_V1
            | HANDLER_ABILITY_GRANT_V1
            | HANDLER_DISJOINT_NEG_GRANT_V1
            | HANDLER_CHAR_GRANT_V1
            | HANDLER_CHAR_PROT_GRANT_V2
            | HANDLER_LIVE_QTY_ANTHEM_V1
    ) {
        let map = has_exact_keys(
            handler,
            CONTINUOUS_ENVELOPE_KEYS,
            "unsupported continuous handler envelope",
        )?;
        if let Some(b) = map["condition"].get("include_phased_out") {
            let _ = exact_bool(b, "include_phased_out")?;
        }
        map["condition"]
            .get("predicate")
            .ok_or_else(|| LoweringError::native("continuous condition missing `predicate`"))?
    } else {
        return Err(LoweringError::native(format!(
            "unsupported handler `{handler_id}` for completed-characteristics recipient check"
        )));
    };

    let pred_map = pred_val
        .as_object()
        .ok_or_else(|| LoweringError::native("recipient predicate must be a JSON object"))?;
    let all = read_keyword_list(pred_map, "keywords_all")?;
    let none = read_keyword_list(pred_map, "keywords_none")?;

    let dependency = match (all.is_empty(), none.is_empty()) {
        (false, true) => CompletedFactDependency::KeywordsAll(all),
        (true, false) => CompletedFactDependency::KeywordsNone(none),
        (false, false) => CompletedFactDependency::KeywordsBoth { all, none },
        (true, true) => {
            return Err(LoweringError::native(
                "recipient predicate contains no keyword completed-characteristic dependency",
            ));
        }
    };

    Ok(CompletedFactRecipientSpec {
        handler_id: handler_id.to_string(),
        dependency,
        requires_layer6_snapshot: true,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn attached_characteristic_descriptor_validates_exact_keys_and_gates_v6() {
        let handler = json!({
            "handler_id": HANDLER_ATTACHED_FIXED,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "condition": null,
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": null,
                "base_power": 1,
                "base_toughness": 1,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": null,
                "quantity_toughness": null,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
            }
        });
        assert!(
            validate_attached_characteristic_handler(
                5,
                &handler,
                AttachmentSourceForm::RoleAuraToken
            )
            .is_err()
        );
        let spec = validate_attached_characteristic_handler(
            6,
            &handler,
            AttachmentSourceForm::RoleAuraToken,
        )
        .expect("v6 role token base P/T descriptor should validate");
        assert!(spec.sets_base_pt());
        assert_eq!(spec.base_power, Some(1));
        assert_eq!(spec.base_toughness, Some(1));
    }

    #[test]
    fn attached_characteristic_rejects_unknown_keys_and_half_base_pt() {
        let extra_key = json!({
            "handler_id": HANDLER_ATTACHED_FIXED,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "condition": null,
            "extra": true,
            "modifier": {}
        });
        assert!(
            validate_attached_characteristic_handler(
                6,
                &extra_key,
                AttachmentSourceForm::LicidAnimation
            )
            .is_err()
        );

        let half_base = json!({
            "handler_id": HANDLER_ATTACHED_FIXED,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "condition": null,
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": null,
                "base_power": 1,
                "base_toughness": null,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": null,
                "quantity_toughness": null,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
            }
        });
        assert!(
            validate_attached_characteristic_handler(
                6,
                &half_base,
                AttachmentSourceForm::RoleAuraToken
            )
            .is_err()
        );
    }

    #[test]
    fn base_stat_override_parses_and_validates_layer_4_5_7b_animation() {
        let inst = json!({
            "op": OP_APPLY_SOURCE_CHARS_EOT,
            "card": "$source",
            "base_power": 4,
            "base_toughness": 4,
            "power": 0,
            "toughness": 0,
            "set_card_types": ["Artifact", "Creature"],
            "set_subtypes": ["Dragon"],
            "set_colors": ["U", "B"],
            "keywords": ["Flying"]
        });
        assert!(parse_source_base_stat_override(5, &inst).is_err());
        let spec = parse_source_base_stat_override(6, &inst)
            .expect("valid source base_power/base_toughness animation");
        assert!(spec.grants_creature_type());
        assert_eq!(spec.base_power, 4);
        assert_eq!(spec.base_toughness, 4);
        assert_eq!(spec.set_colors, vec!["U", "B"]);
    }

    #[test]
    fn earlier_stage_creature_predicate_narrows_only_pure_pt_and_checks_any_of() {
        let any_of_subtypes = json!({
            "any_of": [
                { "subtypes_all": ["Wolf"] },
                { "subtypes_all": ["Werewolf"] }
            ]
        });
        let pure = audit_earlier_stage_creature_predicate(6, &any_of_subtypes, true)
            .expect("pure P/T any_of audit");
        assert_eq!(
            pure.kind,
            EarlierStagePredicateKind::LosslessAnyOfSubtypeNarrowing
        );

        let grant = audit_earlier_stage_creature_predicate(6, &any_of_subtypes, false)
            .expect("grant any_of audit");
        assert_eq!(
            grant.kind,
            EarlierStagePredicateKind::RequiresEarlierStageRefactor
        );

        let with_power = json!({
            "types_all": ["Creature"],
            "power": { "op": ">=", "value": 4 }
        });
        let late = audit_earlier_stage_creature_predicate(6, &with_power, true)
            .expect("power bound audit");
        assert_eq!(
            late.kind,
            EarlierStagePredicateKind::RequiresEarlierStageRefactor
        );
        assert!(late.has_power_bound);
    }

    #[test]
    fn completed_fact_recipient_classifies_keyword_dependencies_and_fails_closed() {
        let anthem = json!({
            "handler_id": HANDLER_ANTHEM_V2,
            "schema_version": 2,
            "event": "characteristics.evaluate",
            "condition": {
                "predicate": {
                    "keywords_all": ["flying"]
                }
            },
            "modifier": { "power": 2, "toughness": 0 }
        });
        let spec = classify_completed_fact_recipient(6, &anthem)
            .expect("flying keyword dependency should classify");
        assert_eq!(
            spec.dependency,
            CompletedFactDependency::KeywordsAll(vec!["flying".to_string()])
        );

        let empty_pred = json!({
            "handler_id": HANDLER_ANTHEM_V2,
            "schema_version": 2,
            "event": "characteristics.evaluate",
            "condition": {
                "predicate": {
                    "keywords_all": []
                }
            },
            "modifier": { "power": 1, "toughness": 1 }
        });
        assert!(classify_completed_fact_recipient(6, &empty_pred).is_err());

        let decl = json!({
            "handler_id": HANDLER_BOUND_DECL_RULES_V1,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "fragment": {}
        });
        let decl_spec = classify_completed_fact_recipient(6, &decl)
            .expect("bound declaration fragment should classify");
        assert_eq!(
            decl_spec.dependency,
            CompletedFactDependency::DeclarationRuleFragment {
                handler_id: HANDLER_BOUND_DECL_RULES_V1.to_string()
            }
        );
    }
}
