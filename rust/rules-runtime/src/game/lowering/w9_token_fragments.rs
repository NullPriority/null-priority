//! Wave 9 standalone lowering helpers for `TokenDefinition` ability fragments
//! currently rejected by `crate::game::lowering::tokens`.
//!
//! Mined from `np_project_v6_wave5/results.jsonl` and the 77-block corpus:
//!
//! | Fragment kind                   | Wave5 blocked (findings/cards) | Corpus total | Status here |
//! | ------------------------------- | ------------------------------ | ------------ | ----------- |
//! | `granted_triggered`             | 46 / 46                        | 73           | Fail-closed after `bestow_granted::lower_granted_triggered_fragment` validation (no typed trigger body in corpus) |
//! | `granted_activated`             | 63 / 62                        | 90           | **55/90 closed** (Eldrazi Scion/Spawn `Sacrifice: Add {C}`, `{T}: Add {G}` mana activations); non-mana / restricted-mana / crew fail closed |
//! | `declaration_restriction`       | 20 / 20                        | 68           | **50/68 closed** (`intrinsic-block-prohibition-v1` 47x, `intrinsic-unblockable-v1` 3x via `combat_restrictions::lower_declaration_restriction`); filter/only/not-alone/max-blockers fail closed |
//! | `crew_power_bonus`              | 10 / 10                        | 12           | Fail-closed after v1/v2 validation (no `CrewPowerBonus` artifact/runtime variant) |
//! | `combat_keyword_trigger`        | 7 / 7                          | 15           | **15/15 closed** (`decayed` 14x, `training` 1x) when matching `Keyword` is already on the token |
//! | `spell_cast_keyword_trigger`    | 8 / 7                          | 14           | **14/14 closed** (`prowess` 14x) when `Keyword::Prowess` is already on the token |
//! | `query_characteristic_modifier` | 6 / 6                          | 8            | **7/8 closed** (v1 `controller_zone` `per_matching_object` via `quantities::lower_public_query`); v7 `all_zones` / `literal_name` fails closed |
//! | `protection`                    | 1 / 1                          | 2            | **2/2 closed** (color protection `B`/`R` via `ProtectionQuality::Color`) |
//!
//! ## Wiring snippet for `lowering/tokens.rs`
//!
//! In `lowering/mod.rs`:
//! ```ignore
//! pub mod w9_token_fragments;
//! ```
//!
//! In `lowering/tokens.rs`, inside `lower_fixed_creature_token`:
//! ```ignore
//! let (token_id, parent_ability) = token_id_for_context(ctx)?;
//! let mut abilities: Vec<AbilityDefinition> = Vec::new();
//! if let Some(value) = chars.get("ability_fragments") {
//!     let items = value
//!         .as_array()
//!         .ok_or_else(|| LoweringError::native("token ability_fragments must be an array"))?;
//!     for (idx, item) in items.iter().enumerate() {
//!         match super::w9_token_fragments::lower_token_ability_fragment(
//!             ctx.schema_version,
//!             &token_id,
//!             idx,
//!             &keywords,
//!             item,
//!         )? {
//!             super::w9_token_fragments::TokenFragmentOutcome::Subsumed => {}
//!             super::w9_token_fragments::TokenFragmentOutcome::Ability(ability) => {
//!                 abilities.push(ability);
//!             }
//!         }
//!     }
//! }
//! finalize_token(
//!     ctx,
//!     token_id,
//!     parent_ability,
//!     name,
//!     card_types,
//!     subtypes,
//!     colors,
//!     Some(power),
//!     Some(toughness),
//!     keywords,
//!     abilities,
//! )
//! ```
//!
//! NOTE: `artifacts::token::valid_creature_token_abilities` requires
//! `schema_version >= 6` whenever `TokenDefinition::abilities` is non-empty,
//! which `lower_token_ability_fragment` enforces up front.

use serde_json::{Map, Value};

use super::bestow_granted::{
    lower_granted_activated_fragment, lower_granted_triggered_fragment,
};
use super::combat_restrictions::lower_declaration_restriction;
use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64, has_exact_keys,
    is_version_one, mana_color_from_symbol,
};
use super::quantities::lower_public_query;
use crate::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaColorDomain, ManaOutput,
};
use crate::game::artifacts::continuous::{
    ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::QuantityModifier;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Keyword, ManaColor, ManaCost,
};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::layers::Modifier;
use crate::game::state::Zone;

