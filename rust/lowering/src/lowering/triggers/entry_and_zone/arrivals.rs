//! `object.enter_graveyard` and `permanent.enter` (single-event and
//! `event_subscriptions` multi-event) lowering.
//!
//! - `object.enter_graveyard` (11 findings / 11 distinct cards, e.g. *Kozilek,
//!   Butcher of Truth*, *Ulamog, the Infinite Gyre*): parses typed
//!   [`EnterGraveyardSpec`] and fails closed pointing to missing
//!   `ZoneTiming::EnterGraveyard` / `Timing::EnterGraveyard`.
//! - `permanent.enter` (118 unsupported-envelope findings): reuses existing
//!   `Subscription` / `Timing` / `ObjectPredicate` read-only wherever lossless
//!   and emits targeted fail-closed diagnostics when a runtime variant/qualifier
//!   is missing.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{parse_card_type, parse_color};
use crate::lowering::triggers::targeting::{
    AbilityKindPlaceholder, BecameTargetSpec, parse_became_target_spec,
};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate, SeatRelation,
};
use _np_rules_native::game::artifacts::{CardType, ManaColor};
use _np_rules_native::game::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, DamageRecipientKind, InterveningCondition,
    SelfCombatDamageRecipient, SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing,
    UsageLimit, ZoneTiming,
};
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::Zone;

pub(crate) const COVERAGE_BATCH: &str = "one_or_more_event_batch";
pub(crate) const COVERAGE_INTERVENING: &str = "intervening_condition";

// ---------------------------------------------------------------------------
// Public hook entrypoints (called by `lowering/triggers/mod.rs`)
// ---------------------------------------------------------------------------

/// Hook for `object.enter_graveyard` inside `lowering/triggers.rs`.
///
/// Parses the full typed [`EnterGraveyardSpec`] and fails closed with an explicit
/// diagnostic pointing to the missing `ZoneTiming::EnterGraveyard` /
/// `Timing::EnterGraveyard` arrival variant (as opposed to `PutIntoGraveyard`
/// which observes battlefield departures `BeforeDeparture`).
pub(crate) fn lower_enter_graveyard_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKindPlaceholder>> {
    if ability.event != "object.enter_graveyard" {
        return Ok(None);
    }
    let spec = parse_enter_graveyard_spec(schema_version, ability)?;
    let sub = spec.to_runtime_subscription()?;
    let event = TriggerEvent::Subscription(sub);
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(
        _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
    ))
}

/// Hook for `card.enter_graveyard`, library/owned graveyard arrivals,
/// `card.leave_graveyard.lookback.v1`, and `card_put_into_exile_from_graveyard`.
pub(crate) fn lower_graveyard_transition_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    if schema_version < 6 {
        return Ok(None);
    }
    if ability.event == "card_put_into_exile_from_graveyard" {
        if ability.active_zone != "battlefield" || condition_opt(ability).is_some()
            || non_null_opt(&ability.trigger_limit).is_some()
            || !ability.modes.is_empty() || non_null_opt(&ability.target_schema).is_some()
            || !ability.has_capability("trigger.graveyard_to_exile_batch_plus_one_counters")
        {
            return Ok(None);
        }
        return Ok(Some(_np_rules_native::game::artifacts::AbilityKind::Triggered {
            event: TriggerEvent::Subscription(build_sub(
                SourceRoster::Battlefield,
                Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller, predicate: graveyard_predicate(),
                    active_player_only: false, destination: Some(Zone::Exile),
                },
                true,
                None,
            )?),
        }));
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return Ok(None);
    };
    let limit = parse_usage_limit(non_null_opt(&ability.trigger_limit))?;
    let batch = ability.has_coverage(COVERAGE_BATCH);
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if let Some(subs) = extract_event_subscriptions(condition) {
        if ability.event == "creature.dies"
            && !subs.iter().any(|entry| entry.get("event").and_then(Value::as_str) == Some("creature.dies"))
        {
            return Ok(None);
        }
        let mut ready = Vec::with_capacity(subs.len());
        for entry in subs {
            let Some(map) = entry.as_object() else {
                return Ok(None);
            };
            if ability.event == "creature.dies"
                && map.keys().any(|key| !matches!(key.as_str(), "event" | "condition"))
            {
                return Ok(None);
            }
            let Some(event_name) = map.get("event").and_then(Value::as_str) else {
                return Ok(None);
            };
            let branch_cond = map.get("condition").filter(|v| !v.is_null());
            let sub = match event_name {
                "card.enter_graveyard" => {
                    let Some(cond) = branch_cond else {
                        return Ok(None);
                    };
                    lower_card_enter_graveyard_subscription(source, cond, false, limit)?
                }
                "card.leave_graveyard.lookback.v1" => {
                    let Some(cond) = branch_cond else {
                        return Ok(None);
                    };
                    lower_leave_graveyard_lookback_subscription(source, cond, false, limit)?
                }
                "creature.dies" => match lower_departure_branch(
                    source,
                    "creature.dies",
                    branch_cond,
                    false,
                    limit,
                )? {
                    Some(PermanentEnterBranch::Ready(sub)) => Some(sub),
                    _ => None,
                },
                _ => None,
            };
            let Some(sub) = sub else {
                return Ok(None);
            };
            ready.push(sub);
        }
        let event = if ready.len() == 1 {
            TriggerEvent::Subscription(ready.pop().expect("len checked"))
        } else {
            TriggerEvent::Subscriptions(ready)
        };
        if !event.is_closed() {
            return Ok(None);
        }
        return Ok(Some(
            _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
        ));
    }

    let sub = match ability.event.as_str() {
        "card.enter_graveyard" => {
            lower_card_enter_graveyard_subscription(source, condition, batch, limit)?
        }
        "card.library_creature_graveyard_arrival.v1" => lower_owned_gy_arrival_shortcut(
            source,
            condition,
            CardType::Creature,
            Some(Zone::Library),
            true,
            limit,
        )?,
        "card.owned_land_graveyard_arrival.v1" => {
            lower_owned_gy_arrival_shortcut(source, condition, CardType::Land, None, true, limit)?
        }
        "card.library_land_graveyard_arrival.v1" => lower_owned_gy_arrival_shortcut(
            source,
            condition,
            CardType::Land,
            Some(Zone::Library),
            true,
            limit,
        )?,
        "card.leave_graveyard.lookback.v1" => {
            lower_leave_graveyard_lookback_subscription(source, condition, batch, limit)?
        }
        _ => None,
    };
    let Some(sub) = sub else {
        return Ok(None);
    };
    let event = TriggerEvent::Subscription(sub);
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(
        _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
    ))
}

fn graveyard_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Graveyard],
        ..ObjectPredicate::default()
    }
}

