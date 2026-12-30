use std::sync::Arc;

use super::*;
use crate::game::Game;
use crate::game::artifacts::{
    AbilityDefinition, ActivationCost, ActivationSpec, ActivationTiming, CardProvenance, CardType,
    CastCostModifier, ManaColor, ManaColorDomain, ManaCost, ManaOutput, ObjectPredicate, Operation,
    PowerBound, fixture_catalog,
};
use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
use crate::game::wire::{
    ChoiceInput, Command, Decision, ManaModeId, PaymentQuoteRequest, Transition, Viewer,
};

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
        snow: false,
        world: false,
        subtypes: land.then(|| vec![name.into()]).unwrap_or_default(),
        power: creature.then_some(2),
        toughness: creature.then_some(2),
        keywords: Vec::new(),
        colors: if land || color == ManaColor::Colorless {
            vec![]
        } else {
            vec![color]
        },
        color_identity: if color == ManaColor::Colorless {
            vec![]
        } else {
            vec![color]
        },
        mana_cost: (!land).then_some(ManaCost {
            generic: 0,
            colored,
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}:{}", if land { "mana" } else { "spell" }),
            kind: if land {
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(color),
                }
            } else {
                AbilityKind::Spell
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }],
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
    setup_with(seats, cards, Vec::new())
}

