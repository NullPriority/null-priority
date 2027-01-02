//! Public-state conditional, conditional grant v2, composite grant, and conditional group lowering.

use std::collections::BTreeSet;

use serde_json::Value;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64,
    is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{lower_modifier_keywords, lower_public_condition_ext};

use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::continuous::{QualifiedContinuousModifier, RecipientBinding};
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::quantity::{
    ConditionSubject, EffectiveStat, NumericComparison, PowerAggregateReduction, PublicCondition,
    QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
use np_game_types::object::Zone;

use crate::{ContinuousHooks,
    CAP_ATTACHED_FIXED, CAP_BLOCK_CAPACITY, CAP_COMPOSITE_GRANT, CAP_CONDITIONAL,
    CAP_CONDITIONAL_GRANT, CAP_CONDITIONAL_RECIPIENTS, CAP_DEFENDER_PERMISSION,
    CAP_FIXED_QUERY_GRANT, CAP_KEYWORD_GRANT, EVENT_EVALUATE, HANDLER_ANTHEM, HANDLER_ANTHEM_V1,
    HANDLER_ATTACHED, HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, HANDLER_BLOCK_CAPACITY_STATIC,
    HANDLER_BOUND_DECLARATION_RULES, HANDLER_COMMANDER_KEYWORD_GRANT, HANDLER_COMPOSITE_GRANT,
    HANDLER_CONDITIONAL, HANDLER_CONDITIONAL_V2, HANDLER_DECLARATION_COMPONENT,
    HANDLER_PUBLIC_STATE_KEYWORDS,
    HANDLER_DECLARATION_REQ_COMPONENT, HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
    HANDLER_DISJOINT_NEGATIVE_GRANT, HANDLER_FIXED_QUERY_ABILITY_GRANT,
    HANDLER_FIXED_QUERY_CHAR_GRANT, HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT,
    HANDLER_FIXED_QUERY_PROTECTION_GRANT, HANDLER_FIXED_SETTING_V1, HANDLER_FIXED_SETTING_V2,
    HANDLER_KEYWORD_GRANT, HANDLER_OPPONENT_KEYWORD_PROHIBITION, HANDLER_QUALIFIED_ATTACHED,
    HANDLER_QUANTIFIED_ANTHEM, HANDLER_RECIPIENT_ANTHEM, HANDLER_SHARED_CREATURE_NAME_ANTHEM,
    HANDLER_SHARED_CREATURE_TYPE_ANTHEM, HANDLER_SOURCE_COUNTER_ANTHEM_V3,
};
use crate::adapters::is_attached_source;
use crate::common::{
    ATTACHMENT_MODIFIER_KEYS, ContinuousQualifiers, FIXED_QUERY_TARGET_KEYS, RecipientKind,
    bare_creature_predicate, build_envelope, build_modifier, empty_modifier, has_exact_keys,
    parse_controller_or_owner, qualified_from_parts, require_capabilities,
    require_handler, source_face_types,
};
use crate::adapters::{lower_fixed_query_modifier, lower_fixed_query_modifier_with_decl};
use crate::query::lower_fixed_query_target;
use crate::grants::{is_target_shape, lower_opponent_keyword_prohibition, try_lower_equip_grant};
use crate::adapters::{
    lower_attached_grants, lower_attached_like, lower_qualified_attached, parse_form_changes_and_grants,
};
use crate::attachment::{fragment_kinds, into_qualified_modifier, is_empty_array};
use crate::anthem::{
    lower_anthem, lower_anthem_v1, lower_fixed_query_grant, lower_fixed_query_granted_ability,
    lower_public_query_anthem, lower_recipient_quantity_anthem, lower_shared_creature_name_anthem,
    lower_shared_creature_type_anthem, lower_source_counter_anthem_v3,
};
use crate::declarations::{
    extract_declaration_restriction_fragments, lower_attached_declaration_component_member,
    lower_block_capacity_static, lower_bound_declaration_rules_member,
    lower_declaration_fragment_public_state, lower_declaration_requirement_component_members,
};
use crate::adapters::lower_fixed_setting;

fn try_lower_wave5a_public_condition(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<Option<PublicCondition>> {
    if schema_version < 6 {
        return Ok(None);
    }
    let Some(map) = raw.as_object() else {
        return Ok(None);
    };
    let kind = map.get("kind").and_then(Value::as_str);
    let fact = map.get("fact").and_then(Value::as_str);

    if kind == Some("public_fact_at_least") && fact == Some("source_attacked_this_turn") {
        let obj = has_exact_keys(
            raw,
            &[
                "amount",
                "counter_name",
                "fact",
                "fact_parameter",
                "kind",
                "predicate",
                "quantity",
                "schema_version",
            ],
            "unsupported source_attacked_this_turn condition",
        )?;
        if exact_u64(&obj["schema_version"], "condition.schema_version")? != 4
            || exact_i32(&obj["amount"], "condition.amount")? != 1
            || !obj["counter_name"].is_null()
            || !obj["fact_parameter"].is_null()
            || !obj["predicate"].is_null()
            || !obj["quantity"].is_null()
        {
            return Err(LoweringError::native(
                "unsupported source_attacked_this_turn condition",
            ));
        }
        let condition = PublicCondition::SourceAttackedThisTurn;
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(condition));
    }

    let is_w8_pub_cond = match kind {
        Some(
            np_lower_queries::predicates::public_state::KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS
            | np_lower_queries::predicates::public_state::KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST
            | np_lower_queries::predicates::public_state::KIND_CONTROLLER_MAX_SPEED
            | np_lower_queries::predicates::public_state::KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT,
        ) => true,
        Some(np_lower_queries::predicates::public_state::KIND_PUBLIC_FACT_AT_LEAST) => {
            fact == Some(np_lower_queries::predicates::public_state::FACT_PERMANENT_COLOR_IS_MOST_COMMON)
        }
        _ => false,
    };
    if !is_w8_pub_cond {
        return Ok(None);
    }

    use np_lower_queries::predicates::public_state::{NumericCharacteristicKind as W8Stat, NumericComparison as W8Cmp, PowerAggregateReduction as W8Red, W8PublicConditionSpec, parse_w8_public_condition};

    let spec = parse_w8_public_condition(schema_version, raw)?;
    let map_stat = |s: W8Stat| match s {
        W8Stat::Power => EffectiveStat::Power,
        W8Stat::Toughness => EffectiveStat::Toughness,
    };
    let condition = match spec {
        W8PublicConditionSpec::ControllerCreatureNumericExists(s) => {
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: map_stat(s.numeric_characteristic.characteristic),
                comparison: match s.numeric_characteristic.comparison {
                    W8Cmp::AtLeast => NumericComparison::AtLeast,
                    W8Cmp::AtMost => NumericComparison::AtMost,
                },
                value: s.numeric_characteristic.value,
                exclude_source: s.exclude_ref.is_some(),
            }
        }
        W8PublicConditionSpec::PublicPowerAggregateAtLeast(s) => {
            PublicCondition::PublicPowerAggregateAtLeast {
                characteristic: map_stat(s.characteristic),
                reduction: match s.reduction {
                    W8Red::Sum => PowerAggregateReduction::Sum,
                    W8Red::DistinctCount => PowerAggregateReduction::DistinctCount,
                },
                minimum: s.amount,
            }
        }
        W8PublicConditionSpec::ControllerMaxSpeed(_) => PublicCondition::ControllerMaxSpeed,
        W8PublicConditionSpec::PermanentColorIsMostCommon(s) => {
            PublicCondition::PermanentColorIsMostCommon { color: s.color }
        }
        W8PublicConditionSpec::ControllerMoreLifeThanOpponent(_) => {
            PublicCondition::ControllerMoreLifeThanOpponent
        }
    };
    condition
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(condition))
}

