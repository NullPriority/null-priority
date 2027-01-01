//! Step/phase/draw constants, step relation parsers, intervening step parsing, and subscriptions.

mod preparation;
pub(crate) mod time_counters;

pub(crate) mod step_begin;
pub(crate) mod greatest_stat_draw;
mod graveyard_return;
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::quantity::{PreviousTurnSpellMode, PublicCondition};
use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::events::{
    InterveningCondition, SourceRoster, StepPlayer, Timing, UsageLimit,
};
use _np_rules_native::game::scheduler::Step;
use serde_json::{Value, json};
use super::super::context::{LoweringContext, LoweringError, LoweringResult};
use super::super::input::AbilityIR;

use super::common::{
    all_exact, build_subscription, condition_opt, conjuncts, exact_i32_value, exact_nonneg_i32_value,
    is_atom, json_exact_eq, non_null_opt, parse_live_limit, parse_player_relation, source_roster,
};
use super::intervening::{
    PUBLIC_FACT_CONDITION_KEYS, QUERY_CONDITION_KEYS, fixed_public_condition,
    fixed_source_counter_condition, fixed_source_counter_shape, lower_creature_power_exists,
    lower_previous_turn_spell_intervening, lower_step_history_intervening,
    lower_unique_player_maximum_intervening,
    parse_battlefield_count_intervening, parse_source_counter_intervening,
};
use super::{COVERAGE_BATCH, COVERAGE_INTERVENING};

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

/// Discovery and resolution use the same closed step, player, and hand bound.
pub(crate) fn controller_hand_refill(ability: &AbilityIR) -> Option<(Step, i32)> {
    use super::super::context::exact_keys;
    if ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.target_schema.as_ref().is_some_and(|targets| !targets.is_null())
        || !ability.modes.is_empty()
        || !ability.has_capability("trigger.condition.fixed_public_state")
        || !ability.has_capability("zone.draw.library_to_hand")
    {
        return None;
    }
    let [effect] = ability.effects.as_slice() else {
        return None;
    };
    let effect = effect.as_object()?;
    let (step, field) = if ability.has_capability("trigger.condition.controller_upkeep_hand_refill") {
        (Step::Upkeep, "controller_upkeep_hand_refill")
    } else if ability.has_capability("trigger.condition.controller_end_step_hand_refill") {
        (Step::End, "controller_end_step_hand_refill")
    } else {
        return None;
    };
    if !exact_keys(effect, &["op", "player", field])
        || effect.get("op")?.as_str()? != "draw"
        || effect.get("player")?.as_str()? != "$controller"
    {
        return None;
    }
    let refill = effect.get(field)?.as_object()?;
    if !exact_keys(refill, &["limit", "schema_version"])
        || refill.get("schema_version")?.as_u64() != Some(1)
    {
        return None;
    }
    let limit = exact_i32_value(refill.get("limit")?).filter(|limit| *limit > 0)?;
    if step == Step::End && !matches!(limit, 8 | 10) {
        return None;
    }
    let clauses = conjuncts(condition_opt(ability));
    let [first, second, guard] = clauses.as_slice() else {
        return None;
    };
    if step_relation_clauses(6, &[*first, *second])
        != Some((StepPlayer::Controller(PlayerRelation::Controller), step))
        || !json_exact_eq(guard, &json!({
            "field":"fixed_public_state_condition","op":"truthy","value":true,
            "condition":{
                "kind":"controller_hand_count_at_most", "amount":limit - 1,
                "counter_name":null, "schema_version":1
            }
        }))
    {
        return None;
    }
    Some((step, limit))
}

fn distinct_names_upkeep(ability: &AbilityIR) -> Option<InterveningCondition> {
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::artifacts::quantity::{ConditionSubject, QueryDomain, QueryQuantity, QueryReduction};
    use _np_rules_native::game::state::Zone;

    if ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.target_schema.as_ref().is_some_and(|targets| !targets.is_null())
        || !ability.modes.is_empty()
        || !["effect.player.game_win", "quantity_expression.distinct_public_names",
            "trigger.condition.fixed_public_state", "trigger.placement.apnap"]
            .iter().all(|capability| ability.has_capability(capability))
        || ability.effects != [json!({"op":"win_game","player":"$controller"})]
    {
        return None;
    }
    let clauses = conjuncts(condition_opt(ability));
    let [first, second, guard] = clauses.as_slice() else { return None };
    if step_relation_clauses(6, &[*first, *second])
        != Some((StepPlayer::Controller(PlayerRelation::Controller), Step::Upkeep))
    {
        return None;
    }
    let condition = super::intervening::lower_fixed_public_intervening(6, guard)?;
    let expected = InterveningCondition::Public {
        condition: PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    subtypes_all: vec!["demon".into()],
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctPublicNames,
            },
            minimum: 4,
        },
    };
    (condition == expected).then_some(condition)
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
    if schema_version >= 6
        && let Some(guard) = lower_step_history_intervening(schema_version, clauses[semantic_idx])
    {
        let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
            return Ok(None);
        };
        return Ok(Some((stage, guard)));
    }
    if schema_version >= 6
        && let Some(guard) =
            lower_unique_player_maximum_intervening(schema_version, clauses[semantic_idx])
    {
        let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
            return Ok(None);
        };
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

fn has_linked_transform_face(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.record.layout != "transform"
        || ctx.record.faces.len() != 2
        || ctx.program.faces.len() != 2
    {
        return false;
    }
    let Some(active_face) = ctx.face else {
        return false;
    };
    let active_id = active_face.face_id.trim();
    if active_id.is_empty() || ability.resolved_face_id() != Some(active_id) {
        return false;
    }
    let active_count = ctx
        .program
        .faces
        .iter()
        .filter(|face| face.face_id.trim() == active_id)
        .count();
    if active_count != 1 {
        return false;
    }
    ctx.program.faces.iter().any(|face| {
        let id = face.face_id.trim();
        !id.is_empty() && id != active_id
    })
}