fn setup_with(seats: u16, cards: Vec<FixtureCard>, more: Vec<CardDefinition>) -> Game {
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
        kind: AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });
    let mut definitions = vec![
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        bolt,
        commander,
        elves,
    ];
    definitions.extend(more);
    let catalog = fixture_catalog(definitions).unwrap();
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
            EventKind::ManaProduced {
                seat: A,
                bundle: [0, 0, 0, 1, 0, 0],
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
            let ChoiceValue::ManaSourceMode { source, .. } = source else {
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
    let before_declared = serde_json::to_vec(&game.snapshot()).unwrap();
    let base_only = QuotedManaPrice {
        generic: 0,
        colored: [1, 0, 0, 0, 0, 0],
    };
    assert_eq!(
        game.submit_with_declared_price(&cast, Some(base_only))
            .unwrap_err()
            .code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        before_declared
    );
    let with_tax = QuotedManaPrice {
        generic: 2,
        ..base_only
    };
    let transition = game
        .submit_with_declared_price(&cast, Some(with_tax))
        .unwrap();
    let produced: Vec<_> = transition
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::ManaProduced { source, .. } => Some(source),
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

const TOWER: &str = "0895c9b7-ae7d-4bb3-af17-3b75deb50a25";
const SIGNET: &str = "0bc7f093-bef0-4f1a-852c-4b75ebf54838";
const STONE: &str = "c97361b5-af16-4a7b-af85-a429dbaf4ad2";
const ARCHIVE: &str = "32263baa-d3f0-463f-92b3-4e9938476add";
const COUNTERSPELL: &str = "cc187110-1148-4090-bbb8-e205694a39f5";
const COMMANDER: &str = "523cca7d-7d21-45de-b82d-58e777bf7f72";
const CLAW: &str = "befb211f-37ca-4083-98d4-9ff1f28be3f2";
const BIG: &str = "3191c6ca-4d25-4ba3-bfe1-4aeab1295573";
const SMALL: &str = "e876d1fc-3acd-41a3-a34b-2bfa83204393";

fn activated(
    source: &str,
    label: &str,
    cost: ActivationCost,
    result: ActivationResult,
    instructions: Vec<Operation>,
) -> AbilityDefinition {
    AbilityDefinition {
        id: format!("{source}:{label}"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                spend_restriction: None,
                requirements: Default::default(),
                timing: ActivationTiming::Priority,
                cost,
                result,
            },
        },
        targets: Vec::new(),
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    }
}

fn fixed_cost(generic: u16) -> ManaCost {
    ManaCost {
        generic,
        colored: [0; 6],
    }
}

fn mana_activation(source: &str, output: ManaOutput) -> AbilityDefinition {
    activated(
        source,
        "tap",
        ActivationCost {
            mana: fixed_cost(0),
            tap_source: true,
            sacrifice_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        ActivationResult::Mana(output),
        Vec::new(),
    )
}

fn action_cards() -> Vec<CardDefinition> {
    let identity = || ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity);
    let mut tower = card(TOWER, "Command Tower", CardType::Land, ManaColor::Colorless);
    tower.basic = false;
    tower.subtypes.clear();
    tower.abilities = vec![mana_activation(TOWER, identity())];
    let mut signet = card(
        SIGNET,
        "Arcane Signet",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    signet.mana_cost = Some(fixed_cost(2));
    signet.abilities.push(mana_activation(SIGNET, identity()));
    let mut stone = card(
        STONE,
        "Mind Stone",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    stone.mana_cost = Some(fixed_cost(2));
    stone.abilities.push(mana_activation(
        STONE,
        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
    ));
    stone.abilities.push(activated(
        STONE,
        "draw",
        ActivationCost {
            mana: fixed_cost(1),
            tap_source: true,
            sacrifice_source: true,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        ActivationResult::Stack,
        vec![Operation::Draw { amount: 1 }],
    ));
    let mut archive = card(
        ARCHIVE,
        "Hedron Archive",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    archive.mana_cost = Some(fixed_cost(4));
    archive.abilities.push(mana_activation(
        ARCHIVE,
        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
    ));
    archive.abilities.push(activated(
        ARCHIVE,
        "draw",
        ActivationCost {
            mana: fixed_cost(2),
            tap_source: true,
            sacrifice_source: true,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        ActivationResult::Stack,
        vec![Operation::Draw { amount: 2 }],
    ));
    let mut counterspell = card(
        COUNTERSPELL,
        "Counterspell",
        CardType::Instant,
        ManaColor::Blue,
    );
    counterspell.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0, 2, 0, 0, 0, 0],
    });
    counterspell.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    }];
    counterspell.abilities[0].instructions = vec![Operation::CounterStackTarget { target: 0 }];
    let mut commander = card(
        COMMANDER,
        "Jedit Ojanen",
        CardType::Creature,
        ManaColor::White,
    );
    commander.legendary = true;
    commander.colors = vec![ManaColor::White, ManaColor::Blue];
    commander.color_identity = commander.colors.clone();
    commander.power = Some(5);
    commander.toughness = Some(5);
    commander.mana_cost = Some(ManaCost {
        generic: 4,
        colored: [2, 1, 0, 0, 0, 0],
    });
    vec![tower, signet, stone, archive, counterspell, commander]
}

fn stable_object(game: &Game, definition: &str) -> ObjectRef {
    game.state
        .cards()
        .find(|card| card.definition == definition)
        .unwrap()
        .reference()
}

fn choice(slot: &str, values: Vec<ChoiceValue>) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values,
    }
}

fn manual() -> ChoiceInput {
    choice(
        payment::PAYMENT,
        vec![ChoiceValue::Option {
            id: "manual".into(),
        }],
    )
}

fn current_quote(
    game: &Game,
    seat: SeatId,
    offer: &Offer,
    choices: Vec<ChoiceInput>,
) -> Result<PaymentQuote, Error> {
    let state = decision(game, seat);
    game.quote_payment(
        Viewer::Seat(seat),
        &PaymentQuoteRequest {
            expected_revision: state.revision,
            decision_id: state.id,
            offer_id: offer.id,
            prefix: Selection { choices },
        },
    )
}