/// Ranked Wave 5 gap descriptor for a `TokenDefinition` ability-fragment kind.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TokenFragmentGap {
    pub kind: &'static str,
    pub wave5_flagged: u32,
    pub wave5_blocked_findings: u32,
    pub corpus_total: u32,
    pub status: &'static str,
}

/// Summary table of all eight `TokenDefinition` ability-fragment gaps flagged
/// by `lowering/tokens.rs` in Wave 5.
pub const TOKEN_FRAGMENT_GAP_REPORT: &[TokenFragmentGap] = &[
    TokenFragmentGap {
        kind: "granted_triggered",
        wave5_flagged: 75,
        wave5_blocked_findings: 46,
        corpus_total: 73,
        status: "fail-closed after bestow_granted metadata validation (missing typed trigger body)",
    },
    TokenFragmentGap {
        kind: "granted_activated",
        wave5_flagged: 71,
        wave5_blocked_findings: 63,
        corpus_total: 90,
        status: "55/90 closed (mana activations); 35/90 non-mana/restricted/crew fail-closed",
    },
    TokenFragmentGap {
        kind: "declaration_restriction",
        wave5_flagged: 35,
        wave5_blocked_findings: 20,
        corpus_total: 68,
        status: "50/68 closed (cant_block 47x, unblockable 3x); 18/68 filter/only/cap fail-closed",
    },
    TokenFragmentGap {
        kind: "crew_power_bonus",
        wave5_flagged: 19,
        wave5_blocked_findings: 10,
        corpus_total: 12,
        status: "fail-closed after v1/v2 validation (no CrewPowerBonus runtime variant)",
    },
    TokenFragmentGap {
        kind: "combat_keyword_trigger",
        wave5_flagged: 13,
        wave5_blocked_findings: 7,
        corpus_total: 15,
        status: "15/15 closed (decayed 14x, training 1x) when keyword present on token",
    },
    TokenFragmentGap {
        kind: "spell_cast_keyword_trigger",
        wave5_flagged: 13,
        wave5_blocked_findings: 8,
        corpus_total: 14,
        status: "14/14 closed (prowess 14x) when Keyword::Prowess present on token",
    },
    TokenFragmentGap {
        kind: "query_characteristic_modifier",
        wave5_flagged: 9,
        wave5_blocked_findings: 6,
        corpus_total: 8,
        status: "7/8 closed (v1 controller_zone per_matching_object); 1/8 v7 all_zones fail-closed",
    },
    TokenFragmentGap {
        kind: "protection",
        wave5_flagged: 1,
        wave5_blocked_findings: 1,
        corpus_total: 2,
        status: "2/2 closed (color protection B/R via ProtectionQuality::Color)",
    },
];

/// Outcome of lowering a single `characteristics.ability_fragments[i]` entry.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TokenFragmentOutcome {
    /// Fragment is losslessly represented by an existing `Keyword` already
    /// present on the `TokenDefinition` (no extra `AbilityDefinition` needed).
    Subsumed,
    /// Fragment lowers to a validated `AbilityDefinition` attached to the token.
    Ability(AbilityDefinition),
}

const KEYWORD_TRIGGER_KEYS: &[&str] = &["amount", "kind", "schema_version"];
const PROTECTION_COLOR_KEYS: &[&str] = &["quality", "quality_kind", "schema_version"];
const CREW_BONUS_V1_KEYS: &[&str] = &["amount", "schema_version"];
const CREW_BONUS_V2_KEYS: &[&str] = &["amount", "saddle_mounts", "schema_version"];
const QUERY_MODIFIER_V1_KEYS: &[&str] = &[
    "add_abilities",
    "calculation",
    "minimum_count",
    "power",
    "quantity",
    "schema_version",
    "toughness",
];

fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn empty_self_continuous() -> QualifiedContinuousModifier {
    QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: battlefield_creature_predicate(),
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
            },
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: Vec::new(),
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
    }
}

fn wrap_ability(token_id: &str, suffix: &str, kind: AbilityKind) -> AbilityDefinition {
    AbilityDefinition {
        id: format!("{token_id}:{suffix}"),
        kind,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    }
}