fn upkeep_transform_step(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    source: SourceRoster,
    limit: Option<UsageLimit>,
    condition: Option<&Value>,
) -> Option<(StepPlayer, InterveningCondition)> {
    if ctx.schema_version < 6
        || source != SourceRoster::Battlefield
        || limit.is_some()
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.handlers.is_empty()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || ability.destination.is_some()
        || !has_linked_transform_face(ctx, ability)
    {
        return None;
    }
    let [effect] = ability.effects.as_slice() else {
        return None;
    };
    if !json_exact_eq(
        effect,
        &json!({
            "op": "transform",
            "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        }),
    ) {
        return None;
    }
    let condition = condition?;
    if ability.template_id() == Some("upkeep-all-life-threshold-transform-v1")
        && ability.has_capability("permanent.transform.face_change")
        && ability.has_capability("trigger.condition.fixed_public_state")
        && json_exact_eq(condition, &json!({
            "field": "controller_upkeep_each_life_at_most_ten", "op": "eq", "value": true,
        }))
    {
        return Some((
            StepPlayer::Controller(PlayerRelation::Controller),
            InterveningCondition::Public {
                condition: PublicCondition::AllPlayersLifeAtMost { maximum: 10 },
            },
        ));
    }
    let guard = lower_previous_turn_spell_intervening(ctx.schema_version, condition)?;
    let expected_template = match &guard {
        InterveningCondition::Public {
            condition:
                PublicCondition::PreviousTurnSpellCondition {
                    mode: PreviousTurnSpellMode::NoSpells,
                },
        } => "previous-turn-no-spells-self-transform-v1",
        InterveningCondition::Public {
            condition:
                PublicCondition::PreviousTurnSpellCondition {
                    mode: PreviousTurnSpellMode::OnePlayerTwoOrMore,
                },
        } => "previous-turn-player-two-spells-self-transform-v1",
        _ => return None,
    };
    if ability.template_id() != Some(expected_template) {
        return None;
    }
    Some((StepPlayer::Controller(PlayerRelation::Any), guard))
}

// These owner steps use the same committed history at occurrence and resolution.
// Require the full semantic clause and reject any unconsumed conjunction.
fn graveyard_owner_step(
    ability: &AbilityIR,
    condition: Option<&Value>,
) -> Option<(Step, InterveningCondition)> {
    use _np_rules_native::game::artifacts::quantity::{
        ConditionSubject, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
    };
    if !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_capability("trigger.condition.fixed_public_state")
    {
        return None;
    }
    let clauses = conjuncts(condition);
    let [owner, step, semantic] = clauses.as_slice() else { return None };
    if is_atom(owner, "player", "eq")?.as_str()? != "$source.owner" {
        return None;
    }
    let step = parse_step_name(is_atom(step, "step", "eq")?.as_str()?)?;
    let fact = |name: &str, amount: i32| json!({
        "kind":"public_fact_at_least","schema_version":4,"counter_name":null,
        "predicate":null,"quantity":null,"fact_parameter":null,"fact":name,"amount":amount
    });
    let matches_guard = |condition: Value| json_exact_eq(semantic, &json!({
        "field":"fixed_public_state_condition","op":"truthy","value":true,"condition":condition
    }));
    let history = |metric: TurnMetric, minimum: i32| InterveningCondition::Public {
        condition: PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(metric),
                predicate: Default::default(),
                reduction: QueryReduction::Count,
            },
            minimum,
        },
    };
    let guard = match step {
        Step::Upkeep if matches_guard(fact("controller_hand_advantage", 1)) => {
            InterveningCondition::ControllerHasMoreCardsThanEachOpponent
        }
        Step::Upkeep if matches_guard(fact("opponent_hand_empty", 1)) => {
            InterveningCondition::AnyOpponentHasEmptyHand
        }
        Step::End if matches_guard(fact("controller_life_gained_this_turn", 3)) => {
            history(TurnMetric::LifeGained { scope: ZoneScope::Controller }, 3)
        }
        Step::BeginningCombat if matches_guard(json!({
            "kind":"history_count_at_least","amount":2,"counter_name":null,"schema_version":8,
            "history_query":{"schema_version":1,"event":"creature_died","reduction":"count",
                "relation":"any_player","types_all":[],"types_any":[],"excluded_types":[]}
        })) => history(TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers }, 2),
        Step::BeginningCombat if ability.has_capability("condition.creature.fixed_numeric_exists") => {
            let raw = fixed_public_condition(semantic, QUERY_CONDITION_KEYS)?;
            if !raw["counter_name"].is_null() {
                return None;
            }
            lower_creature_power_exists(raw, 6, true).ok().flatten()?
        }
        _ => return None,
    };
    Some((step, guard))
}

fn lower_scoped_draw(
    ability: &AbilityIR,
    source: SourceRoster,
    condition: Option<&Value>,
    schema_version: u16,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(node) = condition else { return Ok(None) };
    if source == SourceRoster::Graveyard
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("zone.return.triggered_self_graveyard_battlefield")
        && json_exact_eq(node, &json!({"all":[
            {"field":"player","op":"eq","value":"$source.owner"},
            {"field":"draw_ordinal","op":"eq","value":3}
        ]}))
        && ability.effects.as_slice() == [json!({
            "op":"self_zone_move", "source_form":"card", "origin":"graveyard",
            "destination":"battlefield","tapped":true,"triggered_graveyard_battlefield_version":1
        })]
    {
        return build_subscription(source, Timing::Draw {
            player: PlayerRelation::Controller, ordinal: Some(3),
        }, false, None, None).map(Some);
    }
    if source == SourceRoster::Graveyard
        && ability.event == "card.second_draw"
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("zone.return.triggered_self_graveyard_hand")
        && ability.has_capability("effect.choice.optional_fixed")
        && json_exact_eq(node, &json!({"field":"player", "op":"ne", "value":"$source.owner"}))
        && ability.effects.as_slice() == [json!({
            "op":"offer_optional_effect", "player":"$controller", "effects":[{
                "op":"self_zone_move", "source_form":"card", "origin":"graveyard",
                "destination":"hand", "tapped":false,"triggered_graveyard_hand_version":1
            }]
        })]
    {
        return build_subscription(source, Timing::Draw {
            player: PlayerRelation::Opponent, ordinal: Some(2),
        }, false, None, None).map(Some);
    }
    if source != SourceRoster::Battlefield {
        return Ok(None);
    }
    let attached = json!({
        "field":"source_attached_player", "op":"eq", "value":"$context.player"
    });
    if ability.event == "card.drawn"
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("attachment.reference.current_or_lki")
        && matches!(conjuncts(condition).as_slice(), [first, second]
            if (json_exact_eq(first, &attached) && parse_player_relation(second, "player") == Some(PlayerRelation::Opponent))
                || (json_exact_eq(second, &attached) && parse_player_relation(first, "player") == Some(PlayerRelation::Opponent)))
    {
        return build_subscription(source, Timing::AttachedOpponentDraw, false, None, None).map(Some);
    }
    if ability.event == "card.second_draw"
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("trigger.event.active_player_second_draw_or_cast")
        && matches!(conjuncts(condition).as_slice(), [first, second]
            if [(*first, *second), (*second, *first)].iter().any(|(p, n)|
                is_atom(p, "player", "eq").and_then(Value::as_str) == Some("$active_player")
                    && is_atom(n, "draw_ordinal", "eq").and_then(exact_nonneg_i32_value) == Some(2)))
    {
        return build_subscription(source, Timing::ActivePlayerSecondDraw, false, None, None).map(Some);
    }
    if ability.event == "card.drawn"
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("attachment.reference.current_or_lki")
        && json_exact_eq(node, &json!({
            "field":"source_attached_player","op":"eq","value":"$context.player"
        }))
    {
        return build_subscription(source, Timing::AttachedPlayerDraw, false, None, None).map(Some);
    }
    if ability.event == "card.drawn"
        && ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_capability("trigger.condition.fixed_public_state")
        && let [player, semantic] = conjuncts(condition).as_slice()
        && let Some(player @ (PlayerRelation::Controller | PlayerRelation::Opponent)) =
            parse_player_relation(player, "player")
        && let Some(raw) = fixed_public_condition(semantic, QUERY_CONDITION_KEYS)
        && let Some(guard @ InterveningCondition::BattlefieldCountAtLeast { minimum: 1, .. })
            = parse_battlefield_count_intervening(schema_version, raw)?
    {
        return build_subscription(source, Timing::Draw {
            player, ordinal: None,
        }, false, None, Some(guard)).map(Some);
    }
    Ok(None)
}

