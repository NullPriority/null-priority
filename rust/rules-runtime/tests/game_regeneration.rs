#![cfg(feature = "native-game")]

use _quorune_rules_native::game::Game;
use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::events::{
    self, CommittedTapCause, DepartureCause, DestructionCause, EventId, EventKind,
    PaidDepartureKind,
};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(rows: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("approved M2.3 artifact");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let cards = rows
        .iter()
        .map(|&(name, owner, zone)| FixtureCard {
            definition: catalog
                .cards()
                .find(|definition| definition.name == name)
                .unwrap_or_else(|| panic!("missing approved real card {name}"))
                .id
                .clone(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .collect();
    let game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "regenerated-real-sources".into(),
            seed: 11,
            config: GameConfig::default(),
            first_player: A,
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
            cards,
        },
    )
    .unwrap();
    (catalog, game)
}

fn reference(game: &Game, seat: SeatId, name: &str) -> ObjectRef {
    let view = game.observe(Viewer::Seat(seat)).unwrap();
    let player = view.player(seat).unwrap();
    player
        .hand
        .iter()
        .chain(&player.battlefield)
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap()
        .reference
}

fn issue(game: &mut Game, action: impl Fn(&Action) -> bool, values: &[ChoiceValue]) -> Transition {
    let seat = game.decision_owner().expect("actual decision");
    let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| action(&offer.action))
        .unwrap_or_else(|| panic!("missing action in {:?}", decision.offers));
    let choices = values
        .iter()
        .map(|value| {
            let slot = offer
                .choices
                .iter()
                .find(|slot| slot.accepts(value))
                .unwrap();
            ChoiceInput {
                slot: slot.id.clone(),
                values: vec![value.clone()],
            }
        })
        .collect();
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    })
    .unwrap()
}

fn pass(game: &mut Game) -> Transition {
    issue(game, |action| *action == Action::Pass, &[])
}

fn target(object: ObjectRef) -> ChoiceValue {
    ChoiceValue::Target {
        target: Target::Object { object },
    }
}

fn advance(game: &mut Game, action: Action) {
    for _ in 0..16 {
        let owner = game.decision_owner().expect("game has a current decision");
        let view = game.observe(Viewer::Seat(owner)).unwrap();
        if view
            .decision
            .unwrap()
            .offers
            .iter()
            .any(|offer| offer.action == action)
        {
            return;
        }
        pass(game);
    }
    panic!("missing requested combat decision");
}

fn grant(game: &mut Game, source: ObjectRef, goblin: ObjectRef, subject: ObjectRef) -> EventId {
    assert_eq!(game.decision_owner(), Some(B));
    let activation = issue(
        game,
        |action| matches!(action, Action::Activate {source: actual, ..} if *actual == source),
        &[target(subject), ChoiceValue::CostObject { object: goblin }],
    );
    let activated = activation
        .events
        .iter()
        .find(|row| {
            matches!(&row.kind,
        EventKind::AbilityActivated { seat: B, source: actual, targets, .. }
            if *actual == source && targets.as_slice() == [Target::Object { object: subject }])
        })
        .unwrap()
        .id;
    {
        let snapshot = game.snapshot();
        let paid = events::departure(snapshot.state(), goblin).unwrap();
        assert!(matches!(
            &paid.cause,
            DepartureCause::PaidCost {
                payer: B,
                operation: PaidDepartureKind::Sacrifice,
                ..
            }
        ));
        assert_eq!(paid.destination, Zone::Graveyard);
        assert!(!snapshot.state().object(subject).unwrap().tapped);
    }
    pass(game);
    let resolved = pass(game);
    let shield = resolved.events.iter().find(|row| matches!(row.kind,
        EventKind::RegenerationShieldCreated { subject: actual, creator: B, .. } if actual == subject)).unwrap();
    assert_eq!(shield.cause, Some(activated));
    assert!(!game.snapshot().state().object(subject).unwrap().tapped);
    shield.id
}

