use std::sync::Arc;

use super::*;
use crate::game::Game;
use crate::game::artifacts::action_targets::AffectedSpellController;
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
        layout: Default::default(),
        secondary_face: None,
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
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
            saga_final_chapter: None,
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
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
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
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
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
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
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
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
    counterspell.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target: 0,
        destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
    }];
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
fn cleave_offer_quote_and_spell_cast_agree_with_an_ambient_increase() {
    use crate::game::artifacts::fixture_ability;
    let mut tax = card(CLAW, "Tax source", CardType::Creature, ManaColor::Green);
    tax.abilities.push(fixture_ability(
        format!("{CLAW}:increase"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack], types_all: vec![CardType::Instant],
                    ..Default::default()
                },
                generic_reduction: 0, generic_increase: 2,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, applies_to_self: false,
                condition: None, target_condition: None,
            },
        }, vec![], vec![],
    ));
    let mut spell = card(BOLT, "Alternate spell", CardType::Instant, ManaColor::Green);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let alternate = format!("{BOLT}:spell:cleave");
    spell.abilities.push(fixture_ability(
        alternate.clone(),
        AbilityKind::CleavedSpell { mana: ManaCost { generic: 1, colored: [0, 0, 0, 0, 1, 0] } },
        vec![], vec![Operation::GainLife { amount: 3 }],
    ));
    let forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
    let game_with = |count: usize| {
        let mut cards = vec![fixture_card(CLAW, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..count).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        v6_game(vec![tax.clone(), spell.clone(), forest.clone()], cards)
    };
    let cast = |action: &Action| matches!(action, Action::Cast { ability, .. } if *ability == alternate);
    let short = game_with(3);
    assert!(!decision(&short, A).offers.iter().any(|offer| cast(&offer.action)));
    let mut funded = game_with(4);
    let offers = decision(&funded, A);
    let offer = offers.offers.iter().find(|offer| cast(&offer.action)).unwrap();
    assert_eq!(offered_cast_route(offer), Some(OfferedCastRoute::Cleave));
    let quote = current_quote(&funded, A, offer, vec![]).unwrap();
    assert_eq!(quote.price.unwrap().generic, 3);
    let action = command(&funded, A, cast, vec![]);
    let transition = funded.submit(&action).unwrap();
    assert!(transition.events.iter().any(|event| matches!(event.kind,
        EventKind::SpellCast { spent: [0, 0, 0, 0, 4, 0], .. })));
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
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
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
                generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: None,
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
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    axe.abilities.push(AbilityDefinition {
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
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
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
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

fn v6_card(
    id: &str,
    name: &str,
    kind: CardType,
    color: ManaColor,
    mana_cost: Option<ManaCost>,
) -> CardDefinition {
    let mut def = card(id, name, kind, color);
    def.mana_cost = mana_cost;
    def
}

fn v6_game(definitions: Vec<CardDefinition>, cards: Vec<FixtureCard>) -> Game {
    use crate::game::artifacts::fixture_catalog_v6;

    let catalog = fixture_catalog_v6(definitions).unwrap();
    Game::from_checked_fixture(
        Arc::new(catalog),
        Fixture {
            game_id: "native-actions-v6".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards,
        },
    )
    .unwrap()
}

// Synthetic mechanism witness. The full card suite must use real projected definitions.
// The proposed wire tags are checked through serde so this patch can precede the new enums.
const TURN_TEST_CARD: &str = "46000000-0000-0000-0000-000000000063";

fn face_up_game(mountains: usize) -> Game {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

    let mut source = v6_card(
        TURN_TEST_CARD,
        "Turn witness",
        CardType::Creature,
        ManaColor::Red,
        Some(ManaCost {
            generic: 3,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    let mut morph = source.abilities[0].clone();
    morph.id = format!("{TURN_TEST_CARD}:morph");
    morph.kind = AbilityKind::CastPermission {
        permission: CastPermission::Morph {
            mana: ManaCost {
                generic: 4,
                colored: [0, 0, 0, 1, 0, 0],
            },
            additional_costs: Vec::new(),
        },
    };
    source.abilities.push(morph);
    let mut on_turn = source.abilities[0].clone();
    on_turn.id = format!("{TURN_TEST_CARD}:on_turn");
    on_turn.kind = AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                actor: PlayerRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    };
    on_turn.instructions = vec![Operation::GainLife { amount: 2 }];
    source.abilities.push(on_turn);

    let mut cards = vec![fixture_card(TURN_TEST_CARD, A, Zone::Hand)];
    cards.extend((0..mountains).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    v6_game(
        vec![source, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        cards,
    )
}

#[test]
fn terminal_library_spell_moves_once_and_replays_the_same_shuffle() {
    use crate::game::state::LibraryPosition;
    for position in [LibraryPosition::Bottom, LibraryPosition::Shuffle] {
        let run = || {
            let mut spell = v6_card(BOLT, "Return", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
            spell.abilities[0].instructions = vec![
                Operation::GainLife { amount: 1 },
                Operation::MoveSourceToOwnerZone {
                    destination: Zone::Library, position: Some(position),
                },
            ];
            let mut game = v6_game(
                vec![spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
                vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(FOREST, A, Zone::Library)],
            );
            let source = stable_object(&game, BOLT);
            let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            let result = pass(&mut game, B);
            assert!(crate::game::scheduler::stack(&game.state).is_empty());
            assert_eq!(game.state.player(A).unwrap().life, 41);
            assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Library);
            assert_eq!(result.events.iter().filter(|e| matches!(e.kind, EventKind::ZoneChanged {
                origin: Zone::Stack, destination: Zone::Library, ..
            })).count(), 1);
            assert_eq!(result.events.iter().filter(|e| matches!(e.kind,
                EventKind::LibraryShuffled { owner: A }
            )).count(), usize::from(position == LibraryPosition::Shuffle));
            if position == LibraryPosition::Bottom {
                assert_eq!(game.state.objects_in(A, Zone::Library)[0], source.id);
            }
            snapshot(&game)
        };
        assert_eq!(run(), run());
    }
}

fn turn_witness_cast(game: &Game, printed: bool) -> Command {
    let pending = decision(game, A);
    let source = stable_object(game, TURN_TEST_CARD);
    let mut candidates = pending.offers.iter().filter(|offer| {
        matches!(offer.action, Action::Cast { source: actual, .. } if actual == source)
            && offered_cast_route(offer)
                .is_some_and(|route| (route == OfferedCastRoute::Printed) == printed)
    });
    let issued = candidates.next().expect("expected an authorized cast route");
    assert!(candidates.next().is_none());
    Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: issued.id,
        selection: Selection { choices: vec![] },
    }
}

fn turn_witness_action(action: &Action) -> bool {
    serde_json::to_value(action).unwrap()["kind"] == "turn_face_up"
}

#[test]
fn face_up_printed_cast_and_entry_do_not_trigger_or_offer_a_turn() {
    let mut game = face_up_game(9);
    let cast = turn_witness_cast(&game, true);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let reference = stable_object(&game, TURN_TEST_CARD);
    assert!(game.state.object(reference).is_ok_and(|card| {
        card.zone == Zone::Battlefield && !card.face_down
    }));
    assert!(super::super::scheduler::stack(&game.state).is_empty());
    assert!(!decision(&game, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
    assert!(!crate::game::events::journal(&game.state).iter().any(|row|
        matches!(&row.kind, EventKind::TriggerDiscovered { .. })
    ));
    assert_eq!(game.state.player(A).unwrap().life, 40);
}

#[test]
#[ignore = "requires Action::TurnFaceUp runtime producer (gate3-repairs faceup lane)"]
fn face_up_cast_threshold_does_not_prepay_the_special_action() {
    let short = face_up_game(2);
    assert!(!decision(&short, A).offers.iter().any(|offer|
        matches!(offer.action, Action::Cast { .. })
    ));
    let mut exact = face_up_game(3);
    assert!(!decision(&exact, A).offers.iter().any(|offer|
        offered_cast_route(offer) == Some(OfferedCastRoute::Printed)
    ));
    let cast = turn_witness_cast(&exact, false);
    exact.submit(&cast).unwrap();
    pass(&mut exact, A);
    pass(&mut exact, B);
    assert_eq!(
        exact.state.face_down_form(stable_object(&exact, TURN_TEST_CARD)),
        Some(crate::game::state::FaceDownForm::Morph),
    );
    assert!(!decision(&exact, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
}

#[test]
#[ignore = "requires Action::TurnFaceUp runtime producer (gate3-repairs faceup lane)"]
fn face_up_real_priority_command_publishes_exactly_one_replayable_trigger() {
    use crate::game::events::journal;
    use crate::game::state::FaceDownForm;

    let mut game = face_up_game(8);
    let cast = turn_witness_cast(&game, false);
    let cast_result = game.submit(&cast).unwrap();
    assert!(cast_result.events.iter().any(|event| matches!(
        event.kind, EventKind::SpellCast { seat: A, spent: [0, 0, 0, 3, 0, 0], .. }
    )));
    let hidden = game.observe(Viewer::Seat(B)).unwrap();
    assert_eq!(hidden.stack.len(), 1);
    assert!(hidden.stack[0].definition.is_none() && hidden.stack[0].name.is_none());
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();

    pass(&mut game, A);
    pass(&mut game, B);
    let reference = stable_object(&game, TURN_TEST_CARD);
    assert_eq!(game.state.face_down_form(reference), Some(FaceDownForm::Morph));
    assert_eq!(
        game.state.turn_face_up_cost(reference),
        Some(ManaCost { generic: 4, colored: [0, 0, 0, 1, 0, 0] }),
    );
    assert!(!journal(&game.state).iter().any(|row|
        matches!(&row.kind, EventKind::TriggerDiscovered { .. })
    ));
    let hidden = game.observe(Viewer::Seat(B)).unwrap();
    let face = hidden.players.iter().flat_map(|p| p.battlefield.iter())
        .find(|c| c.reference == reference).unwrap();
    assert!(face.face_down && face.definition.is_none() && face.name.is_none());
    assert_eq!((face.power, face.toughness), (Some(2), Some(2)));

    let turn = command(&game, A, turn_witness_action, vec![]);
    let foreign = Command { pilot: B, ..turn.clone() };
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let result = game.submit(&turn).unwrap();
    let replayed = replay.submit(&turn).unwrap();
    assert_eq!(result.events, replayed.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    reject_unchanged(&mut game, &turn, ErrorCode::StaleRevision);
    assert_eq!(stable_object(&game, TURN_TEST_CARD), reference);
    assert_eq!(game.state.face_down_form(reference), None);
    assert_eq!(game.state.turn_face_up_cost(reference), None);
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    assert_eq!(game.state.cards().filter(|c| c.definition == MOUNTAIN && c.tapped).count(), 8);
    let shown = game.observe(Viewer::Seat(B)).unwrap();
    assert!(shown.players.iter().flat_map(|p| p.battlefield.iter()).any(|c|
        c.reference == reference && !c.face_down && c.definition.as_deref() == Some(TURN_TEST_CARD)
    ));
    assert_eq!(shown.stack.len(), 1);
    assert_eq!(shown.stack[0].kind, StackKind::TriggeredAbility);
    assert_eq!(shown.stack[0].controller, A);
    assert_eq!(game.state.player(A).unwrap().life, 40);

    let turns: Vec<_> = result.events.iter().filter(|event|
        serde_json::to_value(&event.kind).unwrap()["kind"] == "turned_face_up"
    ).collect();
    assert_eq!(turns.len(), 1);
    let discoveries: Vec<_> = result.events.iter().filter_map(|row| match &row.kind {
        EventKind::TriggerDiscovered { occurrence } => Some((row, occurrence)),
        _ => None,
    }).collect();
    assert_eq!(discoveries.len(), 1);
    let (discovery, occurrence) = discoveries[0];
    assert_eq!(discovery.cause, Some(turns[0].id));
    assert_eq!(occurrence.cause, turns[0].id);
    assert_eq!(occurrence.discovery, Some(discovery.id));
    assert_eq!(occurrence.source, Some(reference));
    assert_eq!(occurrence.controller, A);
    assert_eq!(occurrence.ability, format!("{TURN_TEST_CARD}:on_turn"));
    assert!(!occurrence.context.is_none());
    assert!(!result.events.iter().any(|row| matches!(
        row.kind, EventKind::ZoneChanged { .. } | EventKind::SpellCast { .. }
    )));
    crate::game::events::validate_trigger_receipt(&game.state, &game.catalog, occurrence).unwrap();
    let mut forged = (*occurrence).clone();
    forged.context = crate::game::events::TriggerContext::Entry { permanent: reference };
    assert!(crate::game::events::validate_trigger_receipt(
        &game.state, &game.catalog, &forged
    ).is_err());
    let mut wrong_cause = (*occurrence).clone();
    wrong_cause.cause = cast_result.events.iter().find(|row|
        matches!(row.kind, EventKind::SpellCast { .. })
    ).unwrap().id;
    assert!(crate::game::events::validate_trigger_receipt(
        &game.state, &game.catalog, &wrong_cause
    ).is_err());

    let mut pending = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        let advance = command(&game, actor, |action| *action == Action::Pass, vec![]);
        let played = game.submit(&advance).unwrap();
        assert_eq!(pending.submit(&advance).unwrap().events, played.events);
        assert_eq!(snapshot(&pending), snapshot(&game));
    }
    assert_eq!(game.state.player(A).unwrap().life, 42);
    assert!(super::super::scheduler::stack(&game.state).is_empty());
    assert!(!decision(&game, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
}

#[test]
fn escape_slot_emits_only_with_enough_other_graveyard_cards() {
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};

    const ESCAPE_CARD: &str = "40000000-0000-0000-0000-000000000001";
    const FODDER: &str = "40000000-0000-0000-0000-000000000002";

    let escape_mana = ManaCost {
        generic: 1,
        colored: [0, 0, 0, 1, 0, 0],
    };
    let mut escaper = v6_card(
        ESCAPE_CARD,
        "Escape Test Sorcery",
        CardType::Sorcery,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    escaper.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    escaper.abilities.push(AbilityDefinition {
        id: format!("{ESCAPE_CARD}:escape"),
        kind: AbilityKind::CastPermission {
            permission: CastPermission::Escape {
                mana: escape_mana,
                exile_other_count: 2,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    let fodder = v6_card(
        FODDER,
        "Graveyard Fodder",
        CardType::Creature,
        ManaColor::Red,
        Some(ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    let mountain = card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red);

    // Check SelectedCost helper directly matches Escape semantics.
    let term = SelectedCost {
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        source_relation: SourceRelation::Another,
        count: 2,
        predicate: None,
    };
    assert!(term.is_escape_graveyard_exile());

    // Only 1 other card in graveyard: Escape offer must NOT be emitted.
    let short_game = v6_game(
        vec![escaper.clone(), fodder.clone(), mountain.clone()],
        vec![
            fixture_card(ESCAPE_CARD, A, Zone::Graveyard),
            fixture_card(FODDER, A, Zone::Graveyard),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    assert!(
        !decision(&short_game, A)
            .offers
            .iter()
            .any(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Escape))
    );

    // 2 other physical cards in graveyard: Escape offer IS emitted.
    let full_game = v6_game(
        vec![escaper, fodder, mountain],
        vec![
            fixture_card(ESCAPE_CARD, A, Zone::Graveyard),
            fixture_card(FODDER, A, Zone::Graveyard),
            fixture_card(FODDER, A, Zone::Graveyard),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    assert!(
        decision(&full_game, A)
            .offers
            .iter()
            .any(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Escape))
    );
}

#[test]
fn mana_spend_rule_and_snow_tiers_enforce_exact_intersections() {
    use super::resources::{
        Funds, ManaSpendRule, SpendContext, card_type_bit, mana_color_bit, zone_bit,
    };
    use crate::game::artifacts::ManaSpendRestriction;

    // Total pool: 2G unrestricted (1 snow, 1 non-snow), 1G creature-only snow.
    let total = [0, 0, 0, 0, 3, 0];
    let restricted = [0, 0, 0, 0, 1, 0];
    let snow_unrestricted = [0, 0, 0, 0, 1, 0];
    let snow_restricted = [0, 0, 0, 0, 1, 0];
    let funds =
        Funds::from_pool_with_snow(total, restricted, snow_unrestricted, snow_restricted).unwrap();
    assert_eq!(funds.snow_total(), [0, 0, 0, 0, 2, 0]);

    // Over-attribution must fail closed.
    assert!(Funds::from_pool_with_snow([0, 0, 0, 0, 1, 0], [0; 6], [0, 0, 0, 0, 2, 0], [0; 6]).is_err());

    let green_creature_from_hand = SpendScope::Context(SpendContext::spell(
        [CardType::Creature],
        [ManaColor::Green],
        Zone::Hand,
        true,
    ));
    let blue_instant_from_graveyard = SpendScope::Context(SpendContext::spell(
        [CardType::Instant],
        [ManaColor::Blue],
        Zone::Graveyard,
        false,
    ));

    assert!(green_creature_from_hand.permits_rule(ManaSpendRule::CreatureSpellOnly));
    assert!(
        green_creature_from_hand.permits_rule(ManaSpendRule::SpellTypesAny(card_type_bit(
            CardType::Creature
        )))
    );
    assert!(
        green_creature_from_hand.permits_rule(ManaSpendRule::SpellColorsAny(mana_color_bit(
            ManaColor::Green
        )))
    );
    assert!(
        green_creature_from_hand.permits_rule(ManaSpendRule::CastFromZonesAny(zone_bit(Zone::Hand)))
    );
    assert!(green_creature_from_hand.permits_rule(ManaSpendRule::SnowOnly));
    assert!(!green_creature_from_hand.permits_rule(ManaSpendRule::ActivatedAbilityOnly));

    assert!(!blue_instant_from_graveyard.permits_rule(ManaSpendRule::CreatureSpellOnly));
    assert!(!blue_instant_from_graveyard.permits_rule(ManaSpendRule::SnowOnly));
    assert_eq!(
        funds.spendable_for_rule(
            blue_instant_from_graveyard,
            ManaSpendRule::CreatureSpellOnly,
            [0; 6],
        ),
        Some([0; 6])
    );
    assert_eq!(
        funds.spendable(green_creature_from_hand, [0; 6]),
        Some([0, 0, 0, 0, 2, 0])
    );
    assert_eq!(
        funds.restricted_range(green_creature_from_hand, ManaColor::Green.index(), 2),
        Some((1, 1))
    );
    let spent = funds
        .allocate(
            green_creature_from_hand,
            [0, 0, 0, 0, 2, 0],
            [0; 6],
            [None; 6],
        )
        .unwrap();
    assert_eq!(spent.total, [0, 0, 0, 0, 2, 0]);
    assert_eq!(spent.creature_only, [0, 0, 0, 0, 1, 0]);

    // Paying 1G unrestricted consumes non-snow before snow so snow stays preserved.
    let after = funds
        .after_lots(Some(ManaColor::Green), [( [0; 6], Option::<ManaSpendRestriction>::None, false )])
        .unwrap();
    assert_eq!(after.snow_total(), [0, 0, 0, 0, 2, 0]);
}

#[test]
fn payment_window_for_player_respects_schema_version_for_restricted_mana() {
    use crate::game::artifacts::{ManaSpendRestriction, fixture_catalog_v6};

    let mut green_spell = v6_card(
        "40000000-0000-0000-0000-000000000003",
        "Green Spell",
        CardType::Instant,
        ManaColor::Green,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        }),
    );
    green_spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let green_forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
    let v3_catalog = fixture_catalog(vec![green_spell.clone(), green_forest.clone()]).unwrap();
    let v6_catalog = fixture_catalog_v6(vec![green_spell, green_forest]).unwrap();
    let mut state = State::from_fixture(
        &v6_catalog,
        Fixture {
            game_id: "payment-window-for-player".into(),
            seed: 951,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("P{}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards: vec![fixture_card(FOREST, A, Zone::Battlefield)],
        },
    )
    .unwrap();
    let source = state.card(state.objects_in(A, Zone::Battlefield)[0]).unwrap().reference();
    let green = [0, 0, 0, 0, 1, 0];
    state
        .commit_mana_production(
            A,
            Some(source),
            &[crate::game::state::ManaSourceLot {
                source,
                bundle: green,
                snow: false,
                production_event: None,
                restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
                retain_until: None,
                reversible: None,
            }],
        )
        .unwrap();
    let price = Price::new(
        &ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        },
        0,
    );
    let player = state.player(A).unwrap();
    let v3_window =
        PaymentWindow::for_player(&state, player, &v3_catalog, SpendScope::Other, price, &[], None, false)
            .unwrap();
    let v6_other =
        PaymentWindow::for_player(&state, player, &v6_catalog, SpendScope::Other, price, &[], None, false)
            .unwrap();
    let v6_creature = PaymentWindow::for_player(
        &state,
        player,
        &v6_catalog,
        SpendScope::CreatureSpell,
        price,
        &[],
        None,
        false,
    )
    .unwrap();
    assert!(v3_window.payable());
    assert!(!v6_other.payable());
    assert!(v6_creature.payable());
}

#[test]
fn mixed_restricted_pool_quotes_and_debits_only_eligible_same_color_lots() {
    use super::resources::SpendContext;
    use crate::game::artifacts::{ManaSpendRestriction, fixture_catalog_v6};
    use crate::game::state::ManaSourceLot;
    let catalog = fixture_catalog_v6(vec![
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ]).unwrap();
    let mut state = State::from_fixture(&catalog, Fixture {
        game_id: "restricted-pool".into(), seed: 62, first_player: A,
        config: GameConfig::default(),
        players: [A, B].map(|seat| FixturePlayer {
            label: format!("P{}", seat.0), life: 40,
        }).to_vec(),
        cards: vec![fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield)],
    }).unwrap();
    let green = [0, 0, 0, 0, 1, 0];
    let make_lot = |index: usize, restriction| ManaSourceLot {
        source: state.card(state.objects_in(A, Zone::Battlefield)[index]).unwrap().reference(),
        bundle: green, snow: false, production_event: None,
        restriction: Some(restriction), retain_until: None, reversible: None,
    };
    let dragon = make_lot(0, ManaSpendRestriction::AnyOf(vec![
        ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]),
        ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".into()]),
    ]));
    let ability = make_lot(1, ManaSpendRestriction::AbilityAny);
    let eligible_source = ability.source;
    state.commit_mana_production(A, None, &[dragon.clone(), ability]).unwrap();
    let price = Price::new(&ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] }, 0);
    let scope = SpendScope::Context(SpendContext::activated_ability([CardType::Artifact]));
    let plan = {
        let window = |scope| PaymentWindow::for_player(
            &state, state.player(A).unwrap(), &catalog, scope, price, &[], None, false,
        ).unwrap();
        assert!(!window(SpendScope::CreatureSpell).payable());
        assert!(!window(SpendScope::Context(SpendContext::RESOLUTION)).payable());
        assert!(window(SpendScope::Context(SpendContext::spell(
            [CardType::Creature], [ManaColor::Green], Zone::Hand, false,
        ).with_subtypes(["dragon"]))).payable());
        window(scope).plan(&Selection { choices: vec![] }).unwrap()
    };
    assert_eq!(plan.restricted_spent, green);
    let reject = SpendScope::CreatureSpell;
    assert!(state.debit_mana(A, green, green, [0; 6], [0; 6], true,
        &|rule| reject.permits_restriction(rule)).is_err());
    assert_eq!(state.mana_source_lots(A).unwrap().len(), 2);
    let portions = state.debit_mana(A, plan.spent, plan.restricted_spent,
        plan.snow_unrestricted, plan.snow_creature_only, true,
        &|rule| plan.scope.permits_restriction(rule)).unwrap();
    assert_eq!(portions.len(), 1);
    assert_eq!(portions[0].source, eligible_source);
    assert_eq!(portions[0].amounts, green);
    assert_eq!(state.mana_source_lots(A).unwrap(), &[dragon]);
    assert_eq!(state.player(A).unwrap().mana, green);
}

#[test]
fn loyalty_abilities_enforce_cr_606_3_once_per_turn_and_sorcery_timing() {
    use crate::game::artifacts::activation_requirements::SourceCounterCost;
    use crate::game::artifacts::CounterKind;

    const WALKER: &str = "40000000-0000-0000-0000-000000000004";
    let mut walker = v6_card(
        WALKER,
        "Test Planeswalker",
        CardType::Planeswalker,
        ManaColor::Blue,
        Some(ManaCost {
            generic: 2,
            colored: [0, 1, 0, 0, 0, 0],
        }),
    );
    walker.abilities.push(AbilityDefinition {
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        id: format!("{WALKER}:plus_one"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: fixed_cost(0),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: Some(1),
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: crate::game::artifacts::ActivationRequirements {
                    source_counter: Some(SourceCounterCost {
                        counter: CounterKind::Loyalty,
                        amount: 1,
                        any_kind: false,
                    }),
                    ..Default::default()
                },
            },
        },
        targets: Vec::new(),
        instructions: vec![Operation::GainLife { amount: 1 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });
    walker.abilities.push(AbilityDefinition {
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        id: format!("{WALKER}:minus_two"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: fixed_cost(0),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: Some(-2),
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: crate::game::artifacts::ActivationRequirements {
                    source_counter: Some(SourceCounterCost {
                        counter: CounterKind::Loyalty,
                        amount: 2,
                        any_kind: false,
                    }),
                    ..Default::default()
                },
            },
        },
        targets: Vec::new(),
        instructions: vec![Operation::Draw { amount: 1 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    });

    let catalog = Arc::new(
        crate::game::artifacts::fixture_catalog_v6(vec![
            walker,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ])
        .unwrap(),
    );
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "native-actions-v6".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards: vec![
                fixture_card(WALKER, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Library),
            ],
        },
    )
    .unwrap();
    let walker_ref = state
        .cards()
        .find(|card| card.definition == WALKER)
        .unwrap()
        .reference();
    state.add_counters(walker_ref, "loyalty", 3).unwrap();
    let mut game =
        Game::initialize(catalog, state, crate::game::scheduler::initialize_fixture).unwrap();

    // Both loyalty abilities offered during A's empty main phase.
    let offers_before: Vec<_> = decision(&game, A)
        .offers
        .into_iter()
        .filter(|offer| matches!(offer.action, Action::Activate { source, .. } if source == walker_ref))
        .collect();
    assert_eq!(offers_before.len(), 2);

    // Activate one loyalty ability; both are suppressed for the rest of the turn (CR 606.3).
    let plus_one = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, ability } if *source == walker_ref && ability.ends_with(":plus_one")),
        Vec::new(),
    );
    game.submit(&plus_one).unwrap();
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Activate { source, .. } if source == walker_ref))
    );
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Activate { source, .. } if source == walker_ref))
    );
}

#[test]
fn crew_validator_enforces_cr_702_122_power_distinctness_control_and_summoning_sickness() {
    use super::object_payment::validate_crew_tap;

    const VEHICLE: &str = "40000000-0000-0000-0000-000000000005";
    const PILOT: &str = "40000000-0000-0000-0000-000000000006";

    let mut vehicle = v6_card(
        VEHICLE,
        "Test Vehicle",
        CardType::Artifact,
        ManaColor::Colorless,
        Some(fixed_cost(2)),
    );
    vehicle.subtypes = vec!["vehicle".into()];
    let mut pilot = v6_card(
        PILOT,
        "Test Pilot",
        CardType::Creature,
        ManaColor::White,
        Some(ManaCost {
            generic: 0,
            colored: [1, 0, 0, 0, 0, 0],
        }),
    );
    pilot.power = Some(2);
    pilot.toughness = Some(2);
    let mut game = v6_game(
        vec![vehicle, pilot],
        vec![
            fixture_card(VEHICLE, A, Zone::Battlefield),
            fixture_card(PILOT, A, Zone::Battlefield),
            fixture_card(PILOT, A, Zone::Battlefield),
            fixture_card(PILOT, B, Zone::Battlefield),
        ],
    );
    let vehicle_ref = stable_object(&game, VEHICLE);
    let a_pilots: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .filter(|card| card.definition == PILOT)
        .map(Card::reference)
        .collect();
    let b_pilot = game
        .state
        .objects_in(B, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .find(|card| card.definition == PILOT)
        .unwrap()
        .reference();
    // Simulate summoning sickness on A's pilots: Crew uses "tap", not {T} (CR 702.122a).
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    assert_eq!(
        validate_crew_tap(&frame, A, vehicle_ref, 3, &a_pilots).unwrap(),
        4
    );
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 3, &a_pilots[..1]).is_err());
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 2, &[vehicle_ref]).is_err());
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 4, &[a_pilots[0], a_pilots[0]]).is_err());
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 2, &[b_pilot]).is_err());

    game.state.set_tapped(a_pilots[0], true).unwrap();
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 2, &[a_pilots[0]]).is_err());
}

