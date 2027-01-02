//! Discard, life, counter, attachment, turned-face-up, sacrificed, multi-event, and v5 timing lowerers.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::{AbilityKind, CardType};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::trigger::{AttachmentChangeKind, LifeDirection, PlayerRelation, TriggerEvent};
use np_card_program::event_spec::{AttachmentTargetKind, AttackSubject, BlockSubject, Cardinality, EventTimePhase, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, UsageLimit, ZoneTiming};
use np_game_types::object::Zone;
use serde_json::{Value, json};
use std::collections::BTreeSet;
use np_lowering_input::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::parse_zone;

use super::combat::lower_v6_attack_subscription;
use super::common::{all_exact, battlefield_predicate, build_subscription, condition_opt, conjuncts, eligible_shell, exact_i32_value, exact_nonneg_i32_value, has_modal_body, is_atom, is_truthy_atom, json_exact_eq, non_null_opt, parse_live_limit, parse_normalized_counter_name, parse_player_relation, source_object_clause};
use super::entry_and_zone::counters::{
    counter_put_is_per_counter, extract_counter_put_qualifiers,
    parse_counter_removed_exile_condition, parse_counter_threshold_condition,
};
use super::entry_and_zone::{lower_leave_graveyard_subscription, parse_zone_limit};
use super::intervening::{PUBLIC_FACT_CONDITION_KEYS, QUERY_CONDITION_KEYS, fixed_public_condition, lower_fixed_public_intervening, lower_turn_history_public_fact_intervening, parse_battlefield_count_intervening};
use super::{COVERAGE_BATCH, COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING};
use super::predicates::{PredicateAccumulator, PredicateFields, lower_spell_cast_clauses, lower_zone_any_of_clause};
use super::spell_cast::{lower_spell_cast_or_copy_subscription, lower_spell_cast_subscription};

pub(super) fn lower_discard_action(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 || !ability.modes.is_empty()
        || !ability.has_capability("trigger.event.normalized_zone_change")
        || !ability.has_capability("trigger.placement.apnap")
    {
        return Err(LoweringError::native("discard action requires a normalized v6 trigger"));
    }
    match ability.event.as_str() {
        "card.discarded.batch"
            if eligible_shell(ability, &["battlefield"], true, false, false, false, false, true)
                && ability.has_capability("trigger.event.normalized_discard_batch")
                && condition_opt(ability).is_some_and(|condition| json_exact_eq(
                    condition,
                    &json!({"field":"previous_controller","op":"eq","value":"$source.controller"}),
                )) =>
        {
            build_subscription(
                SourceRoster::Battlefield,
                Timing::Discard { player: PlayerRelation::Controller },
                true,
                None,
                None,
            )
        }
        "card.discarded.opponent_effect.self"
            if eligible_shell(ability, &["public_discard_destination"], true, true, false, false, false, true)
                && ability.has_capability("trigger.source.opponent_effect_discard")
                && ability.has_capability("zone.discard.typed_cause")
                && condition_opt(ability).is_none() =>
        {
            Ok(AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect })
        }
        _ => Err(LoweringError::native("unsupported discard trigger condition, source or scope")),
    }
}

fn lower_discard_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "card.discarded" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);

    // Simple Timing::Discard path (supports optional OncePerTurnLiveIncarnation limit).
    let mut simple_player: Option<PlayerRelation> = None;
    let mut is_simple = true;
    for clause in &clauses {
        if simple_player.is_none()
            && let Some(rel) = parse_player_relation(clause, "previous_controller")
                .or_else(|| parse_player_relation(clause, "player"))
        {
            simple_player = Some(rel);
        } else {
            is_simple = false;
            break;
        }
    }
    if is_simple {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Discard {
                player: simple_player.unwrap_or(PlayerRelation::Any),
            },
            false,
            limit,
            None,
        )
        .map(Some);
    }

    // Filtered card.discarded path -> TriggerEvent::CardDiscarded { player, predicate }.
    if raw_limit.is_some() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["previous_controller", "player"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Hand, Zone::Graveyard], None);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if acc.subject == Some(SubjectRelation::Source) || acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let player = match acc.predicate.controller {
        ControllerRelation::Any => PlayerRelation::Any,
        ControllerRelation::ContextController => PlayerRelation::Controller,
        ControllerRelation::Opponent => PlayerRelation::Opponent,
    };
    // Avoid duplicating controller check on predicate when already carried by `player`.
    acc.predicate.controller = ControllerRelation::Any;
    let event = TriggerEvent::CardDiscarded {
        player,
        predicate: Some(acc.predicate),
    };
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(AbilityKind::Triggered { event }))
}

fn lower_committed_life_gain(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use np_card_program::event_spec::LifeGainScope;
    if schema_version < 6
        || !eligible_shell(ability, &["graveyard", "battlefield"], true, false, false, false, false, false)
        || !ability.modes.is_empty()
        || !ability.has_coverage("trigger-event-normalized-life-gain")
        || !["trigger.event.normalized_life_gain", "trigger.effect.fixed_event", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    let owner = json!({"field":"player","op":"eq","value":"$source.owner"});
    let opponent = json!({"field":"player","op":"ne","value":"$source.owner"});
    let controller = json!({"field":"player","op":"eq","value":"$source.controller"});
    let on_turn = json!({"field":"active_player","op":"eq","value":"$source.controller"});
    let first = ability.has_capability("trigger.event.first_life_gain");
    let (source, scope) = match (ability.active_zone.as_str(), ability.event.as_str()) {
        ("graveyard", "life.gained") if !first && all_exact(&clauses, &[opponent]) =>
            (SourceRoster::Graveyard, LifeGainScope::Opponent),
        ("graveyard", "life.first_gain") if first && all_exact(&clauses, &[owner]) =>
            (SourceRoster::Graveyard, LifeGainScope::FirstForController),
        ("battlefield", "life.first_gain") if first && all_exact(&clauses, &[controller.clone(), on_turn]) =>
            (SourceRoster::Battlefield, LifeGainScope::FirstOnControllerTurn),
        ("battlefield", "life.first_gain") if first && all_exact(&clauses, &[controller]) =>
            (SourceRoster::Battlefield, LifeGainScope::FirstForController),
        _ => return Ok(None),
    };
    build_subscription(source, Timing::LifeGain { scope }, false, None, None).map(Some)
}

fn lower_life_subscription(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }

    if ability.event == "life.first_gain" {
        if raw_limit.is_some() {
            return Ok(None);
        }
        let mut recipient: Option<PlayerRelation> = None;
        for clause in clauses {
            if recipient.is_none()
                && let Some(rel) = parse_player_relation(clause, "player")
            {
                recipient = Some(rel);
            } else {
                return Ok(None);
            }
        }
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Life {
                recipient: recipient.unwrap_or(PlayerRelation::Controller),
                direction: LifeDirection::Gain,
            },
            false,
            Some(UsageLimit::OncePerTurnLiveIncarnation),
            None,
        )
        .map(Some);
    }

    let fixed_dir = match ability.event.as_str() {
        "life.gained" => Some(LifeDirection::Gain),
        "life.lost" => Some(LifeDirection::Loss),
        "life.change" => None,
        _ => return Ok(None),
    };

    let mut recipient: Option<PlayerRelation> = None;
    let mut direction = fixed_dir;
    let mut minimum: Option<u32> = None;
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
        } else if minimum.is_none()
            && let Some(val) = is_atom(clause, "amount", "gte")
            && let Some(raw) = exact_nonneg_i32_value(val).filter(|&n| n > 0)
        {
            minimum = Some(raw as u32);
        } else {
            return Ok(None);
        }
    }
    let Some(direction) = direction else {
        return Ok(None);
    };
    let recipient = recipient.unwrap_or(PlayerRelation::Any);
    if let Some(min) = minimum {
        if raw_limit.is_some() {
            return Ok(None);
        }
        let event = match direction {
            LifeDirection::Gain => TriggerEvent::LifeGained {
                recipient,
                minimum: Some(min),
            },
            LifeDirection::Loss => TriggerEvent::LifeLost {
                recipient,
                minimum: Some(min),
            },
        };
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Life {
            recipient,
            direction,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

pub(super) fn lower_counter_removed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "counter.removed" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let condition = condition_opt(ability);
    if let Some(cond) = condition
        && let Some(exile_spec) = parse_counter_removed_exile_condition(cond)
    {
        if schema_version < 6 || ability.active_zone != "exile" || exile_spec.counter != "time"
            || limit.is_some() || !ability.modes.is_empty()
            || (exile_spec.owner_only
                && !super::entry_and_zone::counters::exile_owner_time_surveil(ability))
            || !ability.has_capability("trigger.event.normalized_counter_removal")
            || !ability.has_capability("trigger.placement.apnap")
        {
            return Ok(None);
        }
        return build_subscription(
            SourceRoster::Exile,
            Timing::CounterRemoved {
                owner_only: exile_spec.owner_only,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Exile], ..Default::default() },
                counter: Some(exile_spec.counter),
                last_only: false,
                exile_source: true,
            },
            false, None, None,
        ).map(Some);
    }
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    let mut counter: Option<String> = None;
    let mut seen_before_gt_zero = false;
    let mut seen_after_eq_zero = false;
    let mut seen_amount_pos = false;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "counter_before", "gt")
            && exact_i32_value(val) == Some(0)
        {
            if seen_before_gt_zero {
                return Ok(None);
            }
            seen_before_gt_zero = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "counter_after", "eq")
            && exact_i32_value(val) == Some(0)
        {
            if seen_after_eq_zero {
                return Ok(None);
            }
            seen_after_eq_zero = true;
            continue;
        }
        if is_atom(clause, "amount", "gt").and_then(exact_i32_value) == Some(0)
            || is_atom(clause, "amount", "gte").and_then(exact_i32_value) == Some(1)
        {
            if seen_amount_pos {
                return Ok(None);
            }
            seen_amount_pos = true;
            continue;
        }
        if let Some(val) =
            is_atom(clause, "counter_name", "eq").or_else(|| is_atom(clause, "counter", "eq"))
        {
            if counter.is_some() {
                return Ok(None);
            }
            let Some(name) = val.as_str().and_then(parse_normalized_counter_name) else {
                return Err(LoweringError::native(
                    "counter_removed trigger counter name must be normalized lowercase ASCII",
                ));
            };
            counter = Some(name);
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if seen_before_gt_zero != seen_after_eq_zero {
        return Ok(None);
    }
    let last_only = seen_before_gt_zero && seen_after_eq_zero;
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::Other {
        acc.predicate.exclude_source = false;
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::CounterRemoved {
            subject,
            predicate: acc.predicate,
            counter,
            last_only,
            exile_source: false, owner_only: false,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_counter_threshold_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != "counter.committed_transition.v1"
        || ability.active_zone != "battlefield" || ability.has_coverage(COVERAGE_BATCH)
        || !ability.has_capability("trigger.event.committed_counter_placement_transition")
        || !ability.has_capability("trigger.placement.apnap")
        || ability.trigger_limit.is_some() || ability.target_schema.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let Some(transition) = parse_counter_threshold_condition(condition) else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::CounterPlaced {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some(transition.counter),
            per_counter: false,
            threshold: Some(transition.threshold),
            actor_controller: false,
        },
        false, None, None,
    ).map(Some)
}

#[cfg(test)]
#[test]
fn committed_counter_threshold_requires_source_incarnation_and_crossing() {
    let mut ability = AbilityIR {
        event: "counter.committed_transition.v1".into(), active_zone: "battlefield".into(),
        capability_dependencies: vec!["trigger.event.committed_counter_placement_transition".into(),
            "trigger.placement.apnap".into()],
        event_condition: Some(serde_json::json!({"all":[
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"card_object_identity","op":"eq","value":"$source.logical_object_id"},
            {"field":"counter","op":"eq","value":"+1/+1"},
            {"field":"before","op":"lt","value":10},
            {"field":"after","op":"gte","value":10}
        ]})),
        ..Default::default()
    };
    assert!(matches!(lower_counter_threshold_subscription(6, &ability).unwrap(),
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            timing: Timing::CounterPlaced { threshold: Some(10), subject: SubjectRelation::Source, .. }, ..
        }) })));
    ability.event_condition.as_mut().unwrap()["all"][1]["value"] = serde_json::json!("$context.card_object_identity");
    assert!(lower_counter_threshold_subscription(6, &ability).unwrap().is_none());
}

