//! Attack, block, and damage classifiers and combat trigger extensions.

pub(crate) mod damage_counter_spell_ext;
pub(crate) mod damage_damage_ext;
pub(crate) mod damage_dies_combat;

pub(crate) mod damage;
pub(crate) mod player_hit_results;
pub(crate) mod attack;
mod entry_or_attack;
pub(crate) mod attached_attack_counters;
pub(crate) mod participant_damage;
pub(crate) mod attack_or_target;
pub(crate) mod declared_attack_draw;
pub(crate) mod becomes_blocked;
pub(crate) mod blocks;
pub(crate) mod player_attacked;
pub(crate) mod renown;
pub(crate) mod unblocked;
pub(crate) mod legacy_attack_results;
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, ObjectStatePredicate};
use _np_rules_native::game::artifacts::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use _np_rules_native::game::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{AttackSubject, BlockSubject, DamageRecipientKind, InterveningCondition, SelfCombatDamageRecipient, SourceRoster, Timing};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};
use super::super::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;
use super::super::predicates::{lower_object_predicate_ext, parse_keyword};
use super::predicates::lower_attack_predicate;

use super::common::{all_exact, build_subscription, condition_opt, conjuncts, controller_clause, eligible_shell, exact_i32_value, exact_nonneg_i32_value, has_modal_body, is_atom, is_truthy_atom, json_exact_eq, non_null_opt, parse_bool_flag, parse_live_limit, parse_player_relation, source_object_clause};
use super::intervening::{PUBLIC_FACT_CONDITION_KEYS, QUERY_CONDITION_KEYS, fixed_public_condition, fixed_source_counter_condition, lower_creature_power_exists, lower_fixed_public_intervening, parse_battlefield_count_intervening, parse_source_counter_intervening};
use super::{COVERAGE_BATCH, COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING};

pub(crate) fn classify_block_counterpart_modifier(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<bool> {
    Ok(blocks::classify_self_block_counterpart_pair_multi(schema_version, ability)?.is_some())
}

fn lower_combat_public_fact_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let raw = fixed_public_condition(node, PUBLIC_FACT_CONDITION_KEYS)?;
    if raw.get("kind")?.as_str()? != "public_fact_at_least"
        || !raw.get("predicate")?.is_null()
        || !raw.get("quantity")?.is_null()
        || !raw.get("fact_parameter")?.is_null()
        || !matches!(exact_i32_value(raw.get("schema_version")?), Some(4 | 6))
    {
        return None;
    }
    let amount = exact_nonneg_i32_value(raw.get("amount")?)?;
    if amount <= 0 {
        return None;
    }
    let metric = match raw.get("fact")?.as_str()? {
        "controller_nonland_permanents_entered_this_turn" => TurnMetric::PermanentsEntered {
            scope: ZoneScope::Controller,
            card_type: None,
            exclude_lands: true,
        },
        "controller_artifacts_entered_this_turn" => TurnMetric::PermanentsEntered {
            scope: ZoneScope::Controller,
            card_type: Some(CardType::Artifact),
            exclude_lands: false,
        },
        "controller_committed_crime_this_turn" => TurnMetric::CommittedCrime {
            scope: ZoneScope::Controller,
        },
        _ => return None,
    };
    let condition = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(metric),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        minimum: amount,
    };
    condition.validate_stable().ok()?;
    Some(InterveningCondition::Public { condition })
}

fn lower_source_renowned_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let raw = fixed_public_condition(node, PUBLIC_FACT_CONDITION_KEYS)?;
    if raw.get("kind")?.as_str()? != "public_fact_at_least"
        || raw.get("fact")?.as_str()? != "source_renowned"
        || exact_nonneg_i32_value(raw.get("amount")?) != Some(1)
        || !raw.get("predicate")?.is_null()
        || !raw.get("quantity")?.is_null()
        || !raw.get("fact_parameter")?.is_null()
        || !matches!(exact_i32_value(raw.get("schema_version")?), Some(4 | 6))
    {
        return None;
    }
    Some(InterveningCondition::SourceRenowned)
}

pub(crate) fn is_attached_attack_opponent_modifier(schema_version: u16, ability: &AbilityIR) -> bool {
    schema_version >= 6
        && ability.event == "creature.attacks" && ability.active_zone == "battlefield"
        && ability.modes.is_empty() && non_null_opt(&ability.target_schema).is_none()
        && non_null_opt(&ability.trigger_limit).is_none()
        && !ability.has_coverage(COVERAGE_BATCH) && !ability.has_coverage(COVERAGE_INTERVENING)
        && ["attachment.reference.current_or_lki", "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
        && condition_opt(ability) == Some(&json!({
            "field":"source_attachment_target_ref", "op":"eq", "value":"$context.card",
        }))
        && ability.effects.as_slice() == [json!({
            "op":"modify_all_matching_permanents_until_end_of_turn",
            "other_attackers_opponent_bonus_version":1,
        })]
}

pub(crate) fn is_first_most_life_attack_combat(schema_version: u16, ability: &AbilityIR) -> bool {
    schema_version >= 6 && ability.event == "creature.attacks" && ability.active_zone == "battlefield"
        && ability.modes.is_empty() && non_null_opt(&ability.target_schema).is_none()
        && non_null_opt(&ability.trigger_limit).is_none() && !ability.has_coverage(COVERAGE_BATCH)
        && ["condition.history.fixed_public_query", "turn.phase.extra_combat_after_current",
            "turn.phase.extra_combat_after_first_most_life_attack", "permanent.tap_state.fixed_set"]
            .iter().all(|cap| ability.has_capability(cap))
        && condition_opt(ability) == Some(&json!({"all":[
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"first_source_declared_attack_this_turn","op":"eq","value":true},
            {"field":"source_currently_attacks_player_with_most_life","op":"truthy","value":true},
        ]}))
        && ability.effects.as_slice() == [json!({"op":"set_public_tap_state","tapped":false,
            "extra_combat_after_untap":{"schema_version":6,"attacking_creatures_after_most_life_attack":true},
        })]
}

pub(crate) fn is_equipped_attacker_power_damage(schema_version: u16, ability: &AbilityIR) -> bool {
    schema_version >= 6 && ability.event == "creature.attacks" && ability.active_zone == "battlefield"
        && ability.modes.is_empty() && non_null_opt(&ability.target_schema).is_none()
        && non_null_opt(&ability.trigger_limit).is_none()
        && !ability.has_coverage(COVERAGE_BATCH) && !ability.has_coverage(COVERAGE_INTERVENING)
        && ["attachment.reference.current_or_lki", "damage.amount.positive",
            "damage.result.equipped_attacker_power_to_defender", "damage.source.event_object_current_or_lki",
            "damage.source.stack_current_or_lki", "trigger.effect.fixed_event", "trigger.event.normalized_public_action"]
            .iter().all(|cap| ability.has_capability(cap))
        && condition_opt(ability) == Some(&json!({
            "field":"source_attachment_target_ref", "op":"eq", "value":"$context.card",
        }))
        && ability.effects.as_slice() == [json!({"op":"damage", "source":"$context.card",
            "target":"$context.defender", "equipped_attack_power_damage":1,
            "attacker":{"kind":"source_attachment","relation":"equipped_object",
                "required_card_type":"creature","schema_version":1}
        })]
}

fn source_attack_free_hand_spell(schema_version: u16, ability: &AbilityIR) -> bool {
    schema_version == 6 && ability.event == "creature.attacks" && ability.active_zone == "battlefield"
        && condition_opt(ability) == Some(&source_object_clause())
        && !ability.requires_arbiter && ability.trust_level == "trusted"
        && ability.modes.is_empty() && ability.handlers.is_empty()
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none() && ability.destination.is_none()
        && ability.capability_dependencies == ["casting.resolution.fixed_bounded_hand",
            "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
            "trigger.event.normalized_self_attack", "trigger.placement.apnap"]
        && ability.effects == [json!({
            "op":"choose_objects", "player":"$controller",
            "free_hand_spell_attack":{"optional":true,"origin":"hand","schema_version":1,
                "spell_types":["instant","sorcery"]}
        })]
}