#[test]
fn crew_validator_applies_crew_power_bonus_and_respects_saddle_flag() {
    use super::object_payment::{crew_power_bonus_for_object, validate_crew_tap};
    use crate::game::artifacts::continuous::{
        ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
    };
    use crate::game::artifacts::{AbilityDefinition, AbilityKind, ObjectPredicate};
    use crate::game::layers::Modifier;

    const VEHICLE: &str = "40000000-0000-0000-0000-000000000015";
    const PILOT_CREW_ONLY: &str = "40000000-0000-0000-0000-000000000016";
    const PILOT_CREW_SADDLE: &str = "40000000-0000-0000-0000-000000000017";

    let make_pilot_bonus = |id: &str, saddle_mounts: bool| AbilityDefinition {
        id: id.into(),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: vec![GrantedAbility::CrewPowerBonus {
                    amount: 2,
                    saddle_mounts,
                }],
                all_creature_types: false,
                leveler_bands: None,
                control_change: None,
                station_symbols: None,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    let mut vehicle = v6_card(
        VEHICLE,
        "Test Vehicle",
        CardType::Artifact,
        ManaColor::Colorless,
        Some(fixed_cost(2)),
    );
    vehicle.subtypes = vec!["vehicle".into()];

    let mut pilot_crew = v6_card(
        PILOT_CREW_ONLY,
        "Pilot Token",
        CardType::Creature,
        ManaColor::White,
        Some(fixed_cost(1)),
    );
    pilot_crew.power = Some(1);
    pilot_crew.toughness = Some(1);
    pilot_crew
        .abilities
        .push(make_pilot_bonus(&format!("{PILOT_CREW_ONLY}:crew_bonus:0"), false));

    let mut pilot_saddle = v6_card(
        PILOT_CREW_SADDLE,
        "Mount Pilot Token",
        CardType::Creature,
        ManaColor::White,
        Some(fixed_cost(1)),
    );
    pilot_saddle.power = Some(1);
    pilot_saddle.toughness = Some(1);
    pilot_saddle
        .abilities
        .push(make_pilot_bonus(&format!("{PILOT_CREW_SADDLE}:saddle_bonus:0"), true));

    let game = v6_game(
        vec![vehicle, pilot_crew, pilot_saddle],
        vec![
            fixture_card(VEHICLE, A, Zone::Battlefield),
            fixture_card(PILOT_CREW_ONLY, A, Zone::Battlefield),
            fixture_card(PILOT_CREW_SADDLE, A, Zone::Battlefield),
        ],
    );
    let vehicle_ref = stable_object(&game, VEHICLE);
    let crew_ref = stable_object(&game, PILOT_CREW_ONLY);
    let saddle_ref = stable_object(&game, PILOT_CREW_SADDLE);
    let frame = CharacteristicRead::new(&game.state, &game.catalog);

    // 1/1 Pilot with +2 crew bonus satisfies Crew 3 alone, with 0 saddle bonus.
    assert_eq!(crew_power_bonus_for_object(&frame, crew_ref, false).unwrap(), 2);
    assert_eq!(crew_power_bonus_for_object(&frame, crew_ref, true).unwrap(), 0);
    assert_eq!(
        validate_crew_tap(&frame, A, vehicle_ref, 3, &[crew_ref]).unwrap(),
        3
    );
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 4, &[crew_ref]).is_err());

    // 1/1 Pilot with saddle_mounts=true contributes +2 for both Crew and Saddle.
    assert_eq!(crew_power_bonus_for_object(&frame, saddle_ref, false).unwrap(), 2);
    assert_eq!(crew_power_bonus_for_object(&frame, saddle_ref, true).unwrap(), 2);
    assert_eq!(
        validate_crew_tap(&frame, A, vehicle_ref, 3, &[saddle_ref]).unwrap(),
        3
    );
}

