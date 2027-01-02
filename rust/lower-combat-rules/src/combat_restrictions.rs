//! Lower source-bound combat declaration restrictions and temporary blocker
//! predicates into `np_card_program::combat_spec::{restrictions, declaration_rules}` and
//! `AbilityKind::QualifiedContinuous`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod attack_payments;
pub mod blocker_choice;
pub mod declaration_restrictions_global;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, exact_u32, exact_u64, is_version_one, keyword_from_name, mana_color_from_symbol,
    require_keys,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::{lower_object_predicate, lower_object_predicate_ext};
use np_card_program::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ManaValueFilter, ObjectPredicate, ObjectStatePredicate,
    PowerBound, ToughnessBound,
};
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use np_card_program::artifacts::{
    AbilityKind, CardType, Keyword, ManaColor, Operation, TargetRequirement,
};
use np_card_program::combat_spec::declaration::{
    ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion,
};
use np_card_program::combat_spec::restrictions::{AttackTaxScope, BlockerRestriction};
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

const HANDLER: &str = "ability.static.declaration-restriction.v1";
const HANDLER_REQUIREMENT: &str = "ability.static.declaration-requirement.v1";
const HANDLER_COST: &str = "ability.static.declaration-cost.v1";
const CAPABILITY: &str = "combat.declaration.typed_components";
const EVENT: &str = "combat.declaration";
const COVERAGE_BLOCK: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-509-declare-blockers-step",
];
const COVERAGE_ATTACK: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-508-declare-attackers-step",
];
const COVERAGE_PARTICIPATION: &[&str] = &[
    "generated_oracle_ir",
    "runtime_static_handler",
    "cr-508-declare-attackers-step",
    "cr-509-declare-blockers-step",
];

const TEMPLATE_POWER_EVASION: &str = "intrinsic-blocker-stat-evasion-v1";
const TEMPLATE_SOURCE_STAT_EVASION: &str = "intrinsic-source-stat-evasion-v1";
const TEMPLATE_SOURCE_POWER_EVASION: &str = "source-power-evasion-v1";
const TEMPLATE_MINIMUM_BLOCKERS: &str = "intrinsic-minimum-blockers-v1";
const TEMPLATE_ATTACK_PROHIBITION: &str = "intrinsic-attack-prohibition-v1";
const TEMPLATE_ATTACK_BLOCK_PROHIBITION: &str = "intrinsic-attack-block-prohibition-v1";
const ATTACK_ONLY_ALONE: &str = "intrinsic-attack-only-alone-v1";
const OTHER_DECLARATIONS_MINIMUM: &str = "intrinsic-other-declarations-minimum-v1";
const ATTACKED_PLAYER_THIS_TURN: &str = "intrinsic-already-attacked-player-this-turn-v1";
const ATTACHED_CONTROLLER_ATTACK: &str = "attached-source-controller-attack-v1";
const ATTACHED_CONTROLLER_BLOCK: &str = "attached-source-controller-block-v1";
const GLOBAL_ONE_ATTACK: &str = "global-maximum-1-attack-v1";
const GLOBAL_TWO_ATTACK: &str = "global-maximum-2-attack-v1";
const GLOBAL_ONE_BLOCK: &str = "global-maximum-1-block-v1";
const GLOBAL_TWO_BLOCK: &str = "global-maximum-2-block-v1";
const TEMPLATE_ATTACK_NOT_ALONE: &str = "intrinsic-attack-not-alone-v1";
const TEMPLATE_ATTACK_BLOCK_NOT_ALONE: &str = "intrinsic-attack-block-not-alone-v1";
const TEMPLATE_BLOCK_NOT_ALONE: &str = "intrinsic-block-not-alone-v1";
const TEMPLATE_BLOCK_PROHIBITION: &str = "intrinsic-block-prohibition-v1";
const TEMPLATE_FIXED_POWER_BLOCK_PROHIBITION: &str = "intrinsic-fixed-power-block-prohibition-v1";
const TEMPLATE_COLOR_BLOCK_PROHIBITION: &str = "intrinsic-color-block-prohibition-v1";
const TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION: &str = "intrinsic-source-power-block-prohibition-v1";
const TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION: &str = "intrinsic-color-power-block-prohibition-v1";
const TEMPLATE_BLOCK_FILTER_PROHIBITION: &str = "intrinsic-block-filter-prohibition-v1";
const TEMPLATE_BLOCK_ONLY_KEYWORD: &str = "intrinsic-block-only-keyword-v1";
const TEMPLATE_BLOCK_CAP: &str = "intrinsic-block-cap-v1";
const TEMPLATE_MAX_BLOCKERS: &str = "intrinsic-maximum-blockers-v1";
const TEMPLATE_ALLOWED_BLOCKER_FILTER: &str = "intrinsic-allowed-blocker-filter-v1";
const TEMPLATE_BLOCKER_FILTER_EVASION: &str = "intrinsic-blocker-filter-evasion-v1";
const TEMPLATE_BLOCKER_COLOR_EVASION: &str = "intrinsic-blocker-color-evasion-v1";
const TEMPLATE_BLOCKER_SUBTYPE_EVASION: &str = "intrinsic-blocker-subtype-evasion-v1";
const TEMPLATE_ATTACKING_ALONE_EVASION: &str = "intrinsic-attacking-alone-evasion-v1";
const TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION: &str = "attached-attacking-alone-evasion-v1";
const TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION: &str = "opponents-even-mana-value-blockers-v1";
const TEMPLATE_UNBLOCKABLE: &str = "intrinsic-unblockable-v1";
const TEMPLATE_COMPOUND_FRAGMENTS: &str = "intrinsic-compound-declaration-fragments-v1";
const TEMPLATE_ATTACK_EACH_COMBAT: &str = "intrinsic-attack-each-combat-if-able-v1";
const TEMPLATE_MUST_BE_BLOCKED: &str = "intrinsic-must-be-blocked-if-able-v1";
const TEMPLATE_ALL_ABLE_BLOCKERS: &str = "intrinsic-all-able-blockers-v1";
const TEMPLATE_BLOCK_EACH_COMBAT: &str = "intrinsic-block-each-combat-if-able-v1";
const TEMPLATE_CONTROLLER_PARTICIPATION: &str =
    "intrinsic-controller-battlefield-attack-block-unless-v1";
const TEMPLATE_CONTROLLER_ATTACK_UNLESS: &str =
    "intrinsic-controller-battlefield-attack-unless-v1";
const TEMPLATE_CONTROLLER_BLOCK_UNLESS: &str =
    "intrinsic-controller-battlefield-block-unless-v1";
const TEMPLATE_CONTROLLER_BLOCK_IF: &str =
    "intrinsic-controller-battlefield-block-if-v1";
const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-battlefield-attack-unless-v1";
const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF: &str =
    "intrinsic-defending-player-battlefield-attack-if-v1";
const TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK: &str = "global-keywordless-attack-prohibition-v1";
const TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS: &str = "intrinsic-public-state-attack-unless-v1";
const TEMPLATE_PUBLIC_STATE_ATTACK_IF: &str = "intrinsic-public-state-attack-if-v1";
const TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS: &str =
    "intrinsic-public-state-attack-block-unless-v1";
const TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF: &str = "intrinsic-public-state-attack-block-if-v1";
const TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS: &str =
    "intrinsic-cast-noncreature-spell-this-turn-attack-unless-v1";
const TEMPLATE_CAST_CREATURE_ATTACK_UNLESS: &str =
    "intrinsic-cast-creature-spell-this-turn-attack-unless-v1";
const TEMPLATE_DEFENDER_RAD_EVASION: &str = "intrinsic-defending-player-rad-unblockable-v1";
const TEMPLATE_DEFENDER_MOST_CREATURES: &str = "intrinsic-defender-most-creatures-v1";
const TEMPLATE_DEFENDER_MONARCH_EVASION: &str = "intrinsic-monarch-controller-evasion-v1";
const TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION: &str = "intrinsic-defending-player-shared-subtype-block-unless-v1";
const TEMPLATE_DEFENDER_FILTERED_EVASION: &str = "intrinsic-defending-player-conditional-blocker-filter-v1";
const TEMPLATE_DEFENDER_EVASION: &str = "intrinsic-defending-player-conditional-unblockable-v1";
const TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS: &str =
    "intrinsic-public-state-evasion-as-long-as-v1";
const TEMPLATE_PUBLIC_STATE_EVASION_IF: &str = "intrinsic-public-state-evasion-if-v1";
const TEMPLATE_OPPONENT_GOADED_BLOCK_PROHIBITION: &str =
    "opponent-goaded-creature-block-prohibition-v1";
const TEMPLATE_GLOBAL_SOURCE_CONTROLLER_BLOCK: &str = "global-source-controller-block-v1";
const TEMPLATE_CONTROLLER_STAT_VS_BLOCKER_STAT: &str = "controller-stat-vs-blocker-stat-v1";
const TEMPLATE_CONTROLLER_STAT_UNBLOCKABLE: &str = "controller-stat-unblockable-v1";
const TEMPLATE_NO_OTHER_CREATURE_EVASION: &str = "intrinsic-no-other-creature-evasion-v1";
const TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS: &str =
    "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1";

const PREDICATE_SEQ_FIELDS: &[&str] = &[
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
const PREDICATE_NULL_FIELDS: &[&str] = &["token", "goaded", "tapped", "enchanted"];

fn is_valid_static_suffix(number: &str) -> bool {
    !number.is_empty()
        && number.len() <= 10
        && number.bytes().all(|b| b.is_ascii_digit())
        && !number.starts_with('0')
        && number.parse::<u32>().is_ok()
}

fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn empty_modifier() -> Modifier {
    Modifier {
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    }
}

fn validate_restriction(
    restriction: DeclarationRestriction,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    restriction
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(restriction)
}

fn self_declaration_abilities(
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

fn self_declaration_ability(
    schema_version: u16,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    self_declaration_abilities(schema_version, vec![restriction])
}

fn conditional_self_declaration_abilities(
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

fn conditional_self_declaration_ability(
    schema_version: u16,
    condition: PublicCondition,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    conditional_self_declaration_abilities(schema_version, condition, vec![restriction])
}

fn noncreature_spells_cast_quantity() -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
            scope: ZoneScope::Controller,
        }),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    }
}

fn creature_spells_cast_quantity() -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
            scope: ZoneScope::Controller,
        }),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    }
}

fn is_default_declaration_predicate(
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

fn extract_fragment_value(fragment: &Value) -> LoweringResult<&Map<String, Value>> {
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

fn has_expected_envelope(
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

fn get_predicate_parts(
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

fn extract_stat_comparison<'a>(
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

fn is_supported_static_shell(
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

fn lower_blocker_stat_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_POWER_EVASION,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_declaration_predicate(subject, true, false)
    {
        return Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
        ));
    }
    match extract_stat_comparison(subject, "blocker restriction")? {
        ("power", "le", "fixed", Some(ceiling)) => {
            let restriction = BlockerRestriction {
                predicate: ObjectPredicate {
                    power: Some(PowerBound::AtMost(ceiling)),
                    ..battlefield_creature_predicate()
                },
            };
            restriction
                .validate(ctx.schema_version)
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AbilityKind::BlockerRestriction { restriction })
        }
        ("power", "ge", "fixed", Some(floor)) => {
            let predicate = ObjectPredicate {
                power: Some(PowerBound::AtLeast(floor)),
                ..battlefield_creature_predicate()
            };
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedBy { predicate },
            )
        }
        ("toughness", operator @ ("ge" | "le"), "fixed", Some(bound)) => {
            let toughness = if operator == "ge" {
                ToughnessBound::AtLeast(bound)
            } else {
                ToughnessBound::AtMost(bound)
            };
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        toughness: Some(toughness),
                        ..battlefield_creature_predicate()
                    },
                },
            )
        }
        _ => Err(LoweringError::native(
            "unsupported source-bound blocker stat comparison",
        )),
    }
}

fn lower_source_stat_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        template_id,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported source stat evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_declaration_predicate(subject, true, false)
    {
        return Err(LoweringError::native(
            "unsupported source stat evasion predicate",
        ));
    }
    match extract_stat_comparison(subject, "source stat evasion")? {
        ("power", "gt", "source", None) => self_declaration_ability(
            ctx.schema_version,
            DeclarationRestriction::CantBeBlockedByPowerGreater,
        ),
        ("power", "lt", "source", None) => self_declaration_ability(
            ctx.schema_version,
            DeclarationRestriction::CantBeBlockedByPowerLess,
        ),
        _ => Err(LoweringError::native(
            "source stat evasion outside power >/< source requires a new DeclarationRestriction variant",
        )),
    }
}

fn lower_minimum_blockers(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let count = exact_u64(
        val.get("count").unwrap_or(&Value::Null),
        "minimum_blockers.count",
    )?;
    let minimum = u16::try_from(count).map_err(|_| {
        LoweringError::native(format!("minimum blockers count {count} exceeds u16 range"))
    })?;
    if !has_expected_envelope(
        val,
        TEMPLATE_MINIMUM_BLOCKERS,
        "source_option",
        "minimum_option_uses",
        count,
        "block",
        true,
        true,
    ) || minimum < 2
    {
        return Err(LoweringError::native(
            "unsupported minimum blockers declaration envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered minimum blockers is outside the closed native domain",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::MinimumBlockers { minimum },
    )
}

fn lower_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCK_PROHIBITION,
        "self",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "intrinsic block prohibition with subject/matching filter is outside the closed native domain",
        ));
    }
    if is_default_declaration_predicate(opposing, false, false) {
        return self_declaration_ability(ctx.schema_version, DeclarationRestriction::CantBlock);
    }
    Err(LoweringError::native(
        "intrinsic block prohibition against a matching opposing predicate requires DeclarationRestriction::CantBlockMatching { predicate }",
    ))
}

fn lower_stat_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template: &str,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(val, template, "self", "prohibit", 0, "block", true, true) {
        return Err(LoweringError::native("unsupported stat block prohibition envelope"));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || opposing.get("stat").and_then(Value::as_object).map(Map::len) != Some(4)
    {
        return Err(LoweringError::native("unsupported stat block prohibition predicates"));
    }
    let restriction = match (template, extract_stat_comparison(opposing, "block prohibition")?) {
        (TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION, ("power", "gt", "source", None))
            if is_default_declaration_predicate(opposing, true, false) =>
        {
            DeclarationRestriction::CantBlockPowerGreater
        }
        (TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION, ("power", "ge", "fixed", Some(_))) => {
            let mut without_colors = opposing.clone();
            without_colors.insert("colors_any".into(), Value::Array(Vec::new()));
            if !is_default_declaration_predicate(&without_colors, true, false)
                || !opposing.get("colors_any").and_then(Value::as_array).is_some_and(|colors| !colors.is_empty())
            {
                return Err(LoweringError::native("color-power prohibition requires a color filter"));
            }
            DeclarationRestriction::CantBlockMatching {
                predicate: lower_declaration_object_predicate(opposing, "color-power block prohibition")?,
            }
        }
        _ => return Err(LoweringError::native("unsupported stat block prohibition comparison")),
    };
    self_declaration_ability(ctx.schema_version, restriction)
}

fn lower_attacking_alone_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template: &str,
) -> LoweringResult<AbilityKind> {
    let attached = template == TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION;
    let scope = if attached { "attached_option" } else { "source_option" };
    if ctx.schema_version < 6 || val.len() != 12
        || !has_expected_envelope(val, template, scope, "prohibit", 0, "block", true, false)
        || val.get("condition") != Some(&serde_json::json!({"kind": "attacking_alone"}))
    {
        return Err(LoweringError::native("invalid attacking-alone evasion envelope"));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if ![subject, opposing, matching].into_iter().all(|p| is_default_declaration_predicate(p, false, false)) {
        return Err(LoweringError::native("unexpected attacking-alone evasion filter"));
    }
    // Intrinsic evasion is checked against the complete attack roster at block time.
    // An attachment must instead test its current recipient.
    if !attached {
        return self_declaration_ability(
            ctx.schema_version,
            DeclarationRestriction::CantBeBlockedWhileAttackingAlone,
        );
    }
    let condition = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Recipient,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            combat_state: Some(CombatStateFilter::AttackingAlone),
            ..ObjectPredicate::default()
        },
    };
    let mut ability = conditional_self_declaration_ability(
        ctx.schema_version, condition, DeclarationRestriction::CantBeBlocked,
    )?;
    let AbilityKind::QualifiedContinuous { modifier } = &mut ability else {
        return Err(LoweringError::native("missing attachment declaration modifier"));
    };
    modifier.base.recipients = RecipientBinding::AttachedObject { predicate: battlefield_creature_predicate() };
    modifier.validate(ctx.schema_version).map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ability)
}

fn lower_opponent_even_mana_value_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !has_expected_envelope(
        val, TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION,
        "source_opponents", "prohibit", 0, "block", true, true,
    )
        || !is_default_except(subject, &["types_any", "mana_value_even"])
        || subject["mana_value_even"].as_bool() != Some(true)
        || lower_string_list(subject, "types_any", "even mana value blocker")?
            .as_slice() != ["creature"]
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native("invalid even mana value blocker prohibition"));
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        ObjectPredicate {
            controller: ControllerRelation::Opponent,
            mana_value: Some(ManaValueFilter::Even),
            ..battlefield_creature_predicate()
        },
        vec![DeclarationRestriction::CantBlock],
    )
}

fn lower_unblockable(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_UNBLOCKABLE,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic unblockable envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic unblockable is outside the closed native domain",
        ));
    }
    self_declaration_ability(ctx.schema_version, DeclarationRestriction::CantBeBlocked)
}

fn lower_attack_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_ATTACK_PROHIBITION,
        "self",
        "prohibit",
        0,
        "attack",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic attack prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic attack prohibition is outside the closed native domain",
        ));
    }
    self_declaration_ability(ctx.schema_version, DeclarationRestriction::CantAttack)
}

fn lower_attack_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let declarations = val
        .get("declarations")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("attack-block prohibition lacks declarations"))?;
    if val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE_ATTACK_BLOCK_PROHIBITION)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || declarations.len() != 2
        || declarations[0].as_str() != Some("attack")
        || declarations[1].as_str() != Some("block")
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported intrinsic attack-block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic attack-block prohibition is outside the closed native domain",
        ));
    }
    self_declaration_abilities(
        ctx.schema_version,
        vec![
            DeclarationRestriction::CantAttack,
            DeclarationRestriction::CantBlock,
        ],
    )
}

fn lower_participation_rule(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template: &str,
) -> LoweringResult<AbilityKind> {
    use DeclarationRestriction as Rule;
    let attack = val.get("declarations").and_then(Value::as_array)
        .and_then(|items| items.first()).and_then(Value::as_str) == Some("attack");
    let (scope, mode, count, action, rule) = match template {
        ATTACK_ONLY_ALONE => ("self", "maximum_total_selections", 1, "attack", Rule::AttackOnlyAlone),
        OTHER_DECLARATIONS_MINIMUM if attack =>
            ("self", "minimum_total_selections", 3, "attack", Rule::RequiresTwoOtherAttackers),
        OTHER_DECLARATIONS_MINIMUM =>
            ("self", "minimum_total_selections", 3, "block", Rule::RequiresTwoOtherBlockers),
        ATTACKED_PLAYER_THIS_TURN =>
            ("self", "prohibit", 0, "attack", Rule::CantAttackSamePlayerThisTurn),
        GLOBAL_ONE_ATTACK | GLOBAL_TWO_ATTACK => {
            let maximum = if template == GLOBAL_ONE_ATTACK { 1 } else { 2 };
            ("global", "maximum_total_selections", u64::from(maximum), "attack", Rule::MaxTotalAttackers { maximum })
        }
        GLOBAL_ONE_BLOCK | GLOBAL_TWO_BLOCK => {
            let maximum = if template == GLOBAL_ONE_BLOCK { 1 } else { 2 };
            ("global", "maximum_total_selections", u64::from(maximum), "block", Rule::MaxTotalBlockers { maximum })
        }
        ATTACHED_CONTROLLER_ATTACK => ("attached", "prohibit", 0, "attack", Rule::CantAttackSourceController),
        ATTACHED_CONTROLLER_BLOCK => ("attached", "prohibit", 0, "block", Rule::CantBlockSourceControllerCreatures),
        _ => return Err(LoweringError::native("unrecognized declaration template")),
    };
    let history = template == ATTACKED_PLAYER_THIS_TURN;
    let attached = scope == "attached";
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if ctx.schema_version != 6 || val.len() != 12
        || val.get("template_id").and_then(Value::as_str) != Some(template)
        || val.get("scope").and_then(Value::as_str) != Some(scope)
        || val.get("mode").and_then(Value::as_str) != Some(mode)
        || val.get("count").and_then(Value::as_u64) != Some(count)
        || val.get("declarations") != Some(&serde_json::json!([action]))
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(attached && attack)
        || val.get("option_relation") != Some(&if attached { Value::from("source_controller") } else { Value::Null })
        || val.get("condition") != Some(&if history {
            serde_json::json!({"fact": "attacked_player", "kind": "turn_history", "player": null})
        } else { Value::Null })
        || ![subject, opposing, matching].into_iter().all(|p| is_default_declaration_predicate(p, false, false))
    {
        return Err(LoweringError::native("invalid participation restriction envelope"));
    }
    if scope == "global" {
        return battlefield_declaration_ability(ctx.schema_version, battlefield_creature_predicate(), vec![rule]);
    }
    let mut ability = self_declaration_ability(ctx.schema_version, rule)?;
    if attached {
        let AbilityKind::QualifiedContinuous { modifier } = &mut ability else {
            return Err(LoweringError::native("missing attachment declaration modifier"));
        };
        modifier.base.recipients = RecipientBinding::AttachedObject { predicate: battlefield_creature_predicate() };
        modifier.validate(ctx.schema_version).map_err(|err| LoweringError::native(err.to_string()))?;
    }
    Ok(ability)
}

fn lower_attack_not_alone(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_ATTACK_NOT_ALONE,
        "self",
        "minimum_total_selections",
        2,
        "attack",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic attack-not-alone envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic attack-not-alone is outside the closed native domain",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::RequiresAnotherAttacker,
    )
}

fn lower_block_not_alone(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCK_NOT_ALONE,
        "self",
        "minimum_total_selections",
        2,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic block-not-alone envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic block-not-alone is outside the closed native domain",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::RequiresAnotherBlocker,
    )
}

fn lower_attack_block_not_alone(
    schema_version: u16,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    // The combined template carries two ordered declarations, not a single action.
    if val.len() != 12
        || val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE_ATTACK_BLOCK_NOT_ALONE)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("minimum_total_selections")
        || val.get("count").and_then(Value::as_u64) != Some(2)
        || !val.get("declarations").and_then(Value::as_array).is_some_and(|d| {
            d.len() == 2 && d[0].as_str() == Some("attack") && d[1].as_str() == Some("block")
        })
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic attack-block-not-alone envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered intrinsic attack-block-not-alone is outside the closed native domain",
        ));
    }
    self_declaration_abilities(
        schema_version,
        vec![
            DeclarationRestriction::RequiresAnotherAttacker,
            DeclarationRestriction::RequiresAnotherBlocker,
        ],
    )
}

fn lower_block_cap(
    schema_version: u16,
    val: &Map<String, Value>,
    template_id: &str,
    mode: &str,
) -> LoweringResult<AbilityKind> {
    let count = exact_u64(val.get("count").unwrap_or(&Value::Null), "block_cap.count")?;
    let maximum = u16::try_from(count)
        .map_err(|_| LoweringError::native(format!("block cap count {count} exceeds u16 range")))?;
    if !has_expected_envelope(
        val,
        template_id,
        "source_option",
        mode,
        count,
        "block",
        true,
        true,
    ) || maximum == 0
    {
        return Err(LoweringError::native(
            "unsupported block cap declaration envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "filtered block cap is outside the closed native domain",
        ));
    }
    self_declaration_ability(
        schema_version,
        DeclarationRestriction::BlockCap { maximum },
    )
}

pub fn lower_token_declaration_limit(
    schema_version: u16, value: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let template = value.get("template_id").and_then(Value::as_str);
    if matches!(template, Some(TEMPLATE_ATTACK_BLOCK_NOT_ALONE | TEMPLATE_MAX_BLOCKERS))
        && value.len() != 12
    {
        return Err(LoweringError::native("unexpected token declaration-limit fields"));
    }
    match template {
        Some(TEMPLATE_ATTACK_BLOCK_NOT_ALONE) => lower_attack_block_not_alone(schema_version, value).map(Some),
        Some(TEMPLATE_MAX_BLOCKERS) => {
            lower_block_cap(schema_version, value, TEMPLATE_MAX_BLOCKERS, "maximum_option_uses").map(Some)
        }
        _ => Ok(None),
    }
}

fn lower_string_list(
    pred: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let Some(raw) = pred.get(key) else {
        return Ok(Vec::new());
    };
    let items = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, &format!("{label}.{key}"))?
            .trim()
            .to_string();
        if s.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key} entries must be non-empty"
            )));
        }
        out.push(s);
    }
    Ok(out)
}

