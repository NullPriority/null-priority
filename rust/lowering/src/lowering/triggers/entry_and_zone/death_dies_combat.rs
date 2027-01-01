//! Death and zone-departure lowering split from `w8_trig_dies_combat.rs`.

use serde_json::Value;

use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, PowerBound, SeatRelation,
};
use _np_rules_native::game::artifacts::{CardType, TriggerEvent};
use _np_rules_native::game::events::death_observers::{
    DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
};
use _np_rules_native::game::events::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{parse_card_type, parse_keyword};
use crate::lowering::triggers::combat::damage_dies_combat::{
    as_exact_predicate, flatten_all_clauses, parse_i32_strict, parse_string_array,
    parse_u32_strict, push_unique, strict_eq_bool, strict_eq_str,
};

fn parse_source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

/// Lossless conjunction matcher for `creature.dies`, `permanent.graveyard`, and
/// `permanent.leave` (when `require_to_graveyard` is true and exact `to == "graveyard"`
/// is present). Maps onto `TriggerEvent::Subscription(Subscription { timing: Timing::Zone { .. } })`.
pub(crate) fn lower_zone_subscription_exact(
    ability: &AbilityIR,
    condition: &Value,
    transition: ZoneTiming,
    allowed_active_zones: &[&str],
    require_to_graveyard: bool,
) -> LoweringResult<Option<TriggerEvent>> {
    if !allowed_active_zones.contains(&ability.active_zone.as_str()) {
        return Ok(None);
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return Ok(None);
    };

    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..Default::default()
    };
    let mut subject = SubjectRelation::Any;
    let mut token: Option<bool> = None;
    let mut saw_to_graveyard = false;
    let mut saw_narrowing = false;

    for clause in clauses {
        // Support `{"not": {"field": "types" | "keywords" | "subtypes", "op": "contains_any", "value": [...]}}`
        // De Morgan's law makes negated `contains_any` strictly equivalent to `*_none`.
        if clause.len() == 1
            && let Some(inner_val) = clause.get("not")
        {
            let Some(inner_obj) = inner_val.as_object() else {
                return Ok(None);
            };
            let Some((field, op, value)) = as_exact_predicate(inner_obj) else {
                return Ok(None);
            };
            if op != "contains_any" {
                return Ok(None);
            }
            let Some(names) = parse_string_array(value) else {
                return Ok(None);
            };
            match field {
                "types" => {
                    for name in names {
                        let Ok(card_type) = parse_card_type(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.types_none, card_type);
                    }
                }
                "keywords" => {
                    for name in names {
                        let Ok(keyword) = parse_keyword(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.keywords_none, keyword);
                    }
                }
                "subtypes" => {
                    for name in names {
                        push_unique(&mut predicate.subtypes_none, name);
                    }
                }
                _ => return Ok(None),
            }
            saw_narrowing = true;
            continue;
        }

        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };

        match (field, op) {
            ("from", "eq") if strict_eq_str(value, "battlefield") => {}
            ("to", "eq") if require_to_graveyard && strict_eq_str(value, "graveyard") => {
                saw_to_graveyard = true;
            }
            ("card", "eq") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Other {
                    return Ok(None);
                }
                subject = SubjectRelation::Source;
                saw_narrowing = true;
            }
            ("card", "ne") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Source {
                    return Ok(None);
                }
                subject = SubjectRelation::Other;
                saw_narrowing = true;
            }
            ("owner", "eq") => {
                let relation = match value.as_str() {
                    Some("$source.controller") => SeatRelation::ContextController,
                    Some("$source.owner") => SeatRelation::SourceOwner,
                    _ => return Ok(None),
                };
                if predicate.owner.is_some() && predicate.owner != Some(relation) {
                    return Ok(None);
                }
                predicate.owner = Some(relation);
                saw_narrowing = true;
            }
            ("owner", "ne") if strict_eq_str(value, "$source.controller") => {
                if predicate.owner.is_some() && predicate.owner != Some(SeatRelation::Opponent) {
                    return Ok(None);
                }
                predicate.owner = Some(SeatRelation::Opponent);
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "eq")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::Opponent {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::ContextController;
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "ne")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::ContextController {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::Opponent;
                saw_narrowing = true;
            }
            ("types", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    let Ok(card_type) = parse_card_type(&name) else {
                        return Ok(None);
                    };
                    push_unique(&mut predicate.types_any, card_type);
                }
                saw_narrowing = true;
            }
            ("subtypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    push_unique(&mut predicate.subtypes_any, name);
                }
                saw_narrowing = true;
            }
            ("supertypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() != 1 {
                    return Ok(None);
                }
                if names[0] == "legendary" {
                    if predicate.legendary == Some(false) {
                        return Ok(None);
                    }
                    predicate.legendary = Some(true);
                } else {
                    push_unique(&mut predicate.supertypes_all, names[0].clone());
                }
                saw_narrowing = true;
            }
            ("keywords", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                // Only lossless when there is a single keyword (otherwise `any` != `all`).
                if names.len() != 1 {
                    return Ok(None);
                }
                let Ok(keyword) = parse_keyword(&names[0]) else {
                    return Ok(None);
                };
                push_unique(&mut predicate.keywords_all, keyword);
                saw_narrowing = true;
            }
            ("token", "eq") => {
                let Some(flag) = value.as_bool() else {
                    return Ok(None);
                };
                if token.is_some() && token != Some(flag) {
                    return Ok(None);
                }
                token = Some(flag);
                saw_narrowing = true;
            }
            ("token", "falsy") if strict_eq_bool(value, true) => {
                if token == Some(true) {
                    return Ok(None);
                }
                token = Some(false);
                saw_narrowing = true;
            }
            ("token", "truthy") if strict_eq_bool(value, true) => {
                if token == Some(false) {
                    return Ok(None);
                }
                token = Some(true);
                saw_narrowing = true;
            }
            ("token", "in") => {
                let Some(arr) = value.as_array() else {
                    return Ok(None);
                };
                if arr.is_empty() {
                    return Ok(None);
                }
                let mut saw_false = false;
                let mut saw_true = false;
                for item in arr {
                    match item.as_bool() {
                        Some(false) => saw_false = true,
                        Some(true) => saw_true = true,
                        None => return Ok(None),
                    }
                }
                match (saw_false, saw_true) {
                    (true, false) => {
                        if token == Some(true) {
                            return Ok(None);
                        }
                        token = Some(false);
                        saw_narrowing = true;
                    }
                    (false, true) => {
                        if token == Some(false) {
                            return Ok(None);
                        }
                        token = Some(true);
                        saw_narrowing = true;
                    }
                    (true, true) => {
                        // Tautology (matches both tokens and nontokens).
                    }
                    (false, false) => return Ok(None),
                }
            }
            ("power", "lte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtMost(bound));
                saw_narrowing = true;
            }
            ("power", "gte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtLeast(bound));
                saw_narrowing = true;
            }
            ("mana_value", "eq" | "lte" | "gte") => {
                let Some(bound) = parse_u32_strict(value) else {
                    return Ok(None);
                };
                if predicate.mana_value.is_some() {
                    return Ok(None);
                }
                predicate.mana_value = Some(match op {
                    "eq" => ManaValueFilter::Equal(bound),
                    "lte" => ManaValueFilter::AtMost(bound),
                    "gte" => ManaValueFilter::AtLeast(bound),
                    _ => unreachable!(),
                });
                saw_narrowing = true;
            }
            _ => return Ok(None),
        }
    }

    if require_to_graveyard && !saw_to_graveyard {
        return Ok(None);
    }
    if !saw_narrowing {
        return Ok(None);
    }

    // For `creature.dies`, ensure creature type is enforced without dropping existing `types_any`.
    if transition == ZoneTiming::Dies
        && predicate.types_any.is_empty()
        && predicate.types_all.is_empty()
    {
        predicate.types_any.push(CardType::Creature);
    }

    if predicate.validate().is_err() {
        return Ok(None);
    }

    // For `creature.dies` from graveyard, `Timing::Zone` rejects `SourceRoster::Graveyard`.
    // When only `owner == $source.owner` (plus optional `card != $source.ref`, which is
    // tautological under CR 400.7 because a graveyard observer is never on the battlefield),
    // map losslessly onto `TriggerEvent::DiesObserverFiltered`.
    if transition == ZoneTiming::Dies
        && source == SourceRoster::Graveyard
        && matches!(subject, SubjectRelation::Any | SubjectRelation::Other)
        && predicate.owner == Some(SeatRelation::SourceOwner)
        && predicate.controller == ControllerRelation::Any
        && predicate.types_any == [CardType::Creature]
        && predicate.types_all.is_empty()
        && predicate.types_none.is_empty()
        && predicate.subtypes_any.is_empty()
        && predicate.subtypes_none.is_empty()
        && predicate.supertypes_all.is_empty()
        && predicate.keywords_all.is_empty()
        && predicate.keywords_none.is_empty()
        && predicate.power.is_none()
        && predicate.mana_value.is_none()
        && predicate.legendary.is_none()
        && token.is_none()
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Graveyard,
            filter: DiesObserverFilter {
                subject: DiesSubjectFilter::Any,
                require_creature: true,
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        };
        return if event.is_closed() {
            Ok(Some(event))
        } else {
            Ok(None)
        };
    }

    let event = TriggerEvent::Subscription(Subscription {
        source,
        timing: Timing::Zone {
            transition,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::triggers::combat::damage_dies_combat::{
        MissingTriggerVariant, classify_missing_trigger, lower_w8_trig_dies_combat,
    };
    use serde_json::json;

    fn make_ability(event: &str, active_zone: &str, condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            key: format!("test:{event}"),
            ability_id: "trigger:front:n1".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition: condition,
            ..Default::default()
        }
    }

    #[test]
    fn lowers_permanent_graveyard_losslessly() {
        // Kothophed / Patron of the Nezumi
        let kothophed = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
        );
        let ev = lower_w8_trig_dies_combat(6, &kothophed).unwrap().unwrap();
        assert!(matches!(
            ev,
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    token: None,
                    ..
                },
                ..
            })
        ));

        // Prowess of the Fair
        let prowess = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &prowess).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: Some(false),
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_any, vec!["elf".to_string()]);
                assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Shirei, Shizo's Caretaker (nested `all`)
        let shirei = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "power", "op": "lte", "value": 1}
                    ]},
                    {"field": "owner", "op": "eq", "value": "$source.controller"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &shirei).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        predicate,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.power, Some(PowerBound::AtMost(1)));
                assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
            }
            other => panic!("unexpected event: {other:?}"),
        }
    }

    #[test]
    fn lowers_permanent_leave_to_graveyard_and_rejects_other_destinations() {
        // Alabaster Dragon
        let alabaster = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "to", "op": "eq", "value": "graveyard"}
                ]
            })),
        );
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &alabaster).unwrap().unwrap(),
            TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Source,
                    ..
                },
                ..
            })
        ));

        // Yomiji, Who Bars the Way
        let yomiji = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
                    {"field": "to", "op": "eq", "value": "graveyard"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &yomiji).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        subject: SubjectRelation::Other,
                        predicate,
                        ..
                    },
                ..
            }) => assert_eq!(predicate.legendary, Some(true)),
            other => panic!("unexpected event: {other:?}"),
        }

        // Soulherder (to exile) must fail closed
        let soulherder = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "to", "op": "eq", "value": "exile"}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &soulherder).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &soulherder).unwrap().variant,
            MissingTriggerVariant::LeaveToNonGraveyardDestination
        );
    }

    #[test]
    fn lowers_nether_traitor_from_graveyard_and_rejects_grakmaw() {
        // Subscription::validate() rejects SourceRoster::Graveyard on Timing::Zone,
        // so lower_w8_trig_dies_combat maps Nether Traitor losslessly onto
        // TriggerEvent::DiesObserverFiltered { source: SourceRoster::Graveyard, .. }
        // (card != $source.ref is tautological under CR 400.7 for a graveyard observer).
        let nether = make_ability(
            "creature.dies",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.owner"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        assert_eq!(
            lower_w8_trig_dies_combat(6, &nether).unwrap(),
            Some(TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard,
                filter: DiesObserverFilter {
                    subject: DiesSubjectFilter::Any,
                    require_creature: true,
                    owner: DiesOwnerRelation::SourceOwner,
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            })
        );

        let grakmaw = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &grakmaw).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &grakmaw).unwrap().variant,
            MissingTriggerVariant::DiesOtherSubjectWithCounter
        );
    }

    #[test]
    fn lowers_luminous_broodmoth_negated_keyword_dies_trigger() {
        use _np_rules_native::game::artifacts::Keyword;

        // Luminous Broodmoth (real corpus shape)
        let broodmoth = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "keywords", "op": "contains_any", "value": ["flying"]}},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &broodmoth).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Any,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.keywords_none, vec![Keyword::Flying]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }
    }

    #[test]
    fn lowers_negated_subtypes_and_mana_value_bounds_losslessly() {
        let ab = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "subtypes", "op": "contains_any", "value": ["human"]}},
                    {"field": "mana_value", "op": "gte", "value": 4}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &ab).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        predicate,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_none, vec!["human".to_string()]);
                assert_eq!(predicate.mana_value, Some(ManaValueFilter::AtLeast(4)));
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Duplicate mana_value bounds fail closed rather than overwriting.
        let dup = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "mana_value", "op": "gte", "value": 2},
                    {"field": "mana_value", "op": "lte", "value": 4}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &dup).unwrap(), None);

        // Negative mana_value fails closed.
        let neg = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "mana_value", "op": "eq", "value": -1})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &neg).unwrap(), None);
    }

    #[test]
    fn unknown_conjunct_never_drops_clauses() {
        let ab = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "ne", "value": "$source.controller"},
                    {"field": "some_future_guard", "op": "eq", "value": true}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &ab).unwrap(), None);
    }

    #[test]
    fn lowers_previous_controller_dies_trigger_and_rejects_garna_state_version() {
        // Diregraf Captain / Plague Belcher (real corpus shape)
        let diregraf = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &diregraf).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.subtypes_any, vec!["zombie".to_string()]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Siege Veteran (real corpus shape with token: falsy)
        let siege_veteran = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["soldier"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &siege_veteran)
            .unwrap()
            .unwrap()
        {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: Some(false),
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_any, vec!["soldier".to_string()]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Conflicting controller and previous_controller fail closed.
        let conflict = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "previous_controller", "op": "ne", "value": "$source.controller"}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &conflict).unwrap(), None);

        // Garna, Bloodfist of Keld carries permanent_state_version == 1 and must fail closed.
        let garna = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "permanent_state_version", "op": "eq", "value": 1}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &garna).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &garna).unwrap().variant,
            MissingTriggerVariant::PermanentStateSnapshotFilter
        );
    }

    #[test]
    fn handles_token_in_boolean_set_losslessly() {
        let with_ctrl = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "in", "value": [false, true]}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &with_ctrl).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        let only_false = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "token", "op": "in", "value": [false]})),
        );
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &only_false).unwrap().unwrap(),
            TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    token: Some(false),
                    ..
                },
                ..
            })
        ));

        // Tautology alone does not narrow and returns None.
        let tautology_only = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "token", "op": "in", "value": [false, true]})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &tautology_only).unwrap(), None);
    }
}