#[test]
fn activation_life_payment_and_mana_self_damage_validation() {
    use crate::game::artifacts::activation_requirements::{ActivationRequirements, AttachmentActivation};

    let life_cost = ActivationCost {
        mana: fixed_cost(0),
        tap_source: false,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment: 2,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    assert!(life_cost.has_non_mana_payment());
    assert!(life_cost.requires_v6());

    let crew_cost = ActivationCost {
        crew_power: Some(3),
        ..life_cost
    };
    assert!(crew_cost.requires_v6());

    let valid_damage = ActivationRequirements {
        mana_self_damage: Some(1),
        ..Default::default()
    };
    assert!(valid_damage.requires_v6());
    assert!(valid_damage.validate().is_ok());

    let zero_damage = ActivationRequirements {
        mana_self_damage: Some(0),
        ..Default::default()
    };
    assert!(zero_damage.validate().is_err());

    let conflict = ActivationRequirements {
        attachment: Some(AttachmentActivation::Equip),
        mana_self_damage: Some(1),
        ..Default::default()
    };
    assert!(conflict.validate().is_err());
}

#[test]
fn target_count_up_to_and_distinct_controllers_grouped_targets() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};

    const GROUP_SPELL: &str = "40000000-0000-0000-0000-000000000007";
    let mut spell = v6_card(
        GROUP_SPELL,
        "Distinct Up-To Spell",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    spell.abilities[0].target_groups = vec![TargetGroup {
        distinct_controllers: true,
        ..TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::up_to(2),
        )
    }];
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(
        vec![
            spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ISAMARU, "Isamaru, Hound of Konda", CardType::Creature, ManaColor::White),
        ],
        vec![
            fixture_card(GROUP_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let a_creatures: Vec<_> = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .filter(|card| card.definition == ISAMARU)
        .map(Card::reference)
        .collect();
    let b_creature = game
        .state
        .objects_in(B, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .find(|card| card.definition == ISAMARU)
        .unwrap()
        .reference();

    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    // Reject two creatures with the same controller.
    let same_controller = command(
        &game,
        A,
        cast,
        vec![choice(
            "target_group_0",
            a_creatures
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        )],
    );
    reject_unchanged(&mut game, &same_controller, ErrorCode::InvalidSelection);

    // Accept two creatures with distinct controllers (A and B).
    let distinct = command(
        &game,
        A,
        cast,
        vec![choice(
            "target_group_0",
            vec![
                ChoiceValue::Target {
                    target: Target::Object {
                        object: a_creatures[0],
                    },
                },
                ChoiceValue::Target {
                    target: Target::Object { object: b_creature },
                },
            ],
        )],
    );
    game.submit(&distinct).unwrap();
}

#[test]
fn target_group_same_owner_graveyard_accepts_same_and_rejects_mixed_owners() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};

    const SAME_OWNER_SPELL: &str = "40000000-0000-0000-0000-000000000008";
    let mut spell = v6_card(
        SAME_OWNER_SPELL,
        "Same Owner Graveyard Spell",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    spell.abilities[0].target_groups = vec![TargetGroup {
        same_owner: true,
        ..TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            },
            TargetCount::up_to(2),
        )
    }];
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut game = v6_game(
        vec![
            spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ISAMARU, "Isamaru, Hound of Konda", CardType::Creature, ManaColor::White),
        ],
        vec![
            fixture_card(SAME_OWNER_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Graveyard),
            fixture_card(ISAMARU, B, Zone::Graveyard),
            fixture_card(ISAMARU, B, Zone::Graveyard),
        ],
    );
    let a_gy = game
        .state
        .objects_in(A, Zone::Graveyard)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .find(|card| card.definition == ISAMARU)
        .unwrap()
        .reference();
    let b_gy: Vec<_> = game
        .state
        .objects_in(B, Zone::Graveyard)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .filter(|card| card.definition == ISAMARU)
        .map(Card::reference)
        .collect();

    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    // Reject two graveyard cards owned by different players (A and B).
    let mixed = command(
        &game,
        A,
        cast,
        vec![choice(
            "target_group_0",
            vec![
                ChoiceValue::Target {
                    target: Target::Object { object: a_gy },
                },
                ChoiceValue::Target {
                    target: Target::Object { object: b_gy[0] },
                },
            ],
        )],
    );
    reject_unchanged(&mut game, &mixed, ErrorCode::InvalidSelection);

    // Accept two graveyard cards sharing the same owner (B).
    let same = command(
        &game,
        A,
        cast,
        vec![choice(
            "target_group_0",
            vec![
                ChoiceValue::Target {
                    target: Target::Object { object: b_gy[0] },
                },
                ChoiceValue::Target {
                    target: Target::Object { object: b_gy[1] },
                },
            ],
        )],
    );
    game.submit(&same).unwrap();
}