#[test]
fn chosen_identity_and_fixed_quantity_fund_stone_without_its_reserved_source() {
    let mut commander = fixture_card(COMMANDER, A, Zone::Command);
    commander.commander = true;
    let mut borrowed_tower = fixture_card(TOWER, B, Zone::Battlefield);
    borrowed_tower.controller = A;
    let mut game = setup_with(
        4,
        vec![
            commander,
            borrowed_tower,
            fixture_card(SIGNET, A, Zone::Battlefield),
            fixture_card(ARCHIVE, A, Zone::Battlefield),
            fixture_card(STONE, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
        ],
        action_cards(),
    );
    let tower = stable_object(&game, TOWER);
    let tower_action =
        |action: &Action| matches!(action, Action::Activate { source, .. } if *source == tower);
    let output = |color| {
        choice(
            activation::OUTPUT_SLOT,
            vec![ChoiceValue::ManaOutput {
                mode: ManaModeId::Color(color),
            }],
        )
    };
    let malformed = command(&game, A, tower_action, vec![output(ManaColor::Red)]);
    reject_unchanged(&mut game, &malformed, ErrorCode::InvalidSelection);
    let choose_blue = command(&game, A, tower_action, vec![output(ManaColor::Blue)]);
    game.submit(&choose_blue).unwrap();

    let stone = stable_object(&game, STONE);
    let archive = stable_object(&game, ARCHIVE);
    let draw = |action: &Action| matches!(action, Action::Activate { source, ability } if *source == stone && ability.ends_with(":draw"));
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| draw(&offer.action))
        .unwrap();
    let modes = &offer
        .choices
        .iter()
        .find(|slot| slot.id == payment::MANA_SOURCES)
        .unwrap()
        .options;
    assert!(
        !modes.iter().any(
            |mode| matches!(mode, ChoiceValue::ManaSourceMode { source,.. } if *source == stone)
        )
    );
    let archive_mode = modes
        .iter()
        .find(
            |mode| matches!(mode, ChoiceValue::ManaSourceMode { source,.. } if *source == archive),
        )
        .unwrap()
        .clone();
    let bad = command(
        &game,
        A,
        draw,
        vec![
            manual(),
            choice(
                payment::MANA_SOURCES,
                vec![ChoiceValue::ManaSourceMode {
                    source: stone,
                    ability: format!("{STONE}:tap"),
                    mode: ManaModeId::Fixed,
                }],
            ),
        ],
    );
    reject_unchanged(&mut game, &bad, ErrorCode::InvalidSelection);

    let reserve = choice("reserve_u", vec![ChoiceValue::Number { value: 1 }]);
    let pay = command(
        &game,
        A,
        draw,
        vec![
            manual(),
            choice(payment::MANA_SOURCES, vec![archive_mode]),
            reserve,
            choice("spend_c", vec![ChoiceValue::Number { value: 1 }]),
        ],
    );
    let transition = game.submit(&pay).unwrap();
    assert!(transition.events.iter().any(|event| matches!(event.kind,
        EventKind::ManaProduced { source, bundle: [0,0,0,0,0,2], .. } if source == archive)));
    assert!(transition.events.iter().any(|event| matches!(event.kind,
        EventKind::AbilityActivated { source, spent: [0,0,0,0,0,1], .. } if source == stone)));
    assert_eq!(game.state.player(A).unwrap().mana, [0, 1, 0, 0, 0, 1]);
    assert_eq!(game.state.card(stone.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 0);
    assert_eq!(
        crate::game::scheduler::stack(&game.state)[0].object.source,
        Some(stone)
    );
    for seat in 0..4 {
        pass(&mut game, SeatId(seat));
    }
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
}

#[test]
fn dependent_quote_uses_distinct_sources_and_counterspell_resolves_in_response() {
    let mut commander = fixture_card(COMMANDER, A, Zone::Command);
    commander.commander = true;
    let mut game = setup_with(
        2,
        vec![
            commander,
            fixture_card(TOWER, A, Zone::Battlefield),
            fixture_card(SIGNET, A, Zone::Battlefield),
            fixture_card(COUNTERSPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Hand),
        ],
        action_cards(),
    );
    pass(&mut game, A);
    let bolt = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: A })],
    );
    game.submit(&bolt).unwrap();
    pass(&mut game, B);
    let bolt = crate::game::scheduler::stack(&game.state)[0].id;
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let quote = current_quote(
        &game,
        A,
        &offer,
        vec![manual(), target(Target::Stack { stack: bolt })],
    )
    .unwrap();
    assert!(!quote.can_finish);
    let blue = &quote
        .next
        .iter()
        .find(|slot| slot.id == payment::MANA_SOURCES)
        .unwrap()
        .options;
    assert_eq!(blue.len(), 2);
    assert!(blue.iter().all(|value| matches!(
        value,
        ChoiceValue::ManaSourceMode {
            mode: ManaModeId::Color(ManaColor::Blue),
            ..
        }
    )));
    let red_or_white = offer
        .choices
        .iter()
        .find(|slot| slot.id == payment::MANA_SOURCES)
        .unwrap()
        .options
        .iter()
        .find(|value| {
            matches!(
                value,
                ChoiceValue::ManaSourceMode {
                    mode: ManaModeId::Color(ManaColor::White),
                    ..
                }
            )
        })
        .unwrap()
        .clone();
    let before = snapshot(&game);
    assert!(
        current_quote(
            &game,
            A,
            &offer,
            vec![manual(), choice(payment::MANA_SOURCES, vec![red_or_white])]
        )
        .is_err()
    );
    assert_eq!(snapshot(&game), before);

    let first = current_quote(
        &game,
        A,
        &offer,
        vec![
            manual(),
            target(Target::Stack { stack: bolt }),
            choice(payment::MANA_SOURCES, blue[..1].to_vec()),
        ],
    )
    .unwrap();
    assert_eq!(
        first
            .next
            .iter()
            .find(|slot| slot.id == payment::MANA_SOURCES)
            .unwrap()
            .options,
        blue[1..]
    );
    let full_choices = vec![
        manual(),
        target(Target::Stack { stack: bolt }),
        choice(payment::MANA_SOURCES, blue.clone()),
    ];
    assert!(
        current_quote(&game, A, &offer, full_choices.clone())
            .unwrap()
            .can_finish
    );
    let counter = command(&game, A, cast, full_choices);
    game.submit(&counter).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 1);
}