pub(crate) fn lower_continuous_public_condition(
    raw: &Value,
    schema_version: u16,
    attached_recipient: bool,
) -> LoweringResult<PublicCondition> {
    if raw.pointer("/quantity/scope").and_then(Value::as_str)
        == Some("equipment_on_controlled_creatures")
    {
        let map = has_exact_keys(
            raw,
            &["schema_version", "kind", "amount", "counter_name", "predicate", "quantity"],
            "unsupported named Equipment condition",
        )?;
        if schema_version < 6
            || !attached_recipient
            || map["schema_version"].as_u64() != Some(2)
            || map["kind"].as_str() != Some("query_count_at_least")
            || map["amount"].as_u64() != Some(1)
            || !map["counter_name"].is_null()
            || !map["predicate"].is_null()
            || map["quantity"]["schema_version"].as_u64() != Some(7)
            || map["quantity"]["reduction"].as_str() != Some("object_count")
        {
            return Err(LoweringError::native("unsupported named Equipment condition"));
        }

        // Check the entire public query with the standard parser. The controller
        // restriction applies to the wearer, never to the Equipment itself.
        let mut query = map["quantity"].clone();
        query["scope"] = Value::String("all_zones".into());
        let parsed = np_lower_queries::quantities::lower_public_query(&query, schema_version)?;
        let name = exact_str(&query["literal_name"], "quantity.literal_name")?.to_owned();
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![np_card_program::artifacts::CardType::Artifact],
            subtypes_all: vec!["equipment".into()],
            literal_name: Some(name.clone()),
            ..ObjectPredicate::default()
        };
        if parsed.domain != QueryDomain::Battlefield
            || parsed.reduction != QueryReduction::Count
            || parsed.predicate != expected
        {
            return Err(LoweringError::native("unsupported named Equipment predicate"));
        }
        let condition = PublicCondition::NamedEquipmentOnControlledCreature { name };
        condition.validate_stable().map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if let Some(condition) = try_lower_wave5a_public_condition(raw, schema_version)? {
        return Ok(condition);
    }
    if schema_version >= 6
        && let Some(map) = raw.as_object()
        && map.get("kind").and_then(Value::as_str) == Some("public_fact_at_least")
        && map.get("fact").and_then(Value::as_str)
            == Some("controller_nonland_permanents_entered_this_turn")
    {
        let obj = has_exact_keys(
            raw,
            &[
                "amount",
                "counter_name",
                "fact",
                "fact_parameter",
                "kind",
                "predicate",
                "quantity",
                "schema_version",
            ],
            "unsupported controller_nonland_permanents_entered_this_turn condition",
        )?;
        if exact_u64(&obj["schema_version"], "condition.schema_version")? != 4
            || !obj["counter_name"].is_null()
            || !obj["fact_parameter"].is_null()
            || !obj["predicate"].is_null()
            || !obj["quantity"].is_null()
        {
            return Err(LoweringError::native(
                "unsupported controller_nonland_permanents_entered_this_turn condition",
            ));
        }
        let minimum = exact_i32(&obj["amount"], "condition.amount")?;
        if minimum < 0 {
            return Err(LoweringError::native(
                "public fact threshold must be non-negative",
            ));
        }
        let condition = PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: None,
                    exclude_lands: true,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum,
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    lower_public_condition_ext(raw, schema_version, attached_recipient)
}


fn lower_conditional_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    target: &Value,
    modifier: &Value,
    condition_raw: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["add_abilities", "power", "toughness"],
        "unsupported continuous public condition or modifier",
    )?;
    if target.get("kind").and_then(Value::as_str) == Some("fixed_query") {
        if let Some(equip_grant) =
            try_lower_equip_grant(ctx, ability, target, mod_map, condition_raw)?
        {
            return Ok(equip_grant);
        }
    }
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;

    if is_target_shape(target, "source", &[]) {
        let (types, subtypes) = source_face_types(ctx)?;
        let condition = lower_continuous_public_condition(condition_raw, ctx.schema_version, false)?;
        let predicate = if types.iter().any(|t| t == "creature") {
            bare_creature_predicate()
        } else if ctx.schema_version >= 6 && power == 0 && toughness == 0
            && types.iter().any(|t| t == "artifact") && subtypes.iter().any(|t| t == "spacecraft")
            && condition == PublicCondition::ControllerTurn
            && keywords == [np_card_program::artifacts::Keyword::Hexproof]
            && ability.has_capability("target.protection.hexproof_permanent")
        {
            ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() }
        } else {
            return Err(LoweringError::native("source-scoped public modifier requires a creature or its supported Spacecraft grant"));
        };
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::SourceObject { predicate },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                ..ContinuousQualifiers::default()
            },
        );
    }

    if ctx.schema_version >= 5 && is_target_shape(target, "attached", &["creature"]) {
        if !is_attached_source(ctx, hooks)? {
            return Err(LoweringError::native(
                "recipient-scoped public modifier needs an admitted attachment source",
            ));
        }
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        let condition = lower_continuous_public_condition(condition_raw, ctx.schema_version, true)?;
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                ..ContinuousQualifiers::default()
            },
        );
    }

    if ctx.schema_version >= 6 && target.get("kind").and_then(Value::as_str) == Some("fixed_query")
    {
        let query = lower_fixed_query_target(target, None, None)?;
        let condition = if condition_raw.get("kind").and_then(Value::as_str) == Some("attached_matches_query") {
            if !is_attached_source(ctx, hooks)? {
                return Err(LoweringError::native("attachment-conditioned anthem lacks an attachment source"));
            }
            let PublicCondition::ObjectMatches { subject: ConditionSubject::Recipient, predicate } =
                lower_continuous_public_condition(condition_raw, ctx.schema_version, true)?
            else { return Err(LoweringError::native("anthem lacks its exact attached permanent predicate")); };
            PublicCondition::ObjectMatches { subject: ConditionSubject::SourceAttachment, predicate }
        } else {
            lower_continuous_public_condition(condition_raw, ctx.schema_version, false)?
        };
        if !keywords.is_empty() {
            require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        }
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &query,
            power,
            toughness,
            keywords,
            Vec::new(),
            Vec::new(),
            RecipientKind::Battlefield,
            true,
            Some(condition),
        hooks,
    );
    }

    Err(LoweringError::native(
        "unsupported public-state recipient domain",
    ))
}