#[test]
fn modal_spell_with_mode_count_greater_than_one_resolves_selected_modes() {
    use crate::game::artifacts::cost::ModeId;
    use crate::game::artifacts::ModeDefinition;

    const MODAL_SPELL: &str = "40000000-0000-0000-0000-000000000008";
    let mut modal = v6_card(
        MODAL_SPELL,
        "Dual Choice Charm",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    modal.abilities[0].mode_count = Some(2);
    modal.abilities[0].modes = vec![
        ModeDefinition {
            id: ModeId(0),
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            target_groups: Vec::new(),
            distinct_this_turn: false,
        },
        ModeDefinition {
            id: ModeId(1),
            targets: Vec::new(),
            instructions: vec![Operation::GainLife { amount: 3 }],
            target_groups: Vec::new(),
            distinct_this_turn: false,
        },
        ModeDefinition {
            id: ModeId(2),
            targets: vec![TargetRequirement::Player],
            instructions: vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
            target_groups: Vec::new(),
            distinct_this_turn: false,
        },
    ];
    let mut game = v6_game(
        vec![
            modal,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(MODAL_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
        ],
    );
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    // Choosing only 1 mode when mode_count == 2 fails closed.
    let too_few = command(
        &game,
        A,
        cast,
        vec![choice(
            "mode",
            vec![ChoiceValue::Option {
                id: "mode_0".into(),
            }],
        )],
    );
    reject_unchanged(&mut game, &too_few, ErrorCode::InvalidSelection);

    // Choose modes 0 (Draw 1) and 1 (Gain 3 life); mode 2 (Damage 2) must not run.
    let both = command(
        &game,
        A,
        cast,
        vec![choice(
            "mode",
            vec![
                ChoiceValue::Option {
                    id: "mode_0".into(),
                },
                ChoiceValue::Option {
                    id: "mode_1".into(),
                },
            ],
        )],
    );
    game.submit(&both).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
    assert_eq!(game.state.player(A).unwrap().life, 43);
    assert_eq!(game.state.player(B).unwrap().life, 40);
}

#[test]
fn opponent_choice_requires_a_legal_linked_creature_across_all_seats() {
    use crate::game::artifacts::action_targets::{
        ActivationOpponentComparison, TargetCount, TargetGroup, TargetGroupId,
    };
    let mut game = setup(3, vec![
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Graveyard),
        fixture_card(ELVES, A, Zone::Graveyard),
        fixture_card(ISAMARU, B, Zone::Battlefield),
    ]);
    let source = game.state.card(game.state.objects_in(A, Zone::Battlefield)[0]).unwrap().reference();
    let context = TargetContext::announcing(A, source);
    let mut groups = [
        TargetGroup {
            activation_opponent_comparison: Some(ActivationOpponentComparison::TwoFewerCreatureCards),
            ..TargetGroup::new(TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::Fixed(1))
        },
        TargetGroup {
            same_player_group: Some(TargetGroupId(0)),
            ..TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::Fixed(1))
        },
    ];
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    let offered = grouped_targets::group_slots(&frame, context, None, &groups).unwrap().unwrap();
    assert_eq!(offered[0].options, vec![ChoiceValue::Target { target: Target::Player { seat: B } }]);
    let missing = Selection { choices: vec![choice("target_group_0", vec![
        ChoiceValue::Target { target: Target::Player { seat: SeatId(2) } }
    ])] };
    assert!(grouped_targets::quote_groups(&frame, context, None, &groups, &[], &missing).is_err());
    groups[1].count = TargetCount::up_to(1);
    let optional = grouped_targets::group_slots(&frame, context, None, &groups).unwrap().unwrap();
    assert_eq!(optional[0].options.len(), 2);
    groups[1].count = TargetCount::Fixed(1);
    let only = game.state.card(game.state.objects_in(B, Zone::Battlefield)[0]).unwrap().reference();
    game.state.object_mut(only).unwrap().phased_out = true;
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    assert!(grouped_targets::group_slots(&frame, context, None, &groups).unwrap().is_none());
}

