//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, Catalog, CounterKind, EntryRule,
        ManaColor, ManaCost, fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::combat::{
        Attack, AttackAssignment, AttackRecipient, AttackedObject, AttackedPermanent,
        AttackedPermanentKind, CombatEvent, EnteringAttack, EntryAim, PaidUnblockedDeparture,
        commit_attacking_entry, prepare_attacking_entry,
    };
    use crate::game::events::{self, EventId, EventKind};
    use crate::game::layers::CharacteristicRead;
    use np_rules_combat::combat::aims::{candidates, object_aim_is_current};
    use crate::game::scheduler::{SchedulerEvent, Step};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, State, Zone,
    };

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn test_uuid(id: &str) -> String {
        let mut hex = String::with_capacity(32);
        for byte in id.bytes().chain(std::iter::repeat(0u8)).take(16) {
            use std::fmt::Write;
            let _ = write!(hex, "{byte:02x}");
        }
        format!(
            "{}-{}-{}-{}-{}",
            &hex[0..8],
            &hex[8..12],
            &hex[12..16],
            &hex[16..20],
            &hex[20..32]
        )
    }

    fn permanent_def(id: &str, card_types: Vec<CardType>) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        let mut abilities = vec![fixture_ability(
            format!("{uuid}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        if card_types.contains(&CardType::Battle) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                vec![],
                vec![],
            ));
        } else if card_types.contains(&CardType::Planeswalker) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                vec![],
                vec![],
            ));
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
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

    #[test]
    fn battle_protector_aims_and_revalidation_enforce_cr310() {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                permanent_def("siege_b", vec![CardType::Battle]),
                permanent_def("siege_a", vec![CardType::Battle]),
                permanent_def("unprotected", vec![CardType::Battle]),
                permanent_def("dual", vec![CardType::Planeswalker, CardType::Battle]),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "battle-aims-tests".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("siege_b"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("siege_a"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("unprotected"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("dual"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |state: &State, def: &str| {
            let uuid = test_uuid(def);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let siege_b = find(&state, "siege_b");
        let siege_a = find(&state, "siege_a");
        let dual = find(&state, "dual");
        state.object_mut(siege_b).unwrap().battle_protector = Some(B);
        state.object_mut(siege_a).unwrap().battle_protector = Some(A);
        state.object_mut(dual).unwrap().battle_protector = Some(C);

        let aims = candidates(
            &np_rules_combat::host::CharacteristicRead::new(
                &state,
                &catalog,
                &super::super::runtime_host::RuntimeCombatHost,
            ),
            A,
        )
        .unwrap();
        let expected_siege = AttackedObject {
            permanent: AttackedPermanent {
                object: siege_b,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: B,
        };
        let expected_dual_pw = AttackedObject {
            permanent: AttackedPermanent {
                object: dual,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: B,
        };
        let expected_dual_battle = AttackedObject {
            permanent: AttackedPermanent {
                object: dual,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: C,
        };
        assert_eq!(
            aims,
            vec![
                AttackRecipient::Player(B),
                AttackRecipient::Player(C),
                AttackRecipient::Object(expected_siege),
                AttackRecipient::Object(expected_dual_pw),
                AttackRecipient::Object(expected_dual_battle),
            ]
        );
        assert!(
            object_aim_is_current(
                &super::super::runtime_host::RuntimeCombatHost,
                &state,
                &catalog,
                expected_siege
            )
            .unwrap()
        );
        // Protector change invalidates the previous Battle aim.
        state.object_mut(siege_b).unwrap().battle_protector = Some(C);
        assert!(
            !object_aim_is_current(
                &super::super::runtime_host::RuntimeCombatHost,
                &state,
                &catalog,
                expected_siege
            )
            .unwrap()
        );
    }

    fn creature_def(id: &str) -> CardDefinition {
        let mut def = permanent_def(id, vec![CardType::Creature]);
        def.power = Some(2);
        def.toughness = Some(2);
        def
    }

    struct EnteringAttackFixture {
        catalog: Catalog,
        state: State,
        stale_combat: EventId,
        combat: EventId,
        cause: EventId,
        paid_attacker: ObjectRef,
        untapped: ObjectRef,
        untapped_arrival: EventId,
        tapped: ObjectRef,
        tapped_arrival: EventId,
    }

    fn setup_entering_attack_fixture() -> EnteringAttackFixture {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                creature_def("paid_attacker"),
                creature_def("untapped_entry"),
                creature_def("tapped_entry"),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "entering-attack-tests".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("paid_attacker"),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("untapped_entry"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("tapped_entry"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find_in = |state: &State, zone: Zone, def: &str| {
            let uuid = test_uuid(def);
            state
                .cards()
                .find(|card| card.zone == zone && card.definition == uuid)
                .unwrap()
                .reference()
        };
        let paid_attacker = find_in(&state, Zone::Hand, "paid_attacker");
        let untapped = find_in(&state, Zone::Battlefield, "untapped_entry");
        let tapped = find_in(&state, Zone::Battlefield, "tapped_entry");

        let stale_combat = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: A,
                step: Step::BeginningCombat,
            }),
        )
        .unwrap();
        state.scheduler.turn.step = Step::BeginningCombat;
        let combat = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: A,
                step: Step::BeginningCombat,
            }),
        )
        .unwrap();
        super::super::begin_combat_with_receipt(&mut state, combat).unwrap();
        state.scheduler.turn.step = Step::DeclareBlockers;

        let cause = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(paid_attacker),
                origin: Zone::Battlefield,
                to: Some(paid_attacker),
                destination: Zone::Hand,
                entry: None,
                details: None,
            },
        )
        .unwrap();
        let untapped_arrival = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(untapped),
                destination: Zone::Battlefield,
                entry: None,
                details: None,
            },
        )
        .unwrap();
        let tapped_arrival = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(tapped),
                destination: Zone::Battlefield,
                entry: None,
                details: None,
            },
        )
        .unwrap();

        EnteringAttackFixture {
            catalog,
            state,
            stale_combat,
            combat,
            cause,
            paid_attacker,
            untapped,
            untapped_arrival,
            tapped,
            tapped_arrival,
        }
    }

    #[test]
    fn tapped_and_untapped_attacking_entry_respect_tap_requirement() {
        let mut f = setup_entering_attack_fixture();
        let untapped_chosen = EnteringAttack {
            controller: A,
            arrival: f.untapped,
            arrival_event: f.untapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(B)),
        };
        let tapped_chosen = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(B)),
        };
        let untapped_ninjutsu = EnteringAttack {
            controller: A,
            arrival: f.untapped,
            arrival_event: f.untapped_arrival,
            combat: f.combat,
            aim: EntryAim::FromPaidAttacker(PaidUnblockedDeparture {
                attacker: f.paid_attacker,
                combat: f.combat,
                aim: AttackRecipient::Player(B),
                cause: f.cause,
            }),
        };
        let tapped_ninjutsu = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::FromPaidAttacker(PaidUnblockedDeparture {
                attacker: f.paid_attacker,
                combat: f.combat,
                aim: AttackRecipient::Player(C),
                cause: f.cause,
            }),
        };

        // Default prepare_attacking_entry continues to require tapped arrival.
        assert_eq!(
            prepare_attacking_entry(&f.state, &f.catalog, untapped_chosen).unwrap(),
            None
        );
        assert_eq!(
            prepare_attacking_entry(&f.state, &f.catalog, untapped_ninjutsu).unwrap(),
            None
        );

        // CR 702.49a Ninjutsu cannot opt out of tapped arrival.
        assert!(
            untapped_ninjutsu
                .prepare_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &f.state, &f.catalog, false)
                .is_err()
        );
        assert!(
            tapped_ninjutsu
                .prepare_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &f.state, &f.catalog, false)
                .is_err()
        );
        let checked_ninjutsu = prepare_attacking_entry(&f.state, &f.catalog, tapped_ninjutsu)
            .unwrap()
            .expect("tapped ninjutsu entry should be accepted");
        assert_eq!(checked_ninjutsu.assignment.defender, C);
        assert!(!checked_ninjutsu.recipient_removed);

        // CR 508.4 chosen entry accepts untapped arrival without tapping it.
        let receipt = untapped_chosen
            .commit_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &mut f.state, &f.catalog, false)
            .unwrap()
            .expect("untapped chosen entry should commit");
        assert!(matches!(
            events::event_at(&f.state, receipt).map(|event| &event.kind),
            Some(EventKind::Combat(CombatEvent::EnteredAttacking { assignment, arrival, .. }))
                if assignment.attacker == f.untapped
                    && assignment.defender == B
                    && *arrival == f.untapped_arrival
        ));
        assert!(!f.state.object(f.untapped).unwrap().tapped);
        assert!(f.state.combat.is_attacking(f.untapped));
        assert!(f.state.combat.had_attackers);

        // Default tapped chosen entry continues to commit cleanly.
        assert!(
            commit_attacking_entry(&mut f.state, &f.catalog, tapped_chosen)
                .unwrap()
                .is_some()
        );
        assert!(f.state.object(f.tapped).unwrap().tapped);
        assert!(f.state.combat.is_attacking(f.tapped));
    }

    #[test]
    fn entering_attack_rejects_wrong_combat_epoch() {
        let f = setup_entering_attack_fixture();
        let wrong_epoch = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.stale_combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(B)),
        };
        assert!(prepare_attacking_entry(&f.state, &f.catalog, wrong_epoch).is_err());
        assert!(
            wrong_epoch
                .prepare_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &f.state, &f.catalog, false)
                .is_err()
        );
    }

    #[test]
    fn entering_attack_handles_defending_player_removal() {
        let mut f = setup_entering_attack_fixture();
        f.state.eliminate_many(&[B]).unwrap();

        let chosen_tapped = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(B)),
        };
        let chosen_untapped = EnteringAttack {
            controller: A,
            arrival: f.untapped,
            arrival_event: f.untapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(B)),
        };
        let paid_removed = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::FromPaidAttacker(PaidUnblockedDeparture {
                attacker: f.paid_attacker,
                combat: f.combat,
                aim: AttackRecipient::Player(B),
                cause: f.cause,
            }),
        };

        assert!(prepare_attacking_entry(&f.state, &f.catalog, chosen_tapped).is_err());
        assert!(
            chosen_untapped
                .prepare_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &f.state, &f.catalog, false)
                .is_err()
        );
        let checked = prepare_attacking_entry(&f.state, &f.catalog, paid_removed)
            .unwrap()
            .expect("paid unblocked departure keeps removed defending player");
        assert!(checked.recipient_removed);
        assert_eq!(checked.assignment.defender, B);
    }

    #[test]
    fn entering_attack_rejects_invalid_self_attack() {
        let f = setup_entering_attack_fixture();
        let self_tapped = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(A)),
        };
        let self_untapped = EnteringAttack {
            controller: A,
            arrival: f.untapped,
            arrival_event: f.untapped_arrival,
            combat: f.combat,
            aim: EntryAim::Chosen(AttackRecipient::Player(A)),
        };
        let self_paid = EnteringAttack {
            controller: A,
            arrival: f.tapped,
            arrival_event: f.tapped_arrival,
            combat: f.combat,
            aim: EntryAim::FromPaidAttacker(PaidUnblockedDeparture {
                attacker: f.paid_attacker,
                combat: f.combat,
                aim: AttackRecipient::Player(A),
                cause: f.cause,
            }),
        };

        assert!(prepare_attacking_entry(&f.state, &f.catalog, self_tapped).is_err());
        assert!(
            self_untapped
                .prepare_with_tap_requirement(&super::super::runtime_host::RuntimeCombatHost, &f.state, &f.catalog, false)
                .is_err()
        );
        assert!(prepare_attacking_entry(&f.state, &f.catalog, self_paid).is_err());
    }
}
