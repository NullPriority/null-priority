//! Real developer-pack M2.1 interaction witnesses.

#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::Game;
use crate::game::artifacts::{CardId, CardType, Catalog, Keyword, Operation, RecipientRef};
use crate::game::events::{self, DamageTarget, EventKind};
use crate::game::layers;
use crate::game::scheduler;
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Error, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

pub(super) const A: SeatId = SeatId(0);
pub(super) const B: SeatId = SeatId(1);
const C: SeatId = SeatId(2);
const D: SeatId = SeatId(3);

fn pack() -> Arc<Catalog> {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("set the audited M2.1 compiled pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn definition(catalog: &Catalog, name: &str) -> CardId {
    catalog
        .cards()
        .find(|entry| entry.name == name)
        .unwrap_or_else(|| panic!("missing fixture definition {name}"))
        .id
        .clone()
}

pub(super) fn fixture_card(
    catalog: &Catalog,
    name: &str,
    owner: SeatId,
    controller: SeatId,
    zone: Zone,
) -> FixtureCard {
    FixtureCard {
        definition: definition(catalog, name),
        owner,
        controller,
        zone,
        tapped: false,
        commander: false,
    }
}

pub(super) fn game(catalog: &Arc<Catalog>, players: u16, cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "real-stateful-effects".into(),
            seed: 2026,
            first_player: A,
            config: GameConfig::default(),
            players: (0..players)
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {seat}"),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

pub(super) fn object(
    game: &Game,
    catalog: &Catalog,
    seat: SeatId,
    zone: Zone,
    name: &str,
) -> ObjectRef {
    let id = definition(catalog, name);
    game.state
        .objects_in(seat, zone)
        .iter()
        .filter_map(|object| game.state.card(*object))
        .find(|card| card.definition == id)
        .unwrap()
        .reference()
}

pub(super) fn command(
    game: &Game,
    seat: SeatId,
    filter: impl Fn(&Action) -> bool,
    selection: Selection,
) -> Command {
    let decision = game
        .observe(Viewer::Seat(seat))
        .unwrap()
        .decision
        .expect("actual pilot decision");
    let offer = decision
        .offers
        .iter()
        .find(|offer| filter(&offer.action))
        .unwrap();
    Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection,
    }
}

pub(super) fn target(target: Target) -> Selection {
    Selection {
        choices: vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target { target }],
        }],
    }
}

pub(super) fn named_option(slot: &str, option: &str) -> Selection {
    Selection {
        choices: vec![ChoiceInput {
            slot: slot.into(),
            values: vec![ChoiceValue::Option { id: option.into() }],
        }],
    }
}

pub(super) fn pass(game: &mut Game) -> Transition {
    let seat = game.decision_owner().expect("live priority");
    let answer = command(
        game,
        seat,
        |action| *action == Action::Pass,
        Selection::default(),
    );
    game.submit(&answer).unwrap()
}

pub(super) fn pass_round(game: &mut Game) -> Transition {
    let seats = game.state.live_seats().count();
    for _ in 1..seats {
        pass(game);
    }
    pass(game)
}

pub(super) fn tap(game: &mut Game, seat: SeatId, source: ObjectRef) {
    let answer = command(
        game,
        seat,
        |action| matches!(action, Action::Activate { source: live, .. } if *live == source),
        Selection::default(),
    );
    game.submit(&answer).unwrap();
}

pub(super) fn cast(
    game: &mut Game,
    seat: SeatId,
    source: ObjectRef,
    chosen: Option<Target>,
) -> Transition {
    let answer = command(
        game,
        seat,
        |action| matches!(action, Action::Cast { source: live, .. } if *live == source),
        chosen.map_or_else(Selection::default, target),
    );
    game.submit(&answer).unwrap()
}

fn playground(catalog: &Arc<Catalog>, rows: &[(&str, SeatId, Zone)]) -> Game {
    game(
        catalog,
        2,
        rows.iter()
            .map(|(name, seat, zone)| fixture_card(catalog, name, *seat, *seat, *zone))
            .collect(),
    )
}