fn require_v6_token_ability(schema_version: u16, kind: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "token ability_fragment {kind:?} requires schema version 6+"
        )));
    }
    Ok(())
}

fn is_empty_predicate_map(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    const SEQ_KEYS: &[&str] = &[
        "additional_stats",
        "colors_any",
        "colors_none",
        "keywords_any",
        "keywords_none",
        "subtypes_any",
        "subtypes_none",
        "supertypes_any",
        "supertypes_none",
        "types_any",
        "types_none",
    ];
    const NULL_KEYS: &[&str] = &["enchanted", "goaded", "has_any_counter", "stat", "tapped", "token"];
    SEQ_KEYS
        .iter()
        .all(|k| map.get(*k).and_then(Value::as_array).is_some_and(Vec::is_empty))
        && NULL_KEYS
            .iter()
            .all(|k| map.get(*k).is_some_and(Value::is_null))
        && map.len() == SEQ_KEYS.len() + NULL_KEYS.len()
}

/// Dispatch a single `TokenDefinition` `characteristics.ability_fragments[i]` JSON entry.
///
/// Reuses `lowering::bestow_granted`, `lowering::combat_restrictions`, and
/// `lowering::quantities` where existing `AbilityDefinition` / `AbilityKind`
/// structs represent the semantics losslessly, and fails closed on every
/// unrepresented shape.
pub fn lower_token_ability_fragment(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    token_keywords: &[Keyword],
    item: &Value,
) -> LoweringResult<TokenFragmentOutcome> {
    let frag = item.as_object().ok_or_else(|| {
        LoweringError::native("token ability_fragment entry must be an object")
    })?;
    if frag.len() != 2 || !frag.contains_key("kind") || !frag.contains_key("value") {
        return Err(LoweringError::native(
            "token ability_fragment entry must have exact keys `kind` and `value`",
        ));
    }
    let kind = exact_str(&frag["kind"], "token ability_fragment.kind")?;
    let value = &frag["value"];

    match kind {
        "all_creature_types_characteristic_definition" => {
            let version_ok = value
                .as_object()
                .is_some_and(|v| v.len() == 1 && v.get("schema_version").is_some_and(is_version_one));
            if !version_ok || !token_keywords.contains(&Keyword::Changeling) {
                return Err(LoweringError::native(
                    "token ability_fragment `all_creature_types_characteristic_definition` requires exact schema_version 1 and Keyword::Changeling",
                ));
            }
            Ok(TokenFragmentOutcome::Subsumed)
        }
        "combat_keyword_trigger" => {
            lower_token_combat_keyword_trigger(value, token_keywords)
                .map(|()| TokenFragmentOutcome::Subsumed)
        }
        "spell_cast_keyword_trigger" => {
            lower_token_spell_cast_keyword_trigger(value, token_keywords)
                .map(|()| TokenFragmentOutcome::Subsumed)
        }
        "protection" => lower_token_protection(schema_version, token_id, fragment_index, value)
            .map(TokenFragmentOutcome::Ability),
        "declaration_restriction" => {
            lower_token_declaration_restriction(schema_version, token_id, fragment_index, value)
                .map(TokenFragmentOutcome::Ability)
        }
        "query_characteristic_modifier" => lower_token_query_characteristic_modifier(
            schema_version,
            token_id,
            fragment_index,
            value,
        )
        .map(TokenFragmentOutcome::Ability),
        "granted_activated" => {
            lower_token_granted_activated(schema_version, token_id, fragment_index, value)
                .map(TokenFragmentOutcome::Ability)
        }
        "granted_triggered" => {
            reject_token_granted_triggered(value)?;
            unreachable!("reject_token_granted_triggered always returns Err")
        }
        "crew_power_bonus" => {
            reject_token_crew_power_bonus(value)?;
            unreachable!("reject_token_crew_power_bonus always returns Err")
        }
        other => Err(LoweringError::native(format!(
            "unsupported token ability_fragment kind {other:?}"
        ))),
    }
}

