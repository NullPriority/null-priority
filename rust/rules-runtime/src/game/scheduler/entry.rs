//! Thin forwarding shim over `np_rules_scheduler_flows::entry`.

pub use np_rules_scheduler_flows::entry::{decode_zone_choice, zone_choice_slot};
pub(crate) use super::EntryFrameExt;

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::SchedulerEvent;
    use crate::game::actions::LandAnnouncement;
    use crate::game::artifacts::cast_permissions::{CastPermission, TopOfLibraryFilter};
    use crate::game::artifacts::{AbilityKind, CardDefinition, CardType, Catalog, Keyword, ManaColor};
    use crate::game::effects::static_permissions::StaticActionPermission;
    use crate::game::events::{self, EventKind, ZoneChoice, ZoneChoiceKind, ZoneProgress, ZoneProposal, ZoneSelection};
    use crate::game::state::{ObjectId, ObjectRef, SeatId, State, Zone};
    use crate::game::wire::{ChoiceInput, ChoiceValue, DecisionId, ErrorCode, Selection};
    use np_rules_state_data::scheduler::entry::{EntryFrame, EntryResume};

    fn choice(kind: ZoneChoiceKind) -> ZoneChoice {
        ZoneChoice {
            actor: SeatId(1),
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 2,
            },
            destination: Zone::Battlefield,
            kind,
        }
    }

    fn reply(slot: &str, option: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: vec![ChoiceValue::Option { id: option.into() }],
            }],
        }
    }

    #[test]
    fn a_held_color_accepts_its_exact_offer_only() {
        let held = choice(ZoneChoiceKind::EntryColor {
            colors: vec![
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ],
        });
        assert_eq!(
            ZoneSelection::ChooseColor {
                color: ManaColor::Blue
            },
            decode_zone_choice(&held, &reply("entry_color", "U")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_color", "C")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_life", "U")).is_err());
    }

    #[test]
    fn a_life_choice_requires_one_reply_and_preserves_the_old_commander_slot() {
        let held = choice(ZoneChoiceKind::EntryPayLife { amount: 2 });
        assert_eq!(
            ZoneSelection::EnterTapped,
            decode_zone_choice(&held, &reply("entry_life", "enter_tapped")).unwrap()
        );
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
        assert!(decode_zone_choice(&held, &reply("replacement", "command")).is_err());
        let commander = choice(ZoneChoiceKind::CommanderDestination);
        assert_eq!("replacement", zone_choice_slot(&commander).unwrap().id);
    }

    #[test]
    fn optional_counters_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryOptionalCounters {
            counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
            amount: 1,
        });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_optional_counters", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "put_counters".into()
                },
                ChoiceValue::Option {
                    id: "decline".into()
                },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_optional_counters", "put_counters")).unwrap()
        );
        assert_eq!(
            ZoneSelection::DeclineEntryCounters,
            decode_zone_choice(&held, &reply("entry_optional_counters", "decline")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "haste")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_tribute", "put_counters")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn keyword_counter_choice_requires_one_authorized_keyword() {
        use crate::game::artifacts::instruction::CounterKeyword::{Flying, FirstStrike};
        let held = choice(ZoneChoiceKind::EntryKeywordCounter { options: [Flying, FirstStrike] });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!(slot.id, "entry_keyword_counter");
        assert_eq!(slot.options.len(), 2);
        assert_eq!(decode_zone_choice(&held, &reply(&slot.id, "first_strike")).unwrap(),
            ZoneSelection::EnterWithKeywordCounter { counter: FirstStrike });
        assert!(decode_zone_choice(&held, &reply(&slot.id, "haste")).is_err());
        assert!(decode_zone_choice(&held, &reply(&slot.id, "decline")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn riot_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryRiot { amount: 1, provider: None });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_riot", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "plus_one".into()
                },
                ChoiceValue::Option { id: "haste".into() },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_riot", "plus_one")).unwrap()
        );
        assert_eq!(
            ZoneSelection::EnterWithKeyword {
                keyword: Keyword::Haste
            },
            decode_zone_choice(&held, &reply("entry_riot", "haste")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_riot", "decline")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "haste")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn tribute_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryTribute { amount: 1 });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_tribute", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "pay_tribute".into()
                },
                ChoiceValue::Option {
                    id: "decline".into()
                },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_tribute", "pay_tribute")).unwrap()
        );
        assert_eq!(
            ZoneSelection::DeclineEntryCounters,
            decode_zone_choice(&held, &reply("entry_tribute", "decline")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_tribute", "put_counters")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "decline")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    mod land_resume_tests {
        use super::*;
        use crate::game::artifacts::entry::EntryRule;
        use crate::game::artifacts::{
            AbilityDefinition, ActivationSpec, CardProvenance, ManaCost, fixture_ability,
            fixture_catalog_v6,
        };
        use crate::game::events::ZoneProgress;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const SHOCK_LAND: &str = "50000000-0000-0000-0000-000000000001";
        const PLAIN_LAND: &str = "50000000-0000-0000-0000-000000000002";
        const CRUCIBLE: &str = "50000000-0000-0000-0000-000000000003";
        const TOP_LANDS: &str = "50000000-0000-0000-0000-000000000004";

        fn card_def(
            id: &str,
            name: &str,
            types: Vec<CardType>,
            abilities: Vec<AbilityDefinition>,
        ) -> CardDefinition {
            let pin = "5".repeat(64);
            let is_land = types.contains(&CardType::Land);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: types,
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: Vec::new(),
                power: None,
                toughness: None,
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: if is_land {
                    vec![ManaColor::Green]
                } else {
                    Vec::new()
                },
                mana_cost: (!is_land).then_some(ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin,
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        }

        fn fixture_catalog() -> Catalog {
            fixture_catalog_v6(vec![
                card_def(
                    SHOCK_LAND,
                    "Shock Land",
                    vec![CardType::Land],
                    vec![
                        fixture_ability(
                            format!("{SHOCK_LAND}:mana"),
                            AbilityKind::Activated {
                                activation: ActivationSpec::from_v1(ManaColor::Green),
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{SHOCK_LAND}:entry"),
                            AbilityKind::Entry {
                                rule: EntryRule::TappedUnlessLifePaid { amount: 2 },
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
                card_def(
                    PLAIN_LAND,
                    "Plain Land",
                    vec![CardType::Land],
                    vec![fixture_ability(
                        format!("{PLAIN_LAND}:mana"),
                        AbilityKind::Activated {
                            activation: ActivationSpec::from_v1(ManaColor::Green),
                        },
                        Vec::new(),
                        Vec::new(),
                    )],
                ),
                card_def(
                    CRUCIBLE,
                    "Crucible Enabler",
                    vec![CardType::Artifact],
                    vec![
                        fixture_ability(
                            format!("{CRUCIBLE}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{CRUCIBLE}:gy-lands"),
                            AbilityKind::StaticActionPermission {
                                permission: StaticActionPermission::LandPlayOwnGraveyard,
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
                card_def(
                    TOP_LANDS,
                    "Top Library Land Enabler",
                    vec![CardType::Enchantment],
                    vec![
                        fixture_ability(
                            format!("{TOP_LANDS}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{TOP_LANDS}:top"),
                            AbilityKind::CastPermission {
                                permission: CastPermission::PlayFromTopOfLibrary {
                                    filter: TopOfLibraryFilter::Lands,
                                },
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
            ])
            .unwrap()
        }

        fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
            FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander: false,
            }
        }

        fn hold_land_frame(
            catalog: &Catalog,
            state: &mut State,
            actor: SeatId,
            source: ObjectRef,
        ) -> EntryFrame {
            if state.revision() == 0 {
                state.advance_revision().unwrap();
            }
            state.scheduler.turn = crate::game::scheduler::TurnState {
                number: 1,
                active: actor,
                step: crate::game::scheduler::Step::PrecombatMain,
                priority: Some(actor),
                direction: crate::game::scheduler::Direction::Forward,
            };
            state.scheduler.next_decision = 2;
            let proposal =
                ZoneProposal::for_object(state, source, Zone::Battlefield, Some(actor)).unwrap();
            let ZoneProgress::Awaiting(continuation) =
                events::prepare_zone_change(state, catalog, vec![proposal]).unwrap()
            else {
                panic!("expected shock land entry choice continuation");
            };
            let original_decision = DecisionId(1);
            let accepted_revision = state.revision();
            let land_plays_before = state.player(actor).unwrap().land_plays_remaining;
            let intent = events::emit(
                state,
                EventKind::Scheduler(SchedulerEvent::LandEntryAccepted {
                    actor,
                    source,
                    permission: None,
                    decision: original_decision,
                    revision: accepted_revision,
                    land_plays: land_plays_before,
                }),
            )
            .unwrap();
            EntryFrame {
                resume: EntryResume::Land {
                    announcement: LandAnnouncement {
                        actor,
                        source,
                        permission: None,
                    },
                    original_decision,
                    accepted_revision,
                    land_plays_before,
                    intent,
                },
                zone: continuation,
            }
        }

        #[test]
        fn graveyard_land_resume_revalidates_static_permission() {
            let catalog = fixture_catalog();
            let p0 = SeatId(0);
            let p1 = SeatId(1);
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "entry-resume-gy".into(),
                    seed: 1,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        fixture_card(CRUCIBLE, p0, Zone::Battlefield),
                        fixture_card(SHOCK_LAND, p0, Zone::Graveyard),
                    ],
                },
            )
            .unwrap();
            let crucible = state
                .card(state.objects_in(p0, Zone::Battlefield)[0])
                .unwrap()
                .reference();
            let land = state
                .card(state.objects_in(p0, Zone::Graveyard)[0])
                .unwrap()
                .reference();

            let frame = hold_land_frame(&catalog, &mut state, p0, land);
            assert!(frame.validate(&catalog, &state, p0).is_ok());
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p1)
                    .unwrap()
                    .is_none()
            );
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p0)
                    .unwrap()
                    .is_some()
            );

            // Phasing out or removing the Crucible enabler fails closed on resume.
            state.object_mut(crucible).unwrap().phased_out = true;
            let phased_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(phased_err.code, ErrorCode::InvalidState);

            state.object_mut(crucible).unwrap().phased_out = false;
            assert!(frame.validate(&catalog, &state, p0).is_ok());

            state.move_object(crucible, Zone::Graveyard, Some(p0)).unwrap();
            let removed_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(removed_err.code, ErrorCode::InvalidState);
            assert!(frame.authorized_prompt(&catalog, &state, p0).is_err());
        }

        #[test]
        fn library_top_land_resume_requires_permission_and_top_position_without_leaks() {
            let catalog = fixture_catalog();
            let p0 = SeatId(0);
            let p1 = SeatId(1);
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "entry-resume-lib".into(),
                    seed: 2,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        fixture_card(TOP_LANDS, p0, Zone::Battlefield),
                        fixture_card(SHOCK_LAND, p0, Zone::Library),
                        fixture_card(PLAIN_LAND, p0, Zone::Hand),
                    ],
                },
            )
            .unwrap();
            let enabler = state
                .card(state.objects_in(p0, Zone::Battlefield)[0])
                .unwrap()
                .reference();
            let top_land = state.top_of_library(p0).unwrap();
            let hand_land = state
                .card(state.objects_in(p0, Zone::Hand)[0])
                .unwrap()
                .reference();

            let frame = hold_land_frame(&catalog, &mut state, p0, top_land);
            assert!(frame.validate(&catalog, &state, p0).is_ok());
            // Hidden-info invariant: opponent never sees the top-of-library entry prompt.
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p1)
                    .unwrap()
                    .is_none()
            );
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p0)
                    .unwrap()
                    .is_some()
            );

            // Losing the top-of-library enabler fails closed.
            state.object_mut(enabler).unwrap().phased_out = true;
            let perm_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(perm_err.code, ErrorCode::InvalidState);

            // Restoring the enabler restores validity while card stays on top.
            state.object_mut(enabler).unwrap().phased_out = false;
            assert!(frame.validate(&catalog, &state, p0).is_ok());

            // Putting another card on top of the library fails closed without leaking IDs.
            let displaced_by = state.move_object(hand_land, Zone::Library, Some(p0)).unwrap();
            let moved_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(moved_err.code, ErrorCode::InvalidState);
            assert!(!moved_err.detail.contains(&displaced_by.id.0.to_string()));
            assert!(!moved_err.detail.contains(&top_land.id.0.to_string()));
            assert!(frame.authorized_prompt(&catalog, &state, p0).is_err());
        }
    }
}