fn lower_owned_gy_arrival_shortcut(
    source: SourceRoster,
    condition: &Value,
    required_type: CardType,
    from_zone: Option<Zone>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<Subscription>> {
    if source != SourceRoster::Battlefield {
        return Ok(None);
    }
    let Some(clauses) = flatten_all(condition) else {
        return Ok(None);
    };
    if clauses.len() != 1 {
        return Ok(None);
    }
    if crate::lowering::triggers::predicates::parse_owner_relation(clauses[0])
        != Some(SeatRelation::ContextController)
    {
        return Ok(None);
    }
    let mut predicate = graveyard_predicate();
    predicate.owner = Some(SeatRelation::ContextController);
    predicate.types_all.push(required_type);
    let timing = if from_zone.is_some() {
        Timing::ZoneFiltered {
            transition: ZoneTiming::EnterGraveyard,
            subject: SubjectRelation::Any,
            predicate,
            token: Some(false),
            mana_value_at_most: None,
            equipped: None,
            from_zone,
            exclude_from_zone: None,
            to_zones: Vec::new(),
            active_player_only: false,
        }
    } else {
        Timing::Zone {
            transition: ZoneTiming::EnterGraveyard,
            subject: SubjectRelation::Any,
            predicate,
            token: Some(false),
            mana_value_at_most: None,
            equipped: None,
        }
    };
    Ok(Some(build_sub(source, timing, aggregate, limit)?))
}

fn lower_card_enter_graveyard_subscription(
    source: SourceRoster,
    condition: &Value,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<Subscription>> {
    let Some(clauses) = flatten_all(condition) else {
        return Ok(None);
    };
    let mut predicate = graveyard_predicate();
    let mut subject = SubjectRelation::Any;
    let mut token: Option<bool> = None;
    let mut from_zone: Option<Zone> = None;
    let mut exclude_from_zone: Option<Zone> = None;
    let mut active_player_only = false;
    let mut intervening: Option<InterveningCondition> = None;

    for clause in clauses {
        if let Some(rel) = crate::lowering::triggers::predicates::parse_owner_relation(clause) {
            if predicate.owner.is_some() {
                return Ok(None);
            }
            predicate.owner = Some(rel);
        } else if let Some(val) = is_atom(clause, "token", "eq") {
            let Some(flag) = val.as_bool() else {
                return Ok(None);
            };
            if token.is_some() {
                return Ok(None);
            }
            token = Some(flag);
        } else if let Some(val) = is_atom(clause, "card", "ne") {
            if val.as_str() != Some("$source.ref") || subject != SubjectRelation::Any {
                return Ok(None);
            }
            subject = SubjectRelation::Other;
        } else if let Some(val) = is_atom(clause, "card", "eq") {
            if val.as_str() != Some("$source.ref") || subject != SubjectRelation::Any {
                return Ok(None);
            }
            subject = SubjectRelation::Source;
        } else if let Some(val) = is_atom(clause, "types", "contains_any") {
            if !predicate.types_any.is_empty() {
                return Ok(None);
            }
            predicate.types_any = parse_card_type_list(val)?;
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any") {
            if !predicate.subtypes_any.is_empty() {
                return Ok(None);
            }
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
        } else if let Some(val) = is_atom(clause, "colors", "contains_any") {
            if !predicate.colors_any.is_empty() {
                return Ok(None);
            }
            predicate.colors_any = parse_color_list_json(val)?;
        } else if let Some(val) = is_atom(clause, "from", "eq") {
            let Some(zone) = val.as_str().and_then(parse_zone_name) else {
                return Ok(None);
            };
            if from_zone.is_some() || zone == Zone::Graveyard {
                return Ok(None);
            }
            from_zone = Some(zone);
        } else if let Some(val) = is_atom(clause, "from", "ne") {
            let Some(zone) = val.as_str().and_then(parse_zone_name) else {
                return Ok(None);
            };
            if exclude_from_zone.is_some() || zone == Zone::Graveyard {
                return Ok(None);
            }
            exclude_from_zone = Some(zone);
        } else if let Some(val) = is_atom(clause, "source_controller_is_active_player", "eq") {
            if val.as_bool() != Some(true) || active_player_only {
                return Ok(None);
            }
            active_player_only = true;
        } else if let Some(map) = clause.as_object()
            && map.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition")
            && map.get("op").and_then(Value::as_str) == Some("truthy")
            && map.get("value").and_then(Value::as_bool) == Some(true)
            && let Some(cond_map) = map.get("condition").and_then(Value::as_object)
            && cond_map.get("kind").and_then(Value::as_str) == Some("source_counter_at_least")
            && cond_map.get("schema_version").and_then(Value::as_u64) == Some(1)
            && let Some(counter) = cond_map.get("counter_name").and_then(Value::as_str)
            && let Some(minimum) = cond_map
                .get("amount")
                .and_then(Value::as_u64)
                .and_then(|v| u32::try_from(v).ok())
        {
            if intervening.is_some() {
                return Ok(None);
            }
            intervening = Some(InterveningCondition::SourceCounterAtLeast {
                counter: counter.to_string(),
                minimum,
            });
        } else {
            return Ok(None);
        }
    }

    let timing = if from_zone.is_some() || exclude_from_zone.is_some() || active_player_only {
        Timing::ZoneFiltered {
            transition: ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
            from_zone,
            exclude_from_zone,
            to_zones: Vec::new(),
            active_player_only,
        }
    } else {
        Timing::Zone {
            transition: ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
        }
    };
    let sub = Subscription {
        source,
        timing,
        cardinality: if aggregate {
            Cardinality::OneOrMore
        } else {
            Cardinality::EachMember
        },
        limit,
        intervening,
    };
    sub.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(sub))
}

pub(crate) fn lower_graveyard_self_return(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    use super::super::common::{all_exact, build_subscription, condition_opt, conjuncts, eligible_shell};
    use serde_json::json;

    let clauses = conjuncts(condition_opt(ability));
    let expected = [
        json!({"field":"card", "op":"eq", "value":"$source.ref"}),
        json!({"field":"owner", "op":"eq", "value":"$source.owner"}),
        json!({"field":"from", "op":"eq", "value":"graveyard"}),
        json!({"field":"to", "op":"eq", "value":"hand"}),
    ];
    if schema_version < 6
        || ability.event != "card.leave_graveyard"
        || !eligible_shell(ability, &["graveyard"], true, false, false, false, false, true)
        || !ability.modes.is_empty()
        || !["life.change.effect", "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
        || !all_exact(&clauses, &expected)
        || !matches!(ability.effects.as_slice(), [effect] if effect["op"] == "life"
            && effect["player"] == "$controller"
            && effect.as_object().is_some_and(|map| map.len() == 3)
            && effect["delta"].as_i64().is_some_and(|delta| (1..=i64::from(i32::MAX)).contains(&delta)))
    {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Graveyard,
        Timing::LeaveGraveyard {
            owner: PlayerRelation::Controller,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                is_source: true,
                ..ObjectPredicate::default()
            },
            active_player_only: false,
            destination: Some(Zone::Hand),
        },
        false,
        None,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod graveyard_self_return_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn exact_self_return_requires_owner_hand_and_controller_gain() {
        let mut ability = AbilityIR {
            event: "card.leave_graveyard".into(),
            active_zone: "graveyard".into(),
            event_condition: Some(json!({"all":[
                {"field":"card", "op":"eq", "value":"$source.ref"},
                {"field":"owner", "op":"eq", "value":"$source.owner"},
                {"field":"from", "op":"eq", "value":"graveyard"},
                {"field":"to", "op":"eq", "value":"hand"}
            ]})),
            effects: vec![json!({"delta":2, "op":"life", "player":"$controller"})],
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: ["life.change.effect", "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
                .map(str::to_owned).to_vec(),
            ..AbilityIR::default()
        };
        assert!(matches!(
            lower_graveyard_self_return(6, &ability).unwrap(),
            Some(_np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            }) if sub.is_graveyard_self_return()
        ));
        assert!(lower_graveyard_self_return(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][3]["value"] = json!("exile");
        assert!(lower_graveyard_self_return(6, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][3]["value"] = json!("hand");
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("$source.controller");
        assert!(lower_graveyard_self_return(6, &ability).unwrap().is_none());
    }
}

fn lower_leave_graveyard_lookback_subscription(
    source: SourceRoster,
    condition: &Value,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<Subscription>> {
    if source != SourceRoster::Battlefield {
        return Ok(None);
    }
    let Some(clauses) = flatten_all(condition) else {
        return Ok(None);
    };
    let mut owner: Option<PlayerRelation> = None;
    let mut predicate = graveyard_predicate();
    let mut active_player_only = false;
    for clause in clauses {
        if let Some(rel) = crate::lowering::triggers::predicates::parse_owner_relation(clause) {
            if owner.is_some() {
                return Ok(None);
            }
            owner = match rel {
                SeatRelation::ContextController => Some(PlayerRelation::Controller),
                SeatRelation::Opponent => Some(PlayerRelation::Opponent),
                SeatRelation::Any => Some(PlayerRelation::Any),
                _ => return Ok(None),
            };
        } else if let Some(val) = is_atom(clause, "types", "contains_any") {
            if !predicate.types_any.is_empty() {
                return Ok(None);
            }
            predicate.types_any = parse_card_type_list(val)?;
        } else if let Some(val) = is_atom(clause, "source_controller_is_active_player", "eq") {
            if val.as_bool() != Some(true) || active_player_only {
                return Ok(None);
            }
            active_player_only = true;
        } else {
            return Ok(None);
        }
    }
    let sub = build_sub(
        source,
        Timing::LeaveGraveyard {
            owner: owner.unwrap_or(PlayerRelation::Any),
            predicate,
            active_player_only,
            destination: None,
        },
        aggregate,
        limit,
    )?;
    Ok(Some(sub))
}

/// Hook for `permanent.enter` (single-event and `event_subscriptions` multi-event)
/// inside `lowering/triggers.rs`.
///
/// - Returns `Ok(Some(AbilityKind::Triggered { .. }))` when every branch maps
///   losslessly onto existing `Subscription` / `Timing` variants.
/// - Returns `Err(_)` with a targeted fail-closed diagnostic when a known shape
///   requires a missing runtime variant/qualifier (e.g. `Timing::RoomFullyUnlocked`,
///   `Timing::BecameTarget`, `entering_face_down`, `source_annotation.chosen_creature_type`).
/// - Returns `Ok(None)` when the envelope is unrecognized by this module.
pub(crate) fn lower_permanent_enter_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    match lower_permanent_enter(schema_version, ability)? {
        Some(PermanentEnterOutcome::Ready(event)) => Ok(Some(
            _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
        )),
        Some(PermanentEnterOutcome::NeedsRuntimeVariant { diagnostic, .. }) => {
            Err(LoweringError::native(diagnostic))
        }
        None => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// 2. `object.enter_graveyard` typed spec (11 findings / 11 distinct cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EnterGraveyardFrom {
    Anywhere,
    Library,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct EnterGraveyardSpec {
    pub(crate) source_zone: SourceRoster,
    pub(crate) subject: SubjectRelation,
    pub(crate) owner_matches_source: bool,
    pub(crate) identity_pinned: bool,
    pub(crate) from: EnterGraveyardFrom,
}

impl EnterGraveyardSpec {
    pub(crate) fn to_runtime_subscription(&self) -> LoweringResult<Subscription> {
        let mut predicate = graveyard_predicate();
        if self.owner_matches_source {
            predicate.owner = Some(SeatRelation::SourceOwner);
        }
        let from_zone = match self.from {
            EnterGraveyardFrom::Anywhere => None,
            EnterGraveyardFrom::Library => Some(Zone::Library),
        };
        let timing = if from_zone.is_some() {
            Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard,
                subject: self.subject,
                predicate,
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone,
                exclude_from_zone: None,
                to_zones: Vec::new(),
                active_player_only: false,
            }
        } else {
            Timing::Zone {
                transition: ZoneTiming::EnterGraveyard,
                subject: self.subject,
                predicate,
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
            }
        };
        build_sub(self.source_zone, timing, false, None)
    }
}

pub(crate) fn arrival_is_library_self(schema_version: u16, ability: &AbilityIR) -> bool {
    parse_enter_graveyard_spec(schema_version, ability)
        .is_ok_and(|spec| spec.from == EnterGraveyardFrom::Library)
}

/// Parse an `object.enter_graveyard` self-arrival trigger (e.g. *Kozilek, Butcher of Truth*,
/// *Ulamog, the Infinite Gyre*, and *from: library* variants) into [`EnterGraveyardSpec`].
pub(crate) fn parse_enter_graveyard_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<EnterGraveyardSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "object.enter_graveyard lowering requires schema-v6",
        ));
    }
    if ability.event != "object.enter_graveyard" {
        return Err(LoweringError::native(format!(
            "expected event `object.enter_graveyard`, got `{}`",
            ability.event
        )));
    }
    if ability.active_zone != "graveyard" {
        return Err(LoweringError::native(format!(
            "object.enter_graveyard requires active_zone `graveyard`, got `{}`",
            ability.active_zone
        )));
    }
    if non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Err(LoweringError::native(
            "object.enter_graveyard does not accept trigger_limit, batch, or intervening flags",
        ));
    }

    let condition = condition_opt(ability).ok_or_else(|| {
        LoweringError::native("object.enter_graveyard requires a non-null event_condition")
    })?;
    let clauses = flatten_all(condition).ok_or_else(|| {
        LoweringError::native("object.enter_graveyard event_condition must be a flat conjunction")
    })?;

    let mut saw_card = false;
    let mut saw_identity = false;
    let mut saw_owner = false;
    let mut from = EnterGraveyardFrom::Anywhere;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "eq")
            && val.as_str() == Some("$source.ref")
            && !saw_card
        {
            saw_card = true;
        } else if let Some(val) = is_atom(clause, "card_object_identity", "eq")
            && val.as_str() == Some("$source.logical_object_id")
            && !saw_identity
        {
            saw_identity = true;
        } else if let Some(val) = is_atom(clause, "owner", "eq")
            && val.as_str() == Some("$source.owner")
            && !saw_owner
        {
            saw_owner = true;
        } else if let Some(val) = is_atom(clause, "from", "eq")
            && val.as_str() == Some("library")
            && from == EnterGraveyardFrom::Anywhere
        {
            from = EnterGraveyardFrom::Library;
        } else {
            return Err(LoweringError::native(format!(
                "unsupported object.enter_graveyard clause: {clause}"
            )));
        }
    }

    if !saw_card || !saw_identity || !saw_owner {
        return Err(LoweringError::native(
            "object.enter_graveyard requires card==$source.ref, card_object_identity==$source.logical_object_id, and owner==$source.owner",
        ));
    }

    Ok(EnterGraveyardSpec {
        source_zone: SourceRoster::Graveyard,
        subject: SubjectRelation::Source,
        owner_matches_source: true,
        identity_pinned: true,
        from,
    })
}

// ---------------------------------------------------------------------------
// 3. `permanent.enter` single- and multi-event lowering (118 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum PermanentEnterBlocker {
    /// `source_annotation.chosen_creature_type in $context.subtypes` (*Kindred Discovery*).
    ChosenCreatureType {
        event: String,
        predicate: ObjectPredicate,
    },
    /// `room.fully_unlocked` (*Optimistic Scavenger* & 14 siblings).
    RoomFullyUnlocked { actor: PlayerRelation },
    /// `object.became_target` branch inside a multi-event trigger (*Shield Mare*).
    BecameTarget(BecameTargetSpec),
    /// Known multi-event companion without a native `Timing` variant yet.
    UnsupportedEvent { event: String, reason: String },
}

