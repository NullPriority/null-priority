//! Query, sum-quantity, receiver, and fixed-query modifier lowering helpers.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64,
    is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::lower_public_query;

use np_card_program::artifacts::{AbilityKind, CardType, Keyword};
use np_card_program::artifacts::continuous::{
    ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
};
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ObjectPredicate, ObjectStatePredicate,
};
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction, is_creature_predicate,
};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

use super::CAP_FIXED_ANTHEM;
use super::common::{
    ATTACHED_REDUCTION_KEYS, COUNT_QUERY_KEYS, ContinuousQualifiers, FIXED_QUERY_TARGET_KEYS,
    RecipientKind, SUM_QUANTITY_KEYS, build_envelope, build_modifier, empty_modifier,
    enchanted_condition, equipped_condition, has_exact_keys, merge_conditions,
    parse_controller_or_owner,
    qualified_from_parts, require_capabilities,
};
use super::attachment::is_empty_array;

/// Fold a singleton `subtypes_all` into `subtypes_any` when `subtypes_any` is empty,
/// matching `lowering::quantities::lower_quantity_predicate`.
fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Option<Value>> {
    let Some(map) = raw.as_object() else {
        return Ok(None);
    };
    let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) else {
        return Ok(None);
    };
    if subtypes_all.is_empty() {
        return Ok(None);
    }
    let has_subtypes_any = map
        .get("subtypes_any")
        .and_then(Value::as_array)
        .is_some_and(|values| !values.is_empty());
    if subtypes_all.len() != 1 || has_subtypes_any {
        return Err(LoweringError::native(
            "continuous predicate supports a singleton required subtype or a subtype union",
        ));
    }
    let mut cloned = map.clone();
    cloned.insert(
        "subtypes_any".to_string(),
        Value::Array(subtypes_all.clone()),
    );
    cloned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
    Ok(Some(Value::Object(cloned)))
}


fn branch_is_creature_or_subtype_only(branch: &ObjectPredicate) -> bool {
    if branch.power.is_some() || branch.types_none.contains(&CardType::Creature) {
        return false;
    }
    is_creature_predicate(branch)
        || (branch.types_all.is_empty()
            && branch.types_any.is_empty()
            && (!branch.subtypes_all.is_empty() || !branch.subtypes_any.is_empty()))
}


fn can_narrow_to_creature_for_stats(predicate: &ObjectPredicate) -> bool {
    if predicate.power.is_some()
        || predicate.zones.as_slice() != [Zone::Battlefield]
        || !predicate.types_all.is_empty()
        || !predicate.types_any.is_empty()
        || predicate.types_none.contains(&CardType::Creature)
    {
        return false;
    }
    if predicate.any_of.is_empty() {
        !predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty()
    } else {
        predicate
            .any_of
            .iter()
            .all(branch_is_creature_or_subtype_only)
    }
}


pub fn try_lower_sum_quantity_terms(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<Option<Vec<QueryQuantity>>> {
    let Some(map) = raw.as_object() else {
        return Ok(None);
    };
    if map.get("reduction").and_then(Value::as_str) != Some("sum_quantities") {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "sum_quantities requires schema-v6",
        ));
    }
    let checked = has_exact_keys(
        raw,
        SUM_QUANTITY_KEYS,
        "unsupported public object-count envelope",
    )?;
    if exact_u64(&checked["schema_version"], "quantity.schema_version")? != 3
        || exact_str(&checked["scope"], "quantity.scope")? != "controller_zone"
        || !checked["counter_name"].is_null()
        || !checked["query"].is_null()
        || exact_bool(
            &checked["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )?
        || exact_bool(&checked["exclude_source"], "quantity.exclude_source")?
        || !is_empty_array(&checked["mana_colors"])
        || exact_i32(&checked["multiplier"], "quantity.multiplier")? != 1
        || exact_i32(&checked["offset"], "quantity.offset")? != 0
    {
        return Err(LoweringError::native(
            "unsupported public object-count envelope",
        ));
    }
    let raw_terms = checked["terms"]
        .as_array()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if !(2..=8).contains(&raw_terms.len()) {
        return Err(LoweringError::native(
            "sum_quantities requires 2 to 8 additive terms",
        ));
    }
    let mut terms = Vec::with_capacity(raw_terms.len());
    for raw_term in raw_terms {
        let qty = lower_continuous_query(raw_term, schema_version)?;
        if qty.predicate.power.is_some() {
            return Err(LoweringError::native(
                "sum_quantities term cannot recurse through completed P/T",
            ));
        }
        terms.push(qty);
    }
    Ok(Some(terms))
}


#[allow(clippy::too_many_arguments)]
pub fn build_sum_quantity_group(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    condition: Option<PublicCondition>,
    power_per: i32,
    toughness_per: i32,
    exclude_recipient_from_quantity: bool,
    keywords: Vec<Keyword>,
    terms: Vec<QueryQuantity>,
) -> LoweringResult<AbilityKind> {
    let mut modifiers = Vec::with_capacity(terms.len());
    for (idx, quantity) in terms.into_iter().enumerate() {
        let base = ContinuousModifier {
            recipients: recipients.clone(),
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: if idx == 0 {
                    keywords.clone()
                } else {
                    Vec::new()
                },
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };
        modifiers.push(qualified_from_parts(
            base,
            ContinuousQualifiers {
                condition: condition.clone(),
                quantity: Some(QuantityModifier {
                    quantity,
                    power_per,
                    toughness_per,
                }),
                exclude_recipient_from_quantity,
                ..ContinuousQualifiers::default()
            },
        ));
    }
    QualifiedContinuousModifier::validate_group(&modifiers, ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers })
}


