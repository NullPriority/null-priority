//! Exact keyword closure for authenticated rule results and occurrence observers.

use super::{AbilityDefinition, AbilityIR, AbilityKind, BTreeSet, Operation, exact_span};
use np_card_program::artifacts::activation::{ActivationAccess, ActivationResult, ActivationTiming};
use np_card_program::artifacts::cast_permissions::CastPermission;
use np_card_program::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use np_card_program::artifacts::{
    CardType, ControllerRelation, CounterKind, ObjectPredicate, RecipientBinding, TargetRequirement, TriggerEvent,
};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::event_spec::LibraryTiming;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

pub(super) fn reconcile(
    text: &str, line: &str, ability: &AbilityDefinition, source: &AbilityIR,
    expected: &BTreeSet<String>, actual: &mut BTreeSet<String>,
    hooks: &crate::KeywordDispatchHooks,
) {
    if source.trust_level != "trusted" || source.requires_arbiter
        || !exact_span(source, text, line.chars().count()) || ability.has_mode_shape()
        || !ability.target_groups.is_empty()
    {
        return;
    }
    for (keyword, recognizes) in [
        ("goad", subtype_goad as fn(&str, &AbilityDefinition, &AbilityIR, &crate::KeywordDispatchHooks) -> bool),
        ("prepared", targeted_preparation),
        ("sarcophagus", paid_graveyard_caption),
        ("explore", explore_observer),
        ("connive", connive_observer),
    ] {
        if expected.contains(keyword) && recognizes(line, ability, source, hooks) {
            actual.insert(keyword.into());
        }
    }
}

fn subtype_goad(line: &str, ability: &AbilityDefinition, source: &AbilityIR, _hooks: &crate::KeywordDispatchHooks) -> bool {
    const HANDLER: &str = "continuous.anthem.subtype-goad.v1";
    let [handler] = source.handlers.as_slice() else { return false; };
    if handler["handler_id"] != HANDLER || handler["schema_version"] != 1
        || source.template_id() != Some("continuous-subtype-goad-anthem-v1")
        || !source.has_capability("combat.goad.fixed_instruction")
        || !ability.instructions.is_empty() || !ability.targets.is_empty() || ability.costs.is_some()
        || !line.split(" (").next().is_some_and(|clause| clause.ends_with(" and are goaded."))
    { return false; }
    let Some(subtype) = handler["subtype"].as_str() else { return false; };
    let Some(power) = handler["power"].as_i64().and_then(|n| i32::try_from(n).ok()) else { return false; };
    let Some(toughness) = handler["toughness"].as_i64().and_then(|n| i32::try_from(n).ok()) else { return false; };
    matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
        if modifier.condition.is_none()
            && modifier.base.recipients == (RecipientBinding::Battlefield { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                subtypes_any: vec![subtype.into()], ..Default::default()
            }})
            && modifier.base.modifier == (Modifier { power, toughness, ..Default::default() })
            && modifier.declaration_rules == [DeclarationRestriction::GoadedWithoutGoader])
}

fn targeted_preparation(line: &str, ability: &AbilityDefinition, source: &AbilityIR, _hooks: &crate::KeywordDispatchHooks) -> bool {
    source.template_id() == Some("target-creature-become-prepared-v1")
        && source.has_capability("card.preparation.target_creature")
        && source.has_capability("target.revalidate_resolution")
        && source.effects == [serde_json::json!({"op":"target_creature_become_prepared","card":"$target.0"})]
        && line.split(" (").next() == Some("{3}, {T}: Target creature becomes prepared.")
        && ability.costs.is_none()
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority && activation.result == ActivationResult::Stack
                && activation.cost.tap_source && !activation.cost.sacrifice_source
                && !activation.cost.untap_source && !activation.cost.discard_source && !activation.cost.exile_source
                && !activation.cost.has_non_mana_payment()
                && activation.requirements.is_empty() && activation.spend_restriction.is_none()
                && activation.cost.mana.generic == 3 && activation.cost.mana.colored == [0; 6])
        && (ability.targets == [TargetRequirement::Creature]
            || matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                if *predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
                }))
        && ability.instructions == [Operation::PrepareTarget { target: 0 }]
}

fn paid_graveyard_caption(line: &str, ability: &AbilityDefinition, source: &AbilityIR, _hooks: &crate::KeywordDispatchHooks) -> bool {
    let [handler] = source.handlers.as_slice() else { return false; };
    source.template_id() == Some("self-graveyard-fixed-payment-v1")
        && handler["handler_id"] == "permission.cast.self-graveyard-fixed-payment.v1"
        && source.has_capability("casting.additional_cost.zone_change.fixed_exile")
        && line == "Sarcophagus — You may cast this card from your graveyard by exiling another creature card from your graveyard in addition to paying its other costs."
        && ability.instructions.is_empty() && ability.targets.is_empty() && ability.costs.is_none()
        && matches!(&ability.kind, AbilityKind::CastPermission { permission: CastPermission::GraveyardPaid {
            mana: None, life: 0, creature_surcharge: false,
            selected: Some(SelectedCost { operation: SelectedOperation::Exile, access: PayerAccess::OwnGraveyard,
                source_relation: SourceRelation::Another, count: 1, predicate: Some(predicate) }),
        }} if *predicate == ObjectPredicate {
            zones: vec![Zone::Graveyard], types_all: vec![CardType::Creature], ..Default::default()
        })
}