pub(crate) fn lower_v6_attack_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if is_first_most_life_attack_combat(schema_version, ability) {
        return build_subscription(SourceRoster::Battlefield, Timing::Attack {
            subject: AttackSubject::SourceFirstAttackAtMostLife,
        }, false, None, None).map(Some);
    }
    if attached_attack_counters::matches_attack(schema_version, ability)
        || is_attached_attack_opponent_modifier(schema_version, ability)
        || is_equipped_attacker_power_damage(schema_version, ability)
    {
        return build_subscription(SourceRoster::Battlefield, Timing::Attack {
            subject: AttackSubject::SealedAttachedCreature,
        }, false, None, None).map(Some);
    }
    if source_attack_free_hand_spell(schema_version, ability) {
        return build_subscription(SourceRoster::Battlefield, Timing::Attack {
            subject: AttackSubject::Source,
        }, false, None, None).map(Some);
    }
    if let Some(event) = declared_attack_draw::lower_declaration_draw(schema_version, ability)? {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    if ability.event != "creature.attacks" {
        return Ok(None);
    }
    // Exact qualified batches own nested AND clauses and their associated guards.
    if schema_version >= 6
        && condition_opt(ability).is_some_and(attack::has_guarded_qualified_batch)
    {
        return attack::lower_w8_attack_trigger_or_error(schema_version, ability);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    if raw_limit.is_some() {
        return if parse_live_limit(raw_limit).is_some_and(|limit| limit.is_some()) {
            crate::lowering::triggers::combat::attack::lower_w8_attack_trigger_or_error(
                schema_version,
                ability,
            )
        } else {
            Ok(None)
        };
    }
    let Some(condition) = condition_opt(ability) else {
        if schema_version >= 6 && aggregate {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Attack {
                    subject: AttackSubject::QualifiedBatch {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                        controller_only: false,
                    },
                },
                true,
                None,
                None,
            )
            .map(Some);
        }
        return Ok(None);
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }

    let intervening_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (c.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition"))
                .then_some(i)
        })
        .collect();
    if intervening_indices.len() > 1 {
        return Ok(None);
    }
    let intervening = if let Some(&idx) = intervening_indices.first() {
        let guard = if let Some(guard) =
            attack::source_attack_power_guard(schema_version, ability, &clauses, clauses[idx])
        {
            guard
        } else if let Some(raw) = fixed_source_counter_condition(clauses[idx]) {
            let Some(guard) = parse_source_counter_intervening(raw) else {
                return Err(LoweringError::native(
                    "unsupported source_counter intervening condition on creature.attacks",
                ));
            };
            guard
        } else if let Some(raw) = fixed_public_condition(clauses[idx], QUERY_CONDITION_KEYS) {
            match parse_battlefield_count_intervening(schema_version, raw) {
                Ok(Some(guard)) => guard,
                Ok(None) => match lower_creature_power_exists(raw, schema_version, false) {
                    Ok(Some(guard)) => guard,
                    Ok(None) | Err(_) => match lower_fixed_public_intervening(schema_version, clauses[idx])
                        .or_else(|| lower_combat_public_fact_intervening(schema_version, clauses[idx]))
                    {
                        Some(guard) => guard,
                        None => return Ok(None),
                    },
                },
                Err(_) => match lower_fixed_public_intervening(schema_version, clauses[idx])
                    .or_else(|| lower_combat_public_fact_intervening(schema_version, clauses[idx]))
                {
                    Some(guard) => guard,
                    None => return Ok(None),
                },
            }
        } else if let Some(guard) = lower_fixed_public_intervening(schema_version, clauses[idx])
            .or_else(|| lower_combat_public_fact_intervening(schema_version, clauses[idx]))
            .or_else(|| lower_source_renowned_intervening(schema_version, clauses[idx]))
        {
            guard
        } else {
            return Ok(None);
        };
        if matches!(
            guard,
            InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast { minimum, .. }
            } if minimum <= 0
        ) {
            return Ok(None);
        }
        Some(guard)
    } else {
        None
    };

    let rest: Vec<&Value> = clauses
        .into_iter()
        .enumerate()
        .filter_map(|(i, c)| (!intervening_indices.contains(&i)).then_some(c))
        .collect();
    let src_clause = source_object_clause();
    let ctrl_clause = controller_clause();
    let has_src = rest.iter().any(|c| json_exact_eq(c, &src_clause));
    let count_indices: Vec<usize> = rest
        .iter()
        .enumerate()
        .filter_map(|(i, c)| is_atom(c, "attacker_count", "gte").is_some().then_some(i))
        .collect();

    if !count_indices.is_empty() {
        let first_combat_clause = json!({
            "field": "first_combat_phase_this_turn",
            "op": "truthy",
            "value": true,
        });
        if schema_version >= 6
            && intervening.is_none()
            && !has_src
            && count_indices.len() == 1
            && rest.len() == 3
            && rest.iter().any(|c| json_exact_eq(c, &ctrl_clause))
            && rest.iter().any(|c| json_exact_eq(c, &first_combat_clause))
            && let Some(val) = is_atom(rest[count_indices[0]], "attacker_count", "gte")
            && let Some(minimum) = exact_nonneg_i32_value(val).filter(|&n| (1..=u8::MAX as i32).contains(&n))
        {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Attack {
                    subject: AttackSubject::ControlledFirstCombat {
                        minimum: minimum as u8,
                    },
                },
                true,
                None,
                None,
            )
            .map(Some);
        }
        if aggregate {
            return Ok(None);
        }
        if !has_src {
            if intervening.is_none() {
                match crate::lowering::triggers::combat::attack::lower_w8_attack_trigger_or_error(
                    schema_version,
                    ability,
                ) {
                    Ok(Some(kind)) => return Ok(Some(kind)),
                    Err(err) => return Err(err),
                    Ok(None) => {}
                }
            }
            return Err(LoweringError::native(
                "controlled attack batch with minimum attacker_count has no AttackSubject variant",
            ));
        }
        if count_indices.len() != 1 || rest.len() != 2 {
            return Err(LoweringError::native(
                "self attack trigger with attacker_count requires exact [card == $source.ref, attacker_count >= N]",
            ));
        }
        let val = is_atom(rest[count_indices[0]], "attacker_count", "gte").expect("checked Some");
        let Some(minimum) = exact_nonneg_i32_value(val).filter(|&n| n > 0) else {
            return Err(LoweringError::native(
                "self attack trigger attacker_count must be a positive integer",
            ));
        };
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers {
                    minimum: minimum as u32,
                },
            },
            false,
            None,
            intervening,
        )
        .map(Some);
    }

    if intervening.is_some() {
        if !aggregate && rest.len() == 1 && has_src {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Attack {
                    subject: AttackSubject::Source,
                },
                false,
                None,
                intervening,
            )
            .map(Some);
        }
        if aggregate && rest.len() == 1 && json_exact_eq(rest[0], &ctrl_clause) {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Attack {
                    subject: AttackSubject::Controlled,
                },
                true,
                None,
                intervening,
            )
            .map(Some);
        }
        return Ok(None);
    }

    if rest.len() == 1 && json_exact_eq(rest[0], &ctrl_clause) {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            aggregate,
            None,
            None,
        )
        .map(Some);
    }
    let alone_ok = !aggregate
        && rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &ctrl_clause))
        && rest
            .iter()
            .any(|c| is_truthy_atom(c, "attacking_alone", true));
    if alone_ok {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::ControlledAlone,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let most_life_ok = !aggregate
        && rest.len() == 2
        && has_src
        && rest
            .iter()
            .any(|c| is_truthy_atom(c, "source_currently_attacks_player_with_most_life", true));
    if most_life_ok {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SourceAttackingMostLife,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let goaded_attacker_clause = json!({
        "field": "declared_attacker_is_goaded",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 1
        && json_exact_eq(rest[0], &goaded_attacker_clause)
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::QualifiedBatch {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        state_predicate: Some(ObjectStatePredicate {
                            goaded: Some(true),
                            ..ObjectStatePredicate::default()
                        }),
                        ..ObjectPredicate::default()
                    },
                    controller_only: false,
                },
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let creature_coattacker_clause = json!({
        "field": "declared_source_creature_coattacker",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && has_src
        && rest.iter().any(|c| json_exact_eq(c, &creature_coattacker_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers { minimum: 2 },
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let attached_target_clause = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    let first_combat_clause = json!({
        "field": "first_combat_phase_this_turn",
        "op": "truthy",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &attached_target_clause))
        && rest.iter().any(|c| json_exact_eq(c, &first_combat_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::AttachedFirstCombat,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let first_source_attack_clause = json!({
        "field": "first_source_declared_attack_this_turn",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && has_src
        && rest.iter().any(|c| json_exact_eq(c, &first_source_attack_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SourceFirstDeclaredAttackThisTurn,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let attacking_attached_player_clause = json!({
        "field": "source_attached_player",
        "op": "eq",
        "value": "$context.defender",
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 1
        && json_exact_eq(rest[0], &attacking_attached_player_clause)
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::AttackingAttachedPlayer,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let equipped_coattacker_clause = json!({
        "field": "declared_equipped_creature_coattacker",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &attached_target_clause))
        && rest.iter().any(|c| json_exact_eq(c, &equipped_coattacker_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::AttachedWithMinAttackers { minimum: 2 },
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let legendary_coattacker_clause = json!({
        "field": "declared_legendary_coattacker",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && has_src
        && rest.iter().any(|c| json_exact_eq(c, &legendary_coattacker_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SelfWithLegendaryCoAttacker,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let src_or_commander_alone_clause = json!({
        "field": "declared_source_or_controlled_commander_alone",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 1
        && json_exact_eq(rest[0], &src_or_commander_alone_clause)
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SourceOrControlledCommanderAlone,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let without_other_dinosaur_clause = json!({
        "field": "declared_without_other_controlled_dinosaur",
        "op": "eq",
        "value": true,
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && has_src
        && rest.iter().any(|c| json_exact_eq(c, &without_other_dinosaur_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SelfWithoutOtherControlledSubtype {
                    subtype: "dinosaur".to_string(),
                },
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let defending_player_clause = json!({
        "field": "defending_player",
        "op": "eq",
        "value": "$source.controller",
    });
    let attacked_pw_or_player_clause = json!({
        "field": "attacked_recipient_kind",
        "op": "in",
        "value": ["player", "planeswalker"],
    });
    if schema_version >= 6
        && !aggregate
        && rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &defending_player_clause))
        && rest.iter().any(|c| json_exact_eq(c, &attacked_pw_or_player_clause))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::DefendingPlayerOrPlaneswalker,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    if schema_version >= 6
        && aggregate
        && rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &ctrl_clause))
        && let Some(batch_clause) = rest.iter().find(|c| {
            c.get("field").and_then(Value::as_str) == Some("qualified_attack_match_count")
                && c.get("op").and_then(Value::as_str) == Some("gte")
                && c.get("value").and_then(exact_nonneg_i32_value) == Some(1)
        })
        && let Some(batch) = batch_clause.get("attack_batch").and_then(Value::as_object)
        && has_exact_keys(batch, &["exclude_source", "grouping", "minimum", "query", "schema_version"])
        && batch.get("exclude_source").and_then(Value::as_bool) == Some(false)
        && batch.get("grouping").and_then(Value::as_str) == Some("global")
        && batch.get("minimum").and_then(exact_nonneg_i32_value) == Some(1)
        && batch.get("schema_version").and_then(exact_i32_value) == Some(1)
        && let Ok(predicate) = lower_object_predicate_ext(
            &batch["query"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            schema_version,
            false,
            true,
            false,
        )
        && predicate.zones.as_slice() == [Zone::Battlefield]
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::QualifiedBatch {
                    predicate,
                    controller_only: true,
                },
            },
            true,
            None,
            None,
        )
        .map(Some);
    }
    if schema_version >= 6
        && rest.len() > 2
        && rest.iter().any(|c| json_exact_eq(c, &ctrl_clause))
        && let Some(predicate) = lower_attack_predicate(&rest, schema_version)
        && predicate.controller == ControllerRelation::ContextController
        && predicate.zones.as_slice() == [Zone::Battlefield]
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::QualifiedControlled { predicate },
            },
            aggregate,
            None,
            None,
        )
        .map(Some);
    }
    crate::lowering::triggers::combat::attack::lower_w8_attack_trigger_or_error(
        schema_version,
        ability,
    )
}

pub(super) fn lower_legacy_life_or_damage(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        false,
        false,
    ) {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    match ability.event.as_str() {
        "life.change" => {
            let mut recipient: Option<PlayerRelation> = None;
            let mut direction: Option<LifeDirection> = None;
            for clause in clauses {
                if recipient.is_none()
                    && let Some(rel) = parse_player_relation(clause, "player")
                {
                    recipient = Some(rel);
                } else if direction.is_none()
                    && let Some(val) = is_atom(clause, "direction", "eq")
                {
                    direction = match val.as_str() {
                        Some("gain") => Some(LifeDirection::Gain),
                        Some("loss") => Some(LifeDirection::Loss),
                        _ => return Ok(None),
                    };
                } else {
                    return Ok(None);
                }
            }
            let Some(direction) = direction else {
                return Ok(None);
            };
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::LifeChanged {
                    recipient: recipient.unwrap_or(PlayerRelation::Any),
                    direction,
                },
            }))
        }
        "damage.dealt" => {
            let mut saw_player = false;
            let mut recipient: Option<PlayerRelation> = None;
            let mut combat: Option<bool> = None;
            for clause in clauses {
                if !saw_player
                    && json_exact_eq(
                        clause,
                        &json!({"field": "target_kind", "op": "eq", "value": "player"}),
                    )
                {
                    saw_player = true;
                } else if recipient.is_none()
                    && let Some(rel) = parse_player_relation(clause, "target")
                {
                    recipient = Some(rel);
                } else if combat.is_none()
                    && let Some(flag) = parse_bool_flag(clause, "combat")
                {
                    combat = Some(flag);
                } else {
                    return Ok(None);
                }
            }
            if !saw_player {
                return Ok(None);
            }
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::DamageDealt {
                    recipient: recipient.unwrap_or(PlayerRelation::Any),
                    combat,
                },
            }))
        }
        _ => Ok(None),
    }
}

fn classify_self_block(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let condition = condition_opt(ability)?;
    if !json_exact_eq(condition, &source_object_clause()) {
        return None;
    }
    Some(Timing::Block {
        subject: BlockSubject::Source,
    })
}

fn classify_damage_recipient(rest: &[&Value]) -> Option<(DamageRecipientKind, bool)> {
    let target_player = json!({"field": "target_kind", "op": "eq", "value": "player"});
    let target_opponent = json!({"field": "target", "op": "ne", "value": "$source.controller"});
    let target_permanent = json!({"field": "target_kind", "op": "eq", "value": "permanent"});
    let target_types_creature =
        json!({"field": "target_types", "op": "contains_any", "value": ["creature"]});
    let target_types_pw =
        json!({"field": "target_types", "op": "contains_any", "value": ["planeswalker"]});
    let target_types_battle =
        json!({"field": "target_types", "op": "contains_any", "value": ["battle"]});
    let target_creature = json!({"all": [target_permanent.clone(), target_types_creature.clone()]});
    let target_pw = json!({"all": [target_permanent.clone(), target_types_pw.clone()]});
    let target_battle = json!({"all": [target_permanent.clone(), target_types_battle.clone()]});
    let target_player_or_pw = json!({"any": [target_player.clone(), target_pw.clone()]});
    let target_player_or_battle = json!({"any": [target_player.clone(), target_battle.clone()]});
    let target_player_or_pw_or_battle_flat =
        json!({"any": [target_player.clone(), target_pw.clone(), target_battle.clone()]});
    let target_player_or_pw_or_battle_grouped = json!({"any": [
        target_player.clone(),
        {"all": [
            target_permanent.clone(),
            {"field": "target_types", "op": "contains_any", "value": ["planeswalker", "battle"]},
        ]},
    ]});

    if rest.is_empty() {
        return Some((DamageRecipientKind::Any, false));
    }
    if rest.len() == 1 {
        let term = rest[0];
        if json_exact_eq(term, &target_player) {
            return Some((DamageRecipientKind::Player, false));
        }
        if json_exact_eq(term, &target_creature) {
            return Some((DamageRecipientKind::Creature, false));
        }
        if json_exact_eq(term, &target_pw) {
            return Some((DamageRecipientKind::Planeswalker, false));
        }
        if json_exact_eq(term, &target_battle) {
            return Some((DamageRecipientKind::Battle, false));
        }
        if json_exact_eq(term, &target_player_or_battle) {
            return Some((DamageRecipientKind::PlayerOrBattle, false));
        }
        if json_exact_eq(term, &target_player_or_pw) {
            return Some((DamageRecipientKind::PlayerOrPlaneswalker, false));
        }
        if json_exact_eq(term, &target_player_or_pw_or_battle_flat)
            || json_exact_eq(term, &target_player_or_pw_or_battle_grouped)
        {
            return Some((DamageRecipientKind::PlayerOrPlaneswalkerOrBattle, false));
        }
        return None;
    }
    if all_exact(rest, &[target_player, target_opponent]) {
        return Some((DamageRecipientKind::Player, true));
    }
    if all_exact(rest, &[target_permanent.clone(), target_types_creature]) {
        return Some((DamageRecipientKind::Creature, false));
    }
    if all_exact(rest, &[target_permanent.clone(), target_types_pw]) {
        return Some((DamageRecipientKind::Planeswalker, false));
    }
    if all_exact(rest, &[target_permanent, target_types_battle]) {
        return Some((DamageRecipientKind::Battle, false));
    }
    None
}

fn classify_self_damage_terms(
    is_self_event: bool,
    terms: &[&Value],
    has_limit: bool,
) -> Option<Timing> {
    let combat_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| parse_bool_flag(term, "combat").map(|_| i))
        .collect();
    if combat_indices.len() > 1 {
        return None;
    }
    let combat = combat_indices
        .first()
        .and_then(|&i| parse_bool_flag(terms[i], "combat"));

    let self_ref = json!({"field": "source", "op": "eq", "value": "$source.ref"});
    let self_incarnation = json!({"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"});
    let self_card = source_object_clause();
    let src_zone_bf = json!({"field": "source_zone", "op": "eq", "value": "battlefield"});
    let src_types_creature =
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]});
    let mut saw_ref = false;
    let mut saw_incarnation = false;
    let mut saw_card = false;
    let mut saw_source_zone = false;
    let mut saw_source_types = false;
    let mut source_indices = Vec::new();
    for (i, term) in terms.iter().enumerate() {
        if combat_indices.contains(&i) {
            continue;
        }
        if json_exact_eq(term, &self_ref) {
            if saw_ref {
                return None;
            }
            saw_ref = true;
            source_indices.push(i);
        } else if json_exact_eq(term, &self_incarnation) {
            if saw_incarnation {
                return None;
            }
            saw_incarnation = true;
            source_indices.push(i);
        } else if json_exact_eq(term, &self_card) {
            if saw_card {
                return None;
            }
            saw_card = true;
            source_indices.push(i);
        } else if combat == Some(true) && json_exact_eq(term, &src_zone_bf) {
            if saw_source_zone {
                return None;
            }
            saw_source_zone = true;
            source_indices.push(i);
        } else if combat == Some(true) && json_exact_eq(term, &src_types_creature) {
            if saw_source_types {
                return None;
            }
            saw_source_types = true;
            source_indices.push(i);
        }
    }
    let has_identity_anchor = saw_ref || saw_incarnation || saw_card;
    if is_self_event {
        if (saw_ref as usize + saw_incarnation as usize + saw_card as usize) > 2 {
            return None;
        }
    } else if !has_identity_anchor || (saw_card && (saw_ref || saw_incarnation)) {
        return None;
    }

    let rest: Vec<&Value> = terms
        .iter()
        .copied()
        .enumerate()
        .filter_map(|(i, term)| {
            (!combat_indices.contains(&i) && !source_indices.contains(&i)).then_some(term)
        })
        .collect();

    let (recipient, opponents_only) = classify_damage_recipient(&rest)?;
    if combat == Some(true) && !has_limit {
        match (recipient, opponents_only) {
            (DamageRecipientKind::Player, opp) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: opp,
                });
            }
            (DamageRecipientKind::PlayerOrBattle, false) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::PlayerOrBattle,
                    opponents_only: false,
                });
            }
            (DamageRecipientKind::PlayerOrPlaneswalker, false) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalker,
                    opponents_only: false,
                });
            }
            (DamageRecipientKind::PlayerOrPlaneswalkerOrBattle, false) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle,
                    opponents_only: false,
                });
            }
            _ => {}
        }
    }
    Some(Timing::SelfDamageDealt {
        recipient,
        combat,
        opponents_only,
    })
}