/// Losslessly verify `combat_keyword_trigger` (`decayed` / `training`) against
/// keywords already present on the `TokenDefinition`.
pub fn lower_token_combat_keyword_trigger(
    value: &Value,
    token_keywords: &[Keyword],
) -> LoweringResult<()> {
    let obj = has_exact_keys(value, KEYWORD_TRIGGER_KEYS, "combat_keyword_trigger")?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "token combat_keyword_trigger requires schema_version 1",
        ));
    }
    let amount = exact_u64(&obj["amount"], "combat_keyword_trigger.amount")?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "token combat_keyword_trigger requires amount 1, got {amount}"
        )));
    }
    let kw_name = exact_str(&obj["kind"], "combat_keyword_trigger.kind")?;
    let expected = match kw_name {
        "decayed" => Keyword::Decayed,
        "training" => Keyword::Training,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported token combat_keyword_trigger kind {other:?}"
            )));
        }
    };
    if !token_keywords.contains(&expected) {
        return Err(LoweringError::native(format!(
            "token combat_keyword_trigger {kw_name:?} requires {expected:?} on token keywords"
        )));
    }
    Ok(())
}

/// Losslessly verify `spell_cast_keyword_trigger` (`prowess`) against
/// keywords already present on the `TokenDefinition`.
///
/// Note: stack-zone spell triggers (`storm`/`cascade`) stay owned by
/// `crate::game::lowering::triggers::lower_stack_keyword_trigger`.
pub fn lower_token_spell_cast_keyword_trigger(
    value: &Value,
    token_keywords: &[Keyword],
) -> LoweringResult<()> {
    let obj = has_exact_keys(value, KEYWORD_TRIGGER_KEYS, "spell_cast_keyword_trigger")?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "token spell_cast_keyword_trigger requires schema_version 1",
        ));
    }
    let amount = exact_u64(&obj["amount"], "spell_cast_keyword_trigger.amount")?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "token spell_cast_keyword_trigger requires amount 1, got {amount}"
        )));
    }
    let kw_name = exact_str(&obj["kind"], "spell_cast_keyword_trigger.kind")?;
    if kw_name != "prowess" {
        return Err(LoweringError::native(format!(
            "unsupported token spell_cast_keyword_trigger kind {kw_name:?}"
        )));
    }
    if !token_keywords.contains(&Keyword::Prowess) {
        return Err(LoweringError::native(
            "token spell_cast_keyword_trigger \"prowess\" requires Keyword::Prowess on token keywords",
        ));
    }
    Ok(())
}

/// Lower a color `protection` token fragment into `AbilityKind::QualifiedContinuous`
/// carrying `ProtectionQuality::Color(color)`.
pub fn lower_token_protection(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "protection")?;
    let obj = has_exact_keys(value, PROTECTION_COLOR_KEYS, "token protection")?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "token protection fragment requires schema_version 1",
        ));
    }
    let quality_kind = exact_str(&obj["quality_kind"], "token protection.quality_kind")?;
    if quality_kind != "color" {
        return Err(LoweringError::native(format!(
            "unsupported token protection quality_kind {quality_kind:?}"
        )));
    }
    let sym = exact_str(&obj["quality"], "token protection.quality")?;
    let color = mana_color_from_symbol(sym).ok_or_else(|| {
        LoweringError::native(format!("unsupported token protection color {sym:?}"))
    })?;
    if color == ManaColor::Colorless {
        return Err(LoweringError::native(
            "token color protection cannot target colorless",
        ));
    }
    let mut modifier = empty_self_continuous();
    modifier.protection.push(ProtectionQuality::Color(color));
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrap_ability(
        token_id,
        &format!("protection:{fragment_index}"),
        AbilityKind::QualifiedContinuous { modifier },
    ))
}