fn lower_declaration_object_predicate(
    pred: &Map<String, Value>,
    label: &str,
) -> LoweringResult<ObjectPredicate> {
    if pred
        .get("mana_value_even")
        .and_then(Value::as_bool)
        .unwrap_or(false)
    {
        return Err(LoweringError::native(format!(
            "{label} mana_value_even filter is outside the closed ObjectPredicate domain"
        )));
    }
    if pred
        .get("additional_stats")
        .and_then(Value::as_array)
        .is_some_and(|items| !items.is_empty())
    {
        return Err(LoweringError::native(format!(
            "{label} additional_stats filter is outside the closed ObjectPredicate domain"
        )));
    }

    let mut out = battlefield_creature_predicate();

    for raw in lower_string_list(pred, "types_any", label)? {
        let ct = card_type_from_name(&raw)
            .ok_or_else(|| LoweringError::native(format!("{label} unsupported type {raw:?}")))?;
        if !out.types_any.contains(&ct) {
            out.types_any.push(ct);
        }
    }
    for raw in lower_string_list(pred, "types_none", label)? {
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("{label} unsupported excluded type {raw:?}"))
        })?;
        if !out.types_none.contains(&ct) {
            out.types_none.push(ct);
        }
    }

    let supertypes_any = lower_string_list(pred, "supertypes_any", label)?;
    if supertypes_any.len() > 1 {
        return Err(LoweringError::native(format!(
            "{label} multi-supertype disjunction ({supertypes_any:?}) is outside ObjectPredicate"
        )));
    }
    for raw in supertypes_any {
        let lowered = raw.to_lowercase();
        if !out.supertypes_all.contains(&lowered) {
            out.supertypes_all.push(lowered);
        }
    }
    for raw in lower_string_list(pred, "supertypes_none", label)? {
        let lowered = raw.to_lowercase();
        if !out.supertypes_none.contains(&lowered) {
            out.supertypes_none.push(lowered);
        }
    }

    for raw in lower_string_list(pred, "subtypes_any", label)? {
        let lowered = raw.to_lowercase();
        if !out.subtypes_any.contains(&lowered) {
            out.subtypes_any.push(lowered);
        }
    }
    for raw in lower_string_list(pred, "subtypes_none", label)? {
        let lowered = raw.to_lowercase();
        if !out.subtypes_none.contains(&lowered) {
            out.subtypes_none.push(lowered);
        }
    }

    for raw in lower_string_list(pred, "colors_any", label)? {
        let color = mana_color_from_symbol(&raw)
            .ok_or_else(|| LoweringError::native(format!("{label} unsupported color {raw:?}")))?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(format!(
                "{label} colorless is not valid in colors_any"
            )));
        }
        if !out.colors_any.contains(&color) {
            out.colors_any.push(color);
        }
    }
    for raw in lower_string_list(pred, "colors_none", label)? {
        let color = mana_color_from_symbol(&raw).ok_or_else(|| {
            LoweringError::native(format!("{label} unsupported excluded color {raw:?}"))
        })?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(format!(
                "{label} colorless is not valid in colors_none"
            )));
        }
        if !out.colors_none.contains(&color) {
            out.colors_none.push(color);
        }
    }

    let keywords_any = lower_string_list(pred, "keywords_any", label)?;
    if keywords_any.len() > 1 {
        return Err(LoweringError::native(format!(
            "{label} multi-keyword disjunction ({keywords_any:?}) is outside ObjectPredicate"
        )));
    }
    for raw in keywords_any {
        let kw = keyword_from_name(&raw)
            .ok_or_else(|| LoweringError::native(format!("{label} unsupported keyword {raw:?}")))?;
        if !out.keywords_all.contains(&kw) {
            out.keywords_all.push(kw);
        }
    }
    for raw in lower_string_list(pred, "keywords_none", label)? {
        let kw = keyword_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("{label} unsupported excluded keyword {raw:?}"))
        })?;
        if !out.keywords_none.contains(&kw) {
            out.keywords_none.push(kw);
        }
    }

    if let Some(raw) = pred.get("token").filter(|v| !v.is_null()) {
        out.token = Some(exact_bool(raw, &format!("{label}.token"))?);
    }
    if let Some(raw) = pred.get("tapped").filter(|v| !v.is_null()) {
        out.tapped = Some(exact_bool(raw, &format!("{label}.tapped"))?);
    }

    let mut state = ObjectStatePredicate::default();
    if let Some(raw) = pred.get("goaded").filter(|v| !v.is_null()) {
        state.goaded = Some(exact_bool(raw, &format!("{label}.goaded"))?);
    }
    if let Some(raw) = pred.get("enchanted").filter(|v| !v.is_null()) {
        state.enchanted = Some(exact_bool(raw, &format!("{label}.enchanted"))?);
    }
    if let Some(raw) = pred.get("has_any_counter").filter(|v| !v.is_null()) {
        state.has_any_counter = Some(exact_bool(raw, &format!("{label}.has_any_counter"))?);
    }
    if !state.is_empty() {
        out.state_predicate = Some(state);
    }

    if pred.get("stat").is_some_and(|v| !v.is_null()) {
        out.power = match extract_stat_comparison(pred, label)? {
            ("power", "le", "fixed", Some(ceiling)) => Some(PowerBound::AtMost(ceiling)),
            ("power", "ge", "fixed", Some(floor)) => Some(PowerBound::AtLeast(floor)),
            other => {
                return Err(LoweringError::native(format!(
                    "{label} unsupported stat comparison {other:?}"
                )));
            }
        };
    }

    if out == battlefield_creature_predicate() {
        return Err(LoweringError::native(format!(
            "{label} requires at least one non-default subject filter"
        )));
    }
    out.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(out)
}

fn lower_blocker_color_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCKER_COLOR_EVASION,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported blocker color evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported blocker color evasion opposing/matching predicate",
        ));
    }
    let predicate = lower_declaration_object_predicate(subject, "blocker color evasion")?;
    if predicate.colors_any.len() == 1
        && predicate
            == (ObjectPredicate {
                colors_any: predicate.colors_any.clone(),
                ..battlefield_creature_predicate()
            })
    {
        return self_declaration_ability(
            ctx.schema_version,
            DeclarationRestriction::CantBeBlockedByColor {
                color: predicate.colors_any[0],
            },
        );
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::CantBeBlockedBy { predicate },
    )
}

fn lower_blocker_subtype_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCKER_SUBTYPE_EVASION,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported blocker subtype evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported blocker subtype evasion opposing/matching predicate",
        ));
    }
    let predicate = lower_declaration_object_predicate(subject, "blocker subtype evasion")?;
    let legacy_token = predicate.subtypes_any.as_slice() == ["token"]
        && is_default_except(subject, &["subtypes_any"]);
    if legacy_token {
        return self_declaration_ability(ctx.schema_version,
            DeclarationRestriction::CantBeBlockedBy { predicate: ObjectPredicate {
                token: Some(true), ..battlefield_creature_predicate()
            }});
    }

    if predicate
        .subtypes_any
        .iter()
        .any(|s| s.eq_ignore_ascii_case("token"))
    {
        return Err(LoweringError::native(
            "blocker subtype evasion with \"Token\" must be emitted as token: true, not a creature subtype",
        ));
    }
    if predicate.subtypes_any.is_empty() {
        return Err(LoweringError::native(
            "blocker subtype evasion requires at least one creature subtype",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::CantBeBlockedBy { predicate },
    )
}

fn lower_blocker_filter_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCKER_FILTER_EVASION,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported blocker-filter evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported blocker-filter evasion opposing/matching predicate",
        ));
    }
    let predicate = lower_declaration_object_predicate(subject, "blocker filter evasion")?;
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::CantBeBlockedBy { predicate },
    )
}

fn lower_allowed_blocker_filter(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_ALLOWED_BLOCKER_FILTER,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported allowed-blocker filter envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported allowed-blocker filter opposing/matching predicate",
        ));
    }
    let non_empty_keys: Vec<&str> = subject
        .iter()
        .filter(|(k, v)| match k.as_str() {
            "mana_value_even" => v.as_bool() == Some(true),
            _ => match v {
                Value::Null => false,
                Value::Array(items) => !items.is_empty(),
                _ => true,
            },
        })
        .map(|(k, _)| k.as_str())
        .collect();
    match non_empty_keys.as_slice() {
        ["subtypes_none"] => {
            let items = subject["subtypes_none"].as_array().ok_or_else(|| {
                LoweringError::native("allowed-blocker subtypes_none must be an array")
            })?;
            if items.len() != 1 {
                return Err(LoweringError::native(
                    "allowed-blocker filter requires exactly one excluded subtype",
                ));
            }
            let raw = exact_str(&items[0], "subject.subtypes_none[0]")?.trim();
            if raw.is_empty() {
                return Err(LoweringError::native(
                    "allowed-blocker subtype must be non-empty",
                ));
            }
            let allow = ObjectPredicate {
                subtypes_any: vec![raw.to_lowercase()],
                ..battlefield_creature_predicate()
            };
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedExcept { allow },
            )
        }
        ["colors_all"] => {
            let items = subject["colors_all"].as_array().ok_or_else(|| {
                LoweringError::native("allowed-blocker colors_all must be an array")
            })?;
            if items.len() != 1 {
                return Err(LoweringError::native(
                    "color blocker exclusion requires exactly one color",
                ));
            }
            let sym = exact_str(&items[0], "subject.colors_all[0]")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native(format!("unsupported blocker color {sym:?}"))
            })?;
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedByColor { color },
            )
        }
        ["colors_none"] => {
            let predicate = lower_declaration_object_predicate(subject, "allowed-blocker filter")?;
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedBy { predicate },
            )
        }
        ["colors_none", "types_none"] | ["types_none", "colors_none"] => {
            let colors = subject["colors_none"].as_array().ok_or_else(|| {
                LoweringError::native("allowed-blocker colors_none must be an array")
            })?;
            let types = subject["types_none"].as_array().ok_or_else(|| {
                LoweringError::native("allowed-blocker types_none must be an array")
            })?;
            if colors.len() == 1
                && types.len() == 1
                && types[0]
                    .as_str()
                    .is_some_and(|t| t.eq_ignore_ascii_case("artifact"))
            {
                let sym = exact_str(&colors[0], "subject.colors_none[0]")?;
                let color = mana_color_from_symbol(sym).ok_or_else(|| {
                    LoweringError::native(format!("unsupported blocker color {sym:?}"))
                })?;
                return self_declaration_ability(
                    ctx.schema_version,
                    DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color },
                );
            }
            let predicate = lower_declaration_object_predicate(subject, "allowed-blocker filter")?;
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedBy { predicate },
            )
        }
        _ => {
            let predicate = lower_declaration_object_predicate(subject, "allowed-blocker filter")?;
            self_declaration_ability(
                ctx.schema_version,
                DeclarationRestriction::CantBeBlockedBy { predicate },
            )
        }
    }
}

fn lower_block_only_keyword(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCK_ONLY_KEYWORD,
        "self",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic block-only-keyword envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_declaration_predicate(opposing, false, true)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic block-only-keyword predicate",
        ));
    }
    let raw_keywords = opposing
        .get("keywords_none")
        .and_then(Value::as_array)
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native("intrinsic block-only-keyword requires opposing.keywords_none")
        })?;
    let mut parsed = Vec::with_capacity(raw_keywords.len());
    for item in raw_keywords {
        let name = exact_str(item, "opposing.keywords_none")?;
        let kw = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported block-only keyword {name:?}"))
        })?;
        parsed.push(kw);
    }
    if parsed.len() != 1 {
        return Err(LoweringError::native(format!(
            "multi-keyword block-only disjunction ({parsed:?}) requires keywords_any on ObjectPredicate"
        )));
    }
    let allow = ObjectPredicate {
        keywords_all: parsed,
        ..battlefield_creature_predicate()
    };
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::BlockOnly { allow },
    )
}

fn non_empty_declaration_predicate_keys(pred: &Map<String, Value>) -> Vec<&str> {
    pred.iter()
        .filter(|(k, v)| match k.as_str() {
            "mana_value_even" => v.as_bool() == Some(true),
            _ => match v {
                Value::Null => false,
                Value::Array(items) => !items.is_empty(),
                _ => true,
            },
        })
        .map(|(k, _)| k.as_str())
        .collect()
}

fn negate_fixed_power_comparison(
    pred: &Map<String, Value>,
    label: &str,
) -> LoweringResult<PowerBound> {
    match extract_stat_comparison(pred, label)? {
        ("power", "ge", "fixed", Some(value)) => {
            let ceiling = value.checked_sub(1).ok_or_else(|| {
                LoweringError::native(format!("{label} power threshold {value} underflows i32"))
            })?;
            Ok(PowerBound::AtMost(ceiling))
        }
        ("power", "le", "fixed", Some(value)) => {
            let floor = value.checked_add(1).ok_or_else(|| {
                LoweringError::native(format!("{label} power threshold {value} overflows i32"))
            })?;
            Ok(PowerBound::AtLeast(floor))
        }
        _ => Err(LoweringError::native(format!(
            "{label} requires a fixed power >= or <= comparison"
        ))),
    }
}

fn lower_fixed_power_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_FIXED_POWER_BLOCK_PROHIBITION,
        "self",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic fixed-power block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_declaration_predicate(opposing, true, false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic fixed-power block prohibition predicate",
        ));
    }
    let power = negate_fixed_power_comparison(opposing, "fixed-power block prohibition")?;
    let allow = ObjectPredicate {
        power: Some(power),
        ..battlefield_creature_predicate()
    };
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::BlockOnly { allow },
    )
}

fn lower_color_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_COLOR_BLOCK_PROHIBITION,
        "self",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic color block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic color block prohibition opposing/matching predicate",
        ));
    }
    if non_empty_declaration_predicate_keys(opposing).as_slice() != ["colors_any"] {
        return Err(LoweringError::native(
            "intrinsic color block prohibition requires strictly opposing.colors_any",
        ));
    }
    let mut colors_none = Vec::new();
    for sym in lower_string_list(opposing, "colors_any", "color block prohibition")? {
        let color = mana_color_from_symbol(&sym)
            .ok_or_else(|| LoweringError::native(format!("unsupported blocked color {sym:?}")))?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(
                "colorless cannot appear in colors_none for color block prohibition",
            ));
        }
        if !colors_none.contains(&color) {
            colors_none.push(color);
        }
    }
    if colors_none.is_empty() {
        return Err(LoweringError::native(
            "intrinsic color block prohibition requires at least one color",
        ));
    }
    let allow = ObjectPredicate {
        colors_none,
        ..battlefield_creature_predicate()
    };
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::BlockOnly { allow },
    )
}

fn lower_block_filter_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_BLOCK_FILTER_PROHIBITION,
        "self",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported intrinsic block-filter prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic block-filter prohibition subject/matching predicate",
        ));
    }
    let mut allow = battlefield_creature_predicate();
    match non_empty_declaration_predicate_keys(opposing).as_slice() {
        ["types_any"] => {
            for raw in lower_string_list(opposing, "types_any", "block-filter prohibition")? {
                let ct = card_type_from_name(&raw).ok_or_else(|| {
                    LoweringError::native(format!(
                        "block-filter prohibition unsupported type {raw:?}"
                    ))
                })?;
                if !allow.types_none.contains(&ct) {
                    allow.types_none.push(ct);
                }
            }
        }
        ["subtypes_any"] => {
            for raw in lower_string_list(opposing, "subtypes_any", "block-filter prohibition")? {
                let lowered = raw.to_lowercase();
                if lowered == "token" {
                    return Err(LoweringError::native(
                        "block-filter prohibition with \"Token\" must be emitted as token: true, not a creature subtype",
                    ));
                }
                if !allow.subtypes_none.contains(&lowered) {
                    allow.subtypes_none.push(lowered);
                }
            }
        }
        ["colors_any"] => {
            for sym in lower_string_list(opposing, "colors_any", "block-filter prohibition")? {
                let color = mana_color_from_symbol(&sym).ok_or_else(|| {
                    LoweringError::native(format!(
                        "block-filter prohibition unsupported color {sym:?}"
                    ))
                })?;
                if color == ManaColor::Colorless {
                    return Err(LoweringError::native(
                        "colorless cannot appear in colors_none for block-filter prohibition",
                    ));
                }
                if !allow.colors_none.contains(&color) {
                    allow.colors_none.push(color);
                }
            }
        }
        ["keywords_any"] => {
            for raw in lower_string_list(opposing, "keywords_any", "block-filter prohibition")? {
                let kw = keyword_from_name(&raw).ok_or_else(|| {
                    LoweringError::native(format!(
                        "block-filter prohibition unsupported keyword {raw:?}"
                    ))
                })?;
                if !allow.keywords_none.contains(&kw) {
                    allow.keywords_none.push(kw);
                }
            }
        }
        ["token"] => {
            let b = exact_bool(
                opposing.get("token").unwrap_or(&Value::Null),
                "opposing.token",
            )?;
            allow.token = Some(!b);
        }
        ["stat"] => {
            allow.power = Some(negate_fixed_power_comparison(
                opposing,
                "block-filter prohibition",
            )?);
        }
        other => {
            return Err(LoweringError::native(format!(
                "intrinsic block-filter prohibition with opposing keys {other:?} is outside the lossless BlockOnly domain"
            )));
        }
    }
    if allow == battlefield_creature_predicate() {
        return Err(LoweringError::native(
            "intrinsic block-filter prohibition requires at least one non-default opposing filter",
        ));
    }
    allow
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::BlockOnly { allow },
    )
}

fn lower_controller_participation(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "conditional participation rule requires schema-v6",
        ));
    }
    let declarations = val
        .get("declarations")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("participation restriction lacks declarations"))?;
    if val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE_CONTROLLER_PARTICIPATION)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || declarations.len() != 2
        || declarations[0].as_str() != Some("attack")
        || declarations[1].as_str() != Some("block")
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(false)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
    {
        return Err(LoweringError::native(
            "unsupported conditional participation restriction envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported conditional participation predicate",
        ));
    }
    let condition = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("participation condition must be an object"))?;
    if condition.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || condition.get("player").and_then(Value::as_str) != Some("source_controller")
        || condition.keys().any(|key| ![
            "kind", "player", "exclude_source", "minimum", "maximum", "compare_player", "predicates_any",
        ].contains(&key.as_str()))
        || !condition.get("maximum").is_none_or(Value::is_null)
        || !condition.get("compare_player").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(
            "participation restriction has an unsupported battlefield condition",
        ));
    }
    let predicates = condition
        .get("predicates_any")
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("participation rule requires one fixed creature power threshold")
        })?;
    let pred = predicates[0]
        .as_object()
        .ok_or_else(|| LoweringError::native("participation predicate must be an object"))?;
    let exclude_source = exact_bool(&condition["exclude_source"], "condition.exclude_source")?;
    let minimum = exact_i32(&condition["minimum"], "condition.minimum")?;
    if minimum <= 0 {
        return Err(LoweringError::native("participation count must be positive"));
    }
    if pred.get("stat").is_some_and(Value::is_null) && is_default_except(pred, &["types_any", "subtypes_any"]) {
        let types = lower_string_list(pred, "types_any", "participation count")?;
        let subtypes = lower_string_list(pred, "subtypes_any", "participation count")?;
        let (types_any, subtypes_any) = match (types.as_slice(), subtypes.as_slice()) {
            ([card_type], []) => {
                let card_type = card_type_from_name(card_type).ok_or_else(|| LoweringError::native(
                    "participation count requires a recognized permanent type",
                ))?;
                if !matches!(card_type, CardType::Creature | CardType::Land) {
                    return Err(LoweringError::native("unsupported participation permanent type"));
                }
                (vec![card_type], Vec::new())
            }
            ([], [subtype]) if !subtype.is_empty() && subtype.trim() == subtype =>
                (Vec::new(), vec![subtype.to_ascii_lowercase()]),
            _ => return Err(LoweringError::native("unsupported participation count filter")),
        };
        let quantity = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any, subtypes_any, exclude_source, ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        return conditional_self_declaration_abilities(
            ctx.schema_version,
            PublicCondition::QuantityAtMost { quantity, maximum: minimum - 1 },
            vec![DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock],
        );
    }
    if !exclude_source || minimum != 1 || !is_default_except(pred, &["types_any", "stat"])
        || pred.get("stat").and_then(Value::as_object).map(Map::len) != Some(4)
    {
        return Err(LoweringError::native("unsupported completed-stat participation restriction"));
    }
    let types_any = pred
        .get("types_any")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("participation predicate lacks types_any"))?;
    if types_any.len() != 1
        || !types_any[0]
            .as_str()
            .is_some_and(|t| t.eq_ignore_ascii_case("creature"))
    {
        return Err(LoweringError::native(
            "participation rule requires a creature predicate",
        ));
    }
    let threshold = match extract_stat_comparison(pred, "participation rule")? {
        ("power", "ge", "fixed", Some(value)) => value,
        _ => {
            return Err(LoweringError::native(
                "participation rule requires a fixed power >= threshold",
            ));
        }
    };
    let other_creatures = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            power: Some(PowerBound::AtLeast(threshold)),
            exclude_source: true,
            ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Count,
    };
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::CantAttackOrBlockUnless {
            other_creatures,
            minimum: 1,
        },
    )
}

fn lower_defending_battlefield_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_defending_battlefield_attack_condition(
        ctx,
        val,
        TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
        false,
    )
}

fn lower_defending_battlefield_attack_condition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    applies_when_condition: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "defending-player battlefield attack condition requires schema-v6",
        ));
    }
    if !has_expected_envelope(
        val,
        template_id,
        "self",
        "prohibit",
        0,
        "attack",
        applies_when_condition,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported defending-player battlefield attack condition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported defending-player battlefield attack-unless predicate",
        ));
    }
    const CONDITION_KEYS: &[&str] = &[
        "kind",
        "player",
        "predicates_any",
        "minimum",
        "maximum",
        "exclude_source",
        "compare_player",
    ];
    let raw_condition = val
        .get("condition")
        .ok_or_else(|| LoweringError::native("attack-unless condition must be an object"))?;
    let condition = require_keys(
        raw_condition,
        CONDITION_KEYS,
        "defending-player battlefield attack-unless condition",
    )?;
    if condition.len() != CONDITION_KEYS.len() {
        return Err(LoweringError::native(
            "defending-player battlefield attack-unless condition has unexpected keys",
        ));
    }
    if exact_str(&condition["kind"], "condition.kind")? != "battlefield_count"
        || exact_str(&condition["player"], "condition.player")? != "defending_player"
    {
        return Err(LoweringError::native(
            "attack-unless requires a defending_player battlefield_count condition",
        ));
    }
    if exact_bool(&condition["exclude_source"], "condition.exclude_source")? {
        return Err(LoweringError::native(
            "defending-player battlefield attack-unless does not support exclude_source",
        ));
    }
    if !condition["compare_player"].is_null() {
        return Err(LoweringError::native(
            "defending-player battlefield attack-unless does not support compare_player",
        ));
    }
    let raw_predicates = condition["predicates_any"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native("attack-unless condition requires non-empty predicates_any")
        })?;
    let minimum = exact_u32(&condition["minimum"], "condition.minimum")?;
    let maximum = match &condition["maximum"] {
        Value::Null => None,
        raw => Some(exact_u32(raw, "condition.maximum")?),
    };

    let base_battlefield = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    let label = "defending-player battlefield attack-unless";
    let mut predicates_any = Vec::with_capacity(raw_predicates.len());
    for raw_pred in raw_predicates {
        let pred = raw_pred.as_object().ok_or_else(|| {
            LoweringError::native("defending-player attack-unless predicate must be an object")
        })?;
        let mut out = base_battlefield.clone();
        let keys = non_empty_declaration_predicate_keys(pred);
        for key in keys {
            match key {
                "types_any" => {
                    for raw in lower_string_list(pred, "types_any", label)? {
                        let ct = card_type_from_name(&raw).ok_or_else(|| {
                            LoweringError::native(format!("{label} unsupported type {raw:?}"))
                        })?;
                        if !out.types_any.contains(&ct) {
                            out.types_any.push(ct);
                        }
                    }
                }
                "types_none" => {
                    for raw in lower_string_list(pred, "types_none", label)? {
                        let ct = card_type_from_name(&raw).ok_or_else(|| {
                            LoweringError::native(format!(
                                "{label} unsupported excluded type {raw:?}"
                            ))
                        })?;
                        if !out.types_none.contains(&ct) {
                            out.types_none.push(ct);
                        }
                    }
                }
                "supertypes_any" => {
                    let supertypes_any = lower_string_list(pred, "supertypes_any", label)?;
                    if supertypes_any.len() > 1 {
                        return Err(LoweringError::native(format!(
                            "{label} multi-supertype disjunction ({supertypes_any:?}) is outside ObjectPredicate"
                        )));
                    }
                    for raw in supertypes_any {
                        let lowered = raw.to_lowercase();
                        if !out.supertypes_all.contains(&lowered) {
                            out.supertypes_all.push(lowered);
                        }
                    }
                }
                "supertypes_none" => {
                    for raw in lower_string_list(pred, "supertypes_none", label)? {
                        let lowered = raw.to_lowercase();
                        if !out.supertypes_none.contains(&lowered) {
                            out.supertypes_none.push(lowered);
                        }
                    }
                }
                "subtypes_any" => {
                    for raw in lower_string_list(pred, "subtypes_any", label)? {
                        let lowered = raw.to_lowercase();
                        if !out.subtypes_any.contains(&lowered) {
                            out.subtypes_any.push(lowered);
                        }
                    }
                }
                "subtypes_none" => {
                    for raw in lower_string_list(pred, "subtypes_none", label)? {
                        let lowered = raw.to_lowercase();
                        if !out.subtypes_none.contains(&lowered) {
                            out.subtypes_none.push(lowered);
                        }
                    }
                }
                "colors_any" => {
                    for raw in lower_string_list(pred, "colors_any", label)? {
                        let color = mana_color_from_symbol(&raw).ok_or_else(|| {
                            LoweringError::native(format!("{label} unsupported color {raw:?}"))
                        })?;
                        if color == ManaColor::Colorless {
                            return Err(LoweringError::native(format!(
                                "{label} colorless is not valid in colors_any"
                            )));
                        }
                        if !out.colors_any.contains(&color) {
                            out.colors_any.push(color);
                        }
                    }
                }
                "colors_none" => {
                    for raw in lower_string_list(pred, "colors_none", label)? {
                        let color = mana_color_from_symbol(&raw).ok_or_else(|| {
                            LoweringError::native(format!(
                                "{label} unsupported excluded color {raw:?}"
                            ))
                        })?;
                        if color == ManaColor::Colorless {
                            return Err(LoweringError::native(format!(
                                "{label} colorless is not valid in colors_none"
                            )));
                        }
                        if !out.colors_none.contains(&color) {
                            out.colors_none.push(color);
                        }
                    }
                }
                "keywords_any" => {
                    let keywords_any = lower_string_list(pred, "keywords_any", label)?;
                    if keywords_any.len() > 1 {
                        return Err(LoweringError::native(format!(
                            "{label} multi-keyword disjunction ({keywords_any:?}) is outside ObjectPredicate"
                        )));
                    }
                    for raw in keywords_any {
                        let kw = keyword_from_name(&raw).ok_or_else(|| {
                            LoweringError::native(format!("{label} unsupported keyword {raw:?}"))
                        })?;
                        if !out.keywords_all.contains(&kw) {
                            out.keywords_all.push(kw);
                        }
                    }
                }
                "keywords_none" => {
                    for raw in lower_string_list(pred, "keywords_none", label)? {
                        let kw = keyword_from_name(&raw).ok_or_else(|| {
                            LoweringError::native(format!(
                                "{label} unsupported excluded keyword {raw:?}"
                            ))
                        })?;
                        if !out.keywords_none.contains(&kw) {
                            out.keywords_none.push(kw);
                        }
                    }
                }
                "token" => {
                    out.token = Some(exact_bool(&pred["token"], &format!("{label}.token"))?);
                }
                "tapped" => {
                    out.tapped = Some(exact_bool(&pred["tapped"], &format!("{label}.tapped"))?);
                }
                "goaded" | "enchanted" | "has_any_counter" => {
                    let state = out
                        .state_predicate
                        .get_or_insert_with(ObjectStatePredicate::default);
                    let flag = exact_bool(&pred[key], &format!("{label}.{key}"))?;
                    match key {
                        "goaded" => state.goaded = Some(flag),
                        "enchanted" => state.enchanted = Some(flag),
                        "has_any_counter" => state.has_any_counter = Some(flag),
                        _ => unreachable!(),
                    }
                }
                "stat" => {
                    out.power = match extract_stat_comparison(pred, label)? {
                        ("power", "le", "fixed", Some(ceiling)) => {
                            Some(PowerBound::AtMost(ceiling))
                        }
                        ("power", "ge", "fixed", Some(floor)) => Some(PowerBound::AtLeast(floor)),
                        other => {
                            return Err(LoweringError::native(format!(
                                "{label} unsupported stat comparison {other:?}"
                            )));
                        }
                    };
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "{label} unsupported predicate key {other:?}"
                    )));
                }
            }
        }
        if out == base_battlefield {
            return Err(LoweringError::native(format!(
                "{label} predicate requires at least one non-default filter"
            )));
        }
        out.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        predicates_any.push(out);
    }

    let (minimum, maximum) = if applies_when_condition {
        if minimum != 1 || maximum.is_some() {
            return Err(LoweringError::native(
                "defending-player battlefield attack-if requires minimum 1 and no maximum",
            ));
        }
        (0, Some(0))
    } else {
        (minimum, maximum)
    };
    let declaration_rule = DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
        predicates_any,
        minimum,
        maximum,
    };
    declaration_rule
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    self_declaration_ability(ctx.schema_version, declaration_rule)
}

