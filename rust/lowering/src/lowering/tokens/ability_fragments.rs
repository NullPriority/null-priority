//! Wave 9 standalone lowering helpers for `TokenDefinition` ability fragments
//! currently rejected by `crate::lowering::tokens`.
//!
//! Mined from `np_project_v6_wave5/results.jsonl` and the 77-block corpus:
//!
//! | Fragment kind                   | Wave5 blocked (findings/cards) | Corpus total | Status here |
//! | ------------------------------- | ------------------------------ | ------------ | ----------- |
//! | `granted_triggered`             | 46 / 46                        | 73           | Fail-closed after `bestow_granted::lower_granted_triggered_fragment` validation (no typed trigger body in corpus) |
//! | `granted_activated`             | 63 / 62                        | 90           | **90/90 closed** (57 mana incl. tap/sac/restricted/`{T}, Sac`; 33 non-mana incl. Mercenary, Dragon, Equip `{1}`/`{2}`, Crew `N`, Worzel, Goldmeadow, Drudge, Triskelavus, Mage's Attendant) |
//! | `declaration_restriction`       | 20 / 20                        | 68           | **50/68 closed** (`intrinsic-block-prohibition-v1` 47x, `intrinsic-unblockable-v1` 3x via `combat_restrictions::lower_declaration_restriction`); filter/only/not-alone/max-blockers fail closed |
//! | `crew_power_bonus`              | 10 / 10                        | 12           | 12/12 closed (v1 crew, v2 crew+saddle via `GrantedAbility::CrewPowerBonus`) |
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
//!         match crate::lowering::tokens::ability_fragments::lower_token_ability_fragment(
//!             ctx.schema_version,
//!             &token_id,
//!             idx,
//!             &keywords,
//!             item,
//!         )? {
//!             crate::lowering::tokens::ability_fragments::TokenFragmentOutcome::Subsumed => {}
//!             crate::lowering::tokens::ability_fragments::TokenFragmentOutcome::Ability(ability) => {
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

use crate::lowering::bestow_granted::{lower_granted_activated_fragment, lower_granted_triggered_fragment};
use crate::lowering::combat_restrictions::lower_declaration_restriction;
use crate::lowering::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_str,
    exact_u64, has_exact_keys, is_version_one, mana_color_from_symbol,
};
use crate::lowering::quantities::lower_public_query;
use _np_rules_native::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaColorDomain, ManaOutput, ManaSpendRestriction,
};
use _np_rules_native::game::artifacts::continuous::{
    ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
};
use _np_rules_native::game::artifacts::instruction::{CounterKind, ManaRetention, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, QuantityModifier};
use _np_rules_native::game::artifacts::trigger::TriggerEvent;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Keyword, ManaColor, ManaCost, Operation,
    TargetRequirement,
};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::events::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

/// Ranked Wave 5 gap descriptor for a `TokenDefinition` ability-fragment kind.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct TokenFragmentGap {
    pub(crate) kind: &'static str,
    pub(crate) wave5_flagged: u32,
    pub(crate) wave5_blocked_findings: u32,
    pub(crate) corpus_total: u32,
    pub(crate) status: &'static str,
}

/// Summary table of all eight `TokenDefinition` ability-fragment gaps flagged
/// by `lowering/tokens.rs` in Wave 5.
pub(crate) const TOKEN_FRAGMENT_GAP_REPORT: &[TokenFragmentGap] = &[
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
        status: "90/90 closed (57 mana + 33 non-mana; fail-closed on unrepresented extensions)",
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
        status: "12/12 closed (v1 crew, v2 crew+saddle via GrantedAbility::CrewPowerBonus)",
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
pub(crate) enum TokenFragmentOutcome {
    /// Fragment is losslessly represented by an existing `Keyword` already
    /// present on the `TokenDefinition` (no extra `AbilityDefinition` needed).
    Subsumed,
    /// Fragment lowers to a validated `AbilityDefinition` attached to the token.
    Ability(AbilityDefinition),
}

const KEYWORD_TRIGGER_KEYS: &[&str] = &["amount", "kind", "schema_version"];
const PROTECTION_COLOR_KEYS: &[&str] = &["quality", "quality_kind", "schema_version"];
const TOXIC_KEYS: &[&str] = &["schema_version", "value"];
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
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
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
        control_change: None,
        station_symbols: None,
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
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
    const NULL_KEYS: &[&str] = &[
        "enchanted",
        "goaded",
        "has_any_counter",
        "stat",
        "tapped",
        "token",
    ];
    SEQ_KEYS.iter().all(|k| {
        map.get(*k)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
    }) && NULL_KEYS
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
pub(crate) fn lower_token_ability_fragment(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    token_keywords: &[Keyword],
    item: &Value,
) -> LoweringResult<TokenFragmentOutcome> {
    let frag = item
        .as_object()
        .ok_or_else(|| LoweringError::native("token ability_fragment entry must be an object"))?;
    if frag.len() != 2 || !frag.contains_key("kind") || !frag.contains_key("value") {
        return Err(LoweringError::native(
            "token ability_fragment entry must have exact keys `kind` and `value`",
        ));
    }
    let kind = exact_str(&frag["kind"], "token ability_fragment.kind")?;
    let value = &frag["value"];

    match kind {
        "all_creature_types_characteristic_definition" => {
            let version_ok = value.as_object().is_some_and(|v| {
                v.len() == 1 && v.get("schema_version").is_some_and(is_version_one)
            });
            if !version_ok || !token_keywords.contains(&Keyword::Changeling) {
                return Err(LoweringError::native(
                    "token ability_fragment `all_creature_types_characteristic_definition` requires exact schema_version 1 and Keyword::Changeling",
                ));
            }
            Ok(TokenFragmentOutcome::Subsumed)
        }
        "combat_keyword_trigger" => lower_token_combat_keyword_trigger(value, token_keywords)
            .map(|()| TokenFragmentOutcome::Subsumed),
        "spell_cast_keyword_trigger" => {
            lower_token_spell_cast_keyword_trigger(value, token_keywords)
                .map(|()| TokenFragmentOutcome::Subsumed)
        }
        "protection" => lower_token_protection(schema_version, token_id, fragment_index, value)
            .map(TokenFragmentOutcome::Ability),
        "toxic" => lower_token_toxic(schema_version, token_id, fragment_index, value)
            .map(TokenFragmentOutcome::Ability),
        "declaration_requirement" => {
            require_v6_token_ability(schema_version, kind)?;
            if value != &serde_json::json!({
                "declaration":"attack","kind":"attack_each_combat",
                "template_id":"intrinsic-attack-each-combat-if-able-v1"
            }) {
                return Err(LoweringError::native("unsupported token declaration requirement"));
            }
            let mut modifier = empty_self_continuous();
            modifier.declaration_rules.push(DeclarationRestriction::AttackEachCombatIfAble);
            modifier.validate(schema_version).map_err(|e| LoweringError::native(e.to_string()))?;
            Ok(TokenFragmentOutcome::Ability(wrap_ability(
                token_id, &format!("declaration:{fragment_index}"),
                AbilityKind::QualifiedContinuous { modifier },
            )))
        }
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
            lower_token_granted_triggered(schema_version, token_id, fragment_index, value)
                .map(TokenFragmentOutcome::Ability)
        }
        "crew_power_bonus" => {
            lower_token_crew_power_bonus(schema_version, token_id, fragment_index, value)
                .map(TokenFragmentOutcome::Ability)
        }
        other => Err(LoweringError::native(format!(
            "unsupported token ability_fragment kind {other:?}"
        ))),
    }
}

