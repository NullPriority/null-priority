//! Entry, soulbond, dies, evolve, graveyard-self, discard-self, leave-graveyard, and zone subscriptions.

pub(crate) mod counters;
pub(crate) mod death_dies_combat;
pub(crate) mod death_return;
pub(crate) mod haunt;
mod entry_cast_population;

pub(crate) mod arrivals;
mod chosen_type;
mod attacking_deaths;

pub(crate) mod death;
pub(crate) mod exploit;
pub(crate) mod mutate;
pub(crate) mod permanent_graveyard_attached;
mod controlled_deaths;
pub(super) mod token_creation;
pub(super) mod renown;
mod transforms;
mod land_threshold;
pub(crate) mod entrant_sacrifice;
pub(super) use transforms::{named_source_transform, require_named_transform_producer};
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{CasterScope, InterveningCondition, SourceRoster, SubjectRelation, Timing, UsageLimit, ZoneTiming};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};
use super::super::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;
use super::super::predicates::{parse_color, parse_zone};

use super::common::{all_exact, battlefield_predicate, build_subscription, condition_opt, conjuncts, controller_clause, eligible_shell, exact_i32_value, has_modal_body, is_atom, is_truthy_atom, json_exact_eq, non_null_opt, parse_bool_flag, parse_live_limit, parse_normalized_counter_name, parse_player_relation, source_object_clause};
use super::intervening::{QUERY_CONDITION_KEYS, fixed_public_condition, fixed_source_counter_condition, lower_creature_power_exists, lower_fixed_public_intervening, lower_turn_history_public_fact_intervening, parse_battlefield_count_intervening, parse_source_counter_intervening};
use super::{COVERAGE_BATCH, COVERAGE_ENTRANT_ABSENCE, COVERAGE_FRAGMENT, COVERAGE_GRANTED, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING};
use super::predicates::{PredicateAccumulator, PredicateFields, lower_zone_any_of_clause};

const SOULBOND_COVERAGE: &str = "identity_pinned_soulbond_pairing";

const SOULBOND_CHOICE_OPERATION: &str = "offer_soulbond_pair";

const SOULBOND_SELF_CONDITION: &str = "soulbond_self_entry_available";

const SOULBOND_OTHER_CONDITION: &str = "soulbond_other_entry_available";

const ZONE_EVENTS: &[(&str, ZoneTiming, Option<SubjectRelation>, Option<CardType>)] = &[
    ("permanent.enter", ZoneTiming::Enter, None, None),
    (
        "creature.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Creature),
    ),
    (
        "artifact.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Artifact),
    ),
    (
        "enchantment.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Enchantment),
    ),
    ("creature.dies", ZoneTiming::Dies, None, None),
    (
        "creature.dies.self",
        ZoneTiming::Dies,
        Some(SubjectRelation::Source),
        None,
    ),
    ("permanent.leave", ZoneTiming::Leave, None, None),
    (
        "permanent.leave.self",
        ZoneTiming::Leave,
        Some(SubjectRelation::Source),
        None,
    ),
    (
        "permanent.graveyard",
        ZoneTiming::PutIntoGraveyard,
        None,
        None,
    ),
    (
        "artifact.graveyard",
        ZoneTiming::PutIntoGraveyard,
        None,
        Some(CardType::Artifact),
    ),
    ("land.enter", ZoneTiming::Enter, None, Some(CardType::Land)),
];

fn w8_enter_clauses_lossless(condition: &Value) -> bool {
    let mut saw_mana_value = false;
    for clause in conjuncts(Some(condition)) {
        if is_atom(clause, "controller", "eq").and_then(Value::as_str) == Some("$source.owner") {
            return false;
        }
        if is_atom(clause, "mana_value", "gte").is_some()
            || is_atom(clause, "mana_value", "lte").is_some()
        {
            if saw_mana_value {
                return false;
            }
            saw_mana_value = true;
        }
    }
    true
}

pub(super) fn w8_permanent_enter_is_lossless(ability: &AbilityIR, condition: &Value) -> bool {
    if let Some(map) = condition.as_object()
        && map.len() == 1
        && let Some(entries) = map.get("event_subscriptions").and_then(Value::as_array)
    {
        if !(ability.has_coverage(COVERAGE_MULTI_EVENT) || ability.has_coverage(COVERAGE_FRAGMENT))
        {
            return false;
        }
        return entries.iter().all(|entry| {
            let Some(entry_map) = entry.as_object() else {
                return true;
            };
            let Some(event) = entry_map.get("event").and_then(Value::as_str) else {
                return true;
            };
            let Some(branch_cond) = entry_map.get("condition").filter(|v| !v.is_null()) else {
                return true;
            };
            match event {
                "permanent.enter" => w8_enter_clauses_lossless(branch_cond),
                "creature.attacks" => conjuncts(Some(branch_cond)).into_iter().all(|clause| {
                    let types_val = is_atom(clause, "types", "contains_any")
                        .or_else(|| is_atom(clause, "attacker_characteristics_types", "contains_any"));
                    match types_val {
                        None => true,
                        Some(val) => val
                            .as_array()
                            .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature")),
                    }
                }),
                _ => true,
            }
        });
    }
    w8_enter_clauses_lossless(condition)
}

pub(super) fn lower_permanent_graveyard_self(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger (ZoneTiming::PutIntoGraveyard) requires schema-v6",
        ));
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        false,
        false,
    ) || !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED))
    {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger requires battlefield zone, fragment/granted coverage, effects, and no limit/batch/intervening flags",
        ));
    }
    let intervening = match condition_opt(ability) {
        None => None,
        Some(node) => {
            let Some(map) = node.as_object() else {
                return Err(LoweringError::native(
                    "permanent.graveyard.self condition must be a JSON object",
                ));
            };
            if !has_exact_keys(map, &["field", "op", "counter"])
                || map.get("field").and_then(Value::as_str)
                    != Some("death_return_departed_without_counter")
                || map.get("op").and_then(Value::as_str) != Some("truthy")
            {
                return Err(LoweringError::native(
                    "unsupported permanent.graveyard.self condition contract",
                ));
            }
            let Some(counter) = map
                .get("counter")
                .and_then(Value::as_str)
                .and_then(parse_normalized_counter_name)
            else {
                return Err(LoweringError::native(
                    "permanent.graveyard.self counter guard requires a normalized counter name",
                ));
            };
            Some(InterveningCondition::SourceCounterAbsent { counter })
        }
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::PutIntoGraveyard,
            subject: SubjectRelation::Source,
            predicate: battlefield_predicate(),
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        intervening,
    )
}

pub(super) fn lower_self_card_discarded(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "card.discarded.self trigger (TriggerEvent::SelfCardDiscarded) requires schema-v6",
        ));
    }
    if ability.active_zone != "exile"
        || condition_opt(ability).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || ability.destination.is_some()
        || ability.effects.is_empty()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Err(LoweringError::native(
            "card.discarded.self requires exile active_zone, no condition/limit/cost/target, and non-empty effects",
        ));
    }
    let valid_handlers = match ability.handlers.as_slice() {
        [] => true,
        [handler] => {
            let Some(map) = handler.as_object() else {
                return Err(LoweringError::native(
                    "card.discarded.self handler must be a JSON object",
                ));
            };
            let ok_header = map.get("event").and_then(Value::as_str) == Some("card.discarded.self")
                && map.get("handler_id").and_then(Value::as_str)
                    == Some("casting.madness.fixed-mana-trigger.v1")
                && map.get("schema_version").and_then(exact_i32_value) == Some(1);
            let ok_madness = map
                .get("madness")
                .and_then(Value::as_object)
                .is_some_and(|madness| {
                    madness.get("kind").and_then(Value::as_str) == Some("madness")
                        && madness
                            .get("additional_costs")
                            .is_none_or(|v| v.is_null() || v.as_array().is_some_and(Vec::is_empty))
                });
            ok_header && ok_madness
        }
        _ => false,
    };
    if !valid_handlers {
        return Err(LoweringError::native(
            "card.discarded.self only accepts empty handlers or ordinary fixed-mana Madness handler",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::SelfCardDiscarded,
    })
}

pub(super) fn lower_soulbond_timing(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield"
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || !ability.has_coverage(SOULBOND_COVERAGE)
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || ability.effects.len() != 1
    {
        return Ok(None);
    }
    let (other, expected_condition) = match ability.event.as_str() {
        "permanent.enter.self" => (
            false,
            json!({"all": [{"field": SOULBOND_SELF_CONDITION, "op": "truthy"}]}),
        ),
        "permanent.enter" => (
            true,
            json!({"all": [
                {"field": SOULBOND_OTHER_CONDITION, "op": "truthy"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                controller_clause(),
                {"field": "types", "op": "contains_any", "value": ["creature"]},
            ]}),
        ),
        _ => return Ok(None),
    };
    let expected_effect = json!({
        "op": SOULBOND_CHOICE_OPERATION,
        "player": "$controller",
        "source_ref": "$source",
        "source_identity": "$context.source_logical_object_id",
        "mode": if other { "other_entry" } else { "source_entry" },
        "entered_ref": if other { Value::String("$context.card".to_string()) } else { Value::Null },
        "entered_identity": if other { Value::String("$context.card_object_identity".to_string()) } else { Value::Null },
    });
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if !json_exact_eq(condition, &expected_condition)
        || !json_exact_eq(&ability.effects[0], &expected_effect)
    {
        return Ok(None);
    }
    let timing = Timing::Zone {
        transition: ZoneTiming::Enter,
        subject: if other {
            SubjectRelation::Other
        } else {
            SubjectRelation::Source
        },
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            controller: if other {
                ControllerRelation::ContextController
            } else {
                ControllerRelation::Any
            },
            ..ObjectPredicate::default()
        },
        token: None,
        mana_value_at_most: None,
        equipped: None,
    };
    let intervening = if other {
        InterveningCondition::SoulbondOtherEntry
    } else {
        InterveningCondition::SoulbondOwnEntry
    };
    build_subscription(
        SourceRoster::Battlefield,
        timing,
        false,
        None,
        Some(intervening),
    )
    .map(Some)
}

fn lower_state_qualified_dies(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "creature.dies" {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    let expected = [
        json!({"field": "types", "op": "contains_any", "value": ["creature"]}),
        controller_clause(),
        json!({"field": "permanent_state_version", "op": "eq", "value": 1}),
        json!({"field": "permanent_state_equipped", "op": "eq", "value": true}),
    ];
    if !all_exact(&clauses, &expected) {
        return Ok(None);
    }
    let timing = Timing::Zone {
        transition: ZoneTiming::Dies,
        subject: SubjectRelation::Any,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        token: None,
        mana_value_at_most: None,
        equipped: Some(true),
    };
    build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some)
}