pub fn is_attached_distinct_colors_query(raw: &Value) -> LoweringResult<bool> {
    let Some(map) = raw.as_object() else {
        return Ok(false);
    };
    if map.get("scope").and_then(Value::as_str) != Some("attached_object")
        || map.get("reduction").and_then(Value::as_str) != Some("distinct_colors")
    {
        return Ok(false);
    }
    let checked = has_exact_keys(
        raw,
        ATTACHED_REDUCTION_KEYS,
        "unsupported public object-count envelope",
    )?;
    if exact_u64(&checked["schema_version"], "quantity.schema_version")? != 4
        || !checked["counter_name"].is_null()
        || !checked["query"].is_null()
        || exact_bool(
            &checked["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )?
        || exact_bool(&checked["exclude_source"], "quantity.exclude_source")?
        || !is_empty_array(&checked["mana_colors"])
        || exact_i32(&checked["multiplier"], "quantity.multiplier")? != 1
        || exact_i32(&checked["offset"], "quantity.offset")? != 0
    {
        return Err(LoweringError::native(
            "unsupported public object-count envelope",
        ));
    }
    Ok(true)
}


pub fn lower_attached_quantity(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<(QueryQuantity, bool)> {
    if schema_version >= 6
        && let Some(map) = raw.as_object()
        && COUNT_QUERY_KEYS.iter().all(|key| map.contains_key(*key))
        && map.len() == COUNT_QUERY_KEYS.len()
        && is_version_one(&map["schema_version"])
        && map["counter_name"].is_null()
        && exact_bool(
            &map["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )
        .ok()
            == Some(true)
        && exact_bool(&map["exclude_source"], "quantity.exclude_source").ok() == Some(false)
    {
        let mut cloned = map.clone();
        cloned.insert("exclude_attached_object".to_string(), Value::Bool(false));
        let quantity = lower_continuous_query(&Value::Object(cloned), schema_version)?;
        if quantity.domain != QueryDomain::Battlefield {
            return Err(LoweringError::native(
                "exclude_attached_object requires a battlefield quantity domain",
            ));
        }
        return Ok((quantity, true));
    }
    // Attached Auras/Equipment may encode "other creatures you control" with
    // `exclude_source: true` on a `named_counter_total` query (e.g. Gleam of
    // Authority). Bind that exclusion to the attached recipient, not the Aura.
    if schema_version >= 6
        && let Some(map) = raw.as_object()
        && map.get("reduction").and_then(Value::as_str) == Some("named_counter_total")
        && map.get("exclude_source").and_then(Value::as_bool) == Some(true)
        && map.get("exclude_attached_object").and_then(Value::as_bool) == Some(false)
    {
        let mut cloned = map.clone();
        cloned.insert("exclude_source".to_string(), Value::Bool(false));
        let quantity = lower_continuous_query(&Value::Object(cloned), schema_version)?;
        if quantity.domain != QueryDomain::Battlefield {
            return Err(LoweringError::native(
                "named_counter_total recipient exclusion requires a battlefield quantity domain",
            ));
        }
        return Ok((quantity, true));
    }
    Ok((lower_continuous_query(raw, schema_version)?, false))
}


pub fn lower_continuous_query(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    if let Ok(quantity) = lower_public_query(raw, schema_version) {
        return Ok(quantity);
    }
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if !COUNT_QUERY_KEYS.iter().all(|key| map.contains_key(*key))
        || map.len() != COUNT_QUERY_KEYS.len()
        || !is_version_one(&map["schema_version"])
        || !map["counter_name"].is_null()
        || exact_bool(
            &map["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )
        .ok()
            != Some(false)
        || exact_str(&map["scope"], "quantity.scope").ok() != Some("opponent_zones")
    {
        return lower_public_query(raw, schema_version);
    }
    let exclude_source = exact_bool(&map["exclude_source"], "quantity.exclude_source")?;
    let raw_query = &map["query"];
    let folded = fold_singleton_subtypes_all(raw_query)?;
    let query_ref = folded.as_ref().unwrap_or(raw_query);
    let predicate = lower_object_predicate_ext(
        query_ref,
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Opponent),
        Some(exclude_source),
        schema_version,
        schema_version >= 6,
        false,
        false,
    )?;
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}


pub fn lower_conditional_receiver(
    raw: &Value,
    controller: ControllerRelation,
    exclude_source: bool,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<(ObjectPredicate, Option<PublicCondition>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("conditional receiver must be a mapping"))?;
    let mut condition = None;
    let mut working = if let Some(state_val) = map.get("state_predicate") {
        if !state_val.is_null() {
            let state = state_val.as_object().ok_or_else(|| {
                LoweringError::native("unrepresented stable attachment condition on recipient")
            })?;
            let other_fields_default = |skip: &str| {
                state.iter().all(|(key, value)| match key.as_str() {
                    k if k == skip => true,
                    "entered_this_turn" => value.as_bool() == Some(false) || value.is_null(),
                    _ => value.is_null(),
                })
            };
            let is_equipped = state.get("equipped").and_then(Value::as_bool) == Some(true)
                && other_fields_default("equipped");
            if is_equipped {
                let mut cloned = map.clone();
                cloned.insert("state_predicate".to_string(), Value::Null);
                condition = Some(equipped_condition(ConditionSubject::Recipient));
                Value::Object(cloned)
            } else if schema_version >= 6 {
                let mut guards: Vec<PublicCondition> = Vec::new();
                let mut passthrough = Map::new();
                let mut tapped_override: Option<bool> = None;
                for (key, value) in state {
                    if value.is_null() {
                        continue;
                    }
                    match key.as_str() {
                        "equipped" if value.as_bool() == Some(true) => {
                            guards.push(equipped_condition(ConditionSubject::Recipient));
                        }
                        "enchanted" if value.as_bool() == Some(true) => {
                            guards.push(enchanted_condition(ConditionSubject::Recipient));
                        }
                        "modified" if value.as_bool() == Some(true) => {
                            // Attachment and counter facts are available on the live
                            // recipient, not on the earlier type-only projection.
                            guards.push(PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Recipient,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    state_predicate: Some(ObjectStatePredicate {
                                        modified: Some(true),
                                        ..ObjectStatePredicate::default()
                                    }),
                                    ..ObjectPredicate::default()
                                },
                            });
                        }
                        "blocking" if value.as_bool() == Some(true) => {
                            guards.push(PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Recipient,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    combat_state: Some(CombatStateFilter::Blocking),
                                    ..ObjectPredicate::default()
                                },
                            });
                        }
                        "attacking" => {
                            let Some(attacking) = value.as_bool() else {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            };
                            let filter = if attacking {
                                CombatStateFilter::Attacking
                            } else {
                                CombatStateFilter::Nonattacking
                            };
                            guards.push(PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Recipient,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    combat_state: Some(filter),
                                    ..ObjectPredicate::default()
                                },
                            });
                        }
                        "entered_this_turn" => match value.as_bool() {
                            Some(false) => {}
                            Some(true) => {
                                guards.push(PublicCondition::ObjectMatches {
                                    subject: ConditionSubject::Recipient,
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        state_predicate: Some(ObjectStatePredicate {
                                            entered_this_turn: Some(true),
                                            ..ObjectStatePredicate::default()
                                        }),
                                        ..ObjectPredicate::default()
                                    },
                                });
                            }
                            None => {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            }
                        },
                        "tapped" if map.get("tapped").is_none_or(Value::is_null) => {
                            let Some(tapped) = value.as_bool() else {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            };
                            tapped_override = Some(tapped);
                        }
                        "face_down" if value.as_bool().is_some() => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        "minimum_total_counter_count" if value.as_u64() == Some(1) => {
                            passthrough.insert("has_any_counter".to_string(), Value::Bool(true));
                        }
                        "counter_name" if value.as_str().is_some() => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        "minimum_counter_count" if value.as_u64().is_some_and(|n| n >= 1) => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        _ => {
                            return Err(LoweringError::native(
                                "unrepresented stable attachment condition on recipient",
                            ));
                        }
                    }
                }
                if passthrough.contains_key("minimum_counter_count")
                    && !passthrough.contains_key("counter_name")
                {
                    return Err(LoweringError::native(
                        "unrepresented stable attachment condition on recipient",
                    ));
                }
                condition = match guards.len() {
                    0 => None,
                    1 => Some(guards.pop().expect("len checked")),
                    _ => Some(PublicCondition::All { conditions: guards }),
                };
                let mut cloned = map.clone();
                if passthrough.is_empty() {
                    cloned.insert("state_predicate".to_string(), Value::Null);
                } else {
                    cloned.insert("state_predicate".to_string(), Value::Object(passthrough));
                }
                if let Some(tapped) = tapped_override {
                    cloned.insert("tapped".to_string(), Value::Bool(tapped));
                }
                Value::Object(cloned)
            } else {
                return Err(LoweringError::native(
                    "unrepresented stable attachment condition on recipient",
                ));
            }
        } else {
            raw.clone()
        }
    } else {
        raw.clone()
    };

    let exact_subtype_intersection = schema_version >= 6
        && working["types_all"] == serde_json::json!(["creature"])
        && working["subtypes_all"].as_array().is_some_and(|subtypes| subtypes.len() > 1)
        && working.get("subtypes_any").is_none_or(|subtypes| is_empty_array(subtypes));
    if !exact_subtype_intersection && let Some(folded) = fold_singleton_subtypes_all(&working)? {
        working = folded;
    }

    let predicate = lower_object_predicate_ext(
        &working,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        schema_version,
        allow_token || schema_version >= 6,
        false,
        false,
    )?;
    if predicate.power.is_some() && schema_version < 6 {
        return Err(LoweringError::native(
            "live recipient needs earlier-stage facts",
        ));
    }
    Ok((predicate, condition))
}