fn lower_creature_count_recipient(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::ControllerRelation;
    let attached = handler.get("condition_subject").is_some();
    let extra = if attached { "condition_subject" } else { "recipient" };
    let map = require_handler(handler, HANDLER_CONDITIONAL, 1, EVENT_EVALUATE, &[
        "handler_id", "schema_version", "event", "source_condition", "target", "modifier", extra,
    ])?;
    require_capabilities(ability, &[CAP_CONDITIONAL])?;
    let predicate = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        exclude_source: attached,
        ..bare_creature_predicate()
    };
    let count = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: predicate.clone(),
        reduction: QueryReduction::Count,
    };
    let condition = lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, attached)?;
    let invalid = || LoweringError::native("creature-count condition and recipient disagree");
    if attached {
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        if map[extra].as_str() != Some("attached_creature")
            || !is_target_shape(&map["target"], "attached", &["creature"])
            || !is_attached_source(ctx, hooks)?
        {
            return Err(invalid());
        }
        let required = match condition {
            PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum: 1 }
                if quantity == count => true,
            PublicCondition::QuantityAtMost { quantity, maximum: 0 }
                if quantity == count => false,
            _ => return Err(invalid()),
        };
        let m = has_exact_keys(&map["modifier"], &["add_abilities", "power", "toughness"],
            "unexpected attached keyword operand")?;
        let keywords = lower_modifier_keywords(&m["add_abilities"], ctx.schema_version)?;
        if m["power"].as_i64() != Some(0) || m["toughness"].as_i64() != Some(0) || keywords.is_empty() {
            return Err(invalid());
        }
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject { predicate: bare_creature_predicate() },
            build_modifier(0, 0, keywords, &[], &[])?,
            ContinuousQualifiers {
                condition: Some(PublicCondition::AttachedControllerHasOtherCreature { required }),
                ..Default::default()
            },
        );
    }
    require_capabilities(ability, &[CAP_CONDITIONAL_RECIPIENTS, super::CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT])?;
    if map[extra] != serde_json::json!({"schema_version": 1, "role": "unique_creature"}) {
        return Err(invalid());
    }
    let query = lower_fixed_query_target(&map["target"], Some("source_controller"), Some(false))?;
    let (binding, guard) = super::query::lower_receivers(
        ctx, &query, RecipientKind::Battlefield, false, true, false,
    )?;
    let expected = PublicCondition::All {
        conditions: vec![
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, quantity: count.clone(), minimum: 1,
            },
            PublicCondition::QuantityAtMost { quantity: count, maximum: 1 },
        ],
    };
    if guard.is_some() || binding.predicate() != &predicate || condition != expected {
        return Err(invalid());
    }
    lower_conditional_target(ctx, ability, &map["target"], &map["modifier"], &map["source_condition"], hooks)
}

pub fn lower_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version >= 6
        && (handler.get("recipient").is_some() || handler.get("condition_subject").is_some())
    {
        return lower_creature_count_recipient(ctx, ability, handler, hooks);
    }
    let map = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
        "unsupported continuous public condition or modifier",
    )?;
    require_capabilities(ability, &[CAP_CONDITIONAL])?;
    lower_conditional_target(
        ctx,
        ability,
        &map["target"],
        &map["modifier"],
        &map["source_condition"],
        hooks,
    )
}


pub(crate) fn lower_conditional_grant_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    lower_conditional_grant_envelope(
        ctx,
        ability,
        handler,
        HANDLER_CONDITIONAL_V2,
        2,
        CAP_CONDITIONAL_GRANT,
        hooks,
    )
}

pub(crate) fn lower_as_unblocked_attacking_grant(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::{CardType, ControllerRelation};
    use np_card_program::artifacts::object_predicate::CombatStateFilter;
    let id = "continuous.as-unblocked-assignment.public-state.v1";
    let map = require_handler(handler, id, 4, EVENT_EVALUATE,
        &["handler_id","schema_version","event","source_condition","target","modifier"])?;
    require_capabilities(ability, &[CAP_CONDITIONAL, "combat.damage.assignment.as_unblocked"])?;
    let source = lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield], combat_state: Some(CombatStateFilter::Attacking),
        ..ObjectPredicate::default()
    };
    let query = lower_fixed_query_target(&map["target"], Some("source_controller"), Some(false))?;
    // Check the whole modifier and condition before reusing the existing checked grant path.
    if ctx.schema_version < 6
        || source != (PublicCondition::ObjectMatches { subject: ConditionSubject::Source, predicate: expected })
        || map["modifier"] != serde_json::json!({"add_abilities":[],"power":0,"toughness":0,
            "add_ability_fragments":[{"kind":"as_unblocked_assignment","value":{"schema_version":1}}]})
    {
        return Err(LoweringError::native("as-unblocked assignment needs the active attacking source"));
    }
    let (receiver, _) = super::query::lower_receivers(ctx, &query, RecipientKind::Battlefield, true, true, false)?;
    if receiver != (RecipientBinding::Battlefield { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController, ..ObjectPredicate::default()
    }}) {
        return Err(LoweringError::native("as-unblocked assignment needs exactly the controlled creatures"));
    }
    lower_conditional_grant_envelope(ctx, ability, handler, id, 4, CAP_CONDITIONAL, hooks)
}

pub(crate) fn lower_public_state_keywords_v7(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    lower_conditional_grant_envelope(
        ctx,
        ability,
        handler,
        HANDLER_PUBLIC_STATE_KEYWORDS,
        7,
        CAP_CONDITIONAL,
        hooks,
    )
}

