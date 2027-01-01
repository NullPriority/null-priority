//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile submodule for multi-target (`cards: "$targets"`) and
//! `while_source_remains_tapped` modifier lowering.
//! Covers 104 `apply_source_characteristics_until_end_of_turn` instructions (100 unique cards,
//! 98 commander-legal, all 100 blocked in `np_project_v6_wave7_final/results.jsonl`),
//! 1 `modify_stats_until_end_of_turn` multi-target instruction (*Sea Hag // Aquatic Ingress*),
//! and 11 non-modifier `while_source_remains_tapped` instructions (10 `tap` + 1 `set_public_tap_state`).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_modify_multi;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `lower_source_modifier_base` (line ~3370, `op == "apply_source_characteristics_until_end_of_turn"`):
//!      Before rejecting `ab.event == "resolve"` or non-`$source.zone_object` targets, delegate
//!      when `map.get("cards").and_then(Value::as_str) == Some("$targets")` or
//!      `map.contains_key("while_source_remains_tapped")` to:
//!      `super::w8_inst_modify_multi::lower_multi_target_modifier_v6(map, targets, ctx.schema_version)`
//!    - `lower_target_or_source_modifier` (line ~3272, `op == "modify_stats_until_end_of_turn"`):
//!      When `map.get("cards").and_then(Value::as_str) == Some("$targets")`, delegate to:
//!      `super::w8_inst_modify_multi::parse_modify_stats_multi_target(map, ctx.schema_version)`
//!    - `tap` / `set_public_tap_state` lowering sites:
//!      When `map.contains_key("while_source_remains_tapped")`, delegate to:
//!      `super::w8_inst_modify_multi::parse_while_source_remains_tapped_rider(map, ctx.schema_version)`
//!
//! 3. Observed corpus breakdown (from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//!    - `apply_source_characteristics_until_end_of_turn` (104 insts / 100 unique cards / 98 commander-legal):
//!      * 66 fixed/dynamic stat+keyword multi-target (`schema_version: 6`)
//!        e.g. *Abandon Reason*, *Ajani Steadfast*, *Hope and Glory*, *Sick and Tired*, *Symbiosis*
//!        (1 dynamic P/T: *Gumdrop Poisoner // Tempt with Treats*, `public_turn_history` / `life_gained`)
//!      * 12 `while_source_remains_tapped: true` (`schema_version: 6`, `maximum_targets: 1`)
//!        e.g. *Ashnod's Battle Gear*, *Frightshroud Courier*, *Spirit Shield*, *Tawnos's Weaponry*
//!      * 9 `until_controller_next_turn: true` (`schema_version: 6`, `maximum_targets: 1`)
//!        e.g. *Jace, the Perfected Mind*, *Dihada, Binder of Wills*, *Liliana, the Last Hope*
//!      * 9 `announced_target_count: true` (`schema_version: 6`):
//!        7 `selected_target_count` (e.g. *Divine Resilience*, *Phalanx Formation*, *Ajani's Presence*),
//!        2 `cast_x_effect_amount` (*Part Water*, *Ghost-Lit Drifter*)
//!      * 5 `color_mode: "set"` + `colors: [W|U|B|R|G]` + `duration: "until_end_of_turn"` (`schema_version: 23`)
//!        (*Dwarven Song*, *Touch of Darkness*, *Sylvan Paradise*, *Sea Kings' Blessing*, *Heaven's Gate*)
//!      * 1 `schema_version: 13` predicate + `characteristics: { power, toughness }` + `while_source_remains_tapped`
//!        (*Thran Weaponry*)
//!      * 1 `schema_version: 2` `$target.0` animate characteristics + `while_source_remains_tapped`
//!        (*The Blackstaff of Waterdeep*)
//!      * 1 `schema_version: 12` switch P/T (`announced_target_count: true`, `selected_target_count`)
//!        (*Inversion Behemoth*)
//!    - `modify_stats_until_end_of_turn` with `cards: "$targets"` (1 inst):
//!      * *Sea Hag // Aquatic Ingress* (`power: 1, toughness: 0`)
//!    - Non-modifier `while_source_remains_tapped: true` (11 insts):
//!      * 10 `tap` (`$target.0`, e.g. *Amber Prison*, *Ice Floe*, *Sand Squid*)
//!      * 1 `set_public_tap_state` (*Kill Switch*)
//!
//! 4. Native lowering boundary (fail-closed):
//!    - Zero card-name dispatch, zero silent fallbacks, zero existing files modified.
//!    - Returns `Ok(Operation::ModifyTarget { .. })` ONLY when the modifier is strictly lossless
//!      for the existing runtime (`targets.len() == 1`, `maximum_targets == Fixed(1)`,
//!      `duration == UntilEndOfTurn`, fixed P/T, `!announced_target_count`).
//!    - All other validated shapes fail closed with exact diagnostic naming the missing runtime
//!      primitive (`Operation::ModifyTargets`, `ModifierDuration::WhileSourceRemainsTapped`,
//!      `ModifierDuration::UntilControllerNextTurn`, `Operation::SetTargetsColors`,
//!      `Operation::SwitchTargetsPowerToughness`, `Operation::TapWhileSourceRemainsTapped`).

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    TurnMetric, ZoneScope,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_keys as has_exact_keys,
    exact_str, exact_u32, mana_color_from_symbol, require_v6_version_plus as require_v6,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::lower_modifier_keywords;
use crate::lowering::targets::multiplicity::{
    MaximumTargetsSpec, parse_maximum_targets, require_field,
};

const TARGETS_SENTINEL: &str = "$targets";
const SINGLE_TARGET_SENTINEL: &str = "$target.0";
const SOURCE_SENTINEL: &str = "$source";

const BASE_MULTI_KEYS: &[&str] = &[
    "cards",
    "keywords",
    "maximum_targets",
    "op",
    "power",
    "schema_version",
    "toughness",
];
const TAPPED_MULTI_KEYS: &[&str] = &[
    "cards",
    "keywords",
    "maximum_targets",
    "op",
    "power",
    "schema_version",
    "toughness",
    "while_source_remains_tapped",
];
const UNTIL_NEXT_TURN_MULTI_KEYS: &[&str] = &[
    "cards",
    "keywords",
    "maximum_targets",
    "op",
    "power",
    "schema_version",
    "toughness",
    "until_controller_next_turn",
];
const ANNOUNCED_MULTI_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "keywords",
    "maximum_targets",
    "op",
    "power",
    "schema_version",
    "toughness",
];
const COLOR_SET_MULTI_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "color_mode",
    "colors",
    "duration",
    "maximum_targets",
    "op",
    "schema_version",
];
const SWITCH_PT_MULTI_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "maximum_targets",
    "op",
    "schema_version",
];
const PREDICATE_TAPPED_KEYS: &[&str] = &[
    "characteristics",
    "op",
    "predicate",
    "schema_version",
    "while_source_remains_tapped",
];
const ANIMATE_TAPPED_KEYS: &[&str] = &[
    "card",
    "characteristics",
    "op",
    "schema_version",
    "while_source_remains_tapped",
];
const MODIFY_STATS_MULTI_KEYS: &[&str] = &["cards", "op", "power", "toughness"];
const TAP_WHILE_TAPPED_KEYS: &[&str] = &["card", "op", "while_source_remains_tapped"];
const SET_PUBLIC_TAP_WHILE_TAPPED_KEYS: &[&str] = &[
    "op",
    "set",
    "source",
    "tapped",
    "while_source_remains_tapped",
];
const SCALAR_PUBLIC_HISTORY_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const PREDICATE_CHAR_KEYS: &[&str] = &["power", "toughness"];
const ANIMATE_CHAR_KEYS: &[&str] = &[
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

fn validate_unique_keywords(keywords: &[Keyword], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for kw in keywords {
        if !seen.insert(*kw) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate keyword `{kw:?}`"
            )));
        }
    }
    Ok(())
}