/// Lower closed self-scoped `declaration_restriction` token fragments
/// (`intrinsic-block-prohibition-v1` and `intrinsic-unblockable-v1`) by reusing
/// `lowering::combat_restrictions::lower_declaration_restriction`.
pub fn lower_token_declaration_restriction(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "declaration_restriction")?;
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("token declaration_restriction must be an object")
    })?;
    let template_id = exact_str(
        obj.get("template_id").unwrap_or(&Value::Null),
        "token declaration_restriction.template_id",
    )?;
    let mode = exact_str(
        obj.get("mode").unwrap_or(&Value::Null),
        "token declaration_restriction.mode",
    )?;
    let scope = exact_str(
        obj.get("scope").unwrap_or(&Value::Null),
        "token declaration_restriction.scope",
    )?;
    let declarations = obj
        .get("declarations")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("token declaration_restriction.declarations must be an array")
        })?;
    let single_block = declarations.len() == 1 && declarations[0].as_str() == Some("block");
    let count = exact_u64(
        obj.get("count").unwrap_or(&Value::Null),
        "token declaration_restriction.count",
    )?;
    let applies_when_condition = exact_bool(
        obj.get("applies_when_condition").unwrap_or(&Value::Null),
        "token declaration_restriction.applies_when_condition",
    )?;
    let includes_planeswalkers = exact_bool(
        obj.get("includes_planeswalkers").unwrap_or(&Value::Null),
        "token declaration_restriction.includes_planeswalkers",
    )?;
    let unconditional_empty = obj.get("condition").is_some_and(Value::is_null)
        && obj.get("option_relation").is_some_and(Value::is_null)
        && obj.get("matching").is_some_and(is_empty_predicate_map)
        && obj.get("opposing").is_some_and(is_empty_predicate_map)
        && obj.get("subject").is_some_and(is_empty_predicate_map);

    let restriction_tag = match (
        template_id,
        mode,
        scope,
        single_block,
        count,
        applies_when_condition,
        includes_planeswalkers,
        unconditional_empty,
    ) {
        ("intrinsic-block-prohibition-v1", "prohibit", "self", true, 0, true, false, true) => {
            "cant_block"
        }
        ("intrinsic-unblockable-v1", "prohibit", "source_option", true, 0, true, false, true) => {
            "unblockable"
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported token declaration_restriction template {template_id:?} (mode={mode:?}, scope={scope:?})"
            )));
        }
    };

    let restriction: DeclarationRestriction =
        lower_declaration_restriction(&Value::String(restriction_tag.to_string()), schema_version)?;
    let mut modifier = empty_self_continuous();
    modifier.declaration_rules.push(restriction);
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrap_ability(
        token_id,
        &format!("declaration:{fragment_index}"),
        AbilityKind::QualifiedContinuous { modifier },
    ))
}

/// Lower v1 `controller_zone` `per_matching_object` `query_characteristic_modifier`
/// token fragments (e.g. Karn / Urza's Saga Construct tokens) by reusing
/// `lowering::quantities::lower_public_query`.
pub fn lower_token_query_characteristic_modifier(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "query_characteristic_modifier")?;
    let obj = has_exact_keys(
        value,
        QUERY_MODIFIER_V1_KEYS,
        "token query_characteristic_modifier",
    )?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "token query_characteristic_modifier requires schema_version 1",
        ));
    }
    let calculation = exact_str(
        &obj["calculation"],
        "token query_characteristic_modifier.calculation",
    )?;
    if calculation != "per_matching_object" {
        return Err(LoweringError::native(format!(
            "unsupported token query_characteristic_modifier calculation {calculation:?}"
        )));
    }
    let minimum_count = exact_i32(
        &obj["minimum_count"],
        "token query_characteristic_modifier.minimum_count",
    )?;
    let power = exact_i32(&obj["power"], "token query_characteristic_modifier.power")?;
    let toughness = exact_i32(
        &obj["toughness"],
        "token query_characteristic_modifier.toughness",
    )?;
    if minimum_count != 0 || (power == 0 && toughness == 0) {
        return Err(LoweringError::native(
            "token per_matching_object modifier requires minimum_count 0 and nonzero stat delta",
        ));
    }
    let add_abilities = obj["add_abilities"].as_array().ok_or_else(|| {
        LoweringError::native("token query_characteristic_modifier.add_abilities must be an array")
    })?;
    if !add_abilities.is_empty() {
        return Err(LoweringError::native(
            "token query_characteristic_modifier with add_abilities is not yet supported",
        ));
    }
    let qty_obj = obj["quantity"].as_object().ok_or_else(|| {
        LoweringError::native("token query_characteristic_modifier.quantity must be an object")
    })?;
    if qty_obj.get("schema_version").and_then(Value::as_u64) != Some(1)
        || qty_obj.get("scope").and_then(Value::as_str) != Some("controller_zone")
    {
        return Err(LoweringError::native(
            "token query_characteristic_modifier only supports schema_version 1 controller_zone queries",
        ));
    }
    let quantity = lower_public_query(&obj["quantity"], schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "token query_characteristic_modifier cannot recurse through completed power/toughness",
        ));
    }
    let mut modifier = empty_self_continuous();
    modifier.quantity = Some(QuantityModifier {
        quantity,
        power_per: power,
        toughness_per: toughness,
    });
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrap_ability(
        token_id,
        &format!("query_mod:{fragment_index}"),
        AbilityKind::QualifiedContinuous { modifier },
    ))
}