/// Losslessly verify `combat_keyword_trigger` (`decayed` / `training`) against
/// keywords already present on the `TokenDefinition`.
pub(crate) fn lower_token_combat_keyword_trigger(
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
/// `crate::lowering::triggers::lower_stack_keyword_trigger`.
pub(crate) fn lower_token_spell_cast_keyword_trigger(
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
pub(crate) fn lower_token_protection(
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

/// Lower a `toxic` token fragment (`{ "schema_version": 1, "value": N }`) into
/// `AbilityKind::QualifiedContinuous` carrying `GrantedAbility::Toxic { value }`.
///
/// Reuses the existing `GrantedAbility::Toxic` variant consumed live by both
/// `game::layers::modifiers` and `game::combat::damage::toxic_value_for_facts`.
pub(crate) fn lower_token_toxic(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "toxic")?;
    let obj = has_exact_keys(value, TOXIC_KEYS, "token toxic")?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "token toxic fragment requires schema_version 1",
        ));
    }
    let raw_value = exact_u64(&obj["value"], "token toxic.value")?;
    let toxic_value = u32::try_from(raw_value).ok().filter(|&v| v > 0).ok_or_else(|| {
        LoweringError::native(format!(
            "token toxic.value must be a positive u32, got {raw_value}"
        ))
    })?;
    let mut modifier = empty_self_continuous();
    modifier
        .granted_abilities
        .push(GrantedAbility::Toxic { value: toxic_value });
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrap_ability(
        token_id,
        &format!("toxic:{fragment_index}"),
        AbilityKind::QualifiedContinuous { modifier },
    ))
}

/// Lower closed self-scoped `declaration_restriction` token fragments
/// (`intrinsic-block-prohibition-v1` and `intrinsic-unblockable-v1`) by reusing
/// `lowering::combat_restrictions::lower_declaration_restriction`.
pub(crate) fn lower_token_declaration_restriction(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "declaration_restriction")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("token declaration_restriction must be an object"))?;
    if let Some(kind) = crate::lowering::combat_restrictions::lower_token_declaration_limit(schema_version, obj)? {
        return Ok(wrap_ability(token_id, &format!("declaration:{fragment_index}"), kind));
    }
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

    if template_id == "intrinsic-block-only-keyword-v1"
        && obj.len() == 12 && mode == "prohibit" && scope == "self"
        && single_block && count == 0 && applies_when_condition && !includes_planeswalkers
        && obj.get("condition").is_some_and(Value::is_null)
        && obj.get("option_relation").is_some_and(Value::is_null)
        && obj.get("matching").is_some_and(is_empty_predicate_map)
        && obj.get("subject").is_some_and(is_empty_predicate_map)
        && let Some(mut opposing) = obj.get("opposing").cloned()
        && opposing.get("keywords_none") == Some(&serde_json::json!(["Flying"]))
    {
        opposing["keywords_none"] = serde_json::json!([]);
        if !is_empty_predicate_map(&opposing) {
            return Err(LoweringError::native("extra token blocker restriction filters"));
        }
        let mut allow = battlefield_creature_predicate();
        allow.keywords_all.push(Keyword::Flying);
        let mut modifier = empty_self_continuous();
        modifier.declaration_rules.push(DeclarationRestriction::BlockOnly { allow });
        modifier.validate(schema_version).map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(wrap_ability(token_id, &format!("declaration:{fragment_index}"),
            AbilityKind::QualifiedContinuous { modifier }));
    }
    let restriction = match (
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
            lower_declaration_restriction(&Value::String("cant_block".into()), schema_version)?
        }
        ("intrinsic-unblockable-v1", "prohibit", "source_option", true, 0, true, false, true) => {
            lower_declaration_restriction(&Value::String("unblockable".into()), schema_version)?
        }
        ("intrinsic-block-filter-prohibition-v1", "prohibit", "self", true, 0, true, false, false)
        | ("intrinsic-blocker-filter-evasion-v1", "prohibit", "source_option", true, 0, true, false, false) => {
            has_exact_keys(value, &[
                "template_id", "mode", "scope", "declarations", "count", "applies_when_condition",
                "includes_planeswalkers", "condition", "option_relation", "matching", "opposing", "subject",
            ], "token block filter")?;
            let (filtered, other) = if scope == "self" {
                ("opposing", "subject")
            } else {
                ("subject", "opposing")
            };
            let mut predicate_map = obj[filtered].clone();
            let invalid = || LoweringError::native("token block filter requires one excluded subtype only");
            let excluded = predicate_map.get_mut("subtypes_none").ok_or_else(invalid)?.take();
            let [Value::String(subtype)] = excluded.as_array().ok_or_else(invalid)?.as_slice()
            else { return Err(invalid()); };
            predicate_map["subtypes_none"] = Value::Array(Vec::new());
            if !obj["condition"].is_null() || !obj["option_relation"].is_null()
                || !is_empty_predicate_map(&obj["matching"])
                || !is_empty_predicate_map(&obj[other])
                || !is_empty_predicate_map(&predicate_map)
                || subtype.is_empty() || !subtype.bytes().all(|c| c.is_ascii_alphabetic())
            {
                return Err(invalid());
            }
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_none: vec![subtype.to_ascii_lowercase()],
                ..ObjectPredicate::default()
            };
            if scope == "self" {
                DeclarationRestriction::CantBlockMatching { predicate }
            } else {
                DeclarationRestriction::CantBeBlockedBy { predicate }
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported token declaration_restriction template {template_id:?} (mode={mode:?}, scope={scope:?})"
            )));
        }
    };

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
pub(crate) fn lower_token_query_characteristic_modifier(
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
    use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryReduction, ZoneScope};
    let version = qty_obj.get("schema_version").and_then(Value::as_u64);
    let scope = qty_obj.get("scope").and_then(Value::as_str);
    let named_graveyard = version == Some(7) && scope == Some("all_zones");
    if !(named_graveyard || (version == Some(1) && scope == Some("controller_zone"))) {
        return Err(LoweringError::native("unsupported token query characteristic quantity"));
    }
    let quantity = lower_public_query(&obj["quantity"], schema_version)?;
    if named_graveyard
        && (!matches!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::AllPlayers })
            || quantity.reduction != QueryReduction::Count || quantity.predicate.literal_name.is_none()
            || quantity.predicate != (ObjectPredicate {
                zones: vec![Zone::Graveyard],
                literal_name: quantity.predicate.literal_name.clone(),
                token: Some(false),
                ..ObjectPredicate::default()
            }))
    {
        return Err(LoweringError::native("named token modifier requires unqualified graveyard card count"));
    }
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

