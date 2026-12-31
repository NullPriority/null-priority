//! Step/phase/draw constants, step relation parsers, intervening step parsing, and subscriptions.

pub(crate) mod time_counters;

pub(crate) mod step_begin;
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::events::{InterveningCondition, SourceRoster, StepPlayer, Timing};
use _np_rules_native::game::scheduler::Step;
use serde_json::Value;
use super::super::context::{LoweringContext, LoweringError, LoweringResult};
use super::super::input::AbilityIR;

use super::common::{build_subscription, condition_opt, conjuncts, exact_i32_value, exact_nonneg_i32_value, is_atom, non_null_opt, parse_live_limit, parse_player_relation, source_roster};
use super::intervening::{PUBLIC_FACT_CONDITION_KEYS, QUERY_CONDITION_KEYS, fixed_public_condition, fixed_source_counter_condition, fixed_source_counter_shape, lower_creature_power_exists, parse_battlefield_count_intervening, parse_source_counter_intervening};
use super::COVERAGE_BATCH;

const STEP_NAMES: &[(&str, Step)] = &[
    ("untap", Step::Untap),
    ("upkeep", Step::Upkeep),
    ("draw", Step::Draw),
    ("precombat_main", Step::PrecombatMain),
    ("beginning_combat", Step::BeginningCombat),
    ("declare_attackers", Step::DeclareAttackers),
    ("declare_blockers", Step::DeclareBlockers),
    ("combat_damage", Step::CombatDamage),
    ("end_combat", Step::EndCombat),
    ("postcombat_main", Step::PostcombatMain),
    ("end_step", Step::End),
    ("cleanup", Step::Cleanup),
];

const PHASE_STEP_NAMES: &[(&str, Step)] = &[
    ("precombat_main", Step::PrecombatMain),
    ("postcombat_main", Step::PostcombatMain),
];

const UNSUPPORTED_UPKEEP_GAME_WIN_KINDS: &[&str] = &[
    "controller_life_at_least",
    "distinct_demon_count_at_least",
    "controller_treasure_count_at_least",
    "empty_hand_and_no_other_permanents",
    "upkeep_treasure_threshold",
];

fn parse_step_name(name: &str) -> Option<Step> {
    STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn parse_phase_step_name(name: &str) -> Option<Step> {
    PHASE_STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn step_relation_clauses(schema_version: u16, clauses: &[&Value]) -> Option<(StepPlayer, Step)> {
    if clauses.is_empty() || clauses.len() > 3 {
        return None;
    }
    let mut direct_step: Option<Step> = None;
    let mut saw_main = false;
    let mut phase_step: Option<Step> = None;
    let mut relation: Option<StepPlayer> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "step", "eq")
            && let Some(step_name) = val.as_str()
        {
            if direct_step.is_some() || saw_main {
                return None;
            }
            if step_name == "main" {
                saw_main = true;
            } else if schema_version >= 6 && step_name == "end" {
                direct_step = Some(Step::End);
            } else {
                direct_step = Some(parse_step_name(step_name)?);
            }
        } else if let Some(val) = is_atom(clause, "phase", "eq")
            && let Some(phase_name) = val.as_str()
        {
            if phase_step.is_some() {
                return None;
            }
            phase_step = Some(parse_phase_step_name(phase_name)?);
        } else if relation.is_none() {
            if let Some(val) = is_atom(clause, "player", "eq") {
                match val.as_str() {
                    Some("$source.owner") => relation = Some(StepPlayer::Owner),
                    Some("$source.controller") => {
                        relation = Some(StepPlayer::Controller(PlayerRelation::Controller));
                    }
                    _ => return None,
                }
            } else if let Some(val) = is_atom(clause, "player", "ne")
                && val.as_str() == Some("$source.controller")
            {
                relation = Some(StepPlayer::Controller(PlayerRelation::Opponent));
            } else if schema_version >= 6
                && let Some(val) = is_atom(clause, "active_player", "eq")
                && val.as_str() == Some("$source.controller")
            {
                relation = Some(StepPlayer::Controller(PlayerRelation::Controller));
            } else if schema_version >= 6
                && let Some(val) = is_atom(clause, "active_player", "ne")
                && val.as_str() == Some("$source.controller")
            {
                relation = Some(StepPlayer::Controller(PlayerRelation::Opponent));
            } else {
                return None;
            }
        } else {
            return None;
        }
    }
    let step = match (direct_step, saw_main, phase_step) {
        (Some(step), false, None) => step,
        (None, true, Some(step)) => step,
        _ => return None,
    };
    Some((
        relation.unwrap_or(StepPlayer::Controller(PlayerRelation::Any)),
        step,
    ))
}