/// Lower closed mana `granted_activated` token fragments (55/90 corpus rows:
/// Eldrazi Scion/Spawn `Sacrifice this creature: Add {C}.`, `{T}: Add {G}.`)
/// into `AbilityKind::Activated`.
///
/// Reuses `lowering::bestow_granted::lower_granted_activated_fragment` for the
/// canonical schema/key/unsupported-extension gate and fails closed on
/// non-mana activations, spend restrictions, crew thresholds, and extra costs.
pub fn lower_token_granted_activated(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
    let granted = lower_granted_activated_fragment(value)?;
    let GrantedAbility::ActivatedManaTap { colors } = granted else {
        // Corpus Eldrazi Scion/Spawn tokens (`sacrifice_source: true, tap_source: false`)
        // classify as `TapActivated` in `bestow_granted`; handle them on the closed sacrifice path.
        return lower_token_sacrifice_mana_activation(schema_version, token_id, fragment_index, value);
    };
    let obj: &Map<String, Value> = value
        .as_object()
        .expect("lower_granted_activated_fragment validated object");
    if obj
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(|m| !m.is_empty())
    {
        return Err(LoweringError::native(
            "token granted_activated mana cost must be empty",
        ));
    }
    if obj.get("sorcery_speed").and_then(Value::as_bool) == Some(true) {
        return Err(LoweringError::native(
            "token granted_activated mana ability cannot be sorcery-speed only",
        ));
    }
    if obj.get("sacrifice_source").and_then(Value::as_bool) == Some(true)
        && obj.get("tap_source").and_then(Value::as_bool) == Some(true)
    {
        return Err(LoweringError::native(
            "token granted_activated with both tap_source and sacrifice_source is not yet lowered here",
        ));
    }

    // Re-check exact raw flags because `lower_granted_activated_fragment` returns
    // `ActivatedManaTap` only when `mana_ability == true` and `tap_source == true`
    // and `sacrifice_source` is not true.
    let tap_source = exact_bool(
        obj.get("tap_source").unwrap_or(&Value::Null),
        "granted_activated.tap_source",
    )?;
    let sacrifice_source = obj
        .get("sacrifice_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);

    if colors.is_empty() {
        return Err(LoweringError::native(
            "token granted_activated mana activation requires at least one output color",
        ));
    }

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source,
            sacrifice_source,
            exile_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))),
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(wrap_ability(
        token_id,
        &format!("mana:{fragment_index}"),
        AbilityKind::Activated { activation },
    ))
}