pub(crate) fn opponent_extra_draw_counter(schema_version:u16, ability:&AbilityIR) -> bool {
    schema_version >= 6 && ability.event == "card.draw_except_first_draw_step"
        && ability.active_zone == "battlefield" && ability.target_schema.is_none() && ability.modes.is_empty()
        && non_null_opt(&ability.trigger_limit).is_none()
        && ability.has_capability("trigger.event.normalized_card_draw")
        && ability.has_capability("trigger.leela.opponent_extra_draw_counter")
        && ability.has_capability("trigger.placement.apnap")
        && condition_opt(ability) == Some(&json!({"field":"player","op":"ne","value":"$source.controller"}))
        && ability.effects == [json!({"op":"p2_b2_21_leela_add_counter","count":1,"p2_b2_21_version":1})]
}

pub(crate) fn lower_opponent_extra_draw_counter(
    schema_version:u16, ability:&AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !opponent_extra_draw_counter(schema_version,ability) { return Ok(None); }
    build_subscription(SourceRoster::Battlefield,Timing::OpponentDrawExceptFirstDrawStep,false,None,None).map(Some)
}

pub(crate) fn lower_day_night_toggle(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let condition = json!({"any":[
        {"all":[{"field":"from","op":"eq","value":"day"},{"field":"to","op":"eq","value":"night"}]},
        {"all":[{"field":"from","op":"eq","value":"night"},{"field":"to","op":"eq","value":"day"}]}
    ]});
    if ctx.schema_version != 6 || ability.active_zone != "battlefield"
        || !ability.has_capability("trigger.event.normalized_public_action")
        || !ability.has_capability("trigger.placement.apnap")
        || condition_opt(ability) != Some(&condition)
        || non_null_opt(&ability.trigger_limit).is_some() || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
    {
        return Err(LoweringError::native("day/night trigger requires both exact public transitions"));
    }
    build_subscription(SourceRoster::Battlefield, Timing::DayNightChanged, false, None, None)
}

