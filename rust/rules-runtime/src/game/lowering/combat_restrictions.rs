//! Lower source-bound combat declaration restrictions and temporary blocker
//! predicates into `crate::game::combat::{restrictions, declaration_rules}` and
//! `AbilityKind::QualifiedContinuous`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, exact_u64, is_version_one, keyword_from_name, mana_color_from_symbol, require_keys,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate, lower_object_predicate_ext};
use crate::game::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, ObjectPredicate, ObjectStatePredicate, PowerBound,
};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::combat::restrictions::{AttackTaxScope, BlockerRestriction};
use crate::game::layers::Modifier;
use crate::game::state::Zone;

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
const TEMPLATE_ATTACK_NOT_ALONE: &str = "intrinsic-attack-not-alone-v1";
const TEMPLATE_BLOCK_PROHIBITION: &str = "intrinsic-block-prohibition-v1";
const TEMPLATE_BLOCK_ONLY_KEYWORD: &str = "intrinsic-block-only-keyword-v1";
const TEMPLATE_BLOCK_CAP: &str = "intrinsic-block-cap-v1";
const TEMPLATE_MAX_BLOCKERS: &str = "intrinsic-maximum-blockers-v1";
const TEMPLATE_ALLOWED_BLOCKER_FILTER: &str = "intrinsic-allowed-blocker-filter-v1";
const TEMPLATE_BLOCKER_FILTER_EVASION: &str = "intrinsic-blocker-filter-evasion-v1";
const TEMPLATE_BLOCKER_COLOR_EVASION: &str = "intrinsic-blocker-color-evasion-v1";
const TEMPLATE_BLOCKER_SUBTYPE_EVASION: &str = "intrinsic-blocker-subtype-evasion-v1";
const TEMPLATE_UNBLOCKABLE: &str = "intrinsic-unblockable-v1";
const TEMPLATE_COMPOUND_FRAGMENTS: &str = "intrinsic-compound-declaration-fragments-v1";
const TEMPLATE_ATTACK_EACH_COMBAT: &str = "intrinsic-attack-each-combat-if-able-v1";
const TEMPLATE_MUST_BE_BLOCKED: &str = "intrinsic-must-be-blocked-if-able-v1";
const TEMPLATE_ALL_ABLE_BLOCKERS: &str = "intrinsic-all-able-blockers-v1";
const TEMPLATE_BLOCK_EACH_COMBAT: &str = "intrinsic-block-each-combat-if-able-v1";
const TEMPLATE_CONTROLLER_PARTICIPATION: &str =
    "intrinsic-controller-battlefield-attack-block-unless-v1";