fn lower_global_keywordless_attack_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "global keywordless attack prohibition requires schema-v6",
        ));
    }
    if !has_expected_envelope(
        val,
        TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK,
        "global",
        "prohibit",
        0,
        "attack",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported global keywordless attack prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_declaration_predicate(subject, false, true)
    {
        return Err(LoweringError::native(
            "unsupported global keywordless attack prohibition predicate",
        ));
    }
    let raw_keywords = subject
        .get("keywords_none")
        .and_then(Value::as_array)
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native(
                "global keywordless attack prohibition requires non-empty subject.keywords_none",
            )
        })?;
    let mut keywords_none = Vec::with_capacity(raw_keywords.len());
    for item in raw_keywords {
        let name = exact_str(item, "subject.keywords_none")?;
        let kw = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported global attack prohibition keyword {name:?}"
            ))
        })?;
        if !keywords_none.contains(&kw) {
            keywords_none.push(kw);
        }
    }
    let restriction = validate_restriction(DeclarationRestriction::CantAttack, ctx.schema_version)?;
    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    keywords_none,
                    ..battlefield_creature_predicate()
                },
            },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: vec![restriction],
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
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}

fn battlefield_declaration_ability(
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

fn is_default_except(pred: &Map<String, Value>, allowed: &[&str]) -> bool {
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

fn apply_fixed_stat_bound(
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

fn lower_opponent_goaded_block_prohibition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_OPPONENT_GOADED_BLOCK_PROHIBITION,
        "source_opponents",
        "prohibit",
        0,
        "block",
        true,
        true,
    ) {
        return Err(LoweringError::native(
            "unsupported opponent goaded block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_except(subject, &["goaded"])
        || subject.get("goaded").and_then(Value::as_bool) != Some(true)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported opponent goaded block prohibition predicate",
        ));
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        ObjectPredicate {
            controller: ControllerRelation::Opponent,
            state_predicate: Some(ObjectStatePredicate {
                goaded: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..battlefield_creature_predicate()
        },
        vec![DeclarationRestriction::CantBlock],
    )
}

fn lower_global_source_controller_block(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_GLOBAL_SOURCE_CONTROLLER_BLOCK)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || val.get("option_relation").and_then(Value::as_str) != Some("source_controller")
        || val
            .get("declarations")
            .and_then(Value::as_array)
            .is_none_or(|d| d.len() != 1 || d[0].as_str() != Some("block"))
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported global source-controller block prohibition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_except(subject, &["keywords_any"])
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported global source-controller block prohibition predicate",
        ));
    }
    let raw_keywords = subject
        .get("keywords_any")
        .and_then(Value::as_array)
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native(
                "global source-controller block prohibition requires non-empty subject.keywords_any",
            )
        })?;
    let mut rules = Vec::with_capacity(raw_keywords.len());
    for item in raw_keywords {
        let name = exact_str(item, "subject.keywords_any")?;
        let kw = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported global source-controller block prohibition keyword {name:?}"
            ))
        })?;
        rules.push(DeclarationRestriction::CantBeBlockedBy {
            predicate: ObjectPredicate {
                keywords_all: vec![kw],
                ..battlefield_creature_predicate()
            },
        });
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        ObjectPredicate {
            controller: ControllerRelation::ContextController,
            ..battlefield_creature_predicate()
        },
        rules,
    )
}

fn lower_controller_stat_vs_blocker_stat(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_CONTROLLER_STAT_VS_BLOCKER_STAT)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || val.get("option_relation").and_then(Value::as_str) != Some("source_controller")
        || val
            .get("declarations")
            .and_then(Value::as_array)
            .is_none_or(|d| d.len() != 1 || d[0].as_str() != Some("block"))
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported controller stat vs blocker stat envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, true, false)
        || !is_default_declaration_predicate(opposing, true, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported controller stat vs blocker stat predicate",
        ));
    }
    let mut attacker_predicate = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        ..battlefield_creature_predicate()
    };
    apply_fixed_stat_bound(&mut attacker_predicate, opposing, "opposing")?;
    let mut blocker_predicate = battlefield_creature_predicate();
    apply_fixed_stat_bound(&mut blocker_predicate, subject, "subject")?;
    battlefield_declaration_ability(
        ctx.schema_version,
        attacker_predicate,
        vec![DeclarationRestriction::CantBeBlockedBy {
            predicate: blocker_predicate,
        }],
    )
}

fn lower_controller_stat_unblockable(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE_CONTROLLER_STAT_UNBLOCKABLE)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || val.get("option_relation").and_then(Value::as_str) != Some("source_controller")
        || val
            .get("declarations")
            .and_then(Value::as_array)
            .is_none_or(|d| d.len() != 1 || d[0].as_str() != Some("block"))
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported controller stat unblockable envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, true, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported controller stat unblockable predicate",
        ));
    }
    let mut attacker_predicate = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        ..battlefield_creature_predicate()
    };
    apply_fixed_stat_bound(&mut attacker_predicate, opposing, "opposing")?;
    battlefield_declaration_ability(
        ctx.schema_version,
        attacker_predicate,
        vec![DeclarationRestriction::CantBeBlocked],
    )
}

fn lower_no_other_creature_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_NO_OTHER_CREATURE_EVASION,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported no-other-creature evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported no-other-creature evasion predicate",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("no-other-creature evasion condition must be an object")
        })?;
    if cond.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || cond.get("player").and_then(Value::as_str) != Some("source_controller")
        || cond.get("exclude_source").and_then(Value::as_bool) != Some(true)
        || cond.get("maximum").and_then(Value::as_u64) != Some(0)
        || cond.get("minimum").and_then(Value::as_u64).unwrap_or(0) != 0
        || !cond
            .get("compare_player")
            .is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(
            "unsupported no-other-creature evasion condition",
        ));
    }
    let predicates = cond
        .get("predicates_any")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("no-other-creature evasion lacks predicates_any")
        })?;
    if predicates.len() != 1 {
        return Err(LoweringError::native(
            "no-other-creature evasion requires exactly one predicate",
        ));
    }
    let pred_map = predicates[0].as_object().ok_or_else(|| {
        LoweringError::native("no-other-creature evasion predicate must be an object")
    })?;
    if !is_default_except(pred_map, &["types_any"])
        || pred_map
            .get("types_any")
            .and_then(Value::as_array)
            .is_none_or(|t| t.len() != 1 || t[0].as_str() != Some("Creature"))
    {
        return Err(LoweringError::native(
            "no-other-creature evasion requires Creature types_any predicate",
        ));
    }
    conditional_self_declaration_ability(
        ctx.schema_version,
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    exclude_source: true,
                    ..battlefield_creature_predicate()
                },
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        },
        DeclarationRestriction::CantBeBlocked,
    )
}

fn lower_controlled_creature_died_attack_block_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let declarations = val
        .get("declarations")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("controlled-creature-died restriction lacks declarations")
        })?;
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || declarations.len() != 2
        || declarations[0].as_str() != Some("attack")
        || declarations[1].as_str() != Some("block")
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(false)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported controlled-creature-died attack-block restriction envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported controlled-creature-died attack-block restriction predicate",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("controlled-creature-died condition must be an object")
        })?;
    if cond.get("kind").and_then(Value::as_str) != Some("turn_history")
        || cond.get("player").and_then(Value::as_str) != Some("source_controller")
        || cond.get("fact").and_then(Value::as_str) != Some("creature_died_under_control")
    {
        return Err(LoweringError::native(
            "unsupported controlled-creature-died turn_history condition",
        ));
    }
    conditional_self_declaration_abilities(
        ctx.schema_version,
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        },
        vec![
            DeclarationRestriction::CantAttack,
            DeclarationRestriction::CantBlock,
        ],
    )
}

fn lower_controller_creature_completed_attack(
    ctx: &LoweringContext<'_>,
    pred: &Map<String, Value>,
    exclude_source: bool,
) -> LoweringResult<AbilityKind> {
    let invalid = || LoweringError::native("unsupported completed-stat attacker condition");
    if !is_default_except(pred, &["types_any", "stat", "additional_stats"])
        || !matches!(lower_string_list(pred, "types_any", "completed attack condition")?.as_slice(),
            [name] if name.eq_ignore_ascii_case("creature"))
        || pred.get("stat").and_then(Value::as_object).map(Map::len) != Some(4)
    {
        return Err(invalid());
    }
    let additional = pred["additional_stats"].as_array().ok_or_else(invalid)?;
    let stat = match (extract_stat_comparison(pred, "completed attack condition")?, additional.as_slice()) {
        (("power", "ge", "fixed", Some(minimum)), []) =>
            ControllerCreatureStatRequirement::MinimumPower { minimum },
        (("power", "eq", "fixed", Some(power)), [other])
            if other.as_object().is_some_and(|fields| fields.len() == 4)
                && other["stat"].as_str() == Some("toughness")
                && other["operator"].as_str() == Some("eq")
                && other["operand"].as_str() == Some("fixed") =>
            ControllerCreatureStatRequirement::ExactPowerToughness {
                power,
                toughness: exact_i32(&other["value"], "completed attack condition toughness")?,
            },
        _ => return Err(invalid()),
    };
    self_declaration_ability(ctx.schema_version,
        DeclarationRestriction::CantAttackUnlessControllerHasCreature { stat, exclude_source })
}

fn lower_controller_battlefield_declaration_condition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    declaration: &str,
    applies_when_condition: bool,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "controller battlefield {declaration} condition requires schema-v6"
        )));
    }
    if !has_expected_envelope(
        val,
        template_id,
        "self",
        "prohibit",
        0,
        declaration,
        applies_when_condition,
        false,
    ) {
        return Err(LoweringError::native(format!(
            "unsupported controller battlefield {declaration} condition envelope"
        )));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(format!(
            "unsupported controller battlefield {declaration} condition predicate"
        )));
    }
    let condition = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("controller declaration condition must be an object"))?;
    if condition.get("compare_player").is_some_and(|value| !value.is_null()) {
        return declaration_restrictions_global::lower_participant_count_comparison(
            ctx, condition, declaration, applies_when_condition,
        );
    }
    if condition.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || condition.get("player").and_then(Value::as_str) != Some("source_controller")
        || exact_u64(
            condition.get("minimum").unwrap_or(&Value::Null),
            "condition.minimum",
        )? != 1
        || !condition.get("maximum").is_none_or(Value::is_null)
        || !condition.get("compare_player").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(format!(
            "controller {declaration} condition has an unsupported battlefield condition"
        )));
    }
    let exclude_source = condition
        .get("exclude_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let predicates = condition
        .get("predicates_any")
        .and_then(Value::as_array)
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native(format!(
                "controller {declaration} condition requires non-empty predicates_any"
            ))
        })?;
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        exclude_source,
        ..ObjectPredicate::default()
    };
    if predicates.len() == 1 {
        let pred = predicates[0]
            .as_object()
            .ok_or_else(|| LoweringError::native("controller condition predicate must be an object"))?;
        if pred.get("stat").is_some_and(|v| !v.is_null())
            || pred
                .get("additional_stats")
                .and_then(Value::as_array)
                .is_some_and(|items| !items.is_empty())
        {
            if declaration == "attack" && !applies_when_condition
                && condition.get("exclude_source").and_then(Value::as_bool).is_some()
                && condition.keys().all(|key| [
                    "kind", "player", "predicates_any", "minimum", "maximum", "exclude_source", "compare_player",
                ].contains(&key.as_str()))
            {
                return lower_controller_creature_completed_attack(ctx, pred, exclude_source);
            }
            return Err(LoweringError::native(
                "controller declaration condition with stat comparisons requires an admitted Complete read",
            ));
        }
        let keys = non_empty_declaration_predicate_keys(pred);
        if keys.is_empty() {
            return Err(LoweringError::native(
                "controller declaration condition predicate requires at least one filter",
            ));
        }
        for key in keys {
            match key {
                "types_any" => {
                    for raw in lower_string_list(pred, "types_any", "controller declaration condition")? {
                        let ct = card_type_from_name(&raw).ok_or_else(|| {
                            LoweringError::native(format!(
                                "controller declaration condition unsupported type {raw:?}"
                            ))
                        })?;
                        if !predicate.types_any.contains(&ct) {
                            predicate.types_any.push(ct);
                        }
                    }
                }
                "subtypes_any" => {
                    for raw in lower_string_list(pred, "subtypes_any", "controller declaration condition")?
                    {
                        let lowered = raw.to_lowercase();
                        if !predicate.subtypes_any.contains(&lowered) {
                            predicate.subtypes_any.push(lowered);
                        }
                    }
                }
                "tapped" => {
                    predicate.tapped = Some(exact_bool(
                        &pred["tapped"],
                        "controller declaration condition.tapped",
                    )?);
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "controller declaration condition unsupported predicate key {other:?}"
                    )));
                }
            }
        }
    } else {
        for raw_pred in predicates {
            let pred = raw_pred.as_object().ok_or_else(|| {
                LoweringError::native("controller condition predicate must be an object")
            })?;
            if non_empty_declaration_predicate_keys(pred).as_slice() != ["subtypes_any"] {
                return Err(LoweringError::native(
                    "multi-predicate controller declaration condition supports strictly subtype disjunctions",
                ));
            }
            for raw in lower_string_list(pred, "subtypes_any", "controller declaration condition")? {
                let lowered = raw.to_lowercase();
                if !predicate.subtypes_any.contains(&lowered) {
                    predicate.subtypes_any.push(lowered);
                }
            }
        }
    }
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if !applies_when_condition && quantity.needs_completed_stats() {
        return Err(LoweringError::native(
            "controller declaration condition requiring completed stats is outside StablePublic evaluation",
        ));
    }
    let public_cond = if applies_when_condition {
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: 1,
        }
    } else {
        PublicCondition::QuantityAtMost {
            quantity,
            maximum: 0,
        }
    };
    conditional_self_declaration_ability(ctx.schema_version, public_cond, restriction)
}

fn lower_controller_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_controller_battlefield_declaration_condition(
        ctx,
        val,
        TEMPLATE_CONTROLLER_ATTACK_UNLESS,
        "attack",
        false,
        DeclarationRestriction::CantAttack,
    )
}

fn lower_public_state_attack_condition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    applies_when_condition: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "public-state attack condition requires schema-v6",
        ));
    }
    if !has_expected_envelope(
        val,
        template_id,
        "self",
        "prohibit",
        0,
        "attack",
        applies_when_condition,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported public-state attack condition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported public-state attack condition predicate",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-state attack condition must be an object"))?;
    if cond.get("kind").and_then(Value::as_str) != Some("query_count_at_least")
        || !cond.get("counter_name").is_none_or(Value::is_null)
        || !cond.get("predicate").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(
            "public-state attack condition supports strictly query_count_at_least",
        ));
    }
    let amount = exact_i32(
        cond.get("amount").unwrap_or(&Value::Null),
        "condition.amount",
    )?;
    if amount < 1 {
        return Err(LoweringError::native(
            "public-state attack condition amount must be >= 1",
        ));
    }
    let q_obj = cond
        .get("quantity")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-state condition lacks quantity object"))?;
    if !q_obj.get("counter_name").is_none_or(Value::is_null)
        || q_obj
            .get("exclude_attached_object")
            .and_then(Value::as_bool)
            .unwrap_or(false)
        || !q_obj
            .get("reduction")
            .is_none_or(|v| v.as_str() == Some("object_count"))
        || !q_obj.get("multiplier").is_none_or(|v| v.as_i64() == Some(1))
        || !q_obj.get("offset").is_none_or(|v| v.as_i64() == Some(0))
        || q_obj
            .get("mana_colors")
            .and_then(Value::as_array)
            .is_some_and(|items| !items.is_empty())
    {
        return Err(LoweringError::native(
            "public-state attack condition has an unsupported quantity shape",
        ));
    }
    let scope = exact_str(
        q_obj.get("scope").unwrap_or(&Value::Null),
        "quantity.scope",
    )?;
    let exclude_source = q_obj
        .get("exclude_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let query = q_obj
        .get("query")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-state quantity lacks query object"))?;
    if !query.get("controller").is_none_or(Value::is_null)
        || !query.get("exclude_ref").is_none_or(Value::is_null)
        || !query.get("known_to_actor").is_none_or(Value::is_null)
        || !query.get("owner").is_none_or(Value::is_null)
        || !query.get("tapped").is_none_or(Value::is_null)
        || query
            .get("include_phased_out")
            .and_then(Value::as_bool)
            .unwrap_or(false)
        || query
            .get("excluded_types")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("colors_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("colors_any")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("keywords_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("supertypes_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
    {
        return Err(LoweringError::native(
            "public-state attack condition query contains unsupported filters",
        ));
    }
    let zones = lower_string_list(query, "zones", "public-state query")?;
    let (domain, zone, controller) = match (zones.as_slice(), scope) {
        ([z], "all_zones") if z == "battlefield" => {
            (QueryDomain::Battlefield, Zone::Battlefield, ControllerRelation::Any)
        }
        ([z], "controller_zone") if z == "battlefield" => (
            QueryDomain::Battlefield,
            Zone::Battlefield,
            ControllerRelation::ContextController,
        ),
        ([z], "controller_zone") if z == "graveyard" => (
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            Zone::Graveyard,
            ControllerRelation::Any,
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported public-state query (zones={zones:?}, scope={scope:?})"
            )));
        }
    };
    let mut predicate = ObjectPredicate {
        zones: vec![zone],
        controller,
        exclude_source,
        ..ObjectPredicate::default()
    };
    for raw in lower_string_list(query, "types_all", "public-state query")? {
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("public-state query unsupported type {raw:?}"))
        })?;
        if !predicate.types_all.contains(&ct) {
            predicate.types_all.push(ct);
        }
    }
    for raw in lower_string_list(query, "types_any", "public-state query")? {
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("public-state query unsupported type {raw:?}"))
        })?;
        if !predicate.types_any.contains(&ct) {
            predicate.types_any.push(ct);
        }
    }
    for raw in lower_string_list(query, "subtypes_all", "public-state query")? {
        let lowered = raw.to_lowercase();
        if !predicate.subtypes_all.contains(&lowered) {
            predicate.subtypes_all.push(lowered);
        }
    }
    if let Some(raw) = query.get("token").filter(|v| !v.is_null()) {
        predicate.token = Some(exact_bool(raw, "public-state query.token")?);
    }
    let quantity = QueryQuantity {
        domain,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if !applies_when_condition && quantity.needs_completed_stats() {
        return Err(LoweringError::native(
            "public-state attack-unless requiring completed stats is outside StablePublic evaluation",
        ));
    }
    let public_cond = if applies_when_condition {
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: amount,
        }
    } else {
        PublicCondition::QuantityAtMost {
            quantity,
            maximum: amount - 1,
        }
    };
    conditional_self_declaration_ability(
        ctx.schema_version,
        public_cond,
        DeclarationRestriction::CantAttack,
    )
}

fn lower_cast_noncreature_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_cast_spell_kind_attack_unless(
        ctx,
        val,
        TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS,
        "cast_noncreature_spell",
        noncreature_spells_cast_quantity(),
    )
}

fn lower_cast_creature_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_cast_spell_kind_attack_unless(
        ctx,
        val,
        TEMPLATE_CAST_CREATURE_ATTACK_UNLESS,
        "cast_creature_spell",
        creature_spells_cast_quantity(),
    )
}

fn lower_cast_spell_kind_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    expected_fact: &str,
    quantity: QueryQuantity,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{expected_fact} attack-unless requires schema-v6"
        )));
    }
    if !has_expected_envelope(
        val,
        template_id,
        "self",
        "prohibit",
        0,
        "attack",
        false,
        false,
    ) {
        return Err(LoweringError::native(format!(
            "unsupported {expected_fact} attack-unless envelope"
        )));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(format!(
            "unsupported {expected_fact} attack-unless predicate"
        )));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("cast-spell attack-unless condition must be an object"))?;
    if cond.get("kind").and_then(Value::as_str) != Some("turn_history")
        || cond.get("fact").and_then(Value::as_str) != Some(expected_fact)
        || cond.get("player").and_then(Value::as_str) != Some("source_controller")
    {
        return Err(LoweringError::native(format!(
            "unsupported {expected_fact} attack-unless condition"
        )));
    }
    conditional_self_declaration_ability(
        ctx.schema_version,
        PublicCondition::QuantityAtMost {
            quantity,
            maximum: 0,
        },
        DeclarationRestriction::CantAttack,
    )
}

fn lower_public_state_query_quantity(
    cond: &Map<String, Value>,
    label: &str,
) -> LoweringResult<(QueryQuantity, i32)> {
    if cond.get("kind").and_then(Value::as_str) != Some("query_count_at_least")
        || !cond.get("counter_name").is_none_or(Value::is_null)
        || !cond.get("predicate").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(format!(
            "{label} supports strictly query_count_at_least"
        )));
    }
    let amount = exact_i32(
        cond.get("amount").unwrap_or(&Value::Null),
        "condition.amount",
    )?;
    if amount < 1 {
        return Err(LoweringError::native(format!(
            "{label} amount must be >= 1"
        )));
    }
    let q_obj = cond
        .get("quantity")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{label} lacks quantity object")))?;
    if !q_obj.get("counter_name").is_none_or(Value::is_null)
        || q_obj
            .get("exclude_attached_object")
            .and_then(Value::as_bool)
            .unwrap_or(false)
        || !q_obj
            .get("reduction")
            .is_none_or(|v| v.as_str() == Some("object_count"))
        || !q_obj.get("multiplier").is_none_or(|v| v.as_i64() == Some(1))
        || !q_obj.get("offset").is_none_or(|v| v.as_i64() == Some(0))
        || q_obj
            .get("mana_colors")
            .and_then(Value::as_array)
            .is_some_and(|items| !items.is_empty())
    {
        return Err(LoweringError::native(format!(
            "{label} has an unsupported quantity shape"
        )));
    }
    let scope = exact_str(
        q_obj.get("scope").unwrap_or(&Value::Null),
        "quantity.scope",
    )?;
    let exclude_source = q_obj
        .get("exclude_source")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let query = q_obj
        .get("query")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{label} quantity lacks query object")))?;
    if !query.get("controller").is_none_or(Value::is_null)
        || !query.get("exclude_ref").is_none_or(Value::is_null)
        || !query.get("known_to_actor").is_none_or(Value::is_null)
        || !query.get("owner").is_none_or(Value::is_null)
        || !query.get("tapped").is_none_or(Value::is_null)
        || query
            .get("include_phased_out")
            .and_then(Value::as_bool)
            .unwrap_or(false)
        || query
            .get("excluded_types")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("colors_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("colors_any")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("keywords_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
        || query
            .get("supertypes_all")
            .and_then(Value::as_array)
            .is_some_and(|v| !v.is_empty())
    {
        return Err(LoweringError::native(format!(
            "{label} query contains unsupported filters"
        )));
    }
    let zones = lower_string_list(query, "zones", "public-state query")?;
    let (domain, zone, controller) = match (zones.as_slice(), scope) {
        ([z], "all_zones") if z == "battlefield" => {
            (QueryDomain::Battlefield, Zone::Battlefield, ControllerRelation::Any)
        }
        ([z], "controller_zone") if z == "battlefield" => (
            QueryDomain::Battlefield,
            Zone::Battlefield,
            ControllerRelation::ContextController,
        ),
        ([z], "controller_zone") if z == "graveyard" => (
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            Zone::Graveyard,
            ControllerRelation::Any,
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported public-state query (zones={zones:?}, scope={scope:?})"
            )));
        }
    };
    let mut predicate = ObjectPredicate {
        zones: vec![zone],
        controller,
        exclude_source,
        ..ObjectPredicate::default()
    };
    for raw in lower_string_list(query, "types_all", "public-state query")? {
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("public-state query unsupported type {raw:?}"))
        })?;
        if !predicate.types_all.contains(&ct) {
            predicate.types_all.push(ct);
        }
    }
    for raw in lower_string_list(query, "types_any", "public-state query")? {
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("public-state query unsupported type {raw:?}"))
        })?;
        if !predicate.types_any.contains(&ct) {
            predicate.types_any.push(ct);
        }
    }
    for raw in lower_string_list(query, "subtypes_all", "public-state query")? {
        let lowered = raw.to_lowercase();
        if !predicate.subtypes_all.contains(&lowered) {
            predicate.subtypes_all.push(lowered);
        }
    }
    if let Some(raw) = query.get("token").filter(|v| !v.is_null()) {
        predicate.token = Some(exact_bool(raw, "public-state query.token")?);
    }
    let quantity = QueryQuantity {
        domain,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok((quantity, amount))
}