fn classify_self_damage_timing(ability: &AbilityIR, has_limit: bool) -> Option<Timing> {
    let is_self_event = ability.event == "damage.dealt.self";
    if (!is_self_event && ability.event != "damage.dealt") || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let condition = condition_opt(ability);
    let terms = conjuncts(condition);
    if condition.is_some() && terms.is_empty() {
        return None;
    }
    classify_self_damage_terms(is_self_event, &terms, has_limit)
}

fn classify_damage_dealt_to_self(ability: &AbilityIR) -> Option<Timing> {
    if ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let is_received = ability.event == "damage.received";
    let is_combat_received = ability.event == "combat.damage.received";
    let is_generic = ability.event == "damage.dealt";
    if !is_received && !is_combat_received && !is_generic {
        return None;
    }
    let condition = condition_opt(ability);
    let terms = conjuncts(condition);
    if condition.is_some() && terms.is_empty() {
        return None;
    }
    let target_self = json!({"field": "target", "op": "eq", "value": "$source.ref"});
    let mut saw_target = false;
    let mut combat: Option<bool> = is_combat_received.then_some(true);
    for term in terms {
        if !saw_target && json_exact_eq(term, &target_self) {
            saw_target = true;
        } else if let Some(flag) = parse_bool_flag(term, "combat") {
            if is_combat_received && !flag {
                return None;
            }
            if !is_combat_received && combat.is_some() {
                return None;
            }
            combat = Some(flag);
        } else {
            return None;
        }
    }
    if is_generic && !saw_target {
        return None;
    }
    Some(Timing::DamageDealtToSelf { combat })
}

