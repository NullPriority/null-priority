//! Shared constants and helper routines for combat declaration restriction lowering.

use std::collections::BTreeSet;
use serde_json::{Map, Value};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str, require_keys};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
use np_card_program::artifacts::object_predicate::{ObjectPredicate, PowerBound, ToughnessBound};
use np_card_program::artifacts::quantity::{PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use np_card_program::artifacts::{AbilityKind, CardType};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;
use super::declaration_restrictions_global;

pub(super) const HANDLER: &str = "ability.static.declaration-restriction.v1";
pub(super) const HANDLER_REQUIREMENT: &str = "ability.static.declaration-requirement.v1";
pub(super) const HANDLER_COST: &str = "ability.static.declaration-cost.v1";
pub(super) const CAPABILITY: &str = "combat.declaration.typed_components";
pub(super) const EVENT: &str = "combat.declaration";
pub(super) const COVERAGE_BLOCK: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-509-declare-blockers-step",
];
pub(super) const COVERAGE_ATTACK: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-508-declare-attackers-step",
];
pub(super) const COVERAGE_PARTICIPATION: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-508-declare-attackers-step",
    "cr-509-declare-blockers-step",
];

pub(super) const TEMPLATE_POWER_EVASION: &str = "intrinsic-blocker-stat-evasion-v1";
pub(super) const TEMPLATE_SOURCE_STAT_EVASION: &str = "intrinsic-source-stat-evasion-v1";
pub(super) const TEMPLATE_SOURCE_POWER_EVASION: &str = "source-power-evasion-v1";
pub(super) const TEMPLATE_MINIMUM_BLOCKERS: &str = "intrinsic-minimum-blockers-v1";
pub(super) const TEMPLATE_ATTACK_PROHIBITION: &str = "intrinsic-attack-prohibition-v1";
pub(super) const TEMPLATE_ATTACK_BLOCK_PROHIBITION: &str = "intrinsic-attack-block-prohibition-v1";
pub(super) const ATTACK_ONLY_ALONE: &str = "intrinsic-attack-only-alone-v1";
pub(super) const OTHER_DECLARATIONS_MINIMUM: &str = "intrinsic-other-declarations-minimum-v1";
pub(super) const ATTACKED_PLAYER_THIS_TURN: &str = "intrinsic-already-attacked-player-this-turn-v1";
pub(super) const ATTACHED_CONTROLLER_ATTACK: &str = "attached-source-controller-attack-v1";
pub(super) const ATTACHED_CONTROLLER_BLOCK: &str = "attached-source-controller-block-v1";
pub(super) const GLOBAL_ONE_ATTACK: &str = "global-maximum-1-attack-v1";
pub(super) const GLOBAL_TWO_ATTACK: &str = "global-maximum-2-attack-v1";
pub(super) const GLOBAL_ONE_BLOCK: &str = "global-maximum-1-block-v1";
pub(super) const GLOBAL_TWO_BLOCK: &str = "global-maximum-2-block-v1";
pub(super) const TEMPLATE_ATTACK_NOT_ALONE: &str = "intrinsic-attack-not-alone-v1";
pub(super) const TEMPLATE_ATTACK_BLOCK_NOT_ALONE: &str = "intrinsic-attack-block-not-alone-v1";
pub(super) const TEMPLATE_BLOCK_NOT_ALONE: &str = "intrinsic-block-not-alone-v1";
pub(super) const TEMPLATE_BLOCK_PROHIBITION: &str = "intrinsic-block-prohibition-v1";
pub(super) const TEMPLATE_FIXED_POWER_BLOCK_PROHIBITION: &str = "intrinsic-fixed-power-block-prohibition-v1";
pub(super) const TEMPLATE_COLOR_BLOCK_PROHIBITION: &str = "intrinsic-color-block-prohibition-v1";
pub(super) const TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION: &str = "intrinsic-source-power-block-prohibition-v1";
pub(super) const TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION: &str = "intrinsic-color-power-block-prohibition-v1";
pub(super) const TEMPLATE_BLOCK_FILTER_PROHIBITION: &str = "intrinsic-block-filter-prohibition-v1";
pub(super) const TEMPLATE_BLOCK_ONLY_KEYWORD: &str = "intrinsic-block-only-keyword-v1";
pub(super) const TEMPLATE_BLOCK_CAP: &str = "intrinsic-block-cap-v1";
pub(super) const TEMPLATE_MAX_BLOCKERS: &str = "intrinsic-maximum-blockers-v1";
pub(super) const TEMPLATE_ALLOWED_BLOCKER_FILTER: &str = "intrinsic-allowed-blocker-filter-v1";
pub(super) const TEMPLATE_BLOCKER_FILTER_EVASION: &str = "intrinsic-blocker-filter-evasion-v1";
pub(super) const TEMPLATE_BLOCKER_COLOR_EVASION: &str = "intrinsic-blocker-color-evasion-v1";
pub(super) const TEMPLATE_BLOCKER_SUBTYPE_EVASION: &str = "intrinsic-blocker-subtype-evasion-v1";
pub(super) const TEMPLATE_ATTACKING_ALONE_EVASION: &str = "intrinsic-attacking-alone-evasion-v1";
pub(super) const TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION: &str = "attached-attacking-alone-evasion-v1";
pub(super) const TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION: &str = "opponents-even-mana-value-blockers-v1";
pub(super) const TEMPLATE_UNBLOCKABLE: &str = "intrinsic-unblockable-v1";
pub(super) const TEMPLATE_COMPOUND_FRAGMENTS: &str = "intrinsic-compound-declaration-fragments-v1";
pub(super) const TEMPLATE_ATTACK_EACH_COMBAT: &str = "intrinsic-attack-each-combat-if-able-v1";
pub(super) const TEMPLATE_MUST_BE_BLOCKED: &str = "intrinsic-must-be-blocked-if-able-v1";
pub(super) const TEMPLATE_ALL_ABLE_BLOCKERS: &str = "intrinsic-all-able-blockers-v1";
pub(super) const TEMPLATE_BLOCK_EACH_COMBAT: &str = "intrinsic-block-each-combat-if-able-v1";
pub(super) const TEMPLATE_CONTROLLER_PARTICIPATION: &str =
    "intrinsic-controller-battlefield-attack-block-unless-v1";