#[cfg(test)]
#[test]
fn day_night_toggle_requires_exact_both_directions_and_battlefield_roster() {
    use crate::lowering::input::{CardRecord, CardProgram};
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, 6);
    let condition = json!({"any":[
        {"all":[{"field":"from","op":"eq","value":"day"},{"field":"to","op":"eq","value":"night"}]},
        {"all":[{"field":"from","op":"eq","value":"night"},{"field":"to","op":"eq","value":"day"}]}
    ]});
    let mut ability = AbilityIR {
        event:"game.day_night.changed".into(), active_zone:"battlefield".into(),
        event_condition:Some(condition.clone()), capability_dependencies:vec![
            "trigger.event.normalized_public_action".into(),"trigger.placement.apnap".into()
        ], ..Default::default()
    };
    assert!(lower_day_night_toggle(&ctx,&ability).is_ok());
    ability.event_condition.as_mut().unwrap()["any"][0]["all"][0]["value"] = json!("none");
    assert!(lower_day_night_toggle(&ctx,&ability).is_err());
    ability.event_condition = Some(condition);
    ability.active_zone = "graveyard".into();
    assert!(lower_day_night_toggle(&ctx,&ability).is_err());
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
    if schema_version >= 6 && crate::lowering::batch_ops::optional_main_phase_land_mana(ability) {
        use _np_rules_native::game::artifacts::TriggerEvent;
        use _np_rules_native::game::events::{Cardinality, Subscription};
        let subscriptions = [Step::PrecombatMain, Step::PostcombatMain].map(|step| Subscription {
            source, timing: Timing::Step {
                step, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        });
        let event = TriggerEvent::Subscriptions(subscriptions.into());
        if !event.is_closed() { return Ok(None); }
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    if source == SourceRoster::Graveyard && limit.is_some() {
        return Ok(None);
    }
    let condition = condition_opt(ability);

    if ability.event == "step.begin" {
        if let Some(kind) = preparation::lower_step(ctx, ability, condition)? {
            return Ok(Some(kind));
        }
        if schema_version >= 6
            && crate::lowering::instructions::counters_tokens::bolster::matches_tapped_creature_end_step(ability)
        {
            return build_subscription(source, Timing::Step {
                step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            }, false, None, None).map(Some);
        }
        if schema_version >= 6 && greatest_stat_draw::matches_upkeep_draw(ability) {
            return build_subscription(source, Timing::Step {
                step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            }, false, None, None).map(Some);
        }
        if schema_version >= 6
            && source == SourceRoster::Graveyard
            && ability.modes.is_empty()
            && ability.target_schema.as_ref().is_none_or(Value::is_null)
            && !ability.has_coverage(COVERAGE_INTERVENING)
            && all_exact(&conjuncts(condition), &[
                json!({"field":"player","op":"eq","value":"$source.owner"}),
                json!({"field":"step","op":"eq","value":"main"}),
                json!({"field":"phase","op":"eq","value":"precombat_main"}),
            ])
        {
            return build_subscription(source, Timing::Step {
                step: Step::PrecombatMain, player: StepPlayer::Owner, only_first_postcombat_main: false,
            }, false, None, None).map(Some);
        }
        if schema_version >= 6 && limit.is_none()
            && let Some(guard) = distinct_names_upkeep(ability)
        {
            return build_subscription(source, Timing::Step {
                step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            }, false, None, Some(guard)).map(Some);
        }
        if schema_version >= 6 && limit.is_none()
            && let Some((step, _)) = controller_hand_refill(ability)
            && let Some(guard) = conjuncts(condition).last().and_then(|guard| {
                super::intervening::lower_fixed_public_intervening(schema_version, guard)
            })
        {
            return build_subscription(source, Timing::Step {
                step, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            }, false, None, Some(guard)).map(Some);
        }

        // The event actor must be the controller. The subject's controller
        // is deliberately unrestricted, and the step is any player's end step.
        if schema_version >= 6 && source == SourceRoster::Battlefield && limit.is_none()
            && ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_capability("condition.history.creature_counter_placement")
            && ability.target_schema.as_ref().is_none_or(Value::is_null)
            && let [step, guard] = conjuncts(condition).as_slice()
            && is_atom(step, "step", "eq").and_then(Value::as_str) == Some("end_step")
            && json_exact_eq(guard, &json!({
                "field":"fixed_public_state_condition","op":"truthy","value":true,
                "condition":{
                    "kind":"history_count_at_least","amount":1,"counter_name":null,"schema_version":8,
                    "history_query":{"event":"creature_counters_placed","relation":"controller",
                        "excluded_types":[],"reduction":"count","schema_version":10,
                        "types_all":["creature"],"types_any":[]}
                }
            }))
        {
            return build_subscription(source, Timing::Step {
                step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                only_first_postcombat_main: false,
            }, false, None, Some(InterveningCondition::ControllerPutCounterOnCreatureThisTurn))
                .map(Some);
        }
        if schema_version >= 6 && source == SourceRoster::Battlefield && limit.is_none()
            && ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_capability("effect.player.game_win")
            && ability.has_capability("trigger.condition.fixed_public_state")
            && ability.target_schema.as_ref().is_none_or(Value::is_null)
            && ability.modes.is_empty()
            && ability.effects.as_slice() == [json!({"op":"win_game","player":"$controller"})]
            && let [first, second, semantic] = conjuncts(condition).as_slice()
            && step_relation_clauses(schema_version, &[*first, *second])
                == Some((StepPlayer::Controller(PlayerRelation::Controller), Step::Upkeep))
            && let Some(raw) = fixed_source_counter_shape(semantic)
            && raw.get("kind").and_then(Value::as_str) == Some("controller_life_at_least")
            && raw.get("counter_name").is_some_and(Value::is_null)
            && let Some(minimum) = raw.get("amount").and_then(exact_i32_value).filter(|n| *n > 0)
        {
            return build_subscription(source, Timing::Step {
                step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            }, false, None, Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerLifeAtLeast { minimum },
            })).map(Some);
        }

        if source == SourceRoster::Graveyard && schema_version >= 6 {
            if let Some(kind) = graveyard_return::lower_end_step(ability)? {
                return Ok(Some(kind));
            }
        }

        if source == SourceRoster::Graveyard && schema_version >= 6
            && let Some((step, guard)) = graveyard_owner_step(ability, condition)
        {
            return build_subscription(
                source,
                Timing::Step { step, player: StepPlayer::Owner, only_first_postcombat_main: false },
                false, None, Some(guard),
            ).map(Some);
        }
        let (stage, intervening) = match step_relation(schema_version, condition) {
            Some(stage) => (stage, None),
            None => match intervening_step(schema_version, condition)? {
                Some((stage, guard)) => (stage, Some(guard)),
                None => match upkeep_transform_step(ctx, ability, source, limit, condition) {
                    Some((player, guard)) => ((player, Step::Upkeep), Some(guard)),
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

    if schema_version >= 6 && matches!(ability.event.as_str(), "card.drawn" | "card.second_draw")
        && ability.has_capability("trigger.event.normalized_card_draw")
        && ability.modes.is_empty() && limit.is_none()
    {
        if let Some(kind) = lower_scoped_draw(ability, source, condition, schema_version)? {
            return Ok(Some(kind));
        }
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
    if ability.event == "card.second_draw" && condition.is_none()
        && ability.has_capability("trigger.seek_out.plus_one_counter_and_two_charge_counters_spacecraft")
    {
        player = Some(PlayerRelation::Controller);
    }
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
        ConditionSubject, QueryDomain, QueryQuantity, QueryReduction,
    };
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::{Cardinality, Subscription};
    use _np_rules_native::game::state::Zone;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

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

    #[test]
    fn lowers_end_step_bolster_by_tapped_creature_count() {
        use _np_rules_native::game::artifacts::instruction::Operation;

        let record = CardRecord {
            name: "Dragonscale General".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base = LoweringContext::new(&record, &program, 6);
        let mut ability = make_ability("step.begin", "battlefield", None, &["end-step-trigger"]);
        ability.ability_id = "trigger:front:n1".into();
        ability.face_id = Some("front".into());
        ability.capability_dependencies = vec!["trigger.end_step.bolster_tapped_creatures".into()];
        ability.effects = vec![json!({
            "op": "dragonscale_general_end_step_bolster", "player": "$controller",
        })];
        let ctx = base.for_ability(&ability).unwrap();
        assert_eq!(
            crate::lowering::triggers::lower_trigger(&ctx, &ability).unwrap(),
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
                    intervening: None,
                }),
            }),
        );
        assert_eq!(
            crate::lowering::instructions::lower_instruction(
                &ctx.for_instruction(0),
                &ability.effects[0],
                &[],
            )
            .unwrap(),
            Operation::BolsterTappedCreatures,
        );
        assert_eq!(run_lower(5, &ability).unwrap(), None);
        ability.effects[0]["player"] = json!("$opponent");
        assert_eq!(run_lower(6, &ability).unwrap(), None);
        let ctx = base.for_ability(&ability).unwrap();
        assert!(
            crate::lowering::instructions::lower_instruction(
                &ctx.for_instruction(0),
                &ability.effects[0],
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_optional_graveyard_return_at_each_end_step_after_own_enchantment_arrival() {
        use _np_rules_native::game::artifacts::instruction::Operation;
        use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};
        use _np_rules_native::game::artifacts::CardType;

        let record = CardRecord {
            name: "Kami of Transience".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base = LoweringContext::new(&record, &program, 6);
        let mut ability = make_ability("step.begin", "graveyard", Some(json!({
            "all": [
                {"all": [{"field": "step", "op": "eq", "value": "end_step"}]},
                {
                    "condition": {
                        "amount": 1, "counter_name": null,
                        "history_query": {
                            "event": "permanent_arrived_graveyard", "excluded_types": [],
                            "reduction": "count", "relation": "controller", "schema_version": 1,
                            "types_all": ["enchantment"], "types_any": [],
                        },
                        "kind": "history_count_at_least", "schema_version": 8,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                },
            ],
        })), &[COVERAGE_INTERVENING, "fixed_public_state_intervening_condition"]);
        ability.ability_id = "trigger:front:n3".into();
        ability.face_id = Some("front".into());
        ability.capability_dependencies = [
            "condition.history.public_movement", "effect.choice.optional_fixed",
            "trigger.effect.fixed_event", "zone.return.triggered_self_graveyard_hand",
            "trigger.condition.fixed_public_state", "zone.self_move.activated",
        ].map(str::to_owned).to_vec();
        ability.effects = vec![json!({
            "op": "offer_optional_effect", "player": "$controller",
            "effects": [{
                "destination": "hand", "op": "self_zone_move", "origin": "graveyard",
                "source_form": "card", "tapped": false, "triggered_graveyard_hand_version": 1,
            }],
        })];
        let ctx = base.for_ability(&ability).unwrap();
        assert_eq!(
            crate::lowering::triggers::lower_trigger(&ctx, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn {
                            card_type: CardType::Enchantment,
                        },
                    }),
                }),
            }),
        );
        assert_eq!(
            crate::lowering::instructions::lower_instruction(
                &ctx.for_instruction(0),
                &ability.effects[0],
                &[],
            )
            .unwrap(),
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::ReturnSourceToHand],
                },
            },
        );
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["history_query"]["event"]
            = json!("card_arrived_graveyard");
        assert_eq!(run_lower(6, &ability).unwrap(), None);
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
    fn graveyard_combat_step_binds_controller_creature_power_and_owner() {
        let mut ability = make_ability("step.begin", "graveyard", Some(json!({
            "all": [
                {"all": [
                    {"field":"player","op":"eq","value":"$source.owner"},
                    {"field":"step","op":"eq","value":"beginning_combat"}
                ]},
                {"field":"fixed_public_state_condition","op":"truthy","value":true,
                    "condition":{
                        "schema_version":5,"kind":"controller_creature_numeric_exists",
                        "amount":null,"counter_name":null,"quantity":null,
                        "predicate":{
                            "types_all":["creature"],"zones":["battlefield"],
                            "numeric_characteristic":{"characteristic":"power","comparison":"at_least","value":4}
                        }
                    }
                }
            ]
        })), &[COVERAGE_INTERVENING]);
        ability.capability_dependencies = [
            "trigger.condition.fixed_public_state", "condition.creature.fixed_numeric_exists",
        ].into_iter().map(String::from).collect();
        assert!(matches!(run_lower(6, &ability).unwrap(), Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        }) if sub.is_graveyard_power_combat_step()));
        let mut bad = ability.clone();
        bad.event_condition.as_mut().unwrap()["all"][0]["all"][0]["value"] = json!("$source.controller");
        assert!(!matches!(run_lower(6, &bad), Ok(Some(_))));
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["types_all"]
            = json!(["artifact"]);
        assert!(!matches!(run_lower(6, &ability), Ok(Some(_))));
    }

    #[test]
    fn lowers_owners_first_main_phase_from_graveyard() {
        let mut ability = make_ability("step.begin", "graveyard", Some(json!({
            "all": [
                {"field":"player","op":"eq","value":"$source.owner"},
                {"field":"step","op":"eq","value":"main"},
                {"field":"phase","op":"eq","value":"precombat_main"},
            ]
        })), &[]);
        assert!(matches!(run_lower(6, &ability).unwrap(), Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Step {
                    step: Step::PrecombatMain, player: StepPlayer::Owner,
                    only_first_postcombat_main: false,
                },
                limit: None, intervening: None, ..
            }),
        })));
        assert!(run_lower(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!("postcombat_main");
        assert!(run_lower(6, &ability).unwrap().is_none());
    }

    #[test]
    fn second_draw_uses_the_active_seat_and_requires_the_pinned_ordinal() {
        let make = |ordinal| {
            let mut ability = make_ability("card.second_draw", "battlefield", Some(json!({"all":[
                {"field":"draw_ordinal", "op":"eq", "value":ordinal},
                {"field":"player", "op":"eq", "value":"$active_player"}
            ]})), &[]);
            ability.capability_dependencies = vec![
                "trigger.event.normalized_card_draw".into(),
                "trigger.event.active_player_second_draw_or_cast".into(),
            ];
            ability
        };
        let ability = make(2);
        assert!(matches!(run_lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::ActivePlayerSecondDraw, ..
            }) })));
        assert_eq!(run_lower(5, &ability).unwrap(), None);
        assert_eq!(run_lower(6, &make(3)).unwrap(), None);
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
    fn controller_life_win_is_a_rechecked_upkeep_condition() {
        for minimum in [40, 50] {
            let mut ab = step_with_fpsc("upkeep", json!({
                "kind":"controller_life_at_least","amount":minimum,
                "counter_name":null,"schema_version":1
            }));
            ab.effects = vec![json!({"op":"win_game","player":"$controller"})];
            ab.capability_dependencies = vec![
                "effect.player.game_win".into(), "trigger.condition.fixed_public_state".into(),
            ];
            let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
                run_lower(6, &ab).unwrap() else { panic!("missing life guard") };
            assert_eq!(sub.intervening, Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerLifeAtLeast { minimum },
            }));
            assert!(run_lower(5, &ab).ok().flatten().is_none());
            ab.event_condition.as_mut().unwrap()["all"][1]["condition"]["extra"] = json!(true);
            assert!(run_lower(6, &ab).ok().flatten().is_none());
        }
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
    fn graveyard_owner_guards_are_exact_and_versioned() {
        macro_rules! check {
            ($step:expr, $raw:expr, $guard:pat) => {{
                let mut ability = make_ability("step.begin", "graveyard", Some(json!({
                    "all":[{"all":[
                        {"field":"player","op":"eq","value":"$source.owner"},
                        {"field":"step","op":"eq","value":$step}
                    ]},{"field":"fixed_public_state_condition","op":"truthy","value":true,
                        "condition":$raw}]
                })), &[COVERAGE_INTERVENING]);
                ability.capability_dependencies.push("trigger.condition.fixed_public_state".into());
                assert!(matches!(run_lower(6, &ability).unwrap(), Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Graveyard,
                        timing: Timing::Step { player: StepPlayer::Owner, .. },
                        intervening: Some($guard), ..
                    })
                })));
                assert!(run_lower(5, &ability).unwrap().is_none());
                ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["extra"] = json!(true);
                assert!(graveyard_owner_step(&ability, condition_opt(&ability)).is_none());
            }}
        }
        check!("upkeep", json!({"amount": 1, "counter_name": null, "fact": "controller_hand_advantage", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}), InterveningCondition::ControllerHasMoreCardsThanEachOpponent);
        check!("upkeep", json!({"amount": 1, "counter_name": null, "fact": "opponent_hand_empty", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}), InterveningCondition::AnyOpponentHasEmptyHand);
        check!("end_step", json!({"amount": 3, "counter_name": null, "fact": "controller_life_gained_this_turn", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}), InterveningCondition::Public { condition: PublicCondition::QuantityAtLeast { minimum: 3, .. } });
        check!("beginning_combat", json!({"amount": 2, "counter_name": null, "history_query": {"event": "creature_died", "excluded_types": [], "reduction": "count", "relation": "any_player", "schema_version": 1, "types_all": [], "types_any": []}, "kind": "history_count_at_least", "schema_version": 8}), InterveningCondition::Public { condition: PublicCondition::QuantityAtLeast { minimum: 2, .. } });
    }

    #[test]
    fn scoped_draws_preserve_owner_attachment_and_intervening_guards() {
        {
            let mut ab = make_ability("card.drawn", "battlefield", Some(json!({"field":"source_attached_player","op":"eq","value":"$context.player"})), &[]);
            ab.effects = vec![json!({"amount":2,"op":"lose_life","player":"$context.player"}),json!({"delta":2,"op":"life","player":"$controller"})];
            ab.capability_dependencies = vec!["attachment.reference.current_or_lki".into(),"trigger.event.normalized_card_draw".into()];
            let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
                run_lower(6, &ab).unwrap() else { panic!("missing draw subscription") };
            assert!(matches!(sub.timing, Timing::AttachedPlayerDraw));
            assert_eq!(sub.intervening.is_some(), false);
            assert!(run_lower(5, &ab).unwrap().is_none());
            ab.event_condition.as_mut().unwrap()["extra"] = json!(true);
            assert!(run_lower(6, &ab).unwrap().is_none());
        }
        {
            let mut ab = make_ability("card.drawn", "graveyard", Some(json!({"all":[{"field":"player","op":"eq","value":"$source.owner"},{"field":"draw_ordinal","op":"eq","value":3}]})), &[]);
            ab.effects = vec![json!({"destination":"battlefield","op":"self_zone_move","origin":"graveyard","source_form":"card","tapped":true,"triggered_graveyard_battlefield_version":1})];
            ab.capability_dependencies = vec!["trigger.event.normalized_card_draw".into(),"zone.return.triggered_self_graveyard_battlefield".into()];
            let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
                run_lower(6, &ab).unwrap() else { panic!("missing draw subscription") };
            assert!(matches!(sub.timing, Timing::Draw { player: PlayerRelation::Controller, ordinal: Some(3) }));
            assert_eq!(sub.intervening.is_some(), false);
            assert!(run_lower(5, &ab).unwrap().is_none());
            ab.event_condition.as_mut().unwrap()["extra"] = json!(true);
            assert!(run_lower(6, &ab).unwrap().is_none());
        }
        {
            let mut ab = make_ability("card.drawn", "battlefield", Some(json!({"all":[{"field":"player","op":"ne","value":"$source.controller"},{"condition":{"amount":1,"counter_name":null,"kind":"query_count_at_least","predicate":null,"quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"query":{"colors_all":["R"],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"schema_version":1,"scope":"controller_zone"},"schema_version":2},"field":"fixed_public_state_condition","op":"truthy","value":true}]})), &[COVERAGE_INTERVENING]);
            ab.effects = vec![json!({"effects":[{"amount":1,"op":"damage","source":"$source","target":"$context.player"}],"op":"offer_optional_effect","player":"$controller"})];
            ab.capability_dependencies = vec!["trigger.condition.fixed_public_state".into(),"trigger.event.normalized_card_draw".into()];
            let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
                run_lower(6, &ab).unwrap() else { panic!("missing draw subscription") };
            assert!(matches!(sub.timing, Timing::Draw { player: PlayerRelation::Opponent, ordinal: None }));
            assert_eq!(sub.intervening.is_some(), true);
            assert!(run_lower(5, &ab).unwrap().is_none());
            ab.event_condition.as_mut().unwrap()["extra"] = json!(true);
            assert!(run_lower(6, &ab).unwrap().is_none());
        }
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

    fn transform_fixture(
        active_face_id: &str,
        mode: &str,
        template_id: &str,
    ) -> (CardRecord, CardProgram, AbilityIR) {
        let record = CardRecord {
            layout: "transform".to_string(),
            faces: vec![
                FaceIR {
                    name: "Day Face".to_string(),
                    ..FaceIR::default()
                },
                FaceIR {
                    name: "Night Face".to_string(),
                    ..FaceIR::default()
                },
            ],
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![
                FaceIR {
                    face_id: "Day Face".to_string(),
                    name: "Day Face".to_string(),
                    ..FaceIR::default()
                },
                FaceIR {
                    face_id: "Night Face".to_string(),
                    name: "Night Face".to_string(),
                    ..FaceIR::default()
                },
            ],
            ..CardProgram::default()
        };
        let ability = AbilityIR {
            key: format!("{active_face_id}:n1"),
            ability_id: "n1".to_string(),
            face_id: Some(active_face_id.to_string()),
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec![COVERAGE_INTERVENING.to_string()],
            effects: vec![json!({
                "op": "transform",
                "card": "$source.zone_object",
                "expected_transform_count": "$source.transform_count",
            })],
            event_condition: Some(json!({
                "field": "previous_turn_spell_transform_condition",
                "mode": mode,
                "op": "eq",
                "value": true,
            })),
            provenance: json!({
                "face_id": active_face_id,
                "template_id": template_id,
            }),
            ..AbilityIR::default()
        };
        (record, program, ability)
    }

    fn run_transform_lower(
        schema_version: u16,
        record: &CardRecord,
        program: &CardProgram,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        let base_ctx = LoweringContext::new(record, program, schema_version);
        let ctx = base_ctx.for_ability(ability)?;
        lower_step_or_draw_subscription(&ctx, ability)
    }

    #[test]
    fn lowers_previous_turn_spell_transform_upkeep_for_any_player_on_v6() {
        for (face_id, raw_mode, template_id, expected_mode) in [
            (
                "Day Face",
                "no_spells",
                "previous-turn-no-spells-self-transform-v1",
                PreviousTurnSpellMode::NoSpells,
            ),
            (
                "Night Face",
                "one_player_two_or_more",
                "previous-turn-player-two-spells-self-transform-v1",
                PreviousTurnSpellMode::OnePlayerTwoOrMore,
            ),
        ] {
            let (record, program, ability) = transform_fixture(face_id, raw_mode, template_id);
            assert_eq!(
                run_transform_lower(6, &record, &program, &ability).unwrap(),
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Any),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: Some(InterveningCondition::Public {
                            condition: PublicCondition::PreviousTurnSpellCondition {
                                mode: expected_mode,
                            },
                        }),
                    }),
                })
            );
            assert_eq!(
                run_transform_lower(5, &record, &program, &ability).unwrap(),
                None
            );
        }
    }

    #[test]
    fn lowers_controller_upkeep_transform_if_all_players_have_at_most_ten_life() {
        let (record, program, mut ability) = transform_fixture(
            "Day Face", "no_spells", "upkeep-all-life-threshold-transform-v1",
        );
        ability.capability_dependencies = [
            "permanent.transform.face_change", "trigger.condition.fixed_public_state",
        ].map(str::to_owned).to_vec();
        ability.event_condition = Some(json!({
            "field": "controller_upkeep_each_life_at_most_ten", "op": "eq", "value": true,
        }));
        assert_eq!(
            run_transform_lower(6, &record, &program, &ability).unwrap(),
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
                        condition: PublicCondition::AllPlayersLifeAtMost { maximum: 10 },
                    }),
                }),
            }),
        );
        assert_eq!(run_transform_lower(5, &record, &program, &ability).unwrap(), None);
        ability.event_condition.as_mut().unwrap()["value"] = json!(false);
        assert_eq!(run_transform_lower(6, &record, &program, &ability).unwrap(), None);
    }

    #[test]
    fn rejects_malformed_previous_turn_spell_transform_upkeep_variants() {
        // Adjacent malformed mode (two players casting once each != one player casting twice).
        let (record, program, bad_mode) = transform_fixture(
            "Night Face",
            "two_spells_total",
            "previous-turn-player-two-spells-self-transform-v1",
        );
        assert_eq!(
            run_transform_lower(6, &record, &program, &bad_mode).unwrap(),
            None
        );

        // Template/mode mismatch.
        let (record, program, mismatched_template) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-player-two-spells-self-transform-v1",
        );
        assert_eq!(
            run_transform_lower(6, &record, &program, &mismatched_template).unwrap(),
            None
        );

        // Extra key, wrong op, non-bool value, and false value.
        let (record, program, mut extra_key) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        extra_key.event_condition = Some(json!({
            "field": "previous_turn_spell_transform_condition",
            "mode": "no_spells",
            "op": "eq",
            "value": true,
            "extra": 1,
        }));
        assert_eq!(
            run_transform_lower(6, &record, &program, &extra_key).unwrap(),
            None
        );

        let (record, program, mut wrong_op) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        wrong_op.event_condition = Some(json!({
            "field": "previous_turn_spell_transform_condition",
            "mode": "no_spells",
            "op": "truthy",
            "value": true,
        }));
        assert_eq!(
            run_transform_lower(6, &record, &program, &wrong_op).unwrap(),
            None
        );

        let (record, program, mut int_value) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        int_value.event_condition = Some(json!({
            "field": "previous_turn_spell_transform_condition",
            "mode": "no_spells",
            "op": "eq",
            "value": 1,
        }));
        assert_eq!(
            run_transform_lower(6, &record, &program, &int_value).unwrap(),
            None
        );

        let (record, program, mut false_value) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        false_value.event_condition = Some(json!({
            "field": "previous_turn_spell_transform_condition",
            "mode": "no_spells",
            "op": "eq",
            "value": false,
        }));
        assert_eq!(
            run_transform_lower(6, &record, &program, &false_value).unwrap(),
            None
        );

        // Missing intervening coverage, non-battlefield zone, trigger_limit, target_schema.
        let (record, program, mut no_cov) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        no_cov.coverage.clear();
        assert_eq!(
            run_transform_lower(6, &record, &program, &no_cov).unwrap(),
            None
        );

        let (record, program, mut gy) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        gy.active_zone = "graveyard".to_string();
        assert_eq!(run_transform_lower(6, &record, &program, &gy).unwrap(), None);

        let (record, program, mut limited) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert_eq!(
            run_transform_lower(6, &record, &program, &limited).unwrap(),
            None
        );

        let (record, program, mut targeted) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        targeted.target_schema = Some(json!({"min": 1, "max": 1}));
        assert_eq!(
            run_transform_lower(6, &record, &program, &targeted).unwrap(),
            None
        );

        // Wrong effect shape (missing expected_transform_count or non-self target).
        let (record, program, mut bad_effect) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        bad_effect.effects = vec![json!({"op": "transform", "card": "$source.zone_object"})];
        assert_eq!(
            run_transform_lower(6, &record, &program, &bad_effect).unwrap(),
            None
        );

        // Non-transform layout, missing linked face, and unrelated active face.
        let (mut mdfc_record, program, ability) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        mdfc_record.layout = "modal_dfc".to_string();
        assert_eq!(
            run_transform_lower(6, &mdfc_record, &program, &ability).unwrap(),
            None
        );

        let (record, mut dup_program, ability) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        dup_program.faces[1].face_id = "Day Face".to_string();
        assert_eq!(
            run_transform_lower(6, &record, &dup_program, &ability).unwrap(),
            None
        );

        let (record, program, ability) = transform_fixture(
            "Day Face",
            "no_spells",
            "previous-turn-no-spells-self-transform-v1",
        );
        let wrong_face_ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&ability)
            .unwrap();
        let mismatched_ctx = LoweringContext {
            face: Some(&program.faces[1]),
            ..wrong_face_ctx
        };
        assert_eq!(
            lower_step_or_draw_subscription(&mismatched_ctx, &ability).unwrap(),
            None
        );
    }

    #[test]
    fn every_end_step_creature_counter_guard_requires_exact_actor_history() {
        let mut ability = make_ability("step.begin", "battlefield", Some(json!({"all":[{"all":[{"field":"step","op":"eq","value":"end_step"}]},{"condition":{"amount":1,"counter_name":null,"history_query":{"event":"creature_counters_placed","excluded_types":[],"reduction":"count","relation":"controller","schema_version":10,"types_all":["creature"],"types_any":[]},"kind":"history_count_at_least","schema_version":8},"field":"fixed_public_state_condition","op":"truthy","value":true}]})),
            &[COVERAGE_INTERVENING]);
        ability.capability_dependencies.push("condition.history.creature_counter_placement".into());
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            run_lower(6, &ability).unwrap() else { panic!("missing history trigger") };
        assert_eq!(sub.intervening, Some(InterveningCondition::ControllerPutCounterOnCreatureThisTurn));
        assert!(matches!(sub.timing, Timing::Step { step: Step::End,
            player: StepPlayer::Controller(PlayerRelation::Any), .. }));
        assert!(run_lower(5, &ability).unwrap().is_none());
        for (key, value) in [("relation", json!("opponent")), ("schema_version", json!(9)),
            ("types_any", json!(["artifact"])), ("unexpected", json!(true))] {
            let mut bad = ability.clone();
            bad.event_condition.as_mut().unwrap()["all"][1]["condition"]["history_query"][key] = value;
            assert!(run_lower(6, &bad).unwrap().is_none());
        }
    }

    #[test]
    fn lowers_descend_and_discard_step_begin_intervening_envelopes() {
        use _np_rules_native::game::artifacts::CardType;
        use _np_rules_native::game::artifacts::quantity::{TurnMetric, ZoneScope};

        let descend = step_with_fpsc(
            "end_step",
            json!({
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "card_arrived_graveyard",
                    "excluded_types": [],
                    "origin": null,
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 2,
                    "types_all": [],
                    "types_any": [
                        "artifact",
                        "battle",
                        "creature",
                        "enchantment",
                        "land",
                        "planeswalker",
                    ],
                },
                "schema_version": 8,
            }),
        );
        assert_eq!(
            run_lower(6, &descend).unwrap(),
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
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(
                                    TurnMetric::CardsArrivedGraveyard {
                                        scope: ZoneScope::Controller,
                                        from_battlefield_only: false,
                                        exclude_battlefield_origin: false,
                                        types_all: vec![],
                                        types_any: vec![
                                            CardType::Artifact,
                                            CardType::Battle,
                                            CardType::Creature,
                                            CardType::Enchantment,
                                            CardType::Land,
                                            CardType::Planeswalker,
                                        ],
                                    },
                                ),
                                predicate: ObjectPredicate::default(),
                                reduction: QueryReduction::Count,
                            },
                            minimum: 1,
                        },
                    }),
                }),
            })
        );
        assert_eq!(run_lower(5, &descend).unwrap(), None);

        let discard_any_end_step = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {
                        "all": [
                            {"field": "step", "op": "eq", "value": "end_step"},
                        ]
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "kind": "history_count_at_least",
                            "amount": 1,
                            "counter_name": null,
                            "history_query": {
                                "event": "card_discarded",
                                "excluded_types": [],
                                "reduction": "count",
                                "relation": "any_player",
                                "schema_version": 1,
                                "types_all": [],
                                "types_any": [],
                            },
                            "schema_version": 8,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(6, &discard_any_end_step).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(TurnMetric::CardsDiscarded {
                                    scope: ZoneScope::AllPlayers,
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
        assert_eq!(run_lower(5, &discard_any_end_step).unwrap(), None);
    }

    #[test]
    fn lowers_unique_player_maximum_and_max_player_life_lost_step_begin() {
        use _np_rules_native::game::artifacts::quantity::{
            PlayerMaximumMetric, TurnMetric, ZoneScope,
        };

        let unique_creatures = step_with_fpsc(
            "upkeep",
            json!({
                "kind": "public_fact_at_least",
                "amount": 1,
                "counter_name": null,
                "fact": "unique_player_maximum",
                "fact_parameter": "creature_count",
                "predicate": null,
                "quantity": null,
                "schema_version": 4,
            }),
        );
        assert_eq!(
            run_lower(6, &unique_creatures).unwrap(),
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
                        condition: PublicCondition::UniquePlayerMaximum {
                            metric: PlayerMaximumMetric::CreatureCount,
                        },
                    }),
                }),
            })
        );
        assert_eq!(run_lower(5, &unique_creatures).unwrap(), None);

        let opp_max_life_lost = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {
                        "all": [
                            {"field": "step", "op": "eq", "value": "end_step"},
                        ]
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "kind": "history_count_at_least",
                            "amount": 3,
                            "counter_name": null,
                            "history_query": {
                                "event": "player_lost_life",
                                "excluded_types": [],
                                "reduction": "max_player_amount",
                                "relation": "opponents",
                                "schema_version": 1,
                                "types_all": [],
                                "types_any": [],
                            },
                            "schema_version": 8,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(6, &opp_max_life_lost).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::TurnHistory(TurnMetric::MaxPlayerLifeLost {
                                    scope: ZoneScope::Opponent,
                                }),
                                predicate: ObjectPredicate::default(),
                                reduction: QueryReduction::Count,
                            },
                            minimum: 3,
                        },
                    }),
                }),
            })
        );
        assert_eq!(run_lower(5, &opp_max_life_lost).unwrap(), None);
    }
}

