//! Evasion, unblockability, block prohibition, participation, and predicate lowering.

use serde_json::{Map, Value};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u64, keyword_from_name, mana_color_from_symbol};
use np_card_program::artifacts::continuous::RecipientBinding;
use np_card_program::artifacts::object_predicate::{CombatStateFilter, ControllerRelation, ManaValueFilter, ObjectPredicate, ObjectStatePredicate, PowerBound, ToughnessBound};
use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition};
use np_card_program::artifacts::{AbilityKind, ManaColor};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::combat_spec::restrictions::BlockerRestriction;
use np_game_types::object::Zone;
use super::shared::*;

pub(super) fn lower_blocker_stat_evasion(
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

pub(super) fn lower_source_stat_evasion(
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

pub(super) fn lower_minimum_blockers(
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

pub(super) fn lower_block_prohibition(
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

pub(super) fn lower_stat_block_prohibition(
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

pub(super) fn lower_attacking_alone_evasion(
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

pub(super) fn lower_opponent_even_mana_value_block_prohibition(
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

pub(super) fn lower_unblockable(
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

pub(super) fn lower_attack_prohibition(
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

pub(super) fn lower_attack_block_prohibition(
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

pub(super) fn lower_participation_rule(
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

pub(super) fn lower_attack_not_alone(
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

pub(super) fn lower_block_not_alone(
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

pub(super) fn lower_attack_block_not_alone(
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

pub(super) fn lower_block_cap(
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

pub(super) fn lower_string_list(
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

pub(super) fn lower_declaration_object_predicate(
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

pub(super) fn lower_blocker_color_evasion(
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

pub(super) fn lower_blocker_subtype_evasion(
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

pub(super) fn lower_blocker_filter_evasion(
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

pub(super) fn lower_allowed_blocker_filter(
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

pub(super) fn lower_block_only_keyword(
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

pub(super) fn non_empty_declaration_predicate_keys(pred: &Map<String, Value>) -> Vec<&str> {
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

pub(super) fn negate_fixed_power_comparison(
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

pub(super) fn lower_fixed_power_block_prohibition(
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

pub(super) fn lower_color_block_prohibition(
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

pub(super) fn lower_block_filter_prohibition(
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