#[test]
fn qualifying_prospective_creature_gets_generic_reduction_and_keeps_colored_cost() {
    let mut claw = card(
        CLAW,
        "Goreclaw, Terror of Qal Sisma",
        CardType::Creature,
        ManaColor::Green,
    );
    claw.legendary = true;
    claw.power = Some(4);
    claw.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0, 0, 0, 0, 1, 0],
    });
    claw.abilities.push(AbilityDefinition {
        id: format!("{CLAW}:reduce"),
        kind: AbilityKind::CastCost {
            modifier: CastCostModifier {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
                generic_reduction: 2,
                quantity: None,
                applies_to_self: false,
            },
        },
        targets: vec![],
        instructions: vec![],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });
    let mut big = card(BIG, "Rumbling Baloth", CardType::Creature, ManaColor::Green);
    big.power = Some(4);
    big.toughness = Some(4);
    big.mana_cost = Some(ManaCost {
        generic: 2,
        colored: [0, 0, 0, 0, 2, 0],
    });
    let mut small = card(
        SMALL,
        "Nessian Courser",
        CardType::Creature,
        ManaColor::Green,
    );
    small.power = Some(3);
    small.toughness = Some(3);
    small.mana_cost = Some(ManaCost {
        generic: 2,
        colored: [0, 0, 0, 0, 1, 0],
    });
    let mut game = setup_with(
        2,
        vec![
            fixture_card(CLAW, A, Zone::Battlefield),
            fixture_card(BIG, A, Zone::Hand),
            fixture_card(SMALL, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
        ],
        vec![claw, big, small],
    );
    let big = stable_object(&game, BIG);
    let small = stable_object(&game, SMALL);
    let cast_big =
        |action: &Action| matches!(action, Action::Cast { source, .. } if *source == big);
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == small))
    );
    let cast = command(&game, A, cast_big, Vec::new());
    let applied = game.submit(&cast).unwrap();
    assert!(applied.events.iter().any(|event| matches!(
        event.kind,
        EventKind::SpellCast {
            spent: [0, 0, 0, 0, 2, 0],
            ..
        }
    )));
}