/// The actual draw's player differs from both the observer and the turn's active player.
pub(super) fn lower_off_turn_draw_result(
    version: u16,
    ability: &crate::lowering::input::AbilityIR,
) -> crate::lowering::context::LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    use _np_rules_native::game::events::{SourceRoster, Timing, UsageLimit};
    use serde_json::json;
    if version != 6 || ability.event != "card.drawn" || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || !ability.modes.is_empty()
        || !ability.has_coverage("fixed_opponent_off_turn_draw")
        || !["trigger.condition.opponent_off_turn_draw","trigger.effect.fixed_event",
            "trigger.event.normalized_card_draw","trigger.placement.apnap","trigger.usage.once_per_turn",
            "token.creation.fixed_definition","mana.activated.fixed_output"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || ability.trigger_limit.as_ref() != Some(&json!({"kind":"once_per_turn","schema_version":1}))
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"ne","value":"$source.controller"},
            {"field":"draw_recipient_is_not_active_player","op":"truthy","value":true}
        ]}))
        || ability.effects != [json!({"op":"create_token","controller":"$controller",
            "name":"Treasure Token","quantity":1,"tapped":true,
            "characteristics":{"activated_ability_profile":"tap_sac_any_color_mana_v1",
                "display_text":"{T}, Sacrifice this token: Add one mana of any color.",
                "literal_token_name_version":1,"type_line":"Token Artifact — Treasure"}})]
    {
        return Ok(None);
    }
    super::common::build_subscription(SourceRoster::Battlefield, Timing::OpponentOffTurnDraw,
        false, Some(UsageLimit::OncePerTurnLiveIncarnation), None).map(Some)
}