/// Lower closed `granted_activated` token fragments into `AbilityKind::Activated`.
///
/// Covers:
/// - v1 `{T}: Add {G}.` (and other unpriced priority tap mana activations),
/// - v2 `Sacrifice this creature: Add {C}.` (Eldrazi Scion/Spawn tokens),
/// - v4 restricted priority tap mana activations (e.g. `Commodore Guff`:
///   `mana-restriction-v1|spell.types_any=planeswalker`),
/// - exact closed non-mana activated abilities representable on existing
///   `Operation` and `TargetRequirement` variants (Mercenary `+1/+0`, Dragon
///   firebreathing lower/capital `T`, `Goldmeadow Lookout`, `Drudge Spell`,
///   `Triskelavus`, `Mage's Attendant`, `Worzel, the Protector`, Equipment
///   `Equip {1}`/`{2}`, and Vehicle `Crew N`).
///
/// Reuses `lowering::bestow_granted::lower_granted_activated_fragment` for the
/// canonical schema/key/unsupported-extension gate and fails closed on
/// unrepresented effects, composite spend restrictions, and extra costs.
pub(crate) fn lower_token_granted_activated(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
    let granted = lower_granted_activated_fragment(value)?;
    let GrantedAbility::ActivatedManaTap { colors } = granted else {
        // Handle closed v4 restricted mana, v2 sacrifice mana, and closed
        // non-mana activations that `bestow_granted` classifies as `TapActivated`.
        return lower_token_extended_granted_activation(
            schema_version,
            token_id,
            fragment_index,
            value,
        );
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
            untap_source: false,
            sacrifice_source,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(mana_output_from_fixed_colors(colors)),
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(wrap_ability(
        token_id,
        &format!("mana:{fragment_index}"),
        AbilityKind::Activated { activation },
    ))
}

fn parse_token_mana_cost(mana_obj: &Map<String, Value>) -> LoweringResult<ManaCost> {
    let mut generic: u16 = 0;
    let mut colored = [0u16; 6];
    for (sym, raw_count) in mana_obj {
        let count = exact_u64(raw_count, "granted_activated.mana")?;
        if count == 0 {
            return Err(LoweringError::native(format!(
                "token granted_activated mana count for {sym:?} must be positive"
            )));
        }
        if sym == "GENERIC" {
            let add = u16::try_from(count).map_err(|_| {
                LoweringError::native("token granted_activated generic mana overflow")
            })?;
            generic = generic.checked_add(add).ok_or_else(|| {
                LoweringError::native("token granted_activated generic mana overflow")
            })?;
        } else {
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported token granted_activated mana symbol {sym:?}"
                ))
            })?;
            let add = u16::try_from(count).map_err(|_| {
                LoweringError::native("token granted_activated colored mana overflow")
            })?;
            let slot = &mut colored[color.index()];
            *slot = slot.checked_add(add).ok_or_else(|| {
                LoweringError::native("token granted_activated colored mana overflow")
            })?;
        }
    }
    Ok(ManaCost { generic, colored })
}

fn parse_token_mana_spend_restriction(raw: &str) -> LoweringResult<ManaSpendRestriction> {
    let restriction = match raw {
        "creature_spell_only" => ManaSpendRestriction::CreatureSpellOnly,
        "nonartifact_spell_prohibited" => ManaSpendRestriction::NonartifactSpellProhibited,
        "artifact_spell_only" => ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
        other => {
            let Some(clause) = other.strip_prefix("mana-restriction-v1|") else {
                return Err(LoweringError::native(format!(
                    "unsupported token mana_spend_restriction {other:?}"
                )));
            };
            let Some(types_csv) = clause.strip_prefix("spell.types_any=") else {
                return Err(LoweringError::native(format!(
                    "unsupported token mana_spend_restriction {other:?}"
                )));
            };
            if types_csv.is_empty() || types_csv.contains('|') {
                return Err(LoweringError::native(format!(
                    "token mana_spend_restriction {other:?} contains unsupported or composite clauses"
                )));
            }
            let mut types = Vec::new();
            for part in types_csv.split(',') {
                let card_type = card_type_from_name(part).ok_or_else(|| {
                    LoweringError::native(format!(
                        "token mana_spend_restriction {other:?} has unsupported card type {part:?}"
                    ))
                })?;
                if !types.contains(&card_type) {
                    types.push(card_type);
                }
            }
            ManaSpendRestriction::SpellTypesAny(types)
        }
    };
    restriction
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(restriction)
}

fn parse_fixed_mana_output_colors(outputs: &[Value]) -> LoweringResult<Vec<ManaColor>> {
    if outputs.is_empty() {
        return Err(LoweringError::native(
            "token mana activation requires nonempty fixed_mana_outputs",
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
    Ok(colors)
}

/// Dispatch closed `granted_activated` shapes that `bestow_granted` classifies
/// as `GrantedAbility::TapActivated`:
/// 1. v4 restricted priority tap mana abilities (e.g. `Commodore Guff`),
/// 2. v2 unpriced sacrifice mana abilities (Eldrazi Scion / Spawn),
/// 3. exact closed non-mana activated abilities backed by real `Operation`s.
fn lower_token_extended_granted_activation(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
    let _ = lower_granted_activated_fragment(value)?;
    let obj = value.as_object().expect("validated object");

    let mana_ability = exact_bool(
        obj.get("mana_ability").unwrap_or(&Value::Null),
        "granted_activated.mana_ability",
    )?;
    if mana_ability {
        if obj
            .get("mana_spend_restriction")
            .is_some_and(|v| !v.is_null())
        {
            return lower_token_restricted_mana_activation(
                schema_version,
                token_id,
                fragment_index,
                obj,
            );
        }
        return lower_token_sacrifice_mana_activation(
            schema_version,
            token_id,
            fragment_index,
            value,
        );
    }
    lower_token_non_mana_activation(schema_version, token_id, fragment_index, obj)
}

fn lower_token_restricted_mana_activation(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    obj: &Map<String, Value>,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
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
    let life_payment = obj.get("life_payment").and_then(Value::as_u64).unwrap_or(0);
    let has_empty_mana = obj
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(Map::is_empty);
    let has_empty_choices = obj
        .get("choices")
        .and_then(Value::as_array)
        .map_or(true, Vec::is_empty);
    let no_crew = obj.get("crew_threshold").is_none_or(Value::is_null);

    if !tap_source
        || sacrifice_source
        || untap_source
        || sorcery_speed
        || life_payment != 0
        || !has_empty_mana
        || !has_empty_choices
        || !no_crew
    {
        return Err(LoweringError::native(
            "token restricted mana activation requires tap_source=true and no sacrifice/untap/sorcery/life/mana/choices/crew",
        ));
    }

    let raw_restriction = exact_str(
        obj.get("mana_spend_restriction").unwrap_or(&Value::Null),
        "granted_activated.mana_spend_restriction",
    )?;
    let spend_restriction = parse_token_mana_spend_restriction(raw_restriction)?;
    let outputs = obj
        .get("fixed_mana_outputs")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("token restricted mana activation requires fixed_mana_outputs")
        })?;
    let colors = parse_fixed_mana_output_colors(outputs)?;

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(mana_output_from_fixed_colors(colors)),
        spend_restriction: Some(spend_restriction),
        requirements: Default::default(),
    };
    Ok(wrap_ability(
        token_id,
        &format!("mana:{fragment_index}"),
        AbilityKind::Activated { activation },
    ))
}