fn classify_controlled_combat_damage_to_player(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "damage.dealt" || !ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let raw_terms = conjuncts(condition_opt(ability));
    if !(4..=7).contains(&raw_terms.len()) {
        return None;
    }
    let mut terms = Vec::with_capacity(raw_terms.len());
    let mut seen_amount_gte_one = false;
    for term in raw_terms {
        if is_atom(term, "amount", "gte").and_then(exact_i32_value) == Some(1) {
            if seen_amount_gte_one {
                return None;
            }
            seen_amount_gte_one = true;
            continue;
        }
        terms.push(term);
    }
    if !(4..=6).contains(&terms.len()) {
        return None;
    }
    let expected_full = [
        json!({"field": "source_controller", "op": "eq", "value": "$source.controller"}),
        json!({"field": "source_zone", "op": "eq", "value": "battlefield"}),
        json!({"field": "target_kind", "op": "eq", "value": "player"}),
        json!({"field": "combat", "op": "truthy", "value": true}),
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]}),
    ];
    let expected_no_zone = [
        json!({"field": "source_controller", "op": "eq", "value": "$source.controller"}),
        json!({"field": "target_kind", "op": "eq", "value": "player"}),
        json!({"field": "combat", "op": "truthy", "value": true}),
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]}),
    ];
    if all_exact(&terms, &expected_full) || all_exact(&terms, &expected_no_zone) {
        return Some(Timing::ControlledCombatDamageToPlayer {
            excluded_subtype: None,
            required_subtype: None,
        });
    }

    let negated_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| {
            term.as_object()
                .is_some_and(|map| map.len() == 1 && map.contains_key("not"))
                .then_some(i)
        })
        .collect();
    if negated_indices.len() != 1 {
        return None;
    }
    let neg_idx = negated_indices[0];
    let rest: Vec<&Value> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| (i != neg_idx).then_some(*term))
        .collect();
    if !all_exact(&rest, &expected_full) && !all_exact(&rest, &expected_no_zone) {
        return None;
    }
    let inner = terms[neg_idx].get("not")?;
    let values = is_atom(inner, "source_subtypes", "contains_any")?.as_array()?;
    if values.len() != 1 {
        return None;
    }
    let subtype = values[0].as_str()?;
    if !(1..=64).contains(&subtype.len())
        || !subtype
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
    {
        return None;
    }
    Some(Timing::ControlledCombatDamageToPlayer {
        excluded_subtype: Some(subtype.to_string()),
        required_subtype: None,
    })
}