pub(super) const TEMPLATE_CONTROLLER_ATTACK_UNLESS: &str =
    "intrinsic-controller-battlefield-attack-unless-v1";
pub(super) const TEMPLATE_CONTROLLER_BLOCK_UNLESS: &str =
    "intrinsic-controller-battlefield-block-unless-v1";
pub(super) const TEMPLATE_CONTROLLER_BLOCK_IF: &str =
    "intrinsic-controller-battlefield-block-if-v1";
pub(super) const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-battlefield-attack-unless-v1";
pub(super) const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF: &str =
    "intrinsic-defending-player-battlefield-attack-if-v1";
pub(super) const TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK: &str = "global-keywordless-attack-prohibition-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS: &str = "intrinsic-public-state-attack-unless-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_ATTACK_IF: &str = "intrinsic-public-state-attack-if-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS: &str =
    "intrinsic-public-state-attack-block-unless-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF: &str = "intrinsic-public-state-attack-block-if-v1";
pub(super) const TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS: &str =
    "intrinsic-cast-noncreature-spell-this-turn-attack-unless-v1";
pub(super) const TEMPLATE_CAST_CREATURE_ATTACK_UNLESS: &str =
    "intrinsic-cast-creature-spell-this-turn-attack-unless-v1";
pub(super) const TEMPLATE_DEFENDER_RAD_EVASION: &str = "intrinsic-defending-player-rad-unblockable-v1";
pub(super) const TEMPLATE_DEFENDER_MOST_CREATURES: &str = "intrinsic-defender-most-creatures-v1";
pub(super) const TEMPLATE_DEFENDER_MONARCH_EVASION: &str = "intrinsic-monarch-controller-evasion-v1";
pub(super) const TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION: &str = "intrinsic-defending-player-shared-subtype-block-unless-v1";
pub(super) const TEMPLATE_DEFENDER_FILTERED_EVASION: &str = "intrinsic-defending-player-conditional-blocker-filter-v1";
pub(super) const TEMPLATE_DEFENDER_EVASION: &str = "intrinsic-defending-player-conditional-unblockable-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS: &str =
    "intrinsic-public-state-evasion-as-long-as-v1";
pub(super) const TEMPLATE_PUBLIC_STATE_EVASION_IF: &str = "intrinsic-public-state-evasion-if-v1";
pub(super) const TEMPLATE_OPPONENT_GOADED_BLOCK_PROHIBITION: &str =
    "opponent-goaded-creature-block-prohibition-v1";