fn lower_counter_placed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(per_counter) = counter_put_is_per_counter(ability.event.as_str()) else {
        return Ok(None);
    };
    if ability.has_coverage(COVERAGE_BATCH)
        || (per_counter && (schema_version < 6
            || !ability.has_capability("trigger.event.normalized_counter_placement")
            || !ability.has_capability("trigger.placement.apnap")
            || !ability.has_coverage(COVERAGE_FRAGMENT)
            || !ability.modes.is_empty()))
    {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let Some((qualifier, clauses)) = extract_counter_put_qualifiers(&clauses) else {
        return Ok(None);
    };
    if qualifier.any_counter_kind
        || (per_counter && (!qualifier.amount_gte_one
            || (limit.is_some() && !ability.has_capability("trigger.usage.once_per_turn"))))
        || (!per_counter && ability.event != "counter.put"
            && (qualifier.placing_controller || qualifier.amount_gte_one))
    {
        // `counter_kind_index == 1` requires batch-level first-kind deduplication
        // across simultaneous multi-kind placements (CR 122.6); fail closed rather
        // than over-triggering. `placing_player` lowers to `actor_controller: true`
        // only on normalized placement envelopes that carry a committed actor.
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for excluded in qualifier.excluded_subtypes {
        if !acc.predicate.subtypes_none.contains(&excluded) {
            acc.predicate.subtypes_none.push(excluded);
        }
    }
    let mut counter: Option<String> = None;
    for clause in clauses {
        if let Some(val) =
            is_atom(clause, "counter_name", "eq").or_else(|| is_atom(clause, "counter", "eq"))
        {
            if counter.is_some() {
                return Ok(None);
            }
            let Some(name) = val.as_str().and_then(parse_normalized_counter_name) else {
                return Err(LoweringError::native(
                    "counter_placed trigger counter name must be normalized lowercase ASCII",
                ));
            };
            counter = Some(name);
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::Other {
        acc.predicate.exclude_source = false;
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::CounterPlaced {
            subject,
            predicate: acc.predicate,
            counter,
            per_counter,
            threshold: None,
            actor_controller: qualifier.placing_controller,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_attachment_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let change = match ability.event.as_str() {
        "attachment.changed" => AttachmentChangeKind::Any,
        "attachment.attach" => AttachmentChangeKind::Attached,
        "attachment.unattach" | "attachment.unattached" => AttachmentChangeKind::Unattached,
        _ => return Ok(None),
    };
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    let mut target_kind: Option<AttachmentTargetKind> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "target_kind", "eq") {
            if target_kind.is_some() {
                return Ok(None);
            }
            target_kind = match val.as_str() {
                Some("permanent") => Some(AttachmentTargetKind::Permanent),
                Some("player") => Some(AttachmentTargetKind::Player),
                _ => return Ok(None),
            };
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if change == AttachmentChangeKind::Any {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        if subject == SubjectRelation::Other {
            acc.predicate.exclude_source = false;
        }
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::AttachmentChanged {
                subject,
                predicate: acc.predicate,
                target_kind: target_kind.unwrap_or(AttachmentTargetKind::Any),
            },
            false,
            limit,
            None,
        )
        .map(Some);
    }
    if raw_limit.is_some() || target_kind.is_some() || subject == SubjectRelation::Source {
        return Err(LoweringError::native(format!(
            "{} trigger with source subject, target_kind, or trigger_limit requires AttachmentChangeKind on Timing::AttachmentChanged",
            ability.event
        )));
    }
    let predicate = (acc.predicate != battlefield_predicate()).then_some(acc.predicate);
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::AttachmentChanged { change, predicate },
    }))
}

fn lower_transform_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_MULTI_EVENT)
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else { return Ok(None) };
    if let Some(timing) = super::entry_and_zone::named_source_transform(schema_version, ability, condition) {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    let clauses = conjuncts(Some(condition));
    let controller = json!({"field":"controller", "op":"eq", "value":"$source.controller"});
    let mut predicate = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        ..battlefield_predicate()
    };
    if all_exact(&clauses, &[
        controller.clone(),
        json!({"field":"types", "op":"contains_any", "value":["creature"]}),
        json!({"not":{"field":"subtypes", "op":"contains_any", "value":["human"]}}),
    ]) {
        predicate.types_all.push(CardType::Creature);
        predicate.subtypes_none.push("human".into());
    } else if all_exact(&clauses, &[
        controller,
        json!({"field":"subtypes", "op":"contains_any", "value":["phyrexian"]}),
    ]) {
        predicate.subtypes_any.push("phyrexian".into());
    } else {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Transformed { predicate },
        false,
        None,
        None,
    ).map(Some)
}