fn parse_card_type_strict(name: &str, label: &str) -> LoweringResult<CardType> {
    match name {
        "Artifact" => Ok(CardType::Artifact),
        "Creature" => Ok(CardType::Creature),
        "Enchantment" => Ok(CardType::Enchantment),
        "Instant" => Ok(CardType::Instant),
        "Land" => Ok(CardType::Land),
        "Planeswalker" => Ok(CardType::Planeswalker),
        "Sorcery" => Ok(CardType::Sorcery),
        "Battle" => Ok(CardType::Battle),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported card type `{other}`"
        ))),
    }
}

/// Duration qualifier for multi-target and source-tapped modifiers.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum MultiModifierDuration {
    UntilEndOfTurn,
    WhileSourceRemainsTapped,
    UntilControllerNextTurn,
}

/// Dynamic scalar modifier operand mined from `Gumdrop Poisoner // Tempt with Treats`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DynamicTurnHistoryScalar {
    pub(crate) binding_id: String,
    pub(crate) coefficient: i32,
    pub(crate) history_fact: String,
    pub(crate) origin: String,
    pub(crate) schema_version: u32,
}

/// Stat delta pair (`power`, `toughness`) for modifier instructions.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum StatDeltaSpec {
    Fixed {
        power: i32,
        toughness: i32,
    },
    Dynamic {
        power: DynamicTurnHistoryScalar,
        toughness: DynamicTurnHistoryScalar,
    },
}

/// Parsed `apply_source_characteristics_until_end_of_turn` animation payload
/// for `while_source_remains_tapped` (`The Blackstaff of Waterdeep`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AnimateWhileTappedSpec {
    pub(crate) base_power: i32,
    pub(crate) base_toughness: i32,
    pub(crate) card_types: Vec<CardType>,
    pub(crate) colors: Option<Vec<ManaColor>>,
    pub(crate) creature_subtypes: Option<Vec<String>>,
    pub(crate) keywords: Vec<Keyword>,
    pub(crate) remove_all_abilities: bool,
    pub(crate) retain_creature_subtypes: bool,
    pub(crate) retain_types: bool,
    pub(crate) schema_version: u32,
}

/// Strict typed spec for every multi-target (`cards: "$targets"`) and
/// `while_source_remains_tapped` modifier instruction in Wave 8E.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum MultiTargetModifierSpec {
    /// `apply_source_characteristics_until_end_of_turn` with `cards: "$targets"`
    /// covering fixed P/T+keywords, dynamic turn-history P/T, `announced_target_count`,
    /// `while_source_remains_tapped`, and `until_controller_next_turn`.
    StatsAndKeywords {
        stats: StatDeltaSpec,
        keywords: Vec<Keyword>,
        maximum_targets: MaximumTargetsSpec,
        announced_target_count: bool,
        duration: MultiModifierDuration,
        schema_version: u32,
    },
    /// `apply_source_characteristics_until_end_of_turn` with `color_mode: "set"` (`schema_version: 23`).
    SetColors {
        colors: Vec<ManaColor>,
        maximum_targets: MaximumTargetsSpec,
        announced_target_count: bool,
        duration: MultiModifierDuration,
        schema_version: u32,
    },
    /// `apply_source_characteristics_until_end_of_turn` switch P/T (`schema_version: 12`).
    SwitchPowerToughness {
        maximum_targets: MaximumTargetsSpec,
        announced_target_count: bool,
        duration: MultiModifierDuration,
        schema_version: u32,
    },
    /// `apply_source_characteristics_until_end_of_turn` predicate + P/T + `while_source_remains_tapped`
    /// (`schema_version: 13`, *Thran Weaponry*).
    PredicateWhileTapped {
        power: i32,
        toughness: i32,
        predicate: ObjectPredicate,
        schema_version: u32,
    },
    /// `apply_source_characteristics_until_end_of_turn` animate `$target.0` + `while_source_remains_tapped`
    /// (`schema_version: 2`, *The Blackstaff of Waterdeep*).
    AnimateTargetWhileTapped {
        characteristics: AnimateWhileTappedSpec,
        schema_version: u32,
    },
    /// `modify_stats_until_end_of_turn` with `cards: "$targets"` (*Sea Hag // Aquatic Ingress*).
    ModifyStatsUntilEndOfTurn { power: i32, toughness: i32 },
}

/// Strict typed spec for non-modifier `while_source_remains_tapped: true` instructions.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum WhileSourceTappedRiderSpec {
    /// `tap` (`card: "$target.0"`, `while_source_remains_tapped: true`).
    TapTarget { card: String },
    /// `set_public_tap_state` (`source: "$source"`, `tapped: true`, `while_source_remains_tapped: true`).
    SetPublicTapState { tapped: bool },
}

fn parse_dynamic_history_scalar(
    value: &Value,
    label: &str,
) -> LoweringResult<DynamicTurnHistoryScalar> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(obj, SCALAR_PUBLIC_HISTORY_KEYS) {
        return Err(LoweringError::native(format!(
            "{label} scalar_effect_amount has unexpected or missing keys"
        )));
    }
    let kind = exact_str(require_field(obj, "kind", label)?, &format!("{label}.kind"))?;
    if kind != "scalar_effect_amount" {
        return Err(LoweringError::native(format!(
            "{label}.kind must be `scalar_effect_amount`, got `{kind}`"
        )));
    }
    let origin = exact_str(
        require_field(obj, "origin", label)?,
        &format!("{label}.origin"),
    )?;
    if origin != "public_turn_history" {
        return Err(LoweringError::native(format!(
            "{label}.origin `{origin}` is not supported in multi-target modifier"
        )));
    }
    if !require_field(obj, "characteristic", label)?.is_null() {
        return Err(LoweringError::native(format!(
            "{label}.characteristic must be null for public_turn_history"
        )));
    }
    let sv = exact_u32(
        require_field(obj, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 1 for scalar_effect_amount"
        )));
    }
    let binding_id = exact_str(
        require_field(obj, "binding_id", label)?,
        &format!("{label}.binding_id"),
    )?;
    if binding_id.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.binding_id must be non-empty"
        )));
    }
    let history_fact = exact_str(
        require_field(obj, "history_fact", label)?,
        &format!("{label}.history_fact"),
    )?;
    if history_fact.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.history_fact must be non-empty"
        )));
    }
    let coefficient = exact_i32(
        require_field(obj, "coefficient", label)?,
        &format!("{label}.coefficient"),
    )?;
    if coefficient == 0 {
        return Err(LoweringError::native(format!(
            "{label}.coefficient must be non-zero"
        )));
    }
    Ok(DynamicTurnHistoryScalar {
        binding_id: binding_id.to_owned(),
        coefficient,
        history_fact: history_fact.to_owned(),
        origin: origin.to_owned(),
        schema_version: sv,
    })
}