fn lower_conditional_grant_envelope(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    handler_id: &str,
    schema_version: u64,
    required_cap: &str,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported conditional granted-ability descriptor",
        ));
    }
    let map = require_handler(
        handler,
        handler_id,
        schema_version,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[required_cap])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &[
            "add_abilities",
            "add_ability_fragments",
            "power",
            "toughness",
        ],
        "conditional granted-ability modifier contains unrepresented fields",
    )?;
    let fragments = mod_map["add_ability_fragments"].as_array().ok_or_else(|| {
        LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        )
    })?;
    if fragments.is_empty() {
        return Err(LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        ));
    }
    let power = exact_i32(&mod_map["power"], "power")?;
    let toughness = exact_i32(&mod_map["toughness"], "toughness")?;
    if handler_id == HANDLER_CONDITIONAL_V2 && is_target_shape(&map["target"], "source", &[])
        && let [fragment] = fragments.as_slice()
        && fragment.get("kind").and_then(Value::as_str) == Some("granted_triggered")
        && !source_face_types(ctx)?.0.iter().any(|kind| kind == "creature")
    {
        // The sibling is a full, independently lowered program. The grant
        // gates its discovery, never a second copy or a resolution recheck.
        require_capabilities(ability, &[CAP_CONDITIONAL, "trigger.effect.fixed_event", "trigger.placement.apnap"])?;
        let bad = || LoweringError::native("conditional trigger needs its exact sibling and count");
        let value = super::common::parse_fragment(fragment, "granted_triggered", "invalid trigger grant")?;
        let v = has_exact_keys(value, &["ability_id","event","label","schema_version","semantic_key"],
            "unsupported granted trigger")?;
        let role = ability.ability_id.strip_prefix("static:").ok_or_else(bad)?;
        let id = format!("trigger:{role}:granted");
        let key = format!("{}:{id}", ctx.record.oracle_id);
        let event = exact_str(&v["event"], "trigger event")?;
        let operation = match event {
            "creature.dies" => serde_json::json!({"amount":1,"op":"drain_each_opponent"}),
            "spell.cast" => serde_json::json!({
                "op":"put_card_from_hand","player":"$controller","tapped":false,
                "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                    "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                    "tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["hand"]}
            }),
            _ => return Err(bad()),
        };
        let relation = if event == "creature.dies" { "eq" } else { "ne" };
        let event_filter = serde_json::json!({"field":"controller","op":relation,"value":"$source.controller"});
        if !is_version_one(&v["schema_version"]) || v["ability_id"].as_str() != Some(id.as_str())
            || v["semantic_key"].as_str() != Some(key.as_str()) || power != 0 || toughness != 0
            || !is_empty_array(&mod_map["add_abilities"])
            || ctx.program.abilities.iter().filter(|s| s.key == key && s.ability_id == id
                && s.event == event && s.active_zone == "battlefield" && s.trust_level == "trusted"
                && s.face_id == ability.face_id && s.effects.as_slice() == std::slice::from_ref(&operation)
                && s.event_condition.as_ref() == Some(&event_filter)).count() != 1
        { return Err(bad()); }
        let condition = lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
        let PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum } = &condition
            else { return Err(bad()); };
        let valid = match event {
            "spell.cast" => {
                require_capabilities(ability, &["trigger.event.normalized_spell_cast","zone.move.fixed_private_hand_choice"])?;
                v["label"].as_str() == Some("Whenever an opponent casts a spell, you may put a creature card from your hand onto the battlefield.")
                    && *minimum == 7 && quantity.domain == (QueryDomain::Graveyard { scope: ZoneScope::Controller })
                    && quantity.predicate == (ObjectPredicate { zones: vec![Zone::Graveyard], token: Some(false), ..Default::default() })
            }
            "creature.dies" => {
                require_capabilities(ability, &["trigger.event.normalized_zone_change","life.change.effect"])?;
                v["label"].as_str() == Some("Whenever a creature you control dies, each opponent loses 1 life and you gain 1 life.")
                    && *minimum == 1 && quantity.domain == QueryDomain::Battlefield
                    && quantity.predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                        controller: np_card_program::artifacts::ControllerRelation::ContextController,
                        subtypes_all: vec!["cleric".into()], ..Default::default() })
            }
            _ => false,
        };
        if !valid || quantity.reduction != QueryReduction::Count { return Err(bad()); }
        return Ok(AbilityKind::ConditionalTriggerGrant { ability: key, condition });
    }
    if map["target"].get("kind").and_then(Value::as_str) == Some("fixed_query") {
        if let Some(equip_grant) = try_lower_equip_grant(
            ctx,
            ability,
            &map["target"],
            mod_map,
            &map["source_condition"],
        )? {
            return Ok(equip_grant);
        }
    }
    let (declaration_rules, remaining_frags) = extract_declaration_restriction_fragments(
        &mod_map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &mod_map["add_abilities"],
        &remaining_frags,
        ctx.schema_version,
        hooks,
    )?;
    if protection.is_empty()
        && granted_abilities.is_empty()
        && keywords.is_empty()
        && declaration_rules.is_empty()
    {
        let kinds = fragment_kinds(fragments);
        return Err(LoweringError::native(format!(
            "conditional granted-ability fragments {kinds:?} yielded no supported grant"
        )));
    }
    if is_target_shape(&map["target"], "source", &[]) {
        let (types, _subtypes) = source_face_types(ctx)?;
        if !types.iter().any(|t| t == "creature") {
            return Err(LoweringError::native(
                "source-scoped public modifier requires a creature source",
            ));
        }
        let condition =
            lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
        let built = if power == 0
            && toughness == 0
            && keywords.is_empty()
            && protection.is_empty()
            && granted_abilities.is_empty()
        {
            empty_modifier()
        } else {
            build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
        };
        return build_envelope(
            ctx,
            RecipientBinding::SourceObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                protection,
                granted_abilities,
                declaration_rules,
                ..ContinuousQualifiers::default()
            },
        );
    }
    if is_target_shape(&map["target"], "attached", &["creature"]) {
        if !is_attached_source(ctx, hooks)? {
            return Err(LoweringError::native(
                "recipient-scoped public modifier needs an admitted attachment source",
            ));
        }
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        let condition =
            lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, true)?;
        let built = if power == 0
            && toughness == 0
            && keywords.is_empty()
            && protection.is_empty()
            && granted_abilities.is_empty()
        {
            empty_modifier()
        } else {
            build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
        };
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                protection,
                granted_abilities,
                declaration_rules,
                ..ContinuousQualifiers::default()
            },
        );
    }
    let condition =
        lower_continuous_public_condition(&map["source_condition"], ctx.schema_version, false)?;
    let query = lower_fixed_query_target(&map["target"], None, None)?;
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &query,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        RecipientKind::Battlefield,
        true,
        Some(condition),
        hooks,
    )
}


pub(crate) fn lower_cross_zone_addition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    id: &str,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::continuous::{AttachedFormChange, CrossZoneTypeAddition as Addition};
    use np_card_program::artifacts::ControllerRelation;
    let invalid = || LoweringError::native("unsupported cross-zone type addition");
    if handler.get("requires_complete_card_program").and_then(Value::as_bool) != Some(true) {
        return Err(invalid());
    }
    let addition = if id == "continuous.characteristics.cross-zone-type-addition.v1" {
        let map = require_handler(handler, id, 1, EVENT_EVALUATE,
            &["event", "schema_version", "handler_id", "requires_complete_card_program", "addition"])?;
        let value = &map["addition"];
        if value == &serde_json::json!({"schema_version":2,"receiver":"creatures","subtypes":"all_creature_types","includes_owned_cards":true}) {
            require_capabilities(ability, &["continuous.characteristics.cross_zone_all_creature_types"])?;
            Addition::AllCreatureTypes
        } else {
            require_capabilities(ability, &["continuous.characteristics.cross_zone_type_addition"])?;
            has_exact_keys(value, &["receiver", "added_type", "includes_owned_cards"], "cross-zone artifact addition")?;
            if value["added_type"].as_str() != Some("artifact") || value["includes_owned_cards"].as_bool() != Some(true) {
                return Err(invalid());
            }
            match value["receiver"].as_str() {
                Some("creatures") => Addition::ArtifactOnCreatures,
                Some("nonland_permanents") => Addition::ArtifactOnNonlandPermanents,
                _ => return Err(invalid()),
            }
        }
    } else {
        require_capabilities(ability, &["continuous.characteristics.cross_zone_chosen_creature_type"])?;
        let mut keys = vec!["event", "schema_version", "handler_id", "requires_complete_card_program"];
        let addition = match handler.get("subtype_or_nontoken_creature") {
            None => Addition::ChosenCreatureType,
            Some(value) if value.as_str() == Some("sliver") => {
                keys.push("subtype_or_nontoken_creature");
                Addition::ChosenTypeOnSliversOrNontokenCreatures
            }
            _ => return Err(invalid()),
        };
        require_handler(handler, id, 1, EVENT_EVALUATE, &keys)?;
        addition
    };
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            ..Default::default()
        }},
        empty_modifier(),
        ContinuousQualifiers {
            form_changes: vec![AttachedFormChange::CrossZoneType { addition }],
            ..Default::default()
        },
    )
}