fn classify_v6_block(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<Timing>> {
    if ability.event == "creature.becomes_blocked" {
        if ability.has_coverage(COVERAGE_BATCH) {
            return Ok(None);
        }
        return Ok(condition_opt(ability)
            .filter(|condition| json_exact_eq(condition, &source_object_clause()))
            .map(|_| Timing::Block {
                subject: BlockSubject::SourceBecomesBlocked,
            }));
    }
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::Any,
        }));
    };
    if json_exact_eq(condition, &controller_clause()) {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::Controlled,
        }));
    }
    let attached_block = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    if json_exact_eq(condition, &attached_block) {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::AttachedBlocker,
        }));
    }
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }
    let src = source_object_clause();
    let src_count = clauses
        .iter()
        .filter(|clause| json_exact_eq(clause, &src))
        .count();
    if src_count != 1 || clauses.len() < 2 {
        return Ok(None);
    }
    let blocked_attacker_clause = json!({
        "field": "blocked_attacker",
        "op": "truthy",
        "value": true,
    });
    let mut saw_blocked_attacker = false;
    let mut attacker: Option<ObjectPredicate> = None;
    for clause in clauses {
        if json_exact_eq(clause, &src) {
            continue;
        }
        if json_exact_eq(clause, &blocked_attacker_clause) {
            if saw_blocked_attacker {
                return Ok(None);
            }
            saw_blocked_attacker = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "blocked_attacker_keywords", "contains_any") {
            if attacker.is_some() {
                return Ok(None);
            }
            let Some(arr) = val.as_array() else {
                return Ok(None);
            };
            if arr.len() != 1 {
                return Ok(None);
            }
            let Some(kw_raw) = arr[0].as_str() else {
                return Ok(None);
            };
            let Ok(keyword) = parse_keyword(kw_raw) else {
                return Ok(None);
            };
            attacker = Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                keywords_all: vec![keyword],
                ..ObjectPredicate::default()
            });
            continue;
        }
        if let Some(map) = clause.as_object()
            && has_exact_keys(map, &["field", "op", "value", "query"])
            && map.get("field").and_then(Value::as_str) == Some("block_counterpart_matches")
            && map.get("op").and_then(Value::as_str) == Some("eq")
            && map.get("value").and_then(Value::as_bool) == Some(true)
        {
            if attacker.is_some() {
                return Ok(None);
            }
            let query = &map["query"];
            let predicate = lower_object_predicate_ext(
                query,
                Some(&[Zone::Battlefield]),
                None,
                None,
                schema_version,
                false,
                true,
                false,
            )?;
            attacker = Some(predicate);
            continue;
        }
        return Ok(None);
    }
    if !saw_blocked_attacker && attacker.is_none() {
        return Ok(None);
    }
    Ok(Some(Timing::BlockPair { attacker }))
}

fn classify_self_blocks_or_becomes_blocked_multi(ability: &AbilityIR) -> Option<Timing> {
    if !matches!(
        ability.event.as_str(),
        "creature.blocks" | "creature.becomes_blocked"
    ) || ability.has_coverage(COVERAGE_BATCH)
        || !(ability.has_coverage(COVERAGE_MULTI_EVENT) || ability.has_coverage(COVERAGE_FRAGMENT))
    {
        return None;
    }
    let map = condition_opt(ability)?.as_object()?;
    if !has_exact_keys(map, &["event_subscriptions"]) {
        return None;
    }
    let entries = map.get("event_subscriptions")?.as_array()?;
    if entries.len() != 2 {
        return None;
    }
    let src = source_object_clause();
    let attached = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    let mut subject: Option<BlockSubject> = None;
    let mut saw_blocks = false;
    let mut saw_becomes_blocked = false;
    for entry in entries {
        let entry_map = entry.as_object()?;
        if !has_exact_keys(entry_map, &["event", "condition"]) {
            return None;
        }
        let branch_subject = if json_exact_eq(&entry_map["condition"], &src) {
            BlockSubject::SourceBlocksOrBecomesBlocked
        } else if json_exact_eq(&entry_map["condition"], &attached) {
            BlockSubject::AttachedCreature
        } else {
            return None;
        };
        match subject {
            None => subject = Some(branch_subject),
            Some(prev) if prev == branch_subject => {}
            Some(_) => return None,
        }
        match entry_map["event"].as_str()? {
            "creature.blocks" if !saw_blocks => saw_blocks = true,
            "creature.becomes_blocked" if !saw_becomes_blocked => saw_becomes_blocked = true,
            _ => return None,
        }
    }
    (saw_blocks && saw_becomes_blocked).then_some(Timing::Block { subject: subject? })
}

/// CR 603.2 and 603.10: each damage occurrence and the source's death are
/// separate events. The death branch uses the pre-transition source roster.
fn self_combat_damage_or_death(ability: &AbilityIR) -> Option<TriggerEvent> {
    use _np_rules_native::game::events::{Cardinality, SubjectRelation, Subscription, ZoneTiming};

    if ability.event != "damage.dealt"
        || ability.template_id() != Some("fixed-typed-effect-public-multi-event-trigger-v1")
        || !ability.has_coverage(COVERAGE_FRAGMENT)
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.modes.is_empty()
        || !ability.has_capability("trigger.subscription.fixed_multi_event")
        || !ability.has_capability("trigger.event.normalized_damage")
        || !ability.has_capability("trigger.event.normalized_zone_change")
    {
        return None;
    }
    let source = source_object_clause();
    let expected = json!({"event_subscriptions": [
        {"event": "damage.dealt", "condition": {"all": [
            source,
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": true}
        ]}},
        {"event": "creature.dies", "condition": source}
    ]});
    if !json_exact_eq(condition_opt(ability)?, &expected) {
        return None;
    }
    let each = |timing| Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    let event = TriggerEvent::Subscriptions(vec![
        each(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::Player,
            opponents_only: false,
        }),
        each(Timing::Zone {
            transition: ZoneTiming::Dies,
            subject: SubjectRelation::Source,
            predicate: super::common::battlefield_predicate(),
            token: None,
            mana_value_at_most: None,
            equipped: None,
        }),
    ]);
    event.is_closed().then_some(event)
}