fn lower_turned_face_up_subscription(
    schema_version: u16,
    ability: &AbilityIR,
    is_turned_face_up_creature_growth: fn(&AbilityIR) -> bool,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "permanent.turned_face_up" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let controller_turn = json!({
        "field":"fixed_public_state_condition", "op":"truthy", "value":true,
        "condition":{"amount":null,"counter_name":null,"kind":"controller_turn","schema_version":1}
    });
    if ability.has_coverage(COVERAGE_INTERVENING) {
        if schema_version < 6 || limit.is_some()
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
            || !ability.has_capability("trigger.condition.fixed_public_state")
            || !all_exact(&clauses, &[source_object_clause(), controller_turn])
        {
            return Ok(None);
        }
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                actor: PlayerRelation::Any,
            },
            false,
            None,
            Some(InterveningCondition::Public {
                condition: np_card_program::artifacts::quantity::PublicCondition::ControllerTurn,
            }),
        ).map(Some);
    }
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let mut subject: Option<SubjectRelation> = None;
    let mut actor: Option<PlayerRelation> = None;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if json_exact_eq(clause, &source_object_clause()) {
            if subject.is_some() {
                return Ok(None);
            }
            subject = Some(SubjectRelation::Source);
        } else if json_exact_eq(clause, &other_card) {
            if subject.is_some() {
                return Ok(None);
            }
            subject = Some(SubjectRelation::Other);
        } else if let Some(rel) = parse_player_relation(clause, "turn_face_up_actor") {
            if actor.is_some() {
                return Ok(None);
            }
            actor = Some(rel);
        } else {
            remaining.push(clause);
        }
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in remaining {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if schema_version >= 6 && is_turned_face_up_creature_growth(ability)
    {
        acc.predicate.types_all.push(CardType::Creature);
    }
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::TurnedFaceUp {
            subject: subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            actor: actor.unwrap_or(PlayerRelation::Any),
        },
        cardinality: Cardinality::EachMember,
        limit,
        intervening: None,
    };
    np_lower_cast_perms::face_down::validate_turned_face_up_trigger(schema_version, &subscription)?;
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    }))
}

fn lower_sacrificed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == "permanent.sacrificed.self" {
        if schema_version < 6 || ability.has_coverage(COVERAGE_BATCH) || ability.has_coverage(COVERAGE_INTERVENING)
            || non_null_opt(&ability.trigger_limit).is_some()
            || !ability.has_capability("trigger.effect.fixed_event")
            || !ability.has_capability("trigger.event.normalized_zone_change")
        {
            return Ok(None);
        }
        let condition = condition_opt(ability);
        let (kind, subtypes) = if condition == Some(&json!({"field":"subtypes","op":"contains_any","value":["aura"]})) {
            (CardType::Enchantment, vec!["aura".into()])
        } else if condition == Some(&json!({"field":"types","op":"contains_any","value":["creature"]}))
            && ability.target_schema.is_none()
            && ability.has_capability("resolution.effect_program.bound_references")
            && ability.has_capability("resolution.effect_program.closed_components")
        {
            (CardType::Creature, vec![])
        } else {
            return Ok(None);
        };
        return build_subscription(SourceRoster::Battlefield, Timing::Sacrificed {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![kind],
                subtypes_all: subtypes, ..ObjectPredicate::default()
            },
            previous_controller: PlayerRelation::Controller, token: None, during_own_turn: false,
        }, false, None, None).map(Some);
    }
    if ability.event != "permanent.sacrificed" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_zone_limit(ZoneTiming::Leave, non_null_opt(&ability.trigger_limit))
    else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let own_turn_clause =
        json!({"field": "source_controller_is_active_player", "op": "eq", "value": true});
    let mut previous_controller: Option<PlayerRelation> = None;
    let mut during_own_turn = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "previous_controller") {
            if previous_controller.is_some() {
                return Ok(None);
            }
            previous_controller = Some(rel);
        } else if json_exact_eq(clause, &own_turn_clause) {
            if during_own_turn {
                return Ok(None);
            }
            during_own_turn = true;
        } else {
            remaining.push(clause);
        }
    }
    let fields = PredicateFields {
        controller_fields: &[],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: true,
        zone_mode: Some(ZoneTiming::Leave),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in remaining {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.subject.is_none()
            && acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_zone_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return Ok(None);
    }
    if !acc.predicate.any_of.is_empty() && acc.subject.is_some() {
        return Ok(None);
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::OwnedCommander {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Sacrificed {
            subject,
            predicate: acc.predicate,
            previous_controller: previous_controller.unwrap_or(PlayerRelation::Any),
            token: acc.token,
            during_own_turn,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_graveyard_clue_sacrifice(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || !ability.modes.is_empty() || ability.target_schema.is_some()
        || ability.cost_schema.is_some() || non_null_opt(&ability.trigger_limit).is_some()
        || condition_opt(ability) != Some(&json!({"all":[
            {"field":"previous_controller","op":"eq","value":"$source.owner"},
            {"field":"subtypes","op":"contains_any","value":["clue"]}
        ]}))
        || ability.effects != [json!({"op":"self_zone_move","origin":"graveyard","destination":"hand",
            "source_form":"card","tapped":false,"triggered_graveyard_hand_version":1})]
        || !["trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "zone.return.triggered_self_graveyard_hand", "zone.self_move.activated"]
            .into_iter().all(|capability| ability.has_capability(capability))
    {
        return Ok(None);
    }
    build_subscription(SourceRoster::Graveyard, Timing::Sacrificed {
        subject: SubjectRelation::Any,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], subtypes_any: vec!["clue".into()],
            ..ObjectPredicate::default()
        },
        previous_controller: PlayerRelation::Controller,
        token: None, during_own_turn: false,
    }, false, None, None).map(Some)
}

fn lower_graveyard_permanent_enter_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "permanent.enter"
        || ability.active_zone != "graveyard"
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: Some(ZoneTiming::Enter),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in clauses {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.subject.is_none()
            && acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_zone_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return Ok(None);
    }
    if !acc.predicate.any_of.is_empty() && acc.subject.is_some() {
        return Ok(None);
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let Some(limit) = parse_zone_limit(ZoneTiming::Enter, non_null_opt(&ability.trigger_limit))
    else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Graveyard,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
        },
        ability.has_coverage(COVERAGE_BATCH),
        limit,
        None,
    )
    .map(Some)
}

fn lower_graveyard_spell_cast_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "spell.cast"
        || ability.active_zone != "graveyard"
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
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
        if !ability.has_coverage(COVERAGE_INTERVENING)
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        {
            return Ok(None);
        }
        let Some(guard) = lower_fixed_public_intervening(schema_version, clauses[idx])
            .or_else(|| lower_turn_history_public_fact_intervening(schema_version, clauses[idx]))
        else {
            return Ok(None);
        };
        Some(guard)
    } else if ability.has_coverage(COVERAGE_INTERVENING) {
        return Ok(None);
    } else {
        None
    };
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let other_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| json_exact_eq(c, &other_card).then_some(i))
        .collect();
    if other_indices.len() > 1 {
        return Ok(None);
    }
    let mut from_zone: Option<Zone> = None;
    let mut exclude_from_zone: Option<Zone> = None;
    let mut creature_target_controllers = false;
    let mut kicked = false;
    let mut seen_owner_controller = false;
    let mut remaining: Vec<&Value> = Vec::new();
    for (i, clause) in clauses.into_iter().enumerate() {
        if other_indices.contains(&i) || intervening_indices.contains(&i) {
            continue;
        }
        if let Some(value) = is_atom(clause, "from", "eq").or_else(|| is_atom(clause, "origin", "eq"))
        {
            let Some(zone) = value.as_str().and_then(|s| parse_zone(s).ok()) else {
                return Ok(None);
            };
            if from_zone.is_some() {
                return Ok(None);
            }
            from_zone = Some(zone);
            continue;
        }
        if let Some(value) = is_atom(clause, "from", "ne") {
            let Some(zone) = value.as_str().and_then(|s| parse_zone(s).ok()) else {
                return Ok(None);
            };
            if exclude_from_zone.is_some() {
                return Ok(None);
            }
            exclude_from_zone = Some(zone);
            continue;
        }
        if is_truthy_atom(clause, "kicked", true) {
            if kicked {
                return Ok(None);
            }
            kicked = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "creature_target_controllers", "count_gte") {
            if creature_target_controllers || exact_nonneg_i32_value(value) != Some(1) {
                return Ok(None);
            }
            creature_target_controllers = true;
            continue;
        }
        // In the graveyard, card.controller == card.owner is a validated runtime invariant
        // (same invariant as `entry_and_zone.rs` for `SourceRoster::Graveyard`).
        if is_atom(clause, "controller", "eq").and_then(Value::as_str) == Some("$source.owner") {
            if seen_owner_controller {
                return Ok(None);
            }
            seen_owner_controller = true;
            continue;
        }
        remaining.push(clause);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let subject = if other_indices.is_empty() {
        SubjectRelation::Any
    } else {
        SubjectRelation::Other
    };
    let Some(mut predicate) = lower_spell_cast_clauses(&remaining, schema_version) else {
        return Ok(None);
    };
    if seen_owner_controller {
        if predicate.controller != ControllerRelation::Any {
            return Ok(None);
        }
        predicate.controller = ControllerRelation::ContextController;
    }
    build_subscription(
        SourceRoster::Graveyard,
        Timing::SpellCast {
            subject,
            predicate,
            from_zone,
            exclude_from_zone,
            qualified_spell_cast_number: None,
            creature_target_controllers,
            kicked,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        },
        false,
        limit,
        intervening,
    )
    .map(Some)
}