/// Alternate closed path for `Sacrifice this creature: Add {C}.` (51/90 corpus rows:
/// Eldrazi Scion and Eldrazi Spawn tokens), which `bestow_granted::lower_granted_activated_fragment`
/// classifies as `GrantedAbility::TapActivated` because `sacrifice_source: true` and `tap_source: false`.
pub fn lower_token_sacrifice_mana_activation(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
    // First validate exact allowed keys and reject unsupported extensions.
    let _ = lower_granted_activated_fragment(value)?;
    let obj = value.as_object().expect("validated object");

    let mana_ability = exact_bool(
        obj.get("mana_ability").unwrap_or(&Value::Null),
        "granted_activated.mana_ability",
    )?;
    let tap_source = exact_bool(
        obj.get("tap_source").unwrap_or(&Value::Null),
        "granted_activated.tap_source",
    )?;
    let sacrifice_source = obj
        .get("sacrifice_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let untap_source = obj
        .get("untap_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let sorcery_speed = obj
        .get("sorcery_speed")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let life_payment = obj
        .get("life_payment")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    let has_empty_mana = obj
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(Map::is_empty);
    let has_empty_choices = obj
        .get("choices")
        .and_then(Value::as_array)
        .map_or(true, Vec::is_empty);
    let no_spend_restriction = obj
        .get("mana_spend_restriction")
        .is_none_or(Value::is_null);
    let no_crew = obj.get("crew_threshold").is_none_or(Value::is_null);

    if !mana_ability
        || !sacrifice_source
        || tap_source
        || untap_source
        || sorcery_speed
        || life_payment != 0
        || !has_empty_mana
        || !has_empty_choices
        || !no_spend_restriction
        || !no_crew
    {
        return Err(LoweringError::native(
            "token sacrifice mana activation requires mana_ability=true, sacrifice_source=true, no tap/untap/life/mana/choices/restriction",
        ));
    }

    let outputs = obj
        .get("fixed_mana_outputs")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("token sacrifice mana activation requires fixed_mana_outputs")
        })?;
    if outputs.is_empty() {
        return Err(LoweringError::native(
            "token sacrifice mana activation requires nonempty fixed_mana_outputs",
        ));
    }
    let mut colors = Vec::with_capacity(outputs.len());
    for entry in outputs {
        let map = entry.as_object().ok_or_else(|| {
            LoweringError::native("token fixed_mana_outputs entry must be an object")
        })?;
        if map.len() != 1 {
            return Err(LoweringError::native(
                "token fixed_mana_outputs entry must contain a single color",
            ));
        }
        let (sym, count) = map.iter().next().expect("len == 1");
        if count.as_u64() != Some(1) {
            return Err(LoweringError::native(
                "token fixed_mana_outputs entry count must be 1",
            ));
        }
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("unsupported token mana output color {sym:?}"))
        })?;
        if !colors.contains(&color) {
            colors.push(color);
        }
    }

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: false,
            sacrifice_source: true,
            exile_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))),
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(wrap_ability(
        token_id,
        &format!("mana:{fragment_index}"),
        AbilityKind::Activated { activation },
    ))
}

/// Fail-closed validator for `granted_triggered` token fragments.
///
/// Reuses `lowering::bestow_granted::lower_granted_triggered_fragment` to enforce
/// the exact v1 metadata shape, then rejects because corpus fragments carry only
/// natural-language `label` with no typed `effects` / `target_schema`.
pub fn reject_token_granted_triggered(value: &Value) -> LoweringResult<()> {
    let granted = lower_granted_triggered_fragment(value)?;
    let (ability_id, event) = match granted {
        GrantedAbility::Triggered {
            ability_id, event, ..
        } => (ability_id, event),
        _ => unreachable!("lower_granted_triggered_fragment only returns Triggered"),
    };
    Err(LoweringError::native(format!(
        "token granted_triggered {ability_id:?} (event={event:?}) lacks typed trigger effects/target_schema"
    )))
}