pub(crate) fn lower_composite_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("composite grant requires schema-v6"));
    }
    require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT, CAP_COMPOSITE_GRANT])?;
    let map = require_handler(
        handler,
        HANDLER_COMPOSITE_GRANT,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "modifier",
            "target",
        ],
    )?;
    let target_map = has_exact_keys(
        &map["target"],
        &["controller", "exclude_source", "kind", "predicate"],
        "unsupported composite grant target",
    )?;
    let target_kind = exact_str(&target_map["kind"], "composite_grant.target.kind")?;
    let recipients = match target_kind {
        "attached" => {
            if !is_attached_source(ctx, hooks)? {
                return Err(LoweringError::native(
                    "composite grant attached target requires an admitted attachment source",
                ));
            }
            if !target_map["controller"].is_null()
                || exact_bool(&target_map["exclude_source"], "target.exclude_source")?
            {
                return Err(LoweringError::native(
                    "composite grant attached target cannot carry controller or exclude_source",
                ));
            }
            let predicate = lower_object_predicate_ext(
                &target_map["predicate"],
                Some(&[Zone::Battlefield]),
                None,
                None,
                ctx.schema_version,
                false,
                false,
                false,
            )?;
            if predicate != bare_creature_predicate() {
                return Err(LoweringError::native(
                    "composite grant attached target requires an unfiltered battlefield creature predicate",
                ));
            }
            RecipientBinding::AttachedObject { predicate }
        }
        "fixed_query" => {
            let (controller, owner) = parse_controller_or_owner(exact_str(
                &target_map["controller"],
                "target.controller",
            )?)?;
            let exclude_source =
                exact_bool(&target_map["exclude_source"], "target.exclude_source")?;
            let mut predicate = lower_object_predicate_ext(
                &target_map["predicate"],
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(exclude_source),
                ctx.schema_version,
                ctx.schema_version >= 6,
                false,
                false,
            )?;
            if let Some(owner_rel) = owner {
                predicate.owner = Some(owner_rel);
            }
            RecipientBinding::Battlefield { predicate }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported composite grant target kind {other:?}"
            )));
        }
    };
    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported composite grant modifier",
    )?;
    if !is_empty_array(&mod_map["add_rules_text"])
        || !mod_map["quantity"].is_null()
        || exact_i32(&mod_map["quantity_power"], "modifier.quantity_power")? != 0
        || exact_i32(
            &mod_map["quantity_toughness"],
            "modifier.quantity_toughness",
        )? != 0
    {
        return Err(LoweringError::native(
            "composite grant carries unsupported rules text or quantity scaling",
        ));
    }
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(mod_map, ctx.schema_version, hooks)?;
    let built = if !form_changes.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            form_changes,
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
}


fn lower_group_member_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<QualifiedContinuousModifier> {
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous group handler envelope"))?;
    if exact_str(
        handler_obj.get("event").unwrap_or(&Value::Null),
        "handler.event",
    )? != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous group handler envelope",
        ));
    }
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;

    let kind = match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) => lower_conditional(ctx, ability, handler, hooks)?,
        (HANDLER_CONDITIONAL_V2, 2) => lower_conditional_grant_v2(ctx, ability, handler, hooks)?,
        (HANDLER_PUBLIC_STATE_KEYWORDS, 7) => lower_public_state_keywords_v7(ctx, ability, handler, hooks)?,
        (HANDLER_FIXED_SETTING_V1, 1) => lower_fixed_setting(ctx, ability, handler, false, hooks)?,
        ("continuous.characteristics.fixed-aura-count-setting.v3", 3) =>
            crate::adapters::lower_aura_count_setting(ctx, ability, handler, hooks)?,
        (HANDLER_FIXED_SETTING_V2, 2) => lower_fixed_setting(ctx, ability, handler, true, hooks)?,
        (HANDLER_QUALIFIED_ATTACHED, 1) => lower_qualified_attached(ctx, ability, handler, hooks)?,
        (HANDLER_OPPONENT_KEYWORD_PROHIBITION, 1) => {
            lower_opponent_keyword_prohibition(ctx, ability, handler)?
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler)?,
        (HANDLER_SHARED_CREATURE_TYPE_ANTHEM, 1) => {
            lower_shared_creature_type_anthem(ctx, ability, handler, hooks)?
        }
        (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
            lower_fixed_query_granted_ability(ctx, ability, handler, hooks)?
        }
        (crate::declarations::LANDWALK_PERMISSION | crate::declarations::BOUNDED_BLOCK, 1) => {
            return crate::declarations::lower_block_permission(ctx, ability, handler, handler_id, hooks);
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            return lower_bound_declaration_rules_member(ctx, ability, handler, hooks);
        }
        (HANDLER_DECLARATION_COMPONENT, 1) => {
            return lower_attached_declaration_component_member(ctx, ability, handler, hooks);
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler, hooks)?;
            if members.len() != 1 {
                return Err(LoweringError::native(
                    "multi-recipient declaration requirement component cannot be lowered as a single group member",
                ));
            }
            return Ok(members.pop().expect("len checked"));
        }
        (HANDLER_COMPOSITE_GRANT, 1) => lower_composite_grant(ctx, ability, handler, hooks)?,
        (HANDLER_BLOCK_CAPACITY_STATIC, 1) => lower_block_capacity_static(ctx, ability, handler)?,
        (HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, 5) => lower_declaration_fragment_public_state(
            ctx,
            ability,
            handler,
            HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
            5,
            CAP_BLOCK_CAPACITY,
            false,
        )?,
        (HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, 3) => lower_declaration_fragment_public_state(
            ctx,
            ability,
            handler,
            HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
            3,
            CAP_DEFENDER_PERMISSION,
            true,
        )?,
        _ => {
            let map = has_exact_keys(
                handler,
                &[
                    "handler_id",
                    "schema_version",
                    "event",
                    "condition",
                    "modifier",
                ],
                &format!("unsupported continuous handler envelope for {handler_id} v{version}"),
            )?;
            match (handler_id, version) {
                (HANDLER_ANTHEM, 2) => lower_anthem(
                    ctx,
                    ability,
                    &map["condition"],
                    &map["modifier"],
                    RecipientKind::Battlefield,
        hooks,
    )?,
                (HANDLER_QUANTIFIED_ANTHEM, 1) => lower_public_query_anthem(ctx, ability, map)?,
                (HANDLER_RECIPIENT_ANTHEM, 1) => {
                    lower_recipient_quantity_anthem(ctx, ability, map)?
                }
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) => {
                    lower_source_counter_anthem_v3(ctx, ability, map)?
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) => {
                    lower_shared_creature_name_anthem(ctx, ability, map)?
                }
                (HANDLER_ATTACHED, 1) => {
                    if !is_attached_source(ctx, hooks)? {
                        (hooks.reject_role_token_host_ability)(ability)?;
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
        hooks,
    )?
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
                | (HANDLER_KEYWORD_GRANT, 1)
                | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
                | (HANDLER_COMMANDER_KEYWORD_GRANT, 1)
                | (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
                | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2) => lower_fixed_query_grant(
                    ctx,
                    ability,
                    map,
                    handler_id,
                    RecipientKind::Battlefield,
        hooks,
    )?,
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported continuous group member handler: {handler_id} v{version}"
                    )));
                }
            }
        }
    };
    into_qualified_modifier(
        kind,
        "continuous group member must produce a continuous modifier",
    )
}