fn lower_dies_intervening_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "creature.dies"
        || ability.active_zone != "battlefield"
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
    {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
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
    if intervening_indices.len() != 1 {
        return Ok(None);
    }
    let idx = intervening_indices[0];
    let Some(guard) = lower_fixed_public_intervening(schema_version, clauses[idx])
        .or_else(|| lower_turn_history_public_fact_intervening(schema_version, clauses[idx]))
    else {
        return Ok(None);
    };
    let fields = PredicateFields {
        controller_fields: &["controller", "previous_controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: true,
        zone_mode: Some(ZoneTiming::Dies),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for (i, clause) in clauses.into_iter().enumerate() {
        if i == idx {
            continue;
        }
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.subject.is_none()
            && acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_zone_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return Ok(None);
    }
    if !acc.predicate.any_of.is_empty() && acc.subject.is_some() {
        return Ok(None);
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let Some(limit) = parse_zone_limit(ZoneTiming::Dies, non_null_opt(&ability.trigger_limit))
    else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Dies,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
        },
        ability.has_coverage(COVERAGE_BATCH),
        limit,
        Some(guard),
    )
    .map(Some)
}

fn lower_exploit_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    super::entry_and_zone::exploit::lower_exploit_subscription(schema_version, ability)
}

pub(super) fn lower_dungeon_completion(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != "dungeon.completed"
        || !eligible_shell(ability, &["battlefield", "graveyard"], true, true, false, false, false, true)
        || !ability.modes.is_empty()
        || !["variant.dungeon.venture", "trigger.effect.fixed_event", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Ok(None);
    }
    let (source, subject) = if ability.active_zone == "graveyard" {
        if non_null_opt(&ability.target_schema).is_some() {
            return Ok(None);
        }
        (SourceRoster::Graveyard, "$source.owner")
    } else {
        (SourceRoster::Battlefield, "$source.controller")
    };
    if !condition_opt(ability).is_some_and(|condition|
        json_exact_eq(condition, &json!({"field":"player","op":"eq","value":subject})))
    {
        return Ok(None);
    }
    build_subscription(source, Timing::DungeonCompleted, false, None, None).map(Some)
}

pub fn lower_v6_event_subscription(
    schema_version: u16,
    ability: &AbilityIR,
    hooks: &super::TriggerHooks,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == "combat.player_or_planeswalker_attacked" {
        return super::combat::player_attacked::lower_defended_attack_draw(schema_version, ability)
            .map(Some);
    }
    if ability.event == "creature.exploits.self" {
        return lower_exploit_subscription(schema_version, ability);
    }
    if let Some(kind) = lower_committed_life_gain(schema_version, ability)? {
        return Ok(Some(kind));
    }
    let allow_modal = has_modal_body(ability, schema_version);
    if ability.active_zone == "graveyard" {
        if !eligible_shell(
            ability,
            &["graveyard"],
            !allow_modal,
            true,
            true,
            true,
            true,
            false,
        ) {
            return Ok(None);
        }
        return match ability.event.as_str() {
            "permanent.enter" => {
                lower_graveyard_permanent_enter_subscription(schema_version, ability)
            }
            "spell.cast" => lower_graveyard_spell_cast_subscription(schema_version, ability),
            "creature.attacks" => lower_v6_attack_subscription(schema_version, ability),
            "permanent.sacrificed" => lower_graveyard_clue_sacrifice(schema_version, ability),
            _ => Ok(None),
        };
    }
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
    if ability.event == "state.condition" {
        return super::intervening::lower_state_condition_subscription(schema_version, ability);
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        if ability.event == "permanent.turned_face_up" {
            return lower_turned_face_up_subscription(schema_version, ability, hooks.is_turned_face_up_creature_growth);
        }
        if ability.event == "spell.cast" {
            return lower_spell_cast_subscription(schema_version, ability, hooks.top_library_cast_plan);
        }
        if ability.event == "creature.dies" {
            return lower_dies_intervening_subscription(schema_version, ability);
        }
        if ability.event == "player.attacks" {
            return super::combat::player_attacked::lower_player_attacks_subscription(
                schema_version,
                ability,
            );
        }
        return lower_v6_attack_subscription(schema_version, ability);
    }
    match ability.event.as_str() {
        "spell.cast" => lower_spell_cast_subscription(schema_version, ability, hooks.top_library_cast_plan),
        "spell.cast_or_copy" => lower_spell_cast_or_copy_subscription(schema_version, ability),
        "creature.attacks" => lower_v6_attack_subscription(schema_version, ability),
        "player.attacks" => {
            super::combat::player_attacked::lower_player_attacks_subscription(
                schema_version,
                ability,
            )
        }
        "combat.player_attacked" => {
            super::combat::player_attacked::lower_player_attacked_subscription(schema_version, ability)
        }
        "creature.unblocked" | "attacks_and_isnt_blocked" =>
            super::combat::unblocked::lower_unblocked_subscription(schema_version, ability),
        "land.played" => {
            super::land_played::lower_land_played_subscription(schema_version, ability)
        }
        "card.discarded" => lower_discard_subscription(schema_version, ability),
        "life.gained" | "life.lost" | "life.change" | "life.first_gain" => {
            lower_life_subscription(ability)
        }
        "counter.placed" | "counter.added" | "counter.put" | "counter.single_put" => {
            lower_counter_placed_subscription(schema_version, ability)
        }
        "counter.committed_transition.v1" => lower_counter_threshold_subscription(schema_version, ability),
        "counter.removed" => lower_counter_removed_subscription(schema_version, ability),
        "attachment.changed"
        | "attachment.attach"
        | "attachment.unattach"
        | "attachment.unattached" => lower_attachment_subscription(schema_version, ability),
        "permanent.turned_face_up" => lower_turned_face_up_subscription(schema_version, ability, hooks.is_turned_face_up_creature_growth),
        "permanent.transforms" => lower_transform_subscription(schema_version, ability),
        "permanent.sacrificed" | "permanent.sacrificed.self" => lower_sacrificed_subscription(schema_version, ability),
        "card.leave_graveyard" => lower_leave_graveyard_subscription(schema_version, ability),
        "state.condition" => super::intervening::lower_state_condition_subscription(schema_version, ability),
        _ => Ok(None),
    }
}

fn lower_multi_event_zone_timing(
    schema_version: u16,
    event: &str,
    condition: &Value,
) -> Option<(u8, Timing)> {
    if schema_version < 6 {
        return None;
    }
    let (stage, transition) = match event {
        "permanent.enter" | "land.enter" => (0u8, ZoneTiming::Enter),
        "creature.dies" => (1u8, ZoneTiming::Dies),
        "permanent.leave" => (1u8, ZoneTiming::Leave),
        "permanent.graveyard" => (1u8, ZoneTiming::PutIntoGraveyard),
        _ => return None,
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return None;
    }
    let is_departure = matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    );
    let fields = PredicateFields {
        controller_fields: if is_departure {
            &["controller", "previous_controller"]
        } else {
            &["controller"]
        },
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: is_departure,
        zone_mode: Some(transition),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    if event == "land.enter" {
        acc.predicate.types_all.push(CardType::Land);
    }
    let mut from_zone: Option<Zone> = None;
    for clause in clauses {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if let Some(value) = is_atom(clause, "from", "eq").or_else(|| is_atom(clause, "origin", "eq"))
        {
            let zone = value.as_str().and_then(|s| parse_zone(s).ok())?;
            if from_zone.is_some() {
                return None;
            }
            let valid_origin = match transition {
                ZoneTiming::Enter => !matches!(zone, Zone::Battlefield | Zone::Outside),
                ZoneTiming::EnterGraveyard => zone != Zone::Graveyard,
                ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard => {
                    zone == Zone::Battlefield
                }
            };
            if !valid_origin {
                return None;
            }
            from_zone = Some(zone);
            continue;
        }
        return None;
    }
    acc.predicate.validate().ok()?;
    let timing = if from_zone.is_some() {
        Timing::ZoneFiltered {
            transition,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
            from_zone,
            exclude_from_zone: None,
            to_zones: Vec::new(),
            active_player_only: false,
        }
    } else {
        Timing::Zone {
            transition,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
        }
    };
    Some((stage, timing))
}