pub(super) const TEMPLATE_GLOBAL_SOURCE_CONTROLLER_BLOCK: &str = "global-source-controller-block-v1";
pub(super) const TEMPLATE_CONTROLLER_STAT_VS_BLOCKER_STAT: &str = "controller-stat-vs-blocker-stat-v1";
pub(super) const TEMPLATE_CONTROLLER_STAT_UNBLOCKABLE: &str = "controller-stat-unblockable-v1";
pub(super) const TEMPLATE_NO_OTHER_CREATURE_EVASION: &str = "intrinsic-no-other-creature-evasion-v1";
pub(super) const TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS: &str =
    "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1";

pub(super) const PREDICATE_SEQ_FIELDS: &[&str] = &[
    "types_any",
    "types_none",
    "supertypes_any",
    "supertypes_none",
    "subtypes_any",
    "subtypes_none",
    "colors_any",
    "colors_none",
    "keywords_any",
    "keywords_none",
    "additional_stats",
];
pub(super) const PREDICATE_NULL_FIELDS: &[&str] = &["token", "goaded", "tapped", "enchanted"];

pub(super) fn is_valid_static_suffix(number: &str) -> bool {
    !number.is_empty()
        && number.len() <= 10
        && number.bytes().all(|b| b.is_ascii_digit())
        && !number.starts_with('0')
        && number.parse::<u32>().is_ok()
}

pub(super) fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

pub(super) fn empty_modifier() -> Modifier {
    Modifier {
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    }
}

pub(super) fn validate_restriction(
    restriction: DeclarationRestriction,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    restriction
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(restriction)
}

pub(super) fn self_declaration_abilities(
    schema_version: u16,
    restrictions: Vec<DeclarationRestriction>,
) -> LoweringResult<AbilityKind> {
    let mut validated = Vec::with_capacity(restrictions.len());
    for restriction in restrictions {
        validated.push(validate_restriction(restriction, schema_version)?);
    }
    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: battlefield_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: validated,
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}

pub(super) fn self_declaration_ability(
    schema_version: u16,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    self_declaration_abilities(schema_version, vec![restriction])
}

pub(super) fn conditional_self_declaration_abilities(
    schema_version: u16,
    condition: PublicCondition,
    restrictions: Vec<DeclarationRestriction>,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "conditional declaration restriction requires schema-v6",
        ));
    }
    let mut validated = Vec::with_capacity(restrictions.len());
    for restriction in restrictions {
        validated.push(validate_restriction(restriction, schema_version)?);
    }
    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: battlefield_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition: Some(condition),
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: validated,
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}

pub(super) fn conditional_self_declaration_ability(
    schema_version: u16,
    condition: PublicCondition,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    conditional_self_declaration_abilities(schema_version, condition, vec![restriction])
}

pub(super) fn noncreature_spells_cast_quantity() -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
            scope: ZoneScope::Controller,
        }),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    }
}

pub(super) fn creature_spells_cast_quantity() -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
            scope: ZoneScope::Controller,
        }),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    }
}

pub(super) fn is_default_declaration_predicate(
    pred: &Map<String, Value>,
    allow_stat: bool,
    allow_keywords_none: bool,
) -> bool {
    for key in PREDICATE_SEQ_FIELDS {
        if allow_keywords_none && *key == "keywords_none" {
            if !pred.get(*key).is_some_and(Value::is_array) {
                return false;
            }
            continue;
        }
        if !pred
            .get(*key)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
        {
            return false;
        }
    }
    for key in PREDICATE_NULL_FIELDS {
        if !pred.get(*key).is_some_and(Value::is_null) {
            return false;
        }
    }
    if let Some(has_counter) = pred.get("has_any_counter") {
        if !has_counter.is_null() {
            return false;
        }
    }
    if let Some(mv_even) = pred.get("mana_value_even") {
        if mv_even.as_bool() != Some(false) {
            return false;
        }
    }
    if !allow_stat && !pred.get("stat").is_some_and(Value::is_null) {
        return false;
    }
    let allowed_extra = pred.contains_key("has_any_counter") as usize
        + pred.contains_key("mana_value_even") as usize;
    pred.len() == 16 + allowed_extra
}

pub(super) fn extract_fragment_value(fragment: &Value) -> LoweringResult<&Map<String, Value>> {
    let frag = require_keys(
        fragment,
        &["kind", "value"],
        "declaration restriction fragment",
    )?;
    if frag.len() != 2 || exact_str(&frag["kind"], "fragment.kind")? != "declaration_restriction" {
        return Err(LoweringError::native(
            "invalid declaration restriction fragment",
        ));
    }
    frag["value"]
        .as_object()
        .ok_or_else(|| LoweringError::native("invalid declaration restriction fragment"))
}