pub(crate) fn lower_linked_exile_form(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Value, id: &str,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::continuous::{RecipientQuantityKind, RecipientQuantityModifier};
    use np_card_program::artifacts::Keyword;
    use np_card_program::layer_spec::LinkedExileModifierScope;
    let last = id == "continuous.characteristics.linked-exile-creature.v1";
    let mut keys = vec!["event","handler_id","schema_version","binding_id"];
    if !last { keys.push("scope"); }
    let m = require_handler(handler, id, 1, EVENT_EVALUATE, &keys)?;
    let binding = exact_str(&m["binding_id"], "linked exile binding")?;
    let bad = || LoweringError::native("linked modifier requires one matching exile producer");
    if binding.is_empty() || binding.trim() != binding { return Err(bad()); }
    let producer = serde_json::json!({
        "op":"linked_exile_return","phase":"exile","cards":"$targets","binding_id":binding,
        "spec":{"timing":"linked_ability","schema_version":3,"entry_counters":[],
            "keywords":[],"tapped":false,"controller":"owner"}
    });
    let optional = serde_json::json!({"op":"offer_optional_effect","player":"$controller","effects":[producer]});
    if ctx.program.abilities.iter().filter(|other| other.face_id == ability.face_id
        && other.active_zone == "battlefield" && other.ability_id.starts_with("trigger:")
        && other.trust_level == "trusted" && other.effects.len() == 1
        && (other.effects[0] == producer || other.effects[0] == optional)).count() != 1 {
        return Err(bad());
    }
    let creature = source_face_types(ctx)?.0.iter().any(|ty| ty == "creature");
    if last {
        require_capabilities(ability, &["continuous.characteristics.linked_exile_creature"])?;
        if !creature { return Err(bad()); }
        return Ok(AbilityKind::LastLinkedCreature);
    }
    require_capabilities(ability, &["continuous.characteristics.linked_exile_modifier","zone.exile.linked_ability_pair"])?;
    let (scope, recipients, base, toughness_per) = match m["scope"].as_str() {
        Some("self_creature_stats") if creature => (
            LinkedExileModifierScope::SelfCreatureStats,
            RecipientBinding::SourceObject { predicate: bare_creature_predicate() },
            empty_modifier(), 1,
        ),
        Some("equipped_power") if is_attached_source(ctx, hooks)? => {
            require_capabilities(ability, &[CAP_ATTACHED_FIXED,"attachment.equip.fixed_mana","combat.block.menace"])?;
            (LinkedExileModifierScope::EquippedPower,
                RecipientBinding::AttachedObject { predicate: bare_creature_predicate() },
                build_modifier(0,0,vec![Keyword::Menace],&[],&[])?, 0)
        }
        _ => return Err(bad()),
    };
    build_envelope(ctx, recipients, base, ContinuousQualifiers {
        recipient_quantity: Some(RecipientQuantityModifier {
            kind: RecipientQuantityKind::LinkedExileStats { scope }, maximum: None, power_per: 1, toughness_per,
        }),
        ..Default::default()
    })
}