fn entry_comparison(ability: &AbilityIR, node: &Value) -> Option<_np_rules_native::game::events::EntryComparison> {
    use _np_rules_native::game::events::EntryComparison;
    match (ability.event.as_str(), ability.has_coverage(COVERAGE_INTERVENING)) {
        ("creature.enter", true) if ability.has_coverage("cr-603-4-intervening-if-clauses")
            && json_exact_eq(node, &json!({"field":"other_controlled_entrant_power_greater_than_source","op":"truthy"})) => Some(EntryComparison::OtherGreaterPower),
        ("creature.enter", false) if ability.has_coverage("fixed-counter-event-trigger")
            && json_exact_eq(node, &json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"types","op":"contains_any","value":["creature"]},{"field":"power","op":"eq","value":1},{"field":"toughness","op":"eq","value":1}]})) => Some(EntryComparison::ControlledOneOne),
        ("creature.enter", true) if ability.has_coverage("linked-exile-return")
            && json_exact_eq(node, &json!({"field":"other_creatures_on_battlefield_at_least","minimum":2,"op":"eq","value":true})) => Some(EntryComparison::TwoOtherCreatures),
        ("permanent.enter", false) if ability.has_coverage("fixed-typed-event-effect-trigger")
            && json_exact_eq(node, &json!({"any":[{"field":"card","op":"eq","value":"$source.ref"},{"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"types","op":"contains_any","value":["creature"]},{"field":"power","op":"ne","value":null},{"field":"toughness","op":"gt","value":"$context.power"}]}]})) => Some(EntryComparison::SelfOrControlledHigherToughness),
        ("permanent.enter", true) if ability.has_coverage("original-nontoken-entry-not-cast-own-hand")
            && json_exact_eq(node, &json!({"all":[
                {"field":"types","op":"contains_any","value":["creature"]},
                {"field":"token","op":"eq","value":false},
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"entrant_not_cast_by_controller_from_own_hand","op":"eq","value":true}
            ]})) => Some(EntryComparison::ControlledNontokenNotCastFromOwnHand),
        ("permanent.enter", true) if ability.has_coverage("cast_from_nonhand_entry_intervening")
            && json_exact_eq(node, &json!({"all":[{"any":[{"field":"card","op":"eq","value":"$source.ref"},{"all":[{"field":"types","op":"contains_any","value":["creature"]},{"field":"controller","op":"eq","value":"$source.controller"}]}]},{"field":"entrant_cast_by_controller_from_nonhand","op":"eq","value":true}]})) => Some(EntryComparison::SelfOrControlledNonhandCast),
        ("creature.enter", true) if ability.has_coverage("cr-707-copying-objects")
            && json_exact_eq(node, &json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"card","op":"ne","value":"$source.ref"},{"field":"token","op":"eq","value":false},{"field":"noncast_creature_entry_copy","op":"eq","value":true}]})) => Some(EntryComparison::OtherUncastNontoken),
        _ => None,
    }
}

fn lower_evolve_trigger(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "creature.enter"
        || !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED))
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if !is_truthy_atom(condition, "evolve_entered_creature_is_larger", true) {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Other,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        Some(InterveningCondition::EvolveEntrantLarger),
    )
    .map(Some)
}

fn parse_source_entry_cast_clause(
    map: &serde_json::Map<String, Value>,
) -> LoweringResult<InterveningCondition> {
    if let Some(guard) = entry_cast_population::lower(map)? {
        return Ok(guard);
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "field" | "op" | "value" | "origin" | "caster" | "spent_color" | "paid_treasure"
        ) {
            return Err(LoweringError::native(format!(
                "permanent.enter.self source_entry_cast_by_controller has unsupported field `{key}`"
            )));
        }
    }
    if map.get("op").and_then(Value::as_str) != Some("eq") {
        return Err(LoweringError::native(
            "permanent.enter.self source_entry_cast_by_controller requires op == \"eq\"",
        ));
    }
    if map.get("value").and_then(Value::as_bool) != Some(true) {
        return Err(LoweringError::native(
            "permanent.enter.self source_entry_cast_by_controller requires value == true",
        ));
    }
    let origin = match map.get("origin") {
        None => None,
        Some(value) => {
            let zone_str = value.as_str().ok_or_else(|| {
                LoweringError::native(
                    "permanent.enter.self source_entry_cast_by_controller origin must be a string zone",
                )
            })?;
            let zone = parse_zone(zone_str)?;
            if !matches!(
                zone,
                Zone::Library | Zone::Hand | Zone::Graveyard | Zone::Exile | Zone::Command
            ) {
                return Err(LoweringError::native(format!(
                    "permanent.enter.self source_entry_cast_by_controller origin `{zone_str}` must be a castable non-battlefield zone"
                )));
            }
            Some(zone)
        }
    };
    let caster = match map.get("caster") {
        None => CasterScope::Controller,
        Some(value) => match value.as_str() {
            Some("any") => CasterScope::Any,
            Some(other) => {
                return Err(LoweringError::native(format!(
                    "permanent.enter.self source_entry_cast_by_controller has unsupported caster `{other}`"
                )));
            }
            None => {
                return Err(LoweringError::native(
                    "permanent.enter.self source_entry_cast_by_controller caster must be a string",
                ));
            }
        },
    };
    let spent_color = match map.get("spent_color") {
        None => None,
        Some(value) => {
            let color_str = value.as_str().ok_or_else(|| {
                LoweringError::native(
                    "permanent.enter.self source_entry_cast_by_controller spent_color must be a string color",
                )
            })?;
            Some(parse_color(color_str)?)
        }
    };
    let paid_treasure = match map.get("paid_treasure") {
        None => false,
        Some(value) => value.as_bool().ok_or_else(|| {
            LoweringError::native(
                "permanent.enter.self source_entry_cast_by_controller paid_treasure must be a bool",
            )
        })?,
    };
    Ok(InterveningCondition::SourceEntryCast {
        origin,
        caster,
        spent_color,
        paid_treasure,
    })
}

fn parse_declared_cast_cost_instances_clause(
    map: &serde_json::Map<String, Value>,
) -> LoweringResult<InterveningCondition> {
    for key in map.keys() {
        if !matches!(key.as_str(), "field" | "op" | "value") {
            return Err(LoweringError::native(format!(
                "permanent.enter.self declared_cast_cost_instances has unsupported field `{key}`"
            )));
        }
    }
    if map.get("op").and_then(Value::as_str) != Some("contains_any") {
        return Err(LoweringError::native(
            "permanent.enter.self declared_cast_cost_instances requires op == \"contains_any\"",
        ));
    }
    let arr = map
        .get("value")
        .and_then(Value::as_array)
        .filter(|a| !a.is_empty())
        .ok_or_else(|| {
            LoweringError::native(
                "permanent.enter.self declared_cast_cost_instances requires a non-empty array value",
            )
        })?;
    let mut instance_ids = Vec::with_capacity(arr.len());
    for item in arr {
        let id = item.as_str().ok_or_else(|| {
            LoweringError::native(
                "permanent.enter.self declared_cast_cost_instances entries must be strings",
            )
        })?;
        if !super::super::cast_permissions::is_valid_instance_id(id) {
            return Err(LoweringError::native(format!(
                "permanent.enter.self declared_cast_cost_instances invalid instance_id: {id:?}"
            )));
        }
        if instance_ids.iter().any(|existing: &String| existing == id) {
            return Err(LoweringError::native(format!(
                "permanent.enter.self declared_cast_cost_instances duplicate instance_id: {id:?}"
            )));
        }
        instance_ids.push(id.to_string());
    }
    Ok(InterveningCondition::SourceEntryDeclaredCastCost { instance_ids })
}