fn lower_token_non_mana_activation(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    obj: &Map<String, Value>,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_activated")?;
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
    let life_payment = obj.get("life_payment").and_then(Value::as_u64).unwrap_or(0);
    let has_empty_choices = obj
        .get("choices")
        .and_then(Value::as_array)
        .map_or(true, Vec::is_empty);
    let has_empty_outputs = obj
        .get("fixed_mana_outputs")
        .and_then(Value::as_array)
        .map_or(true, Vec::is_empty);
    let no_spend_restriction = obj.get("mana_spend_restriction").is_none_or(Value::is_null);

    if untap_source
        || life_payment != 0
        || !has_empty_choices
        || !has_empty_outputs
        || !no_spend_restriction
    {
        return Err(LoweringError::native(
            "token non-mana granted_activated carries unsupported cost/restriction/output fields",
        ));
    }

    if let Some(raw_crew) = obj.get("crew_threshold").filter(|v| !v.is_null()) {
        return lower_token_crew_activation(
            token_id,
            fragment_index,
            obj,
            raw_crew,
            tap_source,
            sacrifice_source,
            sorcery_speed,
        );
    }

    let mana_obj = obj
        .get("mana")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("granted_activated.mana must be an object"))?;
    let mana = parse_token_mana_cost(mana_obj)?;
    let cost_text = exact_str(
        obj.get("cost_text").unwrap_or(&Value::Null),
        "granted_activated.cost_text",
    )?;
    let effect_text = exact_str(
        obj.get("effect_text").unwrap_or(&Value::Null),
        "granted_activated.effect_text",
    )?;

    let (timing, targets, instructions): (
        ActivationTiming,
        Vec<TargetRequirement>,
        Vec<Operation>,
    ) = match (
        cost_text,
        effect_text,
        tap_source,
        sacrifice_source,
        sorcery_speed,
        mana,
    ) {
        // Mercenary tokens (12x Wave 6):
        // "{T}: Target creature you control gets +1/+0 until end of turn. Activate only as a sorcery."
        (
            "{T}",
            "Target creature you control gets +1/+0 until end of turn. Activate only as a sorcery.",
            true,
            false,
            true,
            ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 0, 0],
            },
        ) => (
            ActivationTiming::Sorcery,
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            }],
        ),
        // Dragon tokens (Dragon Egg, Nesting Dragon, 3x corpus):
        // "{R}: this creature gets +1/+0 until end of turn."
        // (Dragon Egg also emits capitalized "This creature...").
        (
            "{R}",
            "this creature gets +1/+0 until end of turn."
            | "This creature gets +1/+0 until end of turn.",
            false,
            false,
            false,
            ManaCost {
                generic: 0,
                colored,
            },
        ) if colored == single_colored_mana(ManaColor::Red) => (
            ActivationTiming::Priority,
            Vec::new(),
            vec![Operation::ModifySource {
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }],
        ),
        // Worzel, the Protector (1x corpus):
        // "{T}: Put a loyalty counter on each planeswalker you control."
        (
            "{T}",
            "Put a loyalty counter on each planeswalker you control.",
            true,
            false,
            false,
            ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 0, 0],
            },
        ) => (
            ActivationTiming::Priority,
            Vec::new(),
            vec![Operation::PlaceCountersOnSet {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Planeswalker],
                    ..ObjectPredicate::default()
                },
                kind: CounterKind::Loyalty,
                count: 1,
            }],
        ),
        // Equipment tokens (Equip {1} / {2}, 7x corpus):
        // "{1}" / "{2}": "Attach this Equipment to target creature you control. Activate only as a sorcery."
        (
            cost @ ("{1}" | "{2}"),
            "Attach this Equipment to target creature you control. Activate only as a sorcery.",
            false,
            false,
            true,
            ManaCost {
                generic,
                colored: [0, 0, 0, 0, 0, 0],
            },
        ) if (cost == "{1}" && generic == 1) || (cost == "{2}" && generic == 2) => (
            ActivationTiming::Sorcery,
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::AttachSource { target: 0 }],
        ),
        // Goldmeadow Lookout (1x Wave 6): "{W}, {T}: Tap target creature."
        (
            "{W}, {T}",
            "Tap target creature.",
            true,
            false,
            false,
            ManaCost {
                generic: 0,
                colored,
            },
        ) if colored == single_colored_mana(ManaColor::White) => (
            ActivationTiming::Priority,
            vec![TargetRequirement::Creature],
            vec![Operation::TapTarget { target: 0 }],
        ),
        // Drudge Spell (1x Wave 6): "{B}: Regenerate this creature."
        (
            "{B}",
            "Regenerate this creature.",
            false,
            false,
            false,
            ManaCost {
                generic: 0,
                colored,
            },
        ) if colored == single_colored_mana(ManaColor::Black) => (
            ActivationTiming::Priority,
            Vec::new(),
            vec![Operation::RegenerateSource],
        ),
        // Triskelavus (1x Wave 6): "Sacrifice this creature: this creature deals 1 damage to any target."
        (
            "Sacrifice this creature",
            "this creature deals 1 damage to any target.",
            false,
            true,
            false,
            ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 0, 0],
            },
        ) => (
            ActivationTiming::Priority,
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
        ),
        // Mage's Attendant (1x Wave 6):
        // "{1}, Sacrifice this creature: Counter target noncreature spell unless its controller pays {1}."
        (
            "{1}, Sacrifice this creature",
            "Counter target noncreature spell unless its controller pays {1}.",
            false,
            true,
            false,
            ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 0, 0],
            },
        ) => (
            ActivationTiming::Priority,
            vec![TargetRequirement::StackSpell {
                exclude_self: false,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_none: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }],
            vec![Operation::CounterUnlessPaid {
                target: 0,
                price: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 0, 0],
                },
            }],
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported token non-mana granted_activated ({cost_text:?}: {effect_text:?})"
            )));
        }
    };

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing,
        cost: ActivationCost {
            mana,
            tap_source,
            untap_source: false,
            sacrifice_source,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(AbilityDefinition {
        id: format!("{token_id}:activated:{fragment_index}"),
        kind: AbilityKind::Activated { activation },
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    })
}