pub(super) fn has_expected_envelope(
    val: &Map<String, Value>,
    template_id: &str,
    scope: &str,
    mode: &str,
    count: u64,
    declaration: &str,
    applies_when_condition: bool,
    require_null_condition: bool,
) -> bool {
    val.get("template_id").and_then(Value::as_str) == Some(template_id)
        && val.get("scope").and_then(Value::as_str) == Some(scope)
        && val.get("mode").and_then(Value::as_str) == Some(mode)
        && val.get("count").and_then(Value::as_u64) == Some(count)
        && val
            .get("declarations")
            .and_then(Value::as_array)
            .is_some_and(|d| d.len() == 1 && d[0].as_str() == Some(declaration))
        && (!require_null_condition || val.get("condition").is_some_and(Value::is_null))
        && val.get("applies_when_condition").and_then(Value::as_bool)
            == Some(applies_when_condition)
        && val.get("option_relation").is_some_and(Value::is_null)
        && val.get("includes_planeswalkers").and_then(Value::as_bool) == Some(false)
        && !val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
}

pub(super) fn get_predicate_parts(
    val: &Map<String, Value>,
) -> LoweringResult<(
    &Map<String, Value>,
    &Map<String, Value>,
    &Map<String, Value>,
)> {
    let subject = val
        .get("subject")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("declaration restriction lacks subject predicate"))?;
    let opposing = val
        .get("opposing")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("declaration restriction lacks opposing predicate"))?;
    let matching = val
        .get("matching")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("declaration restriction lacks matching predicate"))?;
    Ok((subject, opposing, matching))
}

pub(super) fn extract_stat_comparison<'a>(
    pred: &'a Map<String, Value>,
    label: &str,
) -> LoweringResult<(&'a str, &'a str, &'a str, Option<i32>)> {
    let stat = pred
        .get("stat")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{label} lacks a stat comparison")))?;
    let stat_name = exact_str(stat.get("stat").unwrap_or(&Value::Null), "stat.stat")?;
    let operator = exact_str(
        stat.get("operator").unwrap_or(&Value::Null),
        "stat.operator",
    )?;
    let operand = exact_str(stat.get("operand").unwrap_or(&Value::Null), "stat.operand")?;
    let value = match stat.get("value") {
        None | Some(Value::Null) => None,
        Some(raw) => Some(exact_i32(raw, "stat.value")?),
    };
    Ok((stat_name, operator, operand, value))
}

pub(super) fn is_supported_static_shell(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    allow_multiple_handlers: bool,
) -> bool {
    let valid_face = match (ctx.face, ability.resolved_face_id()) {
        (Some(face), Some(face_id)) => face_id == face.face_id,
        (None, Some("front")) => true,
        _ => false,
    };
    let valid_key = match ability.resolved_face_id() {
        Some(face_id) => {
            let prefix = format!("{}:static:{face_id}:n", ctx.record.oracle_id);
            ability
                .key
                .strip_prefix(&prefix)
                .is_some_and(is_valid_static_suffix)
                || ability.key.contains(":static:")
        }
        None => false,
    };
    let coverage: BTreeSet<&str> = ability.coverage.iter().map(String::as_str).collect();
    let expected_block: BTreeSet<&str> = COVERAGE_BLOCK.iter().copied().collect();
    let expected_attack: BTreeSet<&str> = COVERAGE_ATTACK.iter().copied().collect();
    let expected_participation: BTreeSet<&str> = COVERAGE_PARTICIPATION.iter().copied().collect();
    let expected_coverage = match ability.template_id() {
        Some(OTHER_DECLARATIONS_MINIMUM) if ability.handlers.first()
            .and_then(|h| h.pointer("/fragment/value/declarations/0"))
            .and_then(Value::as_str) == Some("attack") => expected_attack,
        Some(ATTACK_ONLY_ALONE | ATTACKED_PLAYER_THIS_TURN | ATTACHED_CONTROLLER_ATTACK
            | GLOBAL_ONE_ATTACK | GLOBAL_TWO_ATTACK) => expected_attack,
        Some(
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS
            | TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF
            | TEMPLATE_ATTACK_PROHIBITION
            | TEMPLATE_ATTACK_NOT_ALONE
            | TEMPLATE_ATTACK_EACH_COMBAT
            | TEMPLATE_CONTROLLER_ATTACK_UNLESS
            | TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK
            | TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS
            | TEMPLATE_PUBLIC_STATE_ATTACK_IF
            | TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS
            | TEMPLATE_CAST_CREATURE_ATTACK_UNLESS
            | declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK
            | declaration_restrictions_global::TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK
            | declaration_restrictions_global::TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM
            | declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK
            | declaration_restrictions_global::TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK
            | declaration_restrictions_global::TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS
            | declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS
            | declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS
            | declaration_restrictions_global::TEMPLATE_MATCHING_COMPANION_MINIMUM,
        ) => expected_attack,
        Some(
            TEMPLATE_CONTROLLER_PARTICIPATION
            | TEMPLATE_ATTACK_BLOCK_NOT_ALONE
            | TEMPLATE_ATTACK_BLOCK_PROHIBITION
            | TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS
            | TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF
            | TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS,
        ) => expected_participation,
        _ => expected_block,
    };
    let valid_coverage = expected_coverage.is_subset(&coverage);
    let valid_caps = ability.has_capability(CAPABILITY);
    let valid_handler_count = if allow_multiple_handlers {
        ability.handlers.len() >= 2
    } else {
        ability.handlers.len() == 1
    };

    matches!(ctx.schema_version, 4..=6)
        && valid_key
        && valid_face
        && ability.event == EVENT
        && ability.active_zone == "battlefield"
        && !ability.requires_arbiter
        && ability.trust_level == "trusted"
        && ability.event_condition.is_none()
        && ability.trigger_limit.is_none()
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.destination.is_none()
        && ability.effects.is_empty()
        && valid_handler_count
        && valid_coverage
        && valid_caps
}