fn lower_public_state_attack_block_condition(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    applies_when_condition: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "public-state attack-block condition requires schema-v6",
        ));
    }
    let declarations = val
        .get("declarations")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("attack-block condition lacks declarations"))?;
    if val.get("template_id").and_then(Value::as_str) != Some(template_id)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || declarations.len() != 2
        || declarations[0].as_str() != Some("attack")
        || declarations[1].as_str() != Some("block")
        || val.get("applies_when_condition").and_then(Value::as_bool)
            != Some(applies_when_condition)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(LoweringError::native(
            "unsupported public-state attack-block condition envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported public-state attack-block condition predicate",
        ));
    }
    let cond = val.get("condition").and_then(Value::as_object).ok_or_else(|| {
        LoweringError::native("public-state attack-block condition must be an object")
    })?;
    let kind = exact_str(
        cond.get("kind").unwrap_or(&Value::Null),
        "condition.kind",
    )?;
    let public_cond = match (applies_when_condition, kind) {
        (true, "query_count_at_least") => {
            let (quantity, amount) =
                lower_public_state_query_quantity(cond, "public-state attack-block condition")?;
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum: amount,
            }
        }
        (false, "query_count_at_least")
            if cond.get("quantity").and_then(|q| q.get("scope")).and_then(Value::as_str)
                == Some("opponent_zones") =>
        {
            let mut per_seat = Value::Object(cond.clone());
            per_seat["quantity"]["scope"] = Value::String("controller_zone".into());
            let per_seat = per_seat.as_object().expect("cloned condition object");
            let (quantity, amount) = lower_public_state_query_quantity(
                per_seat, "per-opponent graveyard threshold"
            )?;
            if !matches!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller })
                || quantity.predicate != (ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    token: Some(false),
                    ..ObjectPredicate::default()
                })
                || !np_lowering_input::context::exact_keys(
                    cond, &["kind", "schema_version", "amount", "counter_name", "predicate", "quantity"],
                )
                || cond.get("schema_version").and_then(Value::as_u64) != Some(2)
                || !cond.get("counter_name").is_some_and(Value::is_null)
                || !cond.get("predicate").is_some_and(Value::is_null)
                || per_seat["quantity"]["schema_version"].as_u64() != Some(2)
                || per_seat["quantity"].as_object().is_none_or(|quantity| quantity.keys().any(|key| ![
                    "schema_version", "scope", "counter_name", "exclude_attached_object", "exclude_source",
                    "mana_colors", "multiplier", "offset", "query", "reduction",
                ].contains(&key.as_str())))
                || per_seat["quantity"]["query"].as_object().is_none_or(|query| query.keys().any(|key| ![
                    "colors_all", "colors_any", "controller", "exclude_ref", "excluded_types",
                    "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all",
                    "supertypes_all", "tapped", "token", "types_all", "types_any", "zones",
                ].contains(&key.as_str())))
            {
                return Err(LoweringError::native("unsupported per-opponent graveyard threshold"));
            }
            PublicCondition::Not {
                condition: Box::new(PublicCondition::OpponentGraveyardCountAtLeast {
                    minimum: u16::try_from(amount).map_err(|_| LoweringError::native("graveyard threshold exceeds u16"))?,
                }),
            }
        }
        (false, "query_count_at_least") => {
            let (quantity, amount) =
                lower_public_state_query_quantity(cond, "public-state attack-block condition")?;
            if quantity.needs_completed_stats() {
                return Err(LoweringError::native(
                    "public-state attack-block-unless requiring completed stats is outside StablePublic evaluation",
                ));
            }
            PublicCondition::QuantityAtMost {
                quantity,
                maximum: amount - 1,
            }
        }
        (false, "source_matches_query")
            if np_lowering_input::context::exact_keys(
                cond, &["kind", "schema_version", "amount", "counter_name", "quantity", "predicate"],
            )
                && cond.get("schema_version").and_then(Value::as_u64) == Some(2)
                && ["amount", "counter_name", "quantity"].iter()
                    .all(|key| cond.get(*key).is_some_and(Value::is_null)) =>
        {
            let raw = cond.get("predicate").ok_or_else(|| LoweringError::native("missing source predicate"))?;
            let predicate = lower_object_predicate_ext(
                raw, Some(&[Zone::Battlefield]), None, None, ctx.schema_version, true, true, true,
            )?;
            if let Some(PowerBound::AtLeast(minimum)) = predicate.power
                && predicate == (ObjectPredicate {
                    power: Some(PowerBound::AtLeast(minimum)),
                    ..battlefield_creature_predicate()
                })
            {
                return self_declaration_ability(
                    ctx.schema_version,
                    DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { minimum },
                );
            }
            PublicCondition::Not {
                condition: Box::new(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source,
                    predicate,
                }),
            }
        }
        (false, "controller_has_citys_blessing")
            if val["condition"] == serde_json::json!({
                "kind": "controller_has_citys_blessing", "schema_version": 1,
                "amount": null, "counter_name": null
            }) =>
        {
            PublicCondition::Not { condition: Box::new(PublicCondition::ControllerHasCitysBlessing) }
        }
        (false, "any_player_hand_count_at_most")
            if cond.len() == 4
                && cond.get("schema_version").and_then(Value::as_u64) == Some(1)
                && cond.get("counter_name").is_some_and(Value::is_null) =>
        {
            let maximum = cond.get("amount").and_then(Value::as_u64)
                .and_then(|amount| u16::try_from(amount).ok())
                .ok_or_else(|| LoweringError::native("invalid public hand threshold"))?;
            PublicCondition::Not {
                condition: Box::new(PublicCondition::AnyHandCountAtMost { maximum }),
            }
        }
        (false, "public_fact_at_least")
            if cond.len() == 8
                && cond.get("schema_version").and_then(Value::as_u64) == Some(4)
                && cond.get("fact").and_then(Value::as_str) == Some("controller_graveyard_distinct_card_types")
                && ["counter_name", "fact_parameter", "predicate", "quantity"].iter()
                    .all(|key| cond.get(*key).is_some_and(Value::is_null)) =>
        {
            let minimum = exact_i32(&val["condition"]["amount"], "condition.amount")?;
            if minimum <= 0 {
                return Err(LoweringError::native("graveyard card type threshold must be positive"));
            }
            PublicCondition::QuantityAtMost {
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        token: Some(false),
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctTypes,
                },
                maximum: minimum - 1,
            }
        }
        (false, "controller_hand_count_at_most") => {
            if !cond.get("counter_name").is_none_or(Value::is_null) {
                return Err(LoweringError::native(
                    "controller_hand_count_at_most does not support counter_name",
                ));
            }
            let amount = exact_i32(
                cond.get("amount").unwrap_or(&Value::Null),
                "condition.amount",
            )?;
            let minimum = amount
                .checked_add(1)
                .filter(|_| amount >= 0)
                .ok_or_else(|| {
                    LoweringError::native(
                        "controller_hand_count_at_most amount must be non-negative",
                    )
                })?;
            let quantity = QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum,
            }
        }
        (false, "source_counter_at_least") => {
            let counter_name = exact_str(
                cond.get("counter_name").unwrap_or(&Value::Null),
                "condition.counter_name",
            )?;
            let counter = match counter_name {
                "+1/+1" => CounterKind::PlusOnePlusOne,
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported source_counter_at_least counter {other:?}"
                    )));
                }
            };
            let amount = exact_i32(
                cond.get("amount").unwrap_or(&Value::Null),
                "condition.amount",
            )?;
            if amount < 1 {
                return Err(LoweringError::native(
                    "source_counter_at_least amount must be >= 1",
                ));
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::SourceCounter { counter },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            PublicCondition::QuantityAtMost {
                quantity,
                maximum: amount - 1,
            }
        }
        (_, other) => {
            return Err(LoweringError::native(format!(
                "unsupported public-state attack-block condition kind {other:?}"
            )));
        }
    };
    conditional_self_declaration_abilities(
        ctx.schema_version,
        public_cond,
        vec![
            DeclarationRestriction::CantAttack,
            DeclarationRestriction::CantBlock,
        ],
    )
}

fn lower_public_state_evasion_if(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "public-state conditional evasion requires schema-v6",
        ));
    }
    if !has_expected_envelope(
        val,
        TEMPLATE_PUBLIC_STATE_EVASION_IF,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported public-state conditional evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported public-state conditional evasion predicate",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("conditional evasion condition must be an object"))?;
    let kind = exact_str(
        cond.get("kind").unwrap_or(&Value::Null),
        "condition.kind",
    )?;
    let (quantity, amount) = match kind {
        "query_count_at_least" => {
            lower_public_state_query_quantity(cond, "public-state evasion condition")?
        }
        "controller_spell_cast_count_at_least" => {
            if !cond.get("counter_name").is_none_or(Value::is_null) {
                return Err(LoweringError::native(
                    "controller_spell_cast_count_at_least does not support counter_name",
                ));
            }
            let amount = exact_i32(
                cond.get("amount").unwrap_or(&Value::Null),
                "condition.amount",
            )?;
            if amount < 1 {
                return Err(LoweringError::native(
                    "conditional evasion spell cast count threshold must be >= 1",
                ));
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            (quantity, amount)
        }
        "public_fact_at_least" => {
            if !cond.get("counter_name").is_none_or(Value::is_null)
                || !cond.get("fact_parameter").is_none_or(Value::is_null)
                || !cond.get("predicate").is_none_or(Value::is_null)
                || !cond.get("quantity").is_none_or(Value::is_null)
            {
                return Err(LoweringError::native(
                    "public_fact_at_least evasion condition has unsupported fields",
                ));
            }
            let fact = exact_str(cond.get("fact").unwrap_or(&Value::Null), "condition.fact")?;
            let amount = exact_i32(
                cond.get("amount").unwrap_or(&Value::Null),
                "condition.amount",
            )?;
            if amount < 1 {
                return Err(LoweringError::native(
                    "conditional evasion public fact threshold must be >= 1",
                ));
            }
            let metric = match fact {
                "controller_committed_crime_this_turn" => TurnMetric::CommittedCrime {
                    scope: ZoneScope::Controller,
                },
                "controller_artifacts_entered_this_turn" => TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Artifact),
                    exclude_lands: false,
                },
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported public-state evasion fact {other:?}"
                    )));
                }
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            (quantity, amount)
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported public-state conditional evasion condition kind {other:?}"
            )));
        }
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    conditional_self_declaration_ability(
        ctx.schema_version,
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: amount,
        },
        DeclarationRestriction::CantBeBlocked,
    )
}

fn lower_defending_player_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template: &str,
) -> LoweringResult<AbilityKind> {
    let applies = template != TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION;
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if val.len() != 12
        || !has_expected_envelope(val, template, "source_option", "prohibit", 0, "block", applies, false)
        || ![subject, opposing, matching].into_iter().all(|p| is_default_declaration_predicate(p, false, false))
    {
        return Err(LoweringError::native("invalid defending-player evasion envelope"));
    }
    let raw = &val["condition"];
    let defender_state = |name| serde_json::json!({
        "kind": "player_state", "player": "defending_player", "state": name
    });
    let condition = match template {
        TEMPLATE_DEFENDER_RAD_EVASION if raw == &defender_state("rad_counter") => {
            let counter = np_game_types::counter::PlayerCounterName::new("rad")
                .map_err(|_| LoweringError::native("invalid rad counter vocabulary"))?;
            DefendingPlayerEvasion::HasCounter { counter }
        }
        TEMPLATE_DEFENDER_MOST_CREATURES if raw == &defender_state("most_creatures") => {
            DefendingPlayerEvasion::ControlsMostCreatures
        }
        TEMPLATE_DEFENDER_MONARCH_EVASION if raw == &defender_state("monarch") => {
            DefendingPlayerEvasion::IsMonarch
        }
        TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION
            if raw.as_object().is_some_and(|value| value.len() == 3)
                && raw["kind"].as_str() == Some("shared_creature_subtype_count")
                && raw["player"].as_str() == Some("defending_player") =>
        {
            DefendingPlayerEvasion::ControlsFewerSharingCreatureType {
                minimum: exact_u32(&raw["minimum"], "defending creature type group minimum")?,
            }
        }
        _ => return Err(LoweringError::native("unsupported defending-player evasion operand")),
    };
    self_declaration_ability(
        ctx.schema_version, DeclarationRestriction::CantBeBlockedForDefendingPlayer { condition },
    )
}

fn lower_defender_evasion(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template: &str,
) -> LoweringResult<AbilityKind> {
    let filtered = template == TEMPLATE_DEFENDER_FILTERED_EVASION;
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if ctx.schema_version != 6 || val.len() != 12
        || !has_expected_envelope(val, template, "source_option",
            "prohibit", 0, "block", true, false)
        || !is_default_declaration_predicate(subject, filtered, false)
        || ![opposing, matching].into_iter().all(|p| is_default_declaration_predicate(p, false, false))
    {
        return Err(LoweringError::native("invalid defending-player evasion envelope"));
    }
    let condition = val.get("condition").and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("missing defending-player battlefield condition"))?;
    if condition.len() != 7
        || condition.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || condition.get("player").and_then(Value::as_str) != Some("defending_player")
        || !condition.get("compare_player").is_some_and(Value::is_null)
        || !condition.get("maximum").is_some_and(Value::is_null)
        || condition.get("minimum").and_then(Value::as_u64) != Some(1)
        || condition.get("exclude_source").and_then(Value::as_bool) != Some(false)
    {
        return Err(LoweringError::native("unsupported defending-player battlefield count"));
    }
    let filter = condition.get("predicates_any").and_then(Value::as_array)
        .filter(|list| list.len() == 1).and_then(|list| list[0].as_object())
        .ok_or_else(|| LoweringError::native("expected one defending-player predicate"))?;
    let mut rest = filter.clone();
    let types = rest.insert("types_any".into(), Value::Array(Vec::new()));
    let tapped = rest.insert("tapped".into(), Value::Null);
    let mut blocker_filter = None;
    let snow = if filtered {
        if rest.insert("supertypes_any".into(), Value::Array(Vec::new())) != Some(serde_json::json!(["Snow"])) {
            return Err(LoweringError::native("unsupported defending-player supertype filter"));
        }
        let mut predicate = battlefield_creature_predicate();
        if subject.get("stat").and_then(Value::as_object).map(Map::len) != Some(4) {
            return Err(LoweringError::native("invalid defending-player blocker stat filter"));
        }
        apply_fixed_stat_bound(&mut predicate, subject, "defending-player blocker filter")?;
        blocker_filter = Some(predicate);
        vec!["snow".into()]
    } else {
        Vec::new()
    };
    let kind = types.as_ref().and_then(Value::as_array)
        .filter(|list| list.len() == 1).and_then(|list| list[0].as_str());
    let (card_type, tapped) = match (kind, tapped) {
        (Some("Land"), Some(Value::Null)) if filtered => (CardType::Land, None),
        _ if filtered => return Err(LoweringError::native("unsupported filtered evasion defender permanent")),
        (Some("Land"), Some(Value::Bool(false))) => (CardType::Land, Some(false)),
        (Some("Artifact"), Some(Value::Null)) => (CardType::Artifact, None),
        (Some("Enchantment"), Some(Value::Null)) => (CardType::Enchantment, None),
        _ => return Err(LoweringError::native("unsupported defending-player permanent filter")),
    };
    if !is_default_declaration_predicate(&rest, false, false) {
        return Err(LoweringError::native("unrepresented defending-player predicate rider"));
    }
    self_declaration_ability(ctx.schema_version, DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
        predicates_any: vec![ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![card_type],
            supertypes_all: snow,
            tapped,
            ..ObjectPredicate::default()
        }],
        minimum: 1,
        blocker_filter,
    })
}

fn lower_public_state_evasion_as_long_as(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "public-state conditional evasion requires schema-v6",
        ));
    }
    if !has_expected_envelope(
        val,
        TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS,
        "source_option",
        "prohibit",
        0,
        "block",
        true,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported public-state conditional evasion envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported public-state conditional evasion predicate",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("conditional evasion condition must be an object"))?;
    if val.len() == 12 {
        let captured = &val["condition"];
        let scope = ZoneScope::Controller;
        let threshold = match cond.get("kind").and_then(Value::as_str) {
            Some("controller_draw_count_at_least") if captured == &serde_json::json!({
                "kind": "controller_draw_count_at_least", "amount": 2,
                "schema_version": 1, "counter_name": null
            }) => Some((TurnMetric::CardsDrawn { scope }, 2)),
            Some("controller_instant_sorcery_cast_count_at_least") if captured == &serde_json::json!({
                "kind": "controller_instant_sorcery_cast_count_at_least", "amount": 1,
                "schema_version": 1, "counter_name": null
            }) => Some((TurnMetric::InstantOrSorcerySpellsCast { scope }, 1)),
            _ => None,
        };
        if let Some((metric, minimum)) = threshold {
            return conditional_self_declaration_ability(ctx.schema_version, PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum,
            }, DeclarationRestriction::CantBeBlocked);
        }
        if captured == &serde_json::json!({
            "kind": "query_count_at_least", "schema_version": 2, "amount": 7,
            "counter_name": null, "predicate": null,
            "quantity": {
                "schema_version": 2, "scope": "controller_zone", "reduction": "object_count",
                "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
                "mana_colors": [], "multiplier": 1, "offset": 0,
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                    "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": false, "types_all": [], "types_any": [], "zones": ["graveyard"]
                }
            }
        }) {
            let (quantity, minimum) = lower_public_state_query_quantity(cond, "graveyard evasion")?;
            return conditional_self_declaration_ability(ctx.schema_version, PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, quantity, minimum,
            }, DeclarationRestriction::CantBeBlocked);
        }
        if captured == &serde_json::json!({
            "kind": "source_matches_query", "schema_version": 2, "counter_name": null,
            "quantity": null, "amount": null,
            "predicate": {
                "colorless": null, "colors_all": [], "colors_any": [], "controller": null,
                "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [],
                "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null,
                "state_predicate": {
                    "attacking": null, "blocking": null, "counter_name": null, "enchanted": true,
                    "entered_this_turn": false, "equipped": null, "minimum_counter_count": null,
                    "modified": null, "monstrous": null, "tapped": null
                },
                "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null,
                "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]
            }
        }) {
            return conditional_self_declaration_ability(ctx.schema_version, PublicCondition::ObjectMatches {
                subject: ConditionSubject::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    state_predicate: Some(ObjectStatePredicate {
                        enchanted: Some(true), ..ObjectStatePredicate::default()
                    }),
                    ..ObjectPredicate::default()
                },
            }, DeclarationRestriction::CantBeBlocked);
        }
    }
    if cond.get("kind").and_then(Value::as_str)
        != Some("controller_noncreature_spell_cast_count_at_least")
        || !cond.get("counter_name").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(
            "unsupported public-state conditional evasion condition kind",
        ));
    }
    let amount = exact_i32(
        cond.get("amount").unwrap_or(&Value::Null),
        "condition.amount",
    )?;
    if amount < 1 {
        return Err(LoweringError::native(
            "conditional evasion cast count threshold must be >= 1",
        ));
    }
    conditional_self_declaration_ability(
        ctx.schema_version,
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: noncreature_spells_cast_quantity(),
            minimum: amount,
        },
        DeclarationRestriction::CantBeBlocked,
    )
}

/// Parse an `ability.static.declaration-cost.v1` fragment into its closed
/// `(AttackTaxScope, fixed_generic_mana, enchantment_scaled)` descriptor.
pub fn lower_attack_tax_spec(raw: &Value) -> LoweringResult<(AttackTaxScope, Option<u32>, bool)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration-cost fragment must be an object"))?;
    if let Some(raw_decls) = map.get("declarations") {
        let decls = raw_decls.as_array().ok_or_else(|| {
            LoweringError::native("declaration_cost.declarations must be an array")
        })?;
        if decls.len() != 1 || decls[0].as_str() != Some("attack") {
            return Err(LoweringError::native(format!(
                "unsupported attack tax declarations {decls:?}"
            )));
        }
    }
    let template_id = map.get("template_id").and_then(Value::as_str);
    let scope_raw = exact_str(
        map.get("scope").unwrap_or(&Value::Null),
        "declaration_cost.scope",
    )?;
    let includes_planeswalkers = map
        .get("includes_planeswalkers")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let scope = if template_id == Some("source-controller-fixed-mana-attack-tax-planeswalker-v1") {
        if scope_raw != "source_planeswalkers"
            || map.get("includes_planeswalkers").and_then(Value::as_bool) == Some(false)
        {
            return Err(LoweringError::native(format!(
                "planeswalker-only attack tax template requires scope \"source_planeswalkers\" and planeswalker inclusion, got scope={scope_raw:?}"
            )));
        }
        AttackTaxScope::PlaneswalkerOnly
    } else {
        match scope_raw {
            "source_controller" if !includes_planeswalkers => AttackTaxScope::PlayerOnly,
            "source_controller" | "source_planeswalkers" => AttackTaxScope::PlayerOrPlaneswalker,
            "global" | "all" => AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported attack tax scope {other:?}"
                )));
            }
        }
    };
    match map.get("source_condition") {
        None | Some(Value::Null) => {}
        Some(other) => {
            return Err(LoweringError::native(format!(
                "unsupported attack tax source_condition {other:?}"
            )));
        }
    }
    let dynamic_kind = map.get("mana_calculation").and_then(Value::as_str);
    let enchantment_scaled = dynamic_kind == Some("source_controller_enchantment_count");
    let mana_field = map
        .get("generic_mana")
        .filter(|v| !v.is_null())
        .or_else(|| map.get("mana_cost").filter(|v| !v.is_null()))
        .or_else(|| map.get("mana").filter(|v| !v.is_null()));
    let fixed_generic = match mana_field {
        None => None,
        Some(Value::Number(n)) => {
            let v = n.as_u64().ok_or_else(|| {
                LoweringError::native("attack tax generic mana must be a non-negative integer")
            })?;
            Some(
                u32::try_from(v).map_err(|_| {
                    LoweringError::native("attack tax generic mana exceeds u32 range")
                })?,
            )
        }
        Some(Value::Object(mana_map)) => {
            if mana_map.is_empty() && enchantment_scaled {
                None
            } else if mana_map.len() != 1 {
                return Err(LoweringError::native(
                    "attack tax mana map must contain strictly the single key \"GENERIC\"",
                ));
            } else {
                let generic_val = mana_map.get("GENERIC").ok_or_else(|| {
                    LoweringError::native(
                        "attack tax mana map supports strictly pure \"GENERIC\" mana",
                    )
                })?;
                let v = generic_val.as_u64().filter(|&n| n > 0).ok_or_else(|| {
                    LoweringError::native("attack tax mana.GENERIC must be a positive integer")
                })?;
                Some(u32::try_from(v).map_err(|_| {
                    LoweringError::native("attack tax generic mana exceeds u32 range")
                })?)
            }
        }
        Some(Value::String(s)) => {
            let trimmed = s.trim();
            if let Some(inner) = trimmed.strip_prefix('{').and_then(|r| r.strip_suffix('}')) {
                if inner == "X" {
                    None
                } else {
                    Some(inner.parse::<u32>().map_err(|_| {
                        LoweringError::native(format!("unsupported attack tax mana symbol {s:?}"))
                    })?)
                }
            } else {
                return Err(LoweringError::native(format!(
                    "unsupported attack tax mana string {s:?}"
                )));
            }
        }
        Some(_) => {
            return Err(LoweringError::native(
                "unsupported attack tax generic mana operand",
            ));
        }
    };
    if let Some(value) = fixed_generic {
        let expected = format!("{{{value}}}");
        for key in ["printed_cost", "printed"] {
            if let Some(raw_printed) = map.get(key).filter(|v| !v.is_null()) {
                let printed = exact_str(raw_printed, key)?;
                if printed.trim() != expected {
                    return Err(LoweringError::native(format!(
                        "attack tax {key} {printed:?} does not match generic mana {expected}"
                    )));
                }
            }
        }
    }
    Ok((scope, fixed_generic, enchantment_scaled))
}

fn lower_declaration_restriction_fragment(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: Option<&str>,
) -> LoweringResult<AbilityKind> {
    match template_id {
        Some(template @ (ATTACK_ONLY_ALONE | ATTACKED_PLAYER_THIS_TURN | OTHER_DECLARATIONS_MINIMUM
            | GLOBAL_ONE_ATTACK | GLOBAL_TWO_ATTACK | GLOBAL_ONE_BLOCK | GLOBAL_TWO_BLOCK
            | ATTACHED_CONTROLLER_ATTACK | ATTACHED_CONTROLLER_BLOCK)) =>
            lower_participation_rule(ctx, val, template),
        Some(TEMPLATE_POWER_EVASION) => lower_blocker_stat_evasion(ctx, val),
        Some(TEMPLATE_SOURCE_STAT_EVASION) => {
            lower_source_stat_evasion(ctx, val, TEMPLATE_SOURCE_STAT_EVASION)
        }
        Some(TEMPLATE_SOURCE_POWER_EVASION) => {
            lower_source_stat_evasion(ctx, val, TEMPLATE_SOURCE_POWER_EVASION)
        }
        Some(TEMPLATE_MINIMUM_BLOCKERS) => lower_minimum_blockers(ctx, val),
        Some(TEMPLATE_ATTACK_PROHIBITION) => lower_attack_prohibition(ctx, val),
        Some(TEMPLATE_ATTACK_BLOCK_PROHIBITION) => lower_attack_block_prohibition(ctx, val),
        Some("attached-attack-block-transform-prohibition-v1") =>
            declaration_restrictions_global::lower_attached_transform_prohibition(ctx, val),
        Some(TEMPLATE_ATTACK_NOT_ALONE) => lower_attack_not_alone(ctx, val),
        Some(TEMPLATE_ATTACK_BLOCK_NOT_ALONE) => lower_attack_block_not_alone(ctx.schema_version, val),
        Some(TEMPLATE_BLOCK_NOT_ALONE) => lower_block_not_alone(ctx, val),
        Some(TEMPLATE_BLOCK_PROHIBITION) => lower_block_prohibition(ctx, val),
        Some(TEMPLATE_FIXED_POWER_BLOCK_PROHIBITION) => {
            lower_fixed_power_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_COLOR_BLOCK_PROHIBITION) => lower_color_block_prohibition(ctx, val),
        Some(template @ (TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION | TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION)) => {
            lower_stat_block_prohibition(ctx, val, template)
        }
        Some(TEMPLATE_BLOCK_FILTER_PROHIBITION) => lower_block_filter_prohibition(ctx, val),
        Some(template @ (TEMPLATE_ATTACKING_ALONE_EVASION | TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION)) => {
            lower_attacking_alone_evasion(ctx, val, template)
        }
        Some(TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION) => {
            lower_opponent_even_mana_value_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_UNBLOCKABLE) => lower_unblockable(ctx, val),
        Some(TEMPLATE_BLOCK_ONLY_KEYWORD) => lower_block_only_keyword(ctx, val),
        Some(TEMPLATE_BLOCK_CAP) => {
            lower_block_cap(ctx.schema_version, val, TEMPLATE_BLOCK_CAP, "maximum_total_selections")
        }
        Some(TEMPLATE_MAX_BLOCKERS) => {
            lower_block_cap(ctx.schema_version, val, TEMPLATE_MAX_BLOCKERS, "maximum_option_uses")
        }
        Some(TEMPLATE_ALLOWED_BLOCKER_FILTER) => lower_allowed_blocker_filter(ctx, val),
        Some(TEMPLATE_BLOCKER_FILTER_EVASION) => lower_blocker_filter_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_COLOR_EVASION) => lower_blocker_color_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_SUBTYPE_EVASION) => lower_blocker_subtype_evasion(ctx, val),
        Some(TEMPLATE_CONTROLLER_PARTICIPATION) => lower_controller_participation(ctx, val),
        Some("opponent-keywordless-power-block-prohibition-v1") =>
            declaration_restrictions_global::lower_opponent_keywordless_block_prohibition(ctx, val),
        Some("source-power-controller-block-prohibition-v1") =>
            declaration_restrictions_global::lower_source_power_block_prohibition(ctx, val),
        Some(TEMPLATE_CONTROLLER_ATTACK_UNLESS) => lower_controller_attack_unless(ctx, val),
        Some(TEMPLATE_CONTROLLER_BLOCK_UNLESS) => {
            lower_controller_battlefield_declaration_condition(
                ctx,
                val,
                TEMPLATE_CONTROLLER_BLOCK_UNLESS,
                "block",
                false,
                DeclarationRestriction::CantBlock,
            )
        }
        Some(TEMPLATE_CONTROLLER_BLOCK_IF) => {
            lower_controller_battlefield_declaration_condition(
                ctx,
                val,
                TEMPLATE_CONTROLLER_BLOCK_IF,
                "block",
                true,
                DeclarationRestriction::CantBlock,
            )
        }
        Some(TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK) => {
            lower_global_keywordless_attack_prohibition(ctx, val)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS) => {
            lower_public_state_attack_condition(ctx, val, TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS, false)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_IF) => {
            lower_public_state_attack_condition(ctx, val, TEMPLATE_PUBLIC_STATE_ATTACK_IF, true)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS) => {
            lower_public_state_attack_block_condition(
                ctx,
                val,
                TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
                false,
            )
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF) => {
            lower_public_state_attack_block_condition(
                ctx,
                val,
                TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF,
                true,
            )
        }
        Some(TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS) => {
            lower_cast_noncreature_attack_unless(ctx, val)
        }
        Some(TEMPLATE_CAST_CREATURE_ATTACK_UNLESS) => lower_cast_creature_attack_unless(ctx, val),
        Some(template @ (TEMPLATE_DEFENDER_EVASION | TEMPLATE_DEFENDER_FILTERED_EVASION)) => {
            lower_defender_evasion(ctx, val, template)
        }
        Some(template @ (TEMPLATE_DEFENDER_RAD_EVASION | TEMPLATE_DEFENDER_MOST_CREATURES |
            TEMPLATE_DEFENDER_MONARCH_EVASION | TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION)) => {
            lower_defending_player_evasion(ctx, val, template)
        }
        Some(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS) => {
            lower_public_state_evasion_as_long_as(ctx, val)
        }
        Some(TEMPLATE_PUBLIC_STATE_EVASION_IF) => lower_public_state_evasion_if(ctx, val),
        Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS) => {
            lower_defending_battlefield_attack_unless(ctx, val)
        }
        Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF) => {
            lower_defending_battlefield_attack_condition(
                ctx,
                val,
                TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF,
                true,
            )
        }
        Some(TEMPLATE_OPPONENT_GOADED_BLOCK_PROHIBITION) => {
            lower_opponent_goaded_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_GLOBAL_SOURCE_CONTROLLER_BLOCK) => {
            lower_global_source_controller_block(ctx, val)
        }
        Some(TEMPLATE_CONTROLLER_STAT_VS_BLOCKER_STAT) => {
            lower_controller_stat_vs_blocker_stat(ctx, val)
        }
        Some(TEMPLATE_CONTROLLER_STAT_UNBLOCKABLE) => lower_controller_stat_unblockable(ctx, val),
        Some(TEMPLATE_NO_OTHER_CREATURE_EVASION) => lower_no_other_creature_evasion(ctx, val),
        Some(TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS) => {
            lower_controlled_creature_died_attack_block_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK) => {
            declaration_restrictions_global::lower_global_source_controller_attack(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK) => {
            declaration_restrictions_global::lower_global_monarch_source_controller_attack(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM) => {
            declaration_restrictions_global::lower_source_controller_attack_maximum(ctx, val)
        }
        Some(
            declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK,
        ) => declaration_restrictions_global::lower_global_source_controller_hand_size_attack(
            ctx, val,
        ),
        Some(
            declaration_restrictions_global::TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK,
        ) => {
            declaration_restrictions_global::lower_source_opponents_cast_spell_this_turn_attack(
                ctx, val,
            )
        }
        Some(declaration_restrictions_global::TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_opponent_damaged_this_turn_attack_unless(
                ctx, val,
            )
        }
        Some(declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_defending_player_poisoned_attack_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_defending_player_monarch_attack_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_MATCHING_COMPANION_MINIMUM) => {
            declaration_restrictions_global::lower_matching_companion_minimum(ctx, val)
        }
        Some(other) => {
            if val.get("mode").and_then(Value::as_str) == Some("maximum_total_selections") {
                return lower_block_cap(ctx.schema_version, val, other, "maximum_total_selections");
            }
            Err(LoweringError::native(format!(
                "unsupported combat declaration restriction template {other:?}"
            )))
        }
        None => Err(LoweringError::native(
            "combat declaration restriction lacks template_id",
        )),
    }
}

