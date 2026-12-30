use std::sync::Arc;

use super::*;
use crate::game::Game;
use crate::game::artifacts::{CardProvenance, ManaColor, ManaCost, Operation, fixture_catalog};
use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
use crate::game::wire::{ChoiceInput, Command, Decision, Transition, Viewer};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";
const PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
const BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const ELVES: &str = "68954295-54e3-4303-a6bc-fc4547a4e3a3";

fn card(id: &str, name: &str, kind: CardType, color: ManaColor) -> CardDefinition {
    let pin = "1".repeat(64);
    let land = kind == CardType::Land;
    let creature = kind == CardType::Creature;
    let mut colored = [0; 6];
    colored[color.index()] = 1;
    CardDefinition {
        id: id.into(),
        name: name.into(),
        card_types: vec![kind],
        legendary: false,
        basic: land,
        token: false,
        subtypes: land.then(|| vec![name.into()]).unwrap_or_default(),
        power: creature.then_some(2),
        toughness: creature.then_some(2),
        keywords: Vec::new(),
        color_identity: vec![color],
        mana_cost: (!land).then_some(ManaCost {
            generic: 0,
            colored,
        }),
        abilities: vec![AbilityDefinition {
            id: format!("{id}:{}", if land { "mana" } else { "spell" }),
            kind: if land {
                AbilityKind::Mana { output: color }
            } else {
                AbilityKind::Spell
            },
            targets: Vec::new(),
            instructions: Vec::new(),
        }],
        static_modifiers: Vec::new(),
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
    }
}

fn fixture_card(definition: &str, seat: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    }
}

fn setup(seats: u16, cards: Vec<FixtureCard>) -> Game {
    // The independent expected costs and abilities come from the pinned Oracle
    // records. The certification suite also runs these through the real exporter.
    let mut bolt = card(BOLT, "Lightning Bolt", CardType::Instant, ManaColor::Red);
    bolt.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    bolt.abilities[0].instructions = vec![Operation::Damage {
        amount: 3,
        target: 0,
    }];
    let mut commander = card(
        ISAMARU,
        "Isamaru, Hound of Konda",
        CardType::Creature,
        ManaColor::White,
    );
    commander.legendary = true;
    commander.subtypes = vec!["Dog".into()];
    let mut elves = card(
        ELVES,
        "Llanowar Elves",
        CardType::Creature,
        ManaColor::Green,
    );
    elves.power = Some(1);
    elves.toughness = Some(1);
    elves.subtypes = vec!["Elf".into(), "Druid".into()];
    elves.abilities.push(AbilityDefinition {
        id: format!("{ELVES}:mana"),
        kind: AbilityKind::Mana {
            output: ManaColor::Green,
        },
        targets: Vec::new(),
        instructions: Vec::new(),
    });
    let catalog = fixture_catalog(vec![
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        bolt,
        commander,
        elves,
    ])
    .unwrap();
    Game::from_checked_fixture(
        Arc::new(catalog),
        Fixture {
            game_id: "native-actions".into(),
            seed: 556,
            first_player: A,
            config: GameConfig::default(),
            players: (0..seats)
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

fn decision(game: &Game, seat: SeatId) -> Decision {
    assert_eq!(game.decision_owner(), Some(seat));
    game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap()
}

fn command(
    game: &Game,
    seat: SeatId,
    pick: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let decision = decision(game, seat);
    let offer = decision
        .offers
        .iter()
        .find(|offer| pick(&offer.action))
        .unwrap();
    Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn pass(game: &mut Game, seat: SeatId) -> Transition {
    let command = command(game, seat, |action| *action == Action::Pass, Vec::new());
    game.submit(&command).unwrap()
}

fn target(target: Target) -> ChoiceInput {
    ChoiceInput {
        slot: "target_0".into(),
        values: vec![ChoiceValue::Target { target }],
    }
}

fn snapshot(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).unwrap()
}

fn reject_unchanged(game: &mut Game, command: &Command, expected: ErrorCode) {
    let before = snapshot(game);
    assert_eq!(game.submit(command).unwrap_err().code, expected);
    assert_eq!(snapshot(game), before);
}

#[test]
fn mountain_bolt_and_every_live_player_receives_priority() {
    for seats in [2, 4] {
        let mut game = setup(
            seats,
            vec![
                fixture_card(MOUNTAIN, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Hand),
                fixture_card(BOLT, A, Zone::Hand),
            ],
        );
        let play = command(
            &game,
            A,
            |action| matches!(action, Action::PlayLand { .. }),
            Vec::new(),
        );
        let before = snapshot(&game);
        game.submit(&play).unwrap();
        assert_ne!(snapshot(&game), before);
        let offers = decision(&game, A).offers;
        assert!(
            !offers
                .iter()
                .any(|row| matches!(row.action, Action::PlayLand { .. }))
        );
        let activate = command(
            &game,
            A,
            |action| matches!(action, Action::Activate { .. }),
            Vec::new(),
        );
        let transition = game.submit(&activate).unwrap();
        assert!(transition.events.iter().any(|event| matches!(
            event.kind,
            EventKind::ManaAdded {
                seat: A,
                color: ManaColor::Red,
                amount: 1,
                ..
            }
        )));
        assert_eq!(game.state.player(A).unwrap().mana, [0, 0, 0, 1, 0, 0]);

        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Player { seat: B })],
        );
        let transition = game.submit(&cast).unwrap();
        assert!(transition.events.iter().any(|event| matches!(
            event.kind,
            EventKind::SpellCast {
                seat: A,
                spent: [0, 0, 0, 1, 0, 0],
                ..
            }
        )));
        assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
        assert_eq!(game.state.player(B).unwrap().life, 40);
        assert_eq!(super::super::scheduler::stack(&game.state).len(), 1);

        for seat in 0..seats {
            pass(&mut game, SeatId(seat));
            if seat + 1 < seats {
                assert_eq!(game.state.player(B).unwrap().life, 40);
            }
        }
        assert_eq!(game.state.player(B).unwrap().life, 37);
        assert!(super::super::scheduler::stack(&game.state).is_empty());
        assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
    }
}