pub(super) fn lower_entry_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        true,
        false,
    ) {
        return Ok(None);
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if let Some(kind) = entrant_sacrifice::lower(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = land_threshold::lower(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if ability.event == "permanent.enter.self"
        && let Some(condition) = condition_opt(ability)
    {
        // Only the complete tagged self-entry condition binds an immutable
        // arrival receipt. In particular, never discard a sibling clause.
        let guard = if schema_version >= 6
            && !has_targets
            && ability.has_coverage(COVERAGE_FRAGMENT)
            && ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_coverage("ravenous_entry_x")
            && ability.has_coverage("ravenous")
            && !ability.has_coverage(COVERAGE_MULTI_EVENT)
            && ability.has_capability("keyword.ravenous.entry_x_and_draw")
            && json_exact_eq(condition, &json!({"field":"ravenous_entry_x_at_least","op":"eq","value":true}))
            && ability.effects.as_slice() == [json!({"op":"draw","count":1,"player":"$controller","private":true})]
        {
            Some(InterveningCondition::RavenousEntry)
        } else if schema_version >= 6
            && ability.has_coverage(COVERAGE_FRAGMENT)
            && ability.has_coverage("fixed-typed-event-effect-trigger")
            && !ability.has_coverage(COVERAGE_MULTI_EVENT)
            && !ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_capability("counter.producer.tribute_entry")
            && json_exact_eq(condition, &json!({"field":"tribute_unpaid","op":"contains_any","value":["tribute"]}))
        {
            Some(InterveningCondition::TributeUnpaid)
        } else if schema_version >= 6 && ability.has_coverage(COVERAGE_FRAGMENT)
            && !ability.has_coverage(COVERAGE_MULTI_EVENT) && !ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_coverage("paid-alternative-cast-results")
            && ability.has_capability("casting.fact.fixed_alternative_paid")
            && json_exact_eq(condition, &json!({"field":"paid_alternative_cast_method","op":"eq","value":"surge"}))
        {
            Some(InterveningCondition::SourceSurgePaid)
        } else if schema_version >= 6 && !has_targets && ability.has_coverage(COVERAGE_FRAGMENT)
            && !ability.has_coverage(COVERAGE_MULTI_EVENT) && !ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_coverage("gift") && ability.has_capability("casting.additional_cost.gift_card_spell")
            && ability.has_capability("token.creation.fixed_definition")
            && json_exact_eq(condition, &json!({"field":"gift_cost_paid","op":"truthy","value":true}))
            && matches!(ability.effects.as_slice(), [effect] if effect.get("controller").and_then(Value::as_str)
                == Some("$gift_recipient") && effect.get("op").and_then(Value::as_str) == Some("create_token"))
        {
            Some(InterveningCondition::SourceGiftPromised)
        } else if schema_version >= 6 && has_targets && ability.has_coverage(COVERAGE_FRAGMENT)
            && !ability.has_coverage(COVERAGE_MULTI_EVENT) && !ability.has_coverage(COVERAGE_INTERVENING)
            && ability.has_coverage("madness") && ability.has_capability("casting.madness.fixed_mana")
            && ability.has_capability("trigger.condition.source_entry_cast")
            && json_exact_eq(condition, &json!({"field":"madness_cost_paid_entry","op":"eq","value":true}))
            && matches!(ability.effects.as_slice(), [effect] if effect.get("op").and_then(Value::as_str)
                == Some("etb_if_madness_paid_return_gy"))
        {
            Some(InterveningCondition::SourceMadnessPaid)
        } else {
            None
        };
        if let Some(guard) = guard {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                false,
                None,
                Some(guard),
            )
            .map(Some);
        }
        if schema_version >= 6 && !has_targets && ability.has_coverage(COVERAGE_FRAGMENT)
            && ability.has_coverage(COVERAGE_INTERVENING) && !ability.has_coverage(COVERAGE_MULTI_EVENT)
            && all_exact(&conjuncts(Some(condition)), &[
                controller_clause(), json!({"field":"own_main_phase_for_combat","op":"eq","value":true}),
            ])
            && ability.effects.as_slice() == [json!({"op":"delayed_trigger","fixed_combats_after_main":4})]
        {
            return build_subscription(SourceRoster::Battlefield, Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: battlefield_predicate(), token: None, mana_value_at_most: None, equipped: None,
            }, false, None, Some(InterveningCondition::ControllerOwnMainPhase)).map(Some);
        }
        let mut source_entry_cast: Option<InterveningCondition> = None;
        let mut source_entry_declared_cost: Option<InterveningCondition> = None;
        let mut has_other_clause = false;
        let mut seen_self_ref = false;
        for clause in conjuncts(Some(condition)) {
            if json_exact_eq(clause, &source_object_clause()) && !seen_self_ref {
                seen_self_ref = true;
                continue;
            }
            let Some(map) = clause.as_object() else {
                has_other_clause = true;
                continue;
            };
            match map.get("field").and_then(Value::as_str) {
                Some("source_entry_cast_by_controller") => {
                    if schema_version < 6 {
                        return Err(LoweringError::native(
                            "permanent.enter.self source_entry_cast_by_controller requires schema_version >= 6",
                        ));
                    }
                    if source_entry_cast.is_some() {
                        return Err(LoweringError::native(
                            "permanent.enter.self duplicate source_entry_cast_by_controller condition",
                        ));
                    }
                    source_entry_cast = Some(parse_source_entry_cast_clause(map)?);
                }
                Some("declared_cast_cost_instances") => {
                    if schema_version < 6 {
                        return Err(LoweringError::native(
                            "permanent.enter.self declared_cast_cost_instances requires schema_version >= 6",
                        ));
                    }
                    if source_entry_declared_cost.is_some() {
                        return Err(LoweringError::native(
                            "permanent.enter.self duplicate declared_cast_cost_instances condition",
                        ));
                    }
                    source_entry_declared_cost = Some(parse_declared_cast_cost_instances_clause(map)?);
                }
                Some("ravenous_entry_x_at_least") => {
                    return Err(LoweringError::native(
                        "permanent.enter.self ravenous_entry_x_at_least requires the exact ravenous entry-X draw and coverage",
                    ));
                }
                Some("tribute_unpaid") => {
                    return Err(LoweringError::native(
                        "permanent.enter.self tribute_unpaid requires the exact tribute link and entry-choice coverage",
                    ));
                }
                Some("gift_cost_paid") => {
                    return Err(LoweringError::native(
                        "permanent.enter.self gift_cost_paid requires a gift entry-choice intervening condition variant",
                    ));
                }
                Some("paid_alternative_cast_method")
                    if map.get("op").and_then(Value::as_str) == Some("eq")
                        && map.get("value").and_then(Value::as_str) == Some("surge") =>
                {
                    return Err(LoweringError::native(
                        "permanent.enter.self paid_alternative_cast_method=surge requires a surge entry-cast intervening condition variant",
                    ));
                }
                _ => {
                    has_other_clause = true;
                }
            }
        }
        if source_entry_cast.is_some() && source_entry_declared_cost.is_some() {
            return Err(LoweringError::native(
                "permanent.enter.self cannot combine source_entry_cast_by_controller with declared_cast_cost_instances",
            ));
        }
        if let Some(guard) = source_entry_cast {
            if has_other_clause {
                return Err(LoweringError::native(
                    "permanent.enter.self source_entry_cast_by_controller cannot be combined with unsupported condition clauses",
                ));
            }
            let timing = Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            return build_subscription(SourceRoster::Battlefield, timing, false, None, Some(guard))
                .map(Some);
        }
        if let Some(guard) = source_entry_declared_cost {
            if has_other_clause {
                return Err(LoweringError::native(
                    "permanent.enter.self declared_cast_cost_instances cannot be combined with unsupported condition clauses",
                ));
            }
            let timing = Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            return build_subscription(SourceRoster::Battlefield, timing, false, None, Some(guard))
                .map(Some);
        }
    }
    // Source graveyard entry (`permanent.enter.self` with `from == "graveyard"`).
    if schema_version >= 6
        && ability.event == "permanent.enter.self"
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && let Some(condition) = condition_opt(ability)
    {
        let mut saw_from_graveyard = false;
        let mut seen_self_ref = false;
        let mut ok = true;
        for clause in conjuncts(Some(condition)) {
            if json_exact_eq(clause, &source_object_clause()) && !seen_self_ref {
                seen_self_ref = true;
            } else if !saw_from_graveyard
                && is_atom(clause, "from", "eq").and_then(Value::as_str) == Some("graveyard")
            {
                saw_from_graveyard = true;
            } else {
                ok = false;
                break;
            }
        }
        if ok && saw_from_graveyard {
            let timing = Timing::ZoneFiltered {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
                from_zone: Some(Zone::Graveyard),
                exclude_from_zone: None,
                to_zones: Vec::new(),
                active_player_only: false,
            };
            return build_subscription(SourceRoster::Battlefield, timing, false, None, None)
                .map(Some);
        }
    }
    if schema_version >= 6 && !has_targets && ability.has_coverage(COVERAGE_FRAGMENT)
        && !ability.has_coverage(COVERAGE_MULTI_EVENT)
        && let Some(condition) = condition_opt(ability)
        && let Some(comparison) = entry_comparison(ability, condition)
    {
        let subscription = comparison.subscription();
        subscription.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }));
    }
    if !has_targets {
        if let Some(kind) = lower_evolve_trigger(ability)? {
            return Ok(Some(kind));
        }
    }
    if !ability.has_coverage(COVERAGE_INTERVENING) {
        if has_targets {
            return Ok(None);
        }
        if schema_version >= 6 && ability.event == "permanent.leave"
            && ability.has_coverage(COVERAGE_FRAGMENT)
            && ability.has_coverage("enchanted-departure-linked-return")
            && !ability.has_coverage(COVERAGE_MULTI_EVENT)
            && all_exact(&conjuncts(condition_opt(ability)), &[
                json!({"field":"attachments","op":"contains_any","value":["$source.ref"]}),
                json!({"any":[{"field":"to","op":"eq","value":"graveyard"},
                    {"field":"to","op":"eq","value":"exile"}]}),
            ])
        {
            return build_subscription(SourceRoster::Battlefield, Timing::ZoneFiltered {
                transition: ZoneTiming::Leave, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    is_source_attached_object: Some(true), ..battlefield_predicate()
                },
                token: None, mana_value_at_most: None, equipped: None, from_zone: None,
                exclude_from_zone: None, to_zones: vec![Zone::Graveyard, Zone::Exile],
                active_player_only: false,
            }, false, None, None).map(Some);
        }
        return lower_state_qualified_dies(ability);
    }
    if schema_version >= 6 && ability.event == "land.enter"
        && !has_targets
        && ability.has_coverage(COVERAGE_FRAGMENT)
        && ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        && !ability.has_coverage(COVERAGE_MULTI_EVENT)
        && ability.effects.as_slice() == [json!({"op":"tempt_with_the_ring","player":"$controller"})]
        && all_exact(&conjuncts(condition_opt(ability)), &[
            controller_clause(),
            json!({
                "field":"fixed_public_state_condition", "op":"truthy", "value":true,
                "condition":{
                    "amount":1, "counter_name":null, "fact":"controller_lacks_ring_bearer",
                    "fact_parameter":null, "kind":"public_fact_at_least", "predicate":null,
                    "quantity":null, "schema_version":4
                }
            }),
        ])
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..battlefield_predicate()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
            false, None,
            Some(InterveningCondition::Public {
                condition: _np_rules_native::game::artifacts::quantity::PublicCondition::ControllerLacksRingBearer,
            }),
        ).map(Some);
    }
    if ability.has_coverage(COVERAGE_ENTRANT_ABSENCE) {
        if has_targets {
            return Ok(None);
        }
        let expected = [
            controller_clause(),
            json!({"field": "token", "op": "eq", "value": false}),
            json!({"field": "entrant_name_absence", "op": "eq", "value": true}),
        ];
        if ability.event != "creature.enter"
            || !all_exact(&conjuncts(condition_opt(ability)), &expected)
        {
            return Err(LoweringError::native(
                "entrant-name condition requires the exact nontoken creature entry",
            ));
        }
        let timing = Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            token: Some(false),
            mana_value_at_most: None,
            equipped: None,
        };
        return build_subscription(
            SourceRoster::Battlefield,
            timing,
            false,
            None,
            Some(InterveningCondition::EntrantNameAbsent),
        )
        .map(Some);
    }
    if schema_version >= 6
        && ability.event == "permanent.enter.self"
        && let Some(condition) = condition_opt(ability)
    {
        let mut saw_no_monarch = false;
        let mut seen_self_ref = false;
        let mut ok = true;
        for clause in conjuncts(Some(condition)) {
            if json_exact_eq(clause, &source_object_clause()) && !seen_self_ref {
                seen_self_ref = true;
            } else if !saw_no_monarch
                && is_atom(clause, "no_current_monarch", "eq").and_then(Value::as_bool)
                    == Some(true)
            {
                saw_no_monarch = true;
            } else {
                ok = false;
                break;
            }
        }
        if ok && saw_no_monarch {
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
                Some(InterveningCondition::Public {
                    condition: _np_rules_native::game::artifacts::quantity::PublicCondition::NoCurrentMonarch,
                }),
            )
            .map(Some);
        }
    }
    if ability.event == "permanent.enter.self"
        && ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        && let Some(condition) = condition_opt(ability)
    {
        let clauses = conjuncts(Some(condition));
        let fpsc_node = match clauses.as_slice() {
            [single] => *single,
            [a, b] if json_exact_eq(a, &source_object_clause()) => *b,
            [a, b] if json_exact_eq(b, &source_object_clause()) => *a,
            _ => condition,
        };
        let guard = if let Some(raw) = fixed_source_counter_condition(fpsc_node) {
            parse_source_counter_intervening(raw)
        } else if let Some(raw) = fixed_public_condition(fpsc_node, QUERY_CONDITION_KEYS) {
            if let Some(guard) = lower_creature_power_exists(raw, schema_version, true)? {
                Some(guard)
            } else if let Some(guard) = parse_battlefield_count_intervening(schema_version, raw)? {
                Some(guard)
            } else {
                lower_fixed_public_intervening(schema_version, fpsc_node)
            }
        } else if let Some(guard) =
            lower_turn_history_public_fact_intervening(schema_version, fpsc_node)
        {
            Some(guard)
        } else {
            lower_fixed_public_intervening(schema_version, fpsc_node)
        };
        if let Some(guard) = guard {
            let timing = Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            return build_subscription(SourceRoster::Battlefield, timing, false, None, Some(guard))
                .map(Some);
        }
    }
    if schema_version >= 6 && ability.event == "land.enter" && !has_targets
        && ability.has_coverage(COVERAGE_FRAGMENT) && !ability.has_coverage(COVERAGE_MULTI_EVENT)
    {
        let clauses = conjuncts(condition_opt(ability));
        for (field, coverage, guard) in [
            ("entry_controller_had_other_land_arrival", "opponent-land-entry-history",
                InterveningCondition::EnteringOpponentHadOtherLand),
            ("entering_controller_has_more_lands", "entering-opponent-land-advantage",
                InterveningCondition::EnteringOpponentHasMoreLands),
        ] {
            if ability.has_coverage(coverage) && all_exact(&clauses, &[
                json!({"field":"controller", "op":"ne", "value":"$source.controller"}),
                json!({"field":field, "op":"eq", "value":true}),
            ]) {
                return build_subscription(SourceRoster::Battlefield, Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::Opponent, types_all: vec![CardType::Land],
                        ..battlefield_predicate()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                }, false, None, Some(guard)).map(Some);
            }
        }
    }
    // Graft / other-entry with SourceCounterAtLeast intervening condition.
    if matches!(ability.event.as_str(), "permanent.enter" | "creature.enter")
        && let Some(condition) = condition_opt(ability)
    {
        let clauses = conjuncts(Some(condition));
        let counter_guards: Vec<(usize, InterveningCondition)> = clauses
            .iter()
            .enumerate()
            .filter_map(|(i, clause)| {
                if let Some(raw) = fixed_source_counter_condition(clause)
                    && let Some(guard @ InterveningCondition::SourceCounterAtLeast { .. }) =
                        parse_source_counter_intervening(raw)
                {
                    return Some((i, guard));
                }
                if is_atom(clause, "source_has_loyalty_counters_for_movement", "eq")
                    .and_then(Value::as_bool)
                    == Some(true)
                {
                    return Some((
                        i,
                        InterveningCondition::SourceCounterAtLeast {
                            counter: "loyalty".to_string(),
                            minimum: 1,
                        },
                    ));
                }
                None
            })
            .collect();
        if let [(idx, guard)] = counter_guards.as_slice() {
            let idx = *idx;
            let guard = guard.clone();
            {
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
                if ability.event == "creature.enter" {
                    acc.predicate.types_all.push(CardType::Creature);
                }
                let mut ok = true;
                for (i, clause) in clauses.iter().enumerate() {
                    if i == idx {
                        continue;
                    }
                    if !acc.apply_clause(clause, &fields, schema_version) {
                        ok = false;
                        break;
                    }
                }
                if ok
                    && matches!(acc.subject, Some(SubjectRelation::Other) | None)
                {
                    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
                    let timing = Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject,
                        predicate: acc.predicate,
                        token: acc.token,
                        mana_value_at_most: acc.mana_value_at_most,
                        equipped: None,
                    };
                    return build_subscription(
                        SourceRoster::Battlefield,
                        timing,
                        false,
                        None,
                        Some(guard),
                    )
                    .map(Some);
                }
            }
        }
    }
    Ok(None)
}