#[test]
fn target_group_same_player_group_enforces_controller_and_owner_parity() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};

    const YOSEI_LIKE: &str = "40000000-0000-0000-0000-000000000013";
    const WELDER_LIKE: &str = "40000000-0000-0000-0000-000000000014";
    const RELIC: &str = "40000000-0000-0000-0000-000000000015";

    let mut yosei = v6_card(
        YOSEI_LIKE,
        "Same Player Permanent Spell",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    yosei.abilities[0].target_groups = vec![
        TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Player,
            TargetCount::Fixed(1),
        ),
        TargetGroup {
            same_player_group: Some(TargetGroupId(0)),
            ..TargetGroup::new(
                TargetGroupId(1),
                TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                TargetCount::up_to(2),
            )
        },
    ];
    yosei.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];

    let mut game = v6_game(
        vec![
            yosei,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ISAMARU, "Isamaru, Hound of Konda", CardType::Creature, ManaColor::White),
        ],
        vec![
            fixture_card(YOSEI_LIKE, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ],
    );
    let a_land = game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .find(|c| c.definition == MOUNTAIN)
        .unwrap()
        .reference();
    let b_perm = game
        .state
        .objects_in(B, Zone::Battlefield)
        .iter()
        .filter_map(|&id| game.state.card(id))
        .find(|c| c.definition == ISAMARU)
        .unwrap()
        .reference();
    let cast = |action: &Action| matches!(action, Action::Cast { .. });

    // Reject pairing Player A with Player B's permanent.
    let mismatch = command(
        &game,
        A,
        cast,
        vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Player { seat: A } }]),
            choice("target_group_1", vec![ChoiceValue::Target { target: Target::Object { object: b_perm } }]),
        ],
    );
    reject_unchanged(&mut game, &mismatch, ErrorCode::InvalidSelection);

    // Accept pairing Player A with Player A's permanent.
    let matching = command(
        &game,
        A,
        cast,
        vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Player { seat: A } }]),
            choice("target_group_1", vec![ChoiceValue::Target { target: Target::Object { object: a_land } }]),
        ],
    );
    game.submit(&matching).unwrap();

    // Optional right group: targeting a player with no permanents and choosing [] is accepted.
    let mut yosei_empty_def = v6_card(
        YOSEI_LIKE,
        "Same Player Permanent Spell",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    yosei_empty_def.abilities[0].target_groups = vec![
        TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Player,
            TargetCount::Fixed(1),
        ),
        TargetGroup {
            same_player_group: Some(TargetGroupId(0)),
            ..TargetGroup::new(
                TargetGroupId(1),
                TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                TargetCount::up_to(2),
            )
        },
    ];
    yosei_empty_def.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut yosei_empty_game = v6_game(
        vec![
            yosei_empty_def,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(YOSEI_LIKE, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let empty_optional = command(
        &yosei_empty_game,
        A,
        cast,
        vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Player { seat: B } }]),
            choice("target_group_1", vec![]),
        ],
    );
    yosei_empty_game.submit(&empty_optional).unwrap();

    // Goblin Welder-shaped pair: battlefield artifact -> graveyard artifact owned by same player.
    let mut welder = v6_card(
        WELDER_LIKE,
        "Same Player Artifact Pair Spell",
        CardType::Instant,
        ManaColor::Red,
        Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
    );
    welder.abilities[0].target_groups = vec![
        TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
            TargetCount::Fixed(1),
        ),
        TargetGroup {
            same_player_group: Some(TargetGroupId(0)),
            ..TargetGroup::new(
                TargetGroupId(1),
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    },
                    maximum_mana_value: None,
                },
                TargetCount::Fixed(1),
            )
        },
    ];
    welder.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];

    let mut welder_game = v6_game(
        vec![
            welder.clone(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(RELIC, "Test Relic", CardType::Artifact, ManaColor::Colorless),
        ],
        vec![
            fixture_card(WELDER_LIKE, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(RELIC, A, Zone::Battlefield),
            fixture_card(RELIC, A, Zone::Graveyard),
            fixture_card(RELIC, B, Zone::Graveyard),
        ],
    );
    let a_bf_artifact = welder_game
        .state
        .objects_in(A, Zone::Battlefield)
        .iter()
        .filter_map(|&id| welder_game.state.card(id))
        .find(|c| c.definition == RELIC)
        .unwrap()
        .reference();
    let a_gy_artifact = welder_game
        .state
        .objects_in(A, Zone::Graveyard)
        .iter()
        .filter_map(|&id| welder_game.state.card(id))
        .find(|c| c.definition == RELIC)
        .unwrap()
        .reference();
    let b_gy_artifact = welder_game
        .state
        .objects_in(B, Zone::Graveyard)
        .iter()
        .filter_map(|&id| welder_game.state.card(id))
        .find(|c| c.definition == RELIC)
        .unwrap()
        .reference();

    // Reject A's battlefield artifact paired with B's graveyard artifact.
    let cross_player = command(
        &welder_game,
        A,
        cast,
        vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Object { object: a_bf_artifact } }]),
            choice("target_group_1", vec![ChoiceValue::Target { target: Target::Object { object: b_gy_artifact } }]),
        ],
    );
    reject_unchanged(&mut welder_game, &cross_player, ErrorCode::InvalidSelection);

    // Accept A's battlefield artifact paired with A's graveyard artifact.
    let same_player = command(
        &welder_game,
        A,
        cast,
        vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Object { object: a_bf_artifact } }]),
            choice("target_group_1", vec![ChoiceValue::Target { target: Target::Object { object: a_gy_artifact } }]),
        ],
    );
    welder_game.submit(&same_player).unwrap();

    // Feasibility gate: when A controls the only battlefield artifact and B owns the only
    // graveyard artifact, the spell cannot be legally offered.
    let unofferable = v6_game(
        vec![
            welder,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(RELIC, "Test Relic", CardType::Artifact, ManaColor::Colorless),
        ],
        vec![
            fixture_card(WELDER_LIKE, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(RELIC, A, Zone::Battlefield),
            fixture_card(RELIC, B, Zone::Graveyard),
        ],
    );
    assert!(!decision(&unofferable, A).offers.iter().any(|offer| cast(&offer.action)));
}

