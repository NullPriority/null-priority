//! Thin shim forwarding to np_rules_events_core::history.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_events_core::history::{
    CrimeRecord, CrimeSummary, CrimeTargetClasses, classify_crime_targets,
    controller_had_battlefield_departure_this_turn, crime_count_in_turn, crime_events_in_turn,
    crime_for_placement, crime_matches_actor, crime_object_at, crime_record_for_stack, event_at,
    event_at_rows, event_cause_at, event_kind_at, event_range_from, has_causal_ancestor,
    has_committed_crime_in_turn, next_event_id, reserve_event_ids, stack_controller_from_rows,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{Event, EventId, EventKind};
    use crate::game::state::{ObjectId, ObjectRef, SeatId, StackId, State, Zone};
    use crate::game::wire::Target;
    use np_rules_state_data::events::occurrences::TargetedPermanent;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    #[test]
    fn revolt_counts_battlefield_departure_for_the_last_controller_in_the_current_turn() {
        use crate::game::artifacts::{CardDefinition, CardType, ManaCost, AbilityKind,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let card = "00000000-0000-0000-0000-000000000381";
        let [owner, controller] = [SeatId(0), SeatId(1)];
        let catalog = fixture_catalog_v6(vec![CardDefinition {
            id: card.into(), name:"Departure fixture".into(), layout:Default::default(),
            secondary_face:None, card_types:vec![CardType::Creature], legendary:false, basic:false,
            snow:false, world:false, token:false, subtypes:vec![], keywords:vec![], colors:vec![],
            color_identity:vec![], power:Some(2), toughness:Some(2),
            mana_cost:Some(ManaCost {generic:2,colored:[0;6]}), aura_enchant:None,
            abilities:vec![fixture_ability(format!("{card}:spell"),AbilityKind::Spell,vec![],vec![])],
            source:fixture_card_provenance(),saga_final_chapter:None,
        }]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"revolt-history".into(),seed:78,first_player:owner,config:GameConfig::default(),
            players:vec![FixturePlayer {label:"Owner".into(),life:40},FixturePlayer {label:"Controller".into(),life:40}],
            cards: vec![FixtureCard {definition:card.into(), owner, controller,
                zone:Zone::Battlefield,tapped:false,commander:false}],
        }).unwrap();
        crate::game::events::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let subject=state.battlefield().next().unwrap().reference();
        assert!(!controller_had_battlefield_departure_this_turn(&state,controller));
        let proposal=crate::game::events::ZoneProposal::for_object(&state,subject,Zone::Exile,None).unwrap();
        let crate::game::events::ZoneProgress::Complete(draft)=
            crate::game::events::prepare_zone_change(&state,&catalog,vec![proposal]).unwrap()
        else { panic!("ordinary departure has no selection") };
        let arrival = crate::game::events::commit_zone_change(&mut state,&catalog,draft)
            .unwrap().remove(0);
        assert!(matches!(event_kind_at(&state, arrival.event),
            Some(EventKind::ZoneChanged { from: Some(prior), details: Some(details), .. })
                if *prior == subject && details.before.is_none()
                    && details.participants.is_some_and(|roles| roles.controller == controller)));
        assert!(controller_had_battlefield_departure_this_turn(&state,controller));
        assert!(!controller_had_battlefield_departure_this_turn(&state,owner));
        state.scheduler.turn.number=2;
        assert!(!controller_had_battlefield_departure_this_turn(&state,controller));
    }

    #[test]
    fn imported_suffix_checks_actual_identity_and_nonzero_origin() {
        let make = |id| Event {
            id: EventId(id),
            cause: None,
            kind: EventKind::CardDrawn {
                seat: SeatId(0),
                facts: None,
            },
        };
        let rows = [make(19), make(20), make(22)];
        assert!(event_at_rows(&rows, EventId(18)).is_none());
        assert_eq!(event_at_rows(&rows, EventId(20)), Some(&rows[1]));
        assert!(event_at_rows(&rows, EventId(21)).is_none());
        assert!(event_at_rows(&rows, EventId(22)).is_none());
        assert!(event_at_rows(&[make(0)], EventId(0)).is_none());
        assert_eq!(event_range_from(&rows, EventId(20)), &rows[1..]);
        assert!(event_range_from(&rows, EventId(18)).is_empty());
        assert!(event_range_from(&rows, EventId(22)).is_empty());
    }

    #[test]
    fn crime_targets_two_opponents_produces_one_summary_with_both_opponents() {
        let targets = [
            Target::Player { seat: SeatId(2) },
            Target::Player { seat: SeatId(1) },
            Target::Player { seat: SeatId(2) },
        ];
        let summary = classify_crime_targets(SeatId(0), &targets, &[], |_| None, |_| None)
            .expect("targeting opponents must be a crime");
        assert_eq!(summary.affected_opponents, vec![SeatId(1), SeatId(2)]);
        assert!(summary.classes.opponent);
        assert!(!summary.classes.opponent_permanent);
        assert!(!summary.classes.opponent_spell_or_ability);
        assert!(!summary.classes.opponent_graveyard_card);
    }

    #[test]
    fn crime_preserves_all_four_target_classes_and_ignores_friendly_targets() {
        let perm_opp = obj(10);
        let perm_own = obj(11);
        let gy_opp = obj(20);
        let gy_own = obj(21);
        let stack_opp = StackId(30);
        let stack_own = StackId(31);
        let targets = [
            Target::Player { seat: SeatId(0) },
            Target::Player { seat: SeatId(1) },
            Target::Object { object: perm_opp },
            Target::Object { object: perm_own },
            Target::Object { object: gy_opp },
            Target::Object { object: gy_own },
            Target::Stack { stack: stack_opp },
            Target::Stack { stack: stack_own },
        ];
        let permanents = [
            TargetedPermanent {
                object: perm_opp,
                controller: SeatId(2),
            },
            TargetedPermanent {
                object: perm_own,
                controller: SeatId(0),
            },
        ];
        let summary = classify_crime_targets(
            SeatId(0),
            &targets,
            &permanents,
            |object| match object {
                x if x == gy_opp => Some(SeatId(3)),
                x if x == gy_own => Some(SeatId(0)),
                _ => None,
            },
            |stack| match stack {
                x if x == stack_opp => Some(SeatId(1)),
                x if x == stack_own => Some(SeatId(0)),
                _ => None,
            },
        )
        .expect("mixed opponent targets must be a crime");
        assert_eq!(
            summary.affected_opponents,
            vec![SeatId(1), SeatId(2), SeatId(3)]
        );
        assert!(summary.classes.opponent);
        assert!(summary.classes.opponent_permanent);
        assert!(summary.classes.opponent_spell_or_ability);
        assert!(summary.classes.opponent_graveyard_card);
    }

    #[test]
    fn non_targeting_and_friendly_only_choices_record_no_crime() {
        assert!(classify_crime_targets(SeatId(0), &[], &[], |_| None, |_| None).is_none());
        let own_perm = obj(5);
        let own_gy = obj(6);
        let own_stack = StackId(7);
        let friendly = [
            Target::Player { seat: SeatId(0) },
            Target::Object { object: own_perm },
            Target::Object { object: own_gy },
            Target::Stack { stack: own_stack },
        ];
        let permanents = [TargetedPermanent {
            object: own_perm,
            controller: SeatId(0),
        }];
        assert!(
            classify_crime_targets(
                SeatId(0),
                &friendly,
                &permanents,
                |obj| (obj == own_gy).then_some(SeatId(0)),
                |st| (st == own_stack).then_some(SeatId(0)),
            )
            .is_none()
        );
    }

    #[test]
    fn crime_matches_actor_respects_player_relation() {
        use crate::game::artifacts::trigger::PlayerRelation;
        assert!(crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Controller));
        assert!(!crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Controller));
        assert!(crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Opponent));
        assert!(!crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Opponent));
        assert!(crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Any));
        assert!(crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Any));
    }
}