pub fn lower_receivers(
    ctx: &LoweringContext<'_>,
    condition: &Value,
    recipient_kind: RecipientKind,
    allow_token: bool,
    require_creature: bool,
    allow_implicit_creature_for_stats: bool,
) -> LoweringResult<(RecipientBinding, Option<PublicCondition>)> {
    let map = has_exact_keys(
        condition,
        &["target_controller", "predicate", "exclude_source"],
        "unsupported fixed-query continuous recipient",
    )?;
    let (controller, owner) =
        parse_controller_or_owner(exact_str(&map["target_controller"], "target_controller")?)?;
    let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
    let (mut predicate, guard) = if ctx.schema_version >= 3 {
        lower_conditional_receiver(
            &map["predicate"],
            controller,
            exclude_source,
            ctx.schema_version,
            allow_token,
        )?
    } else {
        let folded = fold_singleton_subtypes_all(&map["predicate"])?;
        let query_ref = folded.as_ref().unwrap_or(&map["predicate"]);
        let predicate = lower_object_predicate_ext(
            query_ref,
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(exclude_source),
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        (predicate, None)
    };
    if let Some(owner_rel) = owner {
        predicate.owner = Some(owner_rel);
    }
    // Exact equivalence: if every `any_of` branch already restricts to creatures,
    // lifting `Creature` to top-level `types_all` preserves the matched set.
    if !is_creature_predicate(&predicate)
        && predicate.zones.as_slice() == [Zone::Battlefield]
        && !predicate.types_none.contains(&CardType::Creature)
        && !predicate.any_of.is_empty()
        && predicate.any_of.iter().all(is_creature_predicate)
    {
        predicate.types_all.push(CardType::Creature);
    } else if allow_implicit_creature_for_stats
        && !is_creature_predicate(&predicate)
        && can_narrow_to_creature_for_stats(&predicate)
    {
        // CR 208.3 / 613.4: Pure Layer 7c P/T modifiers have no effect on noncreature
        // permanents (`base_values` clears P/T when `!early.has_type(Creature)`), so
        // narrowing a subtype-only stat anthem (including `any_of` subtype unions) to
        // `Creature` is lossless. Keyword, protection, and ability grants must NOT
        // take this path.
        predicate.types_all.push(CardType::Creature);
    }
    let power_allowed =
        ctx.schema_version >= 6 && matches!(recipient_kind, RecipientKind::Battlefield);
    if (predicate.power.is_some() && !power_allowed)
        || (require_creature && !is_creature_predicate(&predicate))
    {
        return Err(LoweringError::native(
            "fixed modifier needs an earlier-stage creature predicate",
        ));
    }
    let binding = match recipient_kind {
        RecipientKind::Battlefield => RecipientBinding::Battlefield { predicate },
        RecipientKind::BattlefieldOfChosenColor => {
            RecipientBinding::BattlefieldOfChosenColor { predicate }
        }
        RecipientKind::BattlefieldOfChosenCreatureType => {
            RecipientBinding::BattlefieldOfChosenCreatureType { predicate }
        }
    };
    Ok((binding, guard))
}


#[allow(clippy::too_many_arguments)]
pub fn lower_fixed_query_modifier_with_decl(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    granted_abilities: Vec<GrantedAbility>,
    declaration_rules: Vec<DeclarationRestriction>,
    recipient_kind: RecipientKind,
    allow_token: bool,
    extra_condition: Option<PublicCondition>,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    let changes_stats = power != 0 || toughness != 0;
    if changes_stats {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let pure_stat_modifier = changes_stats
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
        && declaration_rules.is_empty();
    let can_split_mixed = ctx.schema_version >= 6
        && changes_stats
        && !pure_stat_modifier
        && declaration_rules.is_empty();
    let (recipients, guard) = lower_receivers(
        ctx,
        condition,
        recipient_kind,
        allow_token,
        changes_stats && !can_split_mixed,
        pure_stat_modifier,
    )?;
    let effective_condition = merge_conditions(extra_condition, guard);
    if ctx.schema_version == 6
        && declaration_rules == [DeclarationRestriction::CanAttackWithDefender]
        && !changes_stats && keywords.is_empty() && protection.is_empty() && granted_abilities.is_empty()
        && ability.has_capability(super::CAP_DEFENDER_PERMISSION)
        && effective_condition == Some(enchanted_condition(ConditionSubject::Recipient))
        && matches!(&recipients, RecipientBinding::Battlefield { .. })
        && recipients.predicate() == &(ObjectPredicate {
            zones: vec![Zone::Battlefield], subtypes_any: vec!["wall".into()], ..Default::default()
        })
        && super::common::is_attached_source(ctx, is_attached_source_fn)?
        && ctx.program.abilities.iter().any(|other| {
            ctx.is_current_face(other)
                && other.handlers.iter().any(|h| {
                    h.get("handler_id").and_then(Value::as_str) == Some("ability.static.enchant.typed.v2")
                        && h.pointer("/fragment/value/subtypes_any") == Some(&serde_json::json!(["wall"]))
                })
        })
    {
        // "Enchanted Wall" is this Aura's recipient, never every enchanted Wall.
        let mut predicate = recipients.predicate().clone();
        predicate.types_all.push(CardType::Creature);
        return build_envelope(
            ctx, RecipientBinding::AttachedObject { predicate }, empty_modifier(),
            ContinuousQualifiers { declaration_rules, ..Default::default() },
        );
    }
    if can_split_mixed && !is_creature_predicate(recipients.predicate()) {
        if !can_narrow_to_creature_for_stats(recipients.predicate()) {
            return Err(LoweringError::native(
                "fixed modifier needs an earlier-stage creature predicate",
            ));
        }
        // CR 208.3 / 613.4: Split mixed P/T + Layer 6 grants on subtype-only
        // predicates so P/T applies only to creatures while Kindred noncreatures
        // still receive granted keywords, protection, or abilities.
        let mut creature_pred = recipients.predicate().clone();
        creature_pred.types_all.push(CardType::Creature);
        let stat_recipients = match &recipients {
            RecipientBinding::Battlefield { .. } => RecipientBinding::Battlefield {
                predicate: creature_pred,
            },
            RecipientBinding::BattlefieldOfChosenColor { .. } => {
                RecipientBinding::BattlefieldOfChosenColor {
                    predicate: creature_pred,
                }
            }
            RecipientBinding::BattlefieldOfChosenCreatureType { .. } => {
                RecipientBinding::BattlefieldOfChosenCreatureType {
                    predicate: creature_pred,
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "fixed modifier needs an earlier-stage creature predicate",
                ));
            }
        };
        let stat_member = qualified_from_parts(
            ContinuousModifier {
                recipients: stat_recipients,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power,
                    toughness,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            },
            ContinuousQualifiers {
                condition: effective_condition.clone(),
                ..ContinuousQualifiers::default()
            },
        );
        let grant_modifier = build_modifier(0, 0, keywords, &protection, &granted_abilities)?;
        let grant_member = qualified_from_parts(
            ContinuousModifier {
                recipients,
                modifier: grant_modifier,
            },
            ContinuousQualifiers {
                condition: effective_condition,
                protection,
                granted_abilities,
                ..ContinuousQualifiers::default()
            },
        );
        let modifiers = vec![stat_member, grant_member];
        QualifiedContinuousModifier::validate_group(&modifiers, ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(AbilityKind::QualifiedContinuousGroup { modifiers });
    }
    let modifier = if !declaration_rules.is_empty()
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
        modifier,
        ContinuousQualifiers {
            condition: effective_condition,
            protection,
            granted_abilities,
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
}


#[allow(clippy::too_many_arguments)]
pub fn lower_fixed_query_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    granted_abilities: Vec<GrantedAbility>,
    recipient_kind: RecipientKind,
    allow_token: bool,
    extra_condition: Option<PublicCondition>,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        condition,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        Vec::new(),
        recipient_kind,
        allow_token,
        extra_condition,
        is_attached_source_fn,
    )
}


pub fn lower_fixed_query_target(
    target: &Value,
    required_controller: Option<&str>,
    require_exclude_source: Option<bool>,
) -> LoweringResult<Value> {
    let map = has_exact_keys(
        target,
        FIXED_QUERY_TARGET_KEYS,
        "unsupported fixed-query public-state target",
    )?;
    if exact_str(&map["kind"], "target.kind")? != "fixed_query" {
        return Err(LoweringError::native(
            "unsupported fixed-query public-state target",
        ));
    }
    if let Some(expected_ctrl) = required_controller {
        if exact_str(&map["target_controller"], "target.target_controller")? != expected_ctrl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its required controller scope",
            ));
        }
    }
    if let Some(expected_excl) = require_exclude_source {
        if exact_bool(&map["exclude_source"], "target.exclude_source")? != expected_excl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its source exclusion",
            ));
        }
    }
    let types_all = map["types_all"].as_array().ok_or_else(|| {
        LoweringError::native("conditional fixed-query target carries unsupported outer types_all")
    })?;
    if !types_all.is_empty() {
        return Err(LoweringError::native(
            "conditional fixed-query target carries unsupported outer types_all",
        ));
    }
    let mut query = Map::new();
    query.insert(
        "target_controller".to_string(),
        map["target_controller"].clone(),
    );
    query.insert("predicate".to_string(), map["predicate"].clone());
    query.insert("exclude_source".to_string(), map["exclude_source"].clone());
    Ok(Value::Object(query))
}