/// Fail-closed validator for `crew_power_bonus` token fragments (v1/v2 Pilot tokens).
///
/// Validates the exact shape and rejects because no `CrewPowerBonus` /
/// `SaddlePowerBonus` field exists on `AbilityKind` or `QualifiedContinuousModifier`.
pub fn reject_token_crew_power_bonus(value: &Value) -> LoweringResult<()> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("token crew_power_bonus must be an object"))?;
    let version = exact_u64(
        obj.get("schema_version").unwrap_or(&Value::Null),
        "crew_power_bonus.schema_version",
    )?;
    match version {
        1 => {
            has_exact_keys(value, CREW_BONUS_V1_KEYS, "token crew_power_bonus v1")?;
        }
        2 => {
            let v2 = has_exact_keys(value, CREW_BONUS_V2_KEYS, "token crew_power_bonus v2")?;
            let _ = exact_bool(&v2["saddle_mounts"], "crew_power_bonus.saddle_mounts")?;
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported token crew_power_bonus schema_version {other}"
            )));
        }
    }
    let amount = exact_u64(
        obj.get("amount").unwrap_or(&Value::Null),
        "crew_power_bonus.amount",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "token crew_power_bonus.amount must be positive",
        ));
    }
    Err(LoweringError::native(format!(
        "token crew_power_bonus (schema_version={version}, amount={amount}) requires a CrewPowerBonus/SaddlePowerBonus artifact variant"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn combat_and_spell_cast_keyword_triggers_subsume_when_keyword_present() {
        let decayed = json!({
            "kind": "combat_keyword_trigger",
            "value": { "amount": 1, "kind": "decayed", "schema_version": 1 }
        });
        assert_eq!(
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[Keyword::Decayed], &decayed)
                .unwrap(),
            TokenFragmentOutcome::Subsumed
        );
        assert!(
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &decayed).is_err(),
            "missing Decayed keyword must fail closed"
        );

        let prowess = json!({
            "kind": "spell_cast_keyword_trigger",
            "value": { "amount": 1, "kind": "prowess", "schema_version": 1 }
        });
        assert_eq!(
            lower_token_ability_fragment(
                6,
                "token:ab1:0",
                0,
                &[Keyword::Flying, Keyword::Prowess],
                &prowess
            )
            .unwrap(),
            TokenFragmentOutcome::Subsumed
        );
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &prowess).is_err());
    }

    #[test]
    fn protection_fragment_lowers_color_quality() {
        let frag = json!({
            "kind": "protection",
            "value": { "quality": "B", "quality_kind": "color", "schema_version": 1 }
        });
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &frag).unwrap();
        let TokenFragmentOutcome::Ability(ability) = outcome else {
            panic!("expected Ability");
        };
        assert_eq!(ability.id, "token:ab1:0:protection:0");
        match ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.protection,
                    vec![ProtectionQuality::Color(ManaColor::Black)]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn declaration_restriction_lowers_cant_block_and_unblockable_and_rejects_filter() {
        let empty_pred = json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        });
        let cant_block = json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_pred,
                "mode": "prohibit",
                "opposing": empty_pred,
                "option_relation": null,
                "scope": "self",
                "subject": empty_pred,
                "template_id": "intrinsic-block-prohibition-v1"
            }
        });
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &cant_block).unwrap();
        match outcome {
            TokenFragmentOutcome::Ability(AbilityDefinition {
                kind: AbilityKind::QualifiedContinuous { modifier },
                ..
            }) => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let bad = json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_pred,
                "mode": "prohibit",
                "opposing": empty_pred,
                "option_relation": null,
                "scope": "self",
                "subject": empty_pred,
                "template_id": "intrinsic-block-only-keyword-v1"
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &bad).is_err());
    }

    #[test]
    fn granted_activated_lowers_mana_tap_and_sacrifice_colorless() {
        let tap_g = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "cost_text": "{T}",
                "effect_text": "Add {G}.",
                "fixed_mana_outputs": [{ "G": 1 }],
                "mana": {},
                "mana_ability": true,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": true
            }
        });
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &tap_g).unwrap();
        match outcome {
            TokenFragmentOutcome::Ability(AbilityDefinition {
                kind: AbilityKind::Activated { activation },
                ..
            }) => {
                assert!(activation.cost.tap_source);
                assert!(!activation.cost.sacrifice_source);
                assert_eq!(
                    activation.result,
                    ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                        vec![ManaColor::Green]
                    )))
                );
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let scion = json!({
            "ability_id": "ability:granted:front:n4:token:1",
            "choices": [],
            "cost_text": "Sacrifice this creature",
            "effect_text": "Add {C}.",
            "fixed_mana_outputs": [{ "C": 1 }],
            "life_payment": 0,
            "mana": {},
            "mana_ability": true,
            "mana_spend_restriction": null,
            "sacrifice_source": true,
            "schema_version": 2,
            "semantic_key": "card:ability:granted:front:n4:token:1",
            "sorcery_speed": false,
            "tap_source": false,
            "untap_source": false
        });
        let ab = lower_token_sacrifice_mana_activation(6, "token:ab1:0", 0, &scion).unwrap();
        match ab.kind {
            AbilityKind::Activated { activation } => {
                assert!(!activation.cost.tap_source);
                assert!(activation.cost.sacrifice_source);
                assert_eq!(
                    activation.result,
                    ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                        vec![ManaColor::Colorless]
                    )))
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn granted_triggered_and_crew_power_bonus_fail_closed() {
        let triggered = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 1,
                "semantic_key": "card:trigger:front:n1:granted:token:1"
            }
        });
        let err = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &triggered).unwrap_err();
        assert!(err.message.contains("lacks typed trigger effects"));

        let crew = json!({
            "kind": "crew_power_bonus",
            "value": { "amount": 2, "saddle_mounts": true, "schema_version": 2 }
        });
        let err = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &crew).unwrap_err();
        assert!(err.message.contains("CrewPowerBonus"));
    }
}