#[test]
fn conspire_end_to_end_paid_copies_declined_does_not_and_wrong_color_rejected() {
    use crate::game::artifacts::cost::{ConspireCostSpec, CostSpec};

    const CONSPIRE_SPELL: &str = "40000000-0000-0000-0000-000000000097";
    const RED_CRE: &str = "40000000-0000-0000-0000-000000000098";
    const BLUE_CRE: &str = "40000000-0000-0000-0000-000000000099";

    let make_game = || {
        let mut spell = v6_card(
            CONSPIRE_SPELL,
            "Conspire Draw",
            CardType::Sorcery,
            ManaColor::Red,
            Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
        );
        spell.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        spell.abilities[0].costs = Some(CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:line:2".into(),
            }],
            ..CostSpec::default()
        });
        v6_game(
            vec![
                spell,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
                card(RED_CRE, "Red Creature", CardType::Creature, ManaColor::Red),
                card(BLUE_CRE, "Blue Creature", CardType::Creature, ManaColor::Blue),
            ],
            vec![
                fixture_card(CONSPIRE_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(RED_CRE, A, Zone::Battlefield),
                fixture_card(RED_CRE, A, Zone::Battlefield),
                fixture_card(BLUE_CRE, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Library),
                fixture_card(FOREST, A, Zone::Library),
            ],
        )
    };
    let creatures = |game: &Game| {
        let mut reds = Vec::new();
        let mut blue = None;
        for &id in game.state.objects_in(A, Zone::Battlefield) {
            let c = game.state.card(id).unwrap();
            if c.definition == RED_CRE {
                reds.push(c.reference());
            } else if c.definition == BLUE_CRE {
                blue = Some(c.reference());
            }
        }
        assert_eq!(reds.len(), 2);
        (reds[0], reds[1], blue.unwrap())
    };
    let cast = |action: &Action| matches!(action, Action::Cast { .. });

    // 1. Wrong-color creature is excluded from the conspire offer and rejected atomically.
    let mut game = make_game();
    let (red_0, red_1, blue_0) = creatures(&game);
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|o| cast(&o.action))
        .unwrap();
    let conspire_slot = offer.choices.iter().find(|s| s.id == "conspire").unwrap();
    assert_eq!(conspire_slot.options.len(), 2);
    assert!(!conspire_slot.options.contains(&ChoiceValue::CostObject { object: blue_0 }));

    let bad_cmd = command(
        &game,
        A,
        cast,
        vec![choice(
            "conspire",
            vec![
                ChoiceValue::CostObject { object: red_0 },
                ChoiceValue::CostObject { object: blue_0 },
            ],
        )],
    );
    reject_unchanged(&mut game, &bad_cmd, ErrorCode::InvalidSelection);

    // 2. Paid conspire taps both red creatures, places one non-recursive copy, and draws 2.
    let paid_cmd = command(
        &game,
        A,
        cast,
        vec![choice(
            "conspire",
            vec![
                ChoiceValue::CostObject { object: red_0 },
                ChoiceValue::CostObject { object: red_1 },
            ],
        )],
    );
    game.submit(&paid_cmd).unwrap();
    assert!(game.state.object(red_0).unwrap().tapped);
    assert!(game.state.object(red_1).unwrap().tapped);
    assert!(!game.state.object(blue_0).unwrap().tapped);
    let stack = crate::game::scheduler::stack(&game.state);
    assert_eq!(stack.len(), 2);
    assert!(!stack[0].is_copy);
    assert!(stack[1].is_copy);
    assert!(stack[1].paid_cost.is_none());
    assert!(stack[1].action_announcement.is_none());
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 2);

    // 3. Declined conspire leaves creatures untapped, creates no copy, and draws 1.
    let mut declined = make_game();
    let (d_red_0, d_red_1, _d_blue_0) = creatures(&declined);
    let declined_cmd = command(&declined, A, cast, Vec::new());
    declined.submit(&declined_cmd).unwrap();
    assert!(!declined.state.object(d_red_0).unwrap().tapped);
    assert!(!declined.state.object(d_red_1).unwrap().tapped);
    assert_eq!(crate::game::scheduler::stack(&declined.state).len(), 1);
    pass(&mut declined, A);
    pass(&mut declined, B);
    assert_eq!(declined.state.objects_in(A, Zone::Hand).len(), 1);
}