pub(super) fn lower_self_enter_tapped_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if ability.event != "permanent.enter.self"
        || !eligible_shell(
            ability,
            &["battlefield"],
            !allow_modal,
            true,
            false,
            false,
            false,
            false,
        )
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let Some(tapped) = parse_bool_flag(condition, "tapped") else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(tapped),
                ..ObjectPredicate::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        None,
    )
    .map(Some)
}

pub(super) fn lower_leave_graveyard_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "card.leave_graveyard" {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let own_turn_clause =
        json!({"field": "source_controller_is_active_player", "op": "eq", "value": true});
    let mut owner: Option<PlayerRelation> = None;
    let mut active_player_only = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "owner") {
            if owner.is_some() {
                return Ok(None);
            }
            owner = Some(rel);
        } else if json_exact_eq(clause, &own_turn_clause) {
            if active_player_only {
                return Ok(None);
            }
            active_player_only = true;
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
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Graveyard], None);
    for clause in remaining {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    // Preserve exact batch semantics; Subscription::validate() governs whether
    // Cardinality::OneOrMore is accepted on Timing::LeaveGraveyard.
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    build_subscription(
        SourceRoster::Battlefield,
        Timing::LeaveGraveyard {
            owner: owner.unwrap_or(PlayerRelation::Any),
            predicate: acc.predicate,
            active_player_only,
            destination: None,
        },
        aggregate,
        limit,
        None,
    )
    .map(Some)
}

pub(super) fn parse_zone_limit(transition: ZoneTiming, raw: Option<&Value>) -> Option<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Some(None);
    };
    let map = raw.as_object()?;
    let version = map.get("schema_version").and_then(exact_i32_value)?;
    if transition == ZoneTiming::Enter
        && version == 1
        && json_exact_eq(raw, &json!({"kind": "once_per_turn", "schema_version": 1}))
    {
        Some(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else if matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    ) && version == 2
        && json_exact_eq(
            raw,
            &json!({
                "kind": "once_per_turn",
                "schema_version": 2,
                "source_scope": "event_incarnation",
            }),
        )
    {
        Some(Some(UsageLimit::OncePerTurnEventIncarnation))
    } else {
        None
    }
}

/// Counter predicates here are facts about a specific departure. The answer
/// never changes after the move, even if the same card returns to play.
fn lower_counter_departure(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    use _np_rules_native::game::artifacts::object_predicate::{CounterMinimumFilter, ObjectStatePredicate};
    if !matches!(ability.event.as_str(), "permanent.leave" | "creature.dies.self")
        || !eligible_shell(ability, &["battlefield"], true, true, false, false, true, true)
        || ability.has_coverage(COVERAGE_MULTI_EVENT)
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else { return Ok(None) };
    let death_transfer = ability.event == "creature.dies.self"
        && json_exact_eq(condition, &json!({"field":"counter_names","op":"truthy"}));
    if !ability.has_coverage(if death_transfer {
        COVERAGE_PUBLIC_STATE_INTERVENING
    } else {
        "fixed-typed-event-effect-trigger"
    }) {
        return Ok(None);
    }
    let clauses = conjuncts(Some(condition));
    let mut predicate = battlefield_predicate();
    let mut state = ObjectStatePredicate::default();
    let mut transition = ZoneTiming::Leave;
    let mut destinations = Vec::new();
    let mut subject = SubjectRelation::Source;
    if ability.event == "creature.dies.self" {
        if !ability.has_coverage(COVERAGE_INTERVENING) {
            return Ok(None);
        }
        transition = ZoneTiming::Dies;
        state.has_any_counter = Some(if death_transfer {
            true
        } else if json_exact_eq(condition, &json!({"field":"counterless_death_departure_counters","op":"eq","value":{}})) {
            false
        } else {
            return Ok(None);
        });
    } else if ability.has_coverage(COVERAGE_INTERVENING) {
        if !all_exact(&clauses, &[
            source_object_clause(),
            json!({"field":"departure_counter_snapshot","op":"truthy"}),
        ]) {
            return Ok(None);
        }
        state.has_any_counter = Some(true);
    } else {
        let other = json!({"field":"card","op":"ne","value":"$source.ref"});
        let previous = json!({"field":"previous_controller","op":"eq","value":"$source.controller"});
        let creature = json!({"field":"types","op":"contains_any","value":["creature"]});
        if all_exact(&clauses, &[
            controller_clause(), other.clone(), json!({"field":"counter_names","op":"truthy"}),
        ]) {
            subject = SubjectRelation::Other;
            predicate.controller = ControllerRelation::ContextController;
            state.has_any_counter = Some(true);
        } else if all_exact(&clauses, &[
            controller_clause(), creature.clone(),
            json!({"field":"counter_names","op":"truthy","value":true}),
        ]) {
            subject = SubjectRelation::Any;
            predicate.types_all.push(CardType::Creature);
            predicate.controller = ControllerRelation::ContextController;
            state.has_any_counter = Some(true);
        } else if all_exact(&clauses, &[
            previous.clone(), creature.clone(), other,
            json!({"field":"counter_names","op":"truthy","value":true}),
        ]) {
            subject = SubjectRelation::Other;
            predicate.types_all.push(CardType::Creature);
            predicate.controller = ControllerRelation::ContextController;
            state.has_any_counter = Some(true);
        } else if all_exact(&clauses, &[
            previous, creature.clone(),
            json!({"field":"counter_names","op":"contains_any","value":["+1/+1"]}),
        ]) {
            subject = SubjectRelation::Any;
            predicate.types_all.push(CardType::Creature);
            predicate.controller = ControllerRelation::ContextController;
            state.counter_minimum = Some(CounterMinimumFilter { counter_name: "+1/+1".into(), minimum: 1 });
        } else if all_exact(&clauses, &[
            json!({"field":"from","op":"eq","value":"battlefield"}),
            json!({"field":"to","op":"in","value":["graveyard","exile"]}),
            creature,
            json!({"field":"counter_names","op":"contains_any","value":["coin"]}),
        ]) {
            subject = SubjectRelation::Any;
            predicate.types_all.push(CardType::Creature);
            destinations = vec![Zone::Graveyard, Zone::Exile];
            state.counter_minimum = Some(CounterMinimumFilter { counter_name: "coin".into(), minimum: 1 });
        } else {
            return Ok(None);
        }
    }
    predicate.state_predicate = Some(state);
    let timing = if destinations.is_empty() {
        Timing::Zone { transition, subject, predicate, token: None, mana_value_at_most: None, equipped: None }
    } else {
        Timing::ZoneFiltered {
            transition, subject, predicate, token: None, mana_value_at_most: None, equipped: None,
            from_zone: None, exclude_from_zone: None, to_zones: destinations, active_player_only: false,
        }
    };
    build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some)
}