const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-battlefield-attack-unless-v1";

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
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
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
    let frag = require_keys(fragment, &["kind", "value"], "declaration restriction fragment")?;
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
) -> LoweringResult<(&Map<String, Value>, &Map<String, Value>, &Map<String, Value>)> {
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
    let operator = exact_str(stat.get("operator").unwrap_or(&Value::Null), "stat.operator")?;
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
    let prefix = format!("{}:static:front:n", ctx.record.oracle_id);
    let valid_key = ability
        .key
        .strip_prefix(&prefix)
        .is_some_and(is_valid_static_suffix)
        || (ability.resolved_face_id() == Some("front") && ability.key.contains(":static:"));
    let coverage: BTreeSet<&str> = ability.coverage.iter().map(String::as_str).collect();
    let expected_block: BTreeSet<&str> = COVERAGE_BLOCK.iter().copied().collect();
    let expected_attack: BTreeSet<&str> = COVERAGE_ATTACK.iter().copied().collect();
    let expected_participation: BTreeSet<&str> = COVERAGE_PARTICIPATION.iter().copied().collect();
    let expected_coverage = match ability.template_id() {
        Some(
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS
            | TEMPLATE_ATTACK_PROHIBITION
            | TEMPLATE_ATTACK_NOT_ALONE
            | TEMPLATE_ATTACK_EACH_COMBAT,
        ) => expected_attack,
        Some(TEMPLATE_CONTROLLER_PARTICIPATION | TEMPLATE_ATTACK_BLOCK_PROHIBITION) => {
            expected_participation
        }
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
        && ability.resolved_face_id() == Some("front")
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
        _ => Err(LoweringError::native(
            "only a source-bound blocker power ceiling is supported",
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
        .ok_or_else(|| {
            LoweringError::native("attack-block prohibition lacks declarations")
        })?;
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

fn lower_block_cap(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    mode: &str,
) -> LoweringResult<AbilityKind> {
    let count = exact_u64(val.get("count").unwrap_or(&Value::Null), "block_cap.count")?;
    let maximum = u16::try_from(count).map_err(|_| {
        LoweringError::native(format!("block cap count {count} exceeds u16 range"))
    })?;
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
        ctx.schema_version,
        DeclarationRestriction::BlockCap { maximum },
    )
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
        let s = exact_str(item, &format!("{label}.{key}"))?.trim().to_string();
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
        let ct = card_type_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("{label} unsupported type {raw:?}"))
        })?;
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
        let kw = keyword_from_name(&raw).ok_or_else(|| {
            LoweringError::native(format!("{label} unsupported keyword {raw:?}"))
        })?;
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
        || condition.get("exclude_source").and_then(Value::as_bool) != Some(true)
        || exact_u64(
            condition.get("minimum").unwrap_or(&Value::Null),
            "condition.minimum",
        )? != 1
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

fn validate_defending_battlefield_attack_unless(
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_expected_envelope(
        val,
        TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
        "self",
        "prohibit",
        0,
        "attack",
        false,
        false,
    ) {
        return Err(LoweringError::native(
            "unsupported defending-player battlefield attack-unless envelope",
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
    let condition = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("attack-unless condition must be an object"))?;
    if condition.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || condition.get("player").and_then(Value::as_str) != Some("defending_player")
    {
        return Err(LoweringError::native(
            "attack-unless requires a defending_player battlefield_count condition",
        ));
    }
    let predicates = condition
        .get("predicates_any")
        .and_then(Value::as_array)
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            LoweringError::native("attack-unless condition requires non-empty predicates_any")
        })?;
    let minimum = exact_u64(
        condition.get("minimum").unwrap_or(&Value::Null),
        "condition.minimum",
    )?;
    let _maximum = match condition.get("maximum") {
        None | Some(Value::Null) => None,
        Some(raw) => Some(exact_u64(raw, "condition.maximum")?),
    };
    Err(LoweringError::native(format!(
        "defending-player battlefield attack-unless ({} predicate(s), minimum={minimum}) requires DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {{ predicates_any, minimum, maximum }}",
        predicates.len()
    )))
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
            || map
                .get("includes_planeswalkers")
                .and_then(Value::as_bool)
                == Some(false)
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
            Some(u32::try_from(v).map_err(|_| {
                LoweringError::native("attack tax generic mana exceeds u32 range")
            })?)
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
                    LoweringError::native(
                        "attack tax mana.GENERIC must be a positive integer",
                    )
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
        Some(TEMPLATE_ATTACK_NOT_ALONE) => lower_attack_not_alone(ctx, val),
        Some(TEMPLATE_BLOCK_PROHIBITION) => lower_block_prohibition(ctx, val),
        Some(TEMPLATE_UNBLOCKABLE) => lower_unblockable(ctx, val),
        Some(TEMPLATE_BLOCK_ONLY_KEYWORD) => lower_block_only_keyword(ctx, val),
        Some(TEMPLATE_BLOCK_CAP) => {
            lower_block_cap(ctx, val, TEMPLATE_BLOCK_CAP, "maximum_total_selections")
        }
        Some(TEMPLATE_MAX_BLOCKERS) => {
            lower_block_cap(ctx, val, TEMPLATE_MAX_BLOCKERS, "maximum_option_uses")
        }
        Some(TEMPLATE_ALLOWED_BLOCKER_FILTER) => lower_allowed_blocker_filter(ctx, val),
        Some(TEMPLATE_BLOCKER_FILTER_EVASION) => lower_blocker_filter_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_COLOR_EVASION) => lower_blocker_color_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_SUBTYPE_EVASION) => lower_blocker_subtype_evasion(ctx, val),
        Some(TEMPLATE_CONTROLLER_PARTICIPATION) => lower_controller_participation(ctx, val),
        Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS) => {
            validate_defending_battlefield_attack_unless(val)
        }
        Some(other) => {
            if val.get("mode").and_then(Value::as_str) == Some("maximum_total_selections") {
                return lower_block_cap(ctx, val, other, "maximum_total_selections");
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
    let frag = require_keys(fragment, &["kind", "value"], "declaration requirement fragment")?;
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
                rules.extend(modifier.declaration_rules);
            }
            _ => {
                return Err(LoweringError::native(
                    "compound declaration restriction fragment must lower to self DeclarationRestriction rules",
                ));
            }
        }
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

    let is_compound = ability.template_id() == Some(TEMPLATE_COMPOUND_FRAGMENTS);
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
        (1, "subtype", true) => {
            let raw_subtype = exact_str(&spec["quality"], "restriction.quality")?;
            let subtype = raw_subtype.trim().to_lowercase();
            if subtype.is_empty() || subtype != raw_subtype {
                return Err(LoweringError::native(
                    "fixed blocker subtype must be canonical lowercase",
                ));
            }
            let allow = ObjectPredicate {
                subtypes_any: vec![subtype],
                ..battlefield_creature_predicate()
            };
            DeclarationRestriction::CantBeBlockedExcept { allow }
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

fn parse_allow_predicate(allow_val: &Value, schema_version: u16) -> LoweringResult<ObjectPredicate> {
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

    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration restriction must be a string or object"))?;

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
        let allow_val = map.get("allow").ok_or_else(|| {
            LoweringError::native("block_only requires an `allow` predicate")
        })?;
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
        let pred_val = map.get("predicate").ok_or_else(|| {
            LoweringError::native("cant_be_blocked_by requires a `predicate`")
        })?;
        let predicate = if is_native_object_predicate(pred_val) {
            serde_json::from_value::<ObjectPredicate>(pred_val.clone()).map_err(|err| {
                LoweringError::native(format!("invalid `predicate`: {err}"))
            })?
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

    let restriction: DeclarationRestriction = serde_json::from_value(raw.clone())
        .map_err(|err| LoweringError::native(format!("invalid declaration restriction: {err}")))?;
    validate_restriction(restriction, schema_version)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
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
            lower_combat_restriction(&ctx_v4, &power_cap).unwrap().unwrap(),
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
        match lower_combat_restriction(&ctx, &block_only).unwrap().unwrap() {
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
        assert!(
            err.message
                .contains("CantAttackUnlessDefendingPlayerControls")
        );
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
        assert!(lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 2 },
            "printed_cost": "{3}",
        }))
        .is_err());

        // Non-positive GENERIC mana must fail closed
        assert!(lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 0 },
            "printed_cost": "{0}",
        }))
        .is_err());

        // Norn's Annex: colored / phyrexian_life must fail closed
        assert!(lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "W": 1 },
            "phyrexian_life": 2,
            "printed_cost": "{W/P}",
            "source_condition": null,
        }))
        .is_err());

        // Mixed GENERIC + colored key must fail closed
        assert!(lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 1, "W": 1 },
            "printed_cost": "{1}{W}",
        }))
        .is_err());

        // Archangel of Tithes: source_untapped condition must fail closed
        assert!(lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "source_condition": "source_untapped",
        }))
        .is_err());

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
        assert!(lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_controller",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
        }))
        .is_err());
        assert!(lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_planeswalkers",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
        }))
        .is_err());

        // Non-attack declarations must fail closed
        assert!(lower_attack_tax_spec(&json!({
            "declarations": ["block"],
            "includes_planeswalkers": false,
            "mana": { "GENERIC": 2 },
            "printed_cost": "{2}",
            "scope": "source_controller",
            "source_condition": null,
        }))
        .is_err());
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
        match lower_combat_restriction(&ctx_v6, &ability).unwrap().unwrap() {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockCap { maximum: 1 }]
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        ability.handlers[0]["fragment"]["value"]["count"] = json!(2);
        match lower_combat_restriction(&ctx_v6, &ability).unwrap().unwrap() {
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
        match lower_combat_restriction(&ctx_v6, &ability).unwrap().unwrap() {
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
        assert!(lower_combat_restriction(&ctx_v6, &token_evasion).is_err());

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

        let toughness_floor = static_ability(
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
        match lower_combat_restriction(&ctx_v6, &kw_none).unwrap().unwrap() {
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
        both_prohibit.handlers[0]["fragment"]["value"]["declarations"] =
            json!(["attack", "block"]);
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
        assert!(lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "mana": {},
            "scope": "source_controller",
            "source_condition": null,
        }))
        .is_err());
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

        // Adjacent reject: global Champion of Lambholt template stays fail-closed
        let mut global_power_less = power_less;
        global_power_less.handlers[0]["fragment"]["value"]["template_id"] =
            json!("source-power-controller-block-prohibition-v1");
        global_power_less.handlers[0]["fragment"]["value"]["scope"] = json!("global");
        assert!(lower_combat_restriction(&ctx_v6, &global_power_less).is_err());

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
}