#[test]
fn saddle_end_to_end_enforces_cr_702_171_bonus_timing_cleanup_and_zone_change() {
    use super::object_payment::validate_saddle_tap;
    use crate::game::artifacts::activation::{ActivationAccess, ActivationResult};
    use crate::game::artifacts::activation_requirements::ActivationRequirements;
    use crate::game::artifacts::continuous::{
        ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
    };
    use crate::game::layers::Modifier;

    const MOUNT: &str = "40000000-0000-0000-0000-000000000050";
    const ANGEL_SADDLE: &str = "40000000-0000-0000-0000-000000000051";
    const PILOT_CREW_ONLY: &str = "40000000-0000-0000-0000-000000000052";
    const PILOT_CREW_SADDLE: &str = "40000000-0000-0000-0000-000000000053";
    const HELPER: &str = "40000000-0000-0000-0000-000000000054";
    const ZERO_POWER: &str = "40000000-0000-0000-0000-000000000055";
    const OPP_CREATURE: &str = "40000000-0000-0000-0000-000000000056";

    let saddle_ability = |id: &str, threshold: u32| AbilityDefinition {
        id: format!("{id}:saddle:0"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: fixed_cost(0),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements {
                    saddle_threshold: Some(threshold),
                    ..ActivationRequirements::default()
                },
            },
        },
        targets: Vec::new(),
        instructions: vec![Operation::BecomeSaddled],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    let make_pilot_bonus = |id: &str, saddle_mounts: bool| AbilityDefinition {
        id: id.into(),
        kind: AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                },
                condition: None,
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: vec![GrantedAbility::CrewPowerBonus {
                    amount: 2,
                    saddle_mounts,
                }],
                all_creature_types: false,
                leveler_bands: None,
                control_change: None,
                station_symbols: None,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    let mut mount = v6_card(
        MOUNT,
        "Test Mount",
        CardType::Creature,
        ManaColor::White,
        Some(fixed_cost(2)),
    );
    mount.subtypes = vec!["horse".into(), "mount".into()];
    mount.power = Some(3);
    mount.toughness = Some(3);
    mount.abilities.push(saddle_ability(MOUNT, 3));

    // CR 702.171a does not require subtype Mount.
    let mut angel = v6_card(
        ANGEL_SADDLE,
        "Test Non-Mount Saddler",
        CardType::Creature,
        ManaColor::Red,
        Some(fixed_cost(4)),
    );
    angel.subtypes = vec!["angel".into()];
    angel.power = Some(3);
    angel.toughness = Some(3);
    angel.abilities.push(saddle_ability(ANGEL_SADDLE, 2));

    // 1/1 with crew-only +2 bonus (effective saddle power 1).
    let mut crew_only = v6_card(
        PILOT_CREW_ONLY,
        "Crew Pilot",
        CardType::Creature,
        ManaColor::White,
        Some(fixed_cost(1)),
    );
    crew_only.power = Some(1);
    crew_only.toughness = Some(1);
    crew_only
        .abilities
        .push(make_pilot_bonus(&format!("{PILOT_CREW_ONLY}:bonus:0"), false));

    // 0/1 with crew+saddle +2 bonus (effective saddle power 2).
    let mut saddle_pilot = v6_card(
        PILOT_CREW_SADDLE,
        "Saddle Pilot",
        CardType::Creature,
        ManaColor::White,
        Some(fixed_cost(1)),
    );
    saddle_pilot.power = Some(0);
    saddle_pilot.toughness = Some(1);
    saddle_pilot
        .abilities
        .push(make_pilot_bonus(&format!("{PILOT_CREW_SADDLE}:bonus:0"), true));

    let mut helper = v6_card(
        HELPER,
        "Field Helper",
        CardType::Creature,
        ManaColor::Green,
        Some(fixed_cost(2)),
    );
    helper.power = Some(2);
    helper.toughness = Some(2);

    let mut zero = v6_card(
        ZERO_POWER,
        "Zero Creature",
        CardType::Creature,
        ManaColor::Green,
        Some(fixed_cost(0)),
    );
    zero.power = Some(0);
    zero.toughness = Some(1);

    let mut opp = v6_card(
        OPP_CREATURE,
        "Opponent Creature",
        CardType::Creature,
        ManaColor::Black,
        Some(fixed_cost(2)),
    );
    opp.power = Some(4);
    opp.toughness = Some(4);

    let mut game = v6_game(
        vec![mount, angel, crew_only, saddle_pilot, helper, zero, opp],
        vec![
            fixture_card(MOUNT, A, Zone::Battlefield),
            fixture_card(ANGEL_SADDLE, A, Zone::Battlefield),
            fixture_card(PILOT_CREW_ONLY, A, Zone::Battlefield),
            fixture_card(PILOT_CREW_SADDLE, A, Zone::Battlefield),
            fixture_card(HELPER, A, Zone::Battlefield),
            fixture_card(ZERO_POWER, A, Zone::Battlefield),
            fixture_card(OPP_CREATURE, B, Zone::Battlefield),
        ],
    );

    let mount_ref = stable_object(&game, MOUNT);
    let angel_ref = stable_object(&game, ANGEL_SADDLE);
    let crew_ref = stable_object(&game, PILOT_CREW_ONLY);
    let saddle_pilot_ref = stable_object(&game, PILOT_CREW_SADDLE);
    let helper_ref = stable_object(&game, HELPER);
    let zero_ref = stable_object(&game, ZERO_POWER);
    let opp_ref = stable_object(&game, OPP_CREATURE);

    {
        let frame = CharacteristicRead::new(&game.state, &game.catalog);
        // Crew-only bonus does NOT apply to Saddle (1 < 3).
        assert!(validate_saddle_tap(&frame, A, mount_ref, 3, &[crew_ref]).is_err());
        // 0-power pilot with saddle_mounts=true bonus contributes 2 (2 < 3 alone, 2 + 1 == 3 with crew_only).
        assert!(validate_saddle_tap(&frame, A, mount_ref, 3, &[saddle_pilot_ref]).is_err());
        assert_eq!(
            validate_saddle_tap(&frame, A, mount_ref, 3, &[saddle_pilot_ref, crew_ref]).unwrap(),
            3
        );
        // 0-power creature is allowed alongside sufficient power.
        assert_eq!(
            validate_saddle_tap(&frame, A, mount_ref, 3, &[saddle_pilot_ref, crew_ref, zero_ref])
                .unwrap(),
            3
        );
        // Non-Mount permanent can be saddled by a 0-power creature with +2 saddle bonus.
        assert_eq!(
            validate_saddle_tap(&frame, A, angel_ref, 2, &[saddle_pilot_ref]).unwrap(),
            2
        );
        // Reject self, duplicate, opponent creature.
        assert!(validate_saddle_tap(&frame, A, mount_ref, 3, &[mount_ref]).is_err());
        assert!(validate_saddle_tap(&frame, A, mount_ref, 3, &[helper_ref, helper_ref]).is_err());
        assert!(validate_saddle_tap(&frame, A, mount_ref, 3, &[opp_ref]).is_err());
    }

    // Reject a stolen creature only while B still controls it; after change_control to A,
    // summoning sickness does NOT prevent paying Saddle (CR 702.171a / CR 302.6).
    game.state.change_control(opp_ref, A).unwrap();
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    assert_eq!(
        validate_saddle_tap(&frame, A, mount_ref, 3, &[opp_ref]).unwrap(),
        4
    );
    game.state.change_control(opp_ref, B).unwrap();

    // Activate Saddle 3 on MOUNT by tapping saddle_pilot_ref (2) + crew_ref (1).
    let activate_mount = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == mount_ref),
        vec![choice(
            "saddle_tap",
            vec![
                ChoiceValue::CostObject {
                    object: saddle_pilot_ref,
                },
                ChoiceValue::CostObject { object: crew_ref },
            ],
        )],
    );
    game.submit(&activate_mount).unwrap();
    assert!(game.state.object(saddle_pilot_ref).unwrap().tapped);
    assert!(game.state.object(crew_ref).unwrap().tapped);
    assert!(!game.state.is_saddled(mount_ref));

    // Sorcery speed: while the stack is non-empty, Saddle cannot be offered again.
    let mid_offers = decision(&game, A).offers;
    assert!(
        !mid_offers
            .iter()
            .any(|row| matches!(row.action, Action::Activate { source, .. } if source == mount_ref))
    );

    // Resolve Saddle 3 -> MOUNT is now saddled.
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.is_saddled(mount_ref));

    // Cleanup clears saddled designation (CR 514.2 / CR 702.171b).
    game.state.clear_saddled_at_cleanup();
    assert!(!game.state.is_saddled(mount_ref));

    // Re-saddle with helper (2) + untap crew_ref (1) -> zone change clears saddled (CR 400.7).
    game.state.set_tapped(crew_ref, false).unwrap();
    let resaddle = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == mount_ref),
        vec![choice(
            "saddle_tap",
            vec![
                ChoiceValue::CostObject { object: helper_ref },
                ChoiceValue::CostObject { object: crew_ref },
            ],
        )],
    );
    game.submit(&resaddle).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(game.state.is_saddled(mount_ref));
    let exiled = game.state.move_object(mount_ref, Zone::Exile, None).unwrap();
    let returned = game
        .state
        .move_object(exiled, Zone::Battlefield, Some(A))
        .unwrap();
    assert!(!game.state.is_saddled(returned));

    // Leaves battlefield before resolution: no-op, returned incarnation stays unsaddled.
    game.state.set_tapped(helper_ref, false).unwrap();
    game.state.set_tapped(crew_ref, false).unwrap();
    let late = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == returned),
        vec![choice(
            "saddle_tap",
            vec![
                ChoiceValue::CostObject { object: helper_ref },
                ChoiceValue::CostObject { object: crew_ref },
            ],
        )],
    );
    game.submit(&late).unwrap();
    let exiled_again = game.state.move_object(returned, Zone::Exile, None).unwrap();
    let returned_again = game
        .state
        .move_object(exiled_again, Zone::Battlefield, Some(A))
        .unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(!game.state.is_saddled(returned_again));
}