fn parse_stat_delta(power_val: &Value, toughness_val: &Value) -> LoweringResult<StatDeltaSpec> {
    if power_val.is_i64() && toughness_val.is_i64() {
        return Ok(StatDeltaSpec::Fixed {
            power: exact_i32(power_val, "power")?,
            toughness: exact_i32(toughness_val, "toughness")?,
        });
    }
    if power_val.is_object() && toughness_val.is_object() {
        let power = parse_dynamic_history_scalar(power_val, "power")?;
        let toughness = parse_dynamic_history_scalar(toughness_val, "toughness")?;
        return Ok(StatDeltaSpec::Dynamic { power, toughness });
    }
    Err(LoweringError::native(
        "modifier `power` and `toughness` must both be i32 integers or both be scalar_effect_amount objects",
    ))
}

fn parse_color_list(value: &Value, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if items.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    let mut colors = Vec::with_capacity(items.len());
    let mut seen = BTreeSet::new();
    for item in items {
        let sym = exact_str(item, label)?;
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("{label} contains unsupported color symbol `{sym}`"))
        })?;
        if !seen.insert(color) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate color `{sym}`"
            )));
        }
        colors.push(color);
    }
    Ok(colors)
}

fn parse_animate_characteristics(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<AnimateWhileTappedSpec> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("characteristics must be a JSON object"))?;
    if !has_exact_keys(obj, ANIMATE_CHAR_KEYS) {
        return Err(LoweringError::native(
            "animate characteristics has unexpected or missing keys",
        ));
    }
    let sv = exact_u32(
        require_field(obj, "schema_version", "characteristics")?,
        "characteristics.schema_version",
    )?;
    if sv != 2 {
        return Err(LoweringError::native(
            "animate characteristics.schema_version must be 2",
        ));
    }
    let card_types_raw = require_field(obj, "card_types", "characteristics")?
        .as_array()
        .ok_or_else(|| LoweringError::native("characteristics.card_types must be an array"))?;
    if card_types_raw.is_empty() {
        return Err(LoweringError::native(
            "characteristics.card_types must be non-empty",
        ));
    }
    let mut card_types = Vec::with_capacity(card_types_raw.len());
    for item in card_types_raw {
        card_types.push(parse_card_type_strict(
            exact_str(item, "characteristics.card_types")?,
            "characteristics.card_types",
        )?);
    }
    let colors = match require_field(obj, "colors", "characteristics")? {
        Value::Null => None,
        v => Some(parse_color_list(v, "characteristics.colors")?),
    };
    let creature_subtypes = match require_field(obj, "creature_subtypes", "characteristics")? {
        Value::Null => None,
        Value::Array(items) => {
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                let s = exact_str(item, "characteristics.creature_subtypes")?;
                if s.is_empty() {
                    return Err(LoweringError::native(
                        "characteristics.creature_subtypes entries must be non-empty",
                    ));
                }
                out.push(s.to_owned());
            }
            Some(out)
        }
        _ => {
            return Err(LoweringError::native(
                "characteristics.creature_subtypes must be null or array",
            ));
        }
    };
    let keywords = lower_modifier_keywords(
        require_field(obj, "keywords", "characteristics")?,
        schema_version,
    )?;
    validate_unique_keywords(&keywords, "characteristics.keywords")?;
    Ok(AnimateWhileTappedSpec {
        base_power: exact_i32(
            require_field(obj, "base_power", "characteristics")?,
            "characteristics.base_power",
        )?,
        base_toughness: exact_i32(
            require_field(obj, "base_toughness", "characteristics")?,
            "characteristics.base_toughness",
        )?,
        card_types,
        colors,
        creature_subtypes,
        keywords,
        remove_all_abilities: exact_bool(
            require_field(obj, "remove_all_abilities", "characteristics")?,
            "characteristics.remove_all_abilities",
        )?,
        retain_creature_subtypes: exact_bool(
            require_field(obj, "retain_creature_subtypes", "characteristics")?,
            "characteristics.retain_creature_subtypes",
        )?,
        retain_types: exact_bool(
            require_field(obj, "retain_types", "characteristics")?,
            "characteristics.retain_types",
        )?,
        schema_version: sv,
    })
}