fn lower_token_crew_activation(
    token_id: &str,
    fragment_index: usize,
    obj: &Map<String, Value>,
    raw_crew: &Value,
    tap_source: bool,
    sacrifice_source: bool,
    sorcery_speed: bool,
) -> LoweringResult<AbilityDefinition> {
    let mana_is_empty = obj
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(Map::is_empty);
    if tap_source || sacrifice_source || sorcery_speed || !mana_is_empty {
        return Err(LoweringError::native(
            "token crew granted_activated cannot carry tap, sacrifice, sorcery, or mana costs",
        ));
    }
    let threshold = exact_u64(raw_crew, "granted_activated.crew_threshold")?;
    if threshold == 0 || threshold > i32::MAX as u64 {
        return Err(LoweringError::native(format!(
            "token crew_threshold must be in 1..={}, got {threshold}",
            i32::MAX
        )));
    }
    let cost_text = exact_str(
        obj.get("cost_text").unwrap_or(&Value::Null),
        "granted_activated.cost_text",
    )?;
    let effect_text = exact_str(
        obj.get("effect_text").unwrap_or(&Value::Null),
        "granted_activated.effect_text",
    )?;
    let expected_cost = format!("Crew {threshold}");
    let expected_effect =
        format!("This Vehicle becomes an artifact creature until end of turn. Crew {threshold}.");
    if cost_text != expected_cost || effect_text != expected_effect {
        return Err(LoweringError::native(format!(
            "unsupported token crew granted_activated ({cost_text:?}: {effect_text:?})"
        )));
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
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: Some(threshold as u32),
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(AbilityDefinition {
        id: format!("{token_id}:activated:{fragment_index}"),
        kind: AbilityKind::Activated { activation },
        targets: Vec::new(),
        instructions: vec![Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Artifact, CardType::Creature],
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    })
}

fn single_colored_mana(color: ManaColor) -> [u16; 6] {
    let mut colored = [0u16; 6];
    colored[color.index()] = 1;
    colored
}

fn mana_output_from_fixed_colors(colors: Vec<ManaColor>) -> ManaOutput {
    if colors.len() == 1 {
        let mut bundle = [0u32; 6];
        bundle[colors[0].index()] = 1;
        ManaOutput::FixedBundle(bundle)
    } else {
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
    }
}

/// Alternate closed path for `Sacrifice this creature: Add {C}.` (51/90 corpus rows:
/// Eldrazi Scion and Eldrazi Spawn tokens) and `{T}, Sacrifice this creature: Add one
/// mana of any color.` (1/90 corpus row), which `bestow_granted::lower_granted_activated_fragment`
/// classifies as `GrantedAbility::TapActivated` because `sacrifice_source: true`.
pub(crate) fn lower_token_sacrifice_mana_activation(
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
    let life_payment = obj.get("life_payment").and_then(Value::as_u64).unwrap_or(0);
    let has_empty_mana = obj
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(Map::is_empty);
    let has_empty_choices = obj
        .get("choices")
        .and_then(Value::as_array)
        .map_or(true, Vec::is_empty);
    let no_spend_restriction = obj.get("mana_spend_restriction").is_none_or(Value::is_null);
    let no_crew = obj.get("crew_threshold").is_none_or(Value::is_null);

    if !mana_ability
        || !sacrifice_source
        || untap_source
        || sorcery_speed
        || life_payment != 0
        || !has_empty_mana
        || !has_empty_choices
        || !no_spend_restriction
        || !no_crew
    {
        return Err(LoweringError::native(
            "token sacrifice mana activation requires mana_ability=true, sacrifice_source=true, no untap/life/mana/choices/restriction",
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
            tap_source,
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(mana_output_from_fixed_colors(colors)),
        spend_restriction: None,
        requirements: Default::default(),
    };
    Ok(wrap_ability(
        token_id,
        &format!("mana:{fragment_index}"),
        AbilityKind::Activated { activation },
    ))
}

fn self_dies_trigger_event() -> TriggerEvent {
    TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Dies,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    })
}

/// Strictly lossless allowlist lowering for the top 6 exact `(event, label)`
/// `granted_triggered` token fragments observed in `phase6_b4_zero_strict`:
/// 1. `("creature.dies.self", "When this token dies, you gain 1 life.")` (8 total / 7 solo)
/// 2. `("creature.dies.self", "When this token dies, it deals 1 damage to any target.")` (6 total / 3 solo)
/// 3. `("land.enter", "Whenever a land you control enters, this token gets +1/+0 until end of turn.")` (6 total / 5 solo)
/// 4. `("spell.cast", "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent.")` (5 total / 5 solo)
/// 5. `("creature.attacks", "firebending 1")` (4 total / 1 solo)
/// 6. `("creature.attacks", "Whenever this token attacks, you gain 1 life.")` (4 total / 3 solo)
///
/// Reuses `lowering::bestow_granted::lower_granted_triggered_fragment` to enforce
/// exact v1 metadata, and fails closed on every other `(event, label)` pair.
pub(crate) fn lower_token_granted_triggered(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "granted_triggered")?;
    let granted = lower_granted_triggered_fragment(value)?;
    let (ability_id, event, label) = match granted {
        GrantedAbility::Triggered {
            ability_id,
            event,
            label,
            ..
        } => (ability_id, event, label),
        _ => unreachable!("lower_granted_triggered_fragment only returns Triggered"),
    };
    let (trigger_event, targets, instructions): (
        TriggerEvent,
        Vec<TargetRequirement>,
        Vec<Operation>,
    ) = match (event.as_str(), label.as_str()) {
        ("creature.dies.self", "When this token dies, you gain 1 life.") => (
            self_dies_trigger_event(),
            Vec::new(),
            vec![Operation::GainLife { amount: 1 }],
        ),
        ("creature.dies.self", "When this token dies, it deals 1 damage to any target.") => (
            self_dies_trigger_event(),
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
        ),
        (
            "land.enter",
            "Whenever a land you control enters, this token gets +1/+0 until end of turn.",
        ) => (
            TriggerEvent::EnteredBattlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
            },
            Vec::new(),
            vec![Operation::ModifySource {
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }],
        ),
        (
            "spell.cast",
            "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent.",
        ) => (
            TriggerEvent::SpellCast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            Vec::new(),
            vec![Operation::DamageBatch {
                batch: _np_rules_native::game::artifacts::recipient::DamageBatch {
                    amount: AmountExpr::Fixed(1),
                    recipients: vec![RecipientRef::Opponents],
                },
            }],
        ),
        ("creature.attacks", "firebending 1") => (
            TriggerEvent::SelfAttacked,
            Vec::new(),
            vec![Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(1),
                retain_until: ManaRetention::EndOfCombat,
                spend_restriction: None,
                recipient: None,
            }],
        ),
        ("creature.attacks", "firebending 2") => (
            TriggerEvent::SelfAttacked,
            Vec::new(),
            vec![Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfCombat,
                spend_restriction: None,
                recipient: None,
            }],
        ),
        ("creature.attacks", "firebending 4") => (
            TriggerEvent::SelfAttacked,
            Vec::new(),
            vec![Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(4),
                retain_until: ManaRetention::EndOfCombat,
                spend_restriction: None,
                recipient: None,
            }],
        ),
        ("creature.attacks", "Whenever this token attacks, it deals 3 damage to each opponent.") => (
            TriggerEvent::SelfAttacked,
            Vec::new(),
            vec![Operation::DamageBatch {
                batch: _np_rules_native::game::artifacts::recipient::DamageBatch {
                    amount: AmountExpr::Fixed(3),
                    recipients: vec![RecipientRef::Opponents],
                },
            }],
        ),
        (
            "creature.dies.self",
            "When this creature dies, it deals 2 damage to target creature an opponent controls.",
        ) => (
            self_dies_trigger_event(),
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
        ),
        ("creature.attacks", "Whenever this token attacks, you gain 1 life.") => (
            TriggerEvent::SelfAttacked,
            Vec::new(),
            vec![Operation::GainLife { amount: 1 }],
        ),
        (
            "permanent.graveyard.self",
            "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
        ) => (
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
            Vec::new(),
            vec![Operation::LifeBatch {
                batch: _np_rules_native::game::artifacts::recipient::LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::Opponents,
                    gain: _np_rules_native::game::artifacts::recipient::CompanionGain::None,
                },
            }],
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "token granted_triggered {ability_id:?} (event={event:?}) lacks typed trigger effects/target_schema"
            )));
        }
    };
    Ok(AbilityDefinition {
        id: format!("{token_id}:triggered:{fragment_index}"),
        kind: AbilityKind::Triggered {
            event: trigger_event,
        },
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    })
}