impl PermanentEnterBlocker {
    pub(crate) fn diagnostic(&self) -> String {
        match self {
            Self::ChosenCreatureType { event, .. } => format!(
                "{event} trigger requires dynamic `source_annotation.chosen_creature_type` subtype binding"
            ),
            Self::RoomFullyUnlocked { actor } => format!(
                "room.fully_unlocked trigger requires Timing::RoomFullyUnlocked (actor={actor:?})"
            ),
            Self::BecameTarget(spec) => spec.missing_runtime_diagnostic(),
            Self::UnsupportedEvent { event, reason } => format!("{event}: {reason}"),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum PermanentEnterBranch {
    /// Losslessly lowered to an existing `Subscription`.
    Ready(Subscription),
    /// Cleanly parsed, blocked by one missing runtime variant/qualifier.
    Blocked(PermanentEnterBlocker),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum PermanentEnterOutcome {
    /// Every branch lowered losslessly to existing `TriggerEvent`.
    Ready(TriggerEvent),
    /// At least one branch requires a new runtime variant/qualifier.
    NeedsRuntimeVariant {
        ready_subscriptions: Vec<Subscription>,
        blockers: Vec<PermanentEnterBlocker>,
        diagnostic: String,
    },
}

/// Lower a schema-v6 `permanent.enter` ability (single-event or `event_subscriptions`
/// multi-event) using existing `Subscription` / `Timing` read-only where lossless.
pub(crate) fn lower_permanent_enter(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<PermanentEnterOutcome>> {
    if schema_version < 6 || ability.event != "permanent.enter" {
        return Ok(None);
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return Ok(None);
    };
    let allow_public_intervening = ability.has_coverage(COVERAGE_INTERVENING);
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    let limit = parse_usage_limit(non_null_opt(&ability.trigger_limit))?;
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if ability.has_capability("trigger.event.chosen_creature_type")
        && let Some(event) = super::chosen_type::lower(ability, source, condition)?
    {
        return Ok(Some(PermanentEnterOutcome::Ready(event)));
    }

    // Multi-event envelope: `{"event_subscriptions": [{"event": ..., "condition": ...}, ...]}`.
    if let Some(subs) = extract_event_subscriptions(condition) {
        let mut ready = Vec::new();
        let mut blockers = Vec::new();
        for entry in subs {
            let Some(branches) = lower_multi_event_branch(
                schema_version,
                ability,
                source,
                entry,
                aggregate,
                limit,
                allow_public_intervening,
            )?
            else {
                return Ok(None);
            };
            for branch in branches {
                match branch {
                    PermanentEnterBranch::Ready(sub) => ready.push(sub),
                    PermanentEnterBranch::Blocked(blocker) => blockers.push(blocker),
                }
            }
        }
        if ready.is_empty() && blockers.is_empty() {
            return Ok(None);
        }
        if blockers.is_empty() {
            if allow_public_intervening && !ready.iter().any(|s| s.intervening.is_some()) {
                return Ok(None);
            }
            let event = if ready.len() == 1 {
                TriggerEvent::Subscription(ready.pop().expect("len checked"))
            } else {
                TriggerEvent::Subscriptions(ready)
            };
            if !event.is_closed() {
                return Ok(None);
            }
            return Ok(Some(PermanentEnterOutcome::Ready(event)));
        }
        let diagnostic = blockers
            .iter()
            .map(PermanentEnterBlocker::diagnostic)
            .collect::<Vec<_>>()
            .join("; ");
        return Ok(Some(PermanentEnterOutcome::NeedsRuntimeVariant {
            ready_subscriptions: ready,
            blockers,
            diagnostic,
        }));
    }

    // Single-event `permanent.enter` with `any` self-or-other disjunction
    // (e.g. *Fecund Greenshell*, *Marit Lage's Slumber*, *Pantlaza*, *Field of the Dead*).
    if let Some(branches) = lower_enter_any_disjunction(
        schema_version,
        source,
        condition,
        aggregate,
        limit,
        allow_public_intervening,
    )? {
        let mut ready = Vec::with_capacity(branches.len());
        let mut blockers = Vec::new();
        for branch in branches {
            match branch {
                PermanentEnterBranch::Ready(sub) => ready.push(sub),
                PermanentEnterBranch::Blocked(blocker) => blockers.push(blocker),
            }
        }
        if blockers.is_empty() && !ready.is_empty() {
            if allow_public_intervening && !ready.iter().any(|s| s.intervening.is_some()) {
                return Ok(None);
            }
            let event = if ready.len() == 1 {
                TriggerEvent::Subscription(ready.pop().expect("len checked"))
            } else {
                TriggerEvent::Subscriptions(ready)
            };
            if !event.is_closed() {
                return Ok(None);
            }
            return Ok(Some(PermanentEnterOutcome::Ready(event)));
        }
        if !blockers.is_empty() {
            let diagnostic = blockers
                .iter()
                .map(PermanentEnterBlocker::diagnostic)
                .collect::<Vec<_>>()
                .join("; ");
            return Ok(Some(PermanentEnterOutcome::NeedsRuntimeVariant {
                ready_subscriptions: ready,
                blockers,
                diagnostic,
            }));
        }
    }

    // Single-event `permanent.enter`.
    let Some(branch) = lower_enter_branch(
        schema_version,
        source,
        condition,
        aggregate,
        limit,
        allow_public_intervening,
    )?
    else {
        return Ok(None);
    };
    match branch {
        PermanentEnterBranch::Ready(sub) => {
            if allow_public_intervening && sub.intervening.is_none() {
                return Ok(None);
            }
            let event = TriggerEvent::Subscription(sub);
            if !event.is_closed() {
                return Ok(None);
            }
            Ok(Some(PermanentEnterOutcome::Ready(event)))
        }
        PermanentEnterBranch::Blocked(blocker) => {
            let diagnostic = blocker.diagnostic();
            Ok(Some(PermanentEnterOutcome::NeedsRuntimeVariant {
                ready_subscriptions: Vec::new(),
                blockers: vec![blocker],
                diagnostic,
            }))
        }
    }
}

fn extract_event_subscriptions(condition: &Value) -> Option<&[Value]> {
    let map = condition.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let arr = map.get("event_subscriptions")?.as_array()?;
    (!arr.is_empty()).then_some(arr.as_slice())
}

fn lower_multi_event_branch(
    schema_version: u16,
    ability: &AbilityIR,
    source: SourceRoster,
    entry: &Value,
    aggregate: bool,
    limit: Option<UsageLimit>,
    allow_public_intervening: bool,
) -> LoweringResult<Option<Vec<PermanentEnterBranch>>> {
    let Some(map) = entry.as_object() else {
        return Ok(None);
    };
    let Some(event) = map.get("event").and_then(Value::as_str) else {
        return Ok(None);
    };
    let condition = map.get("condition").filter(|v| !v.is_null());

    let single = match event {
        "permanent.enter" => {
            let Some(cond) = condition else {
                return Ok(None);
            };
            if let Some(branches) = lower_enter_any_disjunction(
                schema_version,
                source,
                cond,
                aggregate,
                limit,
                allow_public_intervening,
            )? {
                return Ok(Some(branches));
            }
            lower_enter_branch(
                schema_version,
                source,
                cond,
                aggregate,
                limit,
                allow_public_intervening,
            )?
        }
        "spell.mana_paid" if ability.has_capability("trigger.event.expend")
            && !aggregate && limit.is_none() && source == SourceRoster::Battlefield => {
            let Some(threshold) = condition.and_then(super::super::spell_cast::expend_threshold)
            else { return Ok(None) };
            Some(PermanentEnterBranch::Ready(build_sub(
                source, Timing::Expend { threshold }, false, None,
            )?))
        }
        "card.draw_except_first_draw_step" if ability.has_capability("trigger.event.normalized_card_draw")
            && !aggregate && limit.is_none() && source == SourceRoster::Battlefield => {
            if condition != Some(&serde_json::json!({
                "field":"player","op":"ne","value":"$source.controller"
            })) {
                return Ok(None);
            }
            Some(PermanentEnterBranch::Ready(build_sub(
                source, Timing::OpponentDrawExceptFirstDrawStep, false, None,
            )?))
        }
        "room.fully_unlocked" => {
            let actor = parse_actor_relation(condition)?;
            Some(PermanentEnterBranch::Ready(build_sub(
                source,
                Timing::RoomFullyUnlocked { actor },
                aggregate,
                limit,
            )?))
        }
        "object.became_target" => {
            let Some(cond) = condition else {
                return Ok(None);
            };
            let synthetic = AbilityIR {
                event: "object.became_target".to_string(),
                active_zone: match source {
                    SourceRoster::Battlefield => "battlefield".to_string(),
                    SourceRoster::Graveyard => "graveyard".to_string(),
                    SourceRoster::Command => "command".to_string(),
                    SourceRoster::Exile => "exile".to_string(),
                },
                event_condition: Some(cond.clone()),
                trigger_limit: None,
                ..AbilityIR::default()
            };
            let spec = parse_became_target_spec(6, &synthetic)?;
            Some(PermanentEnterBranch::Ready(build_sub(
                source,
                spec.to_runtime_timing(),
                aggregate,
                limit,
            )?))
        }
        "permanent.turned_face_up" => {
            lower_turned_face_up_branch(source, condition, aggregate, limit)?
        }
        "permanent.sacrificed" => lower_sacrificed_branch(source, condition, aggregate, limit)?,
        "damage.dealt" => lower_self_combat_damage_branch(source, condition, aggregate, limit)?,
        "step.begin" => lower_step_branch(source, condition, aggregate, limit)?,
        "spell.cast" => lower_spell_cast_branch(ability, source, condition, aggregate, limit)?,
        "creature.attacks" => lower_creature_attacks_branch(
            schema_version,
            source,
            condition,
            aggregate,
            limit,
            allow_public_intervening,
        )?,
        "life.gained" => {
            lower_life_branch(source, condition, LifeDirection::Gain, aggregate, limit)?
        }
        "card.drawn" => lower_draw_branch(source, condition, aggregate, limit)?,
        "permanent.leave" | "permanent.graveyard" | "creature.dies" => {
            lower_departure_branch(source, event, condition, aggregate, limit)?
        }
        "permanent.designated_monstrous"
        | "spell.mana_paid"
        | "player.lost_game"
        | "card.draw_except_first_draw_step" => Some(PermanentEnterBranch::Blocked(
            PermanentEnterBlocker::UnsupportedEvent {
                event: event.to_string(),
                reason: "no corresponding Timing variant exists in _np_rules_native::game::events"
                    .to_string(),
            },
        )),
        _ => None,
    };
    Ok(single.map(|branch| vec![branch]))
}

fn public_condition_excludes_source(
    condition: &_np_rules_native::game::artifacts::quantity::PublicCondition,
) -> bool {
    use _np_rules_native::game::artifacts::quantity::PublicCondition;
    match condition {
        PublicCondition::QuantityAtLeast { quantity, .. }
        | PublicCondition::QuantityAtMost { quantity, .. } => quantity.predicate.exclude_source,
        PublicCondition::All { conditions } | PublicCondition::Any { conditions } => {
            conditions.iter().any(public_condition_excludes_source)
        }
        _ => false,
    }
}

fn is_valid_subtype_token(subtype: &str) -> bool {
    (1..=64).contains(&subtype.len())
        && subtype
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
}

fn lower_enter_branch(
    schema_version: u16,
    source: SourceRoster,
    condition: &Value,
    aggregate: bool,
    limit: Option<UsageLimit>,
    allow_public_intervening: bool,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(clauses) = flatten_all(condition) else {
        return Ok(None);
    };
    let mut predicate = battlefield_predicate();
    let mut subject = SubjectRelation::Any;
    let mut token: Option<bool> = None;
    let mut mana_value_at_most: Option<u32> = None;
    let mut from_zone: Option<Zone> = None;
    let mut entering_face_down = false;
    let mut chosen_creature_type = false;
    let mut intervening: Option<InterveningCondition> = None;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "eq") {
            if val.as_str() == Some("$source.ref") {
                subject = SubjectRelation::Source;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "card", "ne") {
            if val.as_str() == Some("$source.ref") {
                subject = SubjectRelation::Other;
                predicate.exclude_source = true;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "controller", "eq") {
            if is_source_controller(val) {
                predicate.controller = ControllerRelation::ContextController;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "controller", "ne") {
            if is_source_controller(val) {
                predicate.controller = ControllerRelation::Opponent;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "owner", "eq") {
            if predicate.owner.is_some() {
                return Ok(None);
            }
            if val.as_str() == Some("$source.owner") {
                predicate.owner = Some(SeatRelation::SourceOwner);
            } else if is_source_controller(val) {
                predicate.owner = Some(SeatRelation::ContextController);
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "owner", "ne") {
            if predicate.owner.is_some() || !is_source_controller(val) {
                return Ok(None);
            }
            predicate.owner = Some(SeatRelation::Opponent);
        } else if let Some(val) = is_atom(clause, "types", "contains_any") {
            let parsed = parse_card_type_list(val)?;
            if predicate.types_any.is_empty() {
                predicate.types_any = parsed;
            } else if predicate.types_any.len() == 1 && parsed.len() == 1 {
                let first = predicate.types_any.pop().expect("len checked");
                if !predicate.types_all.contains(&first) {
                    predicate.types_all.push(first);
                }
                if !predicate.types_all.contains(&parsed[0]) {
                    predicate.types_all.push(parsed[0]);
                }
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any") {
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
        } else if let Some(val) = is_atom(clause, "supertypes", "contains_all") {
            if !predicate.supertypes_all.is_empty() {
                return Ok(None);
            }
            predicate.supertypes_all = parse_supertype_list(val)?;
        } else if let Some(val) = is_atom(clause, "supertypes", "contains_any") {
            if !predicate.supertypes_all.is_empty() {
                return Ok(None);
            }
            let list = parse_supertype_list(val)?;
            // `ObjectPredicate` only has `supertypes_all` / `supertypes_none` (no `supertypes_any`),
            // so only a single-element `contains_any` is lossless here.
            if list.len() != 1 {
                return Ok(None);
            }
            predicate.supertypes_all = list;
        } else if let Some(val) = is_atom(clause, "token", "eq") {
            let Some(flag) = val.as_bool() else {
                return Ok(None);
            };
            token = Some(flag);
            predicate.token = Some(flag);
        } else if let Some(val) = is_atom(clause, "tapped", "eq") {
            let Some(flag) = val.as_bool() else {
                return Ok(None);
            };
            predicate.tapped = Some(flag);
        } else if let Some(val) = is_atom(clause, "mana_value", "gte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            predicate.mana_value = Some(ManaValueFilter::AtLeast(n));
        } else if let Some(val) = is_atom(clause, "mana_value", "lte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            mana_value_at_most = Some(n);
            predicate.mana_value = Some(ManaValueFilter::AtMost(n));
        } else if let Some(val) = is_atom(clause, "from", "eq") {
            let Some(zone) = val.as_str().and_then(parse_zone_name) else {
                return Ok(None);
            };
            if from_zone.is_some() || matches!(zone, Zone::Battlefield | Zone::Outside) {
                return Ok(None);
            }
            from_zone = Some(zone);
        } else if let Some(val) = is_atom(clause, "controlled_commander_entered", "truthy") {
            if val.as_bool() == Some(true) {
                predicate.controller = ControllerRelation::ContextController;
                predicate.commander = Some(true);
            } else {
                return Ok(None);
            }
        } else if allow_public_intervening
            && clause.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition")
        {
            if intervening.is_some() {
                return Ok(None);
            }
            let Some(guard) =
                super::super::intervening::lower_fixed_public_intervening(schema_version, clause)
            else {
                return Ok(None);
            };
            intervening = Some(guard);
        } else if let Some(val) = is_atom(clause, "entering_face_down", "eq") {
            if val.as_bool() == Some(true) && !entering_face_down {
                entering_face_down = true;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "source_annotation.chosen_creature_type", "in") {
            if val.as_str() == Some("$context.subtypes") {
                chosen_creature_type = true;
            } else {
                return Ok(None);
            }
        } else if let Some(not_inner) = clause
            .as_object()
            .and_then(|m| (m.len() == 1).then(|| m.get("not")).flatten())
        {
            if let Some(val) = is_atom(not_inner, "types", "contains_any") {
                predicate.types_none = parse_card_type_list(val)?;
            } else if let Some(val) = is_atom(not_inner, "supertypes", "contains_any") {
                if !predicate.supertypes_none.is_empty() {
                    return Ok(None);
                }
                predicate.supertypes_none = parse_supertype_list(val)?;
            } else if let Some(val) = is_atom(not_inner, "supertypes", "contains_all") {
                if !predicate.supertypes_none.is_empty() {
                    return Ok(None);
                }
                let list = parse_supertype_list(val)?;
                if list.len() != 1 {
                    return Ok(None);
                }
                predicate.supertypes_none = list;
            } else {
                return Ok(None);
            }
        } else if let Some(any_branches) = extract_or_branches(clause) {
            if !predicate.any_of.is_empty() || any_branches.len() > MAX_ANY_OF_BRANCHES {
                return Ok(None);
            }
            let mut branches = Vec::with_capacity(any_branches.len());
            for raw_branch in any_branches {
                let Some(branch_pred) = parse_enter_predicate_branch(raw_branch)? else {
                    return Ok(None);
                };
                branches.push(branch_pred);
            }
            predicate.any_of = branches;
        } else {
            return Ok(None);
        }
    }

    if entering_face_down {
        let clauses = flatten_all(condition).expect("already parsed conjunction");
        let expected_len = if predicate.types_any.is_empty() { 2 } else { 3 };
        if schema_version < 6 || clauses.len() != expected_len || source != SourceRoster::Battlefield
            || subject != SubjectRelation::Any || token.is_some()
            || mana_value_at_most.is_some() || from_zone.is_some()
            || chosen_creature_type || intervening.is_some() || aggregate
        {
            return Ok(None);
        }
        return build_sub(source, Timing::FaceDownEntry { predicate }, false, limit)
            .map(PermanentEnterBranch::Ready).map(Some);
    }
    if chosen_creature_type {
        return Ok(Some(PermanentEnterBranch::Blocked(
            PermanentEnterBlocker::ChosenCreatureType {
                event: "permanent.enter".to_string(),
                predicate,
            },
        )));
    }

    let timing = if from_zone.is_some() {
        Timing::ZoneFiltered {
            transition: ZoneTiming::Enter,
            subject,
            predicate,
            token,
            mana_value_at_most,
            equipped: None,
            from_zone,
            exclude_from_zone: None,
            to_zones: Vec::new(),
            active_player_only: false,
        }
    } else {
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject,
            predicate,
            token,
            mana_value_at_most,
            equipped: None,
        }
    };
    // Fail closed when `exclude_source: true` appears on a non-self entry
    // trigger (e.g. Valakut / Roiling Canopy): CR 603.4 requires excluding
    // the entering permanent (`exclude_entrant`), not the trigger source.
    if subject != SubjectRelation::Source
        && let Some(InterveningCondition::Public { condition: ref pub_cond }) = intervening
        && public_condition_excludes_source(pub_cond)
    {
        return Ok(None);
    }
    let mut sub = build_sub(source, timing, aggregate, limit)?;
    if let Some(guard) = intervening {
        sub.intervening = Some(guard);
        sub.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
    }
    Ok(Some(PermanentEnterBranch::Ready(sub)))
}

fn lower_turned_face_up_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let mut subject: Option<SubjectRelation> = None;
    let mut controller_seen = false;
    let mut actor: Option<PlayerRelation> = None;
    let mut predicate = battlefield_predicate();

    if let Some(cond) = condition {
        let Some(clauses) = flatten_all(cond) else {
            return Ok(None);
        };
        for clause in clauses {
            if let Some(val) = is_atom(clause, "card", "eq") {
                if subject.is_some() || val.as_str() != Some("$source.ref") {
                    return Ok(None);
                }
                subject = Some(SubjectRelation::Source);
            } else if let Some(val) = is_atom(clause, "card", "ne") {
                if subject.is_some() || val.as_str() != Some("$source.ref") {
                    return Ok(None);
                }
                subject = Some(SubjectRelation::Other);
            } else if let Some(val) = is_atom(clause, "controller", "eq") {
                if controller_seen || !is_source_controller(val) {
                    return Ok(None);
                }
                controller_seen = true;
                predicate.controller = ControllerRelation::ContextController;
            } else if let Some(val) = is_atom(clause, "turn_face_up_actor", "eq")
                .or_else(|| is_atom(clause, "actor", "eq"))
            {
                if actor.is_some() || !is_source_controller(val) {
                    return Ok(None);
                }
                actor = Some(PlayerRelation::Controller);
            } else if let Some(val) = is_atom(clause, "types", "contains_any") {
                if !predicate.types_any.is_empty() {
                    return Ok(None);
                }
                predicate.types_any = parse_card_type_list(val)?;
            } else {
                return Ok(None);
            }
        }
    }

    let sub = build_sub(
        source,
        Timing::TurnedFaceUp {
            subject: subject.unwrap_or(SubjectRelation::Any),
            predicate,
            actor: actor.unwrap_or(PlayerRelation::Any),
        },
        aggregate,
        limit,
    )?;
    Ok(Some(PermanentEnterBranch::Ready(sub)))
}

fn lower_sacrificed_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let mut subject = SubjectRelation::Any;
    let mut predicate = battlefield_predicate();
    let mut previous_controller = PlayerRelation::Any;
    let mut token: Option<bool> = None;

    if let Some(cond) = condition {
        let Some(clauses) = flatten_all(cond) else {
            return Ok(None);
        };
        for clause in clauses {
            if let Some(val) = is_atom(clause, "card", "eq") {
                if val.as_str() == Some("$source.ref") {
                    subject = SubjectRelation::Source;
                } else {
                    return Ok(None);
                }
            } else if let Some(val) = is_atom(clause, "controller", "eq") {
                if is_source_controller(val) {
                    previous_controller = PlayerRelation::Controller;
                } else {
                    return Ok(None);
                }
            } else if let Some(val) = is_atom(clause, "types", "contains_any") {
                predicate.types_any = parse_card_type_list(val)?;
            } else if let Some(val) = is_atom(clause, "token", "eq") {
                token = val.as_bool();
                predicate.token = token;
            } else {
                return Ok(None);
            }
        }
    }

    let sub = build_sub(
        source,
        Timing::Sacrificed {
            subject,
            predicate,
            previous_controller,
            token,
            during_own_turn: false,
        },
        aggregate,
        limit,
    )?;
    Ok(Some(PermanentEnterBranch::Ready(sub)))
}

fn lower_self_combat_damage_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(cond) = condition else {
        return Ok(None);
    };
    let Some(clauses) = flatten_all(cond) else {
        return Ok(None);
    };
    let mut saw_source = false;
    let mut saw_source_controller = false;
    let mut required_subtype: Option<String> = None;
    let mut combat = false;
    let mut recipient: Option<SelfCombatDamageRecipient> = None;
    let mut opponents_only = false;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "source", "eq")
            .or_else(|| is_atom(clause, "card", "eq"))
            && val.as_str() == Some("$source.ref")
        {
            saw_source = true;
        } else if let Some(val) = is_atom(clause, "source_controller", "eq")
            && is_source_controller(val)
        {
            saw_source_controller = true;
        } else if let Some(val) = is_atom(clause, "source_zone", "eq")
            && val.as_str() == Some("battlefield")
        {
            // Battlefield origin matches `ControlledCombatDamageToPlayer`.
        } else if let Some(val) = is_atom(clause, "source_subtypes", "contains_any") {
            let subtypes = parse_string_list(val, "source_subtypes")?;
            if required_subtype.is_some() || subtypes.len() != 1 || !is_valid_subtype_token(&subtypes[0]) {
                return Ok(None);
            }
            required_subtype = Some(subtypes[0].clone());
        } else if let Some(val) = is_atom(clause, "combat", "eq")
            .or_else(|| is_atom(clause, "combat", "truthy"))
            && val.as_bool() == Some(true)
        {
            combat = true;
        } else if let Some(val) = is_atom(clause, "target_kind", "eq") {
            match val.as_str() {
                Some("player") => recipient = Some(SelfCombatDamageRecipient::Player),
                Some("player_or_planeswalker") => {
                    recipient = Some(SelfCombatDamageRecipient::PlayerOrPlaneswalker);
                }
                Some("player_or_planeswalker_or_battle") => {
                    recipient = Some(SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle);
                }
                _ => return Ok(None),
            }
        } else if let Some(val) = is_atom(clause, "target_controller", "ne")
            && is_source_controller(val)
        {
            opponents_only = true;
        } else {
            return Ok(None);
        }
    }

    if !saw_source {
        if saw_source_controller
            && combat
            && recipient == Some(SelfCombatDamageRecipient::Player)
            && !opponents_only
            && required_subtype.is_some()
        {
            return Ok(Some(PermanentEnterBranch::Ready(build_sub(
                source,
                Timing::ControlledCombatDamageToPlayer {
                    excluded_subtype: None,
                    required_subtype,
                },
                true,
                limit,
            )?)));
        }
        return Ok(None);
    }
    if saw_source_controller || required_subtype.is_some() {
        return Ok(None);
    }

    let timing = if combat {
        Timing::SelfCombatDamage {
            recipient: recipient.unwrap_or(SelfCombatDamageRecipient::Player),
            opponents_only,
        }
    } else {
        Timing::SelfDamageDealt {
            recipient: DamageRecipientKind::Any,
            combat: None,
            opponents_only,
        }
    };
    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source, timing, aggregate, limit,
    )?)))
}