pub(super) fn lower_zone_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(kind) = attacking_deaths::lower(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = controlled_deaths::lower(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if schema_version >= 6 && let Some(kind) = lower_counter_departure(ability)? {
        return Ok(Some(kind));
    }
    if schema_version >= 6
        && ability.event == "creature.dies.self"
        && ability.has_coverage(COVERAGE_INTERVENING)
        && ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        && !ability.has_coverage(COVERAGE_MULTI_EVENT)
        && eligible_shell(ability, &["battlefield"], true, true, false, false, true, true)
        && let Some(guard) = condition_opt(ability)
            .and_then(|node| lower_fixed_public_intervening(schema_version, node))
    {
        // The event fixes both the dying subject and its type. Preserve the entire
        // public condition for checking at trigger time and again on resolution.
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            false,
            None,
            Some(guard),
        )
        .map(Some);
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        return Ok(None);
    }
    let Some(&(_, transition, fixed_subject, required_type)) = ZONE_EVENTS
        .iter()
        .find(|&&(event, _, _, _)| event == ability.event)
    else {
        return Ok(None);
    };
    if schema_version >= 6 && eligible_shell(ability, &["battlefield"], true, false, false, false, false, true)
        && !ability.has_coverage(COVERAGE_MULTI_EVENT)
        && ability.has_coverage("fixed-typed-event-effect-trigger")
        && let Some(node) = condition_opt(ability)
    {
        let relation = if ability.event == "creature.dies.self" && all_exact(&conjuncts(Some(node)), &[
            json!({"field":"permanent_state_version","op":"eq","value":1}),
            json!({"field":"permanent_state_blocking","op":"eq","value":false}),
        ]) {
            Some(SubjectRelation::SourceNotBlocking)
        } else if matches!(ability.event.as_str(), "land.enter" | "creature.enter")
            && json_exact_eq(node, &json!({"field":"source_attached_player","op":"eq","value":"$context.controller"}))
        {
            Some(SubjectRelation::ControlledByEnchantedPlayer)
        } else {
            None
        };
        if let Some(subject) = relation {
            let mut predicate = battlefield_predicate();
            if let Some(kind) = required_type { predicate.types_all.push(kind); }
            return build_subscription(SourceRoster::Battlefield, Timing::Zone {
                transition, subject, predicate, token: None, mana_value_at_most: None, equipped: None,
            }, false, None, None).map(Some);
        }
    }
    let source = if ability.active_zone == "battlefield" {
        SourceRoster::Battlefield
    } else if ability.active_zone == "graveyard"
        && schema_version >= 6
        && transition == ZoneTiming::Enter
    {
        // Runtime enforces card.controller == card.owner on every non-battlefield,
        // non-stack zone (state/objects.rs, events/zone.rs) and binds
        // ZoneObserver.source.controller = card.controller (events/occurrences.rs).
        SourceRoster::Graveyard
    } else {
        return Ok(None);
    };
    if (transition == ZoneTiming::PutIntoGraveyard || ability.event == "land.enter")
        && schema_version < 6
    {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }

    let is_departure = matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    );
    let self_identity_clause =
        json!({"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"});
    let mut seen_self_ref = false;
    let mut seen_self_identity = false;
    let mut filtered_clauses = Vec::with_capacity(clauses.len());
    if fixed_subject.is_some()
        && fixed_subject != Some(SubjectRelation::Source)
        && condition.is_some()
    {
        return Ok(None);
    }
    for clause in clauses {
        if fixed_subject == Some(SubjectRelation::Source) {
            if json_exact_eq(clause, &source_object_clause()) {
                if seen_self_ref {
                    return Ok(None);
                }
                seen_self_ref = true;
                continue;
            }
            if is_departure && json_exact_eq(clause, &self_identity_clause) {
                if seen_self_identity {
                    return Ok(None);
                }
                seen_self_identity = true;
                continue;
            }
        }
        filtered_clauses.push(clause);
    }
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
        card_subject: fixed_subject.is_none(),
        from_battlefield_noop: is_departure,
        zone_mode: Some(transition),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], fixed_subject);
    if let Some(card_type) = required_type {
        acc.predicate.types_all.push(card_type);
    }
    if schema_version >= 6
        && source == SourceRoster::Battlefield
        && transition == ZoneTiming::Enter
        && fixed_subject.is_none()
        && required_type.is_none()
        && filtered_clauses.len() == 1
        && json_exact_eq(
            filtered_clauses[0],
            &json!({"field": "owned_commander_entered", "op": "truthy", "value": true}),
        )
    {
        let Some(limit) = parse_zone_limit(transition, non_null_opt(&ability.trigger_limit)) else {
            return Ok(None);
        };
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::OwnedCommander,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            ability.has_coverage(COVERAGE_BATCH),
            limit,
            None,
        )
        .map(Some);
    }
    let own_turn_clause =
        json!({"field": "source_controller_is_active_player", "op": "eq", "value": true});
    let mut from_zone: Option<Zone> = None;
    let mut to_zones: Vec<Zone> = Vec::new();
    let mut active_player_only = false;
    let mut seen_other_identity_truthy = false;
    let mut seen_other_identity_ne = false;
    for clause in filtered_clauses {
        if is_departure && fixed_subject.is_none() && json_exact_eq(clause, &self_identity_clause) {
            if seen_self_identity {
                return Ok(None);
            }
            seen_self_identity = true;
            continue;
        }
        if is_departure
            && fixed_subject.is_none()
            && is_atom(clause, "card_object_identity", "truthy")
                .is_some_and(|v| v.is_null() || v.as_bool() == Some(true))
        {
            if seen_other_identity_truthy {
                return Ok(None);
            }
            seen_other_identity_truthy = true;
            continue;
        }
        if is_departure
            && fixed_subject.is_none()
            && is_atom(clause, "card_object_identity", "ne").and_then(Value::as_str)
                == Some("$source.logical_object_id")
        {
            if seen_other_identity_ne {
                return Ok(None);
            }
            seen_other_identity_ne = true;
            continue;
        }
        if schema_version >= 6 {
            if transition == ZoneTiming::Enter
                && let Some(val) =
                    is_atom(clause, "from", "eq").or_else(|| is_atom(clause, "origin", "eq"))
            {
                let Some(zone) = val.as_str().and_then(|s| parse_zone(s).ok()) else {
                    return Ok(None);
                };
                if from_zone.is_some() || matches!(zone, Zone::Battlefield | Zone::Outside) {
                    return Ok(None);
                }
                from_zone = Some(zone);
                continue;
            }
            if let Some(val) = is_atom(clause, "to", "eq") {
                let Some(zone) = val.as_str().and_then(|s| parse_zone(s).ok()) else {
                    return Ok(None);
                };
                let valid_dest = match transition {
                    ZoneTiming::Enter => zone == Zone::Battlefield,
                    ZoneTiming::Leave => !matches!(zone, Zone::Battlefield | Zone::Outside),
                    ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard | ZoneTiming::EnterGraveyard => {
                        zone == Zone::Graveyard
                    }
                };
                if !to_zones.is_empty() || !valid_dest {
                    return Ok(None);
                }
                to_zones.push(zone);
                continue;
            }
            if let Some(val) = is_atom(clause, "to", "in") {
                let Some(arr) = val.as_array() else {
                    return Ok(None);
                };
                if !to_zones.is_empty() || arr.is_empty() {
                    return Ok(None);
                }
                let mut parsed = Vec::with_capacity(arr.len());
                for item in arr {
                    let Some(zone) = item.as_str().and_then(|s| parse_zone(s).ok()) else {
                        return Ok(None);
                    };
                    let valid_dest = match transition {
                        ZoneTiming::Enter => zone == Zone::Battlefield,
                        ZoneTiming::Leave => !matches!(zone, Zone::Battlefield | Zone::Outside),
                        ZoneTiming::Dies
                        | ZoneTiming::PutIntoGraveyard
                        | ZoneTiming::EnterGraveyard => zone == Zone::Graveyard,
                    };
                    if !valid_dest || parsed.contains(&zone) {
                        return Ok(None);
                    }
                    parsed.push(zone);
                }
                to_zones = parsed;
                continue;
            }
            if transition == ZoneTiming::Leave
                && let Some(val) = is_atom(clause, "to", "ne")
            {
                let Some(excluded) = val.as_str().and_then(|s| parse_zone(s).ok()) else {
                    return Ok(None);
                };
                if !to_zones.is_empty() || matches!(excluded, Zone::Battlefield | Zone::Outside) {
                    return Ok(None);
                }
                // Exhaustive complement over valid ZoneTiming::Leave destinations
                // (Zone minus Battlefield and Outside), avoiding schema churn on ZoneFiltered.
                to_zones = [
                    Zone::Library,
                    Zone::Hand,
                    Zone::Graveyard,
                    Zone::Exile,
                    Zone::Command,
                    Zone::Stack,
                ]
                .into_iter()
                .filter(|&zone| zone != excluded)
                .collect();
                continue;
            }
            if let Some(map) = clause.as_object()
                && map.len() == 1
                && let Some(arr) = map.get("any").and_then(Value::as_array)
                && !arr.is_empty()
                && arr.iter().all(|item| is_atom(item, "to", "eq").is_some())
            {
                if !to_zones.is_empty() {
                    return Ok(None);
                }
                let mut parsed = Vec::with_capacity(arr.len());
                for item in arr {
                    let Some(zone) = is_atom(item, "to", "eq")
                        .and_then(Value::as_str)
                        .and_then(|s| parse_zone(s).ok())
                    else {
                        return Ok(None);
                    };
                    let valid_dest = match transition {
                        ZoneTiming::Enter => zone == Zone::Battlefield,
                        ZoneTiming::Leave => !matches!(zone, Zone::Battlefield | Zone::Outside),
                        ZoneTiming::Dies
                        | ZoneTiming::PutIntoGraveyard
                        | ZoneTiming::EnterGraveyard => zone == Zone::Graveyard,
                    };
                    if !valid_dest || parsed.contains(&zone) {
                        return Ok(None);
                    }
                    parsed.push(zone);
                }
                to_zones = parsed;
                continue;
            }
            if json_exact_eq(clause, &own_turn_clause) {
                if active_player_only {
                    return Ok(None);
                }
                active_player_only = true;
                continue;
            }
        }
        // Only for SourceRoster::Graveyard on ZoneTiming::Enter: card.controller == card.owner
        // is a validated runtime invariant outside battlefield/stack.
        if source == SourceRoster::Graveyard
            && is_atom(clause, "controller", "eq").and_then(Value::as_str) == Some("$source.owner")
        {
            if acc.seen_controller {
                return Ok(None);
            }
            acc.predicate.controller = ControllerRelation::ContextController;
            acc.seen_controller = true;
            continue;
        }
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if fixed_subject.is_none()
            && acc.subject.is_none()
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
    // A departure from the battlefield to the graveyard or exile is
    // observed before the move. The observer and the leaving permanent
    // then have their battlefield references, so logical self/other can
    // bind directly without a redundant card-reference comparison.
    if schema_version >= 6
        && ability.event == "permanent.leave"
        && acc.subject.is_none()
        && acc.predicate.any_of.is_empty()
        && !seen_other_identity_truthy
        && seen_self_identity != seen_other_identity_ne
        && to_zones == [Zone::Graveyard, Zone::Exile]
    {
        let expected_identity = if seen_self_identity {
            self_identity_clause
        } else {
            json!({"field": "card_object_identity", "op": "ne", "value": "$source.logical_object_id"})
        };
        let mut expected = vec![
            json!({"field": "from", "op": "eq", "value": "battlefield"}),
            json!({"field": "to", "op": "in", "value": ["graveyard", "exile"]}),
            expected_identity,
        ];
        if seen_self_identity {
            expected.push(json!({"field": "power", "op": "gte", "value": 4}));
        } else {
            expected.push(json!({"field": "previous_controller", "op": "eq", "value": "$source.controller"}));
            expected.push(json!({"field": "types", "op": "contains_any", "value": ["creature"]}));
        }
        if all_exact(&conjuncts(condition), &expected) {
            acc.subject = Some(if seen_self_identity {
                SubjectRelation::Source
            } else {
                SubjectRelation::Other
            });
        }
    }
    if seen_self_identity
        && acc.subject != Some(SubjectRelation::Source)
        && fixed_subject != Some(SubjectRelation::Source)
    {
        return Ok(None);
    }
    if (seen_other_identity_truthy || seen_other_identity_ne)
        && acc.subject != Some(SubjectRelation::Other)
    {
        return Ok(None);
    }
    let Some(limit) = parse_zone_limit(transition, non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };

    let timing = if from_zone.is_some() || !to_zones.is_empty() || active_player_only {
        Timing::ZoneFiltered {
            transition,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
            from_zone,
            exclude_from_zone: None,
            to_zones,
            active_player_only,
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
    build_subscription(
        source,
        timing,
        ability.has_coverage(COVERAGE_BATCH),
        limit,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::{Cardinality, Subscription};

    fn make_ability(
        event: &str,
        active_zone: &str,
        event_condition: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition,
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![json!({"op": "noop"})],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn paid_cast_triggers_require_exact_guard_and_dependencies() {
        let mut ability = make_ability("permanent.enter.self", "battlefield",
            Some(json!({"field":"madness_cost_paid_entry","op":"eq","value":true})),
            &[COVERAGE_FRAGMENT,"madness"]);
        ability.capability_dependencies = vec!["casting.madness.fixed_mana".into(), "trigger.condition.source_entry_cast".into()];
        ability.target_schema = Some(json!({"categories":["card"],"count":1,"owner_relation":"any",
            "types_any":["creature"],"zones":["graveyard"]}));
        ability.effects = vec![json!({"op":"etb_if_madness_paid_return_gy",
            "etb_if_madness_paid_return_gy_version":1,
            "etb_if_madness_paid_return_gy":{"card_filter":"creature","optional":true,"owner_relation":"any"}})];
        assert!(matches!(lower_entry_trigger_extension(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                intervening: Some(InterveningCondition::SourceMadnessPaid), ..
            }) })));
        ability.event_condition = Some(json!({"field":"madness_cost_paid_entry","op":"eq","value":false}));
        assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
        ability.event_condition = Some(json!({"field":"gift_cost_paid","op":"truthy","value":true}));
        ability.target_schema = None;
        ability.coverage = vec![COVERAGE_FRAGMENT.into(), "gift".into()];
        ability.capability_dependencies = vec!["casting.additional_cost.gift_card_spell".into(),
            "token.creation.fixed_definition".into()];
        ability.effects = vec![json!({"op":"create_token","controller":"$gift_recipient"})];
        assert!(matches!(lower_entry_trigger_extension(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                intervening: Some(InterveningCondition::SourceGiftPromised), ..
            }) })));
        ability.capability_dependencies.clear();
        assert!(lower_entry_trigger_extension(6, &ability).is_err());
    }

    #[test]
    fn entry_receipt_conditions_require_exact_link_and_coverage() {
        for (node, coverage, dependency, expected) in [
            (
                json!({"field":"ravenous_entry_x_at_least","op":"eq","value":true}),
                vec![COVERAGE_FRAGMENT, COVERAGE_INTERVENING, "ravenous_entry_x", "ravenous"],
                "keyword.ravenous.entry_x_and_draw",
                InterveningCondition::RavenousEntry,
            ),
            (
                json!({"field":"tribute_unpaid","op":"contains_any","value":["tribute"]}),
                vec![COVERAGE_FRAGMENT, "fixed-typed-event-effect-trigger"],
                "counter.producer.tribute_entry",
                InterveningCondition::TributeUnpaid,
            ),
        ] {
            let mut ability = make_ability(
                "permanent.enter.self", "battlefield", Some(node.clone()), &coverage,
            );
            ability.capability_dependencies.push(dependency.into());
            ability.effects = vec![json!({"op":"draw","count":1,"player":"$controller","private":true})];
            assert!(matches!(
                lower_entry_trigger_extension(6, &ability).unwrap(),
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. },
                        intervening: Some(actual),
                        ..
                    }),
                }) if actual == expected
            ));
            assert!(lower_entry_trigger_extension(5, &ability).is_err());
            ability.event_condition = Some(json!({"all": [node, source_object_clause()]}));
            assert!(lower_entry_trigger_extension(6, &ability).is_err());
            ability.event_condition = Some(node);
            ability.capability_dependencies.clear();
            assert!(lower_entry_trigger_extension(6, &ability).is_err());
        }
    }

    #[test]
    fn controlled_creature_departure_with_counters_does_not_exclude_the_observer() {
        let condition = json!({"all":[
            {"field":"types","op":"contains_any","value":["creature"]},
            controller_clause(),
            {"field":"counter_names","op":"truthy","value":true}
        ]});
        let mut ability = make_ability("permanent.leave", "battlefield", Some(condition),
            &[COVERAGE_FRAGMENT, "fixed-typed-event-effect-trigger"]);
        assert!(matches!(lower_zone_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Leave, subject: SubjectRelation::Any, predicate, ..
                }, ..
            }) }) if predicate.types_all == [CardType::Creature]
                && predicate.controller == ControllerRelation::ContextController
                && predicate.state_predicate.as_ref().is_some_and(|facts| facts.has_any_counter == Some(true))));
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(false);
        assert!(lower_zone_subscription(6, &ability).unwrap().is_none());
    }

    #[test]
    fn departure_counter_filters_preserve_subject_and_counter_polarity() {
        for (event, condition, other, expected) in [
            ("creature.dies.self", json!({"field":"counterless_death_departure_counters","op":"eq","value":{}}), false, false),
            ("creature.dies.self", json!({"field":"counter_names","op":"truthy"}), false, true),
            ("permanent.leave", json!({"all":[source_object_clause(), {"field":"departure_counter_snapshot","op":"truthy"}]}), false, true),
            ("permanent.leave", json!({"all":[controller_clause(), {"field":"card","op":"ne","value":"$source.ref"}, {"field":"counter_names","op":"truthy"}]}), true, true),
        ] {
            let mut tags = vec![COVERAGE_FRAGMENT, "fixed-typed-event-effect-trigger"];
            if !other { tags.push(COVERAGE_INTERVENING); }
            if event == "creature.dies.self" && expected { tags.push(COVERAGE_PUBLIC_STATE_INTERVENING); }
            let mut ability = make_ability(event, "battlefield", Some(condition.clone()), &tags);
            let Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone { subject, predicate, .. },
                    ..
                }),
            }) = lower_zone_subscription(6, &ability).unwrap() else { panic!("missing departure filter") };
            assert_eq!(subject, if other { SubjectRelation::Other } else { SubjectRelation::Source });
            assert_eq!(predicate.state_predicate.unwrap().has_any_counter, Some(expected));
            assert_eq!(lower_zone_subscription(5, &ability).unwrap(), None);
            ability.event_condition = Some(json!({"all":[condition, {"field":"unknown","op":"truthy"}]}));
            assert_eq!(lower_zone_subscription(6, &ability).unwrap(), None);
        }
    }

    #[test]
    fn self_death_preserves_public_intervening_guard() {
        let guard = json!({
            "field": "fixed_public_state_condition", "op": "truthy", "value": true,
            "condition": {"amount": 0, "counter_name": null,
                "kind": "controller_hand_count_at_most", "schema_version": 1}
        });
        let mut ability = make_ability(
            "creature.dies.self",
            "battlefield",
            Some(guard.clone()),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING],
        );
        assert!(matches!(
            lower_zone_subscription(6, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone { transition: ZoneTiming::Dies, subject: SubjectRelation::Source, .. },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::Public { .. }),
                }),
            })
        ));
        assert_eq!(lower_zone_subscription(5, &ability).unwrap(), None);
        for malformed in [
            json!({"all": [guard, guard]}),
            { let mut bad = guard.clone(); bad["extra"] = json!(true); bad },
            { let mut bad = guard.clone(); bad["condition"]["amount"] = json!(-1); bad },
            { let mut bad = guard.clone(); bad["value"] = json!(false); bad },
        ] {
            ability.event_condition = Some(malformed);
            assert_eq!(lower_zone_subscription(6, &ability).unwrap(), None);
        }
        ability.event_condition = Some(guard);
        ability.coverage.pop();
        assert_eq!(lower_zone_subscription(6, &ability).unwrap(), None);
    }

    #[test]
    fn death_or_exile_binds_exact_departure_identities() {
        for (op, subject) in [("eq", SubjectRelation::Source), ("ne", SubjectRelation::Other)] {
            let mut clauses = vec![
                json!({"field":"from","op":"eq","value":"battlefield"}),
                json!({"field":"to","op":"in","value":["graveyard","exile"]}),
                json!({"field":"card_object_identity","op":op,"value":"$source.logical_object_id"}),
            ];
            if op == "eq" {
                clauses.push(json!({"field":"power","op":"gte","value":4}));
            } else {
                clauses.push(json!({"field":"previous_controller","op":"eq","value":"$source.controller"}));
                clauses.push(json!({"field":"types","op":"contains_any","value":["creature"]}));
            }
            let mut ability = make_ability(
                "permanent.leave", "battlefield", Some(json!({"all": clauses})), &[COVERAGE_FRAGMENT],
            );
            assert!(matches!(
                lower_zone_subscription(6, &ability).unwrap(),
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        timing: Timing::ZoneFiltered { transition: ZoneTiming::Leave, subject: bound, to_zones, .. },
                        ..
                    }),
                }) if bound == subject && to_zones == [Zone::Graveyard, Zone::Exile]
            ));
            clauses.push(json!({"field":"card_object_identity","op":op,"value":"$source.logical_object_id"}));
            ability.event_condition = Some(json!({"all": clauses}));
            assert_eq!(lower_zone_subscription(6, &ability).unwrap(), None);
        }
    }

    #[test]
    fn graveyard_enter_lowers_owner_controller_for_land_artifact_and_permanent() {
        let bloodghast = make_ability(
            "land.enter",
            "graveyard",
            Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_zone_subscription(6, &bloodghast).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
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
            })
        );

        let ovalchase = make_ability(
            "artifact.enter",
            "graveyard",
            Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_zone_subscription(6, &ovalchase).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Artifact],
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
            })
        );

        let sosukes = make_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["snake"]},
                        {"field": "controller", "op": "eq", "value": "$source.owner"},
                    ]},
                    {"field": "token", "op": "eq", "value": false},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_zone_subscription(6, &sosukes).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["snake".to_string()],
                            ..ObjectPredicate::default()
                        },
                        token: Some(false),
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let redtooth = make_ability(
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
        assert_eq!(
            lower_zone_subscription(6, &redtooth).unwrap(),
            Some(AbilityKind::Triggered {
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
            })
        );
    }

    #[test]
    fn zone_observation_requires_exact_blocking_and_attached_player_roles() {
        for (event, node, subject) in [
            ("creature.dies.self", json!({"all":[
                {"field":"permanent_state_version","op":"eq","value":1},
                {"field":"permanent_state_blocking","op":"eq","value":false}
            ]}), SubjectRelation::SourceNotBlocking),
            ("land.enter", json!({"field":"source_attached_player","op":"eq","value":"$context.controller"}),
                SubjectRelation::ControlledByEnchantedPlayer),
            ("creature.enter", json!({"field":"source_attached_player","op":"eq","value":"$context.controller"}),
                SubjectRelation::ControlledByEnchantedPlayer),
        ] {
            let mut ability = make_ability(event, "battlefield", Some(node.clone()),
                &[COVERAGE_FRAGMENT,"fixed-typed-event-effect-trigger"]);
            assert!(matches!(lower_zone_subscription(6, &ability).unwrap(),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone { subject: actual, .. }, ..
                }) }) if actual == subject));
            assert_eq!(lower_zone_subscription(5, &ability).unwrap(), None);
            ability.event_condition = Some(json!({"all":[node,{"field":"unsupported","op":"truthy"}]}));
            assert_eq!(lower_zone_subscription(6, &ability).unwrap(), None);
        }
    }

    #[test]
    fn entry_member_comparisons_reject_extra_terms_and_unrelated_sources() {
        use _np_rules_native::game::events::EntryComparison;
        for (event, intervening, tag, condition, comparison) in [
            ("creature.enter", true, "cr-603-4-intervening-if-clauses", json!({"field":"other_controlled_entrant_power_greater_than_source","op":"truthy"}), EntryComparison::OtherGreaterPower),
            ("creature.enter", false, "fixed-counter-event-trigger", json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"types","op":"contains_any","value":["creature"]},{"field":"power","op":"eq","value":1},{"field":"toughness","op":"eq","value":1}]}), EntryComparison::ControlledOneOne),
            ("creature.enter", true, "linked-exile-return", json!({"field":"other_creatures_on_battlefield_at_least","minimum":2,"op":"eq","value":true}), EntryComparison::TwoOtherCreatures),
            ("permanent.enter", false, "fixed-typed-event-effect-trigger", json!({"any":[{"field":"card","op":"eq","value":"$source.ref"},{"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"types","op":"contains_any","value":["creature"]},{"field":"power","op":"ne","value":null},{"field":"toughness","op":"gt","value":"$context.power"}]}]}), EntryComparison::SelfOrControlledHigherToughness),
            ("permanent.enter", true, "cast_from_nonhand_entry_intervening", json!({"all":[{"any":[{"field":"card","op":"eq","value":"$source.ref"},{"all":[{"field":"types","op":"contains_any","value":["creature"]},{"field":"controller","op":"eq","value":"$source.controller"}]}]},{"field":"entrant_cast_by_controller_from_nonhand","op":"eq","value":true}]}), EntryComparison::SelfOrControlledNonhandCast),
            ("creature.enter", true, "cr-707-copying-objects", json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"card","op":"ne","value":"$source.ref"},{"field":"token","op":"eq","value":false},{"field":"noncast_creature_entry_copy","op":"eq","value":true}]}), EntryComparison::OtherUncastNontoken),
        ] {
            let mut tags = vec![COVERAGE_FRAGMENT, tag];
            if intervening { tags.push(COVERAGE_INTERVENING); }
            let mut ability = make_ability(event, "battlefield", Some(condition.clone()), &tags);
            assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(comparison.subscription()) }));
            ability.event_condition = Some(json!({"all":[condition,source_object_clause()]}));
            assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
            ability.event_condition = Some(condition);
            ability.active_zone = "graveyard".into();
            assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
        }
    }

    #[test]
    fn graveyard_enter_preserves_fail_closed_boundaries() {
        let bloodghast = make_ability(
            "land.enter",
            "graveyard",
            Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(5, &bloodghast).unwrap(), None);

        for ev in ["creature.dies", "permanent.leave", "permanent.graveyard"] {
            let dep = make_ability(ev, "graveyard", None, &[COVERAGE_FRAGMENT]);
            assert_eq!(lower_zone_subscription(6, &dep).unwrap(), None);
        }

        let battlefield_owner = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(6, &battlefield_owner).unwrap(), None);

        let dup_ctrl = make_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(6, &dup_ctrl).unwrap(), None);

        let dragon_fangs = make_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "mana_value", "op": "gte", "value": 6},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(6, &dragon_fangs).unwrap(), None);

        let fear_multi = make_ability(
            "permanent.enter",
            "graveyard",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": {"field": "controller", "op": "eq", "value": "$source.owner"}},
                    {"event": "room.fully_unlocked", "condition": {"field": "actor", "op": "eq", "value": "$source.owner"}},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(lower_zone_subscription(6, &fear_multi).unwrap(), None);

        let leave_to_gy = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "to", "op": "eq", "value": "graveyard"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(5, &leave_to_gy).unwrap(), None);
        assert_eq!(
            lower_zone_subscription(6, &leave_to_gy).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: None,
                        exclude_from_zone: None,
                        to_zones: vec![Zone::Graveyard],
                        active_player_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let dies_active_turn = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(5, &dies_active_turn).unwrap(), None);
        assert_eq!(
            lower_zone_subscription(6, &dies_active_turn).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: None,
                        exclude_from_zone: None,
                        to_zones: vec![],
                        active_player_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );
    }

    #[test]
    fn zone_filtered_handles_from_to_in_and_fail_closed_cases() {
        let enter_from_gy = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "from", "op": "eq", "value": "graveyard"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(5, &enter_from_gy).unwrap(), None);
        assert_eq!(
            lower_zone_subscription(6, &enter_from_gy).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: Some(Zone::Graveyard),
                        exclude_from_zone: None,
                        to_zones: vec![],
                        active_player_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let leave_to_multi = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "to", "op": "in", "value": ["graveyard", "exile"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_zone_subscription(6, &leave_to_multi).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        from_zone: None,
                        exclude_from_zone: None,
                        to_zones: vec![Zone::Graveyard, Zone::Exile],
                        active_player_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let bad_cases = [
            // Invalid origin on enter.
            make_ability(
                "permanent.enter",
                "battlefield",
                Some(json!({"field": "from", "op": "eq", "value": "battlefield"})),
                &[COVERAGE_FRAGMENT],
            ),
            // Duplicate origin.
            make_ability(
                "permanent.enter",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "from", "op": "eq", "value": "graveyard"},
                        {"field": "origin", "op": "eq", "value": "hand"},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            ),
            // Invalid destination on leave.
            make_ability(
                "permanent.leave",
                "battlefield",
                Some(json!({"field": "to", "op": "eq", "value": "battlefield"})),
                &[COVERAGE_FRAGMENT],
            ),
            // Invalid destination on dies.
            make_ability(
                "creature.dies",
                "battlefield",
                Some(json!({"field": "to", "op": "eq", "value": "exile"})),
                &[COVERAGE_FRAGMENT],
            ),
            // Duplicate zone in `to` `in`.
            make_ability(
                "permanent.leave",
                "battlefield",
                Some(json!({"field": "to", "op": "in", "value": ["exile", "exile"]})),
                &[COVERAGE_FRAGMENT],
            ),
            // Empty `to` `in`.
            make_ability(
                "permanent.leave",
                "battlefield",
                Some(json!({"field": "to", "op": "in", "value": []})),
                &[COVERAGE_FRAGMENT],
            ),
            // Duplicate active-player guard.
            make_ability(
                "creature.dies",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                        {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            ),
        ];
        for case in bad_cases {
            assert_eq!(lower_zone_subscription(6, &case).unwrap(), None);
        }
    }

    #[test]
    fn entry_extension_fails_closed_for_unrepresented_cast_and_choice_conditions() {
        let red = parse_color("R").unwrap();
        let positive_cases = [
            (
                json!({"field": "source_entry_cast_by_controller", "op": "eq", "value": true}),
                None,
                CasterScope::Controller,
                None,
                false,
            ),
            (
                json!({"field": "source_entry_cast_by_controller", "op": "eq", "origin": "hand", "value": true}),
                Some(Zone::Hand),
                CasterScope::Controller,
                None,
                false,
            ),
            (
                json!({"field": "source_entry_cast_by_controller", "op": "eq", "caster": "any", "value": true}),
                None,
                CasterScope::Any,
                None,
                false,
            ),
            (
                json!({"field": "source_entry_cast_by_controller", "op": "eq", "caster": "any", "spent_color": "R", "value": true}),
                None,
                CasterScope::Any,
                Some(red),
                false,
            ),
            (
                json!({"field": "source_entry_cast_by_controller", "op": "eq", "caster": "any", "paid_treasure": true, "value": true}),
                None,
                CasterScope::Any,
                None,
                true,
            ),
        ];
        for (
            cond,
            expected_origin,
            expected_caster,
            expected_spent_color,
            expected_paid_treasure,
        ) in positive_cases
        {
            let ab = make_ability(
                "permanent.enter.self",
                "battlefield",
                Some(cond.clone()),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
            );
            assert!(
                lower_entry_trigger_extension(5, &ab).is_err(),
                "source_entry_cast_by_controller must remain v6-gated"
            );
            let lowered = lower_entry_trigger_extension(6, &ab).unwrap();
            assert!(matches!(
                lowered,
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        },
                        intervening: Some(InterveningCondition::SourceEntryCast {
                            origin,
                            caster,
                            spent_color,
                            paid_treasure,
                        }),
                        ..
                    }),
                }) if origin == expected_origin
                    && caster == expected_caster
                    && spent_color == expected_spent_color
                    && paid_treasure == expected_paid_treasure
            ));
        }

        for bad_caster in [json!("controller"), json!("opponent"), json!("self"), json!(true)] {
            let ab = make_ability(
                "permanent.enter.self",
                "battlefield",
                Some(json!({
                    "field": "source_entry_cast_by_controller",
                    "op": "eq",
                    "caster": bad_caster,
                    "value": true
                })),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
            );
            assert!(
                lower_entry_trigger_extension(6, &ab).is_err(),
                "unsupported caster value must fail closed"
            );
        }

        let cases = [
            (
                json!({"field": "ravenous_entry_x_at_least", "op": "eq", "value": true}),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING][..],
                "ravenous",
            ),
            (
                json!({"field": "tribute_unpaid", "op": "contains_any", "value": ["tribute"]}),
                &[COVERAGE_FRAGMENT][..],
                "tribute",
            ),
            (
                json!({"field": "gift_cost_paid", "op": "truthy", "value": true}),
                &[COVERAGE_FRAGMENT][..],
                "gift",
            ),
            (
                json!({"field": "paid_alternative_cast_method", "op": "eq", "value": "surge"}),
                &[COVERAGE_FRAGMENT][..],
                "surge",
            ),
        ];
        for (cond, cov, expected) in cases {
            let ab = make_ability("permanent.enter.self", "battlefield", Some(cond), cov);
            let err = lower_entry_trigger_extension(6, &ab).unwrap_err();
            assert!(
                err.to_string().contains(expected),
                "expected error mentioning {expected}, got: {err}"
            );
        }
    }

    #[test]
    fn enchanted_departure_requires_the_source_attachment_and_both_routes() {
        let mut body = json!({"all":[
            {"field":"attachments","op":"contains_any","value":["$source.ref"]},
            {"any":[{"field":"to","op":"eq","value":"graveyard"},{"field":"to","op":"eq","value":"exile"}]}
        ]});
        let mut ability = make_ability("permanent.leave", "battlefield", Some(body.clone()),
            &[COVERAGE_FRAGMENT, "enchanted-departure-linked-return"]);
        assert!(matches!(lower_entry_trigger_extension(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::ZoneFiltered { predicate, .. }, ..
            }) }) if predicate.is_source_attached_object == Some(true)));
        body["all"][0]["value"] = json!(["$target.0"]);
        ability.event_condition = Some(body);
        assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
    }

    #[test]
    fn declared_cast_cost_instances_lowers_bargain_entry_and_validates_strictly() {
        let cond = json!({
            "field": "declared_cast_cost_instances",
            "op": "contains_any",
            "value": ["front:bargain:1"]
        });
        let ab = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(cond),
            &[COVERAGE_FRAGMENT, "declared-cast-cost-fact"],
        );
        assert!(lower_entry_trigger_extension(5, &ab).is_err());
        let lowered = lower_entry_trigger_extension(6, &ab).unwrap();
        assert!(matches!(
            lowered,
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    },
                    intervening: Some(InterveningCondition::SourceEntryDeclaredCastCost {
                        instance_ids,
                    }),
                    ..
                }),
            }) if instance_ids == vec!["front:bargain:1".to_string()]
        ));

        for bad in [
            json!({"field": "declared_cast_cost_instances", "op": "eq", "value": ["front:bargain:1"]}),
            json!({"field": "declared_cast_cost_instances", "op": "contains_any", "value": []}),
            json!({"field": "declared_cast_cost_instances", "op": "contains_any", "value": ["bad id!"]}),
            json!({"field": "declared_cast_cost_instances", "op": "contains_any", "value": ["front:bargain:1", "front:bargain:1"]}),
        ] {
            let bad_ab = make_ability(
                "permanent.enter.self",
                "battlefield",
                Some(bad),
                &[COVERAGE_FRAGMENT, "declared-cast-cost-fact"],
            );
            assert!(lower_entry_trigger_extension(6, &bad_ab).is_err());
        }
    }

    #[test]
    fn land_entry_requires_exact_controller_ring_bearer_guard() {
        let mut guard = json!({
            "field":"fixed_public_state_condition","op":"truthy","value":true,
            "condition":{"amount":1,"counter_name":null,"fact":"controller_lacks_ring_bearer",
                "fact_parameter":null,"kind":"public_fact_at_least","predicate":null,
                "quantity":null,"schema_version":4}
        });
        let mut ability = make_ability("land.enter", "battlefield",
            Some(json!({"all":[controller_clause(),guard]})),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING]);
        ability.effects = vec![json!({"op":"tempt_with_the_ring","player":"$controller"})];
        assert!(matches!(lower_entry_trigger_extension(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                intervening: Some(InterveningCondition::Public {
                    condition: _np_rules_native::game::artifacts::quantity::PublicCondition::ControllerLacksRingBearer,
                }), ..
            }) })));
        assert_eq!(lower_entry_trigger_extension(5, &ability).unwrap(), None);
        ability.event_condition = Some(guard.clone());
        assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
        guard["condition"]["amount"] = json!(2);
        ability.event_condition = Some(json!({"all":[controller_clause(),guard]}));
        assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
    }

    #[test]
    fn evolve_trigger_with_intervening_coverage_lowers_to_evolve_entrant_larger() {
        let ab = make_ability(
            "creature.enter",
            "battlefield",
            Some(json!({"field": "evolve_entered_creature_is_larger", "op": "eq", "value": true})),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        let lowered = lower_entry_trigger_extension(6, &ab).unwrap();
        assert!(matches!(
            lowered,
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        ..
                    },
                    intervening: Some(InterveningCondition::EvolveEntrantLarger),
                    ..
                }),
            })
        ));
    }

    #[test]
    fn opponent_land_guards_reject_wrong_controller_and_extra_clauses() {
        for (field, coverage) in [
            ("entry_controller_had_other_land_arrival", "opponent-land-entry-history"),
            ("entering_controller_has_more_lands", "entering-opponent-land-advantage"),
        ] {
            let mut node = json!({"all":[{"field":"controller","op":"ne","value":"$source.controller"},
                {"field":field,"op":"eq","value":true}]});
            let mut ability = make_ability("land.enter", "battlefield", Some(node.clone()),
                &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING, coverage]);
            assert!(lower_entry_trigger_extension(6, &ability).unwrap().is_some());
            assert_eq!(lower_entry_trigger_extension(5, &ability).unwrap(), None);
            ability.event_condition = Some(json!({"all":[node,source_object_clause()]}));
            assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
            node["all"][0]["op"] = json!("eq");
            ability.event_condition = Some(node);
            assert_eq!(lower_entry_trigger_extension(6, &ability).unwrap(), None);
        }
    }

    #[test]
    fn permanent_leave_lowers_wave6c_owner_other_exclude_dest_and_any_of_shapes() {
        // Azorius Aethermage: owner == $source.controller, to == hand.
        let bounce_owned = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"field": "to", "op": "eq", "value": "hand"},
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_zone_subscription(6, &bounce_owned).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Any,
                        predicate,
                        to_zones,
                        ..
                    },
                    ..
                }),
            }) if predicate.owner == Some(
                _np_rules_native::game::artifacts::object_predicate::SeatRelation::ContextController
            ) && to_zones == vec![Zone::Hand]
        ));

        // Suki: redundant card_object_identity guards for SubjectRelation::Other + active player.
        let mut other_active_turn = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"field": "card_object_identity", "op": "truthy", "value": true},
                    {"field": "card_object_identity", "op": "ne", "value": "$source.logical_object_id"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        other_active_turn.trigger_limit = Some(json!({
            "kind": "once_per_turn",
            "schema_version": 2,
            "source_scope": "event_incarnation",
        }));
        assert!(matches!(
            lower_zone_subscription(6, &other_active_turn).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Other,
                        active_player_only: true,
                        ..
                    },
                    limit: Some(UsageLimit::OncePerTurnEventIncarnation),
                    ..
                }),
            })
        ));

        // Imperial Cosmographer: to != graveyard expands to exhaustive non-graveyard Leave zones.
        let leave_not_dies = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "to", "op": "ne", "value": "graveyard"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_zone_subscription(6, &leave_not_dies).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Other,
                        to_zones,
                        ..
                    },
                    ..
                }),
            }) if !to_zones.contains(&Zone::Graveyard)
                && to_zones.contains(&Zone::Exile)
                && to_zones.contains(&Zone::Hand)
                && to_zones.contains(&Zone::Library)
                && to_zones.contains(&Zone::Command)
        ));

        // Shard of the Void Dragon / God-Eternal Oketra: any([to == graveyard, to == exile]).
        let any_dest = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"field": "types", "op": "contains_any", "value": ["artifact"]},
                    {"any": [
                        {"field": "to", "op": "eq", "value": "graveyard"},
                        {"field": "to", "op": "eq", "value": "exile"},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_zone_subscription(6, &any_dest).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        to_zones,
                        ..
                    },
                    ..
                }),
            }) if to_zones == vec![Zone::Graveyard, Zone::Exile]
        ));

        // Psychomancer / Slagstone Refinery: self-or-other-nontoken-artifact with identity guards.
        let self_or_artifact = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"any": [
                        {"all": [
                            {"field": "card", "op": "eq", "value": "$source.ref"},
                            {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                        ]},
                        {"all": [
                            {"field": "card_object_identity", "op": "truthy", "value": true},
                            {"field": "card_object_identity", "op": "ne", "value": "$source.logical_object_id"},
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                            {"field": "token", "op": "eq", "value": false},
                            {"field": "types", "op": "contains_any", "value": ["artifact"]},
                        ]},
                    ]},
                    {"any": [
                        {"field": "to", "op": "eq", "value": "graveyard"},
                        {"field": "to", "op": "eq", "value": "exile"},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_zone_subscription(6, &self_or_artifact).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Any,
                        predicate,
                        to_zones,
                        ..
                    },
                    ..
                }),
            }) if predicate.any_of.len() == 2
                && predicate.any_of[0].is_source
                && predicate.any_of[1].exclude_source
                && predicate.any_of[1].token == Some(false)
                && to_zones == vec![Zone::Graveyard, Zone::Exile]
        ));

        // Fail-closed: identity ne without card != $source.ref is rejected.
        let dangling_identity = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "field": "card_object_identity",
                "op": "ne",
                "value": "$source.logical_object_id",
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(6, &dangling_identity).unwrap(), None);

        // Fail-closed: duplicate zone in any([to == ...]) is rejected.
        let dup_any_dest = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "to", "op": "eq", "value": "graveyard"},
                    {"field": "to", "op": "eq", "value": "graveyard"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(lower_zone_subscription(6, &dup_any_dest).unwrap(), None);
    }

    #[test]
    fn w8_perm_enter_self_graveyard_monarch_and_public_state_triggers_lower() {
        use _np_rules_native::game::artifacts::quantity::{
            OpponentGreaterMetric, PublicCondition,
        };

        // 1. Source graveyard entry (Oscorp Industries / Canoptek Tomb Sentinel / Triarch Praetorian / Treacherous Pit-Dweller).
        let gy_enter = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "from", "op": "eq", "value": "graveyard"})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            lower_entry_trigger_extension(6, &gy_enter).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        from_zone: Some(Zone::Graveyard),
                        exclude_from_zone: None,
                        active_player_only: false,
                        ..
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        ));
        assert!(lower_entry_trigger_extension(5, &gy_enter).unwrap().is_none());

        // Fail-closed: extra unknown clause on from == "graveyard" stays None.
        let gy_extra = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"all": [
                {"field": "from", "op": "eq", "value": "graveyard"},
                {"field": "unknown_flag", "op": "eq", "value": true},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_entry_trigger_extension(6, &gy_extra).unwrap().is_none());

        // 2. Unclaimed monarch (The Spear of Bashenga trigger:front:n1).
        let monarch = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "no_current_monarch", "op": "eq", "value": true})),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert!(matches!(
            lower_entry_trigger_extension(6, &monarch).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    },
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::NoCurrentMonarch,
                    }),
                    ..
                }),
            })
        ));

        // 3. Public-state intervening conditions (Resolute Archangel, Linvala, Littjara Kinseekers, Faerie Miscreant, Historian's Wisdom).
        let cases = [
            (
                json!({
                    "condition": {
                        "amount": 1, "counter_name": null,
                        "fact": "controller_below_starting_life", "fact_parameter": null,
                        "kind": "public_fact_at_least", "predicate": null,
                        "quantity": null, "schema_version": 4,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::ControllerBelowStartingLife,
            ),
            (
                json!({
                    "condition": {
                        "amount": 1, "counter_name": null,
                        "fact": "opponent_has_greater_metric", "fact_parameter": "life",
                        "kind": "public_fact_at_least", "predicate": null,
                        "quantity": null, "schema_version": 4,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::Life,
                },
            ),
            (
                json!({
                    "condition": {
                        "amount": 1, "counter_name": null,
                        "fact": "opponent_has_greater_metric", "fact_parameter": "creature_count",
                        "kind": "public_fact_at_least", "predicate": null,
                        "quantity": null, "schema_version": 4,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                },
            ),
            (
                json!({
                    "condition": {
                        "amount": 3, "counter_name": null,
                        "fact": "controller_largest_creature_type_group", "fact_parameter": null,
                        "kind": "public_fact_at_least", "predicate": null,
                        "quantity": null, "schema_version": 4,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::ControllerLargestCreatureTypeGroup { minimum: 3 },
            ),
            (
                json!({
                    "condition": {
                        "kind": "controller_has_other_named_creature",
                        "name": "Faerie Miscreant",
                        "schema_version": 1,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::ControllerHasOtherNamedCreature {
                    name: "Faerie Miscreant".to_string(),
                },
            ),
            (
                json!({
                    "condition": {
                        "attachment": {
                            "kind": "source_attachment",
                            "relation": "enchanted_object",
                            "required_card_type": "creature",
                            "schema_version": 2,
                        },
                        "kind": "attached_creature_has_greatest_power",
                        "schema_version": 1,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                }),
                PublicCondition::AttachedCreatureHasGreatestPower,
            ),
        ];
        for (cond, expected) in cases {
            let ab = make_ability(
                "permanent.enter.self",
                "battlefield",
                Some(cond),
                &[
                    COVERAGE_FRAGMENT,
                    COVERAGE_INTERVENING,
                    COVERAGE_PUBLIC_STATE_INTERVENING,
                ],
            );
            let lowered = lower_entry_trigger_extension(6, &ab).unwrap();
            assert_eq!(
                lowered,
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            predicate: battlefield_predicate(),
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: Some(InterveningCondition::Public {
                            condition: expected,
                        }),
                    }),
                })
            );
        }
    }
}