/// Fail-closed validator for `granted_triggered` token fragments.
///
/// Reuses `lowering::bestow_granted::lower_granted_triggered_fragment` to enforce
/// the exact v1 metadata shape, then rejects because corpus fragments carry only
/// natural-language `label` with no typed `effects` / `target_schema`.
pub(crate) fn reject_token_granted_triggered(value: &Value) -> LoweringResult<()> {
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

/// Lower a `crew_power_bonus` token fragment (v1/v2 Pilot tokens) into
/// `AbilityKind::QualifiedContinuous` carrying `GrantedAbility::CrewPowerBonus`.
///
/// Reuses `GrantedAbility::CrewPowerBonus`, consumed live by
/// `game::actions::object_payment::crew_power_bonus_for_object` / `validate_crew_tap`.
pub(crate) fn lower_token_crew_power_bonus(
    schema_version: u16,
    token_id: &str,
    fragment_index: usize,
    value: &Value,
) -> LoweringResult<AbilityDefinition> {
    require_v6_token_ability(schema_version, "crew_power_bonus")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("token crew_power_bonus must be an object"))?;
    let version = exact_u64(
        obj.get("schema_version").unwrap_or(&Value::Null),
        "crew_power_bonus.schema_version",
    )?;
    let saddle_mounts = match version {
        1 => {
            has_exact_keys(value, CREW_BONUS_V1_KEYS, "token crew_power_bonus v1")?;
            false
        }
        2 => {
            let v2 = has_exact_keys(value, CREW_BONUS_V2_KEYS, "token crew_power_bonus v2")?;
            exact_bool(&v2["saddle_mounts"], "crew_power_bonus.saddle_mounts")?
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported token crew_power_bonus schema_version {other}"
            )));
        }
    };
    let raw_amount = exact_u64(
        obj.get("amount").unwrap_or(&Value::Null),
        "crew_power_bonus.amount",
    )?;
    let amount = u32::try_from(raw_amount)
        .ok()
        .filter(|&v| v > 0)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "token crew_power_bonus.amount must be a positive u32, got {raw_amount}"
            ))
        })?;
    let mut modifier = empty_self_continuous();
    modifier
        .granted_abilities
        .push(GrantedAbility::CrewPowerBonus {
            amount,
            saddle_mounts,
        });
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrap_ability(
        token_id,
        &format!("crew_power_bonus:{fragment_index}"),
        AbilityKind::QualifiedContinuous { modifier },
    ))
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
    fn token_attack_requirement_preserves_every_combat_and_rejects_extra_filters() {
        let mut frag = json!({"kind":"declaration_requirement","value":{
            "declaration":"attack","kind":"attack_each_combat",
            "template_id":"intrinsic-attack-each-combat-if-able-v1"
        }});
        let lower = |raw: &Value| lower_token_ability_fragment(6,"token:ab1:0",0,&[],raw);
        assert!(matches!(lower(&frag), Ok(TokenFragmentOutcome::Ability(AbilityDefinition {
            kind: AbilityKind::QualifiedContinuous { modifier }, ..
        })) if modifier.declaration_rules == [DeclarationRestriction::AttackEachCombatIfAble]));
        frag["value"]["condition"] = json!("this_turn");
        assert!(lower(&frag).is_err());
    }

    #[test]
    fn token_declaration_limits_preserve_both_minima_and_maximum() {
        let empty = json!({
            "additional_stats":[],"colors_any":[],"colors_none":[],"enchanted":null,
            "goaded":null,"has_any_counter":null,"keywords_any":[],"keywords_none":[],
            "stat":null,"subtypes_any":[],"subtypes_none":[],"supertypes_any":[],
            "supertypes_none":[],"tapped":null,"token":null,"types_any":[],"types_none":[]
        });
        let mut raw = json!({
            "template_id":"intrinsic-attack-block-not-alone-v1","applies_when_condition":true,
            "condition":null,"count":2,"declarations":["attack","block"],"includes_planeswalkers":false,
            "matching":empty,"opposing":empty,"subject":empty,"mode":"minimum_total_selections",
            "option_relation":null,"scope":"self"
        });
        let lower = |raw:&Value| lower_token_declaration_restriction(6,"token:fixture:0",0,raw);
        let AbilityKind::QualifiedContinuous {modifier} = lower(&raw).unwrap().kind else { panic!() };
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::RequiresAnotherAttacker, DeclarationRestriction::RequiresAnotherBlocker
        ]);
        raw["declarations"] = json!(["attack"]);
        assert!(lower(&raw).is_err());
        raw["declarations"] = json!(["block"]);
        raw["template_id"] = json!("intrinsic-maximum-blockers-v1");
        raw["mode"] = json!("maximum_option_uses");
        raw["scope"] = json!("source_option");
        raw["count"] = json!(1);
        let AbilityKind::QualifiedContinuous {modifier} = lower(&raw).unwrap().kind else { panic!() };
        assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::BlockCap {maximum:1}]);
        raw["opposing"]["subtypes_none"] = json!(["Cleric"]);
        assert!(lower(&raw).is_err());
    }

    #[test]
    fn named_graveyard_token_scaling_accepts_only_public_card_counts() {
        use _np_rules_native::game::artifacts::quantity::{QueryDomain, ZoneScope};
        let mut raw = json!({
            "schema_version":1,"calculation":"per_matching_object","minimum_count":0,
            "power":1,"toughness":1,"add_abilities":[],
            "quantity":{"schema_version":7,"scope":"all_zones","literal_name":"Open Archive",
                "counter_name":null,"exclude_attached_object":false,"exclude_source":false,
                "mana_colors":[],"multiplier":1,"offset":0,"reduction":"object_count",
                "query":{"zones":["graveyard"],"token":false}}
        });
        let lower = |raw:&Value| lower_token_query_characteristic_modifier(6,"token:fixture:0",0,raw);
        let AbilityKind::QualifiedContinuous {modifier} = lower(&raw).unwrap().kind else { panic!() };
        let q = modifier.quantity.unwrap();
        assert_eq!(q.quantity.domain,QueryDomain::Graveyard {scope:ZoneScope::AllPlayers});
        assert_eq!(q.quantity.predicate.literal_name.as_deref(),Some("Open Archive"));
        raw["quantity"]["query"]["zones"]=json!(["hand"]);
        assert!(lower(&raw).is_err());
        raw["quantity"]["query"]["zones"]=json!(["graveyard"]);
        raw["quantity"]["query"]["types_all"]=json!(["creature"]);
        assert!(lower(&raw).is_err());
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
        for (template, scope, filtered) in [
            ("intrinsic-block-filter-prohibition-v1", "self", "opposing"),
            ("intrinsic-blocker-filter-evasion-v1", "source_option", "subject"),
        ] {
            let mut fragment = cant_block.clone();
            let value = &mut fragment["value"];
            value["template_id"] = json!(template);
            value["scope"] = json!(scope);
            value[filtered]["subtypes_none"] = json!(["Spirit"]);
            let ab = lower_token_declaration_restriction(6, "token:ab1:0", 0, value).unwrap();
            let AbilityKind::QualifiedContinuous { modifier } = ab.kind else { panic!() };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_none: vec!["spirit".into()],
                ..Default::default()
            };
            let expected = if scope == "self" {
                DeclarationRestriction::CantBlockMatching { predicate }
            } else {
                DeclarationRestriction::CantBeBlockedBy { predicate }
            };
            assert_eq!(modifier.declaration_rules, vec![expected]);
            assert!(lower_token_declaration_restriction(5, "token:ab1:0", 0, value).is_err());
            value[filtered]["colors_any"] = json!(["G"]);
            assert!(lower_token_declaration_restriction(6, "token:ab1:0", 0, value).is_err());
            value[filtered]["colors_any"] = json!([]);
            value["scope"] = json!(if scope == "self" { "source_option" } else { "self" });
            assert!(lower_token_declaration_restriction(6, "token:ab1:0", 0, value).is_err());
        }
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &cant_block).unwrap();
        match outcome {
            TokenFragmentOutcome::Ability(AbilityDefinition {
                kind: AbilityKind::QualifiedContinuous { modifier },
                ..
            }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBlock]
                );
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
        let mut only = bad.clone();
        only["value"]["opposing"]["keywords_none"] = json!(["Flying"]);
        let ability = lower_token_declaration_restriction(6, "token:ab1:0", 0, &only["value"]).unwrap();
        assert!(matches!(ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if matches!(modifier.declaration_rules.as_slice(), [DeclarationRestriction::BlockOnly { allow }]
                if allow.keywords_all == [Keyword::Flying] && allow.types_all == [CardType::Creature])));
        assert!(lower_token_declaration_restriction(5, "token:ab1:0", 0, &only["value"]).is_err());
        only["value"]["opposing"]["types_any"] = json!(["artifact"]);
        assert!(lower_token_declaration_restriction(6, "token:ab1:0", 0, &only["value"]).is_err());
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
                    ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]))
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
                    ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn granted_triggered_and_crew_power_bonus_fail_closed() {
        let unsupported_triggered = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, create two 1/1 green Ooze creature tokens.",
                "schema_version": 1,
                "semantic_key": "card:trigger:front:n1:granted:token:1"
            }
        });
        let err =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &unsupported_triggered)
                .unwrap_err();
        assert!(err.message.contains("lacks typed trigger effects"));

    }

    #[test]
    fn crew_power_bonus_lowers_v1_and_v2_and_validates_strictly() {
        let crew_v1 = json!({
            "kind": "crew_power_bonus",
            "value": { "amount": 2, "schema_version": 1 }
        });
        let TokenFragmentOutcome::Ability(ability_v1) =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &crew_v1).unwrap()
        else {
            panic!("expected Ability");
        };
        assert_eq!(ability_v1.id, "token:ab1:0:crew_power_bonus:0");
        match ability_v1.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::CrewPowerBonus {
                        amount: 2,
                        saddle_mounts: false,
                    }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        let crew_v2 = json!({
            "kind": "crew_power_bonus",
            "value": { "amount": 2, "saddle_mounts": true, "schema_version": 2 }
        });
        let TokenFragmentOutcome::Ability(ability_v2) =
            lower_token_ability_fragment(6, "token:ab1:1", 0, &[], &crew_v2).unwrap()
        else {
            panic!("expected Ability");
        };
        assert_eq!(ability_v2.id, "token:ab1:1:crew_power_bonus:0");
        match ability_v2.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::CrewPowerBonus {
                        amount: 2,
                        saddle_mounts: true,
                    }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        // Fail-closed on invalid amount, schema_version < 6, and unsupported fragment version.
        let zero = json!({
            "kind": "crew_power_bonus",
            "value": { "amount": 0, "schema_version": 1 }
        });
        let v3 = json!({
            "kind": "crew_power_bonus",
            "value": { "amount": 2, "schema_version": 3 }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &zero).is_err());
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &v3).is_err());
        assert!(lower_token_ability_fragment(5, "token:ab1:0", 0, &[], &crew_v1).is_err());
    }

    #[test]
    fn granted_triggered_lowers_top_six_exact_allowlist_specs() {
        let cases = [
            (
                "creature.dies.self",
                "When this token dies, you gain 1 life.",
                0usize,
            ),
            (
                "creature.dies.self",
                "When this token dies, it deals 1 damage to any target.",
                1usize,
            ),
            (
                "land.enter",
                "Whenever a land you control enters, this token gets +1/+0 until end of turn.",
                0usize,
            ),
            (
                "spell.cast",
                "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent.",
                0usize,
            ),
            ("creature.attacks", "firebending 1", 0usize),
            ("creature.attacks", "firebending 2", 0usize),
            ("creature.attacks", "firebending 4", 0usize),
            (
                "creature.attacks",
                "Whenever this token attacks, it deals 3 damage to each opponent.",
                0usize,
            ),
            (
                "creature.dies.self",
                "When this creature dies, it deals 2 damage to target creature an opponent controls.",
                1usize,
            ),
            (
                "creature.attacks",
                "Whenever this token attacks, you gain 1 life.",
                0usize,
            ),
            (
                "permanent.graveyard.self",
                "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
                0usize,
            ),
        ];
        for (idx, (event, label, expected_targets)) in cases.iter().enumerate() {
            let frag = json!({
                "kind": "granted_triggered",
                "value": {
                    "ability_id": format!("trigger:front:n{}:granted:token:1", idx + 1),
                    "event": event,
                    "label": label,
                    "schema_version": 1,
                    "semantic_key": format!("card:trigger:front:n{}:granted:token:1", idx + 1)
                }
            });
            let outcome =
                lower_token_ability_fragment(6, "token:ab1:0", idx, &[], &frag).unwrap();
            let TokenFragmentOutcome::Ability(ability) = outcome else {
                panic!("expected Ability for ({event:?}, {label:?})");
            };
            assert_eq!(ability.id, format!("token:ab1:0:triggered:{idx}"));
            assert_eq!(ability.targets.len(), *expected_targets);
            assert_eq!(ability.instructions.len(), 1);
            assert!(matches!(ability.kind, AbilityKind::Triggered { .. }));
        }

        // Near-miss: right label with wrong event fails closed.
        let wrong_event = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.attacks",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 1,
                "semantic_key": "card:trigger:front:n1:granted:token:1"
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &wrong_event).is_err());

        // Schema version gate: v5 rejected.
        let pest = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 1,
                "semantic_key": "card:trigger:front:n1:granted:token:1"
            }
        });
        assert!(lower_token_ability_fragment(5, "token:ab1:0", 0, &[], &pest).is_err());
    }

    #[test]
    fn toxic_fragment_reuses_granted_ability_toxic() {
        let toxic_one = json!({
            "kind": "toxic",
            "value": { "schema_version": 1, "value": 1 }
        });
        let outcome =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &toxic_one).unwrap();
        let TokenFragmentOutcome::Ability(ability) = outcome else {
            panic!("expected Ability");
        };
        assert_eq!(ability.id, "token:ab1:0:toxic:0");
        match ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::Toxic { value: 1 }]
                );
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        let toxic_zero = json!({
            "kind": "toxic",
            "value": { "schema_version": 1, "value": 0 }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &toxic_zero).is_err());
        assert!(lower_token_ability_fragment(5, "token:ab1:0", 0, &[], &toxic_one).is_err());
    }

    #[test]
    fn granted_activated_lowers_v4_restricted_mana_and_closed_non_mana_shapes() {
        let guff = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "choices": [],
                "cost_text": "{T}",
                "effect_text": "Add {R}. Spend this mana only to cast a planeswalker spell.",
                "fixed_mana_outputs": [{ "R": 1 }],
                "life_payment": 0,
                "mana": {},
                "mana_ability": true,
                "mana_spend_restriction": "mana-restriction-v1|spell.types_any=planeswalker",
                "sacrifice_source": false,
                "schema_version": 4,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": true,
                "untap_source": false
            }
        });
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &guff).unwrap();
        match outcome {
            TokenFragmentOutcome::Ability(AbilityDefinition {
                kind: AbilityKind::Activated { activation },
                ..
            }) => {
                assert_eq!(
                    activation.spend_restriction,
                    Some(ManaSpendRestriction::SpellTypesAny(vec![
                        CardType::Planeswalker
                    ]))
                );
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let mercenary = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "cost_text": "{T}",
                "effect_text": "Target creature you control gets +1/+0 until end of turn. Activate only as a sorcery.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": true,
                "tap_source": true
            }
        });
        let outcome = lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &mercenary).unwrap();
        match outcome {
            TokenFragmentOutcome::Ability(ability) => {
                assert_eq!(ability.id, "token:ab1:0:activated:0");
                assert_eq!(ability.targets.len(), 1);
                assert_eq!(ability.instructions.len(), 1);
                match ability.kind {
                    AbilityKind::Activated { activation } => {
                        assert_eq!(activation.timing, ActivationTiming::Sorcery);
                        assert!(activation.cost.tap_source);
                        assert_eq!(activation.result, ActivationResult::Stack);
                    }
                    other => panic!("expected Activated, got {other:?}"),
                }
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let dragon = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n2:token:1",
                "cost_text": "{R}",
                "effect_text": "this creature gets +1/+0 until end of turn.",
                "fixed_mana_outputs": [],
                "mana": { "R": 1 },
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n2:token:1",
                "sorcery_speed": false,
                "tap_source": false
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &dragon).is_ok());

        let mages_attendant = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "choices": [],
                "cost_text": "{1}, Sacrifice this creature",
                "effect_text": "Counter target noncreature spell unless its controller pays {1}.",
                "fixed_mana_outputs": [],
                "life_payment": 0,
                "mana": { "GENERIC": 1 },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "sacrifice_source": true,
                "schema_version": 2,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": false,
                "untap_source": false
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &mages_attendant).is_ok());

        let worzel = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "cost_text": "{T}",
                "effect_text": "Put a loyalty counter on each planeswalker you control.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": true
            }
        });
        let worzel_outcome =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &worzel).unwrap();
        match worzel_outcome {
            TokenFragmentOutcome::Ability(ability) => {
                assert_eq!(ability.instructions.len(), 1);
                match &ability.instructions[0] {
                    Operation::PlaceCountersOnSet {
                        predicate,
                        kind,
                        count,
                    } => {
                        assert_eq!(*kind, CounterKind::Loyalty);
                        assert_eq!(*count, 1);
                        assert_eq!(predicate.types_all, vec![CardType::Planeswalker]);
                        assert_eq!(predicate.controller, ControllerRelation::ContextController);
                    }
                    other => panic!("expected PlaceCountersOnSet, got {other:?}"),
                }
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let dragon_cap = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n2:token:1",
                "cost_text": "{R}",
                "effect_text": "This creature gets +1/+0 until end of turn.",
                "fixed_mana_outputs": [],
                "mana": { "R": 1 },
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n2:token:1",
                "sorcery_speed": false,
                "tap_source": false
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &dragon_cap).is_ok());

        let equip_two = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:3",
                "cost_text": "{2}",
                "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                "fixed_mana_outputs": [],
                "mana": { "GENERIC": 2 },
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:3",
                "sorcery_speed": true,
                "tap_source": false
            }
        });
        let equip_outcome =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &equip_two).unwrap();
        match equip_outcome {
            TokenFragmentOutcome::Ability(ability) => {
                assert_eq!(ability.targets.len(), 1);
                assert_eq!(
                    ability.instructions,
                    vec![Operation::AttachSource { target: 0 }]
                );
                match ability.kind {
                    AbilityKind::Activated { activation } => {
                        assert_eq!(activation.timing, ActivationTiming::Sorcery);
                        assert_eq!(activation.cost.mana.generic, 2);
                    }
                    other => panic!("expected Activated, got {other:?}"),
                }
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        // Adjacent reject: wrong mana cost for Equip text
        let equip_bad = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:3",
                "cost_text": "{3}",
                "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                "fixed_mana_outputs": [],
                "mana": { "GENERIC": 3 },
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:3",
                "sorcery_speed": true,
                "tap_source": false
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &equip_bad).is_err());

        let crew_three = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n3:token:1",
                "choices": [],
                "cost_text": "Crew 3",
                "crew_threshold": 3,
                "effect_text": "This Vehicle becomes an artifact creature until end of turn. Crew 3.",
                "fixed_mana_outputs": [],
                "life_payment": 0,
                "mana": {},
                "mana_ability": false,
                "mana_spend_restriction": null,
                "sacrifice_source": false,
                "schema_version": 3,
                "semantic_key": "card:ability:granted:front:n3:token:1",
                "sorcery_speed": false,
                "tap_source": false,
                "untap_source": false
            }
        });
        let crew_outcome =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &crew_three).unwrap();
        match crew_outcome {
            TokenFragmentOutcome::Ability(ability) => {
                assert_eq!(
                    ability.instructions,
                    vec![Operation::AddSourceTypesUntilEndOfTurn {
                        types: vec![CardType::Artifact, CardType::Creature]
                    }]
                );
                match ability.kind {
                    AbilityKind::Activated { activation } => {
                        assert_eq!(activation.cost.crew_power, Some(3));
                    }
                    other => panic!("expected Activated, got {other:?}"),
                }
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        // Adjacent reject: crew_threshold == 0
        let crew_zero = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n3:token:1",
                "choices": [],
                "cost_text": "Crew 0",
                "crew_threshold": 0,
                "effect_text": "This Vehicle becomes an artifact creature until end of turn. Crew 0.",
                "fixed_mana_outputs": [],
                "life_payment": 0,
                "mana": {},
                "mana_ability": false,
                "mana_spend_restriction": null,
                "sacrifice_source": false,
                "schema_version": 3,
                "semantic_key": "card:ability:granted:front:n3:token:1",
                "sorcery_speed": false,
                "tap_source": false,
                "untap_source": false
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &crew_zero).is_err());

        // Adjacent reject: unknown non-mana effect text
        let unknown_non_mana = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "cost_text": "{T}",
                "effect_text": "Draw two cards.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": true
            }
        });
        assert!(lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &unknown_non_mana).is_err());

        // Accept: {T}, Sacrifice this creature: Add one mana of any color.
        let tap_sac_any = json!({
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1:token:1",
                "choices": [],
                "cost_text": "{T}, Sacrifice this creature",
                "effect_text": "Add one mana of any color.",
                "fixed_mana_outputs": [{ "W": 1 }, { "U": 1 }, { "B": 1 }, { "R": 1 }, { "G": 1 }],
                "life_payment": 0,
                "mana": {},
                "mana_ability": true,
                "mana_spend_restriction": null,
                "sacrifice_source": true,
                "schema_version": 2,
                "semantic_key": "card:ability:granted:front:n1:token:1",
                "sorcery_speed": false,
                "tap_source": true,
                "untap_source": false
            }
        });
        let tap_sac_outcome =
            lower_token_ability_fragment(6, "token:ab1:0", 0, &[], &tap_sac_any).unwrap();
        match tap_sac_outcome {
            TokenFragmentOutcome::Ability(AbilityDefinition {
                kind: AbilityKind::Activated { activation },
                ..
            }) => {
                assert!(activation.cost.tap_source);
                assert!(activation.cost.sacrifice_source);
                assert_eq!(
                    activation.result,
                    ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                        vec![
                            ManaColor::White,
                            ManaColor::Blue,
                            ManaColor::Black,
                            ManaColor::Red,
                            ManaColor::Green,
                        ]
                    )))
                );
            }
            other => panic!("unexpected outcome: {other:?}"),
        }
    }
}