/// Strict parser for `apply_source_characteristics_until_end_of_turn` when `cards == "$targets"`
/// or `while_source_remains_tapped` is present.
pub(crate) fn parse_apply_source_characteristics_multi(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<MultiTargetModifierSpec> {
    require_v6(
        schema_version,
        "apply_source_characteristics_until_end_of_turn (multi/tapped)",
    )?;
    let op = exact_str(require_field(map, "op", "modifier")?, "op")?;
    if op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "expected op `apply_source_characteristics_until_end_of_turn`, got `{op}`"
        )));
    }
    let inst_sv = exact_u32(
        require_field(map, "schema_version", "modifier")?,
        "schema_version",
    )?;

    if has_exact_keys(map, BASE_MULTI_KEYS)
        || has_exact_keys(map, TAPPED_MULTI_KEYS)
        || has_exact_keys(map, UNTIL_NEXT_TURN_MULTI_KEYS)
        || has_exact_keys(map, ANNOUNCED_MULTI_KEYS)
    {
        if inst_sv != 6 {
            return Err(LoweringError::native(format!(
                "multi-target stats/keyword modifier expects schema_version 6, got {inst_sv}"
            )));
        }
        let cards = exact_str(require_field(map, "cards", "modifier")?, "cards")?;
        if cards != TARGETS_SENTINEL {
            return Err(LoweringError::native(format!(
                "multi-target modifier requires `cards: \"{TARGETS_SENTINEL}\"`, got `{cards}`"
            )));
        }
        let stats = parse_stat_delta(
            require_field(map, "power", "modifier")?,
            require_field(map, "toughness", "modifier")?,
        )?;
        let keywords =
            lower_modifier_keywords(require_field(map, "keywords", "modifier")?, schema_version)?;
        validate_unique_keywords(&keywords, "keywords")?;
        if let StatDeltaSpec::Fixed { power, toughness } = &stats {
            if *power == 0 && *toughness == 0 && keywords.is_empty() {
                return Err(LoweringError::native(
                    "multi-target modifier must change power/toughness or grant at least one keyword",
                ));
            }
        }
        let maximum_targets = parse_maximum_targets(
            require_field(map, "maximum_targets", "modifier")?,
            "maximum_targets",
        )?;
        let announced_target_count = match map.get("announced_target_count") {
            Some(v) => exact_bool(v, "announced_target_count")?,
            None => false,
        };
        let duration = if map.contains_key("while_source_remains_tapped") {
            if !exact_bool(
                require_field(map, "while_source_remains_tapped", "modifier")?,
                "while_source_remains_tapped",
            )? {
                return Err(LoweringError::native(
                    "`while_source_remains_tapped` must be true when present",
                ));
            }
            MultiModifierDuration::WhileSourceRemainsTapped
        } else if map.contains_key("until_controller_next_turn") {
            if !exact_bool(
                require_field(map, "until_controller_next_turn", "modifier")?,
                "until_controller_next_turn",
            )? {
                return Err(LoweringError::native(
                    "`until_controller_next_turn` must be true when present",
                ));
            }
            MultiModifierDuration::UntilControllerNextTurn
        } else {
            MultiModifierDuration::UntilEndOfTurn
        };
        return Ok(MultiTargetModifierSpec::StatsAndKeywords {
            stats,
            keywords,
            maximum_targets,
            announced_target_count,
            duration,
            schema_version: inst_sv,
        });
    }

    if has_exact_keys(map, COLOR_SET_MULTI_KEYS) {
        if inst_sv != 23 {
            return Err(LoweringError::native(format!(
                "color_mode multi-target modifier expects schema_version 23, got {inst_sv}"
            )));
        }
        if exact_str(require_field(map, "cards", "modifier")?, "cards")? != TARGETS_SENTINEL {
            return Err(LoweringError::native(
                "color_mode multi-target modifier requires `cards: \"$targets\"`",
            ));
        }
        if exact_str(require_field(map, "color_mode", "modifier")?, "color_mode")? != "set" {
            return Err(LoweringError::native(
                "color_mode multi-target modifier requires `color_mode: \"set\"`",
            ));
        }
        if exact_str(require_field(map, "duration", "modifier")?, "duration")?
            != "until_end_of_turn"
        {
            return Err(LoweringError::native(
                "color_mode multi-target modifier requires `duration: \"until_end_of_turn\"`",
            ));
        }
        let announced_target_count = exact_bool(
            require_field(map, "announced_target_count", "modifier")?,
            "announced_target_count",
        )?;
        let colors = parse_color_list(require_field(map, "colors", "modifier")?, "colors")?;
        let maximum_targets = parse_maximum_targets(
            require_field(map, "maximum_targets", "modifier")?,
            "maximum_targets",
        )?;
        return Ok(MultiTargetModifierSpec::SetColors {
            colors,
            maximum_targets,
            announced_target_count,
            duration: MultiModifierDuration::UntilEndOfTurn,
            schema_version: inst_sv,
        });
    }

    if has_exact_keys(map, SWITCH_PT_MULTI_KEYS) {
        if inst_sv != 12 {
            return Err(LoweringError::native(format!(
                "switch P/T multi-target modifier expects schema_version 12, got {inst_sv}"
            )));
        }
        if exact_str(require_field(map, "cards", "modifier")?, "cards")? != TARGETS_SENTINEL {
            return Err(LoweringError::native(
                "switch P/T multi-target modifier requires `cards: \"$targets\"`",
            ));
        }
        let announced_target_count = exact_bool(
            require_field(map, "announced_target_count", "modifier")?,
            "announced_target_count",
        )?;
        let maximum_targets = parse_maximum_targets(
            require_field(map, "maximum_targets", "modifier")?,
            "maximum_targets",
        )?;
        return Ok(MultiTargetModifierSpec::SwitchPowerToughness {
            maximum_targets,
            announced_target_count,
            duration: MultiModifierDuration::UntilEndOfTurn,
            schema_version: inst_sv,
        });
    }

    if has_exact_keys(map, PREDICATE_TAPPED_KEYS) {
        if inst_sv != 13 {
            return Err(LoweringError::native(format!(
                "predicate while-source-tapped modifier expects schema_version 13, got {inst_sv}"
            )));
        }
        if !exact_bool(
            require_field(map, "while_source_remains_tapped", "modifier")?,
            "while_source_remains_tapped",
        )? {
            return Err(LoweringError::native(
                "`while_source_remains_tapped` must be true",
            ));
        }
        let chars = require_field(map, "characteristics", "modifier")?
            .as_object()
            .ok_or_else(|| LoweringError::native("characteristics must be a JSON object"))?;
        if !has_exact_keys(chars, PREDICATE_CHAR_KEYS) {
            return Err(LoweringError::native(
                "predicate modifier characteristics must have exact keys `power`, `toughness`",
            ));
        }
        let power = exact_i32(require_field(chars, "power", "characteristics")?, "power")?;
        let toughness = exact_i32(
            require_field(chars, "toughness", "characteristics")?,
            "toughness",
        )?;
        if power == 0 && toughness == 0 {
            return Err(LoweringError::native(
                "predicate modifier must change power or toughness",
            ));
        }
        let predicate = lower_object_predicate_ext(
            require_field(map, "predicate", "modifier")?,
            None,
            None,
            None,
            schema_version,
            true,
            true,
            false,
        )?;
        return Ok(MultiTargetModifierSpec::PredicateWhileTapped {
            power,
            toughness,
            predicate,
            schema_version: inst_sv,
        });
    }

    if has_exact_keys(map, ANIMATE_TAPPED_KEYS) {
        if inst_sv != 2 {
            return Err(LoweringError::native(format!(
                "animate while-source-tapped modifier expects schema_version 2, got {inst_sv}"
            )));
        }
        if exact_str(require_field(map, "card", "modifier")?, "card")? != SINGLE_TARGET_SENTINEL {
            return Err(LoweringError::native(
                "animate while-source-tapped modifier requires `card: \"$target.0\"`",
            ));
        }
        if !exact_bool(
            require_field(map, "while_source_remains_tapped", "modifier")?,
            "while_source_remains_tapped",
        )? {
            return Err(LoweringError::native(
                "`while_source_remains_tapped` must be true",
            ));
        }
        let characteristics = parse_animate_characteristics(
            require_field(map, "characteristics", "modifier")?,
            schema_version,
        )?;
        return Ok(MultiTargetModifierSpec::AnimateTargetWhileTapped {
            characteristics,
            schema_version: inst_sv,
        });
    }

    Err(LoweringError::native(
        "unsupported multi-target or while_source_remains_tapped modifier shape",
    ))
}

/// Strict parser for `modify_stats_until_end_of_turn` with `cards: "$targets"`
/// (*Sea Hag // Aquatic Ingress*).
pub(crate) fn parse_modify_stats_multi_target(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<MultiTargetModifierSpec> {
    require_v6(
        schema_version,
        "modify_stats_until_end_of_turn (cards: \"$targets\")",
    )?;
    if !has_exact_keys(map, MODIFY_STATS_MULTI_KEYS) {
        return Err(LoweringError::native(
            "modify_stats_until_end_of_turn multi-target requires exact keys `op`, `cards`, `power`, `toughness`",
        ));
    }
    if exact_str(require_field(map, "op", "modifier")?, "op")? != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(
            "expected op `modify_stats_until_end_of_turn`",
        ));
    }
    if exact_str(require_field(map, "cards", "modifier")?, "cards")? != TARGETS_SENTINEL {
        return Err(LoweringError::native(
            "modify_stats_until_end_of_turn multi-target requires `cards: \"$targets\"`",
        ));
    }
    let power = exact_i32(require_field(map, "power", "modifier")?, "power")?;
    let toughness = exact_i32(require_field(map, "toughness", "modifier")?, "toughness")?;
    if power == 0 && toughness == 0 {
        return Err(LoweringError::native(
            "modify_stats_until_end_of_turn multi-target must change power or toughness",
        ));
    }
    Ok(MultiTargetModifierSpec::ModifyStatsUntilEndOfTurn { power, toughness })
}