fn multi_event_timing(schema_version: u16, event: &str, condition: &Value) -> Option<(u8, Timing)> {
    let source_obj = source_object_clause();
    let owned_cmd_enter =
        json!({"field": "owned_commander_entered", "op": "truthy", "value": true});
    let owned_cmd_attack =
        json!({"field": "owned_commander_declared_attack", "op": "truthy", "value": true});
    let attached_card = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    match event {
        "permanent.enter" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    0,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else if json_exact_eq(condition, &owned_cmd_enter) {
                Some((
                    0,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::OwnedCommander,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "creature.dies" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "permanent.leave" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "permanent.graveyard" if schema_version >= 6 => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "land.enter" if schema_version >= 6 => {
            lower_multi_event_zone_timing(schema_version, event, condition)
        }
        "land.played" if schema_version >= 6 => {
            let cond = (!condition.is_null()).then_some(condition);
            super::land_played::lower_land_played_timing(schema_version, cond)
                .map(|timing| (15, timing))
        }
        "spell.cast" if schema_version >= 6 => {
            let (predicate, from_zone, exclude_from_zone, own_turn, off_turn, phases) =
                if condition.is_null() {
                    (
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..ObjectPredicate::default()
                        },
                        None,
                        None,
                        false,
                        false,
                        Vec::new(),
                    )
                } else {
                    let clauses = conjuncts(Some(condition));
                    if clauses.is_empty() {
                        return None;
                    }
                    let source_controller = Value::String("$source.controller".to_string());
                    let mut from_zone: Option<Zone> = None;
                    let mut exclude_from_zone: Option<Zone> = None;
                    let mut own_turn = false;
                    let mut off_turn = false;
                    let mut phases: Vec<EventTimePhase> = Vec::new();
                    let mut physical_card = false;
                    let mut pred_clauses = Vec::with_capacity(clauses.len());
                    for clause in clauses {
                        if is_truthy_atom(clause, "physical_card", true) {
                            physical_card = true;
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "from", "eq")
                            .or_else(|| is_atom(clause, "origin", "eq"))
                        {
                            let zone = value.as_str().and_then(|s| parse_zone(s).ok())?;
                            if from_zone.is_some() {
                                return None;
                            }
                            from_zone = Some(zone);
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "from", "ne")
                            .or_else(|| is_atom(clause, "origin", "ne"))
                        {
                            let zone = value.as_str().and_then(|s| parse_zone(s).ok())?;
                            if exclude_from_zone.is_some() {
                                return None;
                            }
                            exclude_from_zone = Some(zone);
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "active_player", "eq") {
                            if own_turn || off_turn || !json_exact_eq(value, &source_controller) {
                                return None;
                            }
                            own_turn = true;
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "active_player", "ne") {
                            if own_turn || off_turn || !json_exact_eq(value, &source_controller) {
                                return None;
                            }
                            off_turn = true;
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "phase", "eq") {
                            let phase = value
                                .as_str()
                                .and_then(super::spell_cast::parse_event_time_phase)?;
                            if !phases.is_empty() {
                                return None;
                            }
                            phases.push(phase);
                            continue;
                        }
                        if let Some(value) = is_atom(clause, "phase", "in") {
                            let arr = value.as_array()?;
                            if !phases.is_empty() || arr.is_empty() {
                                return None;
                            }
                            for item in arr {
                                let phase = item
                                    .as_str()
                                    .and_then(super::spell_cast::parse_event_time_phase)?;
                                if phases.contains(&phase) {
                                    return None;
                                }
                                phases.push(phase);
                            }
                            continue;
                        }
                        pred_clauses.push(clause);
                    }
                    let mut predicate = if pred_clauses.is_empty() {
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..ObjectPredicate::default()
                        }
                    } else {
                        lower_spell_cast_clauses(&pred_clauses, schema_version)?
                    };
                    if physical_card {
                        predicate.token = Some(false);
                    }
                    (predicate, from_zone, exclude_from_zone, own_turn, off_turn, phases)
                };
            Some((
                9,
                Timing::SpellCast {
                    subject: SubjectRelation::Any,
                    predicate,
                    from_zone,
                    exclude_from_zone,
                    qualified_spell_cast_number: None,
                    creature_target_controllers: false,
                    kicked: false,
                    matches_source_chosen_color: false,
                    creature_target_controlled_by_source: false,
                    increment_paid_mana_exceeds_source_size: false,
                    zero_mana_spent: false,
                    no_colored_mana_spent: false,
                    paid_with_treasure_mana: false,
                    own_turn,
                    off_turn,
                    phases,
                    matches_source_chosen_creature_type: false,
                    has_adventure: false,
                    min_mana_spent: None,
                    qualified_spell_cast_number_ne: None,
                    cast_mana_value_matches_source_counter: None,
                    cast_mana_value_exceeds_source_controller_experience: false,
                    opposing_noncreature_cast_below_source_power: false,
                    cast_paid_mana_exceeds_source_power: false,
                    source_attacking_at_controller_cast: false,
                    controller_cast_creature_spell_power_min: None,
                    has_x_cost: false,
                    caster_x_cost_spell_number: None,
                },
            ))
        }
        "creature.attacks" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                ))
            } else if json_exact_eq(condition, &owned_cmd_attack) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::OwnedCommander,
                    },
                ))
            } else if schema_version >= 6 && json_exact_eq(condition, &attached_card) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::AttachedCreature,
                    },
                ))
            } else if schema_version >= 6 && condition.is_null() {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::QualifiedBatch {
                            predicate: battlefield_predicate(),
                            controller_only: false,
                        },
                    },
                ))
            } else {
                None
            }
        }
        "creature.blocks" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    3,
                    Timing::Block {
                        subject: BlockSubject::Source,
                    },
                ))
            } else if schema_version >= 6 && json_exact_eq(condition, &attached_card) {
                Some((
                    3,
                    Timing::Block {
                        subject: BlockSubject::AttachedBlocker,
                    },
                ))
            } else {
                None
            }
        }
        _ => None,
    }
}

/// A source attack/block subtype guard is intervening on both event branches.
fn source_permanent_subtype_guard(ability: &AbilityIR, raw: &Value) -> Option<InterveningCondition> {
    use np_card_program::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};

    let guard = raw.as_object()?;
    if ability.template_id() != Some("fixed-typed-effect-public-multi-event-trigger-v1")
        || !ability.has_capability("trigger.subscription.fixed_multi_event")
        || !ability.has_capability("trigger.effect.fixed_event")
        || !ability.has_capability("trigger.event.normalized_public_action")
        || !has_exact_keys(guard, &["field", "op", "subtype", "value"])
        || guard["field"] != "source_controller_subtype_count"
        || guard["op"] != "gte"
        || guard["value"].as_u64() != Some(1)
    {
        return None;
    }
    let subtype = guard["subtype"].as_str()?;
    if subtype.is_empty() || !subtype.bytes().all(|byte| byte.is_ascii_lowercase()) {
        return None;
    }
    Some(InterveningCondition::BattlefieldCountAtLeast {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                subtypes_all: vec![subtype.to_owned()],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    })
}

fn lower_v5_multi_event(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(map) = condition_opt(ability).and_then(Value::as_object) else {
        return Ok(None);
    };
    if !has_exact_keys(map, &["event_subscriptions"]) {
        return Ok(None);
    }
    let Some(entries) = map.get("event_subscriptions").and_then(Value::as_array) else {
        return Ok(None);
    };
    if entries.len() < 2
        || !(ability.has_coverage(COVERAGE_MULTI_EVENT) || ability.has_coverage(COVERAGE_FRAGMENT))
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let mut subscriptions = Vec::with_capacity(entries.len());
    let mut stages = BTreeSet::new();
    let mut shared_intervening_json: Option<Option<Value>> = None;
    for entry in entries {
        let Some(entry_map) = entry.as_object() else {
            return Ok(None);
        };
        if !has_exact_keys(entry_map, &["event", "condition"]) {
            return Ok(None);
        }
        let Some(event) = entry_map["event"].as_str() else {
            return Ok(None);
        };
        let (base_condition, branch_intervening_json, branch_intervening) =
            if schema_version >= 6
                && let Some(all_obj) = entry_map["condition"].as_object()
                && has_exact_keys(all_obj, &["all"])
                && let Some(items) = all_obj["all"].as_array()
                && items.len() == 2
                && let Some(raw) = fixed_public_condition(&items[1], QUERY_CONDITION_KEYS)
                && let Ok(Some(guard)) = parse_battlefield_count_intervening(schema_version, raw)
            {
                (&items[0], Some(items[1].clone()), Some(guard))
            } else if schema_version >= 6
                && entries.len() == 2
                && matches!(event, "creature.attacks" | "creature.blocks")
                && let Some(all_obj) = entry_map["condition"].as_object()
                && has_exact_keys(all_obj, &["all"])
                && let Some(items) = all_obj["all"].as_array()
                && items.len() == 2
                && json_exact_eq(&items[0], &source_object_clause())
                && let Some(guard) = source_permanent_subtype_guard(ability, &items[1])
            {
                (&items[0], Some(items[1].clone()), Some(guard))
            } else {
                (&entry_map["condition"], None, None)
            };
        match &shared_intervening_json {
            None => shared_intervening_json = Some(branch_intervening_json),
            Some(prev) if prev == &branch_intervening_json => {}
            Some(_) => return Ok(None),
        }
        let branch = if event == "permanent.transforms" {
            super::entry_and_zone::named_source_transform(schema_version, ability, base_condition)
                .map(|timing| (16, timing))
        } else {
            multi_event_timing(schema_version, event, base_condition)
        };
        let Some((stage, timing)) = branch else {
            return Ok(None);
        };
        if !stages.insert(stage) {
            return Ok(None);
        }
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: branch_intervening,
        };
        subscription
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        subscriptions.push(subscription);
    }
    let trigger = TriggerEvent::Subscriptions(subscriptions);
    if !trigger.is_closed() {
        return Err(LoweringError::native(
            "multi-event subscription failed closed validation",
        ));
    }
    Ok(Some(AbilityKind::Triggered { event: trigger }))
}