pub(super) fn battlefield_declaration_ability(
    schema_version: u16,
    predicate: ObjectPredicate,
    restrictions: Vec<DeclarationRestriction>,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "battlefield-scoped declaration restriction requires schema-v6",
        ));
    }
    let mut validated = Vec::with_capacity(restrictions.len());
    for restriction in restrictions {
        validated.push(validate_restriction(restriction, schema_version)?);
    }
    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::Battlefield { predicate },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: validated,
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}

pub(super) fn is_default_except(pred: &Map<String, Value>, allowed: &[&str]) -> bool {
    for key in PREDICATE_SEQ_FIELDS {
        if allowed.contains(key) {
            if !pred.get(*key).is_some_and(Value::is_array) {
                return false;
            }
            continue;
        }
        if !pred
            .get(*key)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
        {
            return false;
        }
    }
    for key in PREDICATE_NULL_FIELDS {
        if allowed.contains(key) {
            continue;
        }
        if !pred.get(*key).is_some_and(Value::is_null) {
            return false;
        }
    }
    if !allowed.contains(&"stat") && !pred.get("stat").is_some_and(Value::is_null) {
        return false;
    }
    if let Some(has_counter) = pred.get("has_any_counter")
        && !allowed.contains(&"has_any_counter")
        && !has_counter.is_null()
    {
        return false;
    }
    if let Some(mv_even) = pred.get("mana_value_even")
        && !allowed.contains(&"mana_value_even")
        && mv_even.as_bool() != Some(false)
    {
        return false;
    }
    let allowed_extra = pred.contains_key("has_any_counter") as usize
        + pred.contains_key("mana_value_even") as usize;
    pred.len() == 16 + allowed_extra
}

pub(super) fn apply_fixed_stat_bound(
    predicate: &mut ObjectPredicate,
    pred: &Map<String, Value>,
    label: &str,
) -> LoweringResult<()> {
    match extract_stat_comparison(pred, label)? {
        ("power", "le", "fixed", Some(bound)) => {
            predicate.power = Some(PowerBound::AtMost(bound));
            Ok(())
        }
        ("power", "ge", "fixed", Some(bound)) => {
            predicate.power = Some(PowerBound::AtLeast(bound));
            Ok(())
        }
        ("toughness", "le", "fixed", Some(bound)) => {
            predicate.toughness = Some(ToughnessBound::AtMost(bound));
            Ok(())
        }
        ("toughness", "ge", "fixed", Some(bound)) => {
            predicate.toughness = Some(ToughnessBound::AtLeast(bound));
            Ok(())
        }
        _ => Err(LoweringError::native(format!(
            "unsupported {label} fixed stat bound"
        ))),
    }
}