/// Strict parser for non-modifier `while_source_remains_tapped: true` instructions
/// (`tap` on `$target.0`, `set_public_tap_state` with `source: "$source"`).
pub(crate) fn parse_while_source_remains_tapped_rider(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<WhileSourceTappedRiderSpec> {
    require_v6(schema_version, "while_source_remains_tapped rider")?;
    if !exact_bool(
        require_field(map, "while_source_remains_tapped", "rider")?,
        "while_source_remains_tapped",
    )? {
        return Err(LoweringError::native(
            "`while_source_remains_tapped` must be true",
        ));
    }
    let op = exact_str(require_field(map, "op", "rider")?, "op")?;
    match op {
        "tap" => {
            if !has_exact_keys(map, TAP_WHILE_TAPPED_KEYS) {
                return Err(LoweringError::native(
                    "tap while_source_remains_tapped requires exact keys `op`, `card`, `while_source_remains_tapped`",
                ));
            }
            let card = exact_str(require_field(map, "card", "rider")?, "card")?;
            if card != SINGLE_TARGET_SENTINEL {
                return Err(LoweringError::native(format!(
                    "tap while_source_remains_tapped requires `card: \"{SINGLE_TARGET_SENTINEL}\"`, got `{card}`"
                )));
            }
            Ok(WhileSourceTappedRiderSpec::TapTarget {
                card: card.to_owned(),
            })
        }
        "set_public_tap_state" => {
            if !has_exact_keys(map, SET_PUBLIC_TAP_WHILE_TAPPED_KEYS) {
                return Err(LoweringError::native(
                    "set_public_tap_state while_source_remains_tapped has unexpected or missing keys",
                ));
            }
            let source = exact_str(require_field(map, "source", "rider")?, "source")?;
            if source != SOURCE_SENTINEL {
                return Err(LoweringError::native(format!(
                    "set_public_tap_state while_source_remains_tapped requires `source: \"{SOURCE_SENTINEL}\"`, got `{source}`"
                )));
            }
            let tapped = exact_bool(require_field(map, "tapped", "rider")?, "tapped")?;
            if !tapped {
                return Err(LoweringError::native(
                    "set_public_tap_state while_source_remains_tapped requires `tapped: true`",
                ));
            }
            Ok(WhileSourceTappedRiderSpec::SetPublicTapState { tapped })
        }
        other => Err(LoweringError::native(format!(
            "unsupported op `{other}` for while_source_remains_tapped rider"
        ))),
    }
}

/// Fail-closed native lowering entrypoint for `apply_source_characteristics_until_end_of_turn`
/// (`cards: "$targets"` or `while_source_remains_tapped`).
///
/// Emits:
/// - `Operation::ModifyTarget` when strictly lossless for a single target (`maximum_targets == 1`,
///   `targets.len() == 1`, fixed P/T, `UntilEndOfTurn`, no `announced_target_count`),
/// - `Operation::ModifyTargets` when strictly lossless for `maximum_targets` in `2..=5` and
///   `targets.len() == maximum_targets` (fixed P/T, `UntilEndOfTurn`, no `announced_target_count`).
///
/// Never fabricates target slots that `targets.rs` did not emit. All other shapes
/// (`WhileSourceRemainsTapped`, `UntilControllerNextTurn`, `color_mode`, `SwitchPowerToughness`,
/// dynamic turn-history P/T, `announced_target_count`, unaligned slot counts, `maximum_targets > 5`)
/// fail closed with an exact diagnostic naming the missing runtime primitive or slot mismatch.
pub(crate) fn has_announced_fixed_modifier(node: &Value) -> bool {
    node.get("op").and_then(Value::as_str) == Some("apply_source_characteristics_until_end_of_turn")
        && node.get("schema_version").and_then(Value::as_u64) == Some(6)
        && node.get("announced_target_count").and_then(Value::as_bool) == Some(true)
        && node.pointer("/maximum_targets/kind").and_then(Value::as_str)
            .is_some_and(|kind| matches!(kind, "cast_x_effect_amount" | "selected_target_count"))
}

pub(crate) fn lower_announced_fixed_modifier(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    node: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| LoweringError::native("missing modifier spell"))?;
    let [group] = groups else {
        return Err(LoweringError::native("announced modifier requires one target group"));
    };
    let spell = crate::lowering::context::is_spell_source(ctx);
    let hand_channel = !spell && crate::lowering::activations::verified_hand_channel_x(ctx)?;
    if ctx.schema_version < 6 || !(spell || hand_channel) || !targets.is_empty()
        || group.id.0 != 0 || group.division.is_some() || group.division_spec.is_some()
        || ability.effects.as_slice() != std::slice::from_ref(node)
        || ctx.has_instruction_children()
        || !["continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set", "target.revalidate_resolution"]
            .into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(LoweringError::native("announced modifier lacks its closed resolving spell"));
    }
    let raw = node.as_object().ok_or_else(|| LoweringError::native("invalid modifier operands"))?;
    let MultiTargetModifierSpec::StatsAndKeywords {
        stats: StatDeltaSpec::Fixed { power, toughness }, keywords,
        maximum_targets, announced_target_count: true,
        duration: MultiModifierDuration::UntilEndOfTurn, schema_version: 6,
    } = parse_apply_source_characteristics_multi(raw, ctx.schema_version)?
    else { return Err(LoweringError::native("announced modifier needs fixed stats or keywords")) };
    let price = if hand_channel {
        crate::lowering::activations::lower_object_costs(ctx, ability)?
    } else {
        crate::lowering::costs::lower_spell_cost(ctx, ability)?
    }.ok_or_else(|| LoweringError::native("announced modifier lacks a price"))?;
    let valid_count = match (group.count, maximum_targets) {
        (TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
         MaximumTargetsSpec::CastXEffectAmount { coefficient: 1, schema_version: 1 }) =>
            price.x_units > 0 && ability.has_capability("target.cardinality.mana_announced_x"),
        (TargetCount::AnyNumber { minimum: 0 }, MaximumTargetsSpec::SelectedTargetCount { schema_version: 1 }) =>
            spell && price.per_target_mana.is_some() && ability.has_capability("target.cardinality.any_number"),
        _ => false,
    };
    if !valid_count {
        return Err(LoweringError::native("announced modifier target count differs from its price"));
    }
    let modifier = Modifier {
        power, toughness, keywords, remove_keywords: vec![], protection: vec![], granted_abilities: vec![],
    };
    let op = Operation::ModifyAnnouncedCreatures { modifier };
    op.validate().map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(op)
}