pub(super) fn lower_combat_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let has_limit = raw_limit.is_some();
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if let Some(event) = entry_or_attack::lower(schema_version, ability) {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    if let Some(event) = attack_or_target::lower_self_attack_or_spell_target(schema_version, ability)? {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    if let Some(event) = participant_damage::lower_combat_participant_trigger(schema_version, ability)? {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    if schema_version >= 6
        && !has_limit
        && !has_targets
        && let Some(event) = self_combat_damage_or_death(ability)
    {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        if schema_version < 6
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
            || ability.has_coverage(COVERAGE_BATCH)
            || !matches!(ability.event.as_str(), "damage.dealt.self" | "damage.dealt")
        {
            return Ok(None);
        }
        let clauses = conjuncts(condition_opt(ability));
        let semantic_indices: Vec<usize> = clauses
            .iter()
            .enumerate()
            .filter_map(|(i, clause)| {
                (clause.get("field").and_then(Value::as_str)
                    == Some("fixed_public_state_condition"))
                .then_some(i)
            })
            .collect();
        if semantic_indices.len() != 1 {
            return Ok(None);
        }
        let semantic_idx = semantic_indices[0];
        let guard =
            if let Some(raw) = fixed_public_condition(clauses[semantic_idx], QUERY_CONDITION_KEYS) {
                match parse_battlefield_count_intervening(schema_version, raw)? {
                    Some(guard) => guard,
                    None => match lower_fixed_public_intervening(
                        schema_version,
                        clauses[semantic_idx],
                    )
                    .or_else(|| {
                        lower_combat_public_fact_intervening(schema_version, clauses[semantic_idx])
                    }) {
                        Some(guard) => guard,
                        None => return Ok(None),
                    },
                }
            } else if let Some(guard) =
                lower_fixed_public_intervening(schema_version, clauses[semantic_idx]).or_else(|| {
                    lower_combat_public_fact_intervening(schema_version, clauses[semantic_idx])
                })
            {
                guard
            } else {
                return Ok(None);
            };
        let rest: Vec<&Value> = clauses
            .into_iter()
            .enumerate()
            .filter_map(|(i, clause)| (i != semantic_idx).then_some(clause))
            .collect();
        let Some(timing) =
            classify_self_damage_terms(ability.event == "damage.dealt.self", &rest, has_limit)
        else {
            return Ok(None);
        };
        let limit = match timing {
            Timing::SelfCombatDamage { .. } => {
                if has_limit {
                    return Ok(None);
                }
                None
            }
            _ => match parse_live_limit(raw_limit) {
                Some(limit) => limit,
                None => return Ok(None),
            },
        };
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, Some(guard))
            .map(Some);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_self_block(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if schema_version < 6 {
        return Ok(None);
    }
    if !has_limit
        && let Some(timing) = classify_self_blocks_or_becomes_blocked_multi(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if let Some(kind) = becomes_blocked::lower_becomes_blocked_trigger(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_v6_block(schema_version, ability)?
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if let Some(kind) = blocks::lower_block_trigger_leaf(schema_version, ability)? {
        return Ok(Some(kind));
    }
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    let equipped_blocked = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    if !has_limit
        && !has_targets
        && ability.event == "creature.becomes_blocked_by"
        && !aggregate
        && condition_opt(ability).is_some_and(|c| json_exact_eq(c, &equipped_blocked))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::EquippedBlockedByCreature,
            false,
            None,
            None,
        )
        .map(Some);
    }
    if let Some(timing) = classify_self_damage_timing(ability, has_limit) {
        let limit = match timing {
            Timing::SelfCombatDamage { .. } => {
                if has_limit {
                    return Ok(None);
                }
                None
            }
            _ => match parse_live_limit(raw_limit) {
                Some(limit) => limit,
                None => return Ok(None),
            },
        };
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, None).map(Some);
    }
    if let Some(timing) = classify_damage_dealt_to_self(ability) {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, None).map(Some);
    }
    if !has_limit && !has_targets && aggregate
        && ability.event == "damage.dealt"
        && ability.has_coverage(COVERAGE_FRAGMENT)
        && ability.has_capability("trigger.combat_damage_opponent.one_or_more_goaded_create_treasure")
        && ability.template_id() == Some("goaded-combat-damage-per-opponent-treasure-v1")
        && ability.modes.is_empty()
        && condition_opt(ability).is_some_and(|condition| json_exact_eq(condition, &json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "goaded_creature_hit_opponent", "op": "eq", "value": true}
            ]
        })))
        && matches!(ability.effects.as_slice(), [Value::Object(effect)]
            if has_exact_keys(effect, &["op", "controller", "quantity", "name", "characteristics"])
                && effect["op"].as_str() == Some("create_token")
                && effect["controller"].as_str() == Some("$controller")
                && effect["quantity"].as_u64() == Some(1)
                && effect["characteristics"]["activated_ability_profile"].as_str()
                    == Some("tap_sac_any_color_mana_v1"))
    {
        return build_subscription(
            SourceRoster::Battlefield, Timing::GoadedCombatDamageToOpponent, true, None, None,
        ).map(Some);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_controlled_combat_damage_to_player(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, true, None, None).map(Some);
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::events::{Cardinality, Subscription};

    fn make_combat_ability(
        event: &str,
        event_condition: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            event_condition,
            ..AbilityIR::default()
        }
    }

    fn public_fact_node(fact: &str, amount: i32, schema_version: i32) -> Value {
        json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "amount": amount,
                "counter_name": null,
                "fact": fact,
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": schema_version,
            },
        })
    }

    #[test]
    fn goaded_opponent_combat_trigger_requires_exact_batch_guard() {
        let mut ab = make_combat_ability("damage.dealt", Some(json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "goaded_creature_hit_opponent", "op": "eq", "value": true}
            ]
        })), &[COVERAGE_BATCH, COVERAGE_FRAGMENT]);
        ab.provenance = json!({"template_id": "goaded-combat-damage-per-opponent-treasure-v1"});
        ab.capability_dependencies = vec![
            "trigger.combat_damage_opponent.one_or_more_goaded_create_treasure".into(),
        ];
        ab.effects = vec![json!({
            "op": "create_token", "controller": "$controller", "quantity": 1,
            "name": "Treasure Token", "characteristics": {
                "type_line": "Token Artifact — Treasure", "literal_token_name_version": 1,
                "activated_ability_profile": "tap_sac_any_color_mana_v1"
            }
        })];
        assert!(matches!(lower_combat_trigger_extension(6, &ab).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::GoadedCombatDamageToOpponent,
                cardinality: Cardinality::OneOrMore, ..
            }) })));
        assert!(lower_combat_trigger_extension(5, &ab).unwrap().is_none());
        ab.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(false);
        assert!(lower_combat_trigger_extension(6, &ab).unwrap().is_none());
    }

    #[test]
    fn lowers_permanents_entered_public_fact_attack_triggers() {
        let ash = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    public_fact_node("controller_nonland_permanents_entered_this_turn", 2, 4),
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &ash).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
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
                        },
                    }),
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &ash).unwrap(), None);

        let iron_man = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    public_fact_node("controller_artifacts_entered_this_turn", 1, 4),
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &iron_man).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                                    scope: ZoneScope::Controller,
                                    card_type: Some(CardType::Artifact),
                                    exclude_lands: false,
                                }),
                                predicate: ObjectPredicate::default(),
                                reduction: QueryReduction::Count,
                            },
                            minimum: 1,
                        },
                    }),
                }),
            })
        );

        let zero_amount = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    public_fact_node("controller_artifacts_entered_this_turn", 0, 4),
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(lower_v6_attack_subscription(6, &zero_amount).unwrap(), None);

        let bad_param = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "fact": "controller_artifacts_entered_this_turn",
                            "fact_parameter": "opponent",
                            "kind": "public_fact_at_least",
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(lower_v6_attack_subscription(6, &bad_param).unwrap(), None);
    }

    #[test]
    fn lowers_batched_controlled_attack_with_public_intervening() {
        let history_cond = json!({
            "all": [
                controller_clause(),
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": 1,
                        "counter_name": null,
                        "history_query": {
                            "event": "card_left_graveyard",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": [],
                            "types_any": [],
                        },
                        "kind": "history_count_at_least",
                        "schema_version": 8,
                    },
                },
            ]
        });
        let living_history = make_combat_ability(
            "creature.attacks",
            Some(history_cond.clone()),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_BATCH,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &living_history).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Controlled,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(TurnMetric::CardsLeftGraveyard {
                                    scope: ZoneScope::Controller,
                                }),
                                predicate: ObjectPredicate::default(),
                                reduction: QueryReduction::Count,
                            },
                            minimum: 1,
                        },
                    }),
                }),
            })
        );

        let non_batch = make_combat_ability(
            "creature.attacks",
            Some(history_cond),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(lower_v6_attack_subscription(6, &non_batch).unwrap(), None);
    }

    #[test]
    fn lowers_self_damage_public_fact_intervening_and_rejects_unrepresented() {
        let angel = make_combat_ability(
            "damage.dealt.self",
            Some(public_fact_node("controller_graveyard_distinct_card_types", 4, 4)),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            lower_combat_trigger_extension(6, &angel).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfDamageDealt {
                        recipient: DamageRecipientKind::Any,
                        combat: None,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::Graveyard {
                                    scope: ZoneScope::Controller,
                                },
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Graveyard],
                                    ..ObjectPredicate::default()
                                },
                                reduction: QueryReduction::DistinctTypes,
                            },
                            minimum: 4,
                        },
                    }),
                }),
            })
        );

        let crime = make_combat_ability(
            "damage.dealt.self",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    public_fact_node("controller_committed_crime_this_turn", 1, 4),
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            lower_combat_trigger_extension(6, &crime).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(TurnMetric::CommittedCrime {
                                    scope: ZoneScope::Controller,
                                }),
                                predicate: ObjectPredicate::default(),
                                reduction: QueryReduction::Count,
                            },
                            minimum: 1,
                        },
                    }),
                }),
            })
        );
    }

    #[test]
    fn lowers_captured_self_attack_power_gate_and_rejects_a_near_miss() {
        use _np_rules_native::game::artifacts::quantity::EffectiveStat;
        let condition = json!({"all":[{"field":"card","op":"eq","value":"$source.ref"},{"condition":{"amount":null,"counter_name":null,"kind":"source_matches_query",
                    "predicate":{"colorless":null,"colors_all":[],"colors_any":[],"commander":null,"controller":null,"exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],"excluded_types":[],"include_phased_out":false,"keywords_all":[],"keywords_none":[],"known_to_actor":null,"minimum_color_count":null,
                        "numeric_characteristic":{"characteristic":"power","comparison":"at_least","value":6},"owner":null,
                        "state_predicate":null,"subtypes_all":[],"subtypes_any":[],"supertypes_all":[],"tapped":null,"token":null,
                        "types_all":["creature"],"types_any":[],"zones":["battlefield"]},
                    "quantity":null,"schema_version":2},"field":"fixed_public_state_condition","op":"truthy","value":true}]});
        let mut ability = make_combat_ability("creature.attacks", Some(condition),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING]);
        ability.capability_dependencies = ["trigger.condition.fixed_public_state",
            "trigger.event.normalized_self_attack"].map(str::to_owned).to_vec();
        let lowered = lower_v6_attack_subscription(6, &ability).unwrap();
        assert_eq!(lowered, Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::Source },
                cardinality: Cardinality::EachMember, intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::All { conditions: vec![
                        PublicCondition::ObjectMatches {
                            subject: ConditionSubject::Source,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source, minimum: 6,
                            quantity: QueryQuantity {
                                domain: QueryDomain::SourceStat { characteristic: EffectiveStat::Power },
                                predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
                            },
                        },
                    ]},
                }), limit: None,
            }),
        }));
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]
            ["numeric_characteristic"]["comparison"] = json!("at_most");
        assert_eq!(lower_v6_attack_subscription(6, &ability).unwrap(), None);
    }

    #[test]
    fn fails_closed_on_missing_wave4f_ast_variants() {
        let attack_with_fact = |fact, amount| {
            make_combat_ability(
                "creature.attacks",
                Some(json!({
                    "all": [source_object_clause(), public_fact_node(fact, amount, 4)]
                })),
                &[
                    COVERAGE_FRAGMENT,
                    COVERAGE_INTERVENING,
                    COVERAGE_PUBLIC_STATE_INTERVENING,
                ],
            )
        };
        let initiative = attack_with_fact("controller_has_the_initiative", 1);
        assert_eq!(lower_v6_attack_subscription(6, &initiative).unwrap(), None);

        // Waterspout Warden's captured self-attack condition requires one other creature.
        let fact = "controller_other_creatures_entered_this_turn";
        let warden = attack_with_fact(fact, 1);
        assert_eq!(
            lower_v6_attack_subscription(6, &warden).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::OtherCreatureEnteredThisTurnAtLeast {
                            minimum: 1,
                        },
                    }),
                }),
            }),
        );
        let unsupported_threshold = attack_with_fact(fact, 2);
        assert_eq!(
            lower_v6_attack_subscription(6, &unsupported_threshold).unwrap(),
            None,
        );

        let gimli = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    controller_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "aggregate": {
                                "characteristic": "power",
                                "controller_relation": "source_controller",
                                "query": {
                                    "types_all": ["creature"],
                                    "zones": ["battlefield"],
                                },
                                "reduction": "sum",
                                "schema_version": 1,
                            },
                            "amount": 8,
                            "counter_name": null,
                            "kind": "public_power_aggregate_at_least",
                            "schema_version": 9,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_BATCH,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(lower_v6_attack_subscription(6, &gimli).unwrap(), None);

        let young_hero = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": null,
                            "counter_name": null,
                            "kind": "source_matches_query",
                            "predicate": {
                                "numeric_characteristic": {
                                    "characteristic": "toughness",
                                    "comparison": "at_most",
                                    "value": 3,
                                },
                                "types_all": ["creature"],
                                "zones": ["battlefield"],
                            },
                            "quantity": null,
                            "schema_version": 2,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(lower_v6_attack_subscription(6, &young_hero).unwrap(), None);

        let equal_pt = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    controller_clause(),
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_equal_power_toughness", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &equal_pt).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedControlled {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                equal_power_toughness: true,
                                ..ObjectPredicate::default()
                            },
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &equal_pt).unwrap(), None);

        let saddled = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "attacker_saddled", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &saddled).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SourceSaddled,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let defending_mask = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "defending_player", "op": "eq", "value": "$source.controller"},
                    {"field": "attacked_recipient_kind", "op": "in", "value": ["player", "planeswalker"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &defending_mask).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::DefendingPlayerOrPlaneswalker,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let qbatch_min2_player = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    controller_clause(),
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 2,
                        "attack_batch": {
                            "exclude_source": false,
                            "grouping": "player",
                            "minimum": 2,
                            "query": {
                                "types_all": ["creature"],
                                "zones": ["battlefield"],
                            },
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(matches!(lower_v6_attack_subscription(6, &qbatch_min2_player).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Attack { subject: AttackSubject::PlayerAttacked {
                    min_attackers: 2, per_player: true, ..
                }},
                cardinality: Cardinality::EachMember, ..
            }) })));
        let mut unsupported = qbatch_min2_player;
        let clause = &mut unsupported.event_condition.as_mut().unwrap()["all"][1];
        clause["value"] = json!(3);
        clause["attack_batch"]["minimum"] = json!(3);
        assert!(lower_v6_attack_subscription(6, &unsupported).is_err());
    }

    #[test]
    fn self_combat_damage_or_death_keeps_both_source_branches() {
        let mut ability = make_combat_ability(
            "damage.dealt",
            Some(json!({"event_subscriptions": [
                {"event": "damage.dealt", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true}
                ]}},
                {"event": "creature.dies", "condition": source_object_clause()}
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        ability.provenance = json!({"template_id": "fixed-typed-effect-public-multi-event-trigger-v1"});
        ability.effects = vec![json!({"op": "proliferate", "proliferate_order_version": 1})];
        ability.capability_dependencies = vec![
            "trigger.subscription.fixed_multi_event".into(),
            "trigger.event.normalized_damage".into(),
            "trigger.event.normalized_zone_change".into(),
        ];
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subs) }) =
            lower_combat_trigger_extension(6, &ability).unwrap()
        else {
            panic!("expected both damage and death subscriptions");
        };
        assert_eq!(subs.len(), 2);
        assert!(matches!(subs[0].timing, Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::Player, opponents_only: false
        }));
        assert!(matches!(subs[1].timing, Timing::Zone {
            transition: _np_rules_native::game::events::ZoneTiming::Dies,
            subject: _np_rules_native::game::events::SubjectRelation::Source, ..
        }));
        assert!(lower_combat_trigger_extension(5, &ability).unwrap().is_none());
        let mut extra = ability.clone();
        extra.event_condition.as_mut().unwrap()["event_subscriptions"]
            .as_array_mut().unwrap().push(json!({"event": "step.begin"}));
        assert!(lower_combat_trigger_extension(6, &extra).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][0]["condition"]["all"][2]["value"] =
            json!(false);
        assert!(lower_combat_trigger_extension(6, &ability).unwrap().is_none());
    }

    #[test]
    fn qualified_player_attack_preserves_subtype_token_and_cardinality() {
        let mut ability = make_combat_ability(
            "creature.attacks",
            Some(json!({"all": [
                controller_clause(),
                {
                    "field": "qualified_attack_match_count", "op": "gte", "value": 1,
                    "attack_batch": {
                        "schema_version": 1, "minimum": 1, "exclude_source": false,
                        "grouping": "player",
                        "query": {
                            "zones": ["battlefield"], "types_all": ["creature"],
                            "subtypes_all": ["villain"], "token": false
                        }
                    }
                }
            ]})),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        let Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Attack {
                    subject: AttackSubject::QualifiedPlayerBatch { predicate },
                },
                cardinality: Cardinality::EachMember,
                ..
            }),
        }) = lower_v6_attack_subscription(6, &ability).unwrap() else {
            panic!("expected a separate qualifying group for each attacked player");
        };
        assert_eq!(predicate.token, Some(false));
        assert_eq!(predicate.subtypes_all, vec!["villain"]);
        assert!(lower_v6_attack_subscription(5, &ability).unwrap().is_none());

        let condition = ability.event_condition.as_mut().unwrap();
        condition["all"][1]["attack_batch"]["minimum"] = json!(2);
        assert!(lower_v6_attack_subscription(6, &ability).is_err());
    }

    #[test]
    fn combat_attack_surfaces_w8_diagnostic_instead_of_generic_envelope_error() {
        let saddled = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "attacker_saddled", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &saddled).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SourceSaddled,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let first_combat_batch = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    controller_clause(),
                    {"field": "attacker_count", "op": "gte", "value": 1},
                    {"field": "first_combat_phase_this_turn", "op": "truthy", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH, COVERAGE_INTERVENING],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &first_combat_batch).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::ControlledFirstCombat { minimum: 1 },
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(
            lower_v6_attack_subscription(5, &first_combat_batch).unwrap(),
            None
        );

        let land_advantage = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "defending_player_land_advantage_v1", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let land_err = lower_v6_attack_subscription(6, &land_advantage)
            .unwrap_err()
            .to_string();
        assert!(
            land_err.contains("defending_player_land_advantage_v1"),
            "unexpected land advantage diagnostic: {land_err}"
        );
    }

    #[test]
    fn lowers_qualified_controlled_attack_subscription() {
        use _np_rules_native::game::artifacts::object_predicate::PowerBound;

        let dragon = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    controller_clause(),
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["dragon"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &dragon).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedControlled {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                subtypes_any: vec!["dragon".to_string()],
                                ..ObjectPredicate::default()
                            },
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &dragon).unwrap(), None);

        let batch_power = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    controller_clause(),
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_power", "op": "gte", "value": 4},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &batch_power).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedControlled {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                power: Some(PowerBound::AtLeast(4)),
                                ..ObjectPredicate::default()
                            },
                        },
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let empty_filter = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    controller_clause(),
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_attack_subscription(6, &empty_filter).unwrap(), None);

        let opponent_dragon = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["dragon"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_v6_attack_subscription(6, &opponent_dragon).unwrap(),
            None
        ));

        let saddled = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "attacker_saddled", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &saddled).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SourceSaddled,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
    }

    #[test]
    fn lowers_unconditioned_v6_attack_batch_and_rejects_guards() {
        let batch = make_combat_ability(
            "creature.attacks",
            None,
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &batch).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedBatch {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..ObjectPredicate::default()
                            },
                            controller_only: false,
                        },
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &batch).unwrap(), None);

        let non_batch = make_combat_ability("creature.attacks", None, &[COVERAGE_FRAGMENT]);
        assert_eq!(lower_v6_attack_subscription(6, &non_batch).unwrap(), None);

        let mut limited = batch;
        limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert_eq!(lower_v6_attack_subscription(6, &limited).unwrap(), None);
    }

    #[test]
    fn lowers_goaded_attacker_and_source_coattacker_and_akki_once_per_turn() {
        // Vengeful Ancestor (n3): declared_attacker_is_goaded == true
        let goaded = make_combat_ability(
            "creature.attacks",
            Some(json!({"field": "declared_attacker_is_goaded", "op": "eq", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &goaded).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedBatch {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                state_predicate: Some(ObjectStatePredicate {
                                    goaded: Some(true),
                                    ..ObjectStatePredicate::default()
                                }),
                                ..ObjectPredicate::default()
                            },
                            controller_only: false,
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &goaded).unwrap(), None);

        // Sokka, Lateral Strategist: source + creature coattacker
        let sokka = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "declared_source_creature_coattacker", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_attack_subscription(6, &sokka).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SelfWithMinAttackers { minimum: 2 },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
        assert_eq!(lower_v6_attack_subscription(5, &sokka).unwrap(), None);

        // Akki Battle Squad: QualifiedBatch + modified + once_per_turn
        let mut akki = make_combat_ability(
            "creature.attacks",
            Some(json!({
                "all": [
                    controller_clause(),
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 1,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "declaration",
                            "minimum": 1,
                            "exclude_source": false,
                            "query": {
                                "zones": ["battlefield"],
                                "types_all": ["creature"],
                                "state_predicate": {
                                    "entered_this_turn": false,
                                    "modified": true
                                }
                            }
                        }
                    }
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        akki.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        let lowered = lower_v6_attack_subscription(6, &akki)
            .expect("akki should lower")
            .expect("akki should match");
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::OneOrMore);
                assert_eq!(
                    sub.limit,
                    Some(_np_rules_native::game::events::UsageLimit::OncePerTurnLiveIncarnation)
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_w8_creature_attacks_envelope_cards() {
        let attached_target = json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.card",
        });
        let cases: Vec<(Value, &[&str], AttackSubject, Cardinality, Option<InterveningCondition>)> = vec![
            // Karlach, Fury of Avernus
            (
                json!({"all": [
                    controller_clause(),
                    {"field": "attacker_count", "op": "gte", "value": 1},
                    {"field": "first_combat_phase_this_turn", "op": "truthy", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT, COVERAGE_BATCH, COVERAGE_INTERVENING],
                AttackSubject::ControlledFirstCombat { minimum: 1 },
                Cardinality::OneOrMore,
                None,
            ),
            // Genji Glove / Hexplate Wallbreaker
            (
                json!({"all": [
                    attached_target.clone(),
                    {"field": "first_combat_phase_this_turn", "op": "truthy", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
                AttackSubject::AttachedFirstCombat,
                Cardinality::EachMember,
                None,
            ),
            // Aurelia, the Warleader / Godo, Bandit Warlord
            (
                json!({"all": [
                    source_object_clause(),
                    {"field": "first_source_declared_attack_this_turn", "op": "eq", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::SourceFirstDeclaredAttackThisTurn,
                Cardinality::EachMember,
                None,
            ),
            // Curse of Predation / Curse of the Forsaken
            (
                json!({"field": "source_attached_player", "op": "eq", "value": "$context.defender"}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::AttackingAttachedPlayer,
                Cardinality::EachMember,
                None,
            ),
            // Glimmer Lens
            (
                json!({"all": [
                    attached_target,
                    {"field": "declared_equipped_creature_coattacker", "op": "eq", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::AttachedWithMinAttackers { minimum: 2 },
                Cardinality::EachMember,
                None,
            ),
            // Merry, Esquire of Rohan
            (
                json!({"all": [
                    source_object_clause(),
                    {"field": "declared_legendary_coattacker", "op": "eq", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::SelfWithLegendaryCoAttacker,
                Cardinality::EachMember,
                None,
            ),
            // Ironsoul Enforcer
            (
                json!({"field": "declared_source_or_controlled_commander_alone", "op": "eq", "value": true}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::SourceOrControlledCommanderAlone,
                Cardinality::EachMember,
                None,
            ),
            // Pugnacious Hammerskull
            (
                json!({"all": [
                    source_object_clause(),
                    {"field": "declared_without_other_controlled_dinosaur", "op": "eq", "value": true},
                ]}),
                &[COVERAGE_FRAGMENT],
                AttackSubject::SelfWithoutOtherControlledSubtype {
                    subtype: "dinosaur".to_string(),
                },
                Cardinality::EachMember,
                None,
            ),
            // Consul's Lieutenant
            (
                json!({"all": [
                    source_object_clause(),
                    public_fact_node("source_renowned", 1, 4),
                ]}),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING],
                AttackSubject::Source,
                Cardinality::EachMember,
                Some(InterveningCondition::Public {
                    condition: PublicCondition::SourceRenowned,
                }),
            ),
        ];

        for (cond, cov, subject, cardinality, intervening) in cases {
            let ab = make_combat_ability("creature.attacks", Some(cond), cov);
            assert_eq!(
                lower_v6_attack_subscription(6, &ab).unwrap(),
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack { subject },
                        cardinality,
                        limit: None,
                        intervening,
                    }),
                })
            );
            assert_eq!(lower_v6_attack_subscription(5, &ab).unwrap(), None);
        }
    }
}