pub(super) fn rejected(game: &mut Game, command: &Command) -> Error {
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let error = game.submit(command).unwrap_err();
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    error
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_four_activated_damage_sources_preserve_paid_or_departed_identity() {
    let catalog = pack();
    for (name, sacrificed) in [
        ("Prodigal Pyromancer", false),
        ("Vulshok Sorcerer", false),
        ("Mogg Fanatic", true),
        ("Fanatical Firebrand", true),
    ] {
        let mut game = playground(
            &catalog,
            &[
                (name, A, Zone::Battlefield),
                ("Island", B, Zone::Battlefield),
                ("Unsummon", B, Zone::Hand),
            ],
        );
        let source = object(&game, &catalog, A, Zone::Battlefield, name);
        let activate = |action: &Action| matches!(action, Action::Activate { source: live, .. } if *live == source);
        let wrong = command(
            &game,
            A,
            activate,
            target(Target::Stack {
                stack: crate::game::state::StackId(u64::MAX),
            }),
        );
        assert!(matches!(
            rejected(&mut game, &wrong).code,
            crate::game::wire::ErrorCode::InvalidSelection
        ));
        let ability = command(&game, A, activate, target(Target::Player { seat: B }));
        game.submit(&ability).unwrap();
        let receipt = scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.source_damage.unwrap().object, Some(source));
        assert_eq!(receipt.source_payment.is_some(), sacrificed);
        if !sacrificed {
            assert!(game.state.object(source).unwrap().tapped);
            pass(&mut game);
            let island = object(&game, &catalog, B, Zone::Battlefield, "Island");
            let bounce = object(&game, &catalog, B, Zone::Hand, "Unsummon");
            tap(&mut game, B, island);
            cast(
                &mut game,
                B,
                bounce,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game);
            assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Hand);
        } else {
            assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
        }
        assert!(game.state.object(source).is_err());
        let checkpoint: Snapshot =
            serde_json::from_slice(&serde_json::to_vec(&game.snapshot()).unwrap()).unwrap();
        let mut restored = Game::restore(catalog.clone(), checkpoint).unwrap();
        let transition = pass_round(&mut restored);
        assert_eq!(restored.state.player(B).unwrap().life, 39);
        assert_eq!(transition.events.iter().filter(|event| matches!(event.kind,
            EventKind::Damage { source: facts, target: DamageTarget::Player(B), dealt: 1, combat: false, .. }
            if facts.object == Some(source) && facts.controller == A && event.cause.is_some())).count(), 1);
        assert!(scheduler::stack(&restored.state).is_empty());
    }
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_fixed_batches_keep_full_recipient_predicate_and_controller_exclusion() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        4,
        vec![
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Guttersnipe", A, A, Zone::Battlefield),
            fixture_card(&catalog, "End the Festivities", A, A, Zone::Hand),
            fixture_card(&catalog, "Llanowar Elves", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Grizzly Bears", A, A, Zone::Battlefield),
        ],
    );
    let end = catalog
        .card(&definition(&catalog, "End the Festivities"))
        .unwrap();
    let [Operation::DamageBatch { batch }] = end.spell_ability().unwrap().instructions.as_slice()
    else {
        panic!("End the Festivities lacks its one fixed-set instruction");
    };
    let [
        RecipientRef::Opponents,
        RecipientRef::Battlefield { predicate },
    ] = batch.recipients.as_slice()
    else {
        panic!("missing full opponent player and permanent domain");
    };
    assert!(predicate.types_any.contains(&CardType::Creature));
    assert!(predicate.types_any.contains(&CardType::Planeswalker));
    let elf = object(&game, &catalog, B, Zone::Battlefield, "Llanowar Elves");
    let bears = object(&game, &catalog, A, Zone::Battlefield, "Grizzly Bears");
    let land = object(&game, &catalog, A, Zone::Battlefield, "Mountain");
    let end = object(&game, &catalog, A, Zone::Hand, "End the Festivities");
    tap(&mut game, A, land);
    cast(&mut game, A, end, None);
    let sniped = pass_round(&mut game);
    assert_eq!(
        sniped
            .events
            .iter()
            .filter(|row| matches!(row.kind, EventKind::Damage { dealt: 2, .. }))
            .count(),
        3
    );
    for seat in [B, C, D] {
        assert_eq!(game.state.player(seat).unwrap().life, 38);
    }
    let finished = pass_round(&mut game);
    assert_eq!(
        finished
            .events
            .iter()
            .filter(|row| matches!(row.kind, EventKind::Damage { dealt: 1, .. }))
            .count(),
        4
    );
    for seat in [B, C, D] {
        assert_eq!(game.state.player(seat).unwrap().life, 37);
    }
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert_eq!(game.state.object(bears).unwrap().marked_damage, 0);
    assert_eq!(game.state.card(elf.id).unwrap().zone, Zone::Graveyard);
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_wrath_commits_one_group_then_zulaport_gains_once_across_two_opponents() {
    let catalog = pack();
    let mut cards = vec![
        fixture_card(&catalog, "Wrath of God", A, A, Zone::Hand),
        fixture_card(&catalog, "Zulaport Cutthroat", A, A, Zone::Battlefield),
        fixture_card(&catalog, "Grizzly Bears", B, B, Zone::Battlefield),
        fixture_card(&catalog, "Grizzly Bears", C, C, Zone::Battlefield),
    ];
    cards.extend((0..4).map(|_| fixture_card(&catalog, "Plains", A, A, Zone::Battlefield)));
    let mut game = game(&catalog, 3, cards);
    let wrath = object(&game, &catalog, A, Zone::Hand, "Wrath of God");
    let dead = [
        object(&game, &catalog, A, Zone::Battlefield, "Zulaport Cutthroat"),
        object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears"),
        object(&game, &catalog, C, Zone::Battlefield, "Grizzly Bears"),
    ];
    let plains = definition(&catalog, "Plains");
    let mana: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|id| game.state.card(*id))
        .filter(|card| card.definition == plains)
        .map(|card| card.reference())
        .collect();
    for source in mana {
        tap(&mut game, A, source);
    }
    cast(&mut game, A, wrath, None);
    let departure = pass_round(&mut game);
    assert_eq!(departure.events.iter().filter(|event| matches!(event.kind,
        EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, destination: Zone::Graveyard, .. } if dead.contains(&from))).count(), 3);
    let life = pass_round(&mut game);
    assert_eq!(
        life.events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::LifeLost { amount: 1, .. }))
            .count(),
        2
    );
    assert_eq!(
        life.events
            .iter()
            .filter(|event| matches!(
                event.kind,
                EventKind::LifeGained {
                    seat: A,
                    amount: 1,
                    ..
                }
            ))
            .count(),
        1
    );
    assert_eq!(game.state.player(A).unwrap().life, 41);
    assert_eq!(game.state.player(B).unwrap().life, 39);
    assert_eq!(game.state.player(C).unwrap().life, 39);
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_pongify_gives_the_token_to_the_exact_target_controller() {
    let catalog = pack();
    for indestructible in [false, true] {
        let mut game = game(
            &catalog,
            3,
            vec![
                fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
                fixture_card(&catalog, "Pongify", A, A, Zone::Hand),
                fixture_card(&catalog, "Grizzly Bears", B, C, Zone::Battlefield),
            ],
        );
        let bears = object(&game, &catalog, C, Zone::Battlefield, "Grizzly Bears");
        if indestructible {
            // The exact native temporary layer supplies the neighbor case
            // without introducing an unrelated Hexproof or targeting rule.
            layers::add_until_end_of_turn(
                &mut game.state,
                &catalog,
                bears,
                crate::game::layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Indestructible],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )
            .unwrap();
        }
        let island = object(&game, &catalog, A, Zone::Battlefield, "Island");
        let pongify = object(&game, &catalog, A, Zone::Hand, "Pongify");
        tap(&mut game, A, island);
        cast(
            &mut game,
            A,
            pongify,
            Some(Target::Object { object: bears }),
        );
        pass_round(&mut game);
        let token = game
            .state
            .objects_in(C, Zone::Battlefield)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .find(|card| catalog.token(&card.definition).is_some())
            .expect("target-controller token");
        assert_eq!((token.owner, token.controller), (C, C));
        assert!(token.physical.is_none());
        assert_eq!(catalog.token(&token.definition).unwrap().subtypes, ["ape"]);
        assert_eq!(
            game.state.card(bears.id).unwrap().zone,
            if indestructible {
                Zone::Battlefield
            } else {
                Zone::Graveyard
            }
        );
        if !indestructible {
            assert!(
                game.state
                    .objects_in(B, Zone::Graveyard)
                    .contains(&bears.id)
            );
        }
    }
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_gladehart_optional_body_applies_or_declines_once_after_restore() {
    let catalog = pack();
    let mut game = playground(
        &catalog,
        &[
            ("Grazing Gladehart", A, Zone::Battlefield),
            ("Forest", A, Zone::Hand),
        ],
    );
    let forest = object(&game, &catalog, A, Zone::Hand, "Forest");
    let land = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { source } if *source == forest),
        Selection::default(),
    );
    game.submit(&land).unwrap();
    pass_round(&mut game);
    assert_eq!(game.decision_owner(), Some(A));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let bad = command(
        &game,
        A,
        |action| *action == Action::Choose,
        named_option("optional_effect", "hidden"),
    );
    assert_eq!(
        rejected(&mut game, &bad).code,
        crate::game::wire::ErrorCode::InvalidSelection
    );
    let saved = game.snapshot();
    for (answer, life) in [("apply", 42), ("decline", 40)] {
        let mut restored = Game::restore(catalog.clone(), saved.clone()).unwrap();
        let option = command(
            &restored,
            A,
            |action| *action == Action::Choose,
            named_option("optional_effect", answer),
        );
        restored.submit(&option).unwrap();
        assert_eq!(restored.state.player(A).unwrap().life, life);
        assert!(scheduler::stack(&restored.state).is_empty());
        assert_eq!(
            rejected(&mut restored, &option).code,
            crate::game::wire::ErrorCode::StaleRevision
        );
    }
}