fn lower_step_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(cond) = condition else {
        return Ok(None);
    };
    let Some(clauses) = flatten_all(cond) else {
        return Ok(None);
    };
    let mut step: Option<Step> = None;
    let mut step_main = false;
    let mut phase_precombat_main = false;
    let mut player = StepPlayer::Controller(PlayerRelation::Any);

    for clause in clauses {
        if let Some(val) = is_atom(clause, "step", "eq") {
            let Some(name) = val.as_str() else {
                return Ok(None);
            };
            if step.is_some() || step_main {
                return Ok(None);
            }
            if name == "main" {
                step_main = true;
            } else {
                step = parse_step(name);
                if step.is_none() {
                    return Ok(None);
                }
            }
        } else if let Some(val) = is_atom(clause, "phase", "eq") {
            if val.as_str() == Some("precombat_main") && !phase_precombat_main {
                phase_precombat_main = true;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "player", "eq") {
            if is_source_controller(val) {
                player = StepPlayer::Controller(PlayerRelation::Controller);
            } else if val.as_str() == Some("$source.owner") {
                player = StepPlayer::Owner;
            } else {
                return Ok(None);
            }
        } else if let Some(val) = is_atom(clause, "player", "ne")
            && is_source_controller(val)
        {
            player = StepPlayer::Controller(PlayerRelation::Opponent);
        } else {
            return Ok(None);
        }
    }

    let step = if step_main {
        if !phase_precombat_main {
            return Ok(None);
        }
        Step::PrecombatMain
    } else {
        if phase_precombat_main {
            return Ok(None);
        }
        let Some(step) = step else {
            return Ok(None);
        };
        step
    };
    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source,
        Timing::Step { step, player, only_first_postcombat_main: false },
        aggregate,
        limit,
    )?)))
}

fn lower_spell_cast_branch(
    ability: &AbilityIR,
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(cond) = condition else {
        return Ok(None);
    };
    let Some(clauses) = flatten_all(cond) else {
        return Ok(None);
    };
    let mut subject = SubjectRelation::Any;
    let mut from_zone: Option<Zone> = None;
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Stack],
        ..ObjectPredicate::default()
    };
    let controller = serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"});
    let has_x = serde_json::json!({"field":"has_x_cost","op":"truthy","value":true});
    let first = serde_json::json!({"field":"caster_x_cost_spell_number","op":"eq","value":1});
    let first_x = source == SourceRoster::Battlefield && !aggregate && limit.is_none()
        && ability.has_capability("trigger.event.first_x_cost_spell_cast")
        && super::super::common::all_exact(&clauses, &[controller, has_x.clone(), first.clone()]);
    for clause in clauses {
        if first_x && (clause == &has_x || clause == &first) {
            continue;
        }
        if let Some(val) = is_atom(clause, "card", "eq")
            && val.as_str() == Some("$source.ref")
        {
            subject = SubjectRelation::Source;
        } else if let Some(val) = is_atom(clause, "controller", "eq")
            && is_source_controller(val)
        {
            predicate.controller = ControllerRelation::ContextController;
        } else if let Some(val) = is_atom(clause, "controller", "ne")
            && is_source_controller(val)
        {
            predicate.controller = ControllerRelation::Opponent;
        } else if let Some(val) = is_atom(clause, "types", "contains_any") {
            predicate.types_any = parse_card_type_list(val)?;
        } else if let Some(val) = is_atom(clause, "colors", "contains_any") {
            if !predicate.colors_any.is_empty() {
                return Ok(None);
            }
            predicate.colors_any = parse_color_list_json(val)?;
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any") {
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
        } else if let Some(val) = is_atom(clause, "mana_value", "gte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            predicate.mana_value = Some(ManaValueFilter::AtLeast(n));
        } else if let Some(val) = is_atom(clause, "mana_value", "lte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            predicate.mana_value = Some(ManaValueFilter::AtMost(n));
        } else if let Some(val) = is_atom(clause, "from", "eq") {
            if from_zone.is_some() || val.as_str() != Some("graveyard") {
                return Ok(None);
            }
            from_zone = Some(Zone::Graveyard);
        } else if let Some(not_inner) = clause
            .as_object()
            .and_then(|m| (m.len() == 1).then(|| m.get("not")).flatten())
        {
            if let Some(val) = is_atom(not_inner, "types", "contains_any") {
                if !predicate.types_none.is_empty() {
                    return Ok(None);
                }
                predicate.types_none = parse_card_type_list(val)?;
            } else {
                return Ok(None);
            }
        } else {
            return Ok(None);
        }
    }

    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source,
        Timing::SpellCast {
            subject,
            predicate,
            from_zone,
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
            has_x_cost: first_x,
            caster_x_cost_spell_number: first_x.then_some(1),
        },
        aggregate,
        limit,
    )?)))
}

