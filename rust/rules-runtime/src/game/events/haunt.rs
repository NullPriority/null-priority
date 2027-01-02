//! Thin shim forwarding to np_rules_events_core::haunt.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId, Trigger};
use crate::game::artifacts::Catalog;
use crate::game::state::State;

pub(crate) use np_rules_events_core::haunt::record_link;

pub(super) fn discover(
    state: &mut State,
    catalog: &Catalog,
    events: &[EventId],
) -> Result<(), EventError> {
    np_rules_events_core::haunt::discover(&RuntimeEventsCoreHost, state, catalog, events)
}

pub(super) fn validates(state: &State, trigger: &Trigger) -> bool {
    np_rules_events_core::haunt::validates(&RuntimeEventsCoreHost, state, trigger)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::EventKind;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardType, ManaCost, ObjectPredicate, Operation,
        TargetRequirement, TriggerEvent, fixture_ability, fixture_card_provenance,
        fixture_catalog_v6,
    };
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneArrival, ZoneOptions,
        ZoneProgress, ZoneProposal, ZoneTiming, commit_zone_change, prepare_zone_with_options,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone};

    const CARD: &str = "61000000-0000-0000-0000-000000000001";
    const OWNER: SeatId = SeatId(0);
    const OTHER: SeatId = SeatId(1);

    fn fixture() -> (Catalog, State, ObjectRef, ObjectRef) {
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CARD.into(),
            name: "Haunt fixture".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(format!("{CARD}:spell"), AbilityKind::Spell, vec![], vec![]),
                fixture_ability(
                    format!("{CARD}:haunt"),
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            cardinality: Cardinality::EachMember,
                            limit: None,
                            intervening: None,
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
                        }),
                    },
                    vec![TargetRequirement::Creature],
                    vec![Operation::Haunt { target: 0 }],
                ),
                fixture_ability(
                    format!("{CARD}:entry"),
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    vec![],
                    vec![Operation::Draw { amount: 1 }],
                ),
                fixture_ability(
                    format!("{CARD}:linked"),
                    AbilityKind::Triggered {
                        event: TriggerEvent::HauntedPermanentDied,
                    },
                    vec![],
                    vec![Operation::Draw { amount: 1 }],
                ),
            ],
        };
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "haunt-incarnation".into(),
                seed: 7,
                first_player: OWNER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Owner".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Other".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CARD.into(),
                        owner: OWNER,
                        controller: OTHER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CARD.into(),
                        owner: OTHER,
                        controller: OTHER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        super::super::enable_event_time(&mut state).unwrap();
        let source = state
            .battlefield()
            .find(|card| card.owner == OWNER)
            .unwrap()
            .reference();
        let host = state
            .battlefield()
            .find(|card| card.owner == OTHER)
            .unwrap()
            .reference();
        (catalog, state, source, host)
    }

    fn move_card(state: &mut State, catalog: &Catalog, object: ObjectRef, to: Zone) -> ZoneArrival {
        let proposal = ZoneProposal::for_object(state, object, to, None).unwrap();
        let ZoneProgress::Complete(draft) =
            prepare_zone_with_options(state, catalog, vec![proposal], ZoneOptions::default())
                .unwrap()
        else {
            panic!("fixture has no zone replacement")
        };
        commit_zone_change(state, catalog, draft)
            .unwrap()
            .pop()
            .unwrap()
    }

    #[test]
    fn haunt_receipt_binds_exiled_owner_and_original_host_across_replay() {
        let (catalog, mut state, source, host) = fixture();
        let source_death = move_card(&mut state, &catalog, source, Zone::Graveyard);
        let exile = move_card(&mut state, &catalog, source_death.object, Zone::Exile);
        assert!(record_link(&mut state, source_death.event, &exile, host).unwrap());
        let mut stale = state.clone();
        let death = move_card(&mut state, &catalog, host, Zone::Graveyard);
        let linked = state
            .events
            .triggers
            .waiting()
            .find(|trigger| trigger.ability == format!("{CARD}:linked"))
            .unwrap()
            .clone();
        assert_eq!(linked.cause, death.event);
        assert_eq!(linked.controller, OWNER);
        assert_eq!(linked.source, Some(exile.object));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        super::super::validate_trigger_receipt(&restored, &catalog, &linked).unwrap();
        let mut changed = linked;
        changed.controller = OTHER;
        assert!(super::super::validate_trigger_receipt(&restored, &catalog, &changed).is_err());

        let mut public_exit = stale.clone();
        let hidden = move_card(&mut stale, &catalog, exile.object, Zone::Hand);
        assert!(matches!(
            super::super::event_at(&stale, hidden.event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged {
                from: None,
                to: None,
                origin: Zone::Exile,
                ..
            })
        ));
        assert_eq!(
            super::super::departure(&stale, exile.object).unwrap().event,
            hidden.event
        );
        move_card(&mut stale, &catalog, host, Zone::Graveyard);
        assert!(
            stale
                .events
                .triggers
                .waiting()
                .all(|trigger| trigger.ability != format!("{CARD}:linked"))
        );

        let public = move_card(&mut public_exit, &catalog, exile.object, Zone::Graveyard);
        assert!(matches!(
            super::super::event_at(&public_exit, public.event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged { from: None, to: Some(actual), origin: Zone::Exile, .. })
                if *actual == public.object
        ));
        move_card(&mut public_exit, &catalog, host, Zone::Graveyard);
        assert!(
            public_exit
                .events
                .triggers
                .waiting()
                .all(|trigger| trigger.ability != format!("{CARD}:linked"))
        );
    }

    #[test]
    fn haunt_ignores_reincarnated_creature_and_nonexile_movement() {
        let (catalog, mut state, source, host) = fixture();
        let source_death = move_card(&mut state, &catalog, source, Zone::Graveyard);
        let mut redirected = state.clone();
        let hand = move_card(&mut redirected, &catalog, source_death.object, Zone::Hand);
        assert!(!record_link(&mut redirected, source_death.event, &hand, host).unwrap());
        let exile = move_card(&mut state, &catalog, source_death.object, Zone::Exile);
        assert!(record_link(&mut state, exile.event, &exile, host).is_err());
        assert!(record_link(&mut state, source_death.event, &exile, host).unwrap());
        let hand = move_card(&mut state, &catalog, host, Zone::Hand);
        let returned = move_card(&mut state, &catalog, hand.object, Zone::Battlefield);
        assert_ne!(returned.object, host);
        move_card(&mut state, &catalog, returned.object, Zone::Graveyard);
        assert!(
            state
                .events
                .triggers
                .waiting()
                .all(|trigger| trigger.ability != format!("{CARD}:linked"))
        );
    }
}