#[test]
#[ignore = "requires the reviewed real M2.1 compiled pack"]
fn real_fixed_modifiers_bind_live_source_and_keep_stats_and_keyword_together() {
    let catalog = pack();
    for bounced in [false, true] {
        let mut game = playground(
            &catalog,
            &[
                ("Goblin Balloon Brigade", A, Zone::Battlefield),
                ("Mountain", A, Zone::Battlefield),
                ("Island", B, Zone::Battlefield),
                ("Unsummon", B, Zone::Hand),
            ],
        );
        let source = object(
            &game,
            &catalog,
            A,
            Zone::Battlefield,
            "Goblin Balloon Brigade",
        );
        let mountain = object(&game, &catalog, A, Zone::Battlefield, "Mountain");
        tap(&mut game, A, mountain);
        let ability = command(
            &game,
            A,
            |action| matches!(action, Action::Activate { source: live, .. } if *live == source),
            Selection::default(),
        );
        game.submit(&ability).unwrap();
        let recipient = if bounced {
            pass(&mut game);
            let island = object(&game, &catalog, B, Zone::Battlefield, "Island");
            let unsummon = object(&game, &catalog, B, Zone::Hand, "Unsummon");
            tap(&mut game, B, island);
            cast(
                &mut game,
                B,
                unsummon,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game);
            let returned = game.state.card(source.id).unwrap().reference();
            assert_ne!(source, returned);
            // This fixture reenters the same physical object through the
            // canonical event owner while the original ability remains held.
            let proposal =
                events::ZoneProposal::for_object(&game.state, returned, Zone::Battlefield, Some(A))
                    .unwrap();
            let _ = events::move_zone(&mut game.state, &catalog, proposal).unwrap();
            game.state.card(source.id).unwrap().reference()
        } else {
            source
        };
        pass_round(&mut game);
        let facts = layers::current_characteristics(&game.state, &catalog, recipient)
            .unwrap()
            .unwrap();
        assert_eq!(facts.has_keyword(Keyword::Flying), !bounced);
    }

    let mut game = playground(
        &catalog,
        &[
            ("Baloth Woodcrasher", A, Zone::Battlefield),
            ("Forest", A, Zone::Hand),
        ],
    );
    let baloth = object(&game, &catalog, A, Zone::Battlefield, "Baloth Woodcrasher");
    let before = layers::current_characteristics(&game.state, &catalog, baloth)
        .unwrap()
        .unwrap();
    let forest = object(&game, &catalog, A, Zone::Hand, "Forest");
    let land = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { source } if *source == forest),
        Selection::default(),
    );
    game.submit(&land).unwrap();
    pass_round(&mut game);
    let after = layers::current_characteristics(&game.state, &catalog, baloth)
        .unwrap()
        .unwrap();
    assert_eq!(after.power, before.power.map(|value| value + 4));
    assert_eq!(after.toughness, before.toughness.map(|value| value + 4));
    assert!(after.has_keyword(Keyword::Trample));
}