pub(super) fn lower_v5_timing(
    schema_version: u16,
    is_equipment: bool,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield" || non_null_opt(&ability.trigger_limit).is_some() {
        return Ok(None);
    }
    if let Some(multi) = lower_v5_multi_event(schema_version, ability)? {
        return Ok(Some(multi));
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    match ability.event.as_str() {
        "permanent.enter.self" => {
            let kicked = json!({"field": "cast_option", "op": "eq", "value": "kicked"});
            if json_exact_eq(condition, &kicked) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::KickedEntry,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
            if schema_version >= 6
                && !has_targets
                && let Some(obj) = condition.as_object()
                && obj.len() == 3
                && obj.get("field").and_then(Value::as_str) == Some("paid_entry_copy_instance")
                && obj.get("op").and_then(Value::as_str) == Some("eq")
                && let Some(instance_id) = obj.get("value").and_then(Value::as_str)
                && np_lower_cast_perms::cast_permissions::is_valid_instance_id(instance_id)
            {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::PaidEntryCopyEntry {
                        instance_id: instance_id.to_string(),
                    },
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
            if has_targets {
                return Ok(None);
            }
            let expected_land_fact = json!({
                "amount": 1,
                "counter_name": null,
                "fact": "opponent_has_greater_metric",
                "fact_parameter": "land_count",
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4,
            });
            if let Some(raw) = fixed_public_condition(condition, PUBLIC_FACT_CONDITION_KEYS)
                && json_exact_eq(&Value::Object(raw.clone()), &expected_land_fact)
            {
                let timing = Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                };
                return build_subscription(
                    SourceRoster::Battlefield,
                    timing,
                    false,
                    None,
                    Some(InterveningCondition::OpponentHasMoreLands),
                )
                .map(Some);
            }
        }
        "creature.attacks" => {
            let equipped_attack = json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card",
            });
            if json_exact_eq(condition, &equipped_attack) {
                let subject = if is_equipment {
                    AttackSubject::EquippedCreature
                } else if schema_version >= 6 {
                    AttackSubject::AttachedCreature
                } else {
                    return Ok(None);
                };
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::Attack { subject },
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        "damage.dealt" => {
            if !is_equipment {
                return Ok(None);
            }
            let expected = [
                json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"}),
                json!({"field": "target_kind", "op": "eq", "value": "player"}),
                json!({"field": "combat", "op": "truthy", "value": true}),
            ];
            let observed = conjuncts(Some(condition));
            let creature = json!({"field": "source_types", "op": "contains_any", "value": ["creature"]});
            let bounded_equipment = schema_version >= 6 && !has_targets
                && !ability.has_coverage(COVERAGE_BATCH) && !ability.has_coverage(COVERAGE_INTERVENING)
                && ability.has_capability("casting.resolution.equipped_combat_damage_hand_cast")
                && ability.has_capability("attachment.reference.current_or_lki")
                && ability.has_capability("trigger.event.normalized_damage")
                && all_exact(&observed, &[expected[0].clone(), expected[1].clone(), expected[2].clone(), creature]);
            if all_exact(&observed, &expected) || bounded_equipment {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::EquippedCombatDamageToPlayer,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        _ if has_targets => return Ok(None),
        "step.begin" => {
            let echo = json!({"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_echo_control_condition", "op": "truthy"},
            ]});
            if json_exact_eq(condition, &echo) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::Echo,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        _ => {}
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lower_v6_event_subscription(
        schema_version: u16,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        super::lower_v6_event_subscription(schema_version, ability, &crate::noop_hooks())
    }
    use np_card_program::artifacts::object_predicate::PowerBound;
    use np_card_program::artifacts::quantity::PublicCondition;

    #[test]
    fn committed_life_gain_distinguishes_first_gain_own_turn_and_opponent() {
        use np_card_program::event_spec::LifeGainScope;
        let abilities = [
            ("life.first_gain", "graveyard", json!({"field":"player","op":"eq","value":"$source.owner"}),
                LifeGainScope::FirstForController),
            ("life.first_gain", "battlefield", json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"active_player","op":"eq","value":"$source.controller"}
            ]}), LifeGainScope::FirstOnControllerTurn),
            ("life.first_gain", "battlefield", json!({"field":"player","op":"eq","value":"$source.controller"}),
                LifeGainScope::FirstForController),
            ("life.gained", "graveyard", json!({"field":"player","op":"ne","value":"$source.owner"}),
                LifeGainScope::Opponent),
        ];
        for (event, zone, condition, scope) in abilities {
            let mut ability = make_event_ability(
                event, zone, Some(condition), &["trigger-event-normalized-life-gain"],
            );
            ability.capability_dependencies = [
                "trigger.event.normalized_life_gain", "trigger.effect.fixed_event", "trigger.placement.apnap",
            ].into_iter().map(String::from).collect();
            if event == "life.first_gain" {
                ability.capability_dependencies.push("trigger.event.first_life_gain".into());
            }
            assert!(matches!(lower_committed_life_gain(6, &ability).unwrap(),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::LifeGain { scope: actual }, limit: None, ..
                }) }) if actual == scope));
            assert!(lower_committed_life_gain(5, &ability).unwrap().is_none());
            let mut bad = ability.clone();
            bad.event_condition = Some(json!({"field":"player","op":"ne","value":"$source.controller"}));
            assert!(lower_committed_life_gain(6, &bad).unwrap().is_none());
        }
    }

    #[test]
    fn dungeon_completion_requires_owner_in_graveyard_and_controller_on_battlefield() {
        let check = |zone, role| {
            let mut ability = make_event_ability(
                "dungeon.completed", zone,
                Some(json!({"field":"player","op":"eq","value":role})),
                &[COVERAGE_FRAGMENT],
            );
            ability.capability_dependencies = [
                "variant.dungeon.venture", "trigger.effect.fixed_event", "trigger.placement.apnap",
            ].into_iter().map(String::from).collect();
            lower_dungeon_completion(6, &ability).unwrap()
        };
        for (zone, role, roster) in [
            ("battlefield", "$source.controller", SourceRoster::Battlefield),
            ("graveyard", "$source.owner", SourceRoster::Graveyard),
        ] {
            assert!(matches!(check(zone, role), Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source, timing: Timing::DungeonCompleted, ..
                }),
            }) if source == roster));
        }
        assert!(check("graveyard", "$source.controller").is_none());
        assert!(check("command", "$source.owner").is_none());
    }

    fn make_event_ability(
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

    #[test]
    fn named_transformation_binds_its_destination_face_and_preserves_death_branch() {
        let named = json!({"all":[source_object_clause(),
            {"field":"transformed_name","op":"eq","value":"Night Example"}]});
        let mut ability = make_event_ability("permanent.transforms", "battlefield", Some(named.clone()),
            &[COVERAGE_FRAGMENT]);
        ability.face_id = Some("Night Example".into());
        assert!(matches!(lower_transform_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::SourceTransformedInto { name }, ..
            }) }) if name == "Night Example"));
        assert!(lower_transform_subscription(5, &ability).unwrap().is_none());
        ability.face_id = Some("Day Example".into());
        assert!(lower_transform_subscription(6, &ability).unwrap().is_none());
        ability.face_id = Some("Night Example".into());
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"permanent.transforms","condition":named},
            {"event":"creature.dies","condition":source_object_clause()}
        ]}));
        assert!(matches!(lower_v5_multi_event(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(branches) })
                if branches.len() == 2));
    }

    #[test]
    fn controlled_transform_requires_the_exact_resulting_subtype() {
        let condition = json!({"all":[
            {"field":"controller", "op":"eq", "value":"$source.controller"},
            {"field":"subtypes", "op":"contains_any", "value":["phyrexian"]},
        ]});
        let mut ability = make_event_ability(
            "permanent.transforms", "battlefield", Some(condition), &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_transform_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Transformed { predicate }, ..
            }) }) if predicate.subtypes_any.as_slice() == ["phyrexian"]
        ));
        assert!(lower_transform_subscription(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][0]["op"] = json!("ne");
        assert!(lower_transform_subscription(6, &ability).unwrap().is_none());
    }

    #[test]
    fn self_face_up_can_require_its_controllers_turn() {
        let mut ability = make_event_ability(
            "permanent.turned_face_up", "battlefield",
            Some(json!({"all":[source_object_clause(), {
                "field":"fixed_public_state_condition","op":"truthy","value":true,
                "condition":{"amount":null,"counter_name":null,"kind":"controller_turn","schema_version":1}
            }]})),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING],
        );
        ability.capability_dependencies.push("trigger.condition.fixed_public_state".into());
        assert!(matches!(lower_v6_event_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::TurnedFaceUp { subject: SubjectRelation::Source, .. },
                intervening: Some(InterveningCondition::Public {
                    condition: np_card_program::artifacts::quantity::PublicCondition::ControllerTurn
                }), ..
            }) })));
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["amount"] = json!(1);
        assert!(lower_v6_event_subscription(6, &ability).unwrap().is_none());
    }

    #[test]
    fn single_counter_placement_keeps_actor_subject_amount_and_live_limit() {
        let mut ability = make_event_ability(
            "counter.single_put", "battlefield", Some(json!({"all":[
                {"field":"placing_player","op":"eq","value":"$source.controller"},
                {"field":"counter","op":"eq","value":"+1/+1"},
                {"all":[
                    {"field":"types","op":"contains_any","value":["creature"]},
                    {"field":"card","op":"ne","value":"$source.ref"}
                ]},
                {"field":"amount","op":"gte","value":1}
            ]})), &[COVERAGE_FRAGMENT],
        );
        ability.capability_dependencies = vec![
            "trigger.placement.apnap".into(),
            "trigger.event.normalized_counter_placement".into(),
            "trigger.usage.once_per_turn".into(),
        ];
        ability.trigger_limit = Some(json!({"kind":"once_per_turn","schema_version":1}));
        assert!(matches!(lower_counter_placed_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::CounterPlaced {
                    per_counter: true, actor_controller: true, subject: SubjectRelation::Other,
                    counter: Some(ref kind), threshold: None, ..
                },
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation), ..
            }) }) if kind == "+1/+1"));
        assert!(lower_counter_placed_subscription(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][3]["value"] = json!(2);
        assert!(lower_counter_placed_subscription(6, &ability).unwrap().is_none());
        ability.event_condition = Some(json!({"all":[
            {"field":"counter","op":"eq","value":"+1/+1"},
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"amount","op":"gte","value":1}
        ]}));
        ability.trigger_limit = None;
        assert!(matches!(lower_counter_placed_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::CounterPlaced { per_counter: true,
                    actor_controller: false, subject: SubjectRelation::Source, .. }, ..
            }) })));
        ability.capability_dependencies.clear();
        assert!(lower_counter_placed_subscription(6, &ability).unwrap().is_none());
    }

    #[test]
    fn ordinary_discard_never_substitutes_for_batch_or_opponent_effect() {
        let condition = json!({"field":"previous_controller","op":"eq","value":"$source.controller"});
        let mut ability = make_event_ability(
            "card.discarded", "battlefield", Some(condition.clone()), &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_discard_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Discard { player: PlayerRelation::Controller },
                    cardinality: Cardinality::EachMember,
                    ..
                })
            })
        ));
        ability.event = "card.discarded.batch".into();
        assert!(lower_discard_subscription(6, &ability).unwrap().is_none());
        ability.event_condition = Some(json!({"all":[
            condition, {"field":"discarded_land","op":"eq","value":true}
        ]}));
        assert!(lower_discard_subscription(6, &ability).unwrap().is_none());
        let caused = make_event_ability(
            "card.discarded.opponent_effect.self", "public_discard_destination",
            None, &[COVERAGE_FRAGMENT],
        );
        assert!(lower_discard_subscription(6, &caused).unwrap().is_none());
    }

    #[test]
    fn discard_action_requires_typed_cause_or_one_controller_batch() {
        let mut ability = make_event_ability(
            "card.discarded.batch",
            "battlefield",
            Some(json!({"field":"previous_controller","op":"eq","value":"$source.controller"})),
            &[COVERAGE_FRAGMENT],
        );
        ability.capability_dependencies = vec![
            "trigger.event.normalized_zone_change".into(), "trigger.placement.apnap".into(),
            "trigger.event.normalized_discard_batch".into(),
        ];
        assert!(matches!(
            lower_discard_action(6, &ability).unwrap(),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Discard { player: PlayerRelation::Controller },
                cardinality: Cardinality::OneOrMore, ..
            }) }
        ));
        assert!(lower_discard_action(5, &ability).is_err());
        ability.event_condition.as_mut().unwrap()["extra"] = json!(true);
        assert!(lower_discard_action(6, &ability).is_err());
        ability.event = "card.discarded.opponent_effect.self".into();
        ability.active_zone = "public_discard_destination".into();
        ability.event_condition = None;
        ability.capability_dependencies.pop();
        ability.capability_dependencies.push("trigger.source.opponent_effect_discard".into());
        assert!(lower_discard_action(6, &ability).is_err());
        ability.capability_dependencies.push("zone.discard.typed_cause".into());
        assert!(matches!(lower_discard_action(6, &ability).unwrap(),
            AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect }));
        ability.active_zone = "hand".into();
        assert!(lower_discard_action(6, &ability).is_err());
    }

    #[test]
    fn graveyard_permanent_enter_lowers_fear_of_infinity_and_dragon_fangs() {
        let fear_of_infinity = make_event_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = lower_v6_event_subscription(6, &fear_of_infinity)
            .unwrap()
            .expect("Fear of Infinity graveyard permanent.enter lowers on v6");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Enchantment],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let dragon_fangs = make_event_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "power", "op": "gte", "value": 6},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = lower_v6_event_subscription(6, &dragon_fangs)
            .unwrap()
            .expect("Dragon Fangs graveyard permanent.enter lowers on v6");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            power: Some(PowerBound::AtLeast(6)),
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
    }

    #[test]
    fn graveyard_permanent_enter_fails_closed_for_source_owner_and_v5() {
        let source_owner = make_event_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(6, &source_owner).unwrap(), None);

        let v5 = make_event_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({"field": "types", "op": "contains_any", "value": ["creature"]})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(5, &v5).unwrap(), None);
    }

    #[test]
    fn graveyard_spell_cast_lowers_source_owner_and_rejects_duplicates() {
        let enigma_eidolon = make_event_ability(
            "spell.cast",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = lower_v6_event_subscription(6, &enigma_eidolon)
            .unwrap()
            .expect("Enigma Eidolon graveyard spell.cast lowers on v6");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let source_owner = make_event_ability(
            "spell.cast",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_event_subscription(6, &source_owner).unwrap(),
            Some(lowered)
        );
        assert_eq!(lower_v6_event_subscription(5, &source_owner).unwrap(), None);

        let duplicate_controller = make_event_ability(
            "spell.cast",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_v6_event_subscription(6, &duplicate_controller).unwrap(),
            None
        );

        let duplicate_owner = make_event_ability(
            "spell.cast",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(6, &duplicate_owner).unwrap(), None);

        let not_owner = make_event_ability(
            "spell.cast",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.owner"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(6, &not_owner).unwrap(), None);
    }

    #[test]
    fn creature_dies_with_fixed_public_state_condition_lowers_mausoleum_harpy() {
        let mausoleum_harpy = make_event_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": null,
                            "counter_name": null,
                            "kind": "controller_has_citys_blessing",
                            "schema_version": 1,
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
        let lowered = lower_v6_event_subscription(6, &mausoleum_harpy)
            .unwrap()
            .expect("Mausoleum Harpy creature.dies with public intervening condition lowers on v6");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::ControllerHasCitysBlessing,
                    }),
                }),
            }
        );

        let missing_tag = make_event_ability(
            "creature.dies",
            "battlefield",
            mausoleum_harpy.event_condition.clone(),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert_eq!(lower_v6_event_subscription(6, &missing_tag).unwrap(), None);
    }

    #[test]
    fn state_condition_triggers_fail_closed_without_runtime_ast() {
        // Seasinger: state.condition with fixed_public_state_trigger (no Timing::StateCondition in runtime AST).
        let seasinger = make_event_ability(
            "state.condition",
            "battlefield",
            Some(json!({
                "field": "fixed_public_state_trigger",
                "op": "truthy",
                "value": true,
                "state_trigger": {
                    "schema_version": 1,
                    "condition": {
                        "amount": 0,
                        "counter_name": null,
                        "kind": "query_count_at_most",
                        "predicate": null,
                        "quantity": {
                            "counter_name": null,
                            "exclude_attached_object": false,
                            "exclude_source": false,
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
                                "subtypes_all": ["island"],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": ["land"],
                                "types_any": [],
                                "zones": ["battlefield"],
                            },
                            "schema_version": 1,
                            "scope": "controller_zone",
                        },
                        "schema_version": 2,
                    },
                },
            })),
            &[COVERAGE_FRAGMENT, "fixed-public-state-trigger"],
        );
        // Seasinger: state.condition with fixed_public_state_trigger now lowers to Timing::StateCondition.
        assert!(matches!(
            lower_v6_event_subscription(6, &seasinger).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::StateCondition { .. },
                    ..
                }),
            })
        ));

        // Opal Avenger: state.condition + intervening fixed_public_state_condition.
        let opal_avenger = make_event_ability(
            "state.condition",
            "battlefield",
            Some(json!({
                "all": [
                    {
                        "field": "fixed_public_state_trigger",
                        "op": "truthy",
                        "value": true,
                        "state_trigger": {
                            "schema_version": 11,
                            "condition": {
                                "amount": 10,
                                "counter_name": null,
                                "kind": "controller_life_at_most",
                                "schema_version": 1,
                            },
                        },
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": null,
                            "counter_name": null,
                            "kind": "source_matches_query",
                            "predicate": {
                                "types_all": ["enchantment"],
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
                "fixed-public-state-trigger",
            ],
        );
        assert!(matches!(
            lower_v6_event_subscription(6, &opal_avenger).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::StateCondition { .. },
                    intervening: Some(_),
                    ..
                }),
            })
        ));
    }

    #[test]
    fn creature_dies_dealt_damage_this_turn_fails_closed_without_runtime_ast() {
        // Blood Cultist: lower_v6_event_subscription does not lower plain creature.dies;
        // K2 source_dealt_damage_this_turn lowering is handled in w9_dies_trigger.rs.
        let blood_cultist = make_event_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "field": "source_dealt_damage_to_dead_incarnation_this_turn",
                "op": "eq",
                "value": true,
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(5, &blood_cultist).unwrap(), None);
        assert_eq!(lower_v6_event_subscription(6, &blood_cultist).unwrap(), None);

        // Trophy Hunter: same predicate combined with keyword filter.
        let trophy_hunter = make_event_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {
                        "field": "source_dealt_damage_to_dead_incarnation_this_turn",
                        "op": "eq",
                        "value": true,
                    },
                    {
                        "field": "keywords",
                        "op": "contains_any",
                        "value": ["flying"],
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_v6_event_subscription(5, &trophy_hunter).unwrap(), None);
        assert_eq!(lower_v6_event_subscription(6, &trophy_hunter).unwrap(), None);
    }

    #[test]
    fn creature_exploits_self_lowers_to_dedicated_self_exploited_timing() {
        let rakshasa_gravecaller = make_event_ability(
            "creature.exploits.self",
            "battlefield",
            None,
            &[COVERAGE_FRAGMENT],
        );
        let lowered = lower_v6_event_subscription(6, &rakshasa_gravecaller)
            .unwrap()
            .expect("creature.exploits.self lowers to Timing::SelfExploited");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfExploited,
                    cardinality: Cardinality::EachMember,
                    intervening: None,
                    limit: None,
                }),
            }
        ));

        let mut fell_stinger = make_event_ability(
            "creature.exploits.self",
            "battlefield",
            None,
            &[COVERAGE_FRAGMENT],
        );
        fell_stinger.target_schema = Some(json!({"count": 1, "kind": "player"}));
        let lowered = lower_v6_event_subscription(6, &fell_stinger)
            .unwrap()
            .expect("targeted exploit result lowers to Timing::SelfExploited");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::SelfExploited,
                    ..
                }),
            }
        ));

        let mut modal_exploit = make_event_ability(
            "creature.exploits.self",
            "battlefield",
            None,
            &[COVERAGE_FRAGMENT],
        );
        modal_exploit.effects.clear();
        modal_exploit.target_schema = Some(json!({"modes": []}));
        let lowered = lower_v6_event_subscription(6, &modal_exploit)
            .unwrap()
            .expect("modal exploit result lowers to Timing::SelfExploited");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::SelfExploited,
                    ..
                }),
            }
        ));

        // Contrast: ordinary permanent.sacrificed still lowers to Timing::Sacrificed.
        let ordinary_sacrifice = make_event_ability(
            "permanent.sacrificed",
            "battlefield",
            Some(json!({"field": "types", "op": "contains_any", "value": ["creature"]})),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = lower_v6_event_subscription(6, &ordinary_sacrifice)
            .unwrap()
            .expect("permanent.sacrificed lowers to Timing::Sacrificed");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Sacrificed { .. },
                    ..
                }),
            }
        ));
    }

    #[test]
    fn creature_exploits_self_rejects_malformed_envelopes_and_v5() {
        let valid = make_event_ability(
            "creature.exploits.self",
            "battlefield",
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_v6_event_subscription(5, &valid)
                .unwrap_err()
                .message
                .contains("schema version 6")
        );

        for zone in ["graveyard", "hand"] {
            let mut wrong_zone = valid.clone();
            wrong_zone.active_zone = zone.to_string();
            assert!(
                lower_v6_event_subscription(6, &wrong_zone)
                    .unwrap_err()
                    .message
                    .contains("battlefield active_zone")
            );
        }

        let mut with_condition = valid.clone();
        with_condition.event_condition = Some(json!({"field": "card", "op": "eq", "value": "$source.ref"}));
        assert!(
            lower_v6_event_subscription(6, &with_condition)
                .unwrap_err()
                .message
                .contains("event_condition")
        );

        let mut with_limit = valid.clone();
        with_limit.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert!(
            lower_v6_event_subscription(6, &with_limit)
                .unwrap_err()
                .message
                .contains("trigger_limit")
        );

        let mut with_batch = valid.clone();
        with_batch.coverage.push(COVERAGE_BATCH.to_string());
        assert!(
            lower_v6_event_subscription(6, &with_batch)
                .unwrap_err()
                .message
                .contains("batch coverage")
        );

        let mut with_intervening = valid.clone();
        with_intervening.coverage.push(COVERAGE_INTERVENING.to_string());
        assert!(
            lower_v6_event_subscription(6, &with_intervening)
                .unwrap_err()
                .message
                .contains("intervening condition coverage")
        );

        let mut empty_effects = valid.clone();
        empty_effects.effects.clear();
        assert!(
            lower_v6_event_subscription(6, &empty_effects)
                .unwrap_err()
                .message
                .contains("effects")
        );

        let mut with_cost = valid.clone();
        with_cost.cost_schema = Some(json!({"mana": "{1}"}));
        assert!(
            lower_v6_event_subscription(6, &with_cost)
                .unwrap_err()
                .message
                .contains("cost_schema")
        );

        let mut with_handlers = valid.clone();
        with_handlers.handlers.push(json!({"id": "h1"}));
        assert!(
            lower_v6_event_subscription(6, &with_handlers)
                .unwrap_err()
                .message
                .contains("handlers")
        );

        let mut with_destination = valid;
        with_destination.destination = Some("graveyard".to_string());
        assert!(
            lower_v6_event_subscription(6, &with_destination)
                .unwrap_err()
                .message
                .contains("destination")
        );
    }

    #[test]
    fn source_attacks_and_blocks_share_the_same_controlled_permanent_subtype_guard() {
        let clause = json!({"field":"source_controller_subtype_count","op":"gte","subtype":"dinosaur","value":1});
        let branch = |event| json!({"event":event,"condition":{"all":[source_object_clause(),clause.clone()]}});
        let mut ability = make_event_ability("creature.attacks", "battlefield",
            Some(json!({"event_subscriptions":[branch("creature.attacks"),branch("creature.blocks")]})),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT]);
        ability.provenance = json!({"template_id":"fixed-typed-effect-public-multi-event-trigger-v1"});
        ability.capability_dependencies = ["trigger.subscription.fixed_multi_event",
            "trigger.effect.fixed_event", "trigger.event.normalized_public_action"].map(str::to_owned).to_vec();
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subs) }) =
            lower_v5_multi_event(6, &ability).unwrap() else { panic!("missing source attack and block"); };
        assert_eq!(subs[0].intervening, subs[1].intervening);
        assert!(matches!(&subs[0].intervening, Some(InterveningCondition::BattlefieldCountAtLeast { quantity, minimum: 1 })
            if quantity.predicate.types_all.is_empty()
                && quantity.predicate.subtypes_all == ["dinosaur"]));
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["all"][1]["subtype"] = json!("elf");
        assert!(lower_v5_multi_event(6, &ability).unwrap().is_none());
    }

    #[test]
    fn multi_event_attack_or_block_preserves_identical_battlefield_count_intervening() {
        let vraska_guard = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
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
                        "subtypes_all": ["vraska"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["planeswalker"],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "schema_version": 1,
                    "scope": "controller_zone",
                },
                "schema_version": 2,
            },
        });
        let vraska = make_event_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "creature.attacks",
                        "condition": {"all": [source_object_clause(), vraska_guard.clone()]},
                    },
                    {
                        "event": "creature.blocks",
                        "condition": {"all": [source_object_clause(), vraska_guard]},
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_MULTI_EVENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        let lowered = lower_v5_multi_event(6, &vraska)
            .unwrap()
            .expect("vraska multi-event should lower");
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subs),
            } => {
                assert_eq!(subs.len(), 2);
                assert!(matches!(subs[0].timing, Timing::Attack { subject: AttackSubject::Source }));
                assert!(matches!(subs[1].timing, Timing::Block { subject: BlockSubject::Source }));
                assert!(matches!(subs[0].intervening, Some(InterveningCondition::BattlefieldCountAtLeast { minimum: 1, .. })));
                assert_eq!(subs[0].intervening, subs[1].intervening);
            }
            other => panic!("unexpected lowered kind: {other:?}"),
        }
        assert_eq!(lower_v5_multi_event(5, &vraska).unwrap(), None);

        // Mismatched intervening (one branch missing guard) must fail closed.
        let mismatched = make_event_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "creature.attacks",
                        "condition": {"all": [source_object_clause(), vraska.event_condition.as_ref().unwrap()["event_subscriptions"][0]["condition"]["all"][1].clone()]},
                    },
                    {
                        "event": "creature.blocks",
                        "condition": source_object_clause(),
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(lower_v5_multi_event(6, &mismatched).unwrap(), None);
    }
}