pub(crate) fn lower_multi_target_modifier_v6(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    schema_version: u16,
) -> LoweringResult<Operation> {
    let spec = parse_apply_source_characteristics_multi(map, schema_version)?;
    match spec {
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { power, toughness },
            keywords,
            maximum_targets: MaximumTargetsSpec::Fixed(1),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } if targets.len() == 1 => {
            let modifier = Modifier {
                granted_abilities: Vec::new(),
                power,
                toughness,
                keywords,
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if !modifier.is_valid() {
                return Err(LoweringError::native(
                    "modifier must change stats or grant a keyword",
                ));
            }
            Ok(Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            })
        }
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { power, toughness },
            keywords,
            maximum_targets: MaximumTargetsSpec::Fixed(max),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } if (2..=5).contains(&max) && targets.len() == max as usize => {
            let modifier = Modifier {
                granted_abilities: Vec::new(),
                power,
                toughness,
                keywords,
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if !modifier.is_valid() {
                return Err(LoweringError::native(
                    "modifier must change stats or grant a keyword",
                ));
            }
            let slot_indices: Vec<u8> = (0..targets.len() as u8).collect();
            let op = Operation::ModifyTargets {
                targets: slot_indices,
                modifier,
                up_to: None,
                condition: None,
            };
            op.validate().map_err(|e| {
                LoweringError::native(format!("invalid ModifyTargets operation: {}", e.detail))
            })?;
            Ok(op)
        }
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { .. },
            maximum_targets: MaximumTargetsSpec::Fixed(max),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } if (2..=5).contains(&max) => Err(LoweringError::native(format!(
            "multi-target modifier (maximum_targets={max}, target_slots={}) requires aligned target slots for `Operation::ModifyTargets`",
            targets.len()
        ))),
        MultiTargetModifierSpec::StatsAndKeywords {
            duration: MultiModifierDuration::WhileSourceRemainsTapped,
            ..
        } => Err(LoweringError::native(
            "multi-target/source-tapped modifier requires missing runtime primitive `ModifierDuration::WhileSourceRemainsTapped`",
        )),
        MultiTargetModifierSpec::StatsAndKeywords {
            duration: MultiModifierDuration::UntilControllerNextTurn,
            ..
        } => Err(LoweringError::native(
            "modifier requires missing runtime primitive `ModifierDuration::UntilControllerNextTurn`",
        )),
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Dynamic { .. },
            ..
        } => Err(LoweringError::native(
            "dynamic public_turn_history P/T multi-target modifier requires missing runtime primitive `Operation::ModifyTargetsDynamic`",
        )),
        MultiTargetModifierSpec::StatsAndKeywords { .. } => Err(LoweringError::native(
            "multi-target modifier requires missing runtime primitive `Operation::ModifyTargets`",
        )),
        MultiTargetModifierSpec::SetColors { .. } => Err(LoweringError::native(
            "color_mode multi-target modifier requires missing runtime primitive `Operation::SetTargetsColors`",
        )),
        MultiTargetModifierSpec::SwitchPowerToughness { .. } => Err(LoweringError::native(
            "switch P/T multi-target modifier requires missing runtime primitive `Operation::SwitchTargetsPowerToughness`",
        )),
        MultiTargetModifierSpec::PredicateWhileTapped { .. } => Err(LoweringError::native(
            "predicate modifier while source remains tapped requires missing runtime primitive `ModifierDuration::WhileSourceRemainsTapped`",
        )),
        MultiTargetModifierSpec::AnimateTargetWhileTapped { .. } => Err(LoweringError::native(
            "animate modifier while source remains tapped requires missing runtime primitive `ModifierDuration::WhileSourceRemainsTapped`",
        )),
        MultiTargetModifierSpec::ModifyStatsUntilEndOfTurn { .. } => Err(LoweringError::native(
            "multi-target modify_stats_until_end_of_turn requires missing runtime primitive `Operation::ModifyTargets`",
        )),
    }
}

fn lower_dynamic_turn_history_amount(scalar: &DynamicTurnHistoryScalar) -> LoweringResult<AmountExpr> {
    if scalar.origin != "public_turn_history" || scalar.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported dynamic modifier scalar origin `{}` (schema_version={})",
            scalar.origin, scalar.schema_version
        )));
    }
    if scalar.coefficient == 0 {
        return Err(LoweringError::native(
            "dynamic modifier scalar coefficient must be non-zero",
        ));
    }
    let metric = match scalar.history_fact.as_str() {
        "life_gained" | "life_gained_this_turn" => TurnMetric::LifeGained {
            scope: ZoneScope::Controller,
        },
        other => {
            return Err(LoweringError::native(format!(
                "unsupported dynamic turn-history modifier fact `{other}`"
            )));
        }
    };
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|e| LoweringError::native(e.to_string()))?;
    let base = AmountExpr::PublicQuery {
        quantity,
        read: ObjectRead::Current,
    };
    if scalar.coefficient == 1 {
        return Ok(base);
    }
    let arithmetic = AmountArithmetic {
        multiplier: scalar.coefficient,
        ..AmountArithmetic::default()
    };
    arithmetic
        .validate()
        .map_err(|e| LoweringError::native(e.to_string()))?;
    Ok(AmountExpr::Adjusted {
        expr: Box::new(base),
        arithmetic,
    })
}

fn is_battlefield_permanent_target(requirement: &TargetRequirement) -> bool {
    match requirement {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker => true,
        TargetRequirement::Object { predicate } => predicate.zones == [Zone::Battlefield],
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
        }
        _ => false,
    }
}

/// Lower `apply_source_characteristics_until_end_of_turn` (`cards: "$targets"`)
/// backed by a single [`TargetGroup`] carrying `TargetCount::UpTo(max)` or
/// `TargetCount::Range { minimum, maximum }`.
///
/// Expands target slots to `0..max as u8` with `up_to: Some(max as u32)`, capped
/// strictly within `Operation::ModifyTargets::validate()` (`1..=5`). Fails closed
/// on dynamic counts, non-fixed P/T, non-EOT durations, announced counts, multiple
/// groups, non-empty flat `targets`, division specs, mismatched `maximum_targets`,
/// or `max > 5`.
pub(crate) fn lower_targeted_attack_flying(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::CombatStateFilter;
    let [group] = groups else {
        return Err(LoweringError::native("attacker flying requires one announced group"));
    };
    let expected = serde_json::json!({
        "op":"apply_source_characteristics_until_end_of_turn","cards":"$targets","maximum_targets":7,
        "power":0,"toughness":0,"keywords":["Flying"],"schema_version":6,
    });
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !crate::lowering::context::is_event_zone(ctx, "creature.attacks", "battlefield")
        || expected.as_object() != Some(map) || !targets.is_empty()
        || group.id.0 != 0 || group.count != TargetCount::up_to(7)
        || group.division.is_some() || group.division_spec.is_some()
        || !matches!(&group.requirement, TargetRequirement::Object { predicate }
            if predicate.zones == [Zone::Battlefield] && predicate.types_any == [CardType::Creature]
                && predicate.combat_state == Some(CombatStateFilter::Attacking))
        || ![
            "combat.block.flying", "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_target_characteristic_set", "target.revalidate_resolution",
            "trigger.event.normalized_self_attack",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(LoweringError::native("flying grant requires the exact self-attack and up-to-seven attacking creatures"));
    }
    Ok(Operation::GrantFlyingToAnnouncedAttackers)
}

pub(crate) fn requires_modal_creature_modifier_group(schema: &Value, effects: &[Value]) -> bool {
    let [effect] = effects else { return false };
    let Some(map) = effect.as_object() else { return false };
    if *schema != serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "zones":["battlefield"], "up_to":2,
    }) && *schema != serde_json::json!({
        "categories":["permanent"], "types_any":["creature"], "zones":["battlefield"], "min":1, "max":2,
    }) {
        return false;
    }
    matches!(parse_apply_source_characteristics_multi(map, 6), Ok(
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { .. },
            maximum_targets: MaximumTargetsSpec::Fixed(2),
            duration: MultiModifierDuration::UntilEndOfTurn,
            announced_target_count: false,
            schema_version: 6,
            ..
        }))
}