fn explore_observer(_line: &str, ability: &AbilityDefinition, source: &AbilityIR, hooks: &crate::KeywordDispatchHooks) -> bool {
    (hooks.explore_result_trigger)(source).is_some_and(|(_, operation)| {
        ability.targets.is_empty() && ability.costs.is_none() && ability.instructions == [operation]
            && (hooks.lower_library_action_trigger)(6, source).is_ok_and(|kind| kind == ability.kind)
    })
}

fn connive_observer(line: &str, ability: &AbilityDefinition, source: &AbilityIR, hooks: &crate::KeywordDispatchHooks) -> bool {
    use np_card_program::artifacts::trigger::PlayerRelation;
    use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    line == "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control."
        && source.template_id() == Some("controlled-creature-connive-counter-each-villain-v1")
        && source.has_capability("trigger.connive.controlled_creature_counters_each_villain")
        && ability.targets.is_empty() && ability.costs.is_none()
        && (hooks.lower_library_action_trigger)(6, source).is_ok_and(|kind| kind == ability.kind)
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
            intervening: None, timing: Timing::Library {
                action: LibraryTiming::ConnivingCreatureController, player: PlayerRelation::Controller,
            },
        })})
        && matches!(ability.instructions.as_slice(),
            [Operation::PlaceCountersOnSet { predicate, kind: CounterKind::PlusOnePlusOne, count: 1 }]
            if *predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                subtypes_all: vec!["villain".into()], ..Default::default()
            })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{Value, json};

    #[test]
    fn paid_and_static_keyword_witnesses_reject_changed_price_or_scope() {
        let prepare: AbilityIR = serde_json::from_value(json!({
            "provenance":{"template_id":"target-creature-become-prepared-v1"},
            "capability_dependencies":["card.preparation.target_creature","target.revalidate_resolution"],
            "effects":[{"op":"target_creature_become_prepared","card":"$target.0"}]
        })).unwrap();
        let activation: np_card_program::artifacts::ActivationSpec = serde_json::from_value(json!({
            "timing":"priority", "cost":{"mana":{"generic":3,"colored":[0,0,0,0,0,0]},
                "tap_source":true,"sacrifice_source":false}, "result":{"kind":"stack"}
        })).unwrap();
        let mut host = crate::make_ability(
            "fixture:prepare".into(), AbilityKind::Activated { activation },
            vec![TargetRequirement::Creature], vec![Operation::PrepareTarget { target:0 }], None, vec![], None,
        );
        let clause = "{3}, {T}: Target creature becomes prepared.";
        assert!(targeted_preparation(clause, &host, &prepare, &crate::noop_hooks()));
        let AbilityKind::Activated { activation } = &mut host.kind else { unreachable!(); };
        activation.cost.tap_source = false;
        assert!(!targeted_preparation(clause, &host, &prepare, &crate::noop_hooks()));

        let source: AbilityIR = serde_json::from_value(json!({
            "capability_dependencies":["casting.additional_cost.zone_change.fixed_exile"],
            "provenance":{"template_id":"self-graveyard-fixed-payment-v1"},
            "handlers":[{"handler_id":"permission.cast.self-graveyard-fixed-payment.v1"}]
        })).unwrap();
        let mut host = crate::make_ability(
            "fixture:cast-right".into(), AbilityKind::CastPermission { permission: CastPermission::GraveyardPaid {
                mana:None,life:0,creature_surcharge:false,
                selected:Some(SelectedCost { operation:SelectedOperation::Exile, access:PayerAccess::OwnGraveyard,
                    source_relation:SourceRelation::Another,count:1,predicate:Some(ObjectPredicate {
                        types_all:vec![CardType::Creature], zones:vec![Zone::Graveyard], ..Default::default()
                    })
                })
            }}, vec![],vec![],None,vec![],None,
        );
        let caption = "Sarcophagus — You may cast this card from your graveyard by exiling another creature card from your graveyard in addition to paying its other costs.";
        assert!(paid_graveyard_caption(caption,&host,&source,&crate::noop_hooks()));
        let AbilityKind::CastPermission { permission: CastPermission::GraveyardPaid { selected:Some(term), .. } }
            = &mut host.kind else { unreachable!(); };
        term.count = 2;
        assert!(!paid_graveyard_caption(caption,&host,&source,&crate::noop_hooks()));

        let source: AbilityIR = serde_json::from_value(json!({
            "provenance":{"template_id":"continuous-subtype-goad-anthem-v1"},
            "capability_dependencies":["combat.goad.fixed_instruction"],
            "handlers":[{"handler_id":"continuous.anthem.subtype-goad.v1","schema_version":1,
                "subtype":"tribble","power":1,"toughness":0}]
        })).unwrap();
        let kind: AbilityKind = serde_json::from_value(json!({"kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"battlefield","predicate":{"zones":["battlefield"],
                "types_all":["creature"],"subtypes_any":["tribble"]}},"modifier":{"power":1,"toughness":0}},
            "declaration_rules":[{"kind":"goaded_without_goader"}]
        }})).unwrap();
        let mut host = crate::make_ability("fixture:anthem".into(),kind,vec![],vec![],None,vec![],None);
        let clause = "All Tribbles get +1/+0 and are goaded.";
        assert!(subtype_goad(clause,&host,&source,&crate::noop_hooks()));
        let AbilityKind::QualifiedContinuous { modifier } = &mut host.kind else { unreachable!(); };
        modifier.declaration_rules.clear();
        assert!(!subtype_goad(clause,&host,&source,&crate::noop_hooks()));
    }

    fn observer_fixture(event: &str, template: &str, caps: &[&str], condition: Value, effects: Vec<Value>) -> AbilityIR {
        serde_json::from_value(json!({
            "event":event,"active_zone":"battlefield","trust_level":"trusted",
            "coverage":["current_ability_fragment_required"],
            "provenance":{"template_id":template},"capability_dependencies":caps,
            "event_condition":condition,"effects":effects
        })).unwrap()
    }

    #[test]
    fn observer_keyword_witnesses_require_actual_result_and_controller_filters() {
        let explore = observer_fixture("creature.explores", "land-result-fixture",
            &["trigger.event.creature_explores", "trigger.placement.apnap",
                "trigger.creature_explores_land.optional_hand_land_tapped"],
            json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"result","op":"eq","value":"land_revealed"}]}),
            vec![json!({"op":"p2_b2_09_nicanzil_explore_land_put_tapped","p2_b2_09_version":1})],
        );
        let (_, result) = (
            LibraryTiming::ExploringCreatureControllerLand,
            Operation::SelectFromHand {
                instruction: np_card_program::artifacts::HandSelection::PutLandTapped,
            },
        );
        let mut hooks = crate::noop_hooks();
        hooks.explore_result_trigger = |src| {
            (src.event == "creature.explores").then_some((
                LibraryTiming::ExploringCreatureControllerLand,
                Operation::SelectFromHand {
                    instruction: np_card_program::artifacts::HandSelection::PutLandTapped,
                },
            ))
        };
        hooks.lower_library_action_trigger = |_, src| match src.event.as_str() {
            "creature.explores" => Ok(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Library {
                        action: LibraryTiming::ExploringCreatureControllerLand,
                        player: np_card_program::artifacts::trigger::PlayerRelation::Controller,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }),
            "permanent.connives" => Ok(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Library {
                        action: LibraryTiming::ConnivingCreatureController,
                        player: np_card_program::artifacts::trigger::PlayerRelation::Controller,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }),
            _ => Err(np_lowering_input::context::LoweringError::native("unexpected")),
        };
        use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
        let kind = (hooks.lower_library_action_trigger)(6, &explore).unwrap();
        let mut host = crate::make_ability("fixture:explore".into(),kind,vec![],vec![result],None,vec![],None);
        assert!(explore_observer("",&host,&explore, &hooks));
        host.instructions = vec![Operation::Draw { amount:1 }];
        assert!(!explore_observer("",&host,&explore, &hooks));

        let connive = observer_fixture("permanent.connives","controlled-creature-connive-counter-each-villain-v1",
            &["hand.connive.fixed_count","trigger.connive.controlled_creature_counters_each_villain",
                "trigger.effect.fixed_event","trigger.placement.apnap"],
            json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"conniver_is_creature","op":"eq","value":true}]}),
            vec![json!({"op":"place_counters_on_set"})],
        );
        let kind = (hooks.lower_library_action_trigger)(6, &connive).unwrap();
        let mut host = crate::make_ability("fixture:connive".into(),kind,vec![],
            vec![Operation::PlaceCountersOnSet { predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],controller:ControllerRelation::ContextController,
                subtypes_all:vec!["villain".into()],..Default::default()
            },kind:CounterKind::PlusOnePlusOne,count:1 }],None,vec![],None,
        );
        let line = "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control.";
        assert!(connive_observer(line,&host,&connive, &hooks));
        let Operation::PlaceCountersOnSet { predicate,.. } = &mut host.instructions[0] else { unreachable!(); };
        predicate.controller = ControllerRelation::Any;
        assert!(!connive_observer(line,&host,&connive, &hooks));
    }
}