pub(crate) fn lower_conditional_group(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported continuous source scope or recipient group",
        ));
    }
    if ability.handlers.len() == 2
        && ability
            .handler_ids()
            .iter()
            .any(|id| id == HANDLER_QUANTIFIED_ANTHEM)
    {
        let mut modifiers = Vec::with_capacity(2);
        for component in &ability.handlers {
            let map = has_exact_keys(
                component,
                &[
                    "handler_id",
                    "schema_version",
                    "event",
                    "condition",
                    "modifier",
                ],
                "unsupported handler in quantified anthem group",
            )?;
            let id = exact_str(&map["handler_id"], "handler.handler_id")?;
            let child = if id == HANDLER_QUANTIFIED_ANTHEM {
                lower_public_query_anthem(ctx, ability, map)?
            } else {
                lower_fixed_query_grant(ctx, ability, map, id, RecipientKind::Battlefield, hooks)?
            };
            match child {
                AbilityKind::QualifiedContinuous { modifier } => modifiers.push(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers: children } => {
                    modifiers.extend(children)
                }
                AbilityKind::Continuous { modifier } => {
                    modifiers.push(qualified_from_parts(modifier, ContinuousQualifiers::default()))
                }
                _ => {
                    return Err(LoweringError::native(
                        "quantified anthem group member must produce a continuous modifier",
                    ));
                }
            }
        }
        return Ok(AbilityKind::QualifiedContinuousGroup { modifiers });
    }

    if !ability.has_capability(CAP_CONDITIONAL_RECIPIENTS) && ability.handlers.len() >= 2 {
        let mut modifiers = Vec::with_capacity(ability.handlers.len());
        for component in &ability.handlers {
            if component.get("handler_id").and_then(Value::as_str)
                == Some(HANDLER_DECLARATION_REQ_COMPONENT)
                && component.get("schema_version").and_then(Value::as_u64) == Some(1)
            {
                modifiers.extend(lower_declaration_requirement_component_members(
                    ctx, ability, component,
        hooks,
    )?);
            } else {
                modifiers.push(lower_group_member_handler(ctx, ability, component, hooks)?);
            }
        }
        return Ok(AbilityKind::QualifiedContinuousGroup { modifiers });
    }

    require_capabilities(ability, &[CAP_CONDITIONAL_RECIPIENTS])?;
    let mut roles: BTreeSet<String> = BTreeSet::new();
    let mut modifiers: Vec<QualifiedContinuousModifier> = Vec::new();
    for component in &ability.handlers {
        let map = require_handler(
            component,
            HANDLER_CONDITIONAL,
            1,
            EVENT_EVALUATE,
            &[
                "handler_id",
                "schema_version",
                "event",
                "source_condition",
                "target",
                "modifier",
                "recipient",
            ],
        )?;
        let declared = has_exact_keys(
            &map["recipient"],
            &["role", "schema_version"],
            "conditional group does not identify its distinct recipient roles",
        )?;
        if !is_version_one(&declared["schema_version"]) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let role = exact_str(&declared["role"], "recipient.role")?;
        if !roles.insert(role.to_string()) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let child_kind = match role {
            "source" => {
                require_capabilities(ability, &[CAP_CONDITIONAL])?;
                let target_map = has_exact_keys(
                    &map["target"],
                    FIXED_QUERY_TARGET_KEYS,
                    "conditional group source role does not bind the source",
                )?;
                if exact_str(&target_map["kind"], "target.kind")? != "source" {
                    return Err(LoweringError::native(
                        "conditional group source role does not bind the source",
                    ));
                }
                lower_conditional_target(
                    ctx,
                    ability,
                    &map["target"],
                    &map["modifier"],
                    &map["source_condition"],
        hooks,
    )?
            }
            "controlled_creatures" | "other_land_creatures" => {
                require_capabilities(ability, &[CAP_CONDITIONAL])?;
                let lands = role == "other_land_creatures";
                let query = lower_fixed_query_target(
                    &map["target"], Some("source_controller"), Some(lands),
                )?;
                let (binding, guard) = super::query::lower_receivers(
                    ctx, &query, RecipientKind::Battlefield, false, true, false,
                )?;
                let mut expected = bare_creature_predicate();
                expected.controller = np_card_program::artifacts::ControllerRelation::ContextController;
                expected.exclude_source = lands;
                if lands { expected.types_all.push(np_card_program::artifacts::CardType::Land); }
                if binding.predicate() != &expected || guard.is_some() {
                    return Err(LoweringError::native("declared role differs from its creature query"));
                }
                lower_conditional_target(ctx, ability, &map["target"], &map["modifier"], &map["source_condition"], hooks)?
            }
            "other_creatures" => {
                let query = lower_fixed_query_target(
                    &map["target"],
                    Some("source_controller"),
                    Some(true),
                )?;
                let mod_map = has_exact_keys(
                    &map["modifier"],
                    &["add_abilities", "power", "toughness"],
                    "conditional group carries an additional recipient or stat operand",
                )?;
                let keywords =
                    lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
                let power = exact_i32(&mod_map["power"], "modifier.power")?;
                let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
                let condition = lower_continuous_public_condition(
                    &map["source_condition"],
                    ctx.schema_version,
                    false,
                )?;
                lower_fixed_query_modifier(
                    ctx,
                    ability,
                    &query,
                    power,
                    toughness,
                    keywords,
                    Vec::new(),
                    Vec::new(),
                    RecipientKind::Battlefield,
                    false,
                    Some(condition),
        hooks,
    )?
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported conditional modifier recipient role",
                ));
            }
        };
        match child_kind {
            AbilityKind::QualifiedContinuous { modifier } => modifiers.push(modifier),
            _ => {
                return Err(LoweringError::native(
                    "conditional group member must produce a qualified continuous modifier",
                ));
            }
        }
    }
    let new_role = roles.contains("controlled_creatures") || roles.contains("other_land_creatures");
    if new_role && (modifiers.len() != 2 || modifiers[0].condition != modifiers[1].condition) {
        return Err(LoweringError::native("paired source and creature effects require the same condition"));
    }
    if !(roles.len() == 2 && roles.contains("source") && (roles.contains("other_creatures") || new_role)) {
        return Err(LoweringError::native(
            "conditional group needs every declared source and other-creatures component",
        ));
    }
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers })
}

#[cfg(test)]
mod tests {
    use super::lower_continuous_public_condition;
    use np_card_program::artifacts::ManaColor;
    use np_card_program::artifacts::quantity::{
        ConditionSubject, EffectiveStat, NumericComparison, PowerAggregateReduction,
        PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
    };
    use np_card_program::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    #[test]
    fn named_equipment_requires_exact_wearer_scope_and_identity_count() {
        let raw = json!({
            "schema_version": 2, "kind": "query_count_at_least", "amount": 1,
            "predicate": null, "counter_name": null,
            "quantity": {
                "schema_version": 7, "scope": "equipment_on_controlled_creatures",
                "reduction": "object_count", "literal_name": "Other Gear",
                "counter_name": null, "exclude_attached_object": false,
                "exclude_source": false, "mana_colors": [], "offset": 0, "multiplier": 1,
                "query": {
                    "zones": ["battlefield"], "types_all": ["artifact"],
                    "subtypes_all": ["equipment"], "types_any": [], "controller": null,
                    "owner": null, "colors_all": [], "colors_any": [], "tapped": null,
                    "known_to_actor": null, "token": null, "keywords_all": [],
                    "excluded_types": [], "exclude_ref": null, "include_phased_out": false,
                    "supertypes_all": []
                }
            }
        });
        assert_eq!(
            lower_continuous_public_condition(&raw, 6, true).unwrap(),
            PublicCondition::NamedEquipmentOnControlledCreature { name: "Other Gear".into() }
        );
        assert!(lower_continuous_public_condition(&raw, 5, true).is_err());
        assert!(lower_continuous_public_condition(&raw, 6, false).is_err());
        for (path, value) in [
            ("/amount", json!(2)),
            ("/quantity/literal_name", json!(" ")),
            ("/quantity/exclude_source", json!(true)),
            ("/quantity/offset", json!(1)),
            ("/quantity/query/subtypes_all", json!(["aura"])),
            ("/quantity/query/tapped", json!(true)),
        ] {
            let mut bad = raw.clone();
            *bad.pointer_mut(path).unwrap() = value;
            assert!(lower_continuous_public_condition(&bad, 6, true).is_err(), "{path}");
        }
    }