pub(crate) fn lower_multi_target_modifier_with_group(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    schema_version: u16,
) -> LoweringResult<Operation> {
    if target_groups.is_empty() {
        return lower_multi_target_modifier_v6(map, targets, schema_version);
    }
    require_v6(
        schema_version,
        "apply_source_characteristics_until_end_of_turn (target_groups)",
    )?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "multi-target modifier cannot mix flat targets with target_groups",
        ));
    }
    let [group] = target_groups else {
        return Err(LoweringError::native(format!(
            "multi-target modifier ranged target_groups requires exactly 1 group, got {}",
            target_groups.len()
        )));
    };
    if group.division.is_some() || group.division_spec.is_some() {
        return Err(LoweringError::native(
            "multi-target modifier does not support divided target groups",
        ));
    }
    let max = match group.count {
        TargetCount::UpTo(max) => max,
        TargetCount::Range { minimum, maximum } if minimum <= maximum => maximum,
        other => {
            return Err(LoweringError::native(format!(
                "multi-target modifier requires target group count `UpTo` or `Range`, got {other:?}"
            )));
        }
    };
    if max == 0 || max > 5 {
        return Err(LoweringError::native(format!(
            "multi-target modifier target group max={max} exceeds Operation::ModifyTargets 5-slot cap"
        )));
    }
    if !is_battlefield_permanent_target(&group.requirement) {
        return Err(LoweringError::native(
            "multi-target modifier requires battlefield permanent targets",
        ));
    }
    let spec = parse_apply_source_characteristics_multi(map, schema_version)?;
    match spec {
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { power, toughness },
            keywords,
            maximum_targets: MaximumTargetsSpec::Fixed(spec_max),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } if spec_max == u32::from(max) => {
            let modifier = Modifier {
                granted_abilities: Vec::new(),
                power,
                toughness,
                keywords,
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if !modifier.is_valid() {
                return Err(LoweringError::native(
                    "modifier must change stats or grant a keyword",
                ));
            }
            let op = Operation::ModifyTargets {
                targets: (0..max as u8).collect(),
                modifier,
                up_to: Some(u32::from(max)),
                condition: None,
            };
            op.validate().map_err(|e| {
                LoweringError::native(format!("invalid ModifyTargets operation: {}", e.detail))
            })?;
            Ok(op)
        }
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Dynamic { power, toughness },
            keywords,
            maximum_targets: MaximumTargetsSpec::Fixed(1),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } if max == 1 && matches!(group.count,
            TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 }) => {
            let power = lower_dynamic_turn_history_amount(&power)?;
            let toughness = lower_dynamic_turn_history_amount(&toughness)?;
            let op = Operation::ModifyTargetDynamic {
                target: 0,
                power,
                toughness,
                keywords,
                up_to: Some(1),
                condition: None,
            };
            op.validate().map_err(|e| {
                LoweringError::native(format!("invalid ModifyTargetDynamic operation: {}", e.detail))
            })?;
            Ok(op)
        }
        MultiTargetModifierSpec::StatsAndKeywords {
            stats: StatDeltaSpec::Fixed { .. },
            maximum_targets: MaximumTargetsSpec::Fixed(spec_max),
            announced_target_count: false,
            duration: MultiModifierDuration::UntilEndOfTurn,
            ..
        } => Err(LoweringError::native(format!(
            "multi-target modifier `maximum_targets` ({spec_max}) does not match target group max={max}"
        ))),
        _ => Err(LoweringError::native(
            "multi-target modifier ranged target_groups requires fixed P/T, until_end_of_turn, and no announced_target_count",
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("expected object").clone()
    }

    #[test]
    fn parses_fixed_multi_target_and_enforces_v6_gate() {
        let abandon_reason = as_map(json!({
            "cards": "$targets",
            "keywords": ["First Strike"],
            "maximum_targets": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 1,
            "schema_version": 6,
            "toughness": 0
        }));
        assert!(parse_apply_source_characteristics_multi(&abandon_reason, 5).is_err());

        let parsed = parse_apply_source_characteristics_multi(&abandon_reason, 6)
            .expect("v6 should parse Abandon Reason");
        assert_eq!(
            parsed,
            MultiTargetModifierSpec::StatsAndKeywords {
                stats: StatDeltaSpec::Fixed {
                    power: 1,
                    toughness: 0,
                },
                keywords: vec![Keyword::FirstStrike],
                maximum_targets: MaximumTargetsSpec::Fixed(2),
                announced_target_count: false,
                duration: MultiModifierDuration::UntilEndOfTurn,
                schema_version: 6,
            }
        );

        let err = lower_multi_target_modifier_v6(&abandon_reason, &[], 6)
            .expect_err("unaligned multi-target op must fail closed without fabricating slots");
        assert!(err.message.contains("Operation::ModifyTargets"));
    }

    #[test]
    fn lowers_fixed_multi_target_when_slots_match_and_rejects_unaligned_or_over_limit() {
        let sick_and_tired = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": -1,
            "schema_version": 6,
            "toughness": -1
        }));
        let lowered = lower_multi_target_modifier_v6(
            &sick_and_tired,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            6,
        )
        .expect("Sick and Tired with 2 aligned slots should lower to Operation::ModifyTargets");
        assert_eq!(
            lowered,
            Operation::ModifyTargets {
                targets: vec![0, 1],
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: -1,
                    toughness: -1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: None,
                condition: None,
            }
        );

        let err_unaligned = lower_multi_target_modifier_v6(
            &sick_and_tired,
            &[TargetRequirement::Creature],
            6,
        )
        .expect_err("single slot for maximum_targets=2 must fail closed without fabricating slot 1");
        assert!(err_unaligned.message.contains("Operation::ModifyTargets"));

        let five_targets = as_map(json!({
            "cards": "$targets",
            "keywords": ["Flying"],
            "maximum_targets": 5,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "schema_version": 6,
            "toughness": 0
        }));
        let lowered_five = lower_multi_target_modifier_v6(
            &five_targets,
            &vec![TargetRequirement::Creature; 5],
            6,
        )
        .expect("5 aligned slots should lower to Operation::ModifyTargets");
        assert_eq!(
            lowered_five,
            Operation::ModifyTargets {
                targets: vec![0, 1, 2, 3, 4],
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Flying],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: None,
                condition: None,
            }
        );

        let six_targets = as_map(json!({
            "cards": "$targets",
            "keywords": ["Flying"],
            "maximum_targets": 6,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "schema_version": 6,
            "toughness": 0
        }));
        let err_six = lower_multi_target_modifier_v6(
            &six_targets,
            &vec![TargetRequirement::Creature; 6],
            6,
        )
        .expect_err("maximum_targets=6 exceeds Operation::ModifyTargets 5-slot cap");
        assert!(err_six.message.contains("Operation::ModifyTargets"));

        let single_target = as_map(json!({
            "cards": "$targets",
            "keywords": ["First Strike"],
            "maximum_targets": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 1,
            "schema_version": 6,
            "toughness": 0
        }));
        let lowered_single = lower_multi_target_modifier_v6(
            &single_target,
            &[TargetRequirement::Creature],
            6,
        )
        .expect("maximum_targets=1 with 1 slot should still lower to Operation::ModifyTarget");
        assert_eq!(
            lowered_single,
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            }
        );
    }

    #[test]
    fn parses_while_source_remains_tapped_modifier_and_fails_closed() {
        let battle_gear = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 2,
            "schema_version": 6,
            "toughness": -2,
            "while_source_remains_tapped": true
        }));
        let parsed = parse_apply_source_characteristics_multi(&battle_gear, 6)
            .expect("Ashnod's Battle Gear should parse");
        assert_eq!(
            parsed,
            MultiTargetModifierSpec::StatsAndKeywords {
                stats: StatDeltaSpec::Fixed {
                    power: 2,
                    toughness: -2,
                },
                keywords: vec![],
                maximum_targets: MaximumTargetsSpec::Fixed(1),
                announced_target_count: false,
                duration: MultiModifierDuration::WhileSourceRemainsTapped,
                schema_version: 6,
            }
        );
        let err = lower_multi_target_modifier_v6(&battle_gear, &[], 6)
            .expect_err("while_source_remains_tapped must fail closed");
        assert!(err.message.contains("WhileSourceRemainsTapped"));
    }

    #[test]
    fn parses_announced_cast_x_color_set_and_switch_pt_variants() {
        let part_water = as_map(json!({
            "announced_target_count": true,
            "cards": "$targets",
            "keywords": ["Islandwalk"],
            "maximum_targets": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "schema_version": 6,
            "toughness": 0
        }));
        assert!(matches!(
            parse_apply_source_characteristics_multi(&part_water, 6).expect("Part Water"),
            MultiTargetModifierSpec::StatsAndKeywords {
                maximum_targets: MaximumTargetsSpec::CastXEffectAmount {
                    coefficient: 1,
                    schema_version: 1
                },
                announced_target_count: true,
                ..
            }
        ));

        let dwarven_song = as_map(json!({
            "announced_target_count": true,
            "cards": "$targets",
            "color_mode": "set",
            "colors": ["R"],
            "duration": "until_end_of_turn",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 23
        }));
        assert_eq!(
            parse_apply_source_characteristics_multi(&dwarven_song, 6).expect("Dwarven Song"),
            MultiTargetModifierSpec::SetColors {
                colors: vec![ManaColor::Red],
                maximum_targets: MaximumTargetsSpec::SelectedTargetCount { schema_version: 1 },
                announced_target_count: true,
                duration: MultiModifierDuration::UntilEndOfTurn,
                schema_version: 23,
            }
        );

        let inversion = as_map(json!({
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12
        }));
        assert_eq!(
            parse_apply_source_characteristics_multi(&inversion, 6).expect("Inversion Behemoth"),
            MultiTargetModifierSpec::SwitchPowerToughness {
                maximum_targets: MaximumTargetsSpec::SelectedTargetCount { schema_version: 1 },
                announced_target_count: true,
                duration: MultiModifierDuration::UntilEndOfTurn,
                schema_version: 12,
            }
        );
    }

    #[test]
    fn parses_non_modifier_riders_and_rejects_invalid_inputs() {
        let amber_prison = as_map(json!({
            "card": "$target.0",
            "op": "tap",
            "while_source_remains_tapped": true
        }));
        assert_eq!(
            parse_while_source_remains_tapped_rider(&amber_prison, 6).expect("Amber Prison"),
            WhileSourceTappedRiderSpec::TapTarget {
                card: "$target.0".to_owned(),
            }
        );

        let kill_switch = as_map(json!({
            "op": "set_public_tap_state",
            "set": { "controller_relation": "any" },
            "source": "$source",
            "tapped": true,
            "while_source_remains_tapped": true
        }));
        assert_eq!(
            parse_while_source_remains_tapped_rider(&kill_switch, 6).expect("Kill Switch"),
            WhileSourceTappedRiderSpec::SetPublicTapState { tapped: true }
        );

        let sea_hag = as_map(json!({
            "cards": "$targets",
            "op": "modify_stats_until_end_of_turn",
            "power": 1,
            "toughness": 0
        }));
        assert_eq!(
            parse_modify_stats_multi_target(&sea_hag, 6).expect("Sea Hag"),
            MultiTargetModifierSpec::ModifyStatsUntilEndOfTurn {
                power: 1,
                toughness: 0,
            }
        );

        let noop_mod = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "schema_version": 6,
            "toughness": 0
        }));
        assert!(parse_apply_source_characteristics_multi(&noop_mod, 6).is_err());

        let false_rider = as_map(json!({
            "card": "$target.0",
            "op": "tap",
            "while_source_remains_tapped": false
        }));
        assert!(parse_while_source_remains_tapped_rider(&false_rider, 6).is_err());
    }

    #[test]
    fn lowers_ranged_target_group_modifier_and_enforces_five_slot_cap() {
        use _np_rules_native::game::artifacts::action_targets::TargetGroupId;

        let make_group = |count: TargetCount| TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Creature,
            count,
            division: None,
            division_spec: None,
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        };

        let mod2 = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 2,
            "schema_version": 6,
            "toughness": 2
        }));
        assert_eq!(
            lower_multi_target_modifier_with_group(
                &mod2,
                &[],
                &[make_group(TargetCount::UpTo(2))],
                6,
            )
            .unwrap(),
            Operation::ModifyTargets {
                targets: vec![0, 1],
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: Some(2),
                condition: None,
            }
        );

        let mod5 = as_map(json!({
            "cards": "$targets",
            "keywords": ["vigilance"],
            "maximum_targets": 5,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 1,
            "schema_version": 6,
            "toughness": 1
        }));
        assert!(matches!(
            lower_multi_target_modifier_with_group(
                &mod5,
                &[],
                &[make_group(TargetCount::Range {
                    minimum: 1,
                    maximum: 5
                })],
                6,
            )
            .unwrap(),
            Operation::ModifyTargets {
                targets,
                up_to: Some(5),
                ..
            } if targets == vec![0, 1, 2, 3, 4]
        ));

        let mod6 = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 6,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 1,
            "schema_version": 6,
            "toughness": 1
        }));
        assert!(
            lower_multi_target_modifier_with_group(
                &mod6,
                &[],
                &[make_group(TargetCount::UpTo(6))],
                6,
            )
            .is_err()
        );
        assert!(
            lower_multi_target_modifier_with_group(
                &mod2,
                &[],
                &[make_group(TargetCount::UpTo(3))],
                6,
            )
            .is_err()
        );
        assert!(
            lower_multi_target_modifier_with_group(
                &mod2,
                &[],
                &[make_group(TargetCount::Fixed(2))],
                6,
            )
            .is_err()
        );
        assert!(
            lower_multi_target_modifier_with_group(
                &mod2,
                &[TargetRequirement::Creature],
                &[make_group(TargetCount::UpTo(2))],
                6,
            )
            .is_err()
        );

        // Single-target up_to=1 fixed modifier (Dream Spoilers / Wild Pack Squad shape).
        let mod1 = as_map(json!({
            "cards": "$targets",
            "keywords": ["First Strike"],
            "maximum_targets": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": -1,
            "schema_version": 6,
            "toughness": -1
        }));
        assert_eq!(
            lower_multi_target_modifier_with_group(
                &mod1,
                &[],
                &[make_group(TargetCount::UpTo(1))],
                6,
            )
            .unwrap(),
            Operation::ModifyTargets {
                targets: vec![0],
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: -1,
                    toughness: -1,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: Some(1),
                condition: None,
            }
        );

        // Single-target up_to=1 dynamic life_gained modifier (Gumdrop Poisoner shape).
        let mod1_dyn = as_map(json!({
            "cards": "$targets",
            "keywords": [],
            "maximum_targets": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": {
                "binding_id": "test:life_gained",
                "characteristic": null,
                "coefficient": -1,
                "history_fact": "life_gained",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            },
            "schema_version": 6,
            "toughness": {
                "binding_id": "test:life_gained",
                "characteristic": null,
                "coefficient": -1,
                "history_fact": "life_gained",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            }
        }));
        let lowered_dyn = lower_multi_target_modifier_with_group(
            &mod1_dyn,
            &[],
            &[make_group(TargetCount::UpTo(1))],
            6,
        )
        .unwrap();
        assert!(matches!(
            lowered_dyn,
            Operation::ModifyTargetDynamic {
                target: 0,
                up_to: Some(1),
                condition: None,
                ..
            }
        ));
        assert_eq!(
            lower_multi_target_modifier_with_group(
                &mod1_dyn, &[], &[make_group(TargetCount::Range { minimum: 0, maximum: 1 })], 6,
            ).unwrap(),
            lowered_dyn,
        );
        for count in [TargetCount::Fixed(1), TargetCount::Range { minimum: 1, maximum: 1 }] {
            assert!(lower_multi_target_modifier_with_group(
                &mod1_dyn, &[], &[make_group(count)], 6,
            ).is_err());
        }
    }
}