#[test]
#[ignore = "requires the exact approved M2.3 artifact with Goblin Chirurgeon"]
fn chirurgeon_shields_replace_day_but_not_wrath_or_exile() {
    for (name, gone) in [
        ("Day of Judgment", None),
        ("Wrath of God", Some(Zone::Graveyard)),
        ("Swords to Plowshares", Some(Zone::Exile)),
    ] {
        let (catalog, mut game) = fixture(&[
            (name, A, Zone::Hand),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Goblin Chirurgeon", B, Zone::Battlefield),
            ("Mogg Fanatic", B, Zone::Battlefield),
            ("Fanatical Firebrand", B, Zone::Battlefield),
            ("Grizzly Bears", B, Zone::Battlefield),
        ]);
        let spell = reference(&game, A, name);
        let surgeon = reference(&game, B, "Goblin Chirurgeon");
        let first = reference(&game, B, "Mogg Fanatic");
        let second = reference(&game, B, "Fanatical Firebrand");
        let subject = reference(&game, B, "Grizzly Bears");
        let picks = if gone == Some(Zone::Exile) {
            vec![target(subject)]
        } else {
            vec![]
        };
        issue(
            &mut game,
            |action| matches!(action, Action::Cast {source, ..} if *source == spell),
            &picks,
        );
        pass(&mut game);
        let first_shield = grant(&mut game, surgeon, first, subject);
        pass(&mut game);
        let second_shield = grant(&mut game, surgeon, second, subject);
        assert_ne!(first_shield, second_shield);

        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        game = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
        pass(&mut game);
        let resolved = pass(&mut game);
        let used: Vec<_> = resolved
            .events
            .iter()
            .filter_map(|row| match row.kind {
                EventKind::RegenerationApplied {
                    subject: actual,
                    shield,
                    ..
                } if actual == subject => Some((row.id, shield)),
                _ => None,
            })
            .collect();
        let snapshot = game.snapshot();
        if let Some(zone) = gone {
            assert!(used.is_empty());
            assert!(snapshot.state().object(subject).is_err());
            assert_eq!(snapshot.state().card(subject.id).unwrap().zone, zone);
        } else {
            let [(replacement, consumed)] = used.as_slice() else {
                panic!("one actual destruction replacement");
            };
            assert_eq!(*consumed, first_shield);
            let current = snapshot.state().object(subject).unwrap();
            assert_eq!(current.zone, Zone::Battlefield);
            assert!(current.tapped);
            assert!(
                resolved
                    .events
                    .iter()
                    .any(|row| row.cause == Some(*replacement)
                        && matches!(&row.kind, EventKind::TapChanged { before, tapped: true,
                    cause: CommittedTapCause::Regeneration { receipt }, .. }
                        if before.reference == subject && *receipt == *replacement))
            );
            assert!(!resolved.events.iter().any(|row| matches!(row.kind,
                EventKind::ZoneChanged { from: Some(actual), .. } if actual == subject)));
        }
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 artifact with Goblin Chirurgeon"]
fn lethal_and_deathtouch_share_the_same_regeneration_commit() {
    for (attacker_name, blocker_name, expected_deathtouch) in [
        ("Grizzly Bears", "Runeclaw Bear", false),
        ("Vampire Nighthawk", "Seraph of Dawn", true),
    ] {
        let (_, mut game) = fixture(&[
            (attacker_name, A, Zone::Battlefield),
            (blocker_name, B, Zone::Battlefield),
            ("Goblin Chirurgeon", B, Zone::Battlefield),
            ("Mogg Fanatic", B, Zone::Battlefield),
            ("Plains", A, Zone::Library),
            ("Plains", B, Zone::Library),
        ]);
        let attacker = reference(&game, A, attacker_name);
        let subject = reference(&game, B, blocker_name);
        let surgeon = reference(&game, B, "Goblin Chirurgeon");
        let goblin = reference(&game, B, "Mogg Fanatic");
        advance(&mut game, Action::DeclareAttackers);
        issue(
            &mut game,
            |action| *action == Action::DeclareAttackers,
            &[ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        );
        advance(&mut game, Action::DeclareBlockers);
        issue(
            &mut game,
            |action| *action == Action::DeclareBlockers,
            &[target(attacker)],
        );
        pass(&mut game);
        let shield = grant(&mut game, surgeon, goblin, subject);
        let mut replaced = None;
        for _ in 0..8 {
            let step = pass(&mut game);
            replaced = step.events.into_iter().find(|row| {
                matches!(row.kind,
                EventKind::RegenerationApplied { subject: actual, .. } if actual == subject)
            });
            if replaced.is_some() {
                break;
            }
        }
        let row = replaced.expect("actual lethal SBA must consume the prepared regeneration");
        let EventKind::RegenerationApplied {
            shield: used,
            cause,
            marked_damage,
            deathtouch_damage,
            removed_from_combat,
            ..
        } = row.kind
        else {
            unreachable!()
        };
        assert_eq!(used, shield);
        assert_eq!(
            cause,
            if expected_deathtouch {
                DestructionCause::Deathtouch
            } else {
                DestructionCause::LethalDamage
            }
        );
        assert_eq!(marked_damage, 2);
        assert_eq!(deathtouch_damage, expected_deathtouch);
        assert!(removed_from_combat);
        let snapshot = game.snapshot();
        let current = snapshot.state().object(subject).unwrap();
        assert!(current.tapped);
        assert_eq!(current.marked_damage, 0);
        assert!(!current.deathtouch_damage);
        if expected_deathtouch {
            assert_eq!(snapshot.state().player(A).unwrap().life, 42);
            assert_eq!(snapshot.state().player(B).unwrap().life, 42);
            assert!(snapshot.state().object(attacker).is_ok());
        } else {
            assert!(snapshot.state().object(attacker).is_err());
            assert_eq!(
                snapshot.state().card(attacker.id).unwrap().zone,
                Zone::Graveyard
            );
        }
    }
}