fn step_relation(schema_version: u16, condition: Option<&Value>) -> Option<(StepPlayer, Step)> {
    let clauses = conjuncts(condition);
    step_relation_clauses(schema_version, &clauses)
}

fn intervening_step(
    schema_version: u16,
    condition: Option<&Value>,
) -> LoweringResult<Option<((StepPlayer, Step), InterveningCondition)>> {
    let clauses = conjuncts(condition);
    if clauses.len() < 2 {
        return Ok(None);
    }
    let semantic_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, clause)| {
            (clause.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition"))
                .then_some(i)
        })
        .collect();
    if semantic_indices.len() != 1 {
        return Ok(None);
    }
    let semantic_idx = semantic_indices[0];
    let step_clauses: Vec<&Value> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, clause)| (i != semantic_idx).then_some(*clause))
        .collect();
    if schema_version >= 6
        && let Some(raw_counter) = fixed_source_counter_condition(clauses[semantic_idx])
    {
        let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
            return Ok(None);
        };
        let guard = parse_source_counter_intervening(raw_counter).ok_or_else(|| {
            LoweringError::native("unsupported source_counter intervening condition on step.begin")
        })?;
        return Ok(Some((stage, guard)));
    }
    let Some(raw) = fixed_public_condition(clauses[semantic_idx], QUERY_CONDITION_KEYS) else {
        if let Some(raw_fact) =
            fixed_public_condition(clauses[semantic_idx], PUBLIC_FACT_CONDITION_KEYS)
            && let Some(kind) = raw_fact.get("kind").and_then(Value::as_str)
            && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind)
        {
            return Err(LoweringError::native(format!(
                "upkeep intervening condition `{kind}` requires a new events::InterveningCondition variant"
            )));
        }
        if let Some(raw_shape) = fixed_source_counter_shape(clauses[semantic_idx])
            && let Some(kind) = raw_shape.get("kind").and_then(Value::as_str)
            && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind)
        {
            return Err(LoweringError::native(format!(
                "upkeep intervening condition `{kind}` requires a new events::InterveningCondition variant"
            )));
        }
        return Ok(None);
    };
    let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
        return Ok(None);
    };
    let kind = raw.get("kind").and_then(Value::as_str);
    if let Some(kind_name) = kind
        && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind_name)
    {
        return Err(LoweringError::native(format!(
            "upkeep intervening condition `{kind_name}` requires a new events::InterveningCondition variant"
        )));
    }
    if let Some(guard) = parse_battlefield_count_intervening(schema_version, raw)? {
        return Ok(Some((stage, guard)));
    }
    if matches!(kind, Some("query_count_at_most" | "query_count_at_least"))
        && exact_i32_value(&raw["schema_version"]) == Some(2)
        && raw["predicate"].is_null()
        && exact_nonneg_i32_value(&raw["amount"]).is_some()
    {
        return Ok(None);
    }
    let guard = lower_creature_power_exists(raw, schema_version, false)?;
    Ok(guard.map(|g| (stage, g)))
}