#[cfg(test)]
mod attached_quantity_tests {
    use super::*;

    #[test]
    fn modified_and_blocking_require_live_recipient_guards() {
        use serde_json::json;
        let lower = |state: Value, schema| {
            lower_conditional_receiver(
                &json!({
                    "zones": ["battlefield"], "types_all": ["creature"],
                    "state_predicate": state
                }),
                ControllerRelation::ContextController,
                true,
                schema,
                true,
            )
        };
        for key in ["modified", "blocking"] {
            let state = json!({(key): true, "entered_this_turn": false});
            let (recipient, guard) = lower(state.clone(), 6).unwrap();
            assert!(recipient.exclude_source);
            assert!(recipient.state_predicate.is_none());
            assert!(is_creature_predicate(&recipient));
            let guard = guard.unwrap();
            guard.validate_stable().unwrap();
            let PublicCondition::ObjectMatches {
                subject: ConditionSubject::Recipient,
                predicate,
            } = guard else { panic!("missing recipient condition") };
            if key == "modified" {
                assert_eq!(predicate.state_predicate.unwrap().modified, Some(true));
            } else {
                assert_eq!(predicate.combat_state, Some(CombatStateFilter::Blocking));
            }
            assert!(lower(state, 5).is_err());
            assert!(lower(json!({(key): "true"}), 6).is_err());
            assert!(lower(json!({(key): false}), 6).is_err());
            assert!(lower(json!({(key): true, "unknown": true}), 6).is_err());
        }
    }

    #[test]
    fn named_counter_exclusion_requires_both_flags() {
        for raw in [
            serde_json::json!({"reduction":"named_counter_total"}),
            serde_json::json!({"reduction":"named_counter_total","exclude_source":true}),
        ] {
            assert!(lower_attached_quantity(&raw, 6).is_err());
        }
    }
}
