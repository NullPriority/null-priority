//! Conditional, battlefield-count, public-state, and turn-history declaration rules.

use serde_json::{Map, Value};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_str, exact_u32, exact_u64, keyword_from_name, mana_color_from_symbol, require_keys};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_card_program::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, ObjectStatePredicate, PowerBound};
use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use np_card_program::artifacts::{AbilityKind, CardType, ManaColor};
use np_card_program::combat_spec::declaration::{ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion};
use np_game_types::object::Zone;
use super::declaration_restrictions_global;
use super::evasion_and_block::{lower_string_list, non_empty_declaration_predicate_keys};
use super::shared::*;

pub(super) fn lower_controller_participation(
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

pub(super) fn lower_defending_battlefield_attack_unless(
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

pub(super) fn lower_defending_battlefield_attack_condition(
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

pub(super) fn lower_global_keywordless_attack_prohibition(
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

pub(super) fn lower_opponent_goaded_block_prohibition(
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

pub(super) fn lower_global_source_controller_block(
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

pub(super) fn lower_controller_stat_vs_blocker_stat(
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

pub(super) fn lower_controller_stat_unblockable(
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

pub(super) fn lower_no_other_creature_evasion(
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

pub(super) fn lower_controlled_creature_died_attack_block_unless(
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

pub(super) fn lower_controller_creature_completed_attack(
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

pub(super) fn lower_controller_battlefield_declaration_condition(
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

pub(super) fn lower_controller_attack_unless(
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

pub(super) fn lower_public_state_attack_condition(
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

pub(super) fn lower_cast_noncreature_attack_unless(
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

pub(super) fn lower_cast_creature_attack_unless(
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

pub(super) fn lower_cast_spell_kind_attack_unless(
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

pub(super) fn lower_public_state_query_quantity(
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

pub(super) fn lower_public_state_attack_block_condition(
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

pub(super) fn lower_public_state_evasion_if(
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

pub(super) fn lower_defending_player_evasion(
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

pub(super) fn lower_defender_evasion(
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

pub(super) fn lower_public_state_evasion_as_long_as(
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