    #[test]
    fn lowers_permanent_color_is_most_common_corpus_envelopes() {
        for (sym, expected) in [
            ("W", ManaColor::White),
            ("U", ManaColor::Blue),
            ("B", ManaColor::Black),
            ("R", ManaColor::Red),
            ("G", ManaColor::Green),
        ] {
            let raw = json!({
                "amount": 1,
                "counter_name": null,
                "fact": "permanent_color_is_most_common",
                "fact_parameter": sym,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 7
            });
            let cond = lower_continuous_public_condition(&raw, 6, false).expect("valid condition");
            assert_eq!(
                cond,
                PublicCondition::PermanentColorIsMostCommon { color: expected }
            );
            assert!(lower_continuous_public_condition(&raw, 5, false).is_err());
        }

        let colorless = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "permanent_color_is_most_common",
            "fact_parameter": "C",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 7
        });
        assert!(lower_continuous_public_condition(&colorless, 6, false).is_err());

        let bad_amount = json!({
            "amount": 2,
            "counter_name": null,
            "fact": "permanent_color_is_most_common",
            "fact_parameter": "G",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 7
        });
        assert!(lower_continuous_public_condition(&bad_amount, 6, false).is_err());
    }

    #[test]
    fn lowers_source_attacked_this_turn_corpus_envelope() {
        let raw = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "source_attacked_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        let cond = lower_continuous_public_condition(&raw, 6, false).expect("valid condition");
        assert_eq!(cond, PublicCondition::SourceAttackedThisTurn);
        assert!(lower_continuous_public_condition(&raw, 5, false).is_err());

        let bad_amount = json!({
            "amount": 2,
            "counter_name": null,
            "fact": "source_attacked_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_continuous_public_condition(&bad_amount, 6, false).is_err());

        let bad_param = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "source_attacked_this_turn",
            "fact_parameter": "G",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_continuous_public_condition(&bad_param, 6, false).is_err());
    }

    #[test]
    fn lowers_controller_creature_numeric_exists_variants() {
        let power_at_least = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_creature_numeric_exists",
            "predicate": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "commander": null,
                "controller": null,
                "exclude_ref": null,
                "excluded_controllers": [],
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "keywords_none": [],
                "known_to_actor": null,
                "minimum_color_count": null,
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_least",
                    "value": 4
                },
                "owner": null,
                "state_predicate": null,
                "subtypes_all": [],
                "subtypes_any": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "quantity": null,
            "schema_version": 5
        });
        assert_eq!(
            lower_continuous_public_condition(&power_at_least, 6, false).expect("valid condition"),
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: EffectiveStat::Power,
                comparison: NumericComparison::AtLeast,
                value: 4,
                exclude_source: false,
            }
        );

        let mut toughness_excl = power_at_least.clone();
        toughness_excl["predicate"]["exclude_ref"] = json!("$source.zone_object");
        toughness_excl["predicate"]["numeric_characteristic"] = json!({
            "characteristic": "toughness",
            "comparison": "at_most",
            "value": 2
        });
        assert_eq!(
            lower_continuous_public_condition(&toughness_excl, 6, false).expect("valid condition"),
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: EffectiveStat::Toughness,
                comparison: NumericComparison::AtMost,
                value: 2,
                exclude_source: true,
            }
        );

        let mut negative = power_at_least;
        negative["predicate"]["numeric_characteristic"]["value"] = json!(-1);
        assert!(lower_continuous_public_condition(&negative, 6, false).is_err());
    }

    #[test]
    fn lowers_public_power_aggregate_at_least_sum_and_distinct_count() {
        let sum_raw = json!({
            "aggregate": {
                "characteristic": "power",
                "controller_relation": "source_controller",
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
                "reduction": "sum",
                "schema_version": 1
            },
            "amount": 10,
            "counter_name": null,
            "kind": "public_power_aggregate_at_least",
            "schema_version": 9
        });
        assert_eq!(
            lower_continuous_public_condition(&sum_raw, 6, false).expect("valid sum"),
            PublicCondition::PublicPowerAggregateAtLeast {
                characteristic: EffectiveStat::Power,
                reduction: PowerAggregateReduction::Sum,
                minimum: 10,
            }
        );

        let mut distinct_raw = sum_raw.clone();
        distinct_raw["aggregate"]["reduction"] = json!("distinct_count");
        distinct_raw["aggregate"]["schema_version"] = json!(2);
        distinct_raw["amount"] = json!(3);
        assert_eq!(
            lower_continuous_public_condition(&distinct_raw, 6, false).expect("valid distinct"),
            PublicCondition::PublicPowerAggregateAtLeast {
                characteristic: EffectiveStat::Power,
                reduction: PowerAggregateReduction::DistinctCount,
                minimum: 3,
            }
        );

        let mut zero_amount = sum_raw;
        zero_amount["amount"] = json!(0);
        assert!(lower_continuous_public_condition(&zero_amount, 6, false).is_err());
    }

    #[test]
    fn lowers_controller_more_life_and_max_speed_and_existing_nonland_entered() {
        let more_life = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_more_life_than_opponent",
            "schema_version": 1
        });
        assert_eq!(
            lower_continuous_public_condition(&more_life, 6, false).expect("valid more life"),
            PublicCondition::ControllerMoreLifeThanOpponent
        );

        let max_speed = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_max_speed",
            "schema_version": 1
        });
        assert_eq!(
            lower_continuous_public_condition(&max_speed, 6, false).expect("valid max speed"),
            PublicCondition::ControllerMaxSpeed
        );

        let nonland = json!({
            "amount": 2,
            "counter_name": null,
            "fact": "controller_nonland_permanents_entered_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert_eq!(
            lower_continuous_public_condition(&nonland, 6, false).expect("valid nonland entered"),
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                        scope: ZoneScope::Controller,
                        card_type: None,
                        exclude_lands: true,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 2,
            }
        );
    }

    #[test]
    fn p32_lowers_public_state_keywords_v7_with_six_keys_and_cap_conditional() {
        use crate::lower_continuous;
        use crate::{CAP_CONDITIONAL, EVENT_EVALUATE};
        use np_lowering_input::context::LoweringContext;
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
        use np_card_program::artifacts::AbilityKind;

        let type_line = "Creature — Angel";
        let oracle_text =
            "Flying\nAs long as Pristine Angel is untapped, it has protection from artifacts and from all colors.";
        let rec = CardRecord {
            oracle_id: "test-pristine-angel".into(),
            name: "Pristine Angel".into(),
            layout: "normal".into(),
            type_line: type_line.into(),
            oracle_text: oracle_text.into(),
            ..CardRecord::default()
        };
        let prog = CardProgram {
            oracle_id: "test-pristine-angel".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Pristine Angel".into(),
                type_line: type_line.into(),
                oracle_text: oracle_text.into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let handler = json!({
            "handler_id": "continuous.characteristics.public-state-keywords.v1",
            "schema_version": 7,
            "event": "characteristics.evaluate",
            "target": {
                "kind": "fixed_query",
                "target_controller": "any",
                "exclude_source": false,
                "types_all": [],
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"]
                }
            },
            "modifier": {
                "add_abilities": ["Protection"],
                "add_ability_fragments": [
                    { "kind": "protection", "value": { "quality": null, "quality_kind": "everything", "schema_version": 1 } }
                ],
                "power": 0,
                "toughness": 0
            },
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "source_attacked_this_turn",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            }
        });
        let ability = AbilityIR {
            key: "static:front:1".into(),
            ability_id: "static:front:1".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![CAP_CONDITIONAL.to_string()],
            handlers: vec![handler],
            ..AbilityIR::default()
        };
        let kind = lower_continuous(&ctx, &ability, &crate::test_hooks())
            .expect("v7 public-state-keywords should lower with CAP_CONDITIONAL")
            .expect("should match continuous");
        assert!(matches!(
            kind,
            AbilityKind::QualifiedContinuous { modifier } if !modifier.protection.is_empty()
        ));

        // Missing CAP_CONDITIONAL must fail closed.
        let mut no_cap = ability.clone();
        no_cap.capability_dependencies.clear();
        assert!(lower_continuous(&ctx, &no_cap, &crate::test_hooks()).is_err());

        // Below v6 must fail closed.
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_continuous(&ctx_v5, &ability, &crate::test_hooks()).is_err());
    }
}