#[test]
fn colorless_commander_mode_taps_without_creating_payment() {
    const COLORLESS: &str = "48bf1e72-52d4-4816-a194-a6b9b5e4fa2e";
    let mut definition = card(
        COLORLESS,
        "Colorless commander fixture",
        CardType::Creature,
        ManaColor::Colorless,
    );
    definition.legendary = true;
    definition.mana_cost = Some(fixed_cost(4));
    let mut commander = fixture_card(COLORLESS, A, Zone::Command);
    commander.commander = true;
    let mut definitions = action_cards();
    definitions.push(definition);
    let mut game = setup_with(
        2,
        vec![
            commander,
            fixture_card(TOWER, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand),
        ],
        definitions,
    );
    let land = stable_object(&game, TOWER);
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { .. }))
    );
    let tap = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        Vec::new(),
    );
    let result = game.submit(&tap).unwrap();
    assert!(game.state.object(land).unwrap().tapped);
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    assert!(result.events.iter().any(|event| matches!(event.kind,
        EventKind::ManaProduced { source, bundle: [0, 0, 0, 0, 0, 0], .. } if source == land)));
}

#[test]
fn equip_uses_sorcery_timing_explicit_controlled_target_and_shared_attachment() {
    use crate::game::artifacts::continuous::RecipientBinding;
    use crate::game::artifacts::{ContinuousModifier, ControllerRelation};
    use crate::game::layers::{Modifier, effective_creature};

    const AXE: &str = "452e3f5f-ce17-4682-966b-5cc100210aee";
    let mut axe = card(
        AXE,
        "Bonesplitter",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    axe.mana_cost = Some(fixed_cost(1));
    axe.subtypes = vec!["equipment".into()];
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    axe.abilities.push(AbilityDefinition {
        id: format!("{AXE}:bonus"),
        kind: AbilityKind::Continuous {
            modifier: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: creature.clone(),
                },
                modifier: Modifier {
                    power: 2,
                    toughness: 0,
                    keywords: Vec::new(),
                },
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });
    axe.abilities.push(AbilityDefinition {
        id: format!("{AXE}:equip"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                spend_restriction: None,
                requirements: Default::default(),
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: fixed_cost(1),
                    tap_source: false,
                    sacrifice_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                },
                result: ActivationResult::Stack,
            },
        },
        targets: vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                controller: ControllerRelation::ContextController,
                ..creature
            },
        }],
        instructions: vec![Operation::AttachSource { target: 0 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });
    let mut game = setup_with(
        2,
        vec![
            fixture_card(AXE, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
        vec![axe],
    );
    let axe = stable_object(&game, AXE);
    let own = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let select =
        |action: &Action| matches!(action, Action::Activate { source, .. } if *source == axe);
    let invalid = command(
        &game,
        A,
        select,
        vec![target(Target::Object { object: foreign })],
    );
    reject_unchanged(&mut game, &invalid, ErrorCode::InvalidSelection);
    let equip = command(
        &game,
        A,
        select,
        vec![target(Target::Object { object: own })],
    );
    game.submit(&equip).unwrap();
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| select(&offer.action))
    );
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(
        effective_creature(&game.state, &game.catalog, own)
            .unwrap()
            .unwrap()
            .power,
        3
    );
    assert!(game.state.object(own).unwrap().attachments.contains(&axe));
}