#[test]
fn response_rechecks_window_and_rejects_non_targets_and_underpayment_atomically() {
    let mut game = setup(
        2,
        vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Hand),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Hand),
            fixture_card(ISAMARU, B, Zone::Hand),
        ],
    );
    let mountain = game
        .state
        .card(game.state.objects_in(A, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let not_a_target = command(
        &game,
        A,
        cast,
        vec![target(Target::Object { object: mountain })],
    );
    reject_unchanged(&mut game, &not_a_target, ErrorCode::InvalidSelection);
    let missing = command(&game, A, cast, Vec::new());
    reject_unchanged(&mut game, &missing, ErrorCode::InvalidSelection);
    let mut manually_short = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    manually_short.selection.choices.push(ChoiceInput {
        slot: payment::PAYMENT.into(),
        values: vec![ChoiceValue::Option {
            id: "manual".into(),
        }],
    });
    reject_unchanged(&mut game, &manually_short, ErrorCode::InvalidSelection);
    let successful = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    game.submit(&successful).unwrap();
    assert!(game.state.object(mountain).unwrap().tapped);
    reject_unchanged(&mut game, &successful, ErrorCode::StaleRevision);

    pass(&mut game, A);
    let response = decision(&game, B);
    assert!(
        !response
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::PlayLand { .. }))
    );
    assert_eq!(
        response
            .offers
            .iter()
            .filter(|offer| cast(&offer.action))
            .count(),
        1
    );
    let answer = command(&game, B, cast, vec![target(Target::Player { seat: A })]);
    game.submit(&answer).unwrap();
    assert_eq!(super::super::scheduler::stack(&game.state).len(), 2);
}

#[test]
fn commander_tax_from_command_and_ordered_manual_funding() {
    let mut commander = fixture_card(ISAMARU, A, Zone::Command);
    commander.commander = true;
    let mut game = setup(
        2,
        vec![
            commander,
            fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Hand),
        ],
    );
    let commander_id = game.state.objects_in(A, Zone::Command)[0];
    let designation = game.state.card(commander_id).unwrap().commander.unwrap();
    game.state.record_commander_cast(A, designation).unwrap();
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| cast(&offer.action))
    );

    let play = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { .. }),
        Vec::new(),
    );
    game.submit(&play).unwrap();
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let mut sources = offer
        .choices
        .iter()
        .find(|slot| slot.id == payment::MANA_SOURCES)
        .unwrap()
        .options
        .clone();
    sources.reverse();
    let submitted_order: Vec<_> = sources
        .iter()
        .map(|source| {
            let ChoiceValue::ManaSource { source, .. } = source else {
                panic!("expected funding source");
            };
            *source
        })
        .collect();

    let manual = |sources| {
        vec![
            ChoiceInput {
                slot: payment::PAYMENT.into(),
                values: vec![ChoiceValue::Option {
                    id: "manual".into(),
                }],
            },
            ChoiceInput {
                slot: payment::MANA_SOURCES.into(),
                values: sources,
            },
            ChoiceInput {
                slot: "spend_r".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            },
            ChoiceInput {
                slot: "spend_g".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            },
        ]
    };
    let fraudulent = command(
        &game,
        A,
        cast,
        manual(vec![
            sources[0].clone(),
            sources[0].clone(),
            sources[2].clone(),
        ]),
    );
    reject_unchanged(&mut game, &fraudulent, ErrorCode::InvalidSelection);
    let cast = command(&game, A, cast, manual(sources));
    let transition = game.submit(&cast).unwrap();
    let produced: Vec<_> = transition
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::ManaAdded { source, .. } => Some(source),
            _ => None,
        })
        .collect();
    assert_eq!(produced, submitted_order);
    assert!(transition.events.iter().any(|event| matches!(
        event.kind,
        EventKind::SpellCast {
            origin: Zone::Command,
            spent: [1, 0, 0, 1, 1, 0],
            ..
        }
    )));
    assert_eq!(
        game.state.player(A).unwrap().commander_casts[&designation],
        2
    );
}

#[test]
fn tap_mana_uses_continuous_control_at_the_controllers_turn_start() {
    let mut game = setup(
        2,
        vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
        ],
    );
    assert!(
        decision(&game, A)
            .offers
            .iter()
            .any(|row| matches!(row.action, Action::Activate { .. }))
    );
    pass(&mut game, A);
    // B is in the game and has priority, but B has never begun a turn.
    assert!(
        !decision(&game, B)
            .offers
            .iter()
            .any(|row| matches!(row.action, Action::Activate { .. }))
    );
}

#[test]
fn artifact_rejects_a_source_with_distinct_mana_abilities_until_grouped_funding() {
    let id = "10000000-0000-0000-0000-000000000010";
    let mut source = card(
        id,
        "Multi-mode mana witness",
        CardType::Artifact,
        ManaColor::Red,
    );
    source.color_identity.push(ManaColor::Green);
    for color in [ManaColor::Red, ManaColor::Green] {
        source.abilities.push(AbilityDefinition {
            id: format!("{id}:mana-{}", color.index()),
            kind: AbilityKind::Mana { output: color },
            targets: Vec::new(),
            instructions: Vec::new(),
        });
    }
    let error = fixture_catalog(vec![source]).unwrap_err().to_string();
    assert!(
        error.contains("card-form semantics") || error.contains("mana ability"),
        "{error}"
    );
}