fn lower_declaration_requirement_fragment(
    ctx: &LoweringContext<'_>,
    fragment: &Value,
) -> LoweringResult<AbilityKind> {
    let frag = require_keys(
        fragment,
        &["kind", "value"],
        "declaration requirement fragment",
    )?;
    if frag.len() != 2 || exact_str(&frag["kind"], "fragment.kind")? != "declaration_requirement" {
        return Err(LoweringError::native(
            "invalid declaration requirement fragment",
        ));
    }
    let val = require_keys(
        &frag["value"],
        &["declaration", "kind", "template_id"],
        "declaration requirement value",
    )?;
    if val.len() != 3 {
        return Err(LoweringError::native(
            "unsupported declaration requirement value shape",
        ));
    }
    let template_id = exact_str(&val["template_id"], "template_id")?;
    let declaration = exact_str(&val["declaration"], "declaration")?;
    let kind = exact_str(&val["kind"], "kind")?;
    let restriction = match (template_id, declaration, kind) {
        (TEMPLATE_ATTACK_EACH_COMBAT, "attack", "attack_each_combat") => {
            DeclarationRestriction::AttackEachCombatIfAble
        }
        (TEMPLATE_MUST_BE_BLOCKED, "block", "must_be_blocked") => {
            DeclarationRestriction::MustBeBlockedIfAble
        }
        (TEMPLATE_ALL_ABLE_BLOCKERS, "block", "all_able_blockers") => {
            DeclarationRestriction::MustBeBlockedByAllIfAble
        }
        (TEMPLATE_BLOCK_EACH_COMBAT, "block", "block_each_combat") => {
            DeclarationRestriction::BlockEachCombatIfAble
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement ({template_id:?}, {declaration:?}, {kind:?})"
            )));
        }
    };
    self_declaration_ability(ctx.schema_version, restriction)
}

fn lower_compound_declaration_fragments(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let mut rules = Vec::new();
    let mut battlefield_modifiers = Vec::new();
    let mut has_battlefield = false;
    for raw_handler in &ability.handlers {
        let handler = require_keys(
            raw_handler,
            &["handler_id", "schema_version", "event", "fragment"],
            "compound declaration restriction handler",
        )?;
        let handler_id = exact_str(&handler["handler_id"], "handler_id")?;
        if handler.len() != 4
            || !is_version_one(&handler["schema_version"])
            || exact_str(&handler["event"], "event")? != EVENT
        {
            return Err(LoweringError::native(
                "malformed compound declaration handler",
            ));
        }
        let lowered = match handler_id {
            HANDLER => {
                let val = extract_fragment_value(&handler["fragment"])?;
                let template_id = val.get("template_id").and_then(Value::as_str);
                lower_declaration_restriction_fragment(ctx, val, template_id)?
            }
            HANDLER_REQUIREMENT => {
                lower_declaration_requirement_fragment(ctx, &handler["fragment"])?
            }
            _ => {
                return Err(LoweringError::native(
                    "malformed compound ability.static.declaration-restriction.v1 handler",
                ));
            }
        };
        match lowered {
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.condition.is_none()
                    && modifier.quantity.is_none()
                    && !modifier.exclude_recipient_from_quantity
                    && modifier.recipient_quantity.is_none()
                    && modifier.protection.is_empty()
                    && modifier.form.is_none()
                    && modifier.form_changes.is_empty()
                    && modifier.hexproof_from.is_empty()
                    && modifier.hexproof_from_qualities.is_empty()
                    && modifier.granted_abilities.is_empty()
                    && !modifier.all_creature_types
                    && modifier.leveler_bands.is_none()
                    && !modifier.declaration_rules.is_empty() =>
            {
                match &modifier.base.recipients {
                    RecipientBinding::SourceObject { .. } => {
                        rules.extend(modifier.declaration_rules.clone());
                        battlefield_modifiers.push(modifier);
                    }
                    RecipientBinding::Battlefield { .. } => {
                        has_battlefield = true;
                        battlefield_modifiers.push(modifier);
                    }
                    _ => {
                        return Err(LoweringError::native(
                            "compound declaration restriction fragment has unsupported recipient binding",
                        ));
                    }
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "compound declaration restriction fragment must lower to DeclarationRestriction rules",
                ));
            }
        }
    }
    if has_battlefield {
        if battlefield_modifiers.is_empty() {
            return Err(LoweringError::native(
                "compound declaration restriction produced no rules",
            ));
        }
        return Ok(AbilityKind::QualifiedContinuousGroup {
            modifiers: battlefield_modifiers,
        });
    }
    if rules.is_empty() {
        return Err(LoweringError::native(
            "compound declaration restriction produced no rules",
        ));
    }
    self_declaration_abilities(ctx.schema_version, rules)
}

/// Lower source-bound `ability.static.declaration-restriction.v1` and
/// `ability.static.declaration-cost.v1` abilities into
/// `AbilityKind::BlockerRestriction`, `AbilityKind::QualifiedContinuous`, or
/// `AbilityKind::AttackTax`.
pub fn lower_combat_restriction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(cost_handler) = ability
        .handlers
        .iter()
        .find(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_COST))
    {
        if ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "attack mana tax (ability.static.declaration-cost.v1) requires schema-v6",
            ));
        }
        if ability.handlers.len() != 1
            || ability.active_zone != "battlefield"
            || !ability.effects.is_empty()
            || ability.target_schema.is_some()
        {
            return Err(LoweringError::native(
                "attack mana tax must be a single battlefield static ability without effects or targets",
            ));
        }
        let value = cost_handler
            .get("fragment")
            .and_then(|f| f.get("value"))
            .ok_or_else(|| {
                LoweringError::native(
                    "malformed ability.static.declaration-cost.v1 handler fragment",
                )
            })?;
        let (scope, generic_per_attacker, enchantment_count) = lower_attack_tax_spec(value)?;
        if generic_per_attacker.is_none() && !enchantment_count {
            return Err(LoweringError::native(
                "attack mana tax requires either fixed generic_per_attacker or enchantment_count scaling",
            ));
        }
        return Ok(Some(AbilityKind::AttackTax {
            scope,
            generic_per_attacker,
            enchantment_count,
        }));
    }
    let has_handler = ability.handlers.iter().any(|h| {
        matches!(
            h.get("handler_id").and_then(Value::as_str),
            Some(HANDLER | HANDLER_REQUIREMENT)
        )
    });
    if !has_handler {
        return Ok(None);
    }

    let is_compound = ability.template_id() == Some(TEMPLATE_COMPOUND_FRAGMENTS)
        || (ability.template_id().is_none() && ability.handlers.len() >= 2);
    if !is_supported_static_shell(ctx, ability, is_compound) {
        return Err(LoweringError::native(
            "unsupported source-bound combat declaration restriction",
        ));
    }

    if is_compound {
        return lower_compound_declaration_fragments(ctx, ability).map(Some);
    }

    let handler = require_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "blocker restriction handler",
    )?;
    let handler_id = exact_str(&handler["handler_id"], "handler_id")?;
    if handler.len() != 4
        || !is_version_one(&handler["schema_version"])
        || exact_str(&handler["event"], "event")? != EVENT
    {
        return Err(LoweringError::native(
            "malformed combat declaration handler",
        ));
    }

    match handler_id {
        HANDLER => {
            let val = extract_fragment_value(&handler["fragment"])?;
            let template_id = ability
                .template_id()
                .or_else(|| val.get("template_id").and_then(Value::as_str));
            lower_declaration_restriction_fragment(ctx, val, template_id).map(Some)
        }
        HANDLER_REQUIREMENT => {
            lower_declaration_requirement_fragment(ctx, &handler["fragment"]).map(Some)
        }
        _ => Err(LoweringError::native(
            "malformed ability.static.declaration-restriction.v1 handler",
        )),
    }
}

fn lower_fixed_blocker_spec(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    let spec = require_keys(
        raw,
        &["schema_version", "kind", "quality", "except_matching"],
        "fixed blocker restriction",
    )?;
    if spec.len() != 4 {
        return Err(LoweringError::native(
            "fixed blocker restriction fields are closed",
        ));
    }
    let version = exact_u64(&spec["schema_version"], "restriction.schema_version")?;
    let kind = exact_str(&spec["kind"], "restriction.kind")?;
    let except_matching = exact_bool(&spec["except_matching"], "restriction.except_matching")?;

    let restriction = match (version, kind, except_matching) {
        (2, "keyword", true) => {
            let quality = exact_str(&spec["quality"], "restriction.quality")?;
            let keyword = match quality {
                "haste" => Keyword::Haste,
                "defender" => Keyword::Defender,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported fixed blocker keyword quality",
                    ));
                }
            };
            let allow = ObjectPredicate {
                keywords_all: vec![keyword],
                ..battlefield_creature_predicate()
            };
            DeclarationRestriction::CantBeBlockedExcept { allow }
        }
        (1, "subtype", _) => {
            let raw_subtype = exact_str(&spec["quality"], "restriction.quality")?;
            let subtype = raw_subtype.trim().to_lowercase();
            if subtype.is_empty() || subtype != raw_subtype {
                return Err(LoweringError::native(
                    "fixed blocker subtype must be canonical lowercase",
                ));
            }
            let predicate = ObjectPredicate {
                subtypes_any: vec![subtype],
                ..battlefield_creature_predicate()
            };
            if except_matching {
                DeclarationRestriction::CantBeBlockedExcept { allow: predicate }
            } else {
                DeclarationRestriction::CantBeBlockedBy { predicate }
            }
        }
        (1, "power_at_most", false) => {
            let maximum = exact_i32(&spec["quality"], "restriction.quality")?;
            if maximum < 0 {
                return Err(LoweringError::native(
                    "fixed blocker power ceiling must be non-negative",
                ));
            }
            DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum }
        }
        (3, "color", false) => {
            let sym = exact_str(&spec["quality"], "restriction.quality")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native("fixed blocker color quality is unsupported")
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "fixed blocker color quality cannot be colorless",
                ));
            }
            DeclarationRestriction::CantBeBlockedByColor { color }
        }
        (1, "artifact_or_color", true) => {
            let sym = exact_str(&spec["quality"], "restriction.quality")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native("fixed blocker artifact_or_color quality is unsupported")
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "fixed blocker artifact_or_color quality cannot be colorless",
                ));
            }
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color }
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported fixed temporary blocker restriction kind",
            ));
        }
    };

    validate_restriction(restriction, schema_version)
}

fn is_native_object_predicate(value: &Value) -> bool {
    value.get("zones").is_some()
        && value
            .get("controller")
            .and_then(Value::as_str)
            .is_some_and(|c| matches!(c, "any" | "context_controller" | "opponent"))
}

fn parse_allow_predicate(
    allow_val: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    if is_native_object_predicate(allow_val) {
        serde_json::from_value::<ObjectPredicate>(allow_val.clone())
            .map_err(|err| LoweringError::native(format!("invalid `allow` predicate: {err}")))
    } else {
        lower_object_predicate_ext(
            allow_val,
            Some(&[Zone::Battlefield]),
            Some(ControllerRelation::Any),
            Some(false),
            schema_version,
            false,
            true,
            false,
        )
    }
}

/// Lower a `DeclarationRestriction` from either:
/// - a plain string (`"cant_block"`, `"unblockable"`, `"cant_attack"`, evasion keywords),
/// - a Python `FixedBlockerRestrictionSpec` dict (`schema_version`, `kind`, `quality`, `except_matching`), OR
/// - a native tagged `DeclarationRestriction` JSON object.
pub fn lower_declaration_restriction(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    if let Some(tag) = raw.as_str() {
        let restriction = match tag {
            "cant_block" => DeclarationRestriction::CantBlock,
            "unblockable" | "cant_be_blocked" => DeclarationRestriction::CantBeBlocked,
            "cant_attack" => DeclarationRestriction::CantAttack,
            "cant_attack_or_block" => DeclarationRestriction::CantAttackOrBlock,
            "flying" => DeclarationRestriction::Flying,
            "shadow" => DeclarationRestriction::Shadow,
            "horsemanship" => DeclarationRestriction::Horsemanship,
            "fear" => DeclarationRestriction::Fear,
            "intimidate" => DeclarationRestriction::Intimidate,
            "skulk" => DeclarationRestriction::Skulk,
            "plainswalk" => DeclarationRestriction::Landwalk {
                land_type: "plains".to_string(),
            },
            "islandwalk" => DeclarationRestriction::Landwalk {
                land_type: "island".to_string(),
            },
            "swampwalk" => DeclarationRestriction::Landwalk {
                land_type: "swamp".to_string(),
            },
            "mountainwalk" => DeclarationRestriction::Landwalk {
                land_type: "mountain".to_string(),
            },
            "forestwalk" => DeclarationRestriction::Landwalk {
                land_type: "forest".to_string(),
            },
            "cant_be_blocked_by_power_greater" => {
                DeclarationRestriction::CantBeBlockedByPowerGreater
            }
            "cant_be_blocked_by_power_less" => DeclarationRestriction::CantBeBlockedByPowerLess,
            "requires_another_attacker" => DeclarationRestriction::RequiresAnotherAttacker,
            "requires_another_blocker" => DeclarationRestriction::RequiresAnotherBlocker,
            "attack_each_combat_if_able" | "attack_each_combat_this_turn" => {
                DeclarationRestriction::AttackEachCombatIfAble
            }
            "block_each_combat_if_able" | "block_this_turn" => {
                DeclarationRestriction::BlockEachCombatIfAble
            }
            "must_be_blocked_if_able"
            | "be_blocked_this_turn"
            | "source_must_be_blocked_each_combat_this_turn" => {
                DeclarationRestriction::MustBeBlockedIfAble
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported declaration restriction string {tag:?}"
                )));
            }
        };
        return validate_restriction(restriction, schema_version);
    }

    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("declaration restriction must be a string or object")
    })?;

    if map.contains_key("except_matching") {
        return lower_fixed_blocker_spec(raw, schema_version);
    }

    let kind = exact_str(
        map.get("kind").unwrap_or(&Value::Null),
        "declaration restriction kind",
    )?;
    if kind == "all_able_blockers" {
        if map.len() != 2 || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
            return Err(LoweringError::native(
                "all_able_blockers requires strictly { kind, schema_version: 1 }",
            ));
        }
        return validate_restriction(
            DeclarationRestriction::MustBeBlockedByAllIfAble,
            schema_version,
        );
    }

    if kind == "attack_each_combat_this_turn" {
        let ver = exact_u64(
            map.get("schema_version").unwrap_or(&Value::Null),
            "attack_each_combat_this_turn.schema_version",
        )?;
        // v1: target creature, v2: target creature an opponent controls, v3: enchanted creature.
        // v4 ("attacks you this turn if able", e.g. Alluring Siren) requires a defending-player target.
        if map.len() != 2 || !matches!(ver, 1..=3) {
            return Err(LoweringError::native(format!(
                "attack_each_combat_this_turn requires strictly {{ kind, schema_version: 1..=3 }}, got version {ver} with {} field(s)",
                map.len()
            )));
        }
        return validate_restriction(
            DeclarationRestriction::AttackEachCombatIfAble,
            schema_version,
        );
    }

    if kind == "block_only" {
        let allow_val = map
            .get("allow")
            .ok_or_else(|| LoweringError::native("block_only requires an `allow` predicate"))?;
        let allow = parse_allow_predicate(allow_val, schema_version)?;
        return validate_restriction(DeclarationRestriction::BlockOnly { allow }, schema_version);
    }

    if kind == "cant_be_blocked_except" {
        let allow_val = if let Some(any_of) = map.get("any_of") {
            let branches = any_of.as_array().ok_or_else(|| {
                LoweringError::native("cant_be_blocked_except.any_of must be an array")
            })?;
            match branches.as_slice() {
                [] => {
                    return Err(LoweringError::native(
                        "cant_be_blocked_except.any_of cannot be empty",
                    ));
                }
                [single] => single,
                [first, second] => {
                    let p1 = parse_allow_predicate(first, schema_version)?;
                    let p2 = parse_allow_predicate(second, schema_version)?;
                    let is_artifact_creature = |p: &ObjectPredicate| {
                        let mut expected_types = vec![CardType::Creature, CardType::Artifact];
                        expected_types.sort();
                        let mut actual_types = p.types_all.clone();
                        actual_types.sort();
                        actual_types == expected_types
                            && *p
                                == (ObjectPredicate {
                                    types_all: p.types_all.clone(),
                                    ..battlefield_creature_predicate()
                                })
                    };
                    let single_color_creature = |p: &ObjectPredicate| -> Option<ManaColor> {
                        (p.colors_all.len() == 1
                            && *p
                                == (ObjectPredicate {
                                    colors_all: p.colors_all.clone(),
                                    ..battlefield_creature_predicate()
                                }))
                        .then_some(p.colors_all[0])
                    };
                    if let Some(color) = if is_artifact_creature(&p1) {
                        single_color_creature(&p2)
                    } else if is_artifact_creature(&p2) {
                        single_color_creature(&p1)
                    } else {
                        None
                    } {
                        return validate_restriction(
                            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color },
                            schema_version,
                        );
                    }
                    return Err(LoweringError::native(
                        "cant_be_blocked_except with non-artifact/color any_of branches is outside the closed DeclarationRestriction domain",
                    ));
                }
                multiple => {
                    return Err(LoweringError::native(format!(
                        "cant_be_blocked_except with {} any_of branches is outside the closed DeclarationRestriction domain",
                        multiple.len()
                    )));
                }
            }
        } else {
            map.get("allow").ok_or_else(|| {
                LoweringError::native("cant_be_blocked_except requires an `allow` predicate")
            })?
        };
        let allow = parse_allow_predicate(allow_val, schema_version)?;
        return validate_restriction(
            DeclarationRestriction::CantBeBlockedExcept { allow },
            schema_version,
        );
    }

    if kind == "cant_be_blocked_by" {
        let pred_val = map
            .get("predicate")
            .ok_or_else(|| LoweringError::native("cant_be_blocked_by requires a `predicate`"))?;
        let predicate = if is_native_object_predicate(pred_val) {
            serde_json::from_value::<ObjectPredicate>(pred_val.clone())
                .map_err(|err| LoweringError::native(format!("invalid `predicate`: {err}")))?
        } else {
            lower_object_predicate(
                pred_val,
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?
        };
        if let Some(PowerBound::AtMost(maximum)) = predicate.power {
            let expected = ObjectPredicate {
                power: Some(PowerBound::AtMost(maximum)),
                ..battlefield_creature_predicate()
            };
            if predicate == expected {
                return validate_restriction(
                    DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum },
                    schema_version,
                );
            }
        }
        if predicate.colors_all.len() == 1
            && predicate
                == (ObjectPredicate {
                    colors_all: predicate.colors_all.clone(),
                    ..battlefield_creature_predicate()
                })
        {
            return validate_restriction(
                DeclarationRestriction::CantBeBlockedByColor {
                    color: predicate.colors_all[0],
                },
                schema_version,
            );
        }
        return validate_restriction(
            DeclarationRestriction::CantBeBlockedBy { predicate },
            schema_version,
        );
    }

    if kind == "source_block_pair" {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "source_block_pair requires schema version 6",
            ));
        }
        let spec_ver = exact_u64(
            map.get("schema_version").unwrap_or(&Value::Null),
            "source_block_pair.schema_version",
        )?;
        let required = match map.get("required") {
            None => false,
            Some(raw_required) => exact_bool(raw_required, "source_block_pair.required")?,
        };
        let valid_v1 = spec_ver == 1 && !required && !map.contains_key("required") && map.len() == 2;
        let valid_v2 = spec_ver == 2 && required && map.len() == 3;
        if !(valid_v1 || valid_v2) {
            return Err(LoweringError::native(
                "source_block_pair requires strictly { kind, schema_version: 1 } or { kind, schema_version: 2, required: true }",
            ));
        }
        return Ok(DeclarationRestriction::SourceBlockPair { required });
    }

    let restriction: DeclarationRestriction = serde_json::from_value(raw.clone())
        .map_err(|err| LoweringError::native(format!("invalid declaration restriction: {err}")))?;
    if matches!(restriction,
        DeclarationRestriction::AttackOnlyAlone
        | DeclarationRestriction::RequiresTwoOtherAttackers
        | DeclarationRestriction::RequiresTwoOtherBlockers
        | DeclarationRestriction::CantAttackSamePlayerThisTurn
        | DeclarationRestriction::CantBlockSourceControllerCreatures
        | DeclarationRestriction::MaxTotalAttackers { .. }
        | DeclarationRestriction::MaxTotalBlockers { .. })
    {
        return Err(LoweringError::native("participation template cannot be granted as a temporary restriction"));
    }
    validate_restriction(restriction, schema_version)
}

/// Lower an `apply_source_characteristics_until_end_of_turn` node carrying
/// `permission: "ignore_defender"` into canonical EOT operations:
/// optional `ModifySource` / `ModifyTarget` (when P/T or keywords are non-empty)
/// followed by `GrantSelfDeclarationRestriction` / `GrantDeclarationRestriction`
/// with [`DeclarationRestriction::CanAttackWithDefender`].
///
/// Returns `Ok(None)` when the node is not an `ignore_defender` characteristic
/// override so callers fall through to normal single-instruction lowering.
pub fn lower_temporary_toughness_assignment(
    ctx: &LoweringContext<'_>,
    map: &serde_json::Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::combat_spec::declaration::DeclarationRestriction;
    let expected = serde_json::json!({
        "op":"apply_source_characteristics_until_end_of_turn",
        "card":"$target.0", "schema_version":5, "permission":"use_toughness",
    });
    if ctx.schema_version < 6 || !np_lowering_input::context::is_event_zone(ctx, "activate", "battlefield")
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || expected.as_object() != Some(map)
        || !ctx.has_capability("combat.damage.assignment.toughness")
        || !ctx.has_capability("target.revalidate_resolution")
        || !np_lower_targets::targets::is_creature_target_list(targets)
    {
        return Err(LoweringError::native("temporary toughness assignment requires its exact targeted activation"));
    }
    Ok(Operation::GrantDeclarationRestriction {
        target: 0, restriction: DeclarationRestriction::AssignCombatDamageUsingToughness,
    })
}