fn lower_creature_attacks_branch(
    schema_version: u16,
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
    allow_public_intervening: bool,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(cond) = condition else {
        return Ok(None);
    };
    let Some(clauses) = flatten_all(cond) else {
        return Ok(None);
    };
    let mut predicate = battlefield_predicate();
    let mut chosen_creature_type = false;
    let mut self_attack = false;
    let mut controlled = false;
    let mut intervening: Option<InterveningCondition> = None;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "eq")
            && val.as_str() == Some("$source.ref")
        {
            self_attack = true;
        } else if let Some(val) = is_atom(clause, "controller", "eq")
            && is_source_controller(val)
        {
            controlled = true;
            predicate.controller = ControllerRelation::ContextController;
        } else if let Some(val) = is_atom(clause, "controlled_commander_declared_attack", "truthy")
            && val.as_bool() == Some(true)
        {
            controlled = true;
            predicate.controller = ControllerRelation::ContextController;
            predicate.commander = Some(true);
        } else if allow_public_intervening
            && clause.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition")
        {
            if intervening.is_some() {
                return Ok(None);
            }
            let Some(guard) =
                super::super::intervening::lower_fixed_public_intervening(schema_version, clause)
            else {
                return Ok(None);
            };
            intervening = Some(guard);
        } else if let Some(val) = is_atom(clause, "types", "contains_any")
            .or_else(|| is_atom(clause, "attacker_characteristics_types", "contains_any"))
        {
            predicate.types_any = parse_card_type_list(val)?;
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any")
            .or_else(|| is_atom(clause, "attacker_characteristics_subtypes", "contains_any"))
        {
            if !predicate.subtypes_any.is_empty() {
                return Ok(None);
            }
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
        } else if let Some(val) = is_atom(clause, "source_annotation.chosen_creature_type", "in")
            && matches!(
                val.as_str(),
                Some("$context.subtypes") | Some("$context.attacker_characteristics_subtypes")
            )
        {
            chosen_creature_type = true;
        } else if let Some(val) = is_atom(clause, "attacker_characteristics_version", "eq")
            && val.as_u64() == Some(1)
        {
            // Version marker validated and consumed.
        } else {
            return Ok(None);
        }
    }

    if chosen_creature_type {
        return Ok(Some(PermanentEnterBranch::Blocked(
            PermanentEnterBlocker::ChosenCreatureType {
                event: "creature.attacks".to_string(),
                predicate,
            },
        )));
    }
    let has_qualifiers = !predicate.subtypes_any.is_empty() || predicate.commander.is_some();
    let only_creature_type =
        predicate.types_any.is_empty() || predicate.types_any == [CardType::Creature];
    let subject = if self_attack && !has_qualifiers && only_creature_type {
        AttackSubject::Source
    } else if controlled && has_qualifiers && only_creature_type {
        AttackSubject::QualifiedControlled { predicate }
    } else if controlled && !has_qualifiers && predicate.types_any.is_empty() {
        AttackSubject::Controlled
    } else {
        return Ok(None);
    };
    let mut sub = build_sub(source, Timing::Attack { subject }, aggregate, limit)?;
    if let Some(guard) = intervening {
        sub.intervening = Some(guard);
        sub.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
    }
    Ok(Some(PermanentEnterBranch::Ready(sub)))
}

fn lower_life_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    direction: LifeDirection,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let recipient = parse_player_relation(condition, "player")?;
    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source,
        Timing::Life {
            recipient,
            direction,
        },
        aggregate,
        limit,
    )?)))
}

fn lower_draw_branch(
    source: SourceRoster,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let Some(cond) = condition else {
        return Ok(Some(PermanentEnterBranch::Ready(build_sub(
            source,
            Timing::Draw {
                player: PlayerRelation::Any,
                ordinal: None,
            },
            aggregate,
            limit,
        )?)));
    };
    let Some(clauses) = flatten_all(cond) else {
        return Ok(None);
    };
    let mut player: Option<PlayerRelation> = None;
    let mut ordinal: Option<u32> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "player", "eq") {
            if player.is_some() || !is_source_controller(val) {
                return Ok(None);
            }
            player = Some(PlayerRelation::Controller);
        } else if let Some(val) = is_atom(clause, "player", "ne") {
            if player.is_some() || !is_source_controller(val) {
                return Ok(None);
            }
            player = Some(PlayerRelation::Opponent);
        } else if let Some(val) = is_atom(clause, "draw_ordinal", "eq") {
            if ordinal.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            if n == 0 {
                return Ok(None);
            }
            ordinal = Some(n);
        } else {
            return Ok(None);
        }
    }
    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source,
        Timing::Draw {
            player: player.unwrap_or(PlayerRelation::Any),
            ordinal,
        },
        aggregate,
        limit,
    )?)))
}

fn lower_departure_branch(
    source: SourceRoster,
    event: &str,
    condition: Option<&Value>,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Option<PermanentEnterBranch>> {
    let transition = match event {
        "permanent.leave" => ZoneTiming::Leave,
        "permanent.graveyard" => ZoneTiming::PutIntoGraveyard,
        "creature.dies" => ZoneTiming::Dies,
        _ => return Ok(None),
    };
    let mut subject = SubjectRelation::Any;
    let mut predicate = battlefield_predicate();
    let mut from_zone: Option<Zone> = None;
    let mut to_zones: Vec<Zone> = Vec::new();
    if let Some(cond) = condition {
        let Some(clauses) = flatten_all(cond) else {
            return Ok(None);
        };
        for clause in clauses {
            if let Some(val) = is_atom(clause, "card", "ne")
                && val.as_str() == Some("$source.ref")
            {
                subject = SubjectRelation::Other;
            } else if let Some(val) = is_atom(clause, "card", "eq")
                && val.as_str() == Some("$source.ref")
            {
                subject = SubjectRelation::Source;
            } else if let Some(val) = is_atom(clause, "controller", "eq")
                && is_source_controller(val)
            {
                predicate.controller = ControllerRelation::ContextController;
            } else if let Some(val) = is_atom(clause, "types", "contains_any") {
                predicate.types_any = parse_card_type_list(val)?;
            } else if let Some(val) = is_atom(clause, "from", "eq") {
                let Some(zone) = val.as_str().and_then(parse_zone_name) else {
                    return Ok(None);
                };
                if from_zone.is_some() || zone != Zone::Battlefield {
                    return Ok(None);
                }
                from_zone = Some(zone);
            } else if let Some(val) = is_atom(clause, "to", "eq") {
                let Some(zone) = val.as_str().and_then(parse_zone_name) else {
                    return Ok(None);
                };
                if !to_zones.is_empty() || !valid_departure_dest(transition, zone) {
                    return Ok(None);
                }
                to_zones.push(zone);
            } else if let Some(val) = is_atom(clause, "to", "in") {
                if !to_zones.is_empty() {
                    return Ok(None);
                }
                let Some(zones) = parse_to_zone_list(val) else {
                    return Ok(None);
                };
                if zones
                    .iter()
                    .any(|zone| !valid_departure_dest(transition, *zone))
                {
                    return Ok(None);
                }
                to_zones = zones;
            } else {
                return Ok(None);
            }
        }
    }
    if transition == ZoneTiming::Dies && predicate.types_any.is_empty() {
        predicate.types_any.push(CardType::Creature);
    }
    let timing = if from_zone.is_some() || !to_zones.is_empty() {
        Timing::ZoneFiltered {
            transition,
            subject,
            predicate,
            token: None,
            mana_value_at_most: None,
            equipped: None,
            from_zone,
            exclude_from_zone: None,
            to_zones,
            active_player_only: false,
        }
    } else {
        Timing::Zone {
            transition,
            subject,
            predicate,
            token: None,
            mana_value_at_most: None,
            equipped: None,
        }
    };
    Ok(Some(PermanentEnterBranch::Ready(build_sub(
        source, timing, aggregate, limit,
    )?)))
}

// ---------------------------------------------------------------------------
// Shared strict JSON helpers
// ---------------------------------------------------------------------------

pub(crate) fn build_sub(
    source: SourceRoster,
    timing: Timing,
    aggregate: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<Subscription> {
    let sub = Subscription {
        source,
        timing,
        cardinality: if aggregate {
            Cardinality::OneOrMore
        } else {
            Cardinality::EachMember
        },
        limit,
        intervening: None,
    };
    sub.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(sub)
}

pub(crate) fn battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    }
}

fn parse_source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

fn parse_zone_name(zone: &str) -> Option<Zone> {
    match zone {
        "battlefield" => Some(Zone::Battlefield),
        "graveyard" => Some(Zone::Graveyard),
        "exile" => Some(Zone::Exile),
        "hand" => Some(Zone::Hand),
        "library" => Some(Zone::Library),
        "stack" => Some(Zone::Stack),
        "command" => Some(Zone::Command),
        _ => None,
    }
}

fn valid_departure_dest(transition: ZoneTiming, zone: Zone) -> bool {
    match transition {
        ZoneTiming::Leave => !matches!(zone, Zone::Battlefield | Zone::Outside),
        ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard | ZoneTiming::EnterGraveyard => {
            zone == Zone::Graveyard
        }
        ZoneTiming::Enter => zone == Zone::Battlefield,
    }
}

fn parse_to_zone_list(value: &Value) -> Option<Vec<Zone>> {
    let arr = value.as_array()?;
    if arr.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(arr.len());
    for entry in arr {
        let zone = entry.as_str().and_then(parse_zone_name)?;
        if out.contains(&zone) {
            return None;
        }
        out.push(zone);
    }
    Some(out)
}

fn parse_step(raw: &str) -> Option<Step> {
    match raw {
        "untap" => Some(Step::Untap),
        "upkeep" => Some(Step::Upkeep),
        "draw" => Some(Step::Draw),
        "precombat_main" => Some(Step::PrecombatMain),
        "beginning_combat" => Some(Step::BeginningCombat),
        "declare_attackers" => Some(Step::DeclareAttackers),
        "declare_blockers" => Some(Step::DeclareBlockers),
        "combat_damage" => Some(Step::CombatDamage),
        "end_combat" => Some(Step::EndCombat),
        "postcombat_main" => Some(Step::PostcombatMain),
        "end_step" => Some(Step::End),
        "cleanup" => Some(Step::Cleanup),
        _ => None,
    }
}

fn parse_actor_relation(condition: Option<&Value>) -> LoweringResult<PlayerRelation> {
    parse_player_relation(condition, "actor")
}

fn parse_player_relation(condition: Option<&Value>, field: &str) -> LoweringResult<PlayerRelation> {
    let Some(cond) = condition else {
        return Ok(PlayerRelation::Any);
    };
    let clauses = flatten_all(cond).ok_or_else(|| {
        LoweringError::native(format!("{field} condition must be a valid conjunction"))
    })?;
    if clauses.len() != 1 {
        return Err(LoweringError::native(format!(
            "expected single `{field}` clause, got {}",
            clauses.len()
        )));
    }
    if let Some(val) = is_atom(clauses[0], field, "eq")
        && is_source_controller(val)
    {
        return Ok(PlayerRelation::Controller);
    }
    if let Some(val) = is_atom(clauses[0], field, "ne")
        && is_source_controller(val)
    {
        return Ok(PlayerRelation::Opponent);
    }
    Err(LoweringError::native(format!(
        "unsupported `{field}` relation clause: {}",
        clauses[0]
    )))
}

