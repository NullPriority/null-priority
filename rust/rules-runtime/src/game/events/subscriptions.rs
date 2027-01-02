//! Thin shim forwarding to `np_rules_host_events::facades::subscriptions`.

use super::host_core::RuntimeEventsCoreHost as H;
use super::{EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::layers::{CharacteristicFacts, MatchContext};
use crate::game::state::{ObjectRef, SeatId, State};
use np_rules_host_events::facades::subscriptions as f;
use std::collections::BTreeMap;

pub use np_card_program::event_spec::subscriptions::*;
pub use np_rules_events_core::subscriptions::{
    DrawHistoryExt, DrawMode, LibraryTimingRuntime, Observer, StepPlayerRuntime,
    SubscriptionContext, TriggerUsageExt, ZoneDetailsSubscriptionsExt, ZoneMember,
    is_first_postcombat_main_of_turn, match_actual_step, match_actual_step_in_state,
    matches_attachment_changed, matches_card_cycled, matches_counter_placed,
    matches_counter_removed, matches_cycled, matches_discard, matches_draw, matches_land_played,
    matches_self_became_monstrous, matches_self_exerted, matches_self_exploited,
};
pub use np_rules_state_data::events::subscriptions::{
    BoundMember, DrawCounts, DrawFacts, DrawHistory, EntryPaidMethod, PaidEntryCopyReceipt,
    TriggerUsage, UsageKey, ZoneDetails,
};

pub(crate) fn opponent_has_more_lands(state: &State, catalog: &Catalog, controller: SeatId) -> Result<bool, EventError> { f::opponent_has_more_lands(&H, state, catalog, controller) }
pub(crate) trait InterveningConditionRuntime { fn holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, EventError>; }
impl InterveningConditionRuntime for InterveningCondition {
    fn holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, EventError> { f::intervening_condition_holds(&H, self, state, catalog, context) }
}
pub(crate) trait SubscriptionRuntime { fn state_condition_holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, crate::game::wire::Error>; }
impl SubscriptionRuntime for Subscription {
    fn state_condition_holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, crate::game::wire::Error> { f::subscription_state_condition_holds(&H, self, state, catalog, context) }
}
pub fn match_zone_batch(subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>]) -> Result<Vec<SubscriptionContext>, EventError> { f::match_zone_batch(&H, subscription, observer, window, members) }
pub(super) fn match_zone_batch_with_counters<'a>(subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>], counters_before: impl Fn(EventId, ObjectRef) -> Option<&'a BTreeMap<String, u32>>) -> Result<Vec<SubscriptionContext>, EventError> { f::match_zone_batch_with_counters(&H, subscription, observer, window, members, counters_before) }
pub(super) fn matches_spell_cast_base(timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_base(&H, timing, source, controller, facts) }
pub(super) fn matches_spell_cast_base_with_state(state: &State, catalog: &Catalog, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_base_with_state(&H, state, catalog, timing, source, controller, facts) }
pub fn matches_spell_cast_facts(timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_facts(&H, timing, source, controller, facts) }

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation};
    use crate::game::artifacts::{
        CardType, ControllerRelation, ManaColor, ObjectPredicate, TriggerEvent,
    };
    use crate::game::events::event_context::ZoneChangeParticipants;
    use crate::game::scheduler::Step;
    use crate::game::state::{ObjectId, Zone};

    fn matches_counter_placed(
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        subject_facts: &CharacteristicFacts,
        counter: &str,
        amount: u32,
        actor: Option<SeatId>,
    ) -> bool {
        super::matches_counter_placed(
            &super::super::host_core::RuntimeEventsCoreHost,
            timing,
            source,
            controller,
            subject_facts,
            counter,
            amount,
            actor,
        )
    }

    fn matches_counter_removed(
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        subject_facts: &CharacteristicFacts,
        counter: &str,
        before: u32,
        after: u32,
    ) -> bool {
        super::matches_counter_removed(
            &super::super::host_core::RuntimeEventsCoreHost,
            timing,
            source,
            controller,
            subject_facts,
            counter,
            before,
            after,
        )
    }

    fn matches_attachment_changed(
        timing: &Timing,
        source: ObjectRef,
        controller: SeatId,
        attachment_facts: &CharacteristicFacts,
        target_is_player: bool,
    ) -> bool {
        super::matches_attachment_changed(
            &super::super::host_core::RuntimeEventsCoreHost,
            timing,
            source,
            controller,
            attachment_facts,
            target_is_player,
        )
    }

    fn reference(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    #[test]
    fn owner_draw_checks_live_zone_and_ordinal() {
        let owner = SeatId(0);
        let observer = Observer { source: reference(1, 2), owner, controller: owner, zone: Zone::Graveyard };
        let facts = DrawFacts { turn: 1, ordinal: 3, own_step_ordinal: None };
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Draw { player: PlayerRelation::Controller, ordinal: Some(3) },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        };
        assert!(sub.requires_v6() && sub.validate().is_ok());
        assert!(matches_draw(&sub, observer, owner, facts));
        assert!(!matches_draw(&sub, observer, SeatId(1), facts));
        assert!(!matches_draw(&sub, observer, owner, DrawFacts { ordinal: 2, ..facts }));
        assert!(!matches_draw(&sub, Observer { zone: Zone::Battlefield, ..observer }, owner, facts));
        sub.timing = Timing::Draw { player: PlayerRelation::Any, ordinal: None };
        assert!(sub.validate().is_err());
        sub.timing = Timing::AttachedPlayerDraw;
        assert!(sub.validate().is_err());
        sub.source = SourceRoster::Battlefield;
        assert!(sub.validate().is_ok() && sub.requires_v6());
        assert!(!matches_draw(&sub, observer, owner, facts));
    }

    fn creature(id: u64, controller: SeatId) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: reference(id, 2),
            zone: Zone::Battlefield,
            controller,
            name: "fixture".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: None,
        }
    }

    #[test]
    fn departure_counter_snapshot_is_member_specific_and_missing_is_not_empty() {
        use crate::game::artifacts::object_predicate::{CounterMinimumFilter, ObjectStatePredicate};
        use std::collections::BTreeMap;
        let observer = Observer {
            source: reference(1, 2), controller: SeatId(0), owner: SeatId(0), zone: Zone::Battlefield,
        };
        let rows = [creature(2, SeatId(0)), creature(3, SeatId(0)), creature(4, SeatId(0))];
        let members: Vec<_> = rows.iter().enumerate().map(|(i, facts)| ZoneMember {
            event: EventId(10 + i as u64), origin: Zone::Battlefield, destination: Zone::Graveyard,
            before: Some(facts), arrival: None, token: false, mana_value: None, commander_owner: None,
            kicked_entry: false, paid_entry_copy: None, equipped: None, sacrificed: false,
            participants: None, active_player: None,
        }).collect();
        let coin = BTreeMap::from([("coin".to_owned(), 1u32)]);
        let empty = BTreeMap::new();
        for (filter, expected) in [
            (ObjectStatePredicate { has_any_counter: Some(true), ..Default::default() }, Some(10)),
            (ObjectStatePredicate { has_any_counter: Some(false), ..Default::default() }, Some(11)),
            (ObjectStatePredicate { counter_minimum: Some(CounterMinimumFilter {
                counter_name: "coin".into(), minimum: 1,
            }), ..Default::default() }, Some(10)),
            (ObjectStatePredicate { counter_minimum: Some(CounterMinimumFilter {
                counter_name: "+1/+1".into(), minimum: 1,
            }), ..Default::default() }, None),
        ] {
            let subscription = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Leave, subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], state_predicate: Some(filter), ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            };
            subscription.validate().unwrap();
            let window = ObservationWindow::BeforeDeparture;
            let result = match_zone_batch_with_counters(&subscription, observer, window, &members,
                |event, prior| match event.0 {
                    10 if prior == rows[0].reference => Some(&coin),
                    11 if prior == rows[1].reference => Some(&empty),
                    _ => None,
                }).unwrap();
            let expected: Vec<_> = expected.into_iter().map(|id| SubscriptionContext::Zone {
                members: vec![BoundMember { event: EventId(id), subject: rows[(id - 10) as usize].reference }],
            }).collect();
            assert_eq!(result, expected);
            assert!(match_zone_batch(&subscription, observer, window, &members).unwrap().is_empty());
        }
    }

    #[test]
    fn prior_death_cohort_uses_actual_graveyard_routes_and_excludes_source() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: SeatId(2),
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::OneOrMore,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        subscription.validate().unwrap();
        let rows = [
            creature(1, controller),
            creature(2, controller),
            creature(3, controller),
            creature(4, SeatId(1)),
            creature(5, controller),
        ];
        let members: Vec<_> = rows
            .iter()
            .enumerate()
            .map(|(index, facts)| ZoneMember {
                event: EventId(index as u64 + 10),
                origin: Zone::Battlefield,
                destination: if index == 2 {
                    Zone::Exile
                } else {
                    Zone::Graveyard
                },
                before: Some(facts),
                arrival: None,
                token: index == 4,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: None,
            })
            .collect();
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![
                    BoundMember {
                        event: EventId(11),
                        subject: reference(2, 2)
                    },
                    BoundMember {
                        event: EventId(14),
                        subject: reference(5, 2)
                    },
                ]
            }],
        );
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &members
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn global_turn_usage_distinguishes_incarnation_and_live_from_prior_limit() {
        let old = reference(1, 4);
        let new = reference(1, 6);
        let mut usage = TriggerUsage::default();
        let prior = UsageLimit::OncePerTurnEventIncarnation;
        let live = UsageLimit::OncePerTurnLiveIncarnation;
        assert!(!usage.claim(live, 17, old, Some(new), "ability").unwrap());
        assert!(usage.claim(prior, 17, old, None, "ability").unwrap());
        assert!(!usage.claim(prior, 17, old, None, "ability").unwrap());
        assert!(usage.claim(live, 17, new, Some(new), "ability").unwrap());
        assert!(!usage.claim(live, 17, new, Some(new), "ability").unwrap());
        assert!(usage.claim(live, 18, new, Some(new), "ability").unwrap());
        assert!(usage.validate(17).is_err());
        let restored: TriggerUsage =
            serde_json::from_slice(&serde_json::to_vec(&usage).unwrap()).unwrap();
        restored.validate(18).unwrap();
        assert_eq!(usage, restored);
    }

    #[test]
    fn equipped_death_filter_requires_v6_and_checks_departure_equipment() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: Some(true),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        subscription.validate().unwrap();
        assert!(subscription.requires_v6());
        let json = serde_json::to_value(&subscription).unwrap();
        assert_eq!(json["timing"]["equipped"], serde_json::json!(true));
        let restored: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(restored, subscription);

        let mut enter_sub = subscription.clone();
        if let Timing::Zone { transition, .. } = &mut enter_sub.timing {
            *transition = ZoneTiming::Enter;
        }
        assert!(enter_sub.validate().is_err());

        let rows = [
            creature(2, controller),
            creature(3, controller),
            creature(4, controller),
        ];
        let members: Vec<_> = rows
            .iter()
            .enumerate()
            .map(|(index, facts)| ZoneMember {
                event: EventId(index as u64 + 20),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(facts),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: match index {
                    0 => Some(true),
                    1 => Some(false),
                    _ => None,
                },
                sacrificed: false,
                participants: None,
                active_player: None,
            })
            .collect();
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(20),
                    subject: reference(2, 2),
                }],
            }],
        );

        let absent = ZoneDetails::departure(None, None, false, None);
        let absent_json = serde_json::to_value(&absent).unwrap();
        assert!(absent_json.get("equipped").is_none());
        let present = ZoneDetails::departure(None, None, false, Some(true));
        let present_json = serde_json::to_value(&present).unwrap();
        assert_eq!(present_json["equipped"], serde_json::json!(true));
        let decoded: ZoneDetails = serde_json::from_value(present_json).unwrap();
        assert_eq!(decoded, present);
    }

    #[test]
    fn combat_block_and_self_damage_wire_shapes_round_trip() {
        let block: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {"kind": "block", "subject": "source"},
            "cardinality": "each_member"
        }))
        .unwrap();
        block.validate().unwrap();
        assert!(block.requires_v5());
        assert!(!block.requires_v6());
        assert_eq!(
            block.timing,
            Timing::Block {
                subject: BlockSubject::Source,
            }
        );

        let self_opp: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "self_combat_damage",
                "recipient": "player",
                "opponents_only": true
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        self_opp.validate().unwrap();
        assert!(self_opp.requires_v6());

        let self_pw: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "self_combat_damage",
                "recipient": "player_or_planeswalker"
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        self_pw.validate().unwrap();
        assert!(self_pw.requires_v6());
        assert_eq!(
            self_pw.timing,
            Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalker,
                opponents_only: false,
            }
        );
    }

    #[test]
    fn spell_cast_subscription_supports_prowess_self_and_live_limit() {
        use crate::game::artifacts::ManaColor;
        let controller = SeatId(0);
        let noncreature_spell = CharacteristicFacts {
            reference: reference(10, 1),
            zone: Zone::Stack,
            controller,
            name: "bolt".into(),
            types: vec![CardType::Instant],
            subtypes: vec!["arcane".into()],
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: vec![ManaColor::Red],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(1),
        };
        let creature_spell = CharacteristicFacts {
            reference: reference(11, 1),
            zone: Zone::Stack,
            controller,
            name: "bear".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(2),
        };
        let prowess = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Creature],
                    subtypes_any: vec!["arcane".into()],
                    colors_all: vec![ManaColor::Red],
                    ..Default::default()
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
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        prowess.validate().unwrap();
        assert!(prowess.requires_v6());
        assert!(matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            controller,
            &noncreature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            controller,
            &creature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            SeatId(1),
            &noncreature_spell,
        ));

        let self_cast = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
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
        };
        self_cast.validate().unwrap();
        assert!(matches_spell_cast_facts(
            &self_cast.timing,
            reference(10, 1),
            controller,
            &noncreature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &self_cast.timing,
            reference(11, 1),
            controller,
            &noncreature_spell,
        ));

        let mut bad_zone = self_cast;
        if let Timing::SpellCast { predicate, .. } = &mut bad_zone.timing {
            predicate.zones = vec![Zone::Battlefield];
        }
        assert!(bad_zone.validate().is_err());
    }


    #[test]
    fn attack_leave_counter_and_intervening_validation_rules() {
        let battalion = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "+1/+1".into(),
                minimum: 2,
            }),
        };
        battalion.validate().unwrap();
        assert!(battalion.requires_v6());

        let zero_battalion = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers { minimum: 0 },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(zero_battalion.validate().is_err());

        let upkeep_no_counter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "time".into(),
            }),
        };
        upkeep_no_counter.validate().unwrap();
        assert!(upkeep_no_counter.requires_v6());

        let mut bad_counter = upkeep_no_counter;
        bad_counter.intervening = Some(InterveningCondition::SourceCounterAtLeast {
            counter: "Time".into(),
            minimum: 1,
        });
        assert!(bad_counter.validate().is_err());

        let equipped_leave = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: Some(true),
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        equipped_leave.validate().unwrap();
        assert!(equipped_leave.requires_v6());

        let persist = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "-1/-1".into(),
            }),
        };
        persist.validate().unwrap();
        assert!(persist.requires_v6());

        let saga_chapter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::CounterPlaced {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                counter: Some("lore".into()),
                per_counter: false,
                threshold: None,
                actor_controller: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "lore".into(),
                minimum: 2,
            }),
        };
        saga_chapter.validate().unwrap();
        assert!(saga_chapter.requires_v6());

        let constellation = normalize_shipped_entry(&TriggerEvent::Constellation).unwrap();
        constellation.validate().unwrap();
        assert_eq!(
            constellation.timing,
            Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    types_all: vec![CardType::Enchantment],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            }
        );
    }

    #[test]
    fn discard_counter_and_attachment_matchers_validate_and_filter() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let discard = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Discard {
                player: PlayerRelation::Opponent,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        discard.validate().unwrap();
        assert!(discard.requires_v6());
        assert!(matches_discard(&discard, observer, SeatId(1)));
        assert!(!matches_discard(&discard, observer, controller));

        let counter_timing = Timing::CounterPlaced {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("+1/+1".into()),
            per_counter: false,
            threshold: None,
            actor_controller: false,
        };
        let counter_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: counter_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        counter_sub.validate().unwrap();
        let subject_facts = creature(1, controller);
        assert!(matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            None,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "-1/-1",
            1,
            None,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            0,
            None,
        ));
        let actor_timing = Timing::CounterPlaced {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("+1/+1".into()),
            per_counter: false,
            threshold: None,
            actor_controller: true,
        };
        assert!(matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            Some(controller),
        ));
        assert!(!matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            Some(SeatId(1)),
        ));
        assert!(!matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            None,
        ));

        let attach_timing = Timing::AttachmentChanged {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            target_kind: AttachmentTargetKind::Permanent,
        };
        let attach_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: attach_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        attach_sub.validate().unwrap();
        assert!(matches_attachment_changed(
            &attach_timing,
            reference(2, 1),
            controller,
            &subject_facts,
            false,
        ));
        assert!(!matches_attachment_changed(
            &attach_timing,
            reference(2, 1),
            controller,
            &subject_facts,
            true,
        ));

        let life = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Life {
                recipient: PlayerRelation::Controller,
                direction: LifeDirection::Gain,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        life.validate().unwrap();
        assert!(life.requires_v6());
    }

    #[test]
    fn put_into_graveyard_matches_noncreature_permanents_and_allows_counter_absent() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "-1/-1".into(),
            }),
        };
        subscription.validate().unwrap();
        assert!(subscription.requires_v6());
        assert!(subscription.requires_v4());
        assert_eq!(subscription.window(), ObservationWindow::BeforeDeparture);

        let mut artifact = creature(1, controller);
        artifact.types = vec![CardType::Artifact];
        let members = [ZoneMember {
            event: EventId(40),
            origin: Zone::Battlefield,
            destination: Zone::Graveyard,
            before: Some(&artifact),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            sacrificed: false,
            participants: None,
            active_player: None,
        }];
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(40),
                    subject: reference(1, 2),
                }],
            }],
        );
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &members,
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn v6_attack_block_and_zone_details_sacrificed_wire_shapes() {
        for subject in [
            AttackSubject::SourceAttackingMostLife,
            AttackSubject::SourceWithStrongerCoAttacker,
            AttackSubject::SourceAttackingBattle,
            AttackSubject::DirectPlayerAttack { opponent_only: false, minimum_power: Some(4), has_counter: false },
            AttackSubject::TwoLegendaryAttackers,
            AttackSubject::TwoFlyingAttackers,
            AttackSubject::DefendingPlayerOrPlaneswalker,
        ] {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        for subject in [
            BlockSubject::SourceBlocksOrBecomesBlocked,
            BlockSubject::SourceBecomesBlocked,
            BlockSubject::Any,
            BlockSubject::Controlled,
            BlockSubject::AttachedCreature,
            BlockSubject::AttachedBlocker,
        ] {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block { subject },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        let v5_block = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!v5_block.requires_v6());
        assert!(v5_block.requires_v5());

        let legacy_details: ZoneDetails = serde_json::from_value(serde_json::json!({
            "before": null,
            "token": false,
            "mana_value": null
        }))
        .unwrap();
        assert!(!legacy_details.sacrificed);
        let default_json = serde_json::to_value(&legacy_details).unwrap();
        assert!(default_json.get("sacrificed").is_none());

        let mut sac_details = ZoneDetails::departure(None, None, false, None);
        sac_details.sacrificed = true;
        let sac_json = serde_json::to_value(&sac_details).unwrap();
        assert_eq!(sac_json["sacrificed"], serde_json::json!(true));
        let decoded_sac: ZoneDetails = serde_json::from_value(sac_json).unwrap();
        assert_eq!(decoded_sac, sac_details);
    }

    #[test]
    fn v6_new_timings_and_evolve_intervening_validate_and_gate() {
        let bf_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        let stack_predicate = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..Default::default()
        };
        let gy_predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..Default::default()
        };

        let turned_face_up = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                predicate: bf_predicate.clone(),
                actor: PlayerRelation::Controller,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        turned_face_up.validate().unwrap();
        assert!(turned_face_up.requires_v6());
        assert_eq!(turned_face_up.window(), ObservationWindow::AfterCommit);

        let sacrificed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Other,
                predicate: bf_predicate.clone(),
                previous_controller: PlayerRelation::Controller,
                token: Some(false),
                during_own_turn: true,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        sacrificed.validate().unwrap();
        assert!(sacrificed.requires_v6());
        assert_eq!(sacrificed.window(), ObservationWindow::BeforeDeparture);

        let leave_gy = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: gy_predicate,
                active_player_only: false,
                destination: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        leave_gy.validate().unwrap();
        assert!(leave_gy.requires_v6());
        assert_eq!(leave_gy.window(), ObservationWindow::BeforeDeparture);

        let spell_or_copy = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCastOrCopy {
                subject: SubjectRelation::Any,
                predicate: stack_predicate,
                copies_only: true,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        spell_or_copy.validate().unwrap();
        assert!(spell_or_copy.requires_v6());
        assert_eq!(spell_or_copy.window(), ObservationWindow::AfterCommit);

        let block_pair = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::BlockPair {
                attacker: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    keywords_all: vec![crate::game::artifacts::Keyword::Flying],
                    ..Default::default()
                }),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        block_pair.validate().unwrap();
        assert!(block_pair.requires_v6());
        assert_eq!(block_pair.window(), ObservationWindow::AfterCommit);

        let mut bad_block_pair = block_pair;
        if let Timing::BlockPair { attacker } = &mut bad_block_pair.timing {
            attacker.as_mut().unwrap().zones = vec![Zone::Stack];
        }
        assert!(bad_block_pair.validate().is_err());

        let becomes_blocked_by: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "becomes_blocked_by",
                "blocker": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"]
                }
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        becomes_blocked_by.validate().unwrap();
        assert!(becomes_blocked_by.requires_v6());
        assert_eq!(becomes_blocked_by.window(), ObservationWindow::AfterCommit);

        let unfiltered_becomes_blocked_by: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": { "kind": "becomes_blocked_by" },
            "cardinality": "each_member"
        }))
        .unwrap();
        unfiltered_becomes_blocked_by.validate().unwrap();
        assert_eq!(
            unfiltered_becomes_blocked_by.timing,
            Timing::BecomesBlockedBy { blocker: None }
        );

        let mut bad_becomes_blocked_by = becomes_blocked_by.clone();
        if let Timing::BecomesBlockedBy { blocker } = &mut bad_becomes_blocked_by.timing {
            blocker.as_mut().unwrap().zones = vec![Zone::Graveyard];
        }
        assert!(bad_becomes_blocked_by.validate().is_err());

        let mut bad_source_becomes_blocked_by = becomes_blocked_by.clone();
        bad_source_becomes_blocked_by.source = SourceRoster::Graveyard;
        assert!(bad_source_becomes_blocked_by.validate().is_err());

        let mut bad_card_becomes_blocked_by = becomes_blocked_by;
        bad_card_becomes_blocked_by.cardinality = Cardinality::OneOrMore;
        assert!(bad_card_becomes_blocked_by.validate().is_err());

        let evolve = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: bf_predicate,
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::EvolveEntrantLarger),
        };
        evolve.validate().unwrap();
        assert!(evolve.requires_v6());
        assert!(evolve.requires_v4());

        let mut bad_evolve = evolve;
        if let Timing::Zone { subject, .. } = &mut bad_evolve.timing {
            *subject = SubjectRelation::Source;
        }
        assert!(bad_evolve.validate().is_err());
    }

    #[test]
    fn self_damage_allows_battlefield_count_intervening_conditions() {
        let count_quantity = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        let combat_at_least = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::Player,
                opponents_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: count_quantity.clone(),
                minimum: 3,
            }),
        };
        combat_at_least.validate().unwrap();
        assert!(combat_at_least.requires_v6());

        let any_at_most = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfDamageDealt {
                recipient: DamageRecipientKind::Any,
                combat: None,
                opponents_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                quantity: count_quantity,
                maximum: 0,
            }),
        };
        any_at_most.validate().unwrap();
        assert!(any_at_most.requires_v6());

        let mut bad_intervening = combat_at_least;
        bad_intervening.intervening = Some(InterveningCondition::OpponentHasMoreLands);
        assert!(bad_intervening.validate().is_err());
    }

    #[test]
    fn sacrificed_and_leave_graveyard_match_zone_batch() {
        use super::super::event_context::ZoneChangeParticipants;

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sacrificed_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                previous_controller: PlayerRelation::Controller,
                token: Some(false),
                during_own_turn: true,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        sacrificed_sub.validate().unwrap();
        assert!(sacrificed_sub.requires_v6());
        assert_eq!(sacrificed_sub.window(), ObservationWindow::BeforeDeparture);

        let src_facts = creature(1, controller);
        let own_sac = creature(2, controller);
        let not_sac = creature(3, controller);
        let opp_sac = creature(4, opponent);
        let token_sac = creature(5, controller);
        let wrong_turn_sac = creature(6, controller);
        let sac_members = [
            ZoneMember {
                event: EventId(100),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&src_facts),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(101),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&own_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(102),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&not_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(103),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&opp_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(104),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&token_sac),
                arrival: None,
                token: true,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(105),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&wrong_turn_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(opponent),
            },
        ];
        assert_eq!(
            match_zone_batch(
                &sacrificed_sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &sac_members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(101),
                    subject: reference(2, 2),
                }],
            }],
        );
        assert!(
            match_zone_batch(
                &sacrificed_sub,
                observer,
                ObservationWindow::AfterCommit,
                &sac_members,
            )
            .unwrap()
            .is_empty()
        );

        let leave_gy_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                active_player_only: true,
                destination: None,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        leave_gy_sub.validate().unwrap();
        assert!(leave_gy_sub.requires_v6());
        let mut gy_a = creature(10, controller);
        gy_a.zone = Zone::Graveyard;
        let mut gy_b = creature(11, controller);
        gy_b.zone = Zone::Graveyard;
        let mut gy_opp = creature(12, opponent);
        gy_opp.zone = Zone::Graveyard;
        let mut gy_unknown = creature(13, controller);
        gy_unknown.zone = Zone::Graveyard;
        let mut gy_other_turn = creature(14, controller);
        gy_other_turn.zone = Zone::Graveyard;
        let gy_members = [
            ZoneMember {
                event: EventId(200),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_a),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(201),
                origin: Zone::Graveyard,
                destination: Zone::Battlefield,
                before: Some(&gy_b),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(202),
                origin: Zone::Graveyard,
                destination: Zone::Hand,
                before: Some(&gy_opp),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(203),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_unknown),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(204),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_other_turn),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(opponent),
            },
        ];
        assert_eq!(
            match_zone_batch(
                &leave_gy_sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &gy_members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![
                    BoundMember {
                        event: EventId(200),
                        subject: reference(10, 2),
                    },
                    BoundMember {
                        event: EventId(201),
                        subject: reference(11, 2),
                    },
                ],
            }],
        );
    }

    #[test]
    fn attack_attached_creature_and_one_or_more_controlled_validate_and_gate() {
        let attached = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::AttachedCreature,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        attached.validate().unwrap();
        assert!(attached.requires_v6());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&attached).unwrap()).unwrap();
        assert_eq!(decoded, attached);

        let batch_attack = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        batch_attack.validate().unwrap();
        assert!(batch_attack.requires_v6());
        let decoded_batch: Subscription =
            serde_json::from_value(serde_json::to_value(&batch_attack).unwrap()).unwrap();
        assert_eq!(decoded_batch, batch_attack);

        for single_subject in [
            AttackSubject::Source,
            AttackSubject::ControlledAlone,
            AttackSubject::AttachedCreature,
            AttackSubject::SourceOrAttachedCreature,
            AttackSubject::SelfWithMinAttackers { minimum: 2 },
        ] {
            let invalid = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: single_subject,
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            };
            assert!(invalid.validate().is_err());
        }
    }

    #[test]
    fn counter_removed_validates_round_trips_and_matches_last_only() {
        let controller = SeatId(0);
        let subject_facts = creature(1, controller);
        let vanishing_timing = Timing::CounterRemoved {
            owner_only: false,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("time".into()),
            last_only: true,
            exile_source: false,
        };
        let vanishing = Subscription {
            source: SourceRoster::Battlefield,
            timing: vanishing_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "time".into(),
            }),
        };
        vanishing.validate().unwrap();
        assert!(vanishing.requires_v6());
        assert!(vanishing.requires_v4());
        assert_eq!(vanishing.window(), ObservationWindow::AfterCommit);
        let json = serde_json::to_value(&vanishing).unwrap();
        assert_eq!(json["timing"]["last_only"], serde_json::json!(true));
        let restored: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(restored, vanishing);

        let any_removed: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "counter_removed",
                "subject": "source",
                "predicate": {"zones": ["battlefield"]},
                "counter": "+1/+1"
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        any_removed.validate().unwrap();
        let any_json = serde_json::to_value(&any_removed).unwrap();
        assert!(any_json["timing"].get("last_only").is_none());

        assert!(matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            2,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            2,
            1,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            0,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            1,
            2,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "ice",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &any_removed.timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            3,
            1,
        ));
        assert!(!matches_counter_removed(
            &any_removed.timing,
            reference(9, 2),
            controller,
            &subject_facts,
            "+1/+1",
            3,
            1,
        ));

        let mut bad_name = any_removed;
        if let Timing::CounterRemoved { counter, .. } = &mut bad_name.timing {
            *counter = Some("Time".into());
        }
        assert!(bad_name.validate().is_err());
    }

    #[test]
    fn graft_source_counter_at_least_allows_other_entry_only() {
        let graft = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "+1/+1".into(),
                minimum: 1,
            }),
        };
        graft.validate().unwrap();
        assert!(graft.requires_v6());
        assert!(graft.requires_v4());

        let mut absent_on_other_enter = graft.clone();
        absent_on_other_enter.intervening = Some(InterveningCondition::SourceCounterAbsent {
            counter: "+1/+1".into(),
        });
        assert!(absent_on_other_enter.validate().is_err());

        let mut on_other_dies = graft.clone();
        if let Timing::Zone { transition, .. } = &mut on_other_dies.timing {
            *transition = ZoneTiming::Dies;
        }
        assert!(on_other_dies.validate().is_err());

        let mut on_any_enter = graft;
        if let Timing::Zone { subject, .. } = &mut on_any_enter.timing {
            *subject = SubjectRelation::Any;
        }
        // Gatewatch Beacon / W4B-OtherEntry: SourceCounterAtLeast is valid on any battlefield entry.
        assert!(on_any_enter.validate().is_ok());
    }

    #[test]
    fn attack_allows_battlefield_count_intervening_conditions() {
        let count_quantity = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        let attack_at_least = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: count_quantity.clone(),
                minimum: 3,
            }),
        };
        attack_at_least.validate().unwrap();
        assert!(attack_at_least.requires_v6());

        let attack_at_most = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                quantity: count_quantity,
                maximum: 0,
            }),
        };
        attack_at_most.validate().unwrap();
        assert!(attack_at_most.requires_v6());

        let mut bad_quantity = attack_at_least;
        bad_quantity.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: crate::game::artifacts::quantity::ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        assert!(bad_quantity.validate().is_err());

        let mut wrong_domain_attack = attack_at_most;
        wrong_domain_attack.intervening = Some(InterveningCondition::OpponentHasMoreLands);
        assert!(wrong_domain_attack.validate().is_err());
    }

    #[test]
    fn self_enter_allows_battlefield_count_intervening_conditions() {
        use crate::game::artifacts::{ControllerRelation, PowerBound};

        let self_enter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };

        let controlled_artifacts = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        // Positive: Metalcraft (3+ artifacts) on self-enter.
        let mut metalcraft = self_enter.clone();
        metalcraft.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: controlled_artifacts.clone(),
            minimum: 3,
        });
        metalcraft.validate().unwrap();
        assert!(metalcraft.requires_v6());
        assert!(!metalcraft.requires_v5());

        // Positive: BattlefieldCountAtMost on self-enter.
        let mut at_most = self_enter.clone();
        at_most.intervening = Some(InterveningCondition::BattlefieldCountAtMost {
            quantity: controlled_artifacts.clone(),
            maximum: 0,
        });
        at_most.validate().unwrap();
        assert!(at_most.requires_v6());
        assert!(!at_most.requires_v5());

        // Positive: existing self-entry power-count shape stays valid under v6.
        let mut power_count = self_enter.clone();
        power_count.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        power_count.validate().unwrap();
        assert!(power_count.requires_v6());
        assert!(!power_count.requires_v5());

        // Negative: non-Source subjects rejected on Enter.
        let mut other_enter = metalcraft.clone();
        if let Timing::Zone { subject, .. } = &mut other_enter.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(other_enter.validate().is_err());

        let mut any_enter = at_most.clone();
        if let Timing::Zone { subject, .. } = &mut any_enter.timing {
            *subject = SubjectRelation::Any;
        }
        assert!(any_enter.validate().is_err());

        // Negative: non-Enter transitions rejected for BattlefieldCount intervening.
        let mut self_dies = metalcraft.clone();
        if let Timing::Zone { transition, .. } = &mut self_dies.timing {
            *transition = ZoneTiming::Dies;
        }
        assert!(self_dies.validate().is_err());

        let mut self_leave = at_most.clone();
        if let Timing::Zone { transition, .. } = &mut self_leave.timing {
            *transition = ZoneTiming::Leave;
        }
        assert!(self_leave.validate().is_err());

        // Negative: non-Battlefield query domain rejected.
        let mut bad_domain = self_enter.clone();
        bad_domain.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: crate::game::artifacts::quantity::ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        assert!(bad_domain.validate().is_err());

        // Negative: negative bound rejected.
        let mut bad_bound = self_enter;
        bad_bound.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: controlled_artifacts,
            minimum: -1,
        });
        assert!(bad_bound.validate().is_err());
    }

    #[test]
    fn source_roster_command_maps_to_command_zone_and_requires_v6() {
        assert_eq!(SourceRoster::Battlefield.zone(), Zone::Battlefield);
        assert_eq!(SourceRoster::Graveyard.zone(), Zone::Graveyard);
        assert_eq!(SourceRoster::Command.zone(), Zone::Command);

        let encoded = serde_json::to_string(&SourceRoster::Command).unwrap();
        assert_eq!(encoded, "\"command\"");
        let decoded: SourceRoster = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, SourceRoster::Command);

        let spell_cast_command = Subscription {
            source: SourceRoster::Command,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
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
        };
        assert!(spell_cast_command.requires_v6());
        assert!(spell_cast_command.validate().is_ok());

        let mut step_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!step_sub.requires_v6());
        step_sub.source = SourceRoster::Graveyard;
        assert!(!step_sub.requires_v6());
        step_sub.source = SourceRoster::Command;
        assert!(step_sub.requires_v6());
        assert!(step_sub.validate().is_ok());
    }

    #[test]
    fn graveyard_main_phase_subscription_requires_owner_and_first_main() {
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::PrecombatMain, player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(sub.validate().is_ok());
        assert!(sub.requires_v6());
        let Timing::Step { step, .. } = &mut sub.timing else { panic!("expected step") };
        *step = Step::PostcombatMain;
        assert!(sub.validate().is_err());
        sub.timing = Timing::Step {
            step: Step::PrecombatMain, player: StepPlayer::Controller(PlayerRelation::Any),
            only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
    }

    #[test]
    fn guarded_graveyard_steps_require_owner_and_matching_history() {
        use crate::game::artifacts::quantity::{TurnMetric, ZoneScope};
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::End, player: StepPlayer::Owner, only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source, minimum: 3,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                },
            }),
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());
        sub.timing = Timing::Step {
            step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
            only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
        sub.timing = Timing::Step {
            step: Step::BeginningCombat, player: StepPlayer::Owner, only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
        sub.intervening = None;
        assert!(sub.validate().is_err());
    }

    #[test]
    fn cycled_timing_is_distinct_from_discard_and_v6_gated() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let card_gy = reference(42, 2);
        let other_gy = reference(42, 1);

        let cycled = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Cycled,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(cycled.requires_v4());
        assert!(!cycled.requires_v5());
        assert!(cycled.requires_v6());
        assert_eq!(cycled.window(), ObservationWindow::AfterCommit);
        cycled.validate().unwrap();

        let encoded = serde_json::to_string(&cycled.timing).unwrap();
        assert_eq!(encoded, r#"{"kind":"cycled"}"#);
        let decoded: Timing = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, Timing::Cycled);

        let discard = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Discard {
                player: PlayerRelation::Any,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        discard.validate().unwrap();

        let gy_observer = Observer {
            source: card_gy,
            owner: controller,
            controller,
            zone: Zone::Graveyard,
        };
        let bf_observer = Observer {
            source: card_gy,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };

        // Positive: exact graveyard incarnation owned by the cycling seat.
        assert!(matches_cycled(&cycled, gy_observer, controller, card_gy));
        // Negative: never aliases Timing::Discard in either direction.
        assert!(!matches_cycled(&discard, gy_observer, controller, card_gy));
        assert!(!matches_cycled(&discard, bf_observer, controller, card_gy));
        assert!(!matches_discard(&cycled, gy_observer, controller));
        assert!(!matches_discard(&cycled, bf_observer, controller));
        // Negative: wrong zone, wrong seat, or wrong incarnation.
        assert!(!matches_cycled(&cycled, bf_observer, controller, card_gy));
        assert!(!matches_cycled(&cycled, gy_observer, opponent, card_gy));
        assert!(!matches_cycled(&cycled, gy_observer, controller, other_gy));

        // Validation rejects non-graveyard roster, limits, and OneOrMore cardinality.
        let mut wrong_zone = cycled.clone();
        wrong_zone.source = SourceRoster::Battlefield;
        assert!(wrong_zone.validate().is_err());

        let mut wrong_command = cycled.clone();
        wrong_command.source = SourceRoster::Command;
        assert!(wrong_command.validate().is_err());

        let mut with_limit = cycled.clone();
        with_limit.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(with_limit.validate().is_err());

        let mut one_or_more = cycled.clone();
        one_or_more.cardinality = Cardinality::OneOrMore;
        assert!(one_or_more.validate().is_err());

        // Battlefield public cycling (`Timing::CardCycled`).
        let bf_perm = reference(77, 1);
        let bf_perm_observer = Observer {
            source: bf_perm,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let card_cycled_any = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::CardCycled {
                player: PlayerRelation::Any,
                exclude_self: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(card_cycled_any.requires_v4());
        assert!(!card_cycled_any.requires_v5());
        assert!(card_cycled_any.requires_v6());
        assert_eq!(card_cycled_any.window(), ObservationWindow::AfterCommit);
        card_cycled_any.validate().unwrap();
        let cc_encoded = serde_json::to_string(&card_cycled_any.timing).unwrap();
        let cc_decoded: Timing = serde_json::from_str(&cc_encoded).unwrap();
        assert_eq!(cc_decoded, card_cycled_any.timing);

        let card_cycled_you = Subscription {
            timing: Timing::CardCycled {
                player: PlayerRelation::Controller,
                exclude_self: true,
            },
            ..card_cycled_any.clone()
        };
        let card_cycled_opp = Subscription {
            timing: Timing::CardCycled {
                player: PlayerRelation::Opponent,
                exclude_self: false,
            },
            ..card_cycled_any.clone()
        };
        // Positive: matching player and zone.
        assert!(matches_card_cycled(&card_cycled_any, bf_perm_observer, controller, card_gy));
        assert!(matches_card_cycled(&card_cycled_any, bf_perm_observer, opponent, card_gy));
        assert!(matches_card_cycled(&card_cycled_you, bf_perm_observer, controller, card_gy));
        assert!(matches_card_cycled(&card_cycled_opp, bf_perm_observer, opponent, card_gy));
        // Negative: wrong player, self excluded, wrong zone, or cross-alias.
        assert!(!matches_card_cycled(&card_cycled_you, bf_perm_observer, opponent, card_gy));
        assert!(!matches_card_cycled(&card_cycled_you, bf_perm_observer, controller, bf_perm));
        assert!(!matches_card_cycled(&card_cycled_opp, bf_perm_observer, controller, card_gy));
        assert!(!matches_card_cycled(&card_cycled_any, gy_observer, controller, card_gy));
        assert!(!matches_card_cycled(&discard, bf_perm_observer, controller, card_gy));
        assert!(!matches_card_cycled(&cycled, bf_perm_observer, controller, card_gy));
        assert!(!matches_discard(&card_cycled_any, bf_perm_observer, controller));
        assert!(!matches_cycled(&card_cycled_any, gy_observer, controller, card_gy));

        // Validation rejects Graveyard roster and OneOrMore cardinality for CardCycled.
        let mut cc_wrong_zone = card_cycled_any.clone();
        cc_wrong_zone.source = SourceRoster::Graveyard;
        assert!(cc_wrong_zone.validate().is_err());
        let mut cc_batch = card_cycled_any;
        cc_batch.cardinality = Cardinality::OneOrMore;
        assert!(cc_batch.validate().is_err());
    }

    #[test]
    fn graveyard_enter_spell_cast_and_dies_public_intervening_validate() {
        let graveyard_enter = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        graveyard_enter.validate().unwrap();

        let mut graveyard_leave = graveyard_enter.clone();
        if let Timing::Zone { transition, .. } = &mut graveyard_leave.timing {
            *transition = ZoneTiming::Leave;
        }
        assert!(graveyard_leave.validate().is_err());

        let graveyard_spell_cast = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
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
        };
        graveyard_spell_cast.validate().unwrap();

        let dies_max_speed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerMaxSpeed,
            }),
        };
        dies_max_speed.validate().unwrap();
    }

    #[test]
    fn wave_5a_attack_subjects_validate_gate_and_round_trip() {
        let qualified = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::QualifiedControlled {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    },
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        qualified.validate().unwrap();
        assert!(qualified.requires_v6());
        assert!(qualified.requires_v5());
        assert!(qualified.requires_v4());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&qualified).unwrap()).unwrap();
        assert_eq!(decoded, qualified);

        let mut qualified_batch = qualified.clone();
        qualified_batch.cardinality = Cardinality::OneOrMore;
        qualified_batch.validate().unwrap();

        let mut bad_zone = qualified;
        if let Timing::Attack {
            subject: AttackSubject::QualifiedControlled { predicate },
        } = &mut bad_zone.timing
        {
            predicate.zones = vec![Zone::Graveyard];
        }
        assert!(bad_zone.validate().is_err());

        let saddled = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SourceSaddled,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        saddled.validate().unwrap();
        assert!(saddled.requires_v6());
        assert!(saddled.requires_v5());
        assert!(saddled.requires_v4());
        let decoded_saddled: Subscription =
            serde_json::from_value(serde_json::to_value(&saddled).unwrap()).unwrap();
        assert_eq!(decoded_saddled, saddled);

        let mut saddled_batch = saddled.clone();
        saddled_batch.cardinality = Cardinality::OneOrMore;
        assert!(saddled_batch.validate().is_err());

        let mut saddled_graveyard = saddled;
        saddled_graveyard.source = SourceRoster::Graveyard;
        assert!(saddled_graveyard.validate().is_err());
    }

    #[test]
    fn wave_5a_state_condition_timing_validates_gates_and_round_trips() {
        let state_cond = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::StateCondition {
                condition: PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..Default::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        state_cond.validate().unwrap();
        assert!(state_cond.requires_v6());
        assert!(!state_cond.requires_v5());
        assert!(state_cond.requires_v4());
        assert_eq!(state_cond.window(), ObservationWindow::AfterCommit);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&state_cond).unwrap()).unwrap();
        assert_eq!(decoded, state_cond);

        let mut gy_source = state_cond.clone();
        gy_source.source = SourceRoster::Graveyard;
        assert!(gy_source.validate().is_err());

        let mut bad_card = state_cond.clone();
        bad_card.cardinality = Cardinality::OneOrMore;
        assert!(bad_card.validate().is_err());

        let mut spell_cast_cond = state_cond;
        spell_cast_cond.timing = Timing::StateCondition {
            condition: PublicCondition::CastDuringOwnMainPhase,
        };
        assert!(spell_cast_cond.validate().is_err());
    }

    #[test]
    fn wave_5a_source_entry_cast_validates_gates_and_round_trips() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        assert!(CasterScope::Any.matches(controller, controller));
        assert!(CasterScope::Any.matches(controller, opponent));
        assert!(CasterScope::Controller.matches(controller, controller));
        assert!(!CasterScope::Controller.matches(controller, opponent));
        assert!(CasterScope::Opponent.matches(controller, opponent));
        assert!(!CasterScope::Opponent.matches(controller, controller));

        let entry_cast = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceEntryCast {
                origin: Some(Zone::Hand),
                caster: CasterScope::Controller,
                spent_color: Some(ManaColor::Red),
                paid_treasure: true,
            }),
        };
        entry_cast.validate().unwrap();
        assert!(entry_cast.requires_v6());
        assert!(!entry_cast.requires_v5());
        assert!(entry_cast.requires_v4());
        let json = serde_json::to_value(&entry_cast).unwrap();
        let decoded: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, entry_cast);

        let default_ic: InterveningCondition = serde_json::from_value(serde_json::json!({
            "kind": "source_entry_cast"
        }))
        .unwrap();
        assert_eq!(
            default_ic,
            InterveningCondition::SourceEntryCast {
                origin: None,
                caster: CasterScope::Any,
                spent_color: None,
                paid_treasure: false,
            }
        );

        let mut bad_origin = entry_cast.clone();
        bad_origin.intervening = Some(InterveningCondition::SourceEntryCast {
            origin: Some(Zone::Battlefield),
            caster: CasterScope::Any,
            spent_color: None,
            paid_treasure: false,
        });
        assert!(bad_origin.validate().is_err());

        let mut other_subject = entry_cast;
        if let Timing::Zone { subject, .. } = &mut other_subject.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(other_subject.validate().is_err());
    }

    #[test]
    fn source_entry_declared_cast_cost_validates_and_roundtrips() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceEntryDeclaredCastCost {
                instance_ids: vec!["front:bargain:1".into()],
            }),
        };
        sub.validate().unwrap();
        assert!(sub.requires_v6());
        assert!(!sub.requires_v5());
        assert!(sub.requires_v4());
        let json = serde_json::to_value(&sub).unwrap();
        let decoded: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, sub);

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec![],
        });
        assert!(sub.validate().is_err());

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec![String::new()],
        });
        assert!(sub.validate().is_err());

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec!["front:bargain:1".into()],
        });
        if let Timing::Zone { subject, .. } = &mut sub.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(sub.validate().is_err());
    }

    #[test]
    fn wave_5a_zone_filtered_validates_round_trips_and_matches_batch() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: Some(Zone::Battlefield),
                exclude_from_zone: None,
                to_zones: vec![Zone::Graveyard, Zone::Exile],
                active_player_only: true,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        sub.validate().unwrap();
        assert!(sub.requires_v6());
        assert!(!sub.requires_v5());
        assert!(sub.requires_v4());
        assert_eq!(sub.window(), ObservationWindow::BeforeDeparture);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
        assert_eq!(decoded, sub);

        let a = creature(2, controller);
        let b = creature(3, controller);
        let c = creature(4, controller);
        let d = creature(5, controller);
        let members = [
            ZoneMember {
                event: EventId(300),
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                before: Some(&a),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(301),
                origin: Zone::Battlefield,
                destination: Zone::Hand,
                before: Some(&b),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(302),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&c),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(opponent),
            },
            ZoneMember {
                event: EventId(303),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&d),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: None,
            },
        ];
        assert_eq!(
            match_zone_batch(
                &sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(300),
                    subject: reference(2, 2),
                }],
            }],
        );

        let mut dup_dest = sub.clone();
        if let Timing::ZoneFiltered { to_zones, .. } = &mut dup_dest.timing {
            *to_zones = vec![Zone::Exile, Zone::Exile];
        }
        assert!(dup_dest.validate().is_err());

        let mut bad_dest = sub.clone();
        if let Timing::ZoneFiltered { to_zones, .. } = &mut bad_dest.timing {
            *to_zones = vec![Zone::Battlefield];
        }
        assert!(bad_dest.validate().is_err());

        let mut bad_origin = sub;
        if let Timing::ZoneFiltered { from_zone, .. } = &mut bad_origin.timing {
            *from_zone = Some(Zone::Hand);
        }
        assert!(bad_origin.validate().is_err());
    }

    #[test]
    fn spell_cast_base_without_state_fails_closed_on_owner_filter() {
        use crate::game::artifacts::SeatRelation;
        let controller = SeatId(0);
        let spell = CharacteristicFacts {
            reference: reference(77, 1),
            zone: Zone::Stack,
            controller,
            name: "spell".into(),
            types: vec![CardType::Instant],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(1),
        };
        let timing = Timing::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                owner: Some(SeatRelation::ContextController),
                ..Default::default()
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
        };
        assert!(!matches_spell_cast_base(
            &timing,
            reference(1, 1),
            controller,
            &spell,
        ));
    }

    #[test]
    fn enter_graveyard_matches_mill_discard_dies_and_filters_origin_and_owner() {
        use crate::game::artifacts::SeatRelation;
        use super::super::event_context::ZoneChangeParticipants;

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let gy_creature = |id: u64, seat: SeatId| CharacteristicFacts {
            reference: reference(id, 2),
            zone: Zone::Graveyard,
            controller: seat,
            name: "creature".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(2),
        };
        let mill_opp = gy_creature(10, opponent);
        let discard_opp = gy_creature(11, opponent);
        let dies_opp = gy_creature(12, opponent);
        let mill_own = gy_creature(13, controller);
        let members = [
            ZoneMember {
                event: EventId(500),
                origin: Zone::Library,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&mill_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(501),
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&discard_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(502),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&dies_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(503),
                origin: Zone::Library,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&mill_own),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
        ];

        // Vulturous Zombie: opponent-owned card from anywhere (rejects controller's own mill).
        let opp_any = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    owner: Some(SeatRelation::Opponent),
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        opp_any.validate().unwrap();
        assert!(opp_any.requires_v6());
        assert_eq!(opp_any.window(), ObservationWindow::AfterCommit);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&opp_any).unwrap()).unwrap();
        assert_eq!(decoded, opp_any);
        assert_eq!(
            match_zone_batch(&opp_any, observer, ObservationWindow::AfterCommit, &members).unwrap(),
            vec![
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(500),
                        subject: reference(10, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(501),
                        subject: reference(11, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(502),
                        subject: reference(12, 2),
                    }],
                },
            ],
        );

        // Library origin filter (Sidisi / Dreadhound / Pedantic Learning).
        let from_lib = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    owner: Some(SeatRelation::ContextController),
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: Some(Zone::Library),
                exclude_from_zone: None,
                to_zones: Vec::new(),
                active_player_only: false,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        from_lib.validate().unwrap();
        assert_eq!(
            match_zone_batch(&from_lib, observer, ObservationWindow::AfterCommit, &members)
                .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(503),
                    subject: reference(13, 2),
                }],
            }],
        );

        // Excluded battlefield origin (Syr Konrad non-battlefield creature branch).
        let excl_bf = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: None,
                exclude_from_zone: Some(Zone::Battlefield),
                to_zones: Vec::new(),
                active_player_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        excl_bf.validate().unwrap();
        assert_eq!(
            match_zone_batch(&excl_bf, observer, ObservationWindow::AfterCommit, &members).unwrap(),
            vec![
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(500),
                        subject: reference(10, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(501),
                        subject: reference(11, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(503),
                        subject: reference(13, 2),
                    }],
                },
            ],
        );

        // Invalid origin/destination filters fail validation.
        let mut bad_from = from_lib.clone();
        if let Timing::ZoneFiltered { from_zone, .. } = &mut bad_from.timing {
            *from_zone = Some(Zone::Graveyard);
        }
        assert!(bad_from.validate().is_err());

        let mut bad_dest = from_lib;
        if let Timing::ZoneFiltered { to_zones, .. } = &mut bad_dest.timing {
            *to_zones = vec![Zone::Hand];
        }
        assert!(bad_dest.validate().is_err());

        let mut bad_excl = excl_bf;
        if let Timing::ZoneFiltered {
            from_zone,
            exclude_from_zone,
            ..
        } = &mut bad_excl.timing
        {
            *from_zone = Some(Zone::Library);
            *exclude_from_zone = Some(Zone::Library);
        }
        assert!(bad_excl.validate().is_err());
    }

    #[test]
    fn unique_player_maximum_and_max_player_life_lost_step_subscriptions_validate() {
        use crate::game::artifacts::quantity::{PlayerMaximumMetric, TurnMetric, ZoneScope};

        let unique = Subscription {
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
                    metric: PlayerMaximumMetric::Subtype {
                        subtype: "wizard".to_string(),
                    },
                },
            }),
        };
        assert!(unique.validate().is_ok());
        assert!(unique.requires_v6());
        assert!(!unique.requires_v4());

        let mut bad_subtype = unique;
        bad_subtype.intervening = Some(InterveningCondition::Public {
            condition: PublicCondition::UniquePlayerMaximum {
                metric: PlayerMaximumMetric::Subtype {
                    subtype: "Wizard".to_string(),
                },
            },
        });
        assert!(bad_subtype.validate().is_err());

        let max_life_lost = Subscription {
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
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 4,
                },
            }),
        };
        assert!(max_life_lost.validate().is_ok());
        assert!(max_life_lost.requires_v6());
    }

    #[test]
    fn self_exploited_subscription_validation_and_non_aliasing() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let exploiter = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let other = ObjectRef {
            id: ObjectId(11),
            incarnation: 1,
        };
        let exploited = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfExploited,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(exploited.validate().is_ok());
        assert!(exploited.requires_v6());
        assert!(exploited.requires_v4());
        assert_eq!(exploited.window(), ObservationWindow::AfterCommit);

        let bf_observer = Observer {
            source: exploiter,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let gy_observer = Observer {
            source: exploiter,
            owner: controller,
            controller,
            zone: Zone::Graveyard,
        };

        assert!(matches_self_exploited(&exploited, bf_observer, controller, exploiter));
        assert!(!matches_self_exploited(&exploited, gy_observer, controller, exploiter));
        assert!(!matches_self_exploited(&exploited, bf_observer, opponent, exploiter));
        assert!(!matches_self_exploited(&exploited, bf_observer, controller, other));

        // Never aliases Timing::Sacrificed or ZoneTiming::Dies.
        let sacrificed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                previous_controller: PlayerRelation::Controller,
                token: None,
                during_own_turn: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!matches_self_exploited(&sacrificed, bf_observer, controller, exploiter));

        let dies = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!matches_self_exploited(&dies, bf_observer, controller, exploiter));

        let mut wrong_roster = exploited.clone();
        wrong_roster.source = SourceRoster::Graveyard;
        assert!(wrong_roster.validate().is_err());

        let mut with_limit = exploited.clone();
        with_limit.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(with_limit.validate().is_err());

        let monstrous = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfBecameMonstrous,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(monstrous.validate().is_ok());
        assert!(monstrous.requires_v6());
        assert_eq!(monstrous.window(), ObservationWindow::AfterCommit);
        assert!(matches_self_became_monstrous(&monstrous, bf_observer, controller, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, gy_observer, controller, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, bf_observer, opponent, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, bf_observer, controller, other));
        assert!(!matches_self_became_monstrous(&exploited, bf_observer, controller, exploiter));
        let mut bad_monstrous = monstrous.clone();
        bad_monstrous.source = SourceRoster::Graveyard;
        assert!(bad_monstrous.validate().is_err());
        let mut limited_monstrous = monstrous.clone();
        limited_monstrous.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(limited_monstrous.validate().is_err());

        let exerted = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfExerted {
                linked_program: "card:trigger:front:n1".to_owned(),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(exerted.validate().is_ok());
        assert!(exerted.requires_v6());
        assert_eq!(exerted.window(), ObservationWindow::AfterCommit);
        assert!(matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            exploiter,
            "card:trigger:front:n2",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            gy_observer,
            controller,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            opponent,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            other,
            "card:trigger:front:n1",
        ));
        let mut blank_exert = exerted.clone();
        blank_exert.timing = Timing::SelfExerted {
            linked_program: " ".to_owned(),
        };
        assert!(blank_exert.validate().is_err());

        let mut batch = exploited;
        batch.cardinality = Cardinality::OneOrMore;
        assert!(batch.validate().is_err());
    }

    #[test]
    fn zone_filtered_leave_matches_owner_relation_from_participants() {
        use super::super::event_context::ZoneChangeParticipants;
        use crate::game::artifacts::SeatRelation;

        let controller = SeatId(1);
        let opponent = SeatId(2);
        let source = reference(10, 1);
        let observer = Observer {
            source,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    owner: Some(SeatRelation::ContextController),
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
                from_zone: None,
                exclude_from_zone: None,
                to_zones: vec![Zone::Hand],
                active_player_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(subscription.validate().is_ok());

        let bouncing = CharacteristicFacts {
            reference: reference(11, 1),
            zone: Zone::Battlefield,
            controller: opponent,
            name: "bouncing".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            toxic_value: 0,
        };
        let owned_member = ZoneMember {
            event: EventId(1),
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            before: Some(&bouncing),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: controller,
                controller: opponent,
            }),
            sacrificed: false,
        };
        let matched = match_zone_batch(
            &subscription,
            observer,
            ObservationWindow::BeforeDeparture,
            &[owned_member],
        )
        .unwrap();
        assert_eq!(matched.len(), 1);

        let opponent_owned = ZoneMember {
            event: EventId(2),
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            before: Some(&bouncing),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller: opponent,
            }),
            sacrificed: false,
        };
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &[opponent_owned],
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn enter_allows_public_intervening_on_non_source_subjects_and_validates_required_subtype() {
        let non_source_enter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                    types_any: vec![CardType::Land],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::DistinctPublicNames,
                    },
                    minimum: 7,
                },
            }),
        };
        assert!(non_source_enter.validate().is_ok());

        let required_combat = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: None,
                required_subtype: Some("assassin".into()),
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        assert!(required_combat.validate().is_ok());
        let mut goaded = Subscription {
            timing: Timing::GoadedCombatDamageToOpponent,
            ..required_combat.clone()
        };
        assert!(goaded.requires_v6());
        assert!(goaded.validate().is_ok());
        goaded.cardinality = Cardinality::EachMember;
        assert!(goaded.validate().is_err());

        let invalid_required = Subscription {
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: None,
                required_subtype: Some("Assassin".into()),
            },
            ..required_combat.clone()
        };
        assert!(invalid_required.validate().is_err());

        let conflicting = Subscription {
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: Some("assassin".into()),
                required_subtype: Some("assassin".into()),
            },
            ..required_combat
        };
        assert!(conflicting.validate().is_err());
    }

    #[test]
    fn controlled_commander_enter_matches_non_owned_commander_and_rejects_non_commander() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let source = reference(1, 2);
        let observer = Observer {
            source,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                    commander: Some(true),
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(subscription.validate().is_ok());

        let stolen_commander = creature(2, controller);
        let member_ok = ZoneMember {
            event: EventId(10),
            origin: Zone::Command,
            destination: Zone::Battlefield,
            before: None,
            arrival: Some(&stolen_commander),
            token: false,
            mana_value: Some(3),
            commander_owner: Some(opponent),
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller,
            }),
            sacrificed: false,
        };
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &[member_ok],
            )
            .unwrap()
            .len(),
            1
        );

        let non_commander = ZoneMember {
            event: EventId(11),
            origin: Zone::Hand,
            destination: Zone::Battlefield,
            before: None,
            arrival: Some(&stolen_commander),
            token: false,
            mana_value: Some(3),
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller,
            }),
            sacrificed: false,
        };
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &[non_commander],
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn paid_entry_copy_subscription_matches_only_paid_stack_entry_with_matching_instance() {
        let controller = SeatId(0);
        let source = ObjectRef {
            id: crate::game::state::ObjectId(7),
            incarnation: 2,
        };
        let other = ObjectRef {
            id: crate::game::state::ObjectId(8),
            incarnation: 1,
        };
        let facts = |reference: ObjectRef| CharacteristicFacts {
            reference,
            zone: Zone::Battlefield,
            controller,
            name: "paid-entry-copy-test".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            toxic_value: 0,
        };
        let source_facts = facts(source);
        let other_facts = facts(other);
        let receipt_ok = PaidEntryCopyReceipt {
            instance_id: "front:n1".into(),
            count: 2,
        };
        let receipt_wrong = PaidEntryCopyReceipt {
            instance_id: "front:n2".into(),
            count: 1,
        };
        let receipt_zero = PaidEntryCopyReceipt {
            instance_id: "front:n1".into(),
            count: 0,
        };
        fn make_member<'a>(
            event: u64,
            origin: Zone,
            controller: SeatId,
            arrival: &'a CharacteristicFacts,
            paid_entry_copy: Option<&'a PaidEntryCopyReceipt>,
        ) -> ZoneMember<'a> {
            ZoneMember {
                event: EventId(event),
                origin,
                destination: Zone::Battlefield,
                before: None,
                arrival: Some(arrival),
                token: false,
                mana_value: Some(2),
                commander_owner: None,
                kicked_entry: false,
                paid_entry_copy,
                equipped: None,
                active_player: Some(controller),
                participants: None,
                sacrificed: false,
            }
        }
        let sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::PaidEntryCopyEntry {
                instance_id: "front:n1".into(),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());

        let observer = Observer {
            zone: Zone::Battlefield,
            owner: controller,
            controller,
            source,
        };
        let matched = match_zone_batch(
            &sub,
            observer,
            ObservationWindow::AfterCommit,
            &[make_member(1, Zone::Stack, controller, &source_facts, Some(&receipt_ok))],
        )
        .unwrap();
        assert_eq!(matched.len(), 1);

        for rejected in [
            make_member(2, Zone::Stack, controller, &source_facts, None),
            make_member(3, Zone::Stack, controller, &source_facts, Some(&receipt_wrong)),
            make_member(4, Zone::Stack, controller, &source_facts, Some(&receipt_zero)),
            make_member(5, Zone::Stack, controller, &other_facts, Some(&receipt_ok)),
            make_member(6, Zone::Battlefield, controller, &source_facts, Some(&receipt_ok)),
        ] {
            assert!(
                match_zone_batch(&sub, observer, ObservationWindow::AfterCommit, &[rejected])
                    .unwrap()
                    .is_empty()
            );
        }
    }

    #[test]
    fn w8_attack_subjects_and_source_renowned_validate_and_roundtrip() {
        let valid_cases = vec![
            (
                AttackSubject::QualifiedPlayerBatch {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        token: Some(false),
                        ..ObjectPredicate::default()
                    },
                },
                Cardinality::EachMember,
            ),
            (
                AttackSubject::ControlledFirstCombat { minimum: 1 },
                Cardinality::OneOrMore,
            ),
            (AttackSubject::AttachedFirstCombat, Cardinality::EachMember),
            (
                AttackSubject::SourceFirstDeclaredAttackThisTurn,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::AttackingAttachedPlayer,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::AttachedWithMinAttackers { minimum: 2 },
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SelfWithLegendaryCoAttacker,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SourceOrControlledCommanderAlone,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SelfWithoutOtherControlledSubtype {
                    subtype: "dinosaur".to_string(),
                },
                Cardinality::EachMember,
            ),
        ];
        for (subject, cardinality) in valid_cases {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject },
                cardinality,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        // Invalid minimums, bad cardinality, empty/uppercase subtype, and graveyard roster fail closed.
        for bad in [
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledFirstCombat { minimum: 0 },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Any,
                        min_attackers: 0,
                    },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Controller,
                        min_attackers: 1,
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Any,
                        min_attackers: 3,
                    },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledFirstCombat { minimum: 1 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::AttachedWithMinAttackers { minimum: 0 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SelfWithoutOtherControlledSubtype {
                        subtype: "Dinosaur".to_string(),
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Attack {
                    subject: AttackSubject::AttackingAttachedPlayer,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
        ] {
            assert!(bad.validate().is_err(), "expected validation failure: {bad:?}");
        }

        // InterveningCondition::SourceRenowned valid on Timing::Attack Source, rejected on Block.
        let renowned_attack = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceRenowned),
        };
        renowned_attack.validate().unwrap();
        assert!(renowned_attack.requires_v6());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&renowned_attack).unwrap()).unwrap();
        assert_eq!(decoded, renowned_attack);

        let renowned_block = Subscription {
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            ..renowned_attack
        };
        assert!(renowned_block.validate().is_err());

        // BattlefieldCountAtLeast is now admitted on Timing::Block (Vraska's Conquistador).
        let block_count = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Planeswalker],
                        subtypes_all: vec!["vraska".to_string()],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            }),
        };
        block_count.validate().unwrap();
        assert!(block_count.requires_v6());
    }

    #[test]
    fn spell_cast_w8_fields_and_source_renowned_validate() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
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
                qualified_spell_cast_number_ne: Some(1),
                cast_mana_value_matches_source_counter: Some("charge".to_string()),
                cast_mana_value_exceeds_source_controller_experience: true,
                opposing_noncreature_cast_below_source_power: true,
                cast_paid_mana_exceeds_source_power: true,
                source_attacking_at_controller_cast: true,
                controller_cast_creature_spell_power_min: Some(5),
                has_x_cost: true,
                caster_x_cost_spell_number: Some(1),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceRenowned),
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());

        if let Timing::SpellCast {
            qualified_spell_cast_number,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number = Some(1);
        }
        assert!(sub.validate().is_err());

        if let Timing::SpellCast {
            qualified_spell_cast_number,
            qualified_spell_cast_number_ne,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number = None;
            *qualified_spell_cast_number_ne = Some(0);
        }
        assert!(sub.validate().is_err());

        if let Timing::SpellCast {
            qualified_spell_cast_number_ne,
            has_x_cost,
            caster_x_cost_spell_number,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number_ne = None;
            *has_x_cost = false;
            *caster_x_cost_spell_number = Some(1);
        }
        assert!(sub.validate().is_err());
    }
}