pub fn try_lower_ignore_defender_permission(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    let Some(map) = effect.as_object() else {
        return Ok(None);
    };
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn")
    {
        return Ok(None);
    }
    if map.get("permission").and_then(Value::as_str) != Some("ignore_defender") {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "temporary ignore_defender permission requires schema-v6",
        ));
    }
    if let Some(raw) = map.get("predicate") {
        let bad = || LoweringError::native("defender cohort needs an untargeted ability and its exact controlled-creature predicate");
        let expected = serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn", "schema_version":13,
            "permission":"ignore_defender", "power":0, "toughness":0, "keywords":[],
            "predicate":raw,
        });
        if &expected != effect || !targets.is_empty()
            || !ctx.current_ability.is_some_and(|ability|
                ability.event == "activate" && ability.active_zone == "battlefield"
                    && ability.effects.as_slice() == std::slice::from_ref(effect))
            || !ctx.has_capability("combat.attack.defender_permission.temporary")
            || !ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
        { return Err(bad()); }
        let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
            raw, None, None, None, ctx.schema_version, false, true, false,
        )?;
        if predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], keywords_all: vec![Keyword::Defender],
            ..ObjectPredicate::default()
        }) { return Err(bad()); }
        return Ok(Some(vec![Operation::GrantSetDeclarationRestriction {
            predicate, restriction: DeclarationRestriction::CanAttackWithDefender,
        }]));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "schema_version",
        "card",
        "power",
        "toughness",
        "keywords",
        "permission",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "unsupported ignore_defender source modifier field `{key}`"
            )));
        }
    }
    let node_version = exact_u64(
        map.get("schema_version")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `schema_version`"))?,
        "schema_version",
    )?;
    if !matches!(node_version, 3 | 13) {
        return Err(LoweringError::native(format!(
            "unsupported ignore_defender schema_version {node_version}"
        )));
    }
    let card = exact_str(
        map.get("card")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `card`"))?,
        "card",
    )?;
    let power = exact_i32(
        map.get("power")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `power`"))?,
        "power",
    )?;
    let toughness = exact_i32(
        map.get("toughness")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `toughness`"))?,
        "toughness",
    )?;
    let raw_keywords = map
        .get("keywords")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("ignore_defender node lacks array `keywords`"))?;
    let mut keywords = Vec::with_capacity(raw_keywords.len());
    for kw in raw_keywords {
        let name = exact_str(kw, "keywords[]")?;
        keywords.push(
            keyword_from_name(name)
                .ok_or_else(|| LoweringError::native(format!("unknown ignore_defender keyword `{name}`")))?,
        );
    }
    let has_modifier = power != 0 || toughness != 0 || !keywords.is_empty();
    let modifier = has_modifier.then_some(Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    });
    if let Some(m) = &modifier
        && !m.is_valid()
    {
        return Err(LoweringError::native(
            "invalid ignore_defender characteristic modifier",
        ));
    }
    let restriction = validate_restriction(
        DeclarationRestriction::CanAttackWithDefender,
        ctx.schema_version,
    )?;
    match card {
        "$source.zone_object" => {
            if !targets.is_empty() {
                return Err(LoweringError::native(
                    "self ignore_defender permission cannot accept targets",
                ));
            }
            let mut ops = Vec::with_capacity(if modifier.is_some() { 2 } else { 1 });
            if let Some(modifier) = modifier {
                ops.push(Operation::ModifySource { modifier });
            }
            ops.push(Operation::GrantSelfDeclarationRestriction { restriction });
            Ok(Some(ops))
        }
        "$target.0" => {
            if targets.len() != 1 {
                return Err(LoweringError::native(
                    "targeted ignore_defender permission requires exactly one target",
                ));
            }
            let mut ops = Vec::with_capacity(if modifier.is_some() { 2 } else { 1 });
            if let Some(modifier) = modifier {
                ops.push(Operation::ModifyTarget {
                    target: 0,
                    modifier,
                    condition: None,
                });
            }
            ops.push(Operation::GrantDeclarationRestriction {
                target: 0,
                restriction,
            });
            Ok(Some(ops))
        }
        other => Err(LoweringError::native(format!(
            "unsupported ignore_defender target binding `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn empty_pred(stat: Value, keywords_none: Value) -> Value {
        json!({
            "types_any": [],
            "types_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "subtypes_any": [],
            "subtypes_none": [],
            "colors_any": [],
            "colors_none": [],
            "keywords_any": [],
            "keywords_none": keywords_none,
            "token": null,
            "goaded": null,
            "stat": stat,
            "additional_stats": [],
            "tapped": null,
            "enchanted": null,
        })
    }

    fn static_ability(
        oracle_id: &str,
        template_id: &str,
        declaration: &str,
        scope: &str,
        subject: Value,
        opposing: Value,
        condition: Value,
        applies_when_condition: bool,
    ) -> AbilityIR {
        let coverage = if declaration == "attack" {
            COVERAGE_ATTACK
        } else {
            COVERAGE_BLOCK
        };
        AbilityIR {
            key: format!("{oracle_id}:static:front:n1"),
            face_id: Some("front".into()),
            event: EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            capability_dependencies: vec![CAPABILITY.into()],
            provenance: json!({ "template_id": template_id }),
            handlers: vec![json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": template_id,
                        "declarations": [declaration],
                        "scope": scope,
                        "mode": "prohibit",
                        "count": 0,
                        "subject": subject,
                        "opposing": opposing,
                        "matching": empty_pred(json!(null), json!([])),
                        "condition": condition,
                        "applies_when_condition": applies_when_condition,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                    }
                }
            })],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn opponent_keywordless_blocking_preserves_both_participants() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = static_ability("oracle-1", "opponent-keywordless-power-block-prohibition-v1",
            "block", "source_opponents", empty_pred(Value::Null, json!(["Flying","Reach"])),
            empty_pred(json!({"stat":"power","operator":"le","operand":"fixed","value":2}), json!([])),
            Value::Null, true);
        assert!(matches!(lower_combat_restriction(&ctx, &ability).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier } if matches!(&modifier.base.recipients,
                RecipientBinding::Battlefield { predicate }
                    if predicate.controller == ControllerRelation::Opponent
                        && predicate.keywords_none == [Keyword::Flying, Keyword::Reach])
                && matches!(modifier.declaration_rules.as_slice(), [DeclarationRestriction::CantBlockMatching { predicate }]
                    if predicate.power == Some(PowerBound::AtMost(2)))));
        ability.handlers[0]["fragment"]["value"]["opposing"]["stat"]["operator"] = json!("gt");
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }

    #[test]
    fn attached_transform_prohibition_requires_all_three_authored_actions() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = static_ability("oracle-1", "attached-attack-block-transform-prohibition-v1",
            "block", "attached", empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])),
            Value::Null, true);
        let fragment = &mut ability.handlers[0]["fragment"]["value"];
        fragment["declarations"] = json!(["attack","block"]);
        fragment["cant_transform"] = json!(true);
        assert!(matches!(lower_combat_restriction(&ctx, &ability).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. })
                    && modifier.declaration_rules == [DeclarationRestriction::CantAttackOrBlock, DeclarationRestriction::CantTransform]));
        ability.handlers[0]["fragment"]["value"]["cant_transform"] = json!(false);
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }

    #[test]
    fn lowers_combat_power_filters_on_the_correct_participant() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let plain = || empty_pred(Value::Null, json!([]));
        let stat = |name, operator, operand, value| {
            empty_pred(json!({"stat": name, "operator": operator, "operand": operand, "value": value}), json!([]))
        };
        let opposing = stat("power", "gt", "source", Value::Null);
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION, "block", "self",
            plain(), opposing, Value::Null, true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected blocker-side restriction") };
        assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlockPowerGreater]);
        ability.handlers[0]["fragment"]["value"]["opposing"]["stat"]["operator"] = json!("lt");
        assert!(lower_combat_restriction(&ctx, &ability).is_err());

        let mut opposing = stat("power", "ge", "fixed", json!(2));
        opposing["colors_any"] = json!(["W"]);
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION, "block", "self",
            plain(), opposing, Value::Null, true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected conjunctive blocker-side restriction") };
        assert!(matches!(&modifier.declaration_rules[..], [
            DeclarationRestriction::CantBlockMatching { predicate }
        ] if predicate.power == Some(PowerBound::AtLeast(2)) && predicate.colors_any == [ManaColor::White]));
        ability.handlers[0]["fragment"]["value"]["opposing"]["colors_any"] = json!([]);
        assert!(lower_combat_restriction(&ctx, &ability).is_err());

        let ability = static_ability(
            "oracle-1", TEMPLATE_POWER_EVASION, "block", "source_option",
            stat("toughness", "ge", "fixed", json!(3)), plain(), Value::Null, true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected attacker-side evasion") };
        assert!(matches!(&modifier.declaration_rules[..], [
            DeclarationRestriction::CantBeBlockedBy { predicate }
        ] if predicate.toughness == Some(ToughnessBound::AtLeast(3))));
    }

    #[test]
    fn lowers_live_attack_block_conditions_without_inverting_the_actor() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let plain = || empty_pred(Value::Null, json!([]));
        let make = |condition: Value| {
            let mut ability = static_ability(
                "oracle-1", TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS, "attack", "self",
                plain(), plain(), condition, false,
            );
            ability.coverage = COVERAGE_PARTICIPATION.iter().map(|v| (*v).to_owned()).collect();
            ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
            ability
        };

        let ability = make(json!({
            "kind": "source_matches_query", "schema_version": 2, "counter_name": null,
            "quantity": null, "amount": null,
            "predicate": {
                "zones": ["battlefield"], "state_predicate": {"equipped": true}
            }
        }));
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected equipment condition") };
        assert!(matches!(modifier.condition,
            Some(PublicCondition::Not { condition }) if matches!(condition.as_ref(),
                PublicCondition::ObjectMatches { subject: ConditionSubject::Source, predicate }
                if predicate.state_predicate.as_ref().is_some_and(|state| state.equipped == Some(true)))));
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock,
        ]);

        let mut malformed = ability;
        let condition = malformed.handlers[0]["fragment"]["value"]["condition"].as_object_mut().unwrap();
        condition.remove("predicate");
        condition.insert("unrecognized_predicate".into(), json!({"zones": ["battlefield"]}));
        assert!(lower_combat_restriction(&ctx, &malformed).is_err());

        let mut powered = make(json!({
            "kind": "source_matches_query", "schema_version": 2, "counter_name": null,
            "quantity": null, "amount": null,
            "predicate": {
                "zones": ["battlefield"], "types_all": ["creature"],
                "numeric_characteristic": {"characteristic": "power", "comparison": "at_least", "value": 6}
            }
        }));
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &powered).unwrap()
        else { panic!("expected completed source power restriction") };
        assert_eq!(modifier.condition, None);
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { minimum: 6 },
        ]);
        powered.handlers[0]["fragment"]["value"]["condition"]["predicate"]["token"] = json!(true);
        assert!(lower_combat_restriction(&ctx, &powered).is_err());

        let mut hand = make(json!({
            "kind": "any_player_hand_count_at_most", "schema_version": 1,
            "counter_name": null, "amount": 0,
        }));
        assert!(lower_combat_restriction(&ctx, &hand).is_ok());
        hand.handlers[0]["fragment"]["value"]["condition"]["amount"] = json!(-1);
        assert!(lower_combat_restriction(&ctx, &hand).is_err());
    }

    #[test]
    fn lowers_defender_only_evasion_and_rejects_wrong_player_role() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (template, name, expected) in [
            (TEMPLATE_DEFENDER_MONARCH_EVASION, "monarch", DefendingPlayerEvasion::IsMonarch),
            (TEMPLATE_DEFENDER_MOST_CREATURES, "most_creatures", DefendingPlayerEvasion::ControlsMostCreatures),
        ] {
            let mut ability = static_ability(
                "oracle-1", template, "block", "source_option", empty_pred(Value::Null, json!([])),
                empty_pred(Value::Null, json!([])),
                json!({"kind": "player_state", "player": "defending_player", "state": name}), true,
            );
            let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
            else { panic!("expected defender-only evasion") };
            assert_eq!(modifier.declaration_rules, vec![
                DeclarationRestriction::CantBeBlockedForDefendingPlayer { condition: expected },
            ]);
            ability.handlers[0]["fragment"]["value"]["condition"]["player"] = json!("source_controller");
            assert!(lower_combat_restriction(&ctx, &ability).is_err());
        }
        let plain = || empty_pred(Value::Null, json!([]));
        let mut shared = static_ability(
            "oracle-1", TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION, "block", "source_option",
            plain(), plain(),
            json!({"kind": "shared_creature_subtype_count", "player": "defending_player", "minimum": 3}),
            false,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &shared).unwrap()
        else { panic!("expected shared type evasion") };
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::CantBeBlockedForDefendingPlayer {
                condition: DefendingPlayerEvasion::ControlsFewerSharingCreatureType { minimum: 3 },
            },
        ]);
        shared.handlers[0]["fragment"]["value"]["condition"]["minimum"] = json!(0);
        assert!(lower_combat_restriction(&ctx, &shared).is_err());

        let mut snow_land = plain();
        snow_land["supertypes_any"] = json!(["Snow"]);
        snow_land["types_any"] = json!(["Land"]);
        let mut foxes = static_ability(
            "oracle-1", TEMPLATE_DEFENDER_FILTERED_EVASION, "block", "source_option",
            empty_pred(json!({"stat": "power", "operator": "ge", "operand": "fixed", "value": 2}), json!([])),
            plain(),
            json!({
                "kind": "battlefield_count", "player": "defending_player", "predicates_any": [snow_land],
                "minimum": 1, "maximum": null, "compare_player": null, "exclude_source": false,
            }),
            true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &foxes).unwrap()
        else { panic!("expected defender and blocker predicates") };
        assert!(matches!(&modifier.declaration_rules[..], [
            DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
                predicates_any, minimum: 1, blocker_filter: Some(filter),
            }
        ] if predicates_any[0].supertypes_all == ["snow"]
            && filter.power == Some(PowerBound::AtLeast(2))));
        foxes.handlers[0]["fragment"]["value"]["condition"]["predicates_any"][0]["supertypes_any"] = json!([]);
        assert!(lower_combat_restriction(&ctx, &foxes).is_err());
    }

    #[test]
    fn lowers_opponent_even_mana_value_blocker_filter() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut subject = empty_pred(Value::Null, json!([]));
        subject["types_any"] = json!(["creature"]);
        subject["mana_value_even"] = json!(true);
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION, "block",
            "source_opponents", subject, empty_pred(Value::Null, json!([])), Value::Null, true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected opponent blocker prohibition") };
        assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
        assert!(matches!(modifier.base.recipients,
            RecipientBinding::Battlefield { predicate }
            if predicate.controller == ControllerRelation::Opponent
                && predicate.mana_value == Some(ManaValueFilter::Even)));
        assert!(ManaValueFilter::Even.matches(0));
        assert!(!ManaValueFilter::Even.matches(3));
        ability.handlers[0]["fragment"]["value"]["subject"]["mana_value_even"] = json!(false);
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }

    #[test]
    fn lowers_attacking_alone_evasion_for_attacker_or_live_attachment() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (template, scope, subject) in [
            (TEMPLATE_ATTACKING_ALONE_EVASION, "source_option", ConditionSubject::Source),
            (TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION, "attached_option", ConditionSubject::Recipient),
        ] {
            let mut ability = static_ability(
                "oracle-1", template, "block", scope, empty_pred(Value::Null, json!([])),
                empty_pred(Value::Null, json!([])), json!({"kind": "attacking_alone"}), true,
            );
            let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
            else { panic!("expected conditional evasion") };
            if subject == ConditionSubject::Source {
                assert!(modifier.condition.is_none());
                assert_eq!(
                    modifier.declaration_rules,
                    [DeclarationRestriction::CantBeBlockedWhileAttackingAlone],
                );
            } else {
                assert!(matches!(modifier.condition,
                    Some(PublicCondition::ObjectMatches { subject: ConditionSubject::Recipient, predicate })
                        if predicate.combat_state == Some(CombatStateFilter::AttackingAlone)));
                assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantBeBlocked]);
            }
            assert_eq!(matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. }),
                subject == ConditionSubject::Recipient);
            ability.handlers[0]["fragment"]["value"]["condition"]["kind"] = json!("attacked_alone");
            assert!(lower_combat_restriction(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn temporary_blocker_subtype_prohibition_keeps_positive_and_except_polarities() {
        for except_matching in [false, true] {
            let mut spec = json!({
                "schema_version": 1, "kind": "subtype", "quality": "wall",
                "except_matching": except_matching,
            });
            let lowered = lower_fixed_blocker_spec(&spec, 6).unwrap();
            let actual = match (except_matching, lowered) {
                (false, DeclarationRestriction::CantBeBlockedBy { predicate })
                | (true, DeclarationRestriction::CantBeBlockedExcept { allow: predicate }) => predicate,
                _ => panic!("temporary blocker subtype changed its polarity"),
            };
            assert_eq!(actual.subtypes_any, ["wall"]);
            spec["quality"] = json!(" Wall ");
            assert!(lower_fixed_blocker_spec(&spec, 6).is_err());
        }
    }

    #[test]
    fn controller_participation_counts_lands_creatures_and_other_subtypes() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let plain = || empty_pred(Value::Null, json!([]));
        for (minimum, types, subtypes, exclude) in [
            (7, json!(["Land"]), json!([]), false),
            (3, json!(["Creature"]), json!([]), false),
            (1, json!([]), json!(["Giant"]), true),
        ] {
            let mut pred = plain();
            pred["types_any"] = types;
            pred["subtypes_any"] = subtypes;
            let mut ability = static_ability(
                "oracle-1", TEMPLATE_CONTROLLER_PARTICIPATION, "attack", "self", plain(), plain(),
                json!({"kind":"battlefield_count","player":"source_controller","predicates_any":[pred],
                    "minimum":minimum,"maximum":null,"exclude_source":exclude,"compare_player":null}), false,
            );
            ability.coverage = COVERAGE_PARTICIPATION.iter().map(|x| (*x).into()).collect();
            ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
            let Some(AbilityKind::QualifiedContinuous { modifier }) =
                lower_combat_restriction(&ctx, &ability).unwrap()
            else { panic!("missing the declaration gate") };
            assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock]);
            assert!(matches!(modifier.condition,
                Some(PublicCondition::QuantityAtMost { quantity, maximum })
                    if maximum == minimum - 1 && quantity.predicate.exclude_source == exclude
                        && quantity.predicate.controller == ControllerRelation::ContextController));
            ability.handlers[0]["fragment"]["value"]["condition"]["maximum"] = json!(1);
            assert!(lower_combat_restriction(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn complete_attack_condition_keeps_exact_stats_and_source_exclusion() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let plain = || empty_pred(Value::Null, json!([]));
        let equal = |stat| json!({"stat":stat,"operator":"eq","operand":"fixed","value":1});
        for (exclude_source, power, additional, expected) in [
            (false, json!({"stat":"power","operator":"ge","operand":"fixed","value":4}), json!([]),
                ControllerCreatureStatRequirement::MinimumPower { minimum: 4 }),
            (true, json!({"stat":"power","operator":"ge","operand":"fixed","value":4}), json!([]),
                ControllerCreatureStatRequirement::MinimumPower { minimum: 4 }),
            (false, equal("power"), json!([equal("toughness")]),
                ControllerCreatureStatRequirement::ExactPowerToughness { power: 1, toughness: 1 }),
        ] {
            let mut pred = plain();
            pred["types_any"] = json!(["Creature"]);
            pred["stat"] = power;
            pred["additional_stats"] = additional;
            let mut ability = static_ability(
                "oracle-1", TEMPLATE_CONTROLLER_ATTACK_UNLESS, "attack", "self", plain(), plain(),
                json!({"kind":"battlefield_count","player":"source_controller","predicates_any":[pred],
                    "minimum":1,"maximum":null,"exclude_source":exclude_source,"compare_player":null}), false,
            );
            let Some(AbilityKind::QualifiedContinuous { modifier }) =
                lower_combat_restriction(&ctx, &ability).unwrap()
            else { panic!("missing completed-stat declaration rule") };
            assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantAttackUnlessControllerHasCreature {
                stat: expected, exclude_source,
            }]);
            assert_eq!(modifier.condition, None);
            ability.handlers[0]["fragment"]["value"]["condition"]["predicates_any"][0]["stat"]["operand"] =
                json!("source");
            assert!(lower_combat_restriction(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn opponent_graveyard_threshold_preserves_single_seat_and_exact_counter_fields() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let plain = || empty_pred(Value::Null, json!([]));
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS, "attack", "self", plain(), plain(),
            json!({"kind":"query_count_at_least","schema_version":2,"amount":8,
                "counter_name":null,"predicate":null,"quantity":{
                    "schema_version":2,"scope":"opponent_zones","reduction":"object_count",
                    "query":{"zones":["graveyard"],"token":false}
                }}), false,
        );
        ability.coverage = COVERAGE_PARTICIPATION.iter().map(|x| (*x).into()).collect();
        ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack","block"]);
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("missing per-opponent threshold") };
        assert_eq!(modifier.condition, Some(PublicCondition::Not { condition: Box::new(
            PublicCondition::OpponentGraveyardCountAtLeast { minimum: 8 },
        ) }));
        ability.handlers[0]["fragment"]["value"]["condition"]["quantity"]["query"]["types_any"] =
            json!(["creature"]);
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }

    fn make_record() -> (CardRecord, CardProgram) {
        (
            CardRecord {
                oracle_id: "oracle-1".into(),
                ..CardRecord::default()
            },
            CardProgram::default(),
        )
    }

    #[test]
    fn attacking_alone_requires_a_positive_unfiltered_block_condition() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let make = |condition, positive| static_ability(
            "oracle-1", "intrinsic-attacking-alone-evasion-v1", "block", "source_option",
            empty_pred(json!(null), json!([])), empty_pred(json!(null), json!([])),
            condition, positive,
        );
        let valid = make(json!({"kind":"attacking_alone"}), true);
        assert!(matches!(lower_combat_restriction(&ctx, &valid).unwrap(),
            Some(AbilityKind::QualifiedContinuous { modifier })
                if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedWhileAttackingAlone]));
        assert!(lower_combat_restriction(&ctx, &make(json!({"kind":"attacking_alone"}), false)).is_err());
        assert!(lower_combat_restriction(&ctx, &make(json!({"kind":"attacked_alone"}), true)).is_err());
        assert!(lower_combat_restriction(&LoweringContext::new(&record, &program, 5), &valid).is_err());
    }

    #[test]
    fn lowers_block_prohibition_unblockable_and_power_evasion() {
        let (record, program) = make_record();
        let ctx_v4 = LoweringContext::new(&record, &program, 4);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let cant_block = static_ability(
            "oracle-1",
            TEMPLATE_BLOCK_PROHIBITION,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v4, &cant_block).is_err());
        match lower_combat_restriction(&ctx_v5, &cant_block)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBlock]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let unblockable = static_ability(
            "oracle-1",
            TEMPLATE_UNBLOCKABLE,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx_v5, &unblockable)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlocked]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let power_cap = static_ability(
            "oracle-1",
            TEMPLATE_POWER_EVASION,
            "block",
            "source_option",
            empty_pred(
                json!({ "stat": "power", "operator": "le", "operand": "fixed", "value": 2 }),
                json!([]),
            ),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(matches!(
            lower_combat_restriction(&ctx_v4, &power_cap)
                .unwrap()
                .unwrap(),
            AbilityKind::BlockerRestriction { .. }
        ));

        let skulk_like = static_ability(
            "oracle-1",
            TEMPLATE_SOURCE_STAT_EVASION,
            "block",
            "source_option",
            empty_pred(
                json!({ "stat": "power", "operator": "gt", "operand": "source", "value": null }),
                json!([]),
            ),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v5, &skulk_like).is_err());
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &skulk_like).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerGreater]
        ));
    }

    #[test]
    fn lowers_block_only_and_reports_attack_unless() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);

        let block_only = static_ability(
            "oracle-1",
            TEMPLATE_BLOCK_ONLY_KEYWORD,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!(["Flying"])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx, &block_only)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            keywords_all: vec![Keyword::Flying],
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let attack_unless = static_ability(
            "oracle-1",
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "defending_player",
                "predicates_any": [empty_pred(json!(null), json!([]))],
                "minimum": 1,
                "maximum": null,
                "exclude_source": false,
                "compare_player": null,
            }),
            false,
        );
        let err = lower_combat_restriction(&ctx, &attack_unless).unwrap_err();
        assert!(err.message.contains("at least one non-default filter"));
    }

    #[test]
    fn lowers_defending_battlefield_attack_unless_island_and_disjunction() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Red Cliffs Armada: "This creature can't attack unless defending player controls an Island."
        let red_cliffs = static_ability(
            "oracle-1",
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "defending_player",
                "predicates_any": [
                    {
                        "types_any": [],
                        "types_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "subtypes_any": ["Island"],
                        "subtypes_none": [],
                        "colors_any": [],
                        "colors_none": [],
                        "keywords_any": [],
                        "keywords_none": [],
                        "token": null,
                        "goaded": null,
                        "tapped": null,
                        "enchanted": null,
                        "stat": null,
                        "additional_stats": [],
                    }
                ],
                "minimum": 1,
                "maximum": null,
                "exclude_source": false,
                "compare_player": null,
            }),
            false,
        );
        assert!(lower_combat_restriction(&ctx_v5, &red_cliffs).is_err());
        match lower_combat_restriction(&ctx, &red_cliffs)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                            predicates_any: vec![ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                subtypes_any: vec!["island".into()],
                                ..ObjectPredicate::default()
                            }],
                            minimum: 1,
                            maximum: None,
                        }
                    ]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Godhunter Octopus: 2-predicate OR ("an enchantment or a creature with power 4 or greater" /
        // modeled here as two battlefield predicates joined by predicates_any).
        let godhunter = static_ability(
            "oracle-1",
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "defending_player",
                "predicates_any": [
                    {
                        "types_any": ["Enchantment"],
                        "types_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "subtypes_any": [],
                        "subtypes_none": [],
                        "colors_any": [],
                        "colors_none": [],
                        "keywords_any": [],
                        "keywords_none": [],
                        "token": null,
                        "goaded": null,
                        "tapped": null,
                        "enchanted": null,
                        "stat": null,
                        "additional_stats": [],
                    },
                    {
                        "types_any": ["Creature"],
                        "types_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "subtypes_any": [],
                        "subtypes_none": [],
                        "colors_any": [],
                        "colors_none": [],
                        "keywords_any": [],
                        "keywords_none": [],
                        "token": null,
                        "goaded": null,
                        "tapped": null,
                        "enchanted": null,
                        "stat": {
                            "stat": "power",
                            "operator": "ge",
                            "operand": "fixed",
                            "value": 4,
                        },
                        "additional_stats": [],
                    }
                ],
                "minimum": 1,
                "maximum": null,
                "exclude_source": false,
                "compare_player": null,
            }),
            false,
        );
        match lower_combat_restriction(&ctx, &godhunter).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                            predicates_any: vec![
                                ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_any: vec![CardType::Enchantment],
                                    ..ObjectPredicate::default()
                                },
                                ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_any: vec![CardType::Creature],
                                    power: Some(PowerBound::AtLeast(4)),
                                    ..ObjectPredicate::default()
                                },
                            ],
                            minimum: 1,
                            maximum: None,
                        }
                    ]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_color_and_artifact_or_color_declaration_restrictions() {
        assert_eq!(
            lower_declaration_restriction(&json!("flying"), 6).unwrap(),
            DeclarationRestriction::Flying
        );
        assert_eq!(
            lower_declaration_restriction(&json!("fear"), 6).unwrap(),
            DeclarationRestriction::Fear
        );
        assert_eq!(
            lower_declaration_restriction(&json!("swampwalk"), 6).unwrap(),
            DeclarationRestriction::Landwalk {
                land_type: "swamp".into()
            }
        );
        assert!(lower_declaration_restriction(&json!("fear"), 5).is_err());

        let single_any_of = json!({
            "kind": "cant_be_blocked_except",
            "any_of": [{
                "zones": ["battlefield"],
                "controller": "any",
                "types_all": ["creature"],
                "subtypes_any": ["wall"],
            }]
        });
        assert!(matches!(
            lower_declaration_restriction(&single_any_of, 5).unwrap(),
            DeclarationRestriction::CantBeBlockedExcept { .. }
        ));

        let multi_any_of = json!({
            "kind": "cant_be_blocked_except",
            "any_of": [
                { "zones": ["battlefield"], "controller": "any", "types_all": ["artifact", "creature"] },
                { "zones": ["battlefield"], "controller": "any", "types_all": ["creature"], "colors_all": ["black"] }
            ]
        });
        assert_eq!(
            lower_declaration_restriction(&multi_any_of, 6).unwrap(),
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
                color: ManaColor::Black
            }
        );

        let by_color = lower_declaration_restriction(
            &json!({
                "schema_version": 3,
                "kind": "color",
                "quality": "B",
                "except_matching": false,
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            by_color,
            DeclarationRestriction::CantBeBlockedByColor {
                color: ManaColor::Black
            }
        );

        let artifact_or_color = lower_declaration_restriction(
            &json!({
                "schema_version": 1,
                "kind": "artifact_or_color",
                "quality": "B",
                "except_matching": true,
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            artifact_or_color,
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
                color: ManaColor::Black
            }
        );

        assert_eq!(
            lower_attack_tax_spec(&json!({
                "scope": "source_planeswalkers",
                "mana_calculation": "source_controller_enchantment_count",
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOrPlaneswalker, None, true)
        );
    }

    #[test]
    fn lowers_attack_tax_generic_mana_map_and_rejects_phyrexian_or_conditioned() {
        // Ghostly Prison / Propaganda shape (declaration_cost fragment)
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "GENERIC": 2 },
                "printed_cost": "{2}",
                "source_condition": null,
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOnly, Some(2), false)
        );

        // Baird / Archon / Onakke shape with ability.costs `printed` key
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "scope": "source_planeswalkers",
                "mana": { "GENERIC": 1 },
                "printed": "{1}",
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOrPlaneswalker, Some(1), false)
        );

        // Mismatched printed_cost / printed must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "GENERIC": 2 },
                "printed_cost": "{3}",
            }))
            .is_err()
        );

        // Non-positive GENERIC mana must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "GENERIC": 0 },
                "printed_cost": "{0}",
            }))
            .is_err()
        );

        // Norn's Annex: colored / phyrexian_life must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "W": 1 },
                "phyrexian_life": 2,
                "printed_cost": "{W/P}",
                "source_condition": null,
            }))
            .is_err()
        );

        // Mixed GENERIC + colored key must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "GENERIC": 1, "W": 1 },
                "printed_cost": "{1}{W}",
            }))
            .is_err()
        );

        // Archangel of Tithes: source_untapped condition must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "scope": "source_controller",
                "mana": { "GENERIC": 1 },
                "printed_cost": "{1}",
                "source_condition": "source_untapped",
            }))
            .is_err()
        );

        // Wave 7O exact corpus payload: Ghostly Prison / Propaganda / Windborn Muse / Koskun Falls
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": false,
                "mana": { "GENERIC": 2 },
                "printed_cost": "{2}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-player-v1",
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOnly, Some(2), false)
        );

        // Wave 7O exact corpus payload: Baird, Steward of Argive / Archon of Absolution
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": true,
                "mana": { "GENERIC": 1 },
                "printed_cost": "{1}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1",
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOrPlaneswalker, Some(1), false)
        );

        // Wave 7AD exact corpus payload: Onakke Oathkeeper (planeswalkers only)
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": true,
                "mana": { "GENERIC": 1 },
                "printed_cost": "{1}",
                "scope": "source_planeswalkers",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
            }))
            .unwrap(),
            (AttackTaxScope::PlaneswalkerOnly, Some(1), false)
        );

        // Planeswalker-only template with contradictory scope or includes_planeswalkers fails closed
        assert!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": true,
                "mana": { "GENERIC": 1 },
                "printed_cost": "{1}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
            }))
            .is_err()
        );
        assert!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": false,
                "mana": { "GENERIC": 1 },
                "printed_cost": "{1}",
                "scope": "source_planeswalkers",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
            }))
            .is_err()
        );

        // Non-attack declarations must fail closed
        assert!(
            lower_attack_tax_spec(&json!({
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "mana": { "GENERIC": 2 },
                "printed_cost": "{2}",
                "scope": "source_controller",
                "source_condition": null,
            }))
            .is_err()
        );
    }

    #[test]
    fn participation_templates_bind_scope_action_count_and_condition() {
        use DeclarationRestriction as Rule;
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let older = LoweringContext::new(&record, &program, 5);
        for (template, action, scope, count, rule) in [
            (ATTACK_ONLY_ALONE, "attack", "self", 1, Rule::AttackOnlyAlone),
            (OTHER_DECLARATIONS_MINIMUM, "attack", "self", 3, Rule::RequiresTwoOtherAttackers),
            (OTHER_DECLARATIONS_MINIMUM, "block", "self", 3, Rule::RequiresTwoOtherBlockers),
            (ATTACKED_PLAYER_THIS_TURN, "attack", "self", 0, Rule::CantAttackSamePlayerThisTurn),
            (GLOBAL_ONE_ATTACK, "attack", "global", 1, Rule::MaxTotalAttackers { maximum: 1 }),
            (GLOBAL_TWO_ATTACK, "attack", "global", 2, Rule::MaxTotalAttackers { maximum: 2 }),
            (GLOBAL_ONE_BLOCK, "block", "global", 1, Rule::MaxTotalBlockers { maximum: 1 }),
            (GLOBAL_TWO_BLOCK, "block", "global", 2, Rule::MaxTotalBlockers { maximum: 2 }),
            (ATTACHED_CONTROLLER_ATTACK, "attack", "attached", 0, Rule::CantAttackSourceController),
            (ATTACHED_CONTROLLER_BLOCK, "block", "attached", 0, Rule::CantBlockSourceControllerCreatures),
        ] {
            let condition = if template == ATTACKED_PLAYER_THIS_TURN {
                json!({"kind":"turn_history", "fact":"attacked_player", "player":null})
            } else { Value::Null };
            let mut ab = static_ability("oracle-1", template, action, scope,
                empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])), condition, true);
            let value = &mut ab.handlers[0]["fragment"]["value"];
            value["count"] = json!(count);
            value["mode"] = json!(match count {
                0 => "prohibit",
                3 => "minimum_total_selections",
                _ => "maximum_total_selections",
            });
            if scope == "attached" {
                value["option_relation"] = json!("source_controller");
                value["includes_planeswalkers"] = json!(action == "attack");
            }
            let Some(AbilityKind::QualifiedContinuous { modifier }) =
                lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("expected a declaration rule") };
            let wire = serde_json::to_value(&rule).unwrap();
            if template != ATTACHED_CONTROLLER_ATTACK {
                assert!(lower_declaration_restriction(&wire, 6).is_err());
            }
            assert_eq!(modifier.declaration_rules, vec![rule]);
            assert!(matches!((scope, modifier.base.recipients),
                ("self", RecipientBinding::SourceObject { .. })
                | ("global", RecipientBinding::Battlefield { .. })
                | ("attached", RecipientBinding::AttachedObject { .. })));
            assert!(lower_combat_restriction(&older, &ab).is_err());
            for (key, bad) in [
                ("count", json!(count + 1)),
                ("declarations", json!(["attack", "block"])),
                ("condition", json!({"kind":"turn_history", "fact":"attacked_player", "player":"$controller"})),
                ("scope", json!("any")), ("extra", json!(1)),
            ] {
                let mut malformed = ab.clone();
                malformed.handlers[0]["fragment"]["value"][key] = bad;
                assert!(lower_combat_restriction(&ctx, &malformed).is_err());
            }
        }
    }

    #[test]
    fn combined_not_alone_requires_both_declarations_and_exact_count() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = static_ability(
            "oracle-1",
            TEMPLATE_ATTACK_BLOCK_NOT_ALONE,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            Value::Null,
            true,
        );
        ability.coverage = COVERAGE_PARTICIPATION.iter().map(|s| (*s).into()).collect();
        let value = &mut ability.handlers[0]["fragment"]["value"];
        value["declarations"] = json!(["attack", "block"]);
        value["mode"] = json!("minimum_total_selections");
        value["count"] = json!(2);
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ability).unwrap()
        else {
            panic!("missing participation modifier");
        };
        assert_eq!(
            modifier.declaration_rules,
            vec![
                DeclarationRestriction::RequiresAnotherAttacker,
                DeclarationRestriction::RequiresAnotherBlocker,
            ]
        );
        let v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_combat_restriction(&v5, &ability).is_err());
        for (field, replacement) in [
            ("declarations", json!(["attack_or_block"])),
            ("declarations", json!(["attack"])),
            ("declarations", json!(["block", "attack"])),
            ("declarations", json!(["attack", "attack"])),
            ("count", json!(3)),
            ("extra", json!(true)),
        ] {
            let mut bad = ability.clone();
            bad.handlers[0]["fragment"]["value"][field] = replacement;
            assert!(lower_combat_restriction(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn lowers_attack_not_alone_and_rejects_adjacent_shapes() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let make_not_alone = |count: u64, opposing: Value| {
            let mut ability = static_ability(
                "oracle-1",
                TEMPLATE_ATTACK_NOT_ALONE,
                "attack",
                "self",
                empty_pred(json!(null), json!([])),
                opposing,
                json!(null),
                true,
            );
            ability.handlers[0]["fragment"]["value"]["mode"] = json!("minimum_total_selections");
            ability.handlers[0]["fragment"]["value"]["count"] = json!(count);
            ability
        };

        let valid = make_not_alone(2, empty_pred(json!(null), json!([])));
        assert!(lower_combat_restriction(&ctx_v5, &valid).is_err());
        match lower_combat_restriction(&ctx_v6, &valid).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::RequiresAnotherAttacker]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let wrong_count = make_not_alone(3, empty_pred(json!(null), json!([])));
        assert!(lower_combat_restriction(&ctx_v6, &wrong_count).is_err());

        let filtered = make_not_alone(
            2,
            empty_pred(
                json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 2 }),
                json!([]),
            ),
        );
        assert!(lower_combat_restriction(&ctx_v6, &filtered).is_err());
    }

    #[test]
    fn lowers_compound_cant_block_and_unblockable_and_rejects_unsupported_member() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);

        let compound = AbilityIR {
            key: "oracle-1:static:front:n1".into(),
            face_id: Some("front".into()),
            event: EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
            capability_dependencies: vec![CAPABILITY.into()],
            provenance: json!({ "template_id": TEMPLATE_COMPOUND_FRAGMENTS }),
            handlers: vec![
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": TEMPLATE_BLOCK_PROHIBITION,
                            "declarations": ["block"],
                            "scope": "self",
                            "mode": "prohibit",
                            "count": 0,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                        }
                    }
                }),
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": TEMPLATE_UNBLOCKABLE,
                            "declarations": ["block"],
                            "scope": "source_option",
                            "mode": "prohibit",
                            "count": 0,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                        }
                    }
                }),
            ],
            ..AbilityIR::default()
        };

        match lower_combat_restriction(&ctx, &compound).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantBlock,
                        DeclarationRestriction::CantBeBlocked,
                    ]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut mixed_blocker_restriction = compound;
        mixed_blocker_restriction.handlers[1]["fragment"]["value"]["template_id"] =
            json!(TEMPLATE_POWER_EVASION);
        mixed_blocker_restriction.handlers[1]["fragment"]["value"]["subject"] = empty_pred(
            json!({ "stat": "power", "operator": "le", "operand": "fixed", "value": 2 }),
            json!([]),
        );
        assert!(lower_combat_restriction(&ctx, &mixed_blocker_restriction).is_err());
    }

    #[test]
    fn lowers_maximum_blockers_to_block_cap() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let mut ability = static_ability(
            "oracle-1",
            TEMPLATE_MAX_BLOCKERS,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        ability.handlers[0]["fragment"]["value"]["mode"] = json!("maximum_option_uses");
        ability.handlers[0]["fragment"]["value"]["count"] = json!(1);

        assert!(lower_combat_restriction(&ctx_v5, &ability).is_err());
        match lower_combat_restriction(&ctx_v6, &ability)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockCap { maximum: 1 }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        ability.handlers[0]["fragment"]["value"]["count"] = json!(2);
        match lower_combat_restriction(&ctx_v6, &ability)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockCap { maximum: 2 }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        ability.handlers[0]["fragment"]["value"]["count"] = json!(0);
        assert!(lower_combat_restriction(&ctx_v6, &ability).is_err());
    }

    #[test]
    fn lowers_blocker_filter_evasion_to_cant_be_blocked_by() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let mut subject = empty_pred(json!(null), json!([]));
        subject["colors_any"] = json!(["G"]);
        subject["subtypes_any"] = json!(["Wall"]);
        let ability = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_FILTER_EVASION,
            "block",
            "source_option",
            subject,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );

        assert!(lower_combat_restriction(&ctx_v5, &ability).is_err());
        match lower_combat_restriction(&ctx_v6, &ability)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            colors_any: vec![ManaColor::Green],
                            subtypes_any: vec!["wall".into()],
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut stat_subject = empty_pred(
            json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 3 }),
            json!([]),
        );
        stat_subject["token"] = json!(true);
        let stat_ability = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_FILTER_EVASION,
            "block",
            "source_option",
            stat_subject,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx_v6, &stat_ability)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            token: Some(true),
                            power: Some(PowerBound::AtLeast(3)),
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let empty_subject = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_FILTER_EVASION,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v6, &empty_subject).is_err());

        let via_tag = lower_declaration_restriction(
            &json!({
                "kind": "cant_be_blocked_by",
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "any",
                    "types_all": ["creature"],
                    "subtypes_any": ["wall"]
                }
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            via_tag,
            DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    subtypes_any: vec!["wall".into()],
                    ..battlefield_creature_predicate()
                },
            }
        );
    }

    fn requirement_ability(
        oracle_id: &str,
        template_id: &str,
        handlers: Vec<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        let mut ability = static_ability(
            oracle_id,
            template_id,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        ability.coverage = coverage.iter().map(|s| (*s).to_string()).collect();
        ability.handlers = handlers;
        ability
    }

    #[test]
    fn lowers_declaration_requirement_variants_including_all_able_blockers() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let attack_each = requirement_ability(
            "oracle-1",
            TEMPLATE_ATTACK_EACH_COMBAT,
            vec![json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "attack",
                        "kind": "attack_each_combat",
                        "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                    }
                }
            })],
            COVERAGE_ATTACK,
        );
        assert!(lower_combat_restriction(&ctx_v5, &attack_each).is_err());
        match lower_combat_restriction(&ctx_v6, &attack_each)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::AttackEachCombatIfAble]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let must_be_blocked = requirement_ability(
            "oracle-1",
            TEMPLATE_MUST_BE_BLOCKED,
            vec![json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "block",
                        "kind": "must_be_blocked",
                        "template_id": TEMPLATE_MUST_BE_BLOCKED,
                    }
                }
            })],
            COVERAGE_BLOCK,
        );
        match lower_combat_restriction(&ctx_v6, &must_be_blocked)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedIfAble]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let block_each = requirement_ability(
            "oracle-1",
            TEMPLATE_BLOCK_EACH_COMBAT,
            vec![json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "block",
                        "kind": "block_each_combat",
                        "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                    }
                }
            })],
            COVERAGE_BLOCK,
        );
        match lower_combat_restriction(&ctx_v6, &block_each)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockEachCombatIfAble]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let compound = requirement_ability(
            "oracle-1",
            TEMPLATE_COMPOUND_FRAGMENTS,
            vec![
                json!({
                    "handler_id": HANDLER_REQUIREMENT,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_requirement",
                        "value": {
                            "declaration": "attack",
                            "kind": "attack_each_combat",
                            "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                        }
                    }
                }),
                json!({
                    "handler_id": HANDLER_REQUIREMENT,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_requirement",
                        "value": {
                            "declaration": "block",
                            "kind": "block_each_combat",
                            "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                        }
                    }
                }),
            ],
            COVERAGE_PARTICIPATION,
        );
        match lower_combat_restriction(&ctx_v6, &compound)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::AttackEachCombatIfAble,
                        DeclarationRestriction::BlockEachCombatIfAble,
                    ]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let all_able = requirement_ability(
            "oracle-1",
            TEMPLATE_ALL_ABLE_BLOCKERS,
            vec![json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "block",
                        "kind": "all_able_blockers",
                        "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
                    }
                }
            })],
            COVERAGE_BLOCK,
        );
        assert!(lower_combat_restriction(&ctx_v5, &all_able).is_err());
        match lower_combat_restriction(&ctx_v6, &all_able)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
        for bad_value in [
            json!({
                "declaration": "attack",
                "kind": "all_able_blockers",
                "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
            }),
            json!({
                "declaration": "block",
                "kind": "must_be_blocked",
                "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
            }),
            json!({
                "declaration": "block",
                "kind": "all_able_blockers",
                "template_id": TEMPLATE_MUST_BE_BLOCKED,
            }),
            json!({
                "declaration": "block",
                "kind": "all_able_blockers",
                "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
                "scope": "attached",
            }),
        ] {
            let bad = requirement_ability(
                "oracle-1",
                TEMPLATE_ALL_ABLE_BLOCKERS,
                vec![json!({
                    "handler_id": HANDLER_REQUIREMENT,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_requirement",
                        "value": bad_value,
                    }
                })],
                COVERAGE_BLOCK,
            );
            assert!(lower_combat_restriction(&ctx_v6, &bad).is_err());
        }

        for (tag, expected) in [
            (
                "attack_each_combat_if_able",
                DeclarationRestriction::AttackEachCombatIfAble,
            ),
            (
                "attack_each_combat_this_turn",
                DeclarationRestriction::AttackEachCombatIfAble,
            ),
            (
                "block_each_combat_if_able",
                DeclarationRestriction::BlockEachCombatIfAble,
            ),
            (
                "must_be_blocked_if_able",
                DeclarationRestriction::MustBeBlockedIfAble,
            ),
            (
                "be_blocked_this_turn",
                DeclarationRestriction::MustBeBlockedIfAble,
            ),
        ] {
            assert_eq!(
                lower_declaration_restriction(&json!(tag), 6).unwrap(),
                expected
            );
            assert!(lower_declaration_restriction(&json!(tag), 5).is_err());
        }
    }

    #[test]
    fn lowers_w7r_color_subtype_power_floor_allowed_and_attack_block_prohibition() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // 1. intrinsic-blocker-color-evasion-v1 -> CantBeBlockedByColor
        let mut color_subj = empty_pred(json!(null), json!([]));
        color_subj["colors_any"] = json!(["W"]);
        let color_evasion = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_COLOR_EVASION,
            "block",
            "source_option",
            color_subj,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v5, &color_evasion).is_err());
        match lower_combat_restriction(&ctx_v6, &color_evasion)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedByColor {
                        color: ManaColor::White
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // 2. intrinsic-blocker-subtype-evasion-v1 -> CantBeBlockedBy (rejects "Token")
        let mut sub_subj = empty_pred(json!(null), json!([]));
        sub_subj["subtypes_any"] = json!(["Wall"]);
        let sub_evasion = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_SUBTYPE_EVASION,
            "block",
            "source_option",
            sub_subj,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx_v6, &sub_evasion)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            subtypes_any: vec!["wall".into()],
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut token_subj = empty_pred(json!(null), json!([]));
        token_subj["subtypes_any"] = json!(["Token"]);
        let token_evasion = static_ability(
            "oracle-1",
            TEMPLATE_BLOCKER_SUBTYPE_EVASION,
            "block",
            "source_option",
            token_subj,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &token_evasion).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate { token: Some(true), ..battlefield_creature_predicate() }
                }]
        ));
        let mut mixed = token_evasion;
        mixed.handlers[0]["fragment"]["value"]["subject"]["subtypes_any"] = json!(["Token", "Wall"]);
        assert!(lower_combat_restriction(&ctx_v6, &mixed).is_err());

        // 3. intrinsic-blocker-stat-evasion-v1 power >= N -> CantBeBlockedBy (toughness fails closed)
        let power_floor = static_ability(
            "oracle-1",
            TEMPLATE_POWER_EVASION,
            "block",
            "source_option",
            empty_pred(
                json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 3 }),
                json!([]),
            ),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v5, &power_floor).is_err());
        match lower_combat_restriction(&ctx_v6, &power_floor)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            power: Some(PowerBound::AtLeast(3)),
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut toughness_floor = static_ability(
            "oracle-1",
            TEMPLATE_POWER_EVASION,
            "block",
            "source_option",
            empty_pred(
                json!({ "stat": "toughness", "operator": "ge", "operand": "fixed", "value": 3 }),
                json!([]),
            ),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx_v6, &toughness_floor).unwrap()
        else {
            panic!("expected the blocker toughness floor");
        };
        assert_eq!(
            modifier.declaration_rules,
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    toughness: Some(ToughnessBound::AtLeast(3)),
                    ..battlefield_creature_predicate()
                },
            }],
        );
        toughness_floor.handlers[0]["fragment"]["value"]["subject"]["stat"]["operator"] = json!("eq");
        assert!(lower_combat_restriction(&ctx_v6, &toughness_floor).is_err());

        // 4. intrinsic-allowed-blocker-filter-v1 keywords_none / colors_none -> CantBeBlockedBy
        let mut kw_none_subj = empty_pred(json!(null), json!(["Flying", "Reach"]));
        kw_none_subj["subtypes_none"] = json!([]);
        let kw_none = static_ability(
            "oracle-1",
            TEMPLATE_ALLOWED_BLOCKER_FILTER,
            "block",
            "source_option",
            kw_none_subj,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx_v6, &kw_none)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            keywords_none: vec![Keyword::Flying, Keyword::Reach],
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut color_none_subj = empty_pred(json!(null), json!([]));
        color_none_subj["colors_none"] = json!(["B"]);
        let color_none = static_ability(
            "oracle-1",
            TEMPLATE_ALLOWED_BLOCKER_FILTER,
            "block",
            "source_option",
            color_none_subj,
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        match lower_combat_restriction(&ctx_v6, &color_none)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            colors_none: vec![ManaColor::Black],
                            ..battlefield_creature_predicate()
                        },
                    }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // 5. intrinsic-attack-block-prohibition-v1 self -> [CantAttack, CantBlock]; attached rejects
        let mut both_prohibit = static_ability(
            "oracle-1",
            TEMPLATE_ATTACK_BLOCK_PROHIBITION,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        both_prohibit.coverage = COVERAGE_PARTICIPATION
            .iter()
            .map(|s| (*s).to_string())
            .collect();
        both_prohibit.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
        assert!(lower_combat_restriction(&ctx_v5, &both_prohibit).is_err());
        match lower_combat_restriction(&ctx_v6, &both_prohibit)
            .unwrap()
            .unwrap()
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantAttack,
                        DeclarationRestriction::CantBlock,
                    ]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let mut attached_prohibit = both_prohibit;
        attached_prohibit.handlers[0]["fragment"]["value"]["scope"] = json!("attached");
        assert!(lower_combat_restriction(&ctx_v6, &attached_prohibit).is_err());

        // 6. Sphere of Safety empty mana map with enchantment scaling succeeds; unscaled empty fails
        assert_eq!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": true,
                "mana": {},
                "mana_calculation": "source_controller_enchantment_count",
                "printed_cost": "{x}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-enchantment-count-attack-tax-v1",
            }))
            .unwrap(),
            (AttackTaxScope::PlayerOrPlaneswalker, None, true)
        );
        assert!(
            lower_attack_tax_spec(&json!({
                "declarations": ["attack"],
                "includes_planeswalkers": false,
                "mana": {},
                "scope": "source_controller",
                "source_condition": null,
            }))
            .is_err()
        );
    }

    #[test]
    fn lowers_wave7ab_power_less_and_minimum_blockers() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // 1. Wandering Wolf / source-power-evasion-v1 -> CantBeBlockedByPowerLess
        let power_less = static_ability(
            "oracle-1",
            TEMPLATE_SOURCE_POWER_EVASION,
            "block",
            "source_option",
            empty_pred(
                json!({ "stat": "power", "operator": "lt", "operand": "source", "value": null }),
                json!([]),
            ),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        assert!(lower_combat_restriction(&ctx_v5, &power_less).is_err());
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &power_less).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerLess]
        ));

        // intrinsic-source-stat-evasion-v1 with lt also lowers to CantBeBlockedByPowerLess
        let mut intrinsic_lt = power_less.clone();
        intrinsic_lt.provenance["template_id"] = json!(TEMPLATE_SOURCE_STAT_EVASION);
        intrinsic_lt.handlers[0]["fragment"]["value"]["template_id"] =
            json!(TEMPLATE_SOURCE_STAT_EVASION);
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &intrinsic_lt).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerLess]
        ));

        // The global form binds the grant's source, rather than each attacker's power.
        let mut global_power_less = power_less;
        global_power_less.handlers[0]["fragment"]["value"]["template_id"] =
            json!("source-power-controller-block-prohibition-v1");
        global_power_less.handlers[0]["fragment"]["value"]["scope"] = json!("global");
        global_power_less.provenance["template_id"] = json!("source-power-controller-block-prohibition-v1");
        assert!(lower_combat_restriction(&ctx_v6, &global_power_less).is_err());
        global_power_less.handlers[0]["fragment"]["value"]["option_relation"] = json!("source_controller");
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &global_power_less).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower]
        ));

        // String tag lowering + v5 reject
        assert_eq!(
            lower_declaration_restriction(&json!("cant_be_blocked_by_power_less"), 6).unwrap(),
            DeclarationRestriction::CantBeBlockedByPowerLess
        );
        assert!(lower_declaration_restriction(&json!("cant_be_blocked_by_power_less"), 5).is_err());

        // 2. intrinsic-minimum-blockers-v1 (count=3, count=6) -> MinimumBlockers
        let mut min3 = static_ability(
            "oracle-1",
            TEMPLATE_MINIMUM_BLOCKERS,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!(null),
            true,
        );
        min3.handlers[0]["fragment"]["value"]["mode"] = json!("minimum_option_uses");
        min3.handlers[0]["fragment"]["value"]["count"] = json!(3);
        assert!(lower_combat_restriction(&ctx_v5, &min3).is_err());
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &min3).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == vec![DeclarationRestriction::MinimumBlockers { minimum: 3 }]
        ));

        let mut min6 = min3.clone();
        min6.handlers[0]["fragment"]["value"]["count"] = json!(6);
        assert!(matches!(
            lower_combat_restriction(&ctx_v6, &min6).unwrap().unwrap(),
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.declaration_rules == vec![DeclarationRestriction::MinimumBlockers { minimum: 6 }]
        ));

        // Adjacent rejects: count=1, count=0, filtered subject
        let mut min1 = min3.clone();
        min1.handlers[0]["fragment"]["value"]["count"] = json!(1);
        assert!(lower_combat_restriction(&ctx_v6, &min1).is_err());
        let mut min0 = min3.clone();
        min0.handlers[0]["fragment"]["value"]["count"] = json!(0);
        assert!(lower_combat_restriction(&ctx_v6, &min0).is_err());
        let mut filtered = min3;
        filtered.handlers[0]["fragment"]["value"]["subject"]["colors_any"] = json!(["G"]);
        assert!(lower_combat_restriction(&ctx_v6, &filtered).is_err());
    }

    #[test]
    fn lowers_wave8_temporary_declaration_requirements() {
        assert_eq!(
            lower_declaration_restriction(&json!("block_this_turn"), 6).unwrap(),
            DeclarationRestriction::BlockEachCombatIfAble
        );
        assert!(lower_declaration_restriction(&json!("block_this_turn"), 5).is_err());

        assert_eq!(
            lower_declaration_restriction(
                &json!("source_must_be_blocked_each_combat_this_turn"),
                6
            )
            .unwrap(),
            DeclarationRestriction::MustBeBlockedIfAble
        );
        assert!(
            lower_declaration_restriction(
                &json!("source_must_be_blocked_each_combat_this_turn"),
                5
            )
            .is_err()
        );

        assert_eq!(
            lower_declaration_restriction(
                &json!({ "kind": "all_able_blockers", "schema_version": 1 }),
                6
            )
            .unwrap(),
            DeclarationRestriction::MustBeBlockedByAllIfAble
        );
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "all_able_blockers", "schema_version": 1 }),
                5
            )
            .is_err()
        );
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "all_able_blockers", "schema_version": 2 }),
                6
            )
            .is_err()
        );
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "all_able_blockers", "schema_version": 1, "extra": true }),
                6
            )
            .is_err()
        );

        for ver in 1..=3 {
            assert_eq!(
                lower_declaration_restriction(
                    &json!({ "kind": "attack_each_combat_this_turn", "schema_version": ver }),
                    6
                )
                .unwrap(),
                DeclarationRestriction::AttackEachCombatIfAble
            );
        }
        // v4 ("attacks you this turn if able", Alluring Siren) must stay fail-closed.
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 4 }),
                6
            )
            .is_err()
        );
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 1 }),
                5
            )
            .is_err()
        );
        assert!(
            lower_declaration_restriction(
                &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 1, "extra": 1 }),
                6
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_multi_handler_compound_declaration_without_provenance_template_id() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);

        // Marang River Prowler / Changeling Outcast / Tormented Soul shape:
        // two handlers with no provenance template_id.
        let unblockable_cant_block = AbilityIR {
            key: "oracle-1:static:front:n1".into(),
            face_id: Some("front".into()),
            event: EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
            capability_dependencies: vec![CAPABILITY.into()],
            provenance: json!({}),
            handlers: vec![
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": TEMPLATE_BLOCK_PROHIBITION,
                            "scope": "self",
                            "mode": "prohibit",
                            "count": 0,
                            "declarations": ["block"],
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                        }
                    }
                }),
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": TEMPLATE_UNBLOCKABLE,
                            "scope": "source_option",
                            "mode": "prohibit",
                            "count": 0,
                            "declarations": ["block"],
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                        }
                    }
                }),
            ],
            ..AbilityIR::default()
        };
        match lower_combat_restriction(&ctx, &unblockable_cant_block).unwrap() {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantBlock,
                        DeclarationRestriction::CantBeBlocked,
                    ]
                );
            }
            other => panic!("unexpected compound lowering: {other:?}"),
        }

        // Khârn the Betrayer / Iron Golem / Relentless Raptor shape.
        let attack_and_block = AbilityIR {
            key: "oracle-1:static:front:n2".into(),
            face_id: Some("front".into()),
            event: EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: COVERAGE_PARTICIPATION
                .iter()
                .map(|s| (*s).to_string())
                .collect(),
            capability_dependencies: vec![CAPABILITY.into()],
            provenance: json!({}),
            handlers: vec![
                json!({
                    "handler_id": HANDLER_REQUIREMENT,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_requirement",
                        "value": {
                            "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                            "declaration": "attack",
                            "kind": "attack_each_combat",
                        }
                    }
                }),
                json!({
                    "handler_id": HANDLER_REQUIREMENT,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_requirement",
                        "value": {
                            "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                            "declaration": "block",
                            "kind": "block_each_combat",
                        }
                    }
                }),
            ],
            ..AbilityIR::default()
        };
        match lower_combat_restriction(&ctx, &attack_and_block).unwrap() {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::AttackEachCombatIfAble,
                        DeclarationRestriction::BlockEachCombatIfAble,
                    ]
                );
            }
            other => panic!("unexpected compound requirement lowering: {other:?}"),
        }

        // Tetsuko Umezawa global template must stay fail-closed.
        let unsupported = AbilityIR {
            key: "oracle-1:static:front:n3".into(),
            face_id: Some("front".into()),
            event: EVENT.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
            capability_dependencies: vec![CAPABILITY.into()],
            provenance: json!({}),
            handlers: vec![
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": "controller-stat-unblockable-v1",
                            "scope": "global",
                            "mode": "prohibit",
                            "count": 0,
                            "declarations": ["block"],
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                        }
                    }
                }),
                json!({
                    "handler_id": HANDLER,
                    "schema_version": 1,
                    "event": EVENT,
                    "fragment": {
                        "kind": "declaration_restriction",
                        "value": {
                            "template_id": "controller-stat-unblockable-v1",
                            "scope": "global",
                            "mode": "prohibit",
                            "count": 0,
                            "declarations": ["block"],
                            "condition": null,
                            "applies_when_condition": true,
                            "option_relation": null,
                            "includes_planeswalkers": false,
                            "subject": empty_pred(json!(null), json!([])),
                            "opposing": empty_pred(json!(null), json!([])),
                            "matching": empty_pred(json!(null), json!([])),
                        }
                    }
                }),
            ],
            ..AbilityIR::default()
        };
        assert!(lower_combat_restriction(&ctx, &unsupported).is_err());
    }

    #[test]
    fn lowers_controller_battlefield_block_unless_and_block_if() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);

        let pred_with = |overrides: &[(&str, Value)]| {
            let mut p = empty_pred(json!(null), json!([]));
            let obj = p.as_object_mut().unwrap();
            for (k, v) in overrides {
                obj.insert((*k).to_string(), v.clone());
            }
            p
        };

        // Mindless Null: can't block unless you control a Vampire.
        let mindless = static_ability(
            "oracle-1",
            TEMPLATE_CONTROLLER_BLOCK_UNLESS,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "source_controller",
                "exclude_source": false,
                "minimum": 1,
                "maximum": null,
                "compare_player": null,
                "predicates_any": [pred_with(&[("subtypes_any", json!(["Vampire"]))])]
            }),
            false,
        );
        match lower_combat_restriction(&ctx, &mindless).unwrap() {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
                match modifier.condition {
                    Some(PublicCondition::QuantityAtMost { quantity, maximum }) => {
                        assert_eq!(maximum, 0);
                        assert!(!quantity.predicate.exclude_source);
                        assert_eq!(quantity.predicate.subtypes_any, vec!["vampire".to_string()]);
                    }
                    other => panic!("unexpected condition: {other:?}"),
                }
            }
            other => panic!("unexpected lowering: {other:?}"),
        }

        // Howlpack Wolf: multi-predicate Wolf/Werewolf + exclude_source.
        let howlpack = static_ability(
            "oracle-1",
            TEMPLATE_CONTROLLER_BLOCK_UNLESS,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "source_controller",
                "exclude_source": true,
                "minimum": 1,
                "maximum": null,
                "compare_player": null,
                "predicates_any": [
                    pred_with(&[("subtypes_any", json!(["Wolf"]))]),
                    pred_with(&[("subtypes_any", json!(["Werewolf"]))])
                ]
            }),
            false,
        );
        match lower_combat_restriction(&ctx, &howlpack).unwrap() {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
                match modifier.condition {
                    Some(PublicCondition::QuantityAtMost { quantity, maximum }) => {
                        assert_eq!(maximum, 0);
                        assert!(quantity.predicate.exclude_source);
                        assert_eq!(
                            quantity.predicate.subtypes_any,
                            vec!["wolf".to_string(), "werewolf".to_string()]
                        );
                    }
                    other => panic!("unexpected condition: {other:?}"),
                }
            }
            other => panic!("unexpected lowering: {other:?}"),
        }

        // Veteran Brawlers / Branded Brawlers: can't block if you control an untapped land.
        let brawlers = static_ability(
            "oracle-1",
            TEMPLATE_CONTROLLER_BLOCK_IF,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "source_controller",
                "exclude_source": false,
                "minimum": 1,
                "maximum": null,
                "compare_player": null,
                "predicates_any": [
                    pred_with(&[
                        ("types_any", json!(["Land"])),
                        ("tapped", json!(false)),
                    ])
                ]
            }),
            true,
        );
        match lower_combat_restriction(&ctx, &brawlers).unwrap() {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
                match modifier.condition {
                    Some(PublicCondition::QuantityAtLeast {
                        quantity, minimum, ..
                    }) => {
                        assert_eq!(minimum, 1);
                        assert_eq!(quantity.predicate.types_any, vec![CardType::Land]);
                        assert_eq!(quantity.predicate.tapped, Some(false));
                    }
                    other => panic!("unexpected condition: {other:?}"),
                }
            }
            other => panic!("unexpected lowering: {other:?}"),
        }

        // Mogg Toady / Monstrous Hound / Goblin Goon (compare_player != null) stay fail-closed.
        let compared = static_ability(
            "oracle-1",
            TEMPLATE_CONTROLLER_BLOCK_UNLESS,
            "block",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "source_controller",
                "exclude_source": false,
                "minimum": 1,
                "maximum": null,
                "compare_player": "defending_player",
                "predicates_any": [pred_with(&[("types_any", json!(["Creature"]))])]
            }),
            false,
        );
        assert!(lower_combat_restriction(&ctx, &compared).is_err());
    }

    #[test]
    fn validates_source_block_pair_shape_and_v6_gate() {
        let prohibition = json!({ "schema_version": 1, "kind": "source_block_pair" });
        let requirement = json!({ "schema_version": 2, "kind": "source_block_pair", "required": true });

        // v6 gate: schema version < 6 rejects both roles explicitly.
        for spec in [&prohibition, &requirement] {
            let err = lower_declaration_restriction(spec, 5)
                .expect_err("source_block_pair must require schema version 6");
            assert!(
                err.to_string().contains("schema version 6"),
                "unexpected v5 error: {err}"
            );
        }

        for (spec, required) in [(&prohibition, false), (&requirement, true)] {
            assert_eq!(
                lower_declaration_restriction(spec, 6).unwrap(),
                DeclarationRestriction::SourceBlockPair { required }
            );
        }

        // Adjacent allowed block restrictions remain unaffected.
        assert_eq!(
            lower_declaration_restriction(&json!("cant_block"), 6).unwrap(),
            DeclarationRestriction::CantBlock
        );
        assert_eq!(
            lower_declaration_restriction(&json!("block_this_turn"), 6).unwrap(),
            DeclarationRestriction::BlockEachCombatIfAble
        );
        assert_eq!(
            lower_declaration_restriction(&json!("be_blocked_this_turn"), 6).unwrap(),
            DeclarationRestriction::MustBeBlockedIfAble
        );

        // Malformed shapes reject strictly.
        let malformed = [
            json!({ "schema_version": 1, "kind": "source_block_pair", "required": false }),
            json!({ "schema_version": 1, "kind": "source_block_pair", "required": true }),
            json!({ "schema_version": 2, "kind": "source_block_pair" }),
            json!({ "schema_version": 2, "kind": "source_block_pair", "required": false }),
            json!({ "schema_version": 2, "kind": "source_block_pair", "required": 1 }),
            json!({ "schema_version": 3, "kind": "source_block_pair", "required": true }),
            json!({ "schema_version": 1, "kind": "source_block_pair", "extra": true }),
        ];
        for bad in malformed {
            let err = lower_declaration_restriction(&bad, 6)
                .expect_err("malformed source_block_pair must reject");
            assert!(
                !err.to_string().contains("runtime declaration rule"),
                "malformed shape bypassed schema check for {bad}: {err}"
            );
        }
    }

    #[test]
    fn lowers_public_state_attack_block_if_and_unless() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let make_ab = |template: &str, applies_when: bool, condition: Value| {
            let mut ability = static_ability(
                "oracle-1",
                template,
                "attack",
                "self",
                empty_pred(json!(null), json!([])),
                empty_pred(json!(null), json!([])),
                condition,
                applies_when,
            );
            ability.coverage = COVERAGE_PARTICIPATION.iter().map(|s| (*s).to_string()).collect();
            ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
            ability
        };

        // Wirecat: attack/block prohibited if an enchantment is on the battlefield.
        let wirecat = make_ab(
            TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF,
            true,
            json!({
                "kind": "query_count_at_least",
                "amount": 1,
                "counter_name": null,
                "predicate": null,
                "quantity": {
                    "scope": "all_zones",
                    "exclude_source": false,
                    "exclude_attached_object": false,
                    "counter_name": null,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": ["enchantment"],
                        "types_any": [],
                        "subtypes_all": []
                    }
                }
            }),
        );
        assert!(lower_combat_restriction(&ctx_v5, &wirecat).is_err());
        match lower_combat_restriction(&ctx_v6, &wirecat).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantAttack,
                        DeclarationRestriction::CantBlock,
                    ]
                );
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast { minimum: 1, .. })
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Oketra the True: unless you control >= 3 other creatures.
        let oketra = make_ab(
            TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
            false,
            json!({
                "kind": "query_count_at_least",
                "amount": 3,
                "counter_name": null,
                "predicate": null,
                "quantity": {
                    "scope": "controller_zone",
                    "exclude_source": true,
                    "exclude_attached_object": false,
                    "counter_name": null,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "types_any": [],
                        "subtypes_all": []
                    }
                }
            }),
        );
        match lower_combat_restriction(&ctx_v6, &oketra).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CantAttack,
                        DeclarationRestriction::CantBlock,
                    ]
                );
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtMost { maximum: 2, .. })
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Hazoret the Fervent: unless hand count <= 1 (prohibited when hand >= 2).
        let hazoret = make_ab(
            TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
            false,
            json!({
                "kind": "controller_hand_count_at_most",
                "amount": 1,
                "counter_name": null
            }),
        );
        match lower_combat_restriction(&ctx_v6, &hazoret).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast {
                        minimum: 2,
                        ref quantity,
                        ..
                    }) if quantity.domain == QueryDomain::ControllerHandCount
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Slumbering Dragon: unless 5+ +1/+1 counters (prohibited when <= 4).
        let dragon = make_ab(
            TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
            false,
            json!({
                "kind": "source_counter_at_least",
                "amount": 5,
                "counter_name": "+1/+1"
            }),
        );
        match lower_combat_restriction(&ctx_v6, &dragon).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtMost {
                        maximum: 4,
                        ref quantity,
                    }) if matches!(quantity.domain, QueryDomain::SourceCounter { counter: CounterKind::PlusOnePlusOne })
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Relic Golem (opponent_zones graveyard) must stay rejected (multiplayer max semantics).
        let relic_golem = make_ab(
            TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
            false,
            json!({
                "kind": "query_count_at_least",
                "amount": 8,
                "counter_name": null,
                "predicate": null,
                "quantity": {
                    "scope": "opponent_zones",
                    "exclude_source": false,
                    "exclude_attached_object": false,
                    "counter_name": null,
                    "query": {
                        "zones": ["graveyard"],
                        "types_all": [],
                        "types_any": [],
                        "subtypes_all": []
                    }
                }
            }),
        );
        assert!(lower_combat_restriction(&ctx_v6, &relic_golem).is_err());
    }

    #[test]
    fn conditional_evasion_checks_defender_and_live_controller_predicates() {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        let older = LoweringContext::new(&record, &program, 5);
        let make = |template: &str, cond: Value| static_ability(
            "oracle-1", template, "block", "source_option",
            empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])), cond, true,
        );
        for (name, kind, tapped) in [
            ("Artifact", CardType::Artifact, None),
            ("Enchantment", CardType::Enchantment, None),
            ("Land", CardType::Land, Some(false)),
        ] {
            let mut filter = empty_pred(Value::Null, json!([]));
            filter["types_any"] = json!([name]);
            filter["tapped"] = json!(tapped);
            let cond = json!({
                "kind":"battlefield_count", "player":"defending_player", "minimum":1,
                "maximum":null, "exclude_source":false, "compare_player":null, "predicates_any":[filter]
            });
            let ab = make(TEMPLATE_DEFENDER_EVASION, cond.clone());
            let Some(AbilityKind::QualifiedContinuous { modifier }) =
                lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("missing rule") };
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![kind], tapped, ..ObjectPredicate::default()
                }],
                minimum: 1, blocker_filter: None,
            }]);
            assert!(lower_combat_restriction(&older, &ab).is_err());
            for (field, replacement) in [("player", json!("opponent")), ("minimum", json!(2)), ("extra", json!(false))] {
                let mut wrong = cond.clone();
                wrong[field] = replacement;
                assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_DEFENDER_EVASION, wrong)).is_err());
            }
            let mut wrong = cond;
            wrong["predicates_any"][0]["tapped"] = json!(true);
            assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_DEFENDER_EVASION, wrong)).is_err());
        }
        for (cond, minimum) in [
            (json!({"amount":2,"counter_name":null,"kind":"controller_draw_count_at_least","schema_version":1}), 2),
            (json!({"amount":1,"counter_name":null,"kind":"controller_instant_sorcery_cast_count_at_least","schema_version":1}), 1),
            (json!({
                "amount": 7,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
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
                        "token": false,
                        "types_all": [],
                        "types_any": [],
                        "zones": [
                            "graveyard"
                        ]
                    },
                    "reduction": "object_count",
                    "schema_version": 2,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }), 7),
            (json!({
                "amount": null,
                "counter_name": null,
                "kind": "source_matches_query",
                "predicate": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": {
                        "attacking": null,
                        "blocking": null,
                        "counter_name": null,
                        "enchanted": true,
                        "entered_this_turn": false,
                        "equipped": null,
                        "minimum_counter_count": null,
                        "modified": null,
                        "monstrous": null,
                        "tapped": null
                    },
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "quantity": null,
                "schema_version": 2
            }), 0),
        ] {
            let ab = make(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS, cond.clone());
            let Some(AbilityKind::QualifiedContinuous { modifier }) =
                lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("missing rule") };
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlocked]);
            match modifier.condition.unwrap() {
                PublicCondition::QuantityAtLeast { minimum: n, quantity, .. } => {
                    assert_eq!(minimum, n);
                    match minimum {
                        2 => assert!(matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::CardsDrawn { scope: ZoneScope::Controller }))),
                        1 => assert!(matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast { scope: ZoneScope::Controller }))),
                        7 => {
                            assert_eq!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller });
                            assert_eq!(quantity.predicate.token, Some(false));
                        }
                        _ => panic!("unexpected threshold"),
                    }
                }
                PublicCondition::ObjectMatches { predicate, .. } if minimum == 0 => {
                    assert_eq!(predicate.state_predicate.unwrap().enchanted, Some(true));
                }
                _ => panic!("unexpected condition"),
            }
            assert!(lower_combat_restriction(&older, &ab).is_err());
            let mut wrong = cond;
            wrong["amount"] = json!(3);
            assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS, wrong)).is_err());
        }
    }

    #[test]
    fn lowers_public_state_evasion_if_supported_conditions() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let make_evasion = |condition: Value| {
            static_ability(
                "oracle-1",
                TEMPLATE_PUBLIC_STATE_EVASION_IF,
                "block",
                "source_option",
                empty_pred(json!(null), json!([])),
                empty_pred(json!(null), json!([])),
                condition,
                true,
            )
        };

        // Illvoi Infiltrator: 2+ spells cast this turn.
        let illvoi = make_evasion(json!({
            "kind": "controller_spell_cast_count_at_least",
            "amount": 2,
            "counter_name": null
        }));
        assert!(lower_combat_restriction(&ctx_v5, &illvoi).is_err());
        match lower_combat_restriction(&ctx_v6, &illvoi).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlocked]);
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast {
                        minimum: 2,
                        ref quantity,
                        ..
                    }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::SpellsCast { scope: ZoneScope::Controller }))
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Nimble Brigand: committed a crime this turn.
        let brigand = make_evasion(json!({
            "kind": "public_fact_at_least",
            "fact": "controller_committed_crime_this_turn",
            "fact_parameter": null,
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null
        }));
        match lower_combat_restriction(&ctx_v6, &brigand).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast {
                        minimum: 1,
                        ref quantity,
                        ..
                    }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::CommittedCrime { scope: ZoneScope::Controller }))
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Fugitive Droid: artifact entered this turn.
        let droid = make_evasion(json!({
            "kind": "public_fact_at_least",
            "fact": "controller_artifacts_entered_this_turn",
            "fact_parameter": null,
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null
        }));
        match lower_combat_restriction(&ctx_v6, &droid).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast {
                        minimum: 1,
                        ref quantity,
                        ..
                    }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::PermanentsEntered { scope: ZoneScope::Controller, card_type: Some(CardType::Artifact), exclude_lands: false }))
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Geordi La Forge: control a Spacecraft.
        let geordi = make_evasion(json!({
            "kind": "query_count_at_least",
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": {
                "scope": "controller_zone",
                "exclude_source": false,
                "exclude_attached_object": false,
                "counter_name": null,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["artifact"],
                    "types_any": [],
                    "subtypes_all": ["spacecraft"]
                }
            }
        }));
        assert!(lower_combat_restriction(&ctx_v6, &geordi).is_ok());

        // Unknown fact must reject.
        let unknown = make_evasion(json!({
            "kind": "public_fact_at_least",
            "fact": "controller_unknown_fact",
            "fact_parameter": null,
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null
        }));
        assert!(lower_combat_restriction(&ctx_v6, &unknown).is_err());
    }

    #[test]
    fn defending_player_battlefield_attack_if_lowers_to_zero_max_bound() {
        let (record, program) = make_record();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let make_ability = |minimum: u32, maximum: Value, pred: Value| {
            static_ability(
                "oracle-1",
                TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF,
                "attack",
                "self",
                empty_pred(json!(null), json!([])),
                empty_pred(json!(null), json!([])),
                json!({
                    "kind": "battlefield_count",
                    "player": "defending_player",
                    "predicates_any": [pred],
                    "minimum": minimum,
                    "maximum": maximum,
                    "exclude_source": false,
                    "compare_player": null
                }),
                true,
            )
        };

        // Mogg Jailer: untapped creature with power <= 2.
        let mut jailer_pred = empty_pred(
            json!({"stat": "power", "operator": "le", "operand": "fixed", "value": 2}),
            json!([]),
        );
        jailer_pred["types_any"] = json!(["Creature"]);
        jailer_pred["tapped"] = json!(false);
        let jailer = make_ability(1, Value::Null, jailer_pred);
        match lower_combat_restriction(&ctx_v6, &jailer).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.declaration_rules.len(), 1);
                assert!(matches!(
                    &modifier.declaration_rules[0],
                    DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                        predicates_any,
                        minimum: 0,
                        maximum: Some(0),
                    } if predicates_any.len() == 1
                        && predicates_any[0].types_any == vec![CardType::Creature]
                        && predicates_any[0].tapped == Some(false)
                        && predicates_any[0].power == Some(PowerBound::AtMost(2))
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Veteran Brawlers / Branded Brawlers: untapped land.
        let mut land_pred = empty_pred(json!(null), json!([]));
        land_pred["types_any"] = json!(["Land"]);
        land_pred["tapped"] = json!(false);
        let brawlers = make_ability(1, Value::Null, land_pred.clone());
        assert!(lower_combat_restriction(&ctx_v6, &brawlers).is_ok());

        // Reject unsupported minimum > 1 or non-null maximum for attack-if inversion.
        assert!(lower_combat_restriction(&ctx_v6, &make_ability(2, Value::Null, land_pred.clone())).is_err());
        assert!(lower_combat_restriction(&ctx_v6, &make_ability(1, json!(1), land_pred)).is_err());
    }

    #[test]
    fn cast_creature_spell_attack_unless_lowers_to_turn_history_guard() {
        let (record, program) = make_record();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let make_ability = |fact: &str| {
            static_ability(
                "oracle-1",
                TEMPLATE_CAST_CREATURE_ATTACK_UNLESS,
                "attack",
                "self",
                empty_pred(json!(null), json!([])),
                empty_pred(json!(null), json!([])),
                json!({
                    "kind": "turn_history",
                    "fact": fact,
                    "player": "source_controller"
                }),
                false,
            )
        };

        let cohort = make_ability("cast_creature_spell");
        match lower_combat_restriction(&ctx_v6, &cohort).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantAttack]);
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtMost {
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                                scope: ZoneScope::Controller,
                            }),
                            ..
                        },
                        maximum: 0,
                    })
                ));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        // Fact mismatch must fail closed.
        assert!(lower_combat_restriction(&ctx_v6, &make_ability("cast_noncreature_spell")).is_err());
    }

    #[test]
    fn lowers_ignore_defender_permission_self_target_and_combined_stats() {
        let (record, program) = make_record();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let self_pure = json!({
            "card": "$source.zone_object",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 0,
            "schema_version": 3,
            "toughness": 0
        });
        assert_eq!(
            try_lower_ignore_defender_permission(&ctx_v6, &self_pure, &[])
                .unwrap()
                .unwrap(),
            vec![Operation::GrantSelfDeclarationRestriction {
                restriction: DeclarationRestriction::CanAttackWithDefender,
            }]
        );
        // Requires schema v6.
        assert!(try_lower_ignore_defender_permission(&ctx_v5, &self_pure, &[]).is_err());
        // Self permission must not carry targets.
        assert!(
            try_lower_ignore_defender_permission(
                &ctx_v6,
                &self_pure,
                &[TargetRequirement::Creature]
            )
            .is_err()
        );

        let target_pure = json!({
            "card": "$target.0",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 0,
            "schema_version": 3,
            "toughness": 0
        });
        let defender_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Defender],
                ..ObjectPredicate::default()
            },
        };
        assert_eq!(
            try_lower_ignore_defender_permission(&ctx_v6, &target_pure, &[defender_creature])
                .unwrap()
                .unwrap(),
            vec![Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::CanAttackWithDefender,
            }]
        );
        // Target permission without a target fails closed.
        assert!(try_lower_ignore_defender_permission(&ctx_v6, &target_pure, &[]).is_err());

        // Mobile Fort / Walking Wall shape: +3/-1 + ignore_defender.
        let self_pump = json!({
            "card": "$source.zone_object",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 3,
            "schema_version": 3,
            "toughness": -1
        });
        assert_eq!(
            try_lower_ignore_defender_permission(&ctx_v6, &self_pump, &[])
                .unwrap()
                .unwrap(),
            vec![
                Operation::ModifySource {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 3,
                        toughness: -1,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                Operation::GrantSelfDeclarationRestriction {
                    restriction: DeclarationRestriction::CanAttackWithDefender,
                },
            ]
        );

        // Roving Keep shape: +2/+0, Trample, ignore_defender (schema_version 13).
        let self_pump_kw = json!({
            "card": "$source.zone_object",
            "keywords": ["Trample"],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 2,
            "schema_version": 13,
            "toughness": 0
        });
        assert_eq!(
            try_lower_ignore_defender_permission(&ctx_v6, &self_pump_kw, &[])
                .unwrap()
                .unwrap(),
            vec![
                Operation::ModifySource {
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 0,
                        keywords: vec![Keyword::Trample],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                Operation::GrantSelfDeclarationRestriction {
                    restriction: DeclarationRestriction::CanAttackWithDefender,
                },
            ]
        );

        // Non-ignore_defender permission (e.g. Bill the Pony `use_toughness`) returns Ok(None).
        let use_toughness = json!({
            "card": "$target.0",
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "use_toughness",
            "schema_version": 5
        });
        assert_eq!(
            try_lower_ignore_defender_permission(&ctx_v6, &use_toughness, &[]).unwrap(),
            None
        );

        // Unknown extra field fails closed.
        let extra_field = json!({
            "card": "$source.zone_object",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 0,
            "schema_version": 3,
            "toughness": 0,
            "factor": 2
        });
        assert!(try_lower_ignore_defender_permission(&ctx_v6, &extra_field, &[]).is_err());

        // Unexpected node schema_version fails closed.
        let bad_version = json!({
            "card": "$source.zone_object",
            "keywords": [],
            "op": "apply_source_characteristics_until_end_of_turn",
            "permission": "ignore_defender",
            "power": 0,
            "schema_version": 9,
            "toughness": 0
        });
        assert!(try_lower_ignore_defender_permission(&ctx_v6, &bad_version, &[]).is_err());
    }
}