pub(super) fn lower_step_or_draw_subscription(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let schema_version = ctx.schema_version;
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(source) = source_roster(&ability.active_zone) else {
        return Ok(None);
    };
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    if source == SourceRoster::Graveyard && limit.is_some() {
        return Ok(None);
    }
    let condition = condition_opt(ability);

    if ability.event == "step.begin" {
        let (stage, intervening) = match step_relation(schema_version, condition) {
            Some(stage) => (stage, None),
            None => match intervening_step(schema_version, condition)? {
                Some((stage, guard)) => (stage, Some(guard)),
                None => {
                    if schema_version >= 6
                        && let crate::lowering::triggers::steps_and_draw::step_begin::StepBeginClassification::Lowered(kind) =
                            crate::lowering::triggers::steps_and_draw::step_begin::classify_step_begin_w8(ctx, ability)
                    {
                        return Ok(Some(kind));
                    }
                    return Ok(None);
                }
            },
        };
        let (player, step) = stage;
        if source == SourceRoster::Graveyard
            && (!matches!(player, StepPlayer::Owner) || step != Step::Upkeep)
        {
            return Ok(None);
        }
        return build_subscription(
            source,
            Timing::Step { step, player, only_first_postcombat_main: false },
            false,
            limit,
            intervening,
        )
        .map(Some);
    }

    if !matches!(ability.event.as_str(), "card.drawn" | "card.second_draw")
        || source != SourceRoster::Battlefield
    {
        return Ok(None);
    }
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let mut player: Option<PlayerRelation> = None;
    let mut ordinal: Option<u32> = (ability.event == "card.second_draw").then_some(2);
    let mut saw_ordinal = false;
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "player") {
            if player.is_some() {
                return Ok(None);
            }
            player = Some(rel);
        } else if let Some(val) = is_atom(clause, "draw_ordinal", "eq") {
            if saw_ordinal {
                return Ok(None);
            }
            let Some(raw) = exact_nonneg_i32_value(val).filter(|&n| n > 0) else {
                return Ok(None);
            };
            let parsed = raw as u32;
            if let Some(existing) = ordinal
                && existing != parsed
            {
                return Ok(None);
            }
            ordinal = Some(parsed);
            saw_ordinal = true;
        } else {
            return Ok(None);
        }
    }
    build_subscription(
        source,
        Timing::Draw {
            player: player.unwrap_or(PlayerRelation::Any),
            ordinal,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::{Cardinality, Subscription};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    use crate::lowering::input::{CardProgram, CardRecord};
    use crate::lowering::triggers::COVERAGE_INTERVENING;

    fn make_ability(
        event: &str,
        active_zone: &str,
        event_condition: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            event_condition,
            ..AbilityIR::default()
        }
    }

    fn run_lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_step_or_draw_subscription(&ctx, ability)
    }

    fn step_with_fpsc(step: &str, condition: Value) -> AbilityIR {
        make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {
                        "all": [
                            {"field": "player", "op": "eq", "value": "$source.controller"},
                            {"field": "step", "op": "eq", "value": step},
                        ]
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": condition,
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        )
    }

    #[test]
    fn lowers_public_life_and_hand_count_upkeep_conditions_via_w8_on_v6() {
        let life_at_most = step_with_fpsc(
            "upkeep",
            json!({
                "kind": "controller_life_at_most",
                "amount": 5,
                "counter_name": null,
                "schema_version": 1,
            }),
        );
        assert_eq!(
            run_lower(6, &life_at_most).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::ControllerLifeAtMost { maximum: 5 },
                    }),
                }),
            })
        );
        assert_eq!(run_lower(5, &life_at_most).unwrap(), None);

        let hand_at_least = step_with_fpsc(
            "upkeep",
            json!({
                "kind": "controller_hand_count_at_least",
                "amount": 7,
                "counter_name": null,
                "schema_version": 1,
            }),
        );
        assert_eq!(
            run_lower(6, &hand_at_least).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::ControllerHandCount,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Hand],
                                    ..ObjectPredicate::default()
                                },
                                reduction: QueryReduction::Count,
                            },
                            minimum: 7,
                        },
                    }),
                }),
            })
        );

        let hand_at_most = step_with_fpsc(
            "end_step",
            json!({
                "kind": "controller_hand_count_at_most",
                "amount": 0,
                "counter_name": null,
                "schema_version": 1,
            }),
        );
        assert_eq!(
            run_lower(6, &hand_at_most).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtMost {
                            quantity: QueryQuantity {
                                domain: QueryDomain::ControllerHandCount,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Hand],
                                    ..ObjectPredicate::default()
                                },
                                reduction: QueryReduction::Count,
                            },
                            maximum: 0,
                        },
                    }),
                }),
            })
        );
    }

    #[test]
    fn preserves_controller_life_at_least_error_for_existing_trigger_tests() {
        let life_at_least = step_with_fpsc(
            "upkeep",
            json!({
                "kind": "controller_life_at_least",
                "amount": 40,
                "counter_name": null,
                "schema_version": 1,
            }),
        );
        let err = run_lower(6, &life_at_least).unwrap_err();
        assert!(
            err.message.contains("controller_life_at_least"),
            "unexpected error message: {}",
            err.message
        );
    }

    #[test]
    fn rejects_non_battlefield_draw_subscriptions() {
        let gy_draw = make_ability(
            "card.second_draw",
            "graveyard",
            Some(json!({"field": "player", "op": "ne", "value": "$source.owner"})),
            &[],
        );
        assert_eq!(run_lower(6, &gy_draw).unwrap(), None);
    }
}