pub(crate) fn parse_usage_limit(raw: Option<&Value>) -> LoweringResult<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    let Some(map) = raw.as_object() else {
        return Err(LoweringError::native("trigger_limit must be an object"));
    };
    let kind = map.get("kind").and_then(Value::as_str);
    let version = map.get("schema_version").and_then(Value::as_u64);
    if map.len() == 2 && kind == Some("once_per_turn") && version == Some(1) {
        Ok(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else {
        Err(LoweringError::native(format!(
            "unsupported trigger_limit envelope: {raw}"
        )))
    }
}

pub(crate) fn parse_card_type_list(value: &Value) -> LoweringResult<Vec<CardType>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native("card types must be a JSON array"))?;
    if arr.is_empty() {
        return Err(LoweringError::native("card types array must not be empty"));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let name = item
            .as_str()
            .ok_or_else(|| LoweringError::native("card type entry must be a string"))?;
        out.push(parse_card_type(name)?);
    }
    Ok(out)
}

pub(crate) fn parse_string_list(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} array must not be empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{label} entry must be a string")))?;
        if s.is_empty() {
            return Err(LoweringError::native(format!(
                "{label} entry must not be empty"
            )));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

fn parse_supertype_list(value: &Value) -> LoweringResult<Vec<String>> {
    let raw = parse_string_list(value, "supertypes")?;
    let mut out = Vec::with_capacity(raw.len());
    for item in raw {
        let norm = item.trim().to_ascii_lowercase();
        if norm.is_empty() || out.contains(&norm) {
            return Err(LoweringError::native(format!(
                "invalid or duplicate supertype entry: {item:?}"
            )));
        }
        out.push(norm);
    }
    Ok(out)
}

fn extract_or_branches(node: &Value) -> Option<&[Value]> {
    let map = node.as_object()?;
    if map.len() == 1 {
        let arr = map.get("any")?.as_array()?;
        return (!arr.is_empty()).then_some(arr.as_slice());
    }
    if has_exact_keys(map, &["conditions", "op"]) && map.get("op")?.as_str()? == "or" {
        let arr = map.get("conditions")?.as_array()?;
        return (!arr.is_empty()).then_some(arr.as_slice());
    }
    None
}

/// Lowers a self-or-other `any` disjunction (e.g. *Fecund Greenshell*,
/// *Marit Lage's Slumber*, *Pantlaza*) into dual `Subscription`s with
/// `SubjectRelation::Source` and `SubjectRelation::Other` when all sub-clauses
/// are supported by `lower_enter_branch`.
fn lower_enter_any_disjunction(
    schema_version: u16,
    source: SourceRoster,
    condition: &Value,
    aggregate: bool,
    limit: Option<UsageLimit>,
    allow_public_intervening: bool,
) -> LoweringResult<Option<Vec<PermanentEnterBranch>>> {
    let Some(clauses) = flatten_all(condition) else {
        return Ok(None);
    };
    let mut or_index: Option<usize> = None;
    let mut or_branches: Option<&[Value]> = None;
    for (idx, clause) in clauses.iter().enumerate() {
        if let Some(branches) = extract_or_branches(clause) {
            if or_index.is_some() {
                // Multiple disjunctions are not handled here.
                return Ok(None);
            }
            or_index = Some(idx);
            or_branches = Some(branches);
        }
    }
    let (Some(or_idx), Some(raw_branches)) = (or_index, or_branches) else {
        return Ok(None);
    };
    if raw_branches.len() != 2 {
        return Ok(None);
    }
    if clauses.iter().enumerate().any(|(idx, clause)| {
        idx != or_idx && clause.get("field").and_then(Value::as_str) == Some("card")
    }) {
        return Ok(None);
    }

    let mut lowered = Vec::with_capacity(2);
    for branch in raw_branches {
        let synthetic = if clauses.len() == 1 {
            branch.clone()
        } else {
            let mut combined = Vec::with_capacity(clauses.len());
            for (idx, clause) in clauses.iter().enumerate() {
                if idx != or_idx {
                    combined.push((*clause).clone());
                }
            }
            combined.push(branch.clone());
            serde_json::json!({ "all": combined })
        };
        let Some(parsed) = lower_enter_branch(
            schema_version,
            source,
            &synthetic,
            aggregate,
            limit,
            allow_public_intervening,
        )?
        else {
            return Ok(None);
        };
        lowered.push(parsed);
    }

    // Only emit dual subscriptions for self-or-other disjunctions, and normalize
    // `(Source, Any)` / `(Any, Source)` to `(Source, Other)` with `exclude_source`
    // so self never double-triggers.
    if let [
        PermanentEnterBranch::Ready(first),
        PermanentEnterBranch::Ready(second),
    ] = lowered.as_mut_slice()
    {
        let pair = match (&first.timing, &second.timing) {
            (
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: s1,
                    ..
                },
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: s2,
                    ..
                },
            ) => Some((*s1, *s2)),
            _ => None,
        };
        match pair {
            Some((SubjectRelation::Source, SubjectRelation::Other))
            | Some((SubjectRelation::Other, SubjectRelation::Source)) => Ok(Some(lowered)),
            Some((SubjectRelation::Source, SubjectRelation::Any)) => {
                if let Timing::Zone {
                    subject, predicate, ..
                } = &mut second.timing
                {
                    *subject = SubjectRelation::Other;
                    predicate.exclude_source = true;
                }
                second
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                Ok(Some(lowered))
            }
            Some((SubjectRelation::Any, SubjectRelation::Source)) => {
                if let Timing::Zone {
                    subject, predicate, ..
                } = &mut first.timing
                {
                    *subject = SubjectRelation::Other;
                    predicate.exclude_source = true;
                }
                first
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                Ok(Some(lowered))
            }
            _ => Ok(None),
        }
    } else {
        Ok(None)
    }
}

pub(crate) fn is_atom<'a>(node: &'a Value, field: &str, op: &str) -> Option<&'a Value> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) {
        return None;
    }
    if map.get("field")?.as_str()? == field && map.get("op")?.as_str()? == op {
        map.get("value")
    } else {
        None
    }
}

fn parse_color_list_json(value: &Value) -> LoweringResult<Vec<ManaColor>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native("colors must be a JSON array"))?;
    if arr.is_empty() {
        return Err(LoweringError::native("colors array must not be empty"));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let code = item
            .as_str()
            .ok_or_else(|| LoweringError::native("color entry must be a string"))?;
        let color = parse_color(code)?;
        if !out.contains(&color) {
            out.push(color);
        }
    }
    Ok(out)
}

fn parse_enter_predicate_branch(node: &Value) -> LoweringResult<Option<ObjectPredicate>> {
    let Some(clauses) = flatten_all(node) else {
        return Ok(None);
    };
    let mut predicate = battlefield_predicate();
    let mut saw_filter = false;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "types", "contains_any") {
            let parsed = parse_card_type_list(val)?;
            if predicate.types_any.is_empty() {
                predicate.types_any = parsed;
            } else if predicate.types_any.len() == 1 && parsed.len() == 1 {
                let first = predicate.types_any.pop().expect("len checked");
                if !predicate.types_all.contains(&first) {
                    predicate.types_all.push(first);
                }
                if !predicate.types_all.contains(&parsed[0]) {
                    predicate.types_all.push(parsed[0]);
                }
            } else {
                return Ok(None);
            }
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any") {
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "supertypes", "contains_all") {
            if !predicate.supertypes_all.is_empty() {
                return Ok(None);
            }
            predicate.supertypes_all = parse_supertype_list(val)?;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "supertypes", "contains_any") {
            if !predicate.supertypes_all.is_empty() {
                return Ok(None);
            }
            let list = parse_supertype_list(val)?;
            if list.len() != 1 {
                return Ok(None);
            }
            predicate.supertypes_all = list;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "token", "eq") {
            let Some(flag) = val.as_bool() else {
                return Ok(None);
            };
            predicate.token = Some(flag);
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "tapped", "eq") {
            let Some(flag) = val.as_bool() else {
                return Ok(None);
            };
            predicate.tapped = Some(flag);
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "mana_value", "gte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            predicate.mana_value = Some(ManaValueFilter::AtLeast(n));
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "mana_value", "lte") {
            if predicate.mana_value.is_some() {
                return Ok(None);
            }
            let Some(n) = val.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                return Ok(None);
            };
            predicate.mana_value = Some(ManaValueFilter::AtMost(n));
            saw_filter = true;
        } else if let Some(not_inner) = clause
            .as_object()
            .and_then(|m| (m.len() == 1).then(|| m.get("not")).flatten())
        {
            if let Some(val) = is_atom(not_inner, "types", "contains_any") {
                predicate.types_none = parse_card_type_list(val)?;
                saw_filter = true;
            } else if let Some(val) = is_atom(not_inner, "supertypes", "contains_any") {
                if !predicate.supertypes_none.is_empty() {
                    return Ok(None);
                }
                predicate.supertypes_none = parse_supertype_list(val)?;
                saw_filter = true;
            } else if let Some(val) = is_atom(not_inner, "supertypes", "contains_all") {
                if !predicate.supertypes_none.is_empty() {
                    return Ok(None);
                }
                let list = parse_supertype_list(val)?;
                if list.len() != 1 {
                    return Ok(None);
                }
                predicate.supertypes_none = list;
                saw_filter = true;
            } else {
                return Ok(None);
            }
        } else {
            return Ok(None);
        }
    }
    if !saw_filter {
        return Ok(None);
    }
    Ok(Some(predicate))
}

pub(crate) fn is_source_controller(value: &Value) -> bool {
    matches!(
        value.as_str(),
        Some("$source.controller") | Some("$controller")
    )
}

pub(crate) fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

pub(crate) fn condition_opt(ability: &AbilityIR) -> Option<&Value> {
    non_null_opt(&ability.event_condition)
}

pub(crate) fn flatten_all(node: &Value) -> Option<Vec<&Value>> {
    let mut out = Vec::new();
    flatten_all_inner(node, 8, &mut out).then_some(out)
}

fn flatten_all_inner<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    let children_opt = if map.len() == 1 && map.contains_key("all") {
        Some(map.get("all"))
    } else if has_exact_keys(map, &["conditions", "op"])
        && map.get("op").and_then(Value::as_str) == Some("and")
    {
        Some(map.get("conditions"))
    } else {
        None
    };
    if let Some(all_val) = children_opt {
        if depth == 0 {
            return false;
        }
        let Some(children) = all_val.and_then(Value::as_array) else {
            return false;
        };
        if children.is_empty() {
            return false;
        }
        return children
            .iter()
            .all(|child| flatten_all_inner(child, depth - 1, out));
    }
    out.push(node);
    true
}


// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use _np_rules_native::game::events::BecameTargetSubject as RuntimeBecameTargetSubject;
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, zone: &str, condition: Value) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: zone.to_string(),
            event_condition: Some(condition),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn multi_event_became_target_branch_lowers_to_subscriptions() {
        let multi = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}},
                {"event": "object.became_target", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "stack_controller", "op": "ne", "value": "$source.controller"}
                ]}}
            ]}),
        );
        let kind = lower_permanent_enter_hook(6, &multi)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subs),
            } => {
                assert_eq!(subs.len(), 2);
                assert_eq!(
                    subs[1].timing,
                    Timing::BecameTarget {
                        subject: RuntimeBecameTargetSubject::Source,
                        stack_controller: PlayerRelation::Opponent,
                        stack_kinds: Vec::new(),
                        first_time_each_turn: false,
                    }
                );
            }
            other => panic!("expected TriggerEvent::Subscriptions(2), got {other:?}"),
        }
    }

    #[test]
    fn kozilek_and_ulamog_enter_graveyard_lower_to_enter_graveyard_timing() {
        let titan = make_ability(
            "object.enter_graveyard",
            "graveyard",
            json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "owner", "op": "eq", "value": "$source.owner"}
            ]}),
        );
        let spec = parse_enter_graveyard_spec(6, &titan).expect("Kozilek/Ulamog spec");
        assert_eq!(spec.from, EnterGraveyardFrom::Anywhere);
        assert!(spec.identity_pinned);
        assert!(spec.owner_matches_source);
        match lower_enter_graveyard_hook(6, &titan)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Graveyard);
                assert!(matches!(
                    sub.timing,
                    Timing::Zone {
                        transition: ZoneTiming::EnterGraveyard,
                        subject: SubjectRelation::Source,
                        token: Some(false),
                        ref predicate,
                        ..
                    } if predicate.zones == vec![Zone::Graveyard]
                        && predicate.owner == Some(SeatRelation::SourceOwner)
                ));
            }
            other => panic!("expected EnterGraveyard subscription, got {other:?}"),
        }

        let from_lib = make_ability(
            "object.enter_graveyard",
            "graveyard",
            json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "owner", "op": "eq", "value": "$source.owner"},
                {"field": "from", "op": "eq", "value": "library"}
            ]}),
        );
        let lspec = parse_enter_graveyard_spec(6, &from_lib).expect("from-library spec");
        assert_eq!(lspec.from, EnterGraveyardFrom::Library);
        match lower_enter_graveyard_hook(6, &from_lib)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert!(matches!(
                    sub.timing,
                    Timing::ZoneFiltered {
                        transition: ZoneTiming::EnterGraveyard,
                        from_zone: Some(Zone::Library),
                        ..
                    }
                ));
            }
            other => panic!("expected ZoneFiltered EnterGraveyard, got {other:?}"),
        }
    }

    #[test]
    fn graveyard_transition_hook_lowers_iconic_cards_and_fails_closed() {
        // Vulturous Zombie / The Haunt of Hightower
        let vulturous = make_ability(
            "card.enter_graveyard",
            "battlefield",
            json!({"all": [
                {"field": "token", "op": "eq", "value": false},
                {"field": "owner", "op": "ne", "value": "$source.controller"}
            ]}),
        );
        match lower_graveyard_transition_hook(6, &vulturous)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert!(matches!(
                    sub.timing,
                    Timing::Zone {
                        transition: ZoneTiming::EnterGraveyard,
                        token: Some(false),
                        ref predicate,
                        ..
                    } if predicate.owner == Some(SeatRelation::Opponent)
                ));
            }
            other => panic!("expected Vulturous Zombie subscription, got {other:?}"),
        }

        // Bloodchief Ascension (intervening source counter >= 3)
        let bloodchief = make_ability(
            "card.enter_graveyard",
            "battlefield",
            json!({"all": [
                {"all": [
                    {"field": "token", "op": "eq", "value": false},
                    {"field": "owner", "op": "ne", "value": "$source.controller"}
                ]},
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "kind": "source_counter_at_least",
                        "schema_version": 1,
                        "counter_name": "quest",
                        "amount": 3
                    }
                }
            ]}),
        );
        match lower_graveyard_transition_hook(6, &bloodchief)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(
                    sub.intervening,
                    Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "quest".to_string(),
                        minimum: 3,
                    })
                );
            }
            other => panic!("expected Bloodchief Ascension subscription, got {other:?}"),
        }

        // Sidisi, Brood Tyrant
        let sidisi = make_ability(
            "card.library_creature_graveyard_arrival.v1",
            "battlefield",
            json!({"field": "owner", "op": "eq", "value": "$source.controller"}),
        );
        match lower_graveyard_transition_hook(6, &sidisi)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::OneOrMore);
                assert!(matches!(
                    sub.timing,
                    Timing::ZoneFiltered {
                        transition: ZoneTiming::EnterGraveyard,
                        from_zone: Some(Zone::Library),
                        ref predicate,
                        ..
                    } if predicate.owner == Some(SeatRelation::ContextController)
                        && predicate.types_all == vec![CardType::Creature]
                ));
            }
            other => panic!("expected Sidisi subscription, got {other:?}"),
        }

        // The Gitrog Monster
        let gitrog = make_ability(
            "card.owned_land_graveyard_arrival.v1",
            "battlefield",
            json!({"field": "owner", "op": "eq", "value": "$source.controller"}),
        );
        assert!(lower_graveyard_transition_hook(6, &gitrog)
            .expect("ok")
            .is_some());

        // Crawling Sensation (first_owned_land_batch fails closed)
        let crawling = make_ability(
            "card.owned_land_graveyard_arrival.v1",
            "battlefield",
            json!({"all": [
                {"field": "owner", "op": "eq", "value": "$source.controller"},
                {"field": "first_owned_land_batch", "op": "eq", "value": true}
            ]}),
        );
        assert_eq!(lower_graveyard_transition_hook(6, &crawling).expect("ok"), None);

        // Syr Konrad, the Grim (3-branch multi-event)
        let konrad = make_ability(
            "card.leave_graveyard.lookback.v1",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "card.leave_graveyard.lookback.v1", "condition": {"all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]}
                ]}},
                {"event": "creature.dies", "condition": {
                    "field": "card", "op": "ne", "value": "$source.ref"
                }},
                {"event": "card.enter_graveyard", "condition": {"all": [
                    {"field": "from", "op": "ne", "value": "battlefield"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]}
                ]}}
            ]}),
        );
        match lower_graveyard_transition_hook(6, &konrad)
            .expect("ok")
            .expect("lowered")
        {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subs),
            } => {
                assert_eq!(subs.len(), 3);
                assert!(matches!(subs[0].timing, Timing::LeaveGraveyard { .. }));
                assert!(matches!(
                    subs[1].timing,
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        ..
                    }
                ));
                assert!(matches!(
                    subs[2].timing,
                    Timing::ZoneFiltered {
                        transition: ZoneTiming::EnterGraveyard,
                        exclude_from_zone: Some(Zone::Battlefield),
                        ..
                    }
                ));
            }
            other => panic!("expected Syr Konrad Subscriptions(3), got {other:?}"),
        }

        // Rakshasa Vizier batches only moves from the controller's graveyard into exile.
        let mut vizier = make_ability(
            "card_put_into_exile_from_graveyard",
            "battlefield",
            Value::Null,
        );
        vizier.effects = vec![json!({
            "op": "rakshasa_vizier_graveyard_exile_growth", "player": "$controller", "version": 1,
        })];
        assert_eq!(lower_graveyard_transition_hook(6, &vizier).unwrap(), None);
        vizier.capability_dependencies.push("trigger.graveyard_to_exile_batch_plus_one_counters".into());
        let Some(_np_rules_native::game::artifacts::AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        }) = lower_graveyard_transition_hook(6, &vizier).unwrap()
        else { panic!("expected the authorized exile cohort") };
        assert_eq!(sub.cardinality, Cardinality::OneOrMore);
        assert_eq!(sub.source, SourceRoster::Battlefield);
        assert!(matches!(sub.timing, Timing::LeaveGraveyard {
            owner: PlayerRelation::Controller,
            destination: Some(Zone::Exile),
            active_player_only: false,
            predicate,
        } if predicate == graveyard_predicate()));
        vizier.event_condition = Some(json!({"field": "destination", "op": "eq", "value": "hand"}));
        assert_eq!(lower_graveyard_transition_hook(6, &vizier).unwrap(), None);
        vizier.event_condition = None;
        vizier.active_zone = "graveyard".into();
        assert_eq!(lower_graveyard_transition_hook(6, &vizier).unwrap(), None);

        // Nihilith (active_zone == "exile") stays closed.
        let nihilith = make_ability(
            "card.enter_graveyard",
            "exile",
            json!({"field": "suspended_time_intervening", "op": "eq", "value": "owner"}),
        );
        assert_eq!(lower_graveyard_transition_hook(6, &nihilith).expect("ok"), None);
    }

    #[test]
    fn optimistic_scavenger_lowers_enter_and_room_fully_unlocked() {
        let scavenger = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]}
                ]}},
                {"event": "room.fully_unlocked", "condition": {
                    "field": "actor", "op": "eq", "value": "$source.controller"
                }}
            ]}),
        );
        let outcome = lower_permanent_enter(6, &scavenger)
            .expect("ok")
            .expect("matched");
        match outcome {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                assert_eq!(
                    subs[1].timing,
                    Timing::RoomFullyUnlocked {
                        actor: PlayerRelation::Controller
                    }
                );
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn controlled_face_down_entry_requires_exact_clauses_and_version() {
        let face_down = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "entering_face_down", "op": "eq", "value": true},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature"]}
            ]}),
        );
        assert!(matches!(lower_permanent_enter_hook(6, &face_down).unwrap(),
            Some(_np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::FaceDownEntry { predicate }, ..
                })
            }) if predicate.types_any == [CardType::Creature]));
        assert!(lower_permanent_enter_hook(5, &face_down).unwrap().is_none());

        let mut malformed = face_down.clone();
        let condition = malformed.event_condition.as_mut().unwrap();
        condition["all"].as_array_mut().unwrap().push(json!({
            "field":"entering_face_down", "op":"eq", "value":true
        }));
        assert!(lower_permanent_enter_hook(6, &malformed).unwrap().is_none());
    }

    #[test]
    fn kindred_discovery_reports_chosen_creature_type_on_both_branches() {
        let kindred = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "source_annotation.chosen_creature_type", "op": "in", "value": "$context.subtypes"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]}},
                {"event": "creature.attacks", "condition": {"all": [
                    {"field": "source_annotation.chosen_creature_type", "op": "in", "value": "$context.attacker_characteristics_subtypes"},
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1}
                ]}}
            ]}),
        );
        let outcome = lower_permanent_enter(6, &kindred)
            .expect("ok")
            .expect("matched");
        match outcome {
            PermanentEnterOutcome::NeedsRuntimeVariant {
                ready_subscriptions,
                blockers,
                diagnostic,
            } => {
                assert!(ready_subscriptions.is_empty());
                assert_eq!(blockers.len(), 2);
                assert!(diagnostic.contains("source_annotation.chosen_creature_type"));
            }
            other => panic!("expected NeedsRuntimeVariant, got {other:?}"),
        }
    }

    #[test]
    fn multi_event_unclosed_subscriptions_are_rejected() {
        let multi = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}},
                {"event": "permanent.turned_face_up", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}},
                {"event": "permanent.sacrificed", "condition": {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["artifact"]}
                ]}},
                {"event": "step.begin", "condition": {"all": [
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {"field": "player", "op": "eq", "value": "$source.controller"}
                ]}},
                {"event": "spell.cast", "condition": {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant"]}
                ]}}
            ]}),
        );
        let kind = lower_permanent_enter_hook(6, &multi)
            .expect("ok")
            .expect("all 5 subscription stages are now closed in TriggerEvent::Subscriptions");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subs),
            } => assert_eq!(subs.len(), 5),
            other => panic!("expected TriggerEvent::Subscriptions(5), got {other:?}"),
        }
    }

    #[test]
    fn multi_event_closed_subscriptions_reuse_existing_timing() {
        let multi = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}},
                {"event": "creature.attacks", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}}
            ]}),
        );
        let kind = lower_permanent_enter_hook(6, &multi)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subs),
            } => assert_eq!(subs.len(), 2),
            other => panic!("expected TriggerEvent::Subscriptions(2), got {other:?}"),
        }
    }

    #[test]
    fn rejects_controller_source_owner_conflation() {
        let ab = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.owner"},
                {"field": "types", "op": "contains_any", "value": ["creature"]}
            ]}),
        );
        assert!(lower_permanent_enter_hook(6, &ab).expect("ok").is_none());
    }

    #[test]
    fn rejects_multiple_mana_value_bounds() {
        let range = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "gte", "value": 2},
                {"field": "mana_value", "op": "lte", "value": 5}
            ]}),
        );
        assert!(lower_permanent_enter_hook(6, &range).expect("ok").is_none());

        let dup = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "lte", "value": 3},
                {"field": "mana_value", "op": "lte", "value": 6}
            ]}),
        );
        assert!(lower_permanent_enter_hook(6, &dup).expect("ok").is_none());
    }

    #[test]
    fn rejects_creature_attacks_with_types_any() {
        let ab = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"}
                ]}},
                {"event": "creature.attacks", "condition": {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]}
                ]}}
            ]}),
        );
        assert!(lower_permanent_enter_hook(6, &ab).expect("ok").is_none());
    }

    #[test]
    fn graveyard_source_permanent_enter_fails_closed_until_zone_timing_allows_graveyard() {
        let dragon_fangs = make_ability(
            "permanent.enter",
            "graveyard",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "gte", "value": 6}
            ]}),
        );
        // `events/subscriptions.rs` allows `SourceRoster::Graveyard` on
        // `ZoneTiming::Enter`, so graveyard-source `permanent.enter` lowers.
        let kind = lower_permanent_enter_hook(6, &dragon_fangs)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Graveyard);
                match sub.timing {
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject,
                        predicate,
                        ..
                    } => {
                        assert_eq!(subject, SubjectRelation::Any);
                        assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                        assert_eq!(predicate.types_any, vec![CardType::Creature]);
                        assert_eq!(predicate.mana_value, Some(ManaValueFilter::AtLeast(6)));
                    }
                    other => panic!("expected Timing::Zone(Enter), got {other:?}"),
                }
            }
            other => panic!("expected Triggered(Subscription), got {other:?}"),
        }
    }

    #[test]
    fn denry_klin_conditions_and_envelope_lowers_permanent_enter() {
        let denry = make_ability(
            "permanent.enter",
            "battlefield",
            json!({
                "op": "and",
                "conditions": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]}
                ]
            }),
        );
        let outcome = lower_permanent_enter(6, &denry)
            .expect("ok")
            .expect("lowered");
        match outcome {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscription(sub)) => match sub.timing {
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject,
                    predicate,
                    ..
                } => {
                    assert_eq!(subject, SubjectRelation::Other);
                    assert!(predicate.exclude_source);
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                    assert_eq!(predicate.types_any, vec![CardType::Creature]);
                }
                other => panic!("expected Timing::Zone(Enter), got {other:?}"),
            },
            other => panic!("expected Ready(Subscription), got {other:?}"),
        }
    }

    #[test]
    fn any_self_or_other_disjunction_emits_dual_subscriptions() {
        let cond = json!({"all": [
            {"any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]}
                ]}
            ]}
        ]});
        let branches = lower_enter_any_disjunction(
            6,
            SourceRoster::Battlefield,
            &cond,
            false,
            None,
            false,
        )
            .expect("ok")
            .expect("dual branches");
        assert_eq!(branches.len(), 2);
        match (&branches[0], &branches[1]) {
            (PermanentEnterBranch::Ready(s1), PermanentEnterBranch::Ready(s2)) => {
                match (&s1.timing, &s2.timing) {
                    (
                        Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        },
                        Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Other,
                            predicate,
                            ..
                        },
                    ) => {
                        assert!(predicate.exclude_source);
                        assert_eq!(predicate.types_any, vec![CardType::Creature]);
                    }
                    other => panic!("expected (Source, Other) dual zone timings, got {other:?}"),
                }
            }
            other => panic!("expected two Ready branches, got {other:?}"),
        }

        // `TriggerEvent::is_closed` allows distinct Source/Other ZoneTiming::Enter entries.
        let ab = make_ability("permanent.enter", "battlefield", cond);
        assert!(lower_permanent_enter(6, &ab).expect("ok").is_some());
    }

    #[test]
    fn supertypes_all_and_none_wire_and_entered_tapped_fails_closed() {
        let sup = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "supertypes", "op": "contains_any", "value": ["Snow"]},
                {"not": {"field": "supertypes", "op": "contains_any", "value": ["Basic", "World"]}}
            ]}),
        );
        let outcome = lower_permanent_enter(6, &sup)
            .expect("ok")
            .expect("lowered");
        match outcome {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscription(sub)) => match sub.timing {
                Timing::Zone { predicate, .. } => {
                    assert_eq!(predicate.supertypes_all, vec!["snow".to_string()]);
                    assert_eq!(
                        predicate.supertypes_none,
                        vec!["basic".to_string(), "world".to_string()]
                    );
                }
                other => panic!("expected Timing::Zone, got {other:?}"),
            },
            other => panic!("expected Ready(Subscription), got {other:?}"),
        }

        // Multi-element `supertypes contains_any` cannot be represented losslessly
        // because `ObjectPredicate` has no `supertypes_any` field.
        let multi_any = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "supertypes", "op": "contains_any", "value": ["legendary", "snow"]}
            ]}),
        );
        assert!(lower_permanent_enter(6, &multi_any).expect("ok").is_none());

        // `entered_tapped` is not backed by `ZoneDetails` or `ObjectPredicate`.
        let entered_tapped = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "entered_tapped", "op": "eq", "value": true}
            ]}),
        );
        assert!(
            lower_permanent_enter(6, &entered_tapped)
                .expect("ok")
                .is_none()
        );
    }

    #[test]
    fn hydra_assault_robot_and_canoptek_spyder_lower_any_of() {
        let hydra = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"any": [
                    {"field": "subtypes", "op": "contains_any", "value": ["villain"]},
                    {"field": "types", "op": "contains_any", "value": ["artifact"]}
                ]}
            ]}),
        );
        match lower_permanent_enter(6, &hydra).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscription(sub)) => match sub.timing {
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate,
                    ..
                } => {
                    assert!(predicate.exclude_source);
                    assert_eq!(predicate.any_of.len(), 2);
                    assert_eq!(predicate.any_of[0].subtypes_any, vec!["villain"]);
                    assert_eq!(predicate.any_of[1].types_any, vec![CardType::Artifact]);
                }
                other => panic!("expected Timing::Zone(Enter), got {other:?}"),
            },
            other => panic!("expected Ready(Subscription), got {other:?}"),
        }

        let spyder = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "token", "op": "eq", "value": false},
                {"any": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["artifact"]},
                        {"field": "types", "op": "contains_any", "value": ["creature"]}
                    ]},
                    {"field": "subtypes", "op": "contains_any", "value": ["vehicle"]}
                ]}
            ]}),
        );
        match lower_permanent_enter(6, &spyder).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscription(sub)) => match sub.timing {
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate,
                    token: Some(false),
                    ..
                } => {
                    assert_eq!(predicate.any_of.len(), 2);
                    assert_eq!(
                        predicate.any_of[0].types_all,
                        vec![CardType::Artifact, CardType::Creature]
                    );
                    assert_eq!(predicate.any_of[1].subtypes_any, vec!["vehicle"]);
                }
                other => panic!("expected Timing::Zone(Enter), got {other:?}"),
            },
            other => panic!("expected Ready(Subscription), got {other:?}"),
        }
    }

    #[test]
    fn arbaaz_mir_lowers_self_or_other_with_nested_any_of() {
        let arbaaz = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "eq", "value": false},
                    {"any": [
                        {"field": "types", "op": "contains_any", "value": ["artifact"]},
                        {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
                        {"field": "subtypes", "op": "contains_any", "value": ["saga"]}
                    ]}
                ]}
            ]}),
        );
        match lower_permanent_enter(6, &arbaaz).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                match &subs[1].timing {
                    Timing::Zone {
                        subject: SubjectRelation::Other,
                        predicate,
                        token: Some(false),
                        ..
                    } => {
                        assert_eq!(predicate.any_of.len(), 3);
                        assert_eq!(predicate.any_of[0].types_any, vec![CardType::Artifact]);
                        assert_eq!(predicate.any_of[1].supertypes_all, vec!["legendary"]);
                        assert_eq!(predicate.any_of[2].subtypes_any, vec!["saga"]);
                    }
                    other => panic!("expected Timing::Zone(Other), got {other:?}"),
                }
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn denry_klin_controller_alias_lowers() {
        let denry = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"op": "and", "conditions": [
                {"field": "controller", "op": "eq", "value": "$controller"}
            ]}),
        );
        match lower_permanent_enter(6, &denry).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscription(sub)) => match sub.timing {
                Timing::Zone { predicate, .. } => {
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                }
                other => panic!("expected Timing::Zone, got {other:?}"),
            },
            other => panic!("expected Ready(Subscription), got {other:?}"),
        }
    }

    #[test]
    fn mindless_conscription_draw_ordinal_lowers() {
        let multi = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {
                    "field": "card", "op": "eq", "value": "$source.ref"
                }},
                {"event": "card.drawn", "condition": {"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "draw_ordinal", "op": "eq", "value": 3}
                ]}}
            ]}),
        );
        match lower_permanent_enter(6, &multi).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                assert_eq!(
                    subs[1].timing,
                    Timing::Draw {
                        player: PlayerRelation::Controller,
                        ordinal: Some(3),
                    }
                );
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn shrine_spell_cast_colors_any_lowers() {
        let shrine = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "step.begin", "condition": {"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"}
                ]}},
                {"event": "spell.cast", "condition": {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "colors", "op": "contains_any", "value": ["R"]}
                ]}}
            ]}),
        );
        match lower_permanent_enter(6, &shrine).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                match &subs[1].timing {
                    Timing::SpellCast { predicate, .. } => {
                        assert_eq!(predicate.controller, ControllerRelation::ContextController);
                        assert_eq!(predicate.colors_any, vec![ManaColor::Red]);
                    }
                    other => panic!("expected Timing::SpellCast, got {other:?}"),
                }
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn w7_020_fear_of_sleep_paralysis_multi_event_any_enter_lowers() {
        let eerie = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["enchantment"]}
                    ]}
                ]}},
                {"event": "room.fully_unlocked", "condition": {
                    "field": "actor", "op": "eq", "value": "$source.controller"
                }}
            ]}),
        );
        match lower_permanent_enter(6, &eerie).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 3);
                assert!(matches!(subs[2].timing, Timing::RoomFullyUnlocked { .. }));
            }
            other => panic!("expected Ready(Subscriptions(3)), got {other:?}"),
        }
    }

    #[test]
    fn w7_020_march_from_the_black_gate_subtype_attacks_lowers() {
        let march = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                {"event": "creature.attacks", "condition": {"all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["army"]}
                ]}}
            ]}),
        );
        match lower_permanent_enter(6, &march).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                match &subs[1].timing {
                    Timing::Attack {
                        subject: AttackSubject::QualifiedControlled { predicate },
                    } => {
                        assert_eq!(predicate.controller, ControllerRelation::ContextController);
                        assert_eq!(predicate.subtypes_any, vec!["army".to_string()]);
                    }
                    other => panic!("expected Attack::QualifiedControlled, got {other:?}"),
                }
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn w7_020_controlled_commander_enter_or_attacks_lowers() {
        let cmdr = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"field": "controlled_commander_entered", "op": "truthy", "value": true}},
                {"event": "creature.attacks", "condition": {"field": "controlled_commander_declared_attack", "op": "truthy", "value": true}}
            ]}),
        );
        match lower_permanent_enter(6, &cmdr).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                match &subs[0].timing {
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate,
                        ..
                    } => {
                        assert_eq!(predicate.controller, ControllerRelation::ContextController);
                        assert_eq!(predicate.commander, Some(true));
                    }
                    other => panic!("expected Zone::Enter commander, got {other:?}"),
                }
                match &subs[1].timing {
                    Timing::Attack {
                        subject: AttackSubject::QualifiedControlled { predicate },
                    } => {
                        assert_eq!(predicate.controller, ControllerRelation::ContextController);
                        assert_eq!(predicate.commander, Some(true));
                    }
                    other => panic!("expected Attack::QualifiedControlled commander, got {other:?}"),
                }
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn w7_020_layla_hassan_subtype_combat_damage_lowers() {
        let layla = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                {"event": "damage.dealt", "condition": {"all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_zone", "op": "eq", "value": "battlefield"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_subtypes", "op": "contains_any", "value": ["assassin"]}
                ]}}
            ]}),
        );
        match lower_permanent_enter(6, &layla).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                assert_eq!(subs[1].cardinality, Cardinality::OneOrMore);
                assert_eq!(
                    subs[1].timing,
                    Timing::ControlledCombatDamageToPlayer {
                        excluded_subtype: None,
                        required_subtype: Some("assassin".to_string()),
                    }
                );
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }
    }

    #[test]
    fn w7_020_public_intervening_enter_and_attacks_lowers_and_valakut_fails_closed() {
        let mut bloodhall = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"event_subscriptions": [
                {"event": "permanent.enter", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "fixed_public_state_condition", "op": "truthy", "value": true,
                     "condition": {"kind": "controller_hand_count_at_most", "amount": 0, "counter_name": null, "schema_version": 1}}
                ]}},
                {"event": "creature.attacks", "condition": {"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "fixed_public_state_condition", "op": "truthy", "value": true,
                     "condition": {"kind": "controller_hand_count_at_most", "amount": 0, "counter_name": null, "schema_version": 1}}
                ]}}
            ]}),
        );
        bloodhall.coverage.push(COVERAGE_INTERVENING.to_string());
        match lower_permanent_enter(6, &bloodhall).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                assert!(matches!(subs[0].intervening, Some(InterveningCondition::Public { .. })));
                assert!(matches!(subs[1].intervening, Some(InterveningCondition::Public { .. })));
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }

        let mut field = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["land"]}
                    ]}
                ]},
                {"field": "fixed_public_state_condition", "op": "truthy", "value": true,
                 "condition": {
                     "kind": "query_count_at_least", "amount": 7, "counter_name": null, "predicate": null, "schema_version": 2,
                     "quantity": {
                         "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
                         "mana_colors": [], "multiplier": 1, "offset": 0, "reduction": "distinct_public_names",
                         "schema_version": 2, "scope": "controller_zone",
                         "query": {"zones": ["battlefield"], "types_all": ["land"]}
                     }
                 }}
            ]}),
        );
        field.coverage.push(COVERAGE_INTERVENING.to_string());
        match lower_permanent_enter(6, &field).expect("ok").expect("lowered") {
            PermanentEnterOutcome::Ready(TriggerEvent::Subscriptions(subs)) => {
                assert_eq!(subs.len(), 2);
                assert!(subs.iter().all(|s| matches!(s.intervening, Some(InterveningCondition::Public { .. }))));
            }
            other => panic!("expected Ready(Subscriptions(2)), got {other:?}"),
        }

        // Valakut: `exclude_source: true` on non-self entry MUST fail closed until `exclude_entrant` exists.
        let mut valakut = make_ability(
            "permanent.enter",
            "battlefield",
            json!({"all": [
                {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "subtypes", "op": "contains_any", "value": ["mountain"]}
                ]},
                {"field": "fixed_public_state_condition", "op": "truthy", "value": true,
                 "condition": {
                     "kind": "query_count_at_least", "amount": 5, "counter_name": null, "predicate": null, "schema_version": 2,
                     "quantity": {
                         "counter_name": null, "exclude_attached_object": false, "exclude_source": true,
                         "schema_version": 1, "scope": "controller_zone",
                         "query": {"zones": ["battlefield"], "types_all": ["land"], "subtypes_all": ["mountain"]}
                     }
                 }}
            ]}),
        );
        valakut.coverage.push(COVERAGE_INTERVENING.to_string());
        assert!(lower_permanent_enter(6, &valakut).expect("ok").is_none());
    }
}
