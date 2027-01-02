#[allow(unused_imports)] use crate::game::ext_prelude::*;
mod activated_effects;
mod chapter_effects;
mod continuous_modifiers;
mod counter_activations;
mod food_payments;
mod token_dice;
mod hand_transactions;
mod committed_token_observers;
mod token_characteristics;
mod destruction_tokens;
mod graveyard_results;
mod payment_choices;
mod permanent_choices;
mod player_choices;
mod unpriced_moves;
mod stack_choices;
mod triggered_results;

mod disguise;

mod cascade;
mod death_discover;
mod equipped_treasure;
mod private_land_look;
mod one_counter_choices;
mod cipher;

mod sneak;

mod token_promises;

mod aura_restrictions;

mod additional_permissions;

mod conditional_flash;

mod resolved_copy_batches;

mod cast_observers;
mod characteristic_changes;
mod combat_restrictions;
mod counter_results;
mod creature_control;
mod creature_type_observers;
mod damage_and_prevention;
mod draw_and_redraw;
mod entry_and_departure_results;
mod graveyard_payments_and_moves;
mod library_search_and_order;
mod mana_production_and_payment;
mod permanent_and_hand_choices;
mod upkeep_resolution;

use std::sync::Arc;

use super::*;
use crate::game::{Game, events};
use crate::game::layers::current_characteristics;
use crate::game::artifacts::action_targets::AffectedSpellController;
use crate::game::artifacts::{
    AbilityDefinition, ActivationCost, ActivationSpec, ActivationTiming, CardProvenance, CardType,
    CastCostModifier, ManaColor, ManaColorDomain, ManaCost, ManaOutput, ObjectPredicate, Operation,
    PowerBound, RecipientBinding, fixture_catalog,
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

#[test]
fn per_color_graveyard_return_consumes_each_optional_role_and_exiles_source() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    const SPELL: &str = "46000000-0000-4000-8000-000000000121";
    let mut spell = card(SPELL, "Five color return fixture", CardType::Sorcery, ManaColor::Green);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].target_groups = ManaColor::ALL.into_iter()
        .filter(|&color| color != ManaColor::Colorless)
        .enumerate().map(|(index, color)| TargetGroup {
            globally_distinct: true,
            ..TargetGroup::new(TargetGroupId(index as u16), TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard], colors_any: vec![color], ..Default::default()
                },
                maximum_mana_value: None,
            }, TargetCount::UpTo(1))
        }).collect();
    spell.abilities[0].instructions = vec![
        Operation::ReturnAnnouncedGraveyardTargetsToHand,
        Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
    ];
    let mut multicolored = card(ELVES, "White and blue fixture", CardType::Creature, ManaColor::White);
    multicolored.colors = vec![ManaColor::White, ManaColor::Blue];
    multicolored.color_identity = multicolored.colors.clone();
    for choose_cards in [false, true] {
        let mut game = v6_game(vec![
            spell.clone(), multicolored.clone(),
            card(ISAMARU, "Only white fixture", CardType::Creature, ManaColor::White),
        ], vec![
            fixture_card(SPELL, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Graveyard),
            fixture_card(ISAMARU, A, Zone::Graveyard),
        ]);
        let caster = stable_object(&game, SPELL);
        let mixed = stable_object(&game, ELVES);
        let white = stable_object(&game, ISAMARU);
        let cast = |game: &Game, choices| command(game, A,
            |action| matches!(action, Action::Cast { source, .. } if *source == caster),
            choices,
        );
        let role = |id, object| choice(&grouped_targets::target_slot(TargetGroupId(id)), vec![
            ChoiceValue::Target { target: Target::Object { object } },
        ]);
        let bad = cast(&game, vec![role(0, mixed), role(1, mixed)]);
        let before = snapshot(&game);
        assert!(game.submit(&bad).is_err());
        assert_eq!(snapshot(&game), before);
        let reply = cast(&game, if choose_cards { vec![role(0, white), role(1, mixed)] } else { vec![] });
        game.submit(&reply).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events, pass(&mut replay,seat).events);
        }
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert_eq!(game.state.card(caster.id).unwrap().zone, Zone::Exile);
        for object in [mixed, white] {
            assert_eq!(game.state.card(object.id).unwrap().zone,
                if choose_cards { Zone::Hand } else { Zone::Graveyard });
        }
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

#[test]
fn paid_creature_reveal_keeps_the_card_and_seals_its_amount_through_restore() {
    use crate::game::artifacts::cost::CostSlotId;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
    use crate::game::artifacts::RecipientRef;

    let mut spell = card(BOLT, "Reveal payment", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets.clear();
    spell.abilities[0].instructions = vec![Operation::GainLifeAmount {
        amount: AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature {
            slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::ManaValue,
        }),
        recipient: RecipientRef::Controller,
    }];
    spell.abilities[0].costs = Some(CostSpec {
        objects: vec![ObjectCost::RevealCreature { colorless: false }], ..Default::default()
    });
    let mut creature = card(ELVES, "Revealed creature", CardType::Creature, ManaColor::Green);
    creature.mana_cost.as_mut().unwrap().generic = 2;
    let mut game = v6_game(vec![
        spell, creature, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Hand), fixture_card(FOREST, A, Zone::Hand),
    ]);

    let source = stable_object(&game, BOLT);
    let shown = stable_object(&game, ELVES);
    let hidden = stable_object(&game, FOREST);
    let cast = |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
    let select = |object| command(&game, A, cast, vec![choice("cost_0", vec![ChoiceValue::CostObject { object }])]);
    let invalid = select(hidden);
    let valid = select(shown);
    let before = snapshot(&game);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);

    game.submit(&valid).unwrap();
    assert_eq!(game.state.object(shown).unwrap().zone, Zone::Hand);
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let [payment] = entry.paid_cost.as_ref().unwrap().objects.as_slice()
        else { panic!("expected exactly one reveal payment"); };
    let row = events::event_at(&game.state, payment.departure_event).unwrap();
    let reveal = events::event_at(&game.state, row.cause.unwrap()).unwrap();
    assert!(matches!(&reveal.kind, EventKind::HandRevealed { owner: A, contents }
        if matches!(contents.as_slice(), [card] if card.object == shown)));
    assert!(row.id < entry.action_announcement.unwrap());

    // An intervening hand departure cannot rewrite the disclosed amount.
    game.state.move_object(shown, Zone::Graveyard, None).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(A).unwrap().life, 43);
}

#[test]
fn colorless_paid_reveal_applies_power_and_mana_value_thresholds() {
    for targeted in [true, false] {
        let mut spell = card(BOLT, "Reveal and exile", CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = if targeted { vec![TargetRequirement::Creature] } else { vec![] };
        spell.abilities[0].instructions =
            vec![if targeted { Operation::ExileTargetUpToRevealedPower }
                else { Operation::ExileBelowRevealedManaValue }];
        spell.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::RevealCreature { colorless: true }], ..Default::default()
        });
        let mut reveal = card(ELVES, "Colorless creature", CardType::Creature, ManaColor::Colorless);
        reveal.power = Some(3);
        reveal.mana_cost.as_mut().unwrap().generic = 2;
        let mut threshold = card(ISAMARU, "Eligible creature", CardType::Creature, ManaColor::White);
        threshold.power = Some(3);
        let mut too_high = card("aed10afb-1718-472b-82c1-fe171fd48ee4", "Ineligible creature",
            CardType::Creature, ManaColor::White);
        too_high.power = Some(4);
        too_high.mana_cost.as_mut().unwrap().generic = 2;
        let high_id = too_high.id.clone();
        let mut game = v6_game(vec![spell, reveal, threshold, too_high,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(&high_id, B, Zone::Battlefield),
        ]);
        let source = stable_object(&game, BOLT);
        let reveal = stable_object(&game, ELVES);
        let eligible = stable_object(&game, ISAMARU);
        let high = stable_object(&game, &high_id);
        let mut input = vec![choice("cost_0", vec![ChoiceValue::CostObject { object: reveal }])];
        if targeted {
            input.push(target(Target::Object { object: eligible }));
        }
        let order = command(&game, A, |action|
            matches!(action, Action::Cast { source: found, .. } if *found == source), input);
        game.submit(&order).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.card(eligible.id).unwrap().zone, Zone::Exile);
        assert_eq!(restored.state.object(high).unwrap().zone, Zone::Battlefield);
        assert_eq!(restored.state.object(reveal).unwrap().zone, Zone::Hand);
    }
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
fn delve_adds_only_generic_x_capacity_and_preserves_paid_x_on_restore() {
    use crate::game::artifacts::cost::CostPaymentModifier;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let mut spell = card(BOLT, "Variable payment", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    spell.abilities[0].instructions = vec![Operation::DamageAmount {
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), target: 0,
    }];
    spell.abilities[0].costs = Some(CostSpec {
        x_units: 1, payment_modifiers: vec![CostPaymentModifier::Delve], ..Default::default()
    });
    let mut game = v6_game(vec![
        spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(FOREST, A, Zone::Graveyard), fixture_card(FOREST, B, Zone::Graveyard),
    ]);
    let casts = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|o| casts(&o.action)).unwrap();
    let x = offer.choices.iter().find(|slot| slot.id == "x").unwrap();
    assert!(matches!(x.options.as_slice(), [ChoiceValue::NumberRange { maximum: 1, .. }]));
    let order = |game: &Game, seat| {
        let object = game.state.card(game.state.objects_in(seat, Zone::Graveyard)[0]).unwrap().reference();
        command(game, A, casts, vec![
            target(Target::Player { seat: B }), choice("x", vec![ChoiceValue::Number { value: 1 }]),
            choice("delve_exile", vec![ChoiceValue::CostObject { object }]),
        ])
    };
    let before = snapshot(&game);
    let invalid = order(&game, B);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let valid = order(&game, A);
    game.submit(&valid).unwrap();
    assert_eq!(game.state.objects_in(A, Zone::Exile).len(), 1);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(B).unwrap().life, 39);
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
fn cleave_counter_switches_the_cast_origin_requirement_and_replays_resolution() {
    use crate::game::artifacts::fixture_ability;
    use crate::game::artifacts::instruction::CounterTargetDestination;
    use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};

    let mut spell = card(BOLT, "Target spell with graveyard permission", CardType::Instant, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    spell.abilities.push(fixture_ability(
        format!("{BOLT}:flashback"),
        AbilityKind::CastPermission { permission: CastPermission::Flashback {
            mana: ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] },
            life_payment: 0,
        }},
        vec![], vec![],
    ));
    let mut counter = card(COUNTERSPELL, "Counter with alternate targets", CardType::Instant, ManaColor::Blue);
    let operation = Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard };
    counter.abilities[0].instructions = vec![operation.clone()];
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::NotCastFromOwnersHand)),
            ..Default::default()
        }),
    }];
    let normal = counter.abilities[0].id.clone();
    let alternate = format!("{COUNTERSPELL}:spell:cleave");
    counter.abilities.push(fixture_ability(
        alternate.clone(),
        AbilityKind::CleavedSpell { mana: ManaCost { generic: 1, colored: [0, 2, 0, 0, 0, 0] } },
        vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }],
        vec![operation],
    ));
    let run = |origin, lands| {
        let mut cards = vec![
            fixture_card(BOLT, A, origin), fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ];
        cards.extend((0..lands).map(|_| fixture_card(PLAINS, B, Zone::Battlefield)));
        let mut game = v6_game(vec![
            spell.clone(), counter.clone(), card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
        ], cards);
        let order = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&order).unwrap();
        pass(&mut game, A);
        game
    };
    let is_normal = |action: &Action| matches!(action, Action::Cast { ability, .. } if ability == &normal);
    let is_cleave = |action: &Action| matches!(action, Action::Cast { ability, .. } if ability == &alternate);
    let short = run(Zone::Hand, 2);
    assert!(!decision(&short, B).offers.iter().any(|offer| is_normal(&offer.action) || is_cleave(&offer.action)));

    for origin in [Zone::Hand, Zone::Graveyard] {
        let mut game = run(origin, 3);
        let offers = decision(&game, B);
        assert_eq!(offers.offers.iter().any(|offer| is_normal(&offer.action)), origin == Zone::Graveyard);
        assert!(offers.offers.iter().any(|offer| is_cleave(&offer.action)));
        let target_id = crate::game::scheduler::stack(&game.state)[0].id;
        let reply = command(&game, B, |action| {
            if origin == Zone::Hand { is_cleave(action) } else { is_normal(action) }
        }, vec![target(Target::Stack { stack: target_id })]);
        let expected = if origin == Zone::Hand { [0, 3, 0, 0, 0, 0] } else { [0, 1, 0, 0, 0, 0] };
        assert!(game.submit(&reply).unwrap().events.iter().any(|row|
            matches!(row.kind, EventKind::SpellCast { spent, .. } if spent == expected)));
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [B, A] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        assert_eq!(game.state.player(A).unwrap().life, 40);
        let destination = if origin == Zone::Hand { Zone::Graveyard } else { Zone::Exile };
        assert_eq!(game.state.objects_in(A, destination).len(), 1);
    }
}

#[test]
fn cleave_offer_quote_and_spell_cast_agree_with_an_ambient_increase() {
    use crate::game::artifacts::fixture_ability;
    let mut tax = card(CLAW, "Tax source", CardType::Creature, ManaColor::Green);
    tax.abilities.push(fixture_ability(
        format!("{CLAW}:increase"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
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
                rule: None,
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

#[test]
fn all_creature_type_equip_pays_replays_and_tracks_the_live_edge() {
    use crate::game::artifacts::{ControllerRelation, Keyword, fixture_ability};
    use crate::game::layers::{MatchContext, current_characteristics, matches};
    use serde_json::json;

    const TOOL: &str = "46000000-0000-0000-0000-000000000096";
    let mut equipment = card(TOOL, "Test Equipment", CardType::Artifact, ManaColor::Colorless);
    equipment.mana_cost = Some(fixed_cost(1));
    equipment.subtypes = vec!["equipment".into()];
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let modifier = serde_json::from_value(json!({
        "base": {
            "recipients": {"kind":"attached_object", "predicate":creature},
            "modifier": {"power":1, "toughness":1}
        },
        "form": {"kind":"all_creature_types"}
    })).unwrap();
    equipment.abilities.push(fixture_ability(
        format!("{TOOL}:bonus"), AbilityKind::QualifiedContinuous { modifier }, vec![], vec![],
    ));
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result = ActivationResult::Stack;
    activation.timing = ActivationTiming::Sorcery;
    activation.cost.mana = fixed_cost(2);
    activation.cost.tap_source = false;
    equipment.abilities.push(fixture_ability(
        format!("{TOOL}:equip"), AbilityKind::Activated { activation },
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            controller: ControllerRelation::ContextController, ..creature
        }}],
        vec![Operation::AttachSource { target: 0 }],
    ));
    let create = |lands: usize| {
        let mut cards = vec![
            fixture_card(TOOL, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ];
        cards.extend((0..lands).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        v6_game(vec![
            equipment.clone(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ELVES, "Friendly", CardType::Creature, ManaColor::Green),
            card(ISAMARU, "Foreign", CardType::Creature, ManaColor::White),
        ], cards)
    };
    let equip = |action: &Action| matches!(action, Action::Activate { ability, .. } if ability.ends_with(":equip"));
    assert!(!decision(&create(1), A).offers.iter().any(|offer| equip(&offer.action)));
    let mut game = create(2);
    let mut replay = create(2);
    let tool = stable_object(&game, TOOL);
    let host = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let target_input = |object| vec![target(Target::Object { object })];
    let illegal = command(&game, A, equip, target_input(foreign));
    reject_unchanged(&mut game, &illegal, ErrorCode::InvalidSelection);
    let activate = command(&game, A, equip, target_input(host));
    for run in [&mut game, &mut replay] {
        run.submit(&activate).unwrap();
        assert_eq!(run.state.battlefield().filter(|c| c.definition == MOUNTAIN && c.tapped).count(), 2);
        pass(run, A);
        pass(run, B);
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    let facts = current_characteristics(&game.state, &game.catalog, host).unwrap().unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(3), Some(3)));
    assert!(facts.all_creature_types);
    assert!(!facts.has_keyword(Keyword::Changeling));
    for (subtype, expected) in [("elf", true), ("time lord", true), ("equipment", false), ("jace", false)] {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], subtypes_any: vec![subtype.into()],
            ..Default::default()
        };
        assert_eq!(matches(&facts, &predicate, MatchContext { controller: A, source: Some(tool) }), expected);
    }
    game.state.detach(tool).unwrap();
    let after = current_characteristics(&game.state, &game.catalog, host).unwrap().unwrap();
    assert_eq!((after.power, after.toughness), (Some(2), Some(2)));
    assert!(!after.all_creature_types);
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

#[test]
fn legendary_creature_or_generic_payment_quotes_commits_and_restores_one_branch() {
    use crate::game::artifacts::cost::AlternativeCostOption;
    use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
    let make = |lands: usize, legendary| {
        let mut creature = card(ISAMARU, "Legend", CardType::Creature, ManaColor::White);
        creature.legendary = legendary;
        let mut spell = card(BOLT, "Choice", CardType::Instant, ManaColor::Red);
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let sacrifice = SelectedCost::sacrifice(1, SourceRelation::Eligible, Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            legendary: Some(true), ..Default::default()
        }));
        spell.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Alternative { options: Box::new([
                AlternativeCostOption::Object(ObjectCost::Selected { term: sacrifice }),
                AlternativeCostOption::Mana(ManaCost { generic: 2, colored: [0; 6] }),
            ]) }],
            ..Default::default()
        });
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..lands).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        v6_game(vec![spell, creature, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards)
    };
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    assert!(!decision(&make(1, false), A).offers.iter().any(|o| cast(&o.action)));
    for mana in [false, true] {
        let mut game = make(3, true);
        let object = stable_object(&game, ISAMARU);
        let value = if mana {
            ChoiceValue::Option { id: "pay_generic_2".into() }
        } else {
            ChoiceValue::CostObject { object }
        };
        let input = choice("cost_0", vec![value]);
        let offers = decision(&game, A).offers;
        let offer = offers.iter().find(|o| cast(&o.action)).unwrap();
        let quote = current_quote(&game, A, offer, vec![input.clone()]).unwrap();
        assert_eq!(quote.price.unwrap().generic, if mana { 2 } else { 0 });
        let missing = command(&game, A, cast, Vec::new());
        assert!(game.submit(&missing).is_err());
        let action = command(&game, A, cast, vec![input]);
        game.submit(&action).unwrap();
        assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), usize::from(!mana));
        assert_eq!(game.state.cards().filter(|c| c.definition == MOUNTAIN && c.tapped).count(),
            if mana { 3 } else { 1 });
        let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(snapshot(&game), snapshot(&restored));
    }
}

#[test]
fn selected_kicker_quotes_commits_and_restores_only_with_the_exact_payment() {
    use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
    use crate::game::artifacts::instruction_path::EffectCondition;

    let mut spell = card(BOLT, "Selected Kicker fixture", CardType::Instant, ManaColor::White);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].costs = Some(CostSpec {
        kicker: Some(fixed_cost(0)),
        kicker_object: Some(Box::new(ObjectCost::Selected { term: SelectedCost::sacrifice(
            2, SourceRelation::Eligible, Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], ..ObjectPredicate::default()
            }),
        ) })),
        ..CostSpec::default()
    });
    spell.abilities[0].instructions = vec![Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![Operation::GainLife { amount: 4 }],
        else_body: vec![Operation::GainLife { amount: 1 }],
    }];
    for (land_count, pay) in [(1, false), (2, false), (2, true)] {
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield)];
        cards.extend((0..land_count).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        let mut game = v6_game(vec![spell.clone(), card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green)], cards);
        let source = stable_object(&game, BOLT);
        let cast = |action: &Action| matches!(action, Action::Cast { source: item, .. } if *item == source);
        let issued = decision(&game, A);
        let offer = issued.offers.iter().find(|offer| cast(&offer.action)).unwrap();
        let slot_name = object_payment::slot_name(CostSlotId(0));
        let kicker = choice(declaration::KICKER_SLOT, vec![ChoiceValue::Option { id: "pay".into() }]);
        assert_eq!(offer.choices.iter().any(|slot| slot.id == declaration::KICKER_SLOT), land_count == 2);
        let mut payments = vec![];
        if land_count == 2 {
            let lane = offer.choices.iter().find(|slot| slot.id == slot_name).unwrap();
            assert_eq!((lane.min, lane.max, lane.options.len()), (0, 2, 2));
            let object_choices = choice(&slot_name, lane.options.clone());
            let quote = current_quote(&game, A, offer, vec![kicker.clone()]).unwrap();
            assert!(!quote.can_finish && quote.next.iter().any(|slot| slot.id == slot_name && slot.min == 2));
            let before = snapshot(&game);
            for choices in [vec![kicker.clone()], vec![object_choices.clone()],
                vec![kicker.clone(), choice(&slot_name, vec![lane.options[0].clone(); 2])]]
            {
                let invalid = command(&game, A, cast, choices);
                assert!(game.submit(&invalid).is_err());
                assert_eq!(snapshot(&game), before);
            }
            if pay { payments.extend([kicker, object_choices]); }
        }
        let cast_command = command(&game, A, cast, payments);
        game.submit(&cast_command).unwrap();
        let receipt = game.state.scheduler.stack[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.declaration.kicker_paid, pay);
        assert_eq!(receipt.objects.len(), if pay { 2 } else { 0 });
        let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
        if pay {
            let mut forged = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
            forged.state.scheduler.stack[0].paid_cost.as_mut().unwrap().objects.pop();
            assert!(Game::restore(forged.catalog.clone(), forged.snapshot()).is_err());
        }
        pass(&mut game, A); pass(&mut game, B);
        pass(&mut restored, A); pass(&mut restored, B);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.player(A).unwrap().life, if pay { 44 } else { 41 });
    }
}

#[test]
fn worthy_cause_pays_buyback_separately_and_returns_only_on_resolution() {
    use crate::game::artifacts::entry::{EntryRule, GraveyardExileScope};
    use crate::game::artifacts::instruction::CounterTargetDestination;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
    use crate::game::artifacts::recipient::RecipientRef;
    use crate::game::artifacts::ControllerRelation;

    const WORTHY: &str = "b24063f7-157f-47c0-919a-33856d53b902";
    const REST: &str = "46000000-0000-0000-0000-000000000096";
    let make = |plains: usize, replacement: bool| {
        let mut worthy = card(WORTHY, "Worthy Cause", CardType::Instant, ManaColor::White);
        worthy.abilities[0].id = format!("{WORTHY}:spell:front");
        worthy.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Sacrifice {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            ..CostSpec::default()
        });
        worthy.abilities[0].instructions = vec![Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Toughness,
            }),
            recipient: RecipientRef::Controller,
        }];
        let mut buyback = worthy.abilities[0].clone();
        buyback.id = format!("{WORTHY}:static:front:n1");
        buyback.instructions.clear();
        buyback.costs = None;
        buyback.kind = AbilityKind::CastPermission {
            permission: CastPermission::Buyback { mana: fixed_cost(2), additional_costs: vec![] },
        };
        worthy.abilities.push(buyback);

        let mut answer = card(COUNTERSPELL, "Counter fixture", CardType::Instant, ManaColor::Blue);
        answer.mana_cost = Some(fixed_cost(0));
        answer.abilities[0].targets = vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
        answer.abilities[0].instructions = vec![Operation::CounterStackTarget {
            target: 0, destination: CounterTargetDestination::Graveyard,
        }];

        let mut creature = card(ELVES, "Sacrifice fixture", CardType::Creature, ManaColor::Green);
        creature.toughness = Some(4);
        let mut rest = card(REST, "Graveyard replacement", CardType::Enchantment, ManaColor::White);
        let mut effect = rest.abilities[0].clone();
        effect.id = format!("{REST}:replacement");
        effect.kind = AbilityKind::Entry {
            rule: EntryRule::GraveyardExileReplacement { scope: GraveyardExileScope::InstantOrSorceryCard },
        };
        rest.abilities.push(effect);
        let mut cards = vec![
            fixture_card(WORTHY, A, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(COUNTERSPELL, B, Zone::Hand),
        ];
        cards.extend((0..plains).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
        if replacement {
            cards.push(fixture_card(REST, B, Zone::Battlefield));
        }
        v6_game(vec![worthy, answer, creature, rest, card(PLAINS, "Plains", CardType::Land, ManaColor::White)], cards)
    };

    let option = || choice(declaration::BUYBACK_SLOT, vec![ChoiceValue::Option { id: "pay".into() }]);
    let cast = |source| move |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
    let insufficient = make(1, false);
    let source = stable_object(&insufficient, WORTHY);
    let initial = decision(&insufficient, A);
    let offer = initial.offers.iter().find(|offer| cast(source)(&offer.action)).unwrap();
    assert!(!offer.choices.iter().any(|slot| slot.id == declaration::BUYBACK_SLOT));

    for (buyback_paid, countered, replacement, final_zone) in [
        (false, false, false, Zone::Graveyard),
        (true, false, false, Zone::Hand),
        (true, true, false, Zone::Graveyard),
        (false, false, true, Zone::Exile),
        (true, false, true, Zone::Hand),
        (true, true, true, Zone::Exile),
    ] {
        let mut game = make(3, replacement);
        let source = stable_object(&game, WORTHY);
        let creature = stable_object(&game, ELVES);
        let sacrifice = choice(&object_payment::slot_name(CostSlotId(0)), vec![ChoiceValue::CostObject { object: creature }]);
        let issued = decision(&game, A);
        let offer = issued.offers.iter().find(|offer| cast(source)(&offer.action)).unwrap();
        assert_eq!(current_quote(&game, A, offer, vec![sacrifice.clone()]).unwrap().price.unwrap().generic, 0);
        assert_eq!(current_quote(&game, A, offer, vec![sacrifice.clone(), option()]).unwrap().price.unwrap().generic, 2);
        let incomplete = command(&game, A, cast(source), vec![option()]);
        let before = snapshot(&game);
        assert!(game.submit(&incomplete).is_err());
        assert_eq!(snapshot(&game), before);
        let mut choices = vec![sacrifice];
        choices.extend(buyback_paid.then(option));
        let announced = command(&game, A, cast(source), choices);
        let transition = game.submit(&announced).unwrap();
        let expected = if buyback_paid { Zone::Hand } else { Zone::Graveyard };
        assert!(transition.events.iter().any(|event| matches!(event.kind,
            EventKind::SpellCast { default_destination: Some(zone), spent, .. }
                if zone == expected && spent == [if buyback_paid { 3 } else { 1 }, 0, 0, 0, 0, 0]
        )));
        assert_eq!(game.state.card(creature.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(game.state.player(A).unwrap().life, 40);
        let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(paid.default_destination, Some(expected));
        assert_eq!(paid.objects.len(), 1);
        assert_eq!(paid.objects[0].object, creature);
        let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
        let mut forged = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
        forged.state.scheduler.stack[0].paid_cost.as_mut().unwrap().default_destination =
            Some(if buyback_paid { Zone::Graveyard } else { Zone::Hand });
        assert!(Game::restore(forged.catalog.clone(), forged.snapshot()).is_err());

        let settle = |game: &mut Game| {
            let mut transcript = pass(game, A).events;
            if countered {
                let stack = crate::game::scheduler::stack(&game.state)[0].id;
                let answer = stable_object(game, COUNTERSPELL);
                let reply = command(game, B, cast(answer), vec![target(Target::Stack { stack })]);
                transcript.extend(game.submit(&reply).unwrap().events);
                transcript.extend(pass(game, B).events);
                transcript.extend(pass(game, A).events);
            } else {
                transcript.extend(pass(game, B).events);
            }
            transcript
        };
        assert_eq!(settle(&mut game), settle(&mut restored));
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        let arrived = game.state.card(source.id).unwrap();
        assert_eq!(arrived.zone, final_zone);
        assert_eq!(arrived.owner, A);
        assert_ne!(arrived.reference(), source);
        assert_eq!(game.state.player(A).unwrap().life, if countered { 40 } else { 44 });
    }
}

#[test]
fn nonmana_buyback_quotes_exact_objects_and_restores_paid_destination() {
    use crate::game::artifacts::cast_permissions::BuybackAdditionalCost as Additional;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
    let sacrifice = Additional::Selected {
        term: SelectedCost::sacrifice(1, SourceRelation::Another, Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], ..ObjectPredicate::default()
        })),
    };
    let discard = Additional::Selected { term: SelectedCost {
        operation: SelectedOperation::Discard, access: PayerAccess::OwnHand,
        source_relation: SourceRelation::Another, count: 2, predicate: None,
    }};
    for (additional, payment_refs, life, random) in [
        (vec![sacrifice], vec![PLAINS], 0, false),
        (vec![discard], vec![ELVES, ISAMARU], 0, false),
        (vec![Additional::LifePayment { amount: 4 }], vec![], 4, false),
        (vec![Additional::LifePayment { amount: 3 }, Additional::RandomDiscard { count: 1 }], vec![], 3, true),
    ] {
        for use_buyback in [false, true] {
            let mut spell = card(BOLT, "Buyback fixture", CardType::Instant, ManaColor::White);
            spell.mana_cost = Some(fixed_cost(0));
            spell.abilities[0].id = format!("{BOLT}:spell:front");
            spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
            let mut permission = spell.abilities[0].clone();
            permission.id = format!("{BOLT}:static:front:n1");
            permission.instructions.clear();
            permission.kind = AbilityKind::CastPermission {
                permission: CastPermission::Buyback { mana: fixed_cost(0), additional_costs: additional.clone() },
            };
            spell.abilities.push(permission);
            let mut game = v6_game(vec![spell, card(ELVES, "Hand one", CardType::Creature, ManaColor::Green),
                card(ISAMARU, "Hand two", CardType::Creature, ManaColor::White),
                card(PLAINS, "Plains", CardType::Land, ManaColor::White)], vec![
                    fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Hand),
                    fixture_card(ISAMARU, A, Zone::Hand), fixture_card(PLAINS, A, Zone::Battlefield),
                ]);
            let source = stable_object(&game, BOLT);
            let objects: Vec<_> = payment_refs.iter().map(|id| stable_object(&game, id)).collect();
            let cast = |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
            let buyback = choice(declaration::BUYBACK_SLOT, vec![ChoiceValue::Option { id: "pay".into() }]);
            let object_slot = object_payment::slot_name(CostSlotId(0));
            let offered = decision(&game, A);
            let offer = offered.offers.iter().find(|offer| cast(&offer.action)).unwrap();
            assert!(offer.choices.iter().any(|slot| slot.id == declaration::BUYBACK_SLOT));
            if !objects.is_empty() {
                let quote = current_quote(&game, A, offer, vec![buyback.clone()]).unwrap();
                assert!(!quote.can_finish && quote.next.iter().any(|slot| slot.id == object_slot));
                let before = snapshot(&game);
                let missing = command(&game, A, cast, vec![buyback.clone()]);
                assert!(game.submit(&missing).is_err());
                assert_eq!(snapshot(&game), before);
            }
            let mut choices = Vec::new();
            if use_buyback {
                choices.push(buyback);
                if !objects.is_empty() {
                    choices.push(choice(&object_slot, objects.iter().map(|&object| ChoiceValue::CostObject { object }).collect()));
                }
            }
            let announce = command(&game, A, cast, choices);
            game.submit(&announce).unwrap();
            let expected = if use_buyback { Zone::Hand } else { Zone::Graveyard };
            let entry = &game.state.scheduler.stack[0];
            let paid = entry.paid_cost.as_ref().unwrap();
            assert_eq!(paid.default_destination, Some(expected));
            assert_eq!(paid.objects.len(), if use_buyback { objects.len() } else { 0 });
            assert_eq!(game.state.player(A).unwrap().life, 40 - if use_buyback { life } else { 0 });
            if random {
                let discarded = [ELVES, ISAMARU].into_iter().filter(|id|
                    game.state.object(stable_object(&game, id)).unwrap().zone == Zone::Graveyard).count();
                assert_eq!(discarded, usize::from(use_buyback));
            }
            let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
            if use_buyback && life > 0 {
                let mut forged = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
                forged.state.scheduler.stack[0].paid_cost.as_mut().unwrap().activation_price = None;
                assert!(Game::restore(forged.catalog.clone(), forged.snapshot()).is_err());
            }
            if use_buyback && !objects.is_empty() {
                let mut forged = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
                forged.state.scheduler.stack[0].paid_cost.as_mut().unwrap().objects.clear();
                assert!(Game::restore(forged.catalog.clone(), forged.snapshot()).is_err());
            }
            pass(&mut game, A);
            pass(&mut game, B);
            pass(&mut restored, A);
            pass(&mut restored, B);
            assert_eq!(snapshot(&game), snapshot(&restored));
            assert_eq!(game.state.card(source.id).unwrap().zone, expected);
        }
    }
}

#[test]
fn mana_buyback_on_a_permanent_does_not_change_its_resolving_destination() {
    let mut creature = card(ELVES, "Permanent Buyback fixture", CardType::Creature, ManaColor::White);
    creature.mana_cost = Some(fixed_cost(0));
    creature.abilities[0].id = format!("{ELVES}:spell:front");
    let mut permission = creature.abilities[0].clone();
    permission.id = format!("{ELVES}:static:front:n1");
    permission.kind = AbilityKind::CastPermission {
        permission: CastPermission::Buyback { mana: fixed_cost(1), additional_costs: vec![] },
    };
    creature.abilities.push(permission);
    let mut game = v6_game(vec![creature, card(PLAINS, "Plains", CardType::Land, ManaColor::White)], vec![
        fixture_card(ELVES, A, Zone::Hand), fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let source = stable_object(&game, ELVES);
    let cast = |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
    let pay = choice(declaration::BUYBACK_SLOT, vec![ChoiceValue::Option { id: "pay".into() }]);
    let announce = command(&game, A, cast, vec![pay]);
    let events = game.submit(&announce).unwrap().events;
    assert!(events.iter().any(|event| matches!(event.kind,
        EventKind::SpellCast { default_destination: Some(Zone::Battlefield), spent, .. }
            if spent.into_iter().sum::<u32>() == 1)));
    let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.card(source.id).unwrap().zone, Zone::Battlefield);
}

#[test]
fn spell_burst_quotes_announced_x_and_buyback_and_goes_to_graveyard_if_targets_fail() {
    use crate::game::artifacts::instruction::CounterTargetDestination;
    use crate::game::artifacts::object_predicate::TargetPredicateFilter;
    const BURST: &str = "141d9b88-5326-4e3d-8f16-5293246fab88";
    let mut burst = card(BURST, "Spell Burst", CardType::Instant, ManaColor::Blue);
    burst.abilities[0].id = format!("{BURST}:spell:front");
    burst.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX),
            ..ObjectPredicate::default()
        }),
    }];
    burst.abilities[0].costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
    let counter = Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard };
    burst.abilities[0].instructions = vec![counter.clone()];
    let mut buyback = burst.abilities[0].clone();
    buyback.id = format!("{BURST}:static:front:n1");
    buyback.instructions.clear();
    buyback.targets.clear();
    buyback.costs = None;
    buyback.kind = AbilityKind::CastPermission {
        permission: CastPermission::Buyback { mana: fixed_cost(3), additional_costs: vec![] },
    };
    burst.abilities.push(buyback);
    let mut threat = card(BOLT, "One mana threat", CardType::Instant, ManaColor::Red);
    threat.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut answer = card(COUNTERSPELL, "Counter fixture", CardType::Instant, ManaColor::Blue);
    answer.mana_cost = Some(fixed_cost(0));
    answer.abilities[0].targets = vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
    answer.abilities[0].instructions = vec![counter];
    let cast = |source| move |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
    let mut cards = vec![
        fixture_card(BURST, A, Zone::Hand),
        fixture_card(COUNTERSPELL, B, Zone::Hand),
        fixture_card(BOLT, B, Zone::Hand),
        fixture_card(MOUNTAIN, B, Zone::Battlefield),
    ];
    cards.extend((0..5).map(|_| fixture_card(PLAINS, A, Zone::Battlefield)));
    let mut initial = v6_game(vec![burst, threat, answer,
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], cards);
    let source = stable_object(&initial, BURST);
    let threat = stable_object(&initial, BOLT);
    let answer = stable_object(&initial, COUNTERSPELL);
    pass(&mut initial, A);
    let first = command(&initial, B, cast(threat), vec![]);
    initial.submit(&first).unwrap();
    pass(&mut initial, B);
    let threatened = crate::game::scheduler::stack(&initial.state)[0].id;
    let choices = |value| vec![
        choice("x", vec![ChoiceValue::Number { value }]),
        choice(declaration::BUYBACK_SLOT, vec![ChoiceValue::Option { id: "pay".into() }]),
        target(Target::Stack { stack: threatened }),
    ];
    let bad = command(&initial, A, cast(source), choices(2));
    let before = snapshot(&initial);
    assert!(initial.submit(&bad).is_err());
    assert_eq!(snapshot(&initial), before);
    let issued = decision(&initial, A);
    let offer = issued.offers.iter().find(|offer| cast(source)(&offer.action)).unwrap();
    assert_eq!(current_quote(&initial, A, offer, choices(1)).unwrap().price.unwrap().generic, 4);
    let paid = command(&initial, A, cast(source), choices(1));
    initial.submit(&paid).unwrap();

    let mut resolved = Game::restore(initial.catalog.clone(), initial.snapshot()).unwrap();
    pass(&mut resolved, A);
    pass(&mut resolved, B);
    assert_eq!(resolved.state.card(source.id).unwrap().zone, Zone::Hand);
    assert_eq!(resolved.state.card(threat.id).unwrap().zone, Zone::Graveyard);

    pass(&mut initial, A);
    let reply = command(&initial, B, cast(answer), vec![target(Target::Stack { stack: threatened })]);
    initial.submit(&reply).unwrap();
    pass(&mut initial, B);
    pass(&mut initial, A);
    assert_eq!(crate::game::scheduler::stack(&initial.state).len(), 1);
    pass(&mut initial, A);
    pass(&mut initial, B);
    assert_eq!(initial.state.card(source.id).unwrap().zone, Zone::Graveyard);
    assert!(crate::game::scheduler::stack(&initial.state).is_empty());
}

#[test]
fn paid_x_creature_power_bound_filters_offers_and_rechecks_after_a_response() {
    use crate::game::artifacts::object_predicate::TargetPredicateFilter;
    use crate::game::artifacts::{CounterKind, fixture_catalog_v6};
    let mut destroy = card(BOLT, "Printed X power bound", CardType::Instant, ManaColor::Blue);
    destroy.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    destroy.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Creature],
        target_predicate: Some(TargetPredicateFilter::PowerAtMostAnnouncedX),
        ..Default::default()
    }}];
    destroy.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
    let mut unpriced = destroy.clone();
    unpriced.abilities[0].costs = None;
    assert!(fixture_catalog_v6(vec![unpriced]).is_err());
    let mut wrong_effect = destroy.clone();
    wrong_effect.abilities[0].instructions = vec![Operation::TapTarget { target: 0 }];
    assert!(fixture_catalog_v6(vec![wrong_effect]).is_err());

    let mut pump = card(COUNTERSPELL, "Power response", CardType::Instant, ManaColor::Blue);
    pump.mana_cost = Some(fixed_cost(0));
    pump.abilities[0].targets = vec![TargetRequirement::Creature];
    pump.abilities[0].instructions = vec![Operation::AddCounters {
        target: 0, kind: CounterKind::PlusOnePlusOne, count: 1,
    }];
    let mut large = card(ISAMARU, "Power three", CardType::Creature, ManaColor::White);
    large.power = Some(3);
    let mut initial = v6_game(vec![
        destroy, pump, large, card(ELVES, "Power two", CardType::Creature, ManaColor::Green),
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(ELVES, B, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
        fixture_card(COUNTERSPELL, B, Zone::Hand),
        fixture_card(PLAINS, A, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    let target_card = stable_object(&initial, ELVES);
    let large = stable_object(&initial, ISAMARU);
    let source = stable_object(&initial, BOLT);
    let cast = |object| move |action: &Action|
        matches!(action, Action::Cast { source, .. } if *source == object);
    let x = |value| choice("x", vec![ChoiceValue::Number { value }]);
    let issued = decision(&initial, A);
    let offer = issued.offers.iter().find(|offer| cast(source)(&offer.action)).unwrap();
    let targets = &offer.choices.iter().find(|slot| slot.id == "target_0").unwrap().options;
    assert!(targets.contains(&ChoiceValue::Target { target: Target::Object { object: target_card } }));
    assert!(!targets.contains(&ChoiceValue::Target { target: Target::Object { object: large } }));
    let below = command(&initial, A, cast(source), vec![x(1), target(Target::Object { object: target_card })]);
    let before = snapshot(&initial);
    assert!(initial.submit(&below).is_err());
    assert_eq!(snapshot(&initial), before);
    let sufficient = command(&initial, A, cast(source), vec![x(2), target(Target::Object { object: target_card })]);
    initial.submit(&sufficient).unwrap();

    let mut resolves = Game::restore(initial.catalog.clone(), initial.snapshot()).unwrap();
    pass(&mut resolves, A);
    pass(&mut resolves, B);
    assert_eq!(resolves.state.card(target_card.id).unwrap().zone, Zone::Graveyard);

    pass(&mut initial, A);
    let pump = stable_object(&initial, COUNTERSPELL);
    let response = command(&initial, B, cast(pump), vec![target(Target::Object { object: target_card })]);
    initial.submit(&response).unwrap();
    pass(&mut initial, B);
    pass(&mut initial, A);
    let mut restored = Game::restore(initial.catalog.clone(), initial.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut initial, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(snapshot(&initial), snapshot(&restored));
    assert_eq!(initial.state.card(target_card.id).unwrap().zone, Zone::Battlefield);
    assert!(crate::game::scheduler::stack(&initial.state).is_empty());
}

#[test]
fn paid_x_damage_opens_scry_at_four_and_replays_the_private_reply() {
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::{LibraryInstruction, fixture_catalog_v6};
    let mut spell = card(BOLT, "Paid X damage and scry", CardType::Instant, ManaColor::Red);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0, 0, 0, 2, 0, 0] });
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![
        Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
        Operation::Conditional {
            condition: EffectCondition::AnnouncedXAtLeast { minimum: 4 },
            then_body: vec![Operation::Library { instruction: LibraryInstruction::Scry { count: 2 } }],
            else_body: vec![],
        },
    ];
    let mut wrong_threshold = spell.clone();
    let Operation::Conditional { condition, .. } = &mut wrong_threshold.abilities[0].instructions[1] else {
        unreachable!();
    };
    *condition = EffectCondition::AnnouncedXAtLeast { minimum: 3 };
    assert!(fixture_catalog_v6(vec![wrong_threshold]).is_err());

    let mut creature = card(ELVES, "Scry damage target", CardType::Creature, ManaColor::Green);
    creature.toughness = Some(8);
    let mut cards = vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Library), fixture_card(PLAINS, A, Zone::Library),
    ];
    cards.extend((0..6).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let initial = v6_game(vec![
        spell, creature, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(PLAINS, "Plains", CardType::Land, ManaColor::White),
    ], cards);
    let source = stable_object(&initial, BOLT);
    let subject = stable_object(&initial, ELVES);
    for announced_x in [3, 4] {
        let mut game = Game::restore(initial.catalog.clone(), initial.snapshot()).unwrap();
        let cast = command(&game, A,
            |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![
                choice("x", vec![ChoiceValue::Number { value: announced_x }]),
                target(Target::Object { object: subject }),
            ],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.object(subject).unwrap().marked_damage, announced_x);
        if announced_x == 3 {
            assert!(crate::game::scheduler::stack(&game.state).is_empty());
            continue;
        }
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let current = decision(&game, A);
        let offer = current.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let top = offer.choices.iter().find(|slot| slot.id == "scry_top").unwrap();
        assert_eq!(top.options.len(), 2);
        let reply = command(&game, A, |action| *action == Action::Choose, vec![
            choice("scry_top", top.options.clone()),
            choice("scry_bottom", vec![]),
        ]);
        let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
        let resolved = game.submit(&reply).unwrap();
        assert_eq!(resolved.events, restored.submit(&reply).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert!(resolved.events.iter().any(|event| matches!(event.kind,
            EventKind::LibraryAction {
                actor: A, owner: A, action: events::LibraryActionKind::Scry { requested: 2, looked: 2, bottom: 0 },
            }
        )));
    }
}

#[test]
fn stack_x_counter_matches_the_target_spells_own_announced_x() {
    use crate::game::artifacts::object_predicate::TargetPredicateFilter;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let mut burn = card(BOLT, "Variable spell", CardType::Instant, ManaColor::Red);
    burn.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    burn.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    burn.abilities[0].instructions = vec![Operation::DamageAmount {
        amount:AmountExpr::Captured(BoundAmountRef::AnnouncedX), target:0
    }];
    let mut answer = card(COUNTERSPELL, "Exact answer", CardType::Instant, ManaColor::Blue);
    answer.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    answer.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self:true, predicate:Some(ObjectPredicate { zones:vec![Zone::Stack],
            target_predicate:Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX), ..Default::default() }),
    }];
    answer.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target:0, destination:crate::game::artifacts::instruction::CounterTargetDestination::Graveyard
    }];
    let mut game = v6_game(vec![burn,answer,card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
        card(PLAINS,"Island",CardType::Land,ManaColor::Blue)],vec![
        fixture_card(BOLT,A,Zone::Hand),fixture_card(COUNTERSPELL,B,Zone::Hand),
        fixture_card(MOUNTAIN,A,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Battlefield),
        fixture_card(PLAINS,B,Zone::Battlefield),fixture_card(PLAINS,B,Zone::Battlefield),
        fixture_card(PLAINS,B,Zone::Battlefield),
    ]);
    let cast = |a:&Action| matches!(a,Action::Cast { .. });
    let x = |value| choice("x",vec![ChoiceValue::Number { value }]);
    let first = command(&game,A,cast,vec![x(1),target(Target::Player { seat:B })]);
    game.submit(&first).unwrap();
    pass(&mut game,A);
    let stack = crate::game::scheduler::stack(&game.state)[0].id;
    let bad = command(&game,B,cast,vec![x(1),target(Target::Stack { stack })]);
    let before = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game),before);
    let good = command(&game,B,cast,vec![x(2),target(Target::Stack { stack })]);
    game.submit(&good).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut restored,B);
    pass(&mut restored,A);
    assert!(crate::game::scheduler::stack(&restored.state).is_empty());
    assert_eq!(restored.state.player(B).unwrap().life,40);
}

#[test]
fn controlled_subtype_spell_tax_counts_only_the_providers_current_recipient() {
    let mut watcher = card(CLAW, "Controlled subtype price source", CardType::Creature, ManaColor::Blue);
    let mut rule = watcher.abilities[0].clone();
    rule.id = format!("{CLAW}:static");
    rule.kind = AbilityKind::CastCost { modifier: CastCostModifier {
        rule: None,
        predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
        generic_reduction: 0, generic_increase: 2,
        affected_controller: AffectedSpellController::Opponents,
        quantity: None, applies_to_self: false, condition: None,
        target_condition: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: crate::game::artifacts::ControllerRelation::ContextController,
            subtypes_all: vec!["merfolk".into()], ..Default::default()
        }),
    }};
    watcher.abilities.push(rule);
    let mut merfolk = card(ISAMARU, "Merfolk", CardType::Creature, ManaColor::Blue);
    merfolk.subtypes = vec!["merfolk".into()];
    let mut spell = card(BOLT, "Targeted spell", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
    let mut board = vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(CLAW, B, Zone::Battlefield),
        fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield),
    ];
    board.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let mut game = v6_game(vec![watcher, merfolk, spell,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], board);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let mut opposed = None;
    for card in game.state.battlefield().filter(|card| card.definition == ISAMARU || card.definition == CLAW) {
        let selection = vec![target(Target::Object { object: card.reference() })];
        let quote = current_quote(&game, A, &offer, selection.clone()).unwrap().price.unwrap();
        let taxed = card.definition == ISAMARU && card.controller == B;
        assert_eq!(quote.generic, if taxed { 2 } else { 0 });
        if taxed { opposed = Some(selection); }
    }
    let order = command(&game, A, cast, opposed.unwrap());
    game.submit(&order).unwrap();
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.mana_spent[ManaColor::Red.index()], 3);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn counted_target_discount_quotes_the_chosen_set_and_preserves_the_paid_receipt() {
    use crate::game::artifacts::action_targets::{CastPriceRule, TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::recipient::RegenerationPolicy;

    let mut reducer = card(CLAW, "Distinct creature reduction", CardType::Creature, ManaColor::Blue);
    let mut rule = reducer.abilities[0].clone();
    rule.id = format!("{CLAW}:static");
    rule.kind = AbilityKind::CastCost { modifier: CastCostModifier {
        rule: Some(CastPriceRule::DistinctTargets { creatures_only: true }),
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack], types_any: vec![CardType::Instant, CardType::Sorcery],
            ..Default::default()
        },
        generic_reduction: 1, generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController,
        quantity: None, applies_to_self: false, condition: None, target_condition: None,
    }};
    reducer.abilities.push(rule);
    let mut spell = card(BOLT, "Group spell", CardType::Instant, ManaColor::Red);
    spell.mana_cost.as_mut().unwrap().generic = 5;
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2),
    )];
    spell.abilities[0].instructions = vec![Operation::DestroyTargets {
        targets: vec![], regeneration: RegenerationPolicy::Allowed, announced_target_count: true,
    }];
    let mut board = vec![
        fixture_card(CLAW, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
        fixture_card(ISAMARU, B, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield),
    ];
    board.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let mut game = v6_game(vec![reducer, spell,
        card(ISAMARU, "Other creature", CardType::Creature, ManaColor::White),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], board);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let lane = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    let chosen = lane.options.iter().filter(|value| matches!(value, ChoiceValue::Target {
        target: Target::Object { object },
    } if game.state.object(*object).is_ok_and(|card| card.controller == B)))
        .cloned().collect::<Vec<_>>();
    assert_eq!(chosen.len(), 2);
    let missing = command(&game, A, cast, vec![choice("target_group_0", vec![chosen[0].clone()])]);
    let duplicate = command(&game, A, cast, vec![choice("target_group_0", vec![chosen[0].clone(); 2])]);
    let before = snapshot(&game);
    for invalid in [missing, duplicate] {
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let selected = vec![choice("target_group_0", chosen)];
    let quote = current_quote(&game, A, &offer, selected.clone()).unwrap();
    assert!(quote.can_finish);
    let price = quote.price.unwrap();
    assert_eq!((price.generic, price.colored[ManaColor::Red.index()]), (3, 1));
    let order = command(&game, A, cast, selected);
    game.submit(&order).unwrap();
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.target_groups[0].count, 2);
    assert_eq!(receipt.mana_spent[ManaColor::Red.index()], 4);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.objects_in(B, Zone::Graveyard).len(), 2);
}

#[test]
fn self_colored_target_reduction_prices_only_the_instant_or_sorcery_occurrence() {
    use crate::game::artifacts::action_targets::CastPriceRule;
    use crate::game::artifacts::instruction::CounterTargetDestination;

    for instant in [true, false] {
        let mut first = card(BOLT, "Target spell", if instant { CardType::Instant } else { CardType::Creature }, ManaColor::Red);
        if instant {
            first.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut counter = card(COUNTERSPELL, "Colored price counter", CardType::Instant, ManaColor::Blue);
        counter.mana_cost = Some(ManaCost { generic: 1, colored: [0, 2, 0, 0, 0, 0] });
        counter.abilities[0].targets = vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
        counter.abilities[0].instructions = vec![Operation::CounterStackTarget {
            target: 0, destination: CounterTargetDestination::Graveyard,
        }];
        let mut rule = counter.abilities[0].clone();
        rule.id = format!("{COUNTERSPELL}:static");
        rule.targets.clear();
        rule.instructions.clear();
        rule.kind = AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::InstantOrSorceryTargetColors { reduction: [0, 1, 0, 0, 0] }),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
            generic_reduction: 1, generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None, applies_to_self: true, condition: None, target_condition: None,
        }};
        counter.abilities.push(rule);
        let mut game = v6_game(vec![first, counter,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
        ], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield),
        ]);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let order = command(&game, A, cast, vec![]);
        game.submit(&order).unwrap();
        pass(&mut game, A);
        let offer = decision(&game, B).offers.into_iter().find(|offer| cast(&offer.action));
        assert_eq!(offer.is_some(), instant);
        let Some(offer) = offer else { continue };
        let original = crate::game::scheduler::stack(&game.state)[0].id;
        let selected = vec![target(Target::Stack { stack: original })];
        let price = current_quote(&game, B, &offer, selected.clone()).unwrap().price.unwrap();
        assert_eq!((price.generic, price.colored[ManaColor::Blue.index()]), (0, 1));
        let order = command(&game, B, cast, selected);
        game.submit(&order).unwrap();
        let stack = crate::game::scheduler::stack(&game.state);
        assert_eq!(stack[1].paid_cost.as_ref().unwrap().mana_spent[ManaColor::Blue.index()], 1);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, B);
        pass(&mut restored, A);
        assert!(crate::game::scheduler::stack(&restored.state).is_empty());
    }
}

#[test]
fn spell_counter_price_rejects_foreign_creature_and_restores_committed_counter() {
    let mut spell = card(BOLT, "Additional price", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::Draw { amount: 2 }];
    let spec = CostSpec {
        objects: vec![ObjectCost::CounterPlacement {
            amount: 1,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
            },
        }],
        ..Default::default()
    };
    assert!(spec.validate_for_activation().is_err());
    spell.abilities[0].costs = Some(spec);
    let mut game = v6_game(vec![spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(ELVES, "Creature", CardType::Creature, ManaColor::Green)], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield), fixture_card(ELVES, B, Zone::Battlefield),
        ]);
    let pick = |seat| game.state.cards().find(|c| c.controller == seat && c.definition == ELVES)
        .unwrap().reference();
    let (own, other) = (pick(A), pick(B));
    let order = |game:&Game, object| command(game, A, |a| matches!(a, Action::Cast { .. }),
        vec![choice("cost_0", vec![ChoiceValue::CostObject { object }])]);
    let before = snapshot(&game);
    let invalid = order(&game, other);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let valid = order(&game, own);
    game.submit(&valid).unwrap();
    assert_eq!(game.state.object(own).unwrap().counters.get("-1/-1"), Some(&1));
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn discount_requires_the_actual_creature_target_and_preserves_payment() {
    let mut creature = card(CLAW, "Price source", CardType::Creature, ManaColor::Green);
    let mut ability = creature.abilities[0].clone();
    ability.id = format!("{CLAW}:reduce");
    ability.kind = AbilityKind::CastCost { modifier: CastCostModifier {
        rule: None, predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
        generic_reduction: 2, generic_increase: 0, affected_controller: AffectedSpellController::SourceController,
        quantity: None, applies_to_self: false, condition: None,
        target_condition: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
        }),
    } };
    creature.abilities.push(ability);
    let mut spell = card(BOLT, "Targeted", CardType::Instant, ManaColor::Red);
    spell.mana_cost.as_mut().unwrap().generic = 2;
    spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    spell.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];
    let mut game = v6_game(vec![creature, spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(CLAW, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
    let cast = |a: &Action| matches!(a, Action::Cast { .. });
    let before = snapshot(&game);
    let wrong = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), before);
    let object = stable_object(&game, CLAW);
    let right = command(&game, A, cast, vec![target(Target::Object { object })]);
    game.submit(&right).unwrap();
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}


#[test]
fn bolt_bend_changes_spell_and_ability_targets_without_changing_their_announcements() {
    use crate::game::artifacts::fixture_ability;
    use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
    use crate::game::artifacts::quantity::{EffectiveStat, NumericComparison, PublicCondition};
    use crate::game::scheduler::{self, SchedulerEvent};

    const BEND: &str = "c20a96f7-aa5a-4c15-b8b1-806685c99b27";
    let requirement = TargetRequirement::StackSpellOrAbility {
        exclude_self: false,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::SingleTarget)),
            ..Default::default()
        }),
    };
    let old = Target::Player { seat: B };
    let new = Target::Player { seat: A };
    for as_ability in [false, true] {
        let mut bend = card(BEND, "Bolt Bend", CardType::Instant, ManaColor::Red);
        bend.mana_cost.as_mut().unwrap().generic = 3;
        bend.abilities[0].targets = vec![requirement.clone()];
        bend.abilities[0].instructions = vec![Operation::ChangeSingleStackTarget];
        bend.abilities.push(fixture_ability(
            format!("{BEND}:reduction"),
            AbilityKind::CastCost { modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                generic_reduction: 3, generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, applies_to_self: true, target_condition: None,
                condition: Some(PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power, comparison: NumericComparison::AtLeast,
                    value: 4, exclude_source: false,
                }),
            }},
            vec![], vec![],
        ));
        let mut creature = card(ELVES, "Power witness", CardType::Creature, ManaColor::Green);
        creature.power = Some(4);
        let mut origin = card(BOLT, "Lightning Bolt", CardType::Instant, ManaColor::Red);
        origin.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        origin.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
        if as_ability {
            origin = card(STONE, "Targeted damage source", CardType::Artifact, ManaColor::Colorless);
            let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
            activation.cost.mana = fixed_cost(0);
            activation.result = ActivationResult::Stack;
            origin.abilities.push(fixture_ability(
                format!("{STONE}:damage"), AbilityKind::Activated { activation },
                vec![TargetRequirement::AnyTarget], vec![Operation::Damage { target: 0, amount: 3 }],
            ));
        }
        let origin_id = origin.id.clone();
        let mut game = v6_game(
            vec![bend, origin, creature, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
            vec![
                fixture_card(BEND, A, Zone::Hand),
                fixture_card(&origin_id, A, if as_ability { Zone::Battlefield } else { Zone::Hand }),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let origin_source = stable_object(&game, &origin_id);
        let mountains: Vec<_> = game.state.cards().filter(|obj| obj.definition == MOUNTAIN)
            .map(|obj| obj.reference()).collect();
        for mountain in mountains.into_iter().take(if as_ability { 1 } else { 2 }) {
            let pay = command(&game, A, |action| matches!(action,
                Action::Activate { source, .. } if *source == mountain), vec![]);
            game.submit(&pay).unwrap();
        }
        let declare = command(&game, A, |action| match action {
            Action::Cast { source, .. } => !as_ability && *source == origin_source,
            Action::Activate { source, .. } => as_ability && *source == origin_source,
            _ => false,
        }, vec![target(old)]);
        game.submit(&declare).unwrap();
        let original = scheduler::stack(&game.state)[0].id;
        let bend_source = stable_object(&game, BEND);
        let cast = command(&game, A, |action| matches!(action,
            Action::Cast { source, .. } if *source == bend_source),
            vec![target(Target::Stack { stack: original })]);
        let cast_result = game.submit(&cast).unwrap();
        assert!(cast_result.events.iter().any(|row| matches!(&row.kind,
            EventKind::SpellCast { ability, spent: [0, 0, 0, 1, 0, 0], .. } if ability.starts_with(BEND))));
        pass(&mut game, A);
        pass(&mut game, B);

        let view = decision(&game, A);
        let offer = view.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        assert_eq!(offer.choices[0].min, 1);
        assert!(offer.choices[0].options.contains(&ChoiceValue::Target { target: new }));
        assert!(!offer.choices[0].options.contains(&ChoiceValue::Target { target: old }));
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let wrong = command(&game, A, |action| *action == Action::Choose,
            vec![choice("change_spell_target", vec![ChoiceValue::Target { target: old }])]);
        let before = snapshot(&game);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(snapshot(&game), before);
        let reply = command(&game, A, |action| *action == Action::Choose,
            vec![choice("change_spell_target", vec![ChoiceValue::Target { target: new }])]);
        let changed = game.submit(&reply).unwrap();
        assert!(changed.events.iter().any(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::StackSingleTargetChanged {
                stack, previous, replacement, ..
            }) if stack == original && previous == old && replacement == new)));
        assert_eq!(scheduler::stack(&game.state)[0].object.targets, [new]);
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let mut forged = game.state.clone();
        forged.scheduler.stack[0].object.targets = vec![old];
        assert!(Game::restore(Arc::clone(&game.catalog), forged.snapshot(game.catalog.fingerprint())).is_err());
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(A).unwrap().life, 37);
        assert_eq!(game.state.player(B).unwrap().life, 40);
    }
}

#[test]
fn selected_single_modal_retarget_replays_its_announced_stack_target() {
    use crate::game::artifacts::ModeDefinition;
    use crate::game::artifacts::cost::ModeId;
    use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
    use crate::game::scheduler::{self, SchedulerEvent};

    const REACTION: &str = "e9456318-bee5-4e77-8455-5dce413ca821";
    let requirement = TargetRequirement::StackSpellOrAbility {
        exclude_self: false,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::SingleTarget)),
            ..Default::default()
        }),
    };
    let mut reaction = card(REACTION, "Modal reaction fixture", CardType::Instant, ManaColor::Red);
    reaction.abilities[0].modes = vec![
        ModeDefinition {
            id: ModeId(0), targets: vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact], ..Default::default()
            }}],
            instructions: vec![Operation::Destroy { target: 0 }],
            target_groups: vec![], distinct_this_turn: false,
        },
        ModeDefinition {
            id: ModeId(1), targets: vec![requirement],
            instructions: vec![Operation::ChangeSingleStackTarget],
            target_groups: vec![], distinct_this_turn: false,
        }
    ];
    let mut ambiguous = reaction.clone();
    ambiguous.abilities[0].modes[0].targets = vec![TargetRequirement::StackSpell { exclude_self: false, predicate: None }];
    assert!(ambiguous.abilities[0].single_mode_stack_change().is_none());

    let mut origin = card(BOLT, "Original damage spell", CardType::Instant, ManaColor::Red);
    origin.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    origin.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
    let mut game = v6_game(
        vec![reaction, origin, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![
            fixture_card(REACTION, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ],
    );
    let sources: Vec<_> = game.state.cards().filter(|card| card.definition == MOUNTAIN)
        .map(|card| card.reference()).collect();
    for reference in sources {
        let activate = command(&game, A, |action| matches!(action, Action::Activate { source, .. }
            if *source == reference), vec![]);
        game.submit(&activate).unwrap();
    }
    let original = stable_object(&game, BOLT);
    let reaction = stable_object(&game, REACTION);
    let old = Target::Player { seat: B };
    let replacement = Target::Player { seat: A };
    let announce = command(&game, A, |a| matches!(a, Action::Cast { source, .. } if *source == original),
        vec![target(old)]);
    game.submit(&announce).unwrap();
    let original = scheduler::stack(&game.state)[0].id;
    let react = command(&game, A, |a| matches!(a, Action::Cast { source, .. } if *source == reaction),
        vec![
            choice("mode", vec![ChoiceValue::Option { id: "mode_1".into() }]),
            choice("mode_1_target_0", vec![ChoiceValue::Target { target: Target::Stack { stack: original } }]),
        ]);
    game.submit(&react).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let keep = command(&game, A, |a| *a == Action::Choose,
        vec![choice("change_spell_target", vec![ChoiceValue::Target { target: old }])]);
    let before = snapshot(&game);
    assert!(game.submit(&keep).is_err());
    assert_eq!(snapshot(&game), before);
    let change = command(&game, A, |a| *a == Action::Choose,
        vec![choice("change_spell_target", vec![ChoiceValue::Target { target: replacement }])]);
    assert!(game.submit(&change).unwrap().events.iter().any(|row| matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::StackSingleTargetChanged {
            stack, previous, replacement: actual, ..
        }) if stack == original && previous == old && actual == replacement)));
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(scheduler::stack(&restored.state)[0].object.targets, [replacement]);
}

#[test]
fn commander_color_identity_life_is_paid_and_sealed_with_the_exact_activation() {
    use crate::game::artifacts::activation_requirements::{ActivationSourcePayment, PayerCostReceipt};
    let mut commander = card(ELVES, "Commander identity source", CardType::Creature, ManaColor::Green);
    commander.legendary = true;
    commander.color_identity = vec![ManaColor::Green, ManaColor::Blue];
    let mut command_card = fixture_card(ELVES, A, Zone::Command);
    command_card.commander = true;
    let mut room = card(STONE, "Commander-funded draw", CardType::Land, ManaColor::Colorless);
    room.basic = false;
    room.subtypes.clear();
    let mut activated = room.abilities[0].clone();
    activated.id = format!("{STONE}:draw");
    activated.instructions = vec![Operation::Draw { amount: 1 }];
    let mut price = ActivationSpec::from_v1(ManaColor::Colorless);
    price.result = ActivationResult::Stack;
    price.cost.mana = fixed_cost(3);
    price.requirements.source_payment = Some(ActivationSourcePayment::CommanderIdentityLife);
    activated.kind = AbilityKind::Activated { activation: price };
    room.abilities.push(activated);
    let lands = card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red);
    let mut game = v6_game(
        vec![commander, room, lands],
        vec![command_card, fixture_card(STONE, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library)],
    );
    let source = stable_object(&game, STONE);
    let before = game.state.player(A).unwrap().life;
    let cmd = command(&game, A, |action| matches!(action,
        Action::Activate { source: id, ability } if *id == source && ability.ends_with(":draw")), vec![]);
    game.submit(&cmd).unwrap();
    assert_eq!(game.state.player(A).unwrap().life, before - 2);
    let entry = crate::game::scheduler::stack(&game.state).last().unwrap();
    assert!(matches!(entry.paid_cost.as_ref().unwrap().declaration.payer_cost,
        Some(PayerCostReceipt::CommanderIdentityLife { amount: 2, paid: Some(_) })));
    let mut restore = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restore, A);
    pass(&mut restore, B);
    assert_eq!(restore.state.objects_in(A, Zone::Hand).len(), 1);
}

#[test]
fn target_creature_power_activation_quotes_and_collects_only_the_selected_price() {
    use crate::game::artifacts::activation_requirements::{
        ActivationManaAdjustment, ActivationManaScaling, ManaAdjustmentDirection,
    };
    let low = card(ELVES, "Low power", CardType::Creature, ManaColor::Green);
    let mut high = card(CLAW, "High power", CardType::Creature, ManaColor::Green);
    high.power = Some(4);
    let mut source = card(STONE, "Tapper", CardType::Artifact, ManaColor::Colorless);
    let mut activated = source.abilities[0].clone();
    activated.id = format!("{STONE}:tap");
    activated.targets = vec![TargetRequirement::Creature];
    activated.instructions = vec![Operation::TapTarget { target: 0 }];
    let mut spec = ActivationSpec::from_v1(ManaColor::Colorless);
    spec.cost.mana = fixed_cost(2);
    spec.result = ActivationResult::Stack;
    spec.requirements.local_mana_adjustment = Some(ActivationManaAdjustment {
        direction: ManaAdjustmentDirection::Reduce, mana: fixed_cost(1),
        scaling: ActivationManaScaling::TargetCreaturePowerAtMost { maximum: 3 },
    });
    activated.kind = AbilityKind::Activated { activation: spec };
    source.abilities.push(activated);
    let mut game = v6_game(
        vec![source, low, high, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(STONE, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(CLAW, B, Zone::Battlefield)],
    );
    let source = stable_object(&game, STONE);
    let poor = stable_object(&game, ELVES);
    let strong = stable_object(&game, CLAW);
    let pick = |action: &Action| matches!(action, Action::Activate { source: id, .. } if *id == source);
    let offers = decision(&game, A).offers;
    let offer = offers.iter().find(|offer| pick(&offer.action)).unwrap();
    let target_slot = offer.choices.iter().find(|slot| slot.id == "target_0").unwrap();
    assert_eq!(target_slot.options, [ChoiceValue::Target { target: Target::Object { object: poor } }]);
    assert!(current_quote(&game, A, offer, vec![]).unwrap().price.is_none());
    let legal = vec![target(Target::Object { object: poor })];
    assert_eq!(current_quote(&game, A, offer, legal.clone()).unwrap().price.unwrap().generic, 1);
    let before = snapshot(&game);
    let invalid = command(&game, A, pick, vec![target(Target::Object { object: strong })]);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);
    let valid = command(&game, A, pick, legal);
    game.submit(&valid).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    assert!(game.state.object(stable_object(&game, MOUNTAIN)).unwrap().tapped);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert!(restored.state.object(poor).unwrap().tapped);
    assert!(!restored.state.object(strong).unwrap().tapped);
}

#[test]
fn stack_target_price_uses_the_announced_controlled_creature_and_its_power() {
    use crate::game::artifacts::instruction::CounterTargetDestination;
    use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};

    let mut tall = card(CLAW, "Power seven", CardType::Creature, ManaColor::Green);
    tall.power = Some(7);
    let small = card(ELVES, "Small creature", CardType::Creature, ManaColor::Green);
    let mut incoming = card(BOLT, "Damage", CardType::Instant, ManaColor::Red);
    incoming.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    incoming.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];

    let filter = |filter| ObjectPredicate {
        zones: vec![Zone::Stack],
        target_predicate: Some(TargetPredicateFilter::StackItem(filter)),
        ..ObjectPredicate::default()
    };
    let mut response = card(COUNTERSPELL, "Counter", CardType::Instant, ManaColor::Colorless);
    response.mana_cost = Some(fixed_cost(7));
    response.abilities[0].targets = vec![TargetRequirement::StackSpellOrAbility {
        exclude_self: true,
        predicate: Some(filter(StackItemFilter::TargetsControlledPermanent)),
    }];
    response.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target: 0, destination: CounterTargetDestination::Graveyard,
    }];
    let mut static_ability = response.abilities[0].clone();
    static_ability.id = format!("{COUNTERSPELL}:discount");
    static_ability.targets.clear();
    static_ability.instructions.clear();
    static_ability.kind = AbilityKind::CastCost { modifier: CastCostModifier {
        rule: None,
        predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
        generic_reduction: 7, generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController,
        quantity: None, applies_to_self: true, condition: None,
        target_condition: Some(filter(StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(7))),
    } };
    response.abilities.push(static_ability);

    let mut game = v6_game(
        vec![tall, small, incoming, response, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![
            fixture_card(CLAW, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Hand), fixture_card(COUNTERSPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, B, Zone::Battlefield),
        ],
    );
    let counter = stable_object(&game, COUNTERSPELL);
    let responses = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == counter);
    pass(&mut game, A);
    let mut rejected = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let cast_at = |game: &mut Game, id| {
        let object = stable_object(game, id);
        let order = command(game, B, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object })]);
        game.submit(&order).unwrap();
        pass(game, B);
        crate::game::scheduler::stack(&game.state)[0].id
    };

    cast_at(&mut rejected, ELVES);
    assert!(!decision(&rejected, A).offers.iter().any(|offer| responses(&offer.action)));

    let incoming = cast_at(&mut game, CLAW);
    let choices = vec![target(Target::Stack { stack: incoming })];
    let decision = decision(&game, A);
    let offer = decision.offers.iter().find(|offer| responses(&offer.action)).unwrap();
    let quote = current_quote(&game, A, offer, choices.clone()).unwrap();
    assert_eq!(quote.price.unwrap().generic, 0);
    let order = command(&game, A, responses, choices);
    game.submit(&order).unwrap();

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert!(crate::game::scheduler::stack(&restored.state).is_empty());
    assert_eq!(restored.state.objects_in(B, Zone::Graveyard).len(), 1);
}

#[test]
fn filtered_counter_draws_when_its_legal_target_cannot_be_countered() {
    use crate::game::artifacts::instruction::{CounterTargetDestination, NextUncounterableScope};
    use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};

    let mut incoming = card(BOLT, "Damage", CardType::Instant, ManaColor::Red);
    incoming.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    incoming.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];
    let mut response = card(COUNTERSPELL, "Counter and draw", CardType::Instant, ManaColor::Red);
    response.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(TargetPredicateFilter::StackItem(
                StackItemFilter::TargetsActorOrControlledPermanent)),
            ..ObjectPredicate::default()
        }),
    }];
    response.abilities[0].instructions = vec![
        Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard },
        Operation::Draw { amount: 1 },
    ];
    for can_counter in [true, false] {
        let mut game = v6_game(
            vec![incoming.clone(), response.clone(), card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
            vec![
                fixture_card(BOLT, B, Zone::Hand), fixture_card(COUNTERSPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        if !can_counter {
            game.state.grant_next_uncounterable(B, NextUncounterableScope::InstantOrSorcery).unwrap();
        }
        pass(&mut game, A);
        let incoming = command(&game, B, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Player { seat: A })]);
        game.submit(&incoming).unwrap();
        pass(&mut game, B);
        let stack = crate::game::scheduler::stack(&game.state)[0].id;
        let response = command(&game, A, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Stack { stack })]);
        game.submit(&response).unwrap();
        let before = game.state.objects_in(A, Zone::Hand).len();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.objects_in(A, Zone::Hand).len(), before + 1);
        assert_eq!(crate::game::scheduler::stack(&game.state).is_empty(), can_counter);
    }
}

#[test]
fn targeted_tax_quote_and_payment_track_opponent_source() {
    for (controller, target_source, expected) in [(B, true, 2), (B, false, 0), (A, true, 0)] {
        let mut protected = card(CLAW, "Protected", CardType::Creature, ManaColor::Green);
        let mut tax = protected.abilities[0].clone();
        tax.id = format!("{CLAW}:tax");
        tax.kind = AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..ObjectPredicate::default()
                },
                generic_reduction: 0,
                generic_increase: 2,
                affected_controller: AffectedSpellController::Opponents,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                }),
            },
        };
        protected.abilities.push(tax);
        let mut spell = card(BOLT, "Damage", CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        spell.abilities[0].instructions = vec![Operation::Damage { amount: 3, target: 0 }];
        let land = card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red);
        let mut game = v6_game(
            vec![protected, spell, land],
            vec![
                fixture_card(CLAW, controller, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let chosen = if target_source {
            Target::Object { object: stable_object(&game, CLAW) }
        } else {
            Target::Player { seat: B }
        };
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let offers = decision(&game, A).offers;
        let offer = offers.iter().find(|offer| cast(&offer.action)).unwrap();
        let quote = current_quote(&game, A, offer, vec![target(chosen)]).unwrap();
        assert_eq!(quote.price.unwrap().generic, expected);
        let command = command(&game, A, cast, vec![target(chosen)]);
        game.submit(&command).unwrap();
        let paid = game.state.cards().filter(|c| c.definition == MOUNTAIN && c.tapped).count();
        assert_eq!(paid as u64, 1 + expected);
    }
}

#[test]
fn capped_creature_type_reduction_quotes_unique_controlled_subtypes_and_changeling() {
    use crate::game::artifacts::action_targets::CastPriceRule;
    for (own_changeling, expected) in [(false, 4), (true, 1)] {
        let mut spell = card(BOLT, "Variable price", CardType::Instant, ManaColor::Red);
        spell.mana_cost.as_mut().unwrap().generic = 6;
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut rule = spell.abilities[0].clone();
        rule.id = format!("{BOLT}:static");
        rule.instructions.clear();
        rule.kind = AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::ControlledCreatureTypes { maximum: 5 }),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..ObjectPredicate::default() },
            generic_reduction: 1, generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None, applies_to_self: true, condition: None, target_condition: None,
        }};
        spell.abilities.push(rule);
        let mut creature = card(ISAMARU, "Controlled creature", CardType::Creature, ManaColor::White);
        creature.subtypes = vec!["elf".into(), "warrior".into()];
        let mut changer = card(CLAW, "All creature types", CardType::Creature, ManaColor::Red);
        changer.keywords = vec![crate::game::artifacts::Keyword::Changeling];
        let mut board = vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(CLAW, if own_changeling { A } else { B }, Zone::Battlefield),
        ];
        board.extend((0..7).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let game = v6_game(vec![spell, creature, changer,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], board);
        let offer = decision(&game, A).offers.into_iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. })).unwrap();
        let price = current_quote(&game, A, &offer, vec![]).unwrap().price.unwrap();
        assert_eq!(price.generic, expected);
        assert_eq!(price.colored[ManaColor::Red.index()], 1);
    }
}

#[test]
fn target_loss_retires_paid_activation_and_respects_the_targets_live_prohibition() {
    let mut artifact = card(CLAW, "Target loss source", CardType::Artifact, ManaColor::Red);
    let mut activation = artifact.abilities[0].clone();
    activation.id = format!("{CLAW}:activate");
    let mut spec = ActivationSpec::from_v1(ManaColor::Red);
    spec.result = crate::game::artifacts::ActivationResult::Stack;
    spec.cost.sacrifice_source = true;
    activation.kind = AbilityKind::Activated { activation: spec };
    activation.targets = vec![crate::game::artifacts::TargetRequirement::Player];
    activation.instructions = vec![Operation::LoseTargetPlayer];
    artifact.abilities.push(activation);
    let mut protection = card(ISAMARU, "Loss protection", CardType::Enchantment, ManaColor::White);
    let mut rule = protection.abilities[0].clone();
    rule.id = format!("{ISAMARU}:static");
    rule.kind = AbilityKind::ControllerCannotLose;
    protection.abilities.push(rule);

    for protected in [true, false] {
        let mut cards = vec![fixture_card(CLAW, A, Zone::Battlefield)];
        if protected {
            cards.push(fixture_card(ISAMARU, B, Zone::Battlefield));
        }
        let mut game = v6_game(vec![artifact.clone(), protection.clone()], cards);
        let activation = command(&game, A, |action| matches!(action, Action::Activate { .. }),
            vec![target(Target::Player { seat: B })]);
        game.submit(&activation).unwrap();
        assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(B).unwrap().in_game, protected);
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        assert_eq!(game.state.result().is_none(), protected);
        assert_eq!(crate::game::events::journal(&game.state).iter()
            .filter(|row| matches!(row.kind, crate::game::events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::PlayerEliminated { seat: B }
            ))).count(), usize::from(!protected));
    }
}

#[test]
fn first_x_price_uses_selected_committed_spell_program_at_zero_x() {
    use crate::game::artifacts::action_targets::CastPriceRule;
    use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
    let mut reducer = card(CLAW, "X price source", CardType::Enchantment, ManaColor::Red);
    reducer.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{CLAW}:static"),
        AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(CastPriceRule::FirstOwnXSpell),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
            generic_reduction: 1, generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: Some(QueryQuantity {
                domain: QueryDomain::SourceCounter { counter: crate::game::artifacts::CounterKind::PlusOnePlusOne },
                predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
            }),
            applies_to_self: false, condition: None, target_condition: None,
        }},
        vec![], vec![],
    ));
    let mut x_spell = card(ISAMARU, "X creature", CardType::Creature, ManaColor::Red);
    x_spell.mana_cost.as_mut().unwrap().generic = 3;
    x_spell.abilities[0].costs = Some(crate::game::artifacts::CostSpec { x_units: 1, ..Default::default() });
    let mut ordinary = card(BOLT, "Other spell", CardType::Instant, ManaColor::Red);
    ordinary.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut board = vec![fixture_card(CLAW, A, Zone::Battlefield),
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ISAMARU, A, Zone::Hand),
        fixture_card(ISAMARU, A, Zone::Hand)];
    board.extend((0..10).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    let mut game = v6_game(vec![reducer, x_spell, ordinary,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], board);
    let source = stable_object(&game, CLAW);
    game.state.add_counters(source, "+1/+1", 2).unwrap();
    let offer = |game: &Game, id: &str| {
        decision(game, A).offers.into_iter().find(|offer| match offer.action {
            Action::Cast { source, .. } => game.state.object(source).is_ok_and(|card| card.definition == id),
            _ => false,
        }).unwrap()
    };
    let zero_x = || ChoiceInput { slot: super::declaration::X_SLOT.into(),
        values: vec![ChoiceValue::Number { value: 0 }] };
    let price = |game: &Game| current_quote(game, A, &offer(game, ISAMARU), vec![zero_x()])
        .unwrap().price.unwrap().generic;
    assert_eq!(price(&game), 1);
    let other = offer(&game, BOLT);
    let action = command(&game, A, |action| action == &other.action, vec![]);
    game.submit(&action).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(price(&game), 1);
    let first = offer(&game, ISAMARU);
    let action = command(&game, A, |action| action == &first.action, vec![zero_x()]);
    game.submit(&action).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(price(&game), 3);
}

#[test]
fn first_matching_cast_prices_use_sealed_same_turn_casts_of_that_type() {
    use crate::game::artifacts::action_targets::CastPriceRule;
    let mut watcher = card(CLAW, "Type ordinal", CardType::Enchantment, ManaColor::Red);
    let mut rule = watcher.abilities[0].clone();
    rule.id = format!("{CLAW}:static");
    rule.kind = AbilityKind::CastCost { modifier: CastCostModifier {
        rule: Some(CastPriceRule::FirstMatchingSpell),
        predicate: ObjectPredicate { zones: vec![Zone::Stack],
            types_all: vec![CardType::Creature], ..ObjectPredicate::default() },
        generic_reduction: 2, generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController,
        quantity: None, applies_to_self: false, condition: None, target_condition: None,
    }};
    watcher.abilities.push(rule);
    let mut creature = card(ISAMARU, "Creature", CardType::Creature, ManaColor::Red);
    creature.mana_cost.as_mut().unwrap().generic = 3;
    let mut ordinary = card(BOLT, "Other spell", CardType::Instant, ManaColor::Red);
    ordinary.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut board = vec![fixture_card(CLAW,A,Zone::Battlefield),
        fixture_card(BOLT,A,Zone::Hand),
        fixture_card(ISAMARU,A,Zone::Hand), fixture_card(ISAMARU,A,Zone::Hand)];
    board.extend((0..10).map(|_| fixture_card(MOUNTAIN,A,Zone::Battlefield)));
    let mut game = v6_game(vec![watcher, creature, ordinary,
        card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)], board);
    let cast_of = |game: &Game, id: &'static str| {
        decision(game,A).offers.into_iter().find(|offer| match offer.action {
            Action::Cast { source, .. } => game.state.object(source).is_ok_and(|card| card.definition == id),
            _ => false,
        }).unwrap()
    };
    let quote = |game: &Game| current_quote(game,A,&cast_of(game,ISAMARU),vec![])
        .unwrap().price.unwrap().generic;
    assert_eq!(quote(&game), 1);
    let other = cast_of(&game,BOLT);
    let cmd = command(&game,A,|action| action == &other.action, vec![]);
    game.submit(&cmd).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(quote(&game), 1);
    let first = cast_of(&game,ISAMARU);
    let cmd = command(&game,A,|action| action == &first.action, vec![]);
    game.submit(&cmd).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(quote(&game), 3);
}

#[test]
fn a_single_opponents_land_or_graveyard_threshold_controls_its_reduction() {
    use crate::game::artifacts::action_targets::CastPriceRule;

    for (rule, lands, graveyard, coverage, generic) in [
        (CastPriceRule::OpponentWithoutBasicLand, [1, 0], [0, 0], [true, true], 4),
        (CastPriceRule::OpponentWithoutBasicLand, [1, 1], [0, 0], [true, true], 6),
        (CastPriceRule::OpponentLandThreshold { minimum: 7 }, [4, 3], [0, 0], [false, false], 6),
        (CastPriceRule::OpponentLandThreshold { minimum: 7 }, [7, 0], [0, 0], [false, false], 4),
        (CastPriceRule::OpponentGraveyardThreshold { minimum: 7 }, [0, 0], [4, 3], [false, false], 6),
        (CastPriceRule::OpponentGraveyardThreshold { minimum: 7 }, [0, 0], [7, 0], [false, false], 4),
    ] {
        const C: SeatId = SeatId(2);
        let mut spell = card(BOLT, "Threshold spell", CardType::Instant, ManaColor::Red);
        spell.mana_cost.as_mut().unwrap().generic = 6;
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut price = spell.abilities[0].clone();
        price.id = format!("{BOLT}:static");
        price.instructions.clear();
        price.kind = AbilityKind::CastCost { modifier: CastCostModifier {
            rule: Some(rule),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
            generic_reduction: 2, generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None, applies_to_self: true, condition: None, target_condition: None,
        }};
        spell.abilities.push(price);
        let mut nonbasic = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
        nonbasic.basic = false;
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell, nonbasic,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)]).unwrap();
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..7).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        for (index, seat) in [B, C].into_iter().enumerate() {
            let definition = if coverage[index] { MOUNTAIN } else { FOREST };
            cards.extend((0..lands[index]).map(|_| fixture_card(definition, seat, Zone::Battlefield)));
            cards.extend((0..graveyard[index]).map(|_| fixture_card(FOREST, seat, Zone::Graveyard)));
        }
        let game = Game::from_checked_fixture(Arc::new(catalog), Fixture {
            game_id: "opponent-threshold-price".into(), seed: 951, first_player: A,
            config: GameConfig::default(),
            players: [A, B, C].iter().map(|seat| FixturePlayer {
                label: format!("Pilot {}", seat.0), life: 40,
            }).collect(),
            cards,
        }).unwrap();
        let offer = decision(&game, A).offers.into_iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. })).unwrap();
        let price = current_quote(&game, A, &offer, vec![]).unwrap().price.unwrap();
        assert_eq!(price.generic, generic);
    }
}

#[test]
fn public_cast_price_metrics_quote_from_live_player_and_permanent_facts() {
    use crate::game::artifacts::action_targets::CastPriceRule;

    for (rule, own_life, rival_hand, rival_creatures, expected) in [
        (CastPriceRule::ControllerLifeBelowStart, 37, 0, 0, 3),
        (CastPriceRule::ControllerLifeBelowStart, 43, 0, 0, 6),
        (CastPriceRule::OpponentWithEmptyHand, 40, 0, 0, 5),
        (CastPriceRule::OpponentWithEmptyHand, 40, 1, 0, 6),
        (CastPriceRule::BattlefieldAndPlayerCounters, 40, 0, 0, 3),
        (CastPriceRule::OpponentBattlefieldCountAdvantage { card_type: CardType::Creature, minimum: 4 }, 40, 0, 4, 5),
        (CastPriceRule::OpponentBattlefieldCountAdvantage { card_type: CardType::Creature, minimum: 4 }, 40, 0, 3, 6),
        (CastPriceRule::MaximumOpponentBattlefieldCount { card_type: CardType::Creature }, 40, 0, 3, 3),
    ] {
        let counters = matches!(rule, CastPriceRule::BattlefieldAndPlayerCounters);
        let mut spell = card(BOLT, "Variable price", CardType::Instant, ManaColor::Red);
        spell.mana_cost.as_mut().unwrap().generic = 6;
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut modifier_ability = spell.abilities[0].clone();
        modifier_ability.id = format!("{BOLT}:static");
        modifier_ability.instructions.clear();
        modifier_ability.kind = AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: Some(rule),
                predicate: ObjectPredicate { zones: vec![Zone::Stack], ..ObjectPredicate::default() },
                generic_reduction: 1, generic_increase: 0,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, applies_to_self: true, condition: None, target_condition: None,
            },
        };
        spell.abilities.push(modifier_ability);
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..7).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        cards.extend((0..rival_hand).map(|_| fixture_card(FOREST, B, Zone::Hand)));
        cards.extend((0..rival_creatures).map(|_| fixture_card(ISAMARU, B, Zone::Battlefield)));
        let mut game = v6_game(vec![
            spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ISAMARU, "Public creature", CardType::Creature, ManaColor::White),
        ], cards);
        game.state.player_mut(A).unwrap().life = own_life;
        if counters {
            game.state.player_mut(A).unwrap().poison = 1;
            game.state.player_mut(B).unwrap().energy = 2;
        }
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
        let price = current_quote(&game, A, &offer, vec![]).unwrap().price.unwrap();
        assert_eq!(price.generic, expected);
        assert_eq!(price.colored[ManaColor::Red.index()], 1);
    }
}

#[test]
fn fixed_cast_price_rules_quote_and_commit_by_caster_and_color() {
    use crate::game::artifacts::action_targets::CastPriceRule;

    for (rule, source_seat, caster, expected) in [
        (CastPriceRule::NotCastersTurn, A, A, 1),
        (CastPriceRule::NotCastersTurn, B, A, 1),
        (CastPriceRule::NotCastersTurn, B, B, 4),
        (CastPriceRule::NotCastersTurn, A, B, 4),
        (CastPriceRule::Colored { adjustment: [0, 0, 0, 1, 0] }, A, A, 2),
        (CastPriceRule::Colored { adjustment: [0, 0, 0, 1, 0] }, B, A, 1),
    ] {
        let is_tax = matches!(rule, CastPriceRule::NotCastersTurn);
        let mut artifact = card(ISAMARU, "Price source", CardType::Artifact, ManaColor::Colorless);
        let mut modifier_ability = artifact.abilities[0].clone();
        modifier_ability.id = format!("{ISAMARU}:static");
        modifier_ability.kind = AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: Some(rule),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    colors_all: if is_tax { vec![] } else { vec![ManaColor::Red] },
                    ..ObjectPredicate::default()
                },
                generic_reduction: 0,
                generic_increase: if is_tax { 3 } else { 0 },
                affected_controller: if is_tax {
                    AffectedSpellController::AllPlayers
                } else {
                    AffectedSpellController::SourceController
                },
                quantity: None, applies_to_self: false, condition: None, target_condition: None,
            },
        };
        artifact.abilities.push(modifier_ability);
        let mut cards = vec![
            fixture_card(ISAMARU, source_seat, Zone::Battlefield),
            fixture_card(BOLT, caster, Zone::Hand),
        ];
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, caster, Zone::Battlefield)));
        let mut spell = card(BOLT, "Fast spell", CardType::Instant, ManaColor::Red);
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut game = v6_game(vec![
            artifact, spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ], cards);
        if caster == B {
            pass(&mut game, A);
        }
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let offer = decision(&game, caster).offers.into_iter()
            .find(|offer| cast(&offer.action)).unwrap();
        let price = current_quote(&game, caster, &offer, vec![]).unwrap().price.unwrap();
        assert_eq!(price.generic, if is_tax { expected - 1 } else { 0 });
        assert_eq!(price.colored[ManaColor::Red.index()], if is_tax { 1 } else { expected as u32 });
        let order = command(&game, caster, cast, vec![]);
        game.submit(&order).unwrap();
        let stack = crate::game::scheduler::stack(&game.state);
        let paid = stack[0].paid_cost.as_ref().unwrap();
        assert_eq!(u64::from(paid.mana_spent[ManaColor::Red.index()]), expected);
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn random_spell_discard_excludes_source_and_replays_without_an_object_choice() {
    let setup = |fillers| {
        let mut spell = card(BOLT, "Random payment", CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        spell.abilities[0].instructions = vec![Operation::Damage { amount: 3, target: 0 }];
        spell.abilities[0].costs = Some(CostSpec { random_discard: 1, ..Default::default() });
        let mut cards = vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ];
        cards.extend((0..fillers).map(|_| fixture_card(FOREST, A, Zone::Hand)));
        v6_game(vec![
            spell,
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ], cards)
    };
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let empty = setup(0);
    assert!(!decision(&empty, A).offers.iter().any(|offer| cast(&offer.action)));
    let mut game = setup(3);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let order = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    let before = game.state.rng_position(Some("discard-random"));
    game.submit(&order).unwrap();
    replay.submit(&order).unwrap();
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(game.state.rng_position(Some("discard-random")) > before);
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn announced_discard_uses_only_preexisting_own_graveyard_targets() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};

    let mut spell = card(BOLT, "Return paid count", CardType::Instant, ManaColor::Red);
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..ObjectPredicate::default() },
            maximum_mana_value: None,
        },
        TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
    )];
    spell.abilities[0].instructions = vec![
        Operation::ReturnAnnouncedGraveyardTargetsToHand,
        Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
    ];
    spell.abilities[0].costs = Some(CostSpec {
        announced_x_objects: true,
        objects: vec![ObjectCost::Selected { term: SelectedCost {
            operation: SelectedOperation::Discard, access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Another, count: 1, predicate: None,
        }}],
        ..Default::default()
    });
    let mut game = v6_game(vec![
        spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(FOREST, A, Zone::Hand),
        fixture_card(FOREST, A, Zone::Graveyard),
        fixture_card(FOREST, B, Zone::Graveyard),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
    ]);
    let spell = stable_object(&game, BOLT);
    let object = |owner, zone| game.state.objects_in(owner, zone).iter().find_map(|&id| {
        (id != spell.id).then(|| game.state.card(id).unwrap().reference())
    }).unwrap();
    let own = object(A, Zone::Graveyard);
    let foreign = object(B, Zone::Graveyard);
    let discard = object(A, Zone::Hand);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let declare = |game: &Game, object| command(game, A, cast, vec![
        choice("x", vec![ChoiceValue::Number { value: 1 }]),
        choice("cost_0", vec![ChoiceValue::CostObject { object: discard }]),
        choice("target_group_0", vec![ChoiceValue::Target { target: Target::Object { object } }]),
    ]);
    let before = snapshot(&game);
    for rejected in [foreign, discard] {
        let attempt = declare(&game, rejected);
        assert!(game.submit(&attempt).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let paid = declare(&game, own);
    game.submit(&paid).unwrap();
    assert_eq!(game.state.card(discard.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Graveyard);
    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let stack = &crate::game::scheduler::stack(&game.state)[0];
    let stack_id = stack.id;
    let resolving = stack.object.source.unwrap();
    pass(&mut game, A);
    let resolved = pass(&mut game, B);
    assert_eq!(game.state.card(own.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.card(foreign.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.state.card(spell.id).unwrap().zone, Zone::Exile);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    let moves = resolved.events.iter().filter(|event| matches!(
        event.kind, EventKind::ZoneChanged { from: Some(source), .. } if source == resolving
    )).collect::<Vec<_>>();
    let [arrival] = moves.as_slice() else { panic!("the resolving source must move exactly once") };
    assert!(matches!(arrival.kind, EventKind::ZoneChanged {
        origin: Zone::Stack, destination: Zone::Exile, ..
    }));
    assert!(resolved.events.iter().any(|event| matches!(&event.kind,
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackConcluded { conclusion })
        if conclusion.stack == stack_id && conclusion.source == Some(resolving)
            && conclusion.arrival == Some(arrival.id))));
}

#[test]
fn announced_x_exile_cost_checks_count_owner_and_restored_value() {
    announced_x_object_cost_case(Zone::Graveyard, false);
}

#[test]
fn announced_x_discard_cost_checks_count_owner_and_restored_value() {
    announced_x_object_cost_case(Zone::Hand, false);
}

#[test]
fn printed_x_and_discard_price_share_the_same_announcement_and_restore() {
    announced_x_object_cost_case(Zone::Hand, true);
}

fn announced_x_object_cost_case(from: Zone, printed_x: bool) {
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    let mut spell = card(BOLT, "Selected object payment", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    spell.abilities[0].instructions = vec![Operation::DamageAmount {
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), target: 0,
    }];
    spell.abilities[0].costs = Some(CostSpec {
        announced_x_objects: true,
        x_units: u16::from(printed_x),
        objects: vec![ObjectCost::Selected {
            term: if from == Zone::Hand {
                SelectedCost {
                    operation: SelectedOperation::Discard,
                    access: PayerAccess::OwnHand,
                    source_relation: SourceRelation::Another,
                    count: 1,
                    predicate: printed_x.then(|| ObjectPredicate {
                        zones: vec![Zone::Hand], types_all: vec![CardType::Land], ..Default::default()
                    }),
                }
            } else {
                SelectedCost::exile_from_graveyard(1, SourceRelation::Another, None)
            },
        }],
        ..Default::default()
    });
    let mut objects = vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(FOREST, A, from),
        fixture_card(FOREST, A, from),
        fixture_card(FOREST, B, from),
    ];
    if printed_x {
        objects.extend((0..2).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    }
    let mut game = v6_game(vec![
        spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], objects);
    let source = stable_object(&game, BOLT);
    let cast = |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
    let choices_for = |seat| game.state.objects_in(seat, from).iter()
        .copied().filter(|id| *id != source.id)
        .map(|id| ChoiceValue::CostObject { object: game.state.card(id).unwrap().reference() })
        .collect::<Vec<_>>();
    let own = choices_for(A);
    let first = own[0].clone();
    let second = own[1].clone();
    let foreign = choices_for(B)[0].clone();
    let declare = |game: &Game, value, objects: Vec<ChoiceValue>| {
        let mut choices = vec![
            target(Target::Player { seat: B }), choice("x", vec![ChoiceValue::Number { value }]),
        ];
        if !objects.is_empty() { choices.push(choice("cost_0", objects)); }
        command(game, A, cast, choices)
    };
    let before = snapshot(&game);
    for invalid in [
        declare(&game, 2, vec![first.clone()]),
        declare(&game, 2, vec![first.clone(), first.clone()]),
        declare(&game, 1, vec![foreign]),
        declare(&game, 1, vec![ChoiceValue::CostObject { object: source }]),
    ] {
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let mut zero = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let zero_order = declare(&zero, 0, vec![]);
    zero.submit(&zero_order).unwrap();
    assert_eq!(zero.state.objects_in(A, from).len(), 2);
    let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let quote = current_quote(&game, A, &offer, vec![
        target(Target::Player { seat: B }), choice("x", vec![ChoiceValue::Number { value: 2 }]),
    ]).unwrap();
    let required = quote.next.iter().find(|slot| slot.id == "cost_0").unwrap();
    assert_eq!((required.min, required.max), (2, 2));
    assert_eq!(required.options.len(), 2);
    let order = declare(&game, 2, vec![first, second]);
    game.submit(&order).unwrap();
    let destination = if from == Zone::Hand { Zone::Graveyard } else { Zone::Exile };
    assert_eq!(game.state.objects_in(A, destination).len(), 2);
    assert_eq!(game.state.objects_in(B, from).len(), 1);
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.announced_x, Some(2));
    assert_eq!(paid.mana_spent.iter().copied().sum::<u32>(), if printed_x { 3 } else { 1 });
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(B).unwrap().life, 38);
}

#[test]
fn priced_counter_doubling_uses_the_paid_group_and_live_target_legality() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    let mut spell = card(BOLT, "Counter Doubling", CardType::Instant, ManaColor::Green);
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost {
            mana: ManaCost { generic: 1, colored: [0, 0, 0, 0, 1, 0] },
        }),
        ..Default::default()
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::DoubleCountersOnTargets {
        targets: vec![], kind: Some(crate::game::artifacts::CounterKind::PlusOnePlusOne),
        announced_target_count: true,
    }];
    let mut bad = spell.clone();
    bad.abilities[0].instructions = vec![Operation::DoubleCountersOnTargets {
        targets: vec![], kind: None, announced_target_count: true,
    }];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![bad]).is_err());

    let mut cards = vec![fixture_card(BOLT,A,Zone::Hand)];
    cards.extend((0..3).map(|_| fixture_card(FOREST,A,Zone::Battlefield)));
    cards.extend((0..2).map(|_| fixture_card(ISAMARU,B,Zone::Battlefield)));
    let mut game = v6_game(vec![
        spell, card(FOREST,"Forest",CardType::Land,ManaColor::Green),
        card(ISAMARU,"Creature",CardType::Creature,ManaColor::Green),
    ],cards);
    let creatures:Vec<_> = game.state.objects_in(B, Zone::Battlefield).iter()
        .map(|id| game.state.card(*id).unwrap().reference()).collect();
    for object in &creatures {
        game.state.add_counters(*object, "+1/+1", 2).unwrap();
        game.state.add_counters(*object, "stun", 1).unwrap();
    }
    let cast = |action: &Action| matches!(action, Action::Cast {..});
    let offer = decision(&game,A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|choice| choice.id == "target_group_0").unwrap();
    let order = command(&game,A,cast,vec![choice("target_group_0",slot.options.clone())]);
    game.submit(&order).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap()
        .declaration.target_groups[0].count,2);
    game.state.move_object(creatures[1], Zone::Graveyard, None).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut restored,A);
    pass(&mut restored,B);
    assert_eq!(restored.state.counter_count(creatures[0], "+1/+1").unwrap(),4);
    assert_eq!(restored.state.counter_count(creatures[0], "stun").unwrap(),1);
    assert!(restored.state.object(creatures[1]).is_err());
}

#[test]
fn token_creation_counts_only_creatures_controlled_by_the_announced_opponents() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::TokenDefinition;
    use crate::game::artifacts::fixture_catalog_v6_with_tokens;

    let third = SeatId(2);
    let def_id = format!("token:{BOLT}:spell:0");
    let mut spell = card(BOLT, "Opponent Count Tokens", CardType::Instant, ManaColor::Green);
    let ability = spell.abilities[0].id.clone();
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost {
            mana: ManaCost { generic: 1, colored: [0, 0, 0, 0, 1, 0] },
        }),
        ..Default::default()
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::CreateTokenAmount {
        token: def_id.clone(), amount: AmountExpr::Captured(BoundAmountRef::AnnouncedOpponentsCreatureCount),
        recipient: None, tapped:false, attacking:false, cleanup:None,
    }];
    let token = TokenDefinition {
        id:def_id.clone(), parent_card:BOLT.into(), parent_ability:ability,
        instruction_path:None, definition_sha256:String::new(), name:"Soldier".into(),
        card_types:vec![CardType::Creature], legendary:false,
        subtypes:vec!["soldier".into()], colors:vec![ManaColor::White],
        power:Some(1), toughness:Some(1), keywords:vec![], abilities:vec![],
    };
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![
        spell, card(FOREST,"Forest",CardType::Land,ManaColor::Green),
        card(ISAMARU,"Creature",CardType::Creature,ManaColor::Green),
    ],vec![token]).unwrap());
    let mut fixtures = vec![fixture_card(BOLT,A,Zone::Hand),fixture_card(FOREST,A,Zone::Battlefield)];
    fixtures.extend((0..2).map(|_| fixture_card(ISAMARU,B,Zone::Battlefield)));
    fixtures.extend((0..3).map(|_| fixture_card(ISAMARU,third,Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(catalog,Fixture {
        game_id:"announced-opponent-count".into(), seed:6, first_player:A,
        config:GameConfig::default(),
        players:[A,B,third].into_iter().map(|seat| FixturePlayer { label:format!("Seat {}",seat.0),life:40 }).collect(),
        cards:fixtures,
    }).unwrap();
    let cast = |action: &Action| matches!(action,Action::Cast {..});
    let offer = decision(&game,A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let group = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    let target_b = group.options.iter().find(|option| matches!(option,
        crate::game::wire::ChoiceValue::Target { target: Target::Player { seat } } if *seat == B
    )).unwrap().clone();
    let order = command(&game,A,cast,vec![choice("target_group_0",vec![target_b])]);
    game.submit(&order).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state)[0].object.targets, vec![Target::Player {seat:B}]);
    pass(&mut game,A);
    pass(&mut game,B);
    pass(&mut game,third);
    assert_eq!(game.state.battlefield().filter(|card| card.definition == def_id && card.controller == A).count(),2);
}

#[test]
fn per_target_mana_quotes_and_commits_exact_extra_occurrences() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    use crate::game::artifacts::recipient::RegenerationPolicy;

    let mut spell = card(BOLT, "Costed artifact destruction", CardType::Instant, ManaColor::Green);
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost {
            mana: ManaCost { generic: 2, colored: [0, 0, 0, 0, 1, 0] },
        }),
        ..Default::default()
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact, CardType::Enchantment],
            ..ObjectPredicate::default()
        }},
        TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::DestroyTargets {
        targets: vec![], regeneration: RegenerationPolicy::Allowed, announced_target_count: true,
    }];
    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
    fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    fixtures.extend((0..3).map(|_| fixture_card(ISAMARU, B, Zone::Battlefield)));
    let initial = v6_game(vec![
        spell,
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ISAMARU, "Artifact set", CardType::Artifact, ManaColor::Colorless),
    ], fixtures);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&initial, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|choice| choice.id == "target_group_0").unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (0, 2, 3));
    for invalid in [slot.options.clone(), vec![slot.options[0].clone(); 2]] {
        let mut game = Game::restore(Arc::clone(&initial.catalog), initial.snapshot()).unwrap();
        let choices = vec![choice("target_group_0", invalid)];
        assert!(current_quote(&game, A, &offer, choices.clone()).is_err());
        let invalid = command(&game, A, cast, choices);
        let before = snapshot(&game);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
    }
    for (count, generic, green, spend) in [(0, 0, 1, 1), (1, 0, 1, 1), (2, 2, 2, 4)] {
        let mut game = Game::restore(Arc::clone(&initial.catalog), initial.snapshot()).unwrap();
        let selected = &slot.options[..count];
        let inputs = if selected.is_empty() { vec![] }
            else { vec![choice("target_group_0", selected.to_vec())] };
        let quote = current_quote(&game, A, &offer, inputs.clone()).unwrap();
        let price = quote.price.unwrap();
        assert_eq!(price.generic, generic);
        assert_eq!(price.colored[ManaColor::Green.index()], green);
        let order = command(&game, A, cast, inputs);
        let transition = game.submit(&order).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.target_groups[0].count, count as u16);
        assert_eq!(paid.mana_spent[ManaColor::Green.index()], spend);
        assert!(transition.events.iter().any(|event| matches!(&event.kind, EventKind::SpellCast {
            targets, spent, ..
        } if targets.len() == count && spent[ManaColor::Green.index()] == spend)));
        if count == 2 {
            let mut saved = serde_json::to_value(game.snapshot()).unwrap();
            let entry = &mut saved["state"]["scheduler"]["stack"][0];
            entry["object"]["targets"].as_array_mut().unwrap().pop();
            entry["paid_cost"]["declaration"]["target_groups"][0]["count"] = serde_json::json!(1);
            assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(saved).unwrap()).is_err());
        }
        let mut resumed = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut resumed, A);
        pass(&mut resumed, B);
        assert_eq!(resumed.state.objects_in(B, Zone::Graveyard).len(), count);
    }
}

#[test]
fn announced_zone_move_checks_paid_count_target_kind_and_owner_destination() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::instruction::AnnouncedTargetMove;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};

    for (movement, discard, destination) in [
        (AnnouncedTargetMove::BattlefieldToOwnerHand, false, Zone::Hand),
        (AnnouncedTargetMove::BattlefieldToOwnerHand, true, Zone::Hand),
        (AnnouncedTargetMove::BattlefieldToExile, true, Zone::Exile),
    ] {
        let mut spell = card(BOLT, "Announced public move", CardType::Instant, ManaColor::Green);
        spell.abilities[0].costs = Some(if discard {
            CostSpec {
                announced_x_objects: true,
                objects: vec![ObjectCost::Selected { term: SelectedCost {
                    operation: SelectedOperation::Discard, access: PayerAccess::OwnHand,
                    count: 1, source_relation: SourceRelation::Another, predicate: None,
                }}],
                ..Default::default()
            }
        } else {
            CostSpec { x_units: 1, ..Default::default() }
        });
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature,
            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
        )];
        spell.abilities[0].instructions = vec![Operation::MoveAnnouncedTargets { movement }];
        let mut owned_by_opponent = fixture_card(ISAMARU, B, Zone::Battlefield);
        owned_by_opponent.controller = A;
        let mut fixtures = vec![
            fixture_card(BOLT, A, Zone::Hand), owned_by_opponent,
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ];
        fixtures.extend((0..3).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        if discard {
            fixtures.extend((0..2).map(|_| fixture_card(FOREST, A, Zone::Hand)));
        }
        let mut game = v6_game(vec![
            spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ISAMARU, "Creature", CardType::Creature, ManaColor::White),
        ], fixtures);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let domain = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
        let lane = domain.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
        assert_eq!(lane.options.len(), 2);
        let exact = lane.options.clone();
        let legal_refs = exact.iter().map(|value| {
            let ChoiceValue::Target { target: Target::Object { object } } = value
                else { panic!("expected object target") };
            *object
        }).collect::<Vec<_>>();
        let inputs = |targets: Vec<ChoiceValue>| {
            let mut choices = vec![
                choice("x", vec![ChoiceValue::Number { value: 2 }]),
                choice("target_group_0", targets),
            ];
            if discard {
                let objects = domain.choices.iter().find(|slot| slot.id == "cost_0").unwrap();
                choices.push(choice("cost_0", objects.options.clone()));
            }
            choices
        };
        for invalid in [
            vec![exact[0].clone()],
            vec![exact[0].clone(), exact[0].clone()],
            vec![exact[0].clone(), ChoiceValue::Target { target: Target::Object {
                object: stable_object(&game, FOREST),
            }}],
        ] {
            let invalid = command(&game, A, cast, inputs(invalid));
            let before = snapshot(&game);
            assert!(game.submit(&invalid).is_err());
            assert_eq!(snapshot(&game), before);
        }
        let order = command(&game, A, cast, inputs(exact));
        game.submit(&order).unwrap();
        let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.announced_x, Some(2));
        assert_eq!(paid.declaration.target_groups[0].count, 2);
        assert_eq!(paid.objects.len(), if discard { 2 } else { 0 });
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        for reference in legal_refs {
            let arrived = restored.state.card(reference.id).unwrap();
            assert_eq!((arrived.zone, arrived.owner), (destination, B));
        }
    }
}

#[test]
fn strive_modifier_changes_all_paid_creatures_and_rejects_duplicate_occurrences() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    use crate::game::artifacts::Keyword;
    use crate::game::layers::{Modifier, current_characteristics};

    let mut spell = card(BOLT, "Announced creature modifier", CardType::Instant, ManaColor::Green);
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost {
            mana: ManaCost { generic: 2, colored:[0, 0, 0, 0, 1, 0] },
        }),
        ..Default::default()
    });
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::ModifyAnnouncedCreatures {
        modifier: Modifier {
            power: 1, toughness: 1, keywords: vec![Keyword::Flying],
            remove_keywords: vec![], protection: vec![], granted_abilities: vec![],
        },
    }];
    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
    fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    fixtures.extend((0..3).map(|_| fixture_card(ISAMARU, B, Zone::Battlefield)));
    let mut game = v6_game(vec![
        spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ISAMARU, "Creature", CardType::Creature, ManaColor::White),
    ], fixtures);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let lane = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    assert_eq!((lane.min, lane.max), (0, 2));
    let duplicate = command(&game, A, cast, vec![choice("target_group_0", vec![lane.options[0].clone(); 2])]);
    assert!(game.submit(&duplicate).is_err());
    let selections = lane.options[..2].to_vec();
    let paid = command(&game, A, cast, vec![choice("target_group_0", selections)]);
    game.submit(&paid).unwrap();
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.target_groups[0].count, 2);
    assert_eq!(receipt.mana_spent[ManaColor::Green.index()], 4);
    pass(&mut game, A);
    pass(&mut game, B);
    let affected = game.state.battlefield().filter(|p| p.definition == ISAMARU)
        .map(|p| current_characteristics(&game.state, &game.catalog, p.reference()).unwrap().unwrap())
        .filter(|facts| facts.power == Some(3) && facts.has_keyword(Keyword::Flying)).count();
    assert_eq!(affected, 2);
}

#[test]
fn strive_counters_follow_the_paid_group_and_reject_duplicate_targets() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    use crate::game::artifacts::instruction::MultiTargetCounterAmount;

    let mut spell = card(BOLT, "Announced creature counters", CardType::Instant, ManaColor::Green);
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::AddCountersToTargets {
        targets: vec![], kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
        count: MultiTargetCounterAmount::Fixed(1), up_to: None, support_source_context: None,
        announced_target_count: true,
    }];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![spell.clone()]).is_err());
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost {
            mana: ManaCost { generic: 2, colored: [0, 0, 0, 0, 1, 0] },
        }),
        ..Default::default()
    });
    let mut wrong = spell.clone();
    wrong.abilities[0].target_groups[0].requirement = TargetRequirement::Player;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());

    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
    fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    fixtures.extend((0..3).map(|_| fixture_card(ISAMARU, B, Zone::Battlefield)));
    let mut game = v6_game(vec![
        spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ISAMARU, "Creature", CardType::Creature, ManaColor::White),
    ], fixtures);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let lane = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    let duplicate = command(&game, A, cast, vec![choice("target_group_0", vec![lane.options[0].clone(); 2])]);
    assert!(game.submit(&duplicate).is_err());
    let paid = command(&game, A, cast, vec![choice("target_group_0", lane.options[..2].to_vec())]);
    game.submit(&paid).unwrap();
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.target_groups[0].count, 2);
    assert_eq!(receipt.mana_spent[ManaColor::Green.index()], 4);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    let affected = restored.state.battlefield().filter(|card| card.definition == ISAMARU
        && card.counters.get("+1/+1") == Some(&1)).count();
    assert_eq!(affected, 2);
}

#[test]
fn life_kicker_pays_once_and_controls_the_entry_counters() {
    use crate::game::artifacts::EntryRule;
    use crate::game::artifacts::cost::KickerEntryCounterSpec;

    for (life, paid, expected_counters) in [(40, false, 0), (40, true, 2), (2, false, 0)] {
        let mut creature = card(BOLT, "Life kicker", CardType::Creature, ManaColor::Green);
        creature.abilities[0].costs = Some(CostSpec { kicker_life: Some(3), ..Default::default() });
        let mut entry = creature.abilities[0].clone();
        entry.id = format!("{BOLT}:entry");
        entry.costs = None;
        entry.kind = AbilityKind::Entry {
            rule: EntryRule::IfKickedCounters {
                spec: KickerEntryCounterSpec { counter_amount: 2, keyword: None },
            },
        };
        creature.abilities.push(entry);
        let mut game = v6_game(vec![
            creature, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ], vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(FOREST, A, Zone::Battlefield)]);
        game.state.player_mut(A).unwrap().life = life;
        let source = stable_object(&game, BOLT);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
        assert_eq!(crate::game::actions::declaration::offers_paid_kicker(&offer), life >= 3);
        let payment = vec![choice("kicker", vec![ChoiceValue::Option { id: "pay".into() }])];
        if life < 3 {
            let wrong = command(&game, A, cast, payment.clone());
            let before = snapshot(&game);
            assert!(game.submit(&wrong).is_err());
            assert_eq!(snapshot(&game), before);
        }
        let order = command(&game, A, cast, if paid { payment } else { vec![] });
        let result = game.submit(&order).unwrap();
        let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.declaration.kicker_paid, paid);
        assert_eq!(receipt.activation_price.is_some(), paid);
        assert_eq!(game.state.player(A).unwrap().life, life - if paid { 3 } else { 0 });
        assert_eq!(result.events.iter().filter(|event| matches!(
            event.kind, EventKind::LifeChanged { seat: A, delta: -3 }
        )).count(), usize::from(paid));
        if paid {
            let stack = &game.state.scheduler.stack[0];
            let receipt = stack.paid_cost.as_ref().unwrap();
            let spell = stack.object.source.unwrap();
            let prior = receipt.announced_source;
            let debit_id = receipt.activation_price.unwrap().life_payment.unwrap();
            let debit = events::event_at(&game.state, debit_id).unwrap();
            let arrival = events::event_at(&game.state, debit.cause.unwrap()).unwrap();
            assert!(arrival.id < debit_id);
            assert!(arrival.kind.matches_cast_arrival(Zone::Hand, prior, spell));
            assert!(!arrival.kind.matches_cast_arrival(Zone::Graveyard, prior, spell));
            assert!(!arrival.kind.matches_cast_arrival(Zone::Hand, spell, spell));
            let mut leaked = arrival.kind.clone();
            let EventKind::ZoneChanged { from, .. } = &mut leaked else {
                panic!("paid cast must follow a zone change");
            };
            assert!(from.is_none());
            *from = Some(prior);
            assert!(!leaked.matches_cast_arrival(Zone::Hand, prior, spell));

            let mut saved = serde_json::to_value(game.snapshot()).unwrap();
            saved["state"]["scheduler"]["stack"][0]["paid_cost"]["activation_price"]["option"] = serde_json::json!(1);
            assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(saved.clone()).unwrap()).is_err());
            saved["state"]["scheduler"]["stack"][0]["paid_cost"]["activation_price"] = serde_json::Value::Null;
            assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(saved).unwrap()).is_err());
        }
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let permanent = game.state.card(source.id).unwrap().reference();
        assert_eq!(game.state.counter_count(permanent, "+1/+1").unwrap(), expected_counters);
    }
}

#[test]
fn temporary_land_mana_uses_the_recipient_and_its_committed_cost_after_restore() {
    use crate::game::artifacts::continuous::TemporaryLandMana;
    for (grant, suffix, mode, mana_index) in [
        (TemporaryLandMana::TapAnyColor, ":temporary-land-mana:tap-any", Some(ManaModeId::Color(ManaColor::Blue)), 1),
        (TemporaryLandMana::SacrificeBlack, ":temporary-land-mana:sacrifice-black", None, 2),
    ] {
        let mut spell = card(BOLT, "Temporary mana fixture", CardType::Instant, ManaColor::Green);
        spell.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
        spell.abilities[0].instructions = vec![Operation::GrantTemporaryLandMana { grant }];
        let forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
        let mut game = v6_game(vec![spell, forest], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, B, Zone::Battlefield),
        ]);
        let owned = |game: &Game, seat| game.state.cards().find(|card|
            card.definition == FOREST && card.owner == seat
        ).unwrap().reference();
        let land = owned(&game, A);
        let opponent = owned(&game, B);
        let id = format!("{FOREST}{suffix}");
        let granted = |action: &Action| matches!(action,
            Action::Activate { source, ability } if *source == land && *ability == id);
        assert!(!decision(&game, A).offers.iter().any(|offer| granted(&offer.action)));
        let cast = command(&game, A, |action|
            matches!(action, Action::Cast { source, .. } if *source == stable_object(&game, BOLT)), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let frame = crate::game::layers::CharacteristicRead::new(&game.state, &game.catalog);
        assert!(super::activation::synthesized_intrinsic_mana_ability(
            &frame, game.state.object(opponent).unwrap(), &id,
        ).unwrap().is_none());
        let funding = super::funding::discover(&game.state, &game.catalog, game.state.player(A).unwrap())
            .unwrap();
        let quoted = funding.iter().flat_map(|group| &group.modes)
            .find(|step| step.source == land && step.ability == id).unwrap();
        let proposal = quoted.proposal_for_catalog(&super::hosts::RuntimePaymentHost, &game.state, &game.catalog, A, None).unwrap();
        assert_eq!(proposal.paid_tap, grant == TemporaryLandMana::TapAnyColor);
        let mut forged = quoted.clone();
        forged.source = opponent;
        assert!(forged.proposal_for_catalog(&super::hosts::RuntimePaymentHost, &game.state, &game.catalog, B, None).is_err());
        let choices = mode.map(|mode| choice("mana_output", vec![ChoiceValue::ManaOutput { mode }]))
            .into_iter().collect();
        let use_grant = command(&game, A, granted, choices);
        game.submit(&use_grant).unwrap();
        assert_eq!(game.state.player(A).unwrap().mana[mana_index], 1);
        if grant == TemporaryLandMana::SacrificeBlack {
            assert!(game.state.object(land).is_err());
            assert!(game.state.cards().any(|card| card.id == land.id && card.zone == Zone::Graveyard));
        } else {
            assert!(game.state.object(land).unwrap().tapped);
        }
        assert!(!game.state.object(opponent).unwrap().tapped);
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn grouped_draw_loss_and_counter_consumes_the_player_and_optional_creature_independently() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::instruction::CreatureClauseAction;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};

    let mut spell = card(BOLT, "Player draw and loss with optional counter", CardType::Instant, ManaColor::Red);
    spell.abilities[0].target_groups = vec![
        TargetGroup::new(TargetGroupId(0), TargetRequirement::Player, TargetCount::Fixed(1)),
        TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::up_to(1)),
    ];
    spell.abilities[0].instructions = vec![
        Operation::DrawFor { amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 } },
        Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(2), losers: RecipientRef::AnnouncedTarget { slot: 0 }, gain: CompanionGain::None,
        }},
        Operation::ApplyCreatureClause {
            group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 },
        },
    ];
    let setup = || v6_game(vec![
        spell.clone(), card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        card(ISAMARU, "Creature", CardType::Creature, ManaColor::Green),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, B, Zone::Library), fixture_card(MOUNTAIN, B, Zone::Library),
        fixture_card(ISAMARU, A, Zone::Battlefield),
    ]);

    for choose_creature in [false, true] {
        let mut game = setup();
        let subject = stable_object(&game, ISAMARU);
        let declare = |game: &Game, optional: Option<ObjectRef>| command(game, A, |action| matches!(action, Action::Cast { .. }), vec![
            choice("target_group_0", vec![ChoiceValue::Target { target: Target::Player { seat: B } }]),
            choice("target_group_1", optional.into_iter().map(|object|
                ChoiceValue::Target { target: Target::Object { object } }).collect()),
        ]);
        let land = game.state.cards().find(|card| card.definition == MOUNTAIN
            && card.zone == Zone::Battlefield).unwrap().reference();
        let wrong = declare(&game, Some(land));
        reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
        let cast = declare(&game, choose_creature.then_some(subject));
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 2);
        assert_eq!(game.state.player(B).unwrap().life, 38);
        assert_eq!(game.state.player(A).unwrap().life, 40);
        assert_eq!(game.state.object(subject).unwrap().counters.get("+1/+1").copied().unwrap_or(0),
            u32::from(choose_creature));
    }
}

fn target_result_entry_fixture(
    id: &str, targets: Vec<TargetRequirement>,
    groups: Vec<crate::game::artifacts::action_targets::TargetGroup>, instructions: Vec<Operation>,
) -> CardDefinition {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    let mut entrant = card(id, "Entry Result Fixture", CardType::Creature, ManaColor::Black);
    entrant.mana_cost = Some(fixed_cost(0));
    let mut trigger = fixture_ability(format!("{id}:entry"),
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        targets, instructions);
    trigger.target_groups = groups;
    entrant.abilities.push(trigger);
    entrant
}

#[test]
fn optional_entry_exile_seals_departing_power_and_its_controller_after_restore() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::optional_exile_power_life_body;
    for take_target in [false, true] {
        let other = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            exclude_source: true, ..Default::default()
        }};
        let card_source = target_result_entry_fixture(ISAMARU, vec![],
            vec![TargetGroup::new(TargetGroupId(0), other, TargetCount::Range { minimum: 0, maximum: 1 })],
            optional_exile_power_life_body().to_vec());
        let mut enemy = card(ELVES, "Power Fixture", CardType::Creature, ManaColor::Green);
        enemy.power = Some(3);
        let mut game = v6_game(vec![card_source, enemy], vec![
            fixture_card(ISAMARU, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
        ]);
        let model = stable_object(&game, ELVES);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let entrant = stable_object(&game, ISAMARU);
        let choose = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
        let group = |object| choice("target_group_0",
            vec![ChoiceValue::Target { target: Target::Object { object } }]);
        let wrong = command(&game, A, choose, vec![group(entrant)]);
        let before = snapshot(&game);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(snapshot(&game), before);
        let reply = command(&game, A, choose, if take_target { vec![group(model)] } else { vec![] });
        game.submit(&reply).unwrap();
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(B).unwrap().life, if take_target { 43 } else { 40 });
        assert_eq!(game.state.card(model.id).unwrap().zone,
            if take_target { Zone::Exile } else { Zone::Battlefield });
    }
}

#[test]
fn optional_destruction_pays_only_committed_creature_toughness_after_restore() {
    use crate::game::artifacts::{
        Keyword, instruction::DestroyAllFollowup,
        recipient::{DestructionBatch, OptionalControlled, RecipientRef, RegenerationPolicy},
    };
    for protected in [false, true] {
        let scope = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
        };
        let entrant = target_result_entry_fixture(ISAMARU, vec![TargetRequirement::Object {
            predicate: ObjectPredicate { exclude_source: true, ..scope.clone() },
        }], vec![], vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::DestroyAllWithFollowup {
                batch: DestructionBatch { recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed },
                scope,
                followup: DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness,
            }],
        }}]);
        let mut wrong_target = entrant.clone();
        let TargetRequirement::Object { predicate } = &mut wrong_target.abilities[1].targets[0]
            else { panic!("expected creature predicate"); };
        predicate.exclude_source = false;
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong_target]).is_err());
        let mut enemy = card(ELVES, "Toughness Fixture", CardType::Creature, ManaColor::Green);
        enemy.toughness = Some(5);
        if protected { enemy.keywords = vec![Keyword::Indestructible]; }
        let mut game = v6_game(vec![entrant, enemy], vec![
            fixture_card(ISAMARU, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
        ]);
        let subject = stable_object(&game, ELVES);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let pick = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![target(Target::Object { object: subject })]);
        game.submit(&pick).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let apply = command(&game, A, |action| *action == Action::Choose,
            vec![choice("optional_effect", vec![ChoiceValue::Option { id: "apply".into() }])]);
        game.submit(&apply).unwrap();
        assert_eq!(game.state.player(A).unwrap().life, if protected { 40 } else { 45 });
        assert_eq!(game.state.card(subject.id).unwrap().zone,
            if protected { Zone::Battlefield } else { Zone::Graveyard });
    }
}

#[test]
fn optional_entry_turn_history_modifier_uses_zero_or_one_targets() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::quantity::{
        AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
        TurnMetric, ZoneScope,
    };
    let amount = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }),
                predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }),
        arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() },
    };
    for take_target in [false, true] {
        let entrant = target_result_entry_fixture(ISAMARU, vec![],
            vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
                TargetCount::Range { minimum: 0, maximum: 1 })],
            vec![Operation::ModifyTargetDynamic { target: 0, power: amount.clone(),
                toughness: amount.clone(), keywords: vec![], up_to: Some(1), condition: None }]);
        let mut heal = card(BOLT, "Life Fixture", CardType::Instant, ManaColor::White);
        heal.mana_cost = Some(fixed_cost(0));
        heal.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut game = v6_game(vec![entrant, heal, card(ELVES, "Target Fixture", CardType::Creature, ManaColor::Green)],
            vec![fixture_card(ISAMARU, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
                fixture_card(ELVES, B, Zone::Battlefield)]);
        for id in [BOLT, ISAMARU] {
            let original = stable_object(&game, id);
            let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. }
                if *source == original), vec![]);
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let recipient = stable_object(&game, ELVES);
        let selected = take_target.then(|| choice("target_group_0", vec![
            ChoiceValue::Target { target: Target::Object { object: recipient } },
        ])).into_iter().collect();
        let pick = command(&game, A, |action| matches!(action, Action::ChooseTriggerTargets { .. }), selected);
        game.submit(&pick).unwrap();
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let facts = current_characteristics(&game.state, &game.catalog, recipient).unwrap().unwrap();
        let expected = if take_target { Some(1) } else { Some(2) };
        assert_eq!((facts.power, facts.toughness), (expected, expected));
    }
}

#[test]
fn independent_entry_mill_target_is_required_even_without_a_creature_target() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::optional_destroy_player_mill_body;
    for destroy in [false, true] {
        let entrant = target_result_entry_fixture(ISAMARU, vec![], vec![
            TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
                TargetCount::Range { minimum: 0, maximum: 1 }),
            TargetGroup::new(TargetGroupId(1), TargetRequirement::Player,
                TargetCount::Range { minimum: 1, maximum: 1 }),
        ], optional_destroy_player_mill_body(3).to_vec());
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield)];
        cards.extend((0..4).map(|_| fixture_card(FOREST, B, Zone::Library)));
        let mut game = v6_game(vec![entrant, card(ELVES, "Target Fixture", CardType::Creature, ManaColor::Green),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)], cards);
        let subject = stable_object(&game, ELVES);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let nominate = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
        let before = snapshot(&game);
        let creature = choice("target_group_0", vec![ChoiceValue::Target {
            target: Target::Object { object: subject },
        }]);
        let missing = command(&game, A, nominate, vec![creature.clone()]);
        assert!(game.submit(&missing).is_err());
        assert_eq!(snapshot(&game), before);
        let mut selected = vec![choice("target_group_1", vec![ChoiceValue::Target {
            target: Target::Player { seat: B },
        }])];
        if destroy { selected.insert(0, creature); }
        let reply = command(&game, A, nominate, selected);
        game.submit(&reply).unwrap();
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.objects_in(B, Zone::Library).len(), 1);
        assert_eq!(game.state.card(subject.id).unwrap().zone,
            if destroy { Zone::Graveyard } else { Zone::Battlefield });
    }
}

#[test]
fn printed_special_costs_keep_mana_value_across_cast_payment_and_restore() {
    use crate::game::artifacts::cost::{ExtendedManaCost, parse_special_mana_symbol};
    use crate::game::layers::CharacteristicRead;

    for (printed, forests, mana_value, mana_paid, life_paid) in [
        ("{G/U}", 1, 1, 1, 0),
        ("{2/U}", 2, 2, 2, 0),
        ("{U/P}", 0, 1, 0, 2),
    ] {
        let mut source = v6_card(BOLT, "Special price witness", CardType::Creature, ManaColor::Blue, Some(fixed_cost(0)));
        if printed == "{G/U}" {
            source.colors = vec![ManaColor::Blue, ManaColor::Green];
            source.color_identity = source.colors.clone();
        }
        source.abilities[0].costs = Some(CostSpec {
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![parse_special_mana_symbol(printed).unwrap()],
                x_count: 0,
            }),
            ..Default::default()
        });
        let definitions = vec![source, card(FOREST, "Forest", CardType::Land, ManaColor::Green)];
        let mut cards = vec![fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..forests).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        let mut game = v6_game(definitions, cards);
        let origin = stable_object(&game, BOLT);
        assert_eq!(current_characteristics(&game.state, &game.catalog, origin).unwrap().unwrap().mana_value,
            Some(mana_value));
        let life = game.state.player(A).unwrap().life;
        let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. }
            if *source == origin), vec![]);
        let result = game.submit(&cast).unwrap();
        assert_eq!(game.state.player(A).unwrap().life, life - life_paid);
        assert!(result.events.iter().any(|event| matches!(&event.kind,
            EventKind::SpellCast { spent, facts: Some(facts), .. }
                if spent.iter().sum::<u32>() == mana_paid && facts.mana_value == Some(mana_value))));
        let stack = crate::game::scheduler::stack(&game.state);
        let read = CharacteristicRead::new(&game.state, &game.catalog);
        let t_read = np_rules_actions_targets::host::CharacteristicRead::new(read.state(), read.catalog(), &super::hosts::RuntimeTargetsHost);
        assert_eq!(super::stack_spell_mana_value(&t_read, stack.last().unwrap()).unwrap(), Some(mana_value));
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for actor in [A, B] {
            assert_eq!(pass(&mut game, actor).events, pass(&mut replay, actor).events);
        }
        assert_eq!(game.snapshot(), replay.snapshot());
        let permanent = stable_object(&game, BOLT);
        assert_eq!(game.state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(current_characteristics(&game.state, &game.catalog, permanent).unwrap().unwrap().mana_value,
            Some(mana_value));
    }
}

#[test]
fn printed_symbol_artifacts_decline_undeclared_branches_and_duplicate_x() {
    use crate::game::artifacts::{cost::{ExtendedManaCost, SpecialManaSymbol}, fixture_catalog_v6};
    let mut native = v6_card(BOLT, "Symbol identity witness", CardType::Creature, ManaColor::Blue, Some(fixed_cost(0)));
    native.color_identity = vec![ManaColor::Blue, ManaColor::Green];
    native.abilities[0].costs = Some(CostSpec {
        x_units: 1,
        extended_mana: Some(ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid { left: ManaColor::Green, right: ManaColor::Blue }],
            x_count: 0,
        }),
        ..Default::default()
    });
    fixture_catalog_v6(vec![native.clone()]).unwrap();

    let mut bad = native.clone();
    bad.color_identity = vec![ManaColor::Blue];
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    let mut bad = native.clone();
    bad.abilities[0].costs.as_mut().unwrap().extended_mana.as_mut().unwrap().x_count = 1;
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    let mut bad = native.clone();
    bad.mana_cost = None;
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    let mut bad = native;
    bad.abilities[0].costs.as_mut().unwrap().extended_mana.as_mut().unwrap().symbols[0] =
        SpecialManaSymbol::Phyrexian { color: ManaColor::Blue, life_cost: 1 };
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    assert!(SpecialManaSymbol::Twobrid { generic: 3, color: ManaColor::Blue }.validate().is_err());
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

#[test]
fn fixed_bestow_pays_targets_enters_and_reverts_through_commands() {
    use crate::game::artifacts::{ContinuousModifier, fixture_ability};
    use crate::game::layers::{Modifier, current_characteristics};
    use crate::game::state::AttachmentTarget;

    const HELIOD: &str = "182c9af9-d867-4848-ab36-ac7b1914f41a";
    const SPITEFUL: &str = "e7e60afe-5ddf-406b-86e1-e82e2a660432";
    const SWAMP: &str = "5676079f-6009-4e77-8e31-4d3d2f6a5b70";

    for (id, name, color, land, land_name, generic, bonus, base, printed_generic, subtype) in [
        (HELIOD, "Heliod's Emissary", ManaColor::White, PLAINS, "Plains", 6u16, 3, 3, 3, "Elk"),
        (SPITEFUL, "Spiteful Returned", ManaColor::Black, SWAMP, "Swamp", 3u16, 1, 1, 1, "Zombie"),
    ] {
        let mut subject = card(id, name, CardType::Creature, color);
        subject.card_types.insert(0, CardType::Enchantment);
        subject.power = Some(base);
        subject.toughness = Some(base);
        subject.subtypes = vec![subtype.into()];
        subject.mana_cost.as_mut().unwrap().generic = printed_generic;
        let alternate = ManaCost { generic, colored: subject.mana_cost.unwrap().colored };
        subject.abilities.push(fixture_ability(
            format!("{id}:cast:bestow"),
            AbilityKind::CastPermission { permission: CastPermission::Bestow { mana: alternate } },
            vec![], vec![],
        ));
        subject.abilities.push(fixture_ability(
            format!("{id}:bonus"),
            AbilityKind::Continuous { modifier: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: crate::game::artifacts::attachment::creature_predicate(
                        crate::game::artifacts::ControllerRelation::Any, false,
                    ),
                },
                modifier: Modifier {
                    power: bonus, toughness: bonus, granted_abilities: vec![], keywords: vec![],
                    remove_keywords: vec![], protection: vec![],
                },
            }},
            vec![], vec![],
        ));
        let mut removal = card(BOLT, "Lethal response", CardType::Instant, ManaColor::Red);
        removal.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        removal.abilities[0].instructions = vec![Operation::Damage { amount: 6, target: 0 }];
        let setup = |lands: u16, has_host: bool| {
            let mut fixtures = vec![
                fixture_card(id, A, Zone::Hand),
                fixture_card(BOLT, B, Zone::Hand),
                fixture_card(MOUNTAIN, B, Zone::Battlefield),
            ];
            if has_host {
                fixtures.push(fixture_card(ELVES, A, Zone::Battlefield));
            }
            fixtures.extend((0..lands).map(|_| fixture_card(land, A, Zone::Battlefield)));
            v6_game(vec![
                subject.clone(), removal.clone(),
                card(ELVES, "Host", CardType::Creature, ManaColor::Green),
                card(land, land_name, CardType::Land, color),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ], fixtures)
        };
        let bestow_offer = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::Bestow);
        for (lands, host) in [(generic, true), (generic + 1, false)] {
            let game = setup(lands, host);
            let offers = decision(&game, A).offers;
            assert!(offers.iter().any(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Printed)));
            assert!(!offers.iter().any(bestow_offer));
        }
        for leaves_before_resolution in [false, true] {
            let mut game = setup(generic + 1, true);
            let host = stable_object(&game, ELVES);
            let request = |game: &Game, choices: Vec<ChoiceInput>| {
                let pending = decision(game, A);
                let offer = pending.offers.iter().find(|offer| bestow_offer(offer)).unwrap();
                Command {
                    pilot: A, expected_revision: pending.revision, decision_id: pending.id,
                    offer_id: offer.id, selection: Selection { choices },
                }
            };
            let method = || choice("cast_method", vec![ChoiceValue::Option { id: "bestow".into() }]);
            let land_object = stable_object(&game, land);
            for choices in [
                vec![method()],
                vec![method(), target(Target::Object { object: land_object })],
            ] {
                let before = snapshot(&game);
                assert!(game.submit(&request(&game, choices)).is_err());
                assert_eq!(snapshot(&game), before);
            }
            let cast = request(&game, vec![method(), target(Target::Object { object: host })]);
            let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            assert_eq!(game.submit(&cast).unwrap().events, replay.submit(&cast).unwrap().events);
            assert_eq!(snapshot(&game), snapshot(&replay));
            let stack_source = stable_object(&game, id);
            let entry = &crate::game::scheduler::stack(&game.state)[0];
            let paid = entry.paid_cost.as_ref().unwrap();
            assert_eq!(paid.declaration.cast_method, CastMethod::Bestow);
            assert_eq!(paid.mana_spent[color.index()], u32::from(generic) + 1);
            let facts = current_characteristics(&game.state, &game.catalog, stack_source).unwrap().unwrap();
            assert_eq!((facts.zone, facts.types, facts.subtypes, facts.power),
                (Zone::Stack, vec![CardType::Enchantment], vec!["Aura".to_owned()], None));
            assert_eq!(facts.mana_value, Some(u32::from(printed_generic) + 1));
            game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            let destroy = |game: &mut Game| {
                let damage = command(game, B, |action| matches!(action, Action::Cast { ability,.. }
                    if ability == &format!("{BOLT}:spell")), vec![target(Target::Object { object: host })]);
                game.submit(&damage).unwrap();
                for _ in 0..2 {
                    let actor = game.decision_owner().unwrap();
                    pass(game, actor);
                }
                assert!(game.state.object(host).is_err());
            };
            if leaves_before_resolution {
                pass(&mut game, A);
                destroy(&mut game);
            }
            for _ in 0..2 {
                let actor = game.decision_owner().unwrap();
                pass(&mut game, actor);
            }
            assert!(game.state.object(stack_source).is_err());
            let entered = stable_object(&game, id);
            assert_eq!(entered.incarnation, stack_source.incarnation + 1);
            let card = game.state.object(entered).unwrap();
            assert_eq!(card.zone, Zone::Battlefield);
            if !leaves_before_resolution {
                assert_eq!(card.attached_to, Some(AttachmentTarget::Object(host)));
                let facts = current_characteristics(&game.state, &game.catalog, host).unwrap().unwrap();
                assert_eq!((facts.power, facts.toughness), (Some(2 + bonus), Some(2 + bonus)));
                game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
                pass(&mut game, A);
                destroy(&mut game);
            }
            let survivor = game.state.object(entered).unwrap();
            assert_eq!((survivor.zone, survivor.attached_to), (Zone::Battlefield, None));
            let facts = current_characteristics(&game.state, &game.catalog, entered).unwrap().unwrap();
            assert!(facts.has_type(CardType::Creature));
            assert_eq!((facts.subtypes, facts.power, facts.toughness),
                (vec![subtype.to_owned()], Some(base), Some(base)));
            Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        }
    }
}

#[test]
fn controller_upkeep_payment_round_trips_pay_decline_and_insufficient_mana() {
    use crate::game::artifacts::instruction::DelayedScheduleTiming;
    use crate::game::artifacts::{RecipientRef, TriggerEvent};
    use crate::game::state::GameResult;
    const ID: &str = "46000000-0000-0000-0000-000000000064";

    for (lands, pay) in [(3, true), (3, false), (1, false)] {
        let mut spell = card(ID, "Upkeep obligation", CardType::Instant, ManaColor::Red);
        let mut companion = spell.abilities[0].clone();
        companion.id = format!("{ID}:delayed:0");
        companion.kind = AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary };
        companion.instructions = vec![Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost { generic: 2, colored: [0, 0, 0, 1, 0, 0] },
            then_body: Vec::new(),
            else_body: vec![Operation::LoseOnUnpaidUpkeep],
        }];
        spell.abilities[0].instructions = vec![Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::NextOwnUpkeep,
            ability_id: companion.id.clone(),
            bind_source: false,
            object_binding: None,
        }];
        spell.abilities.push(companion);
        let mut cards = vec![fixture_card(ID, A, Zone::Hand)];
        cards.extend((0..lands).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        for seat in [A, B] {
            cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, seat, Zone::Library)));
        }
        let mut game = v6_game(vec![spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
        let cast = command(&game, A, |a| matches!(a, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        for _ in 0..60 {
            let seat = game.decision_owner().unwrap();
            if decision(&game, seat).offers.iter().any(|o| o.choices.iter()
                .any(|slot| slot.id == "resolution_payment"))
            {
                break;
            }
            pass(&mut game, seat);
        }
        let issued = decision(&game, A);
        assert_eq!(game.state.turn_sequence(), 3);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let slot = issued.offers.iter().flat_map(|o| &o.choices)
            .find(|s| s.id == "resolution_payment").unwrap();
        assert_eq!(slot.options.contains(&ChoiceValue::Option { id: "pay".into() }), lands == 3);
        let answer = |id: &str| command(&game, A, |a| *a == Action::Choose, vec![ChoiceInput {
            slot: "resolution_payment".into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }]);
        let response = answer(if pay { "pay" } else { "decline" });
        let foreign = Command { pilot: B, ..response.clone() };
        reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let outcome = game.submit(&response).unwrap();
        assert_eq!(outcome.events, restored.submit(&response).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.result(), (!pay).then_some(GameResult::Winner(B)));
        assert_eq!(outcome.events.iter().filter(|row|
            matches!(row.kind, EventKind::ResolutionManaPaid { payer: A, .. })).count(), usize::from(pay));
    }
}

// Synthetic mechanism witness. The full card suite must use real projected definitions.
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
    matches!(action, Action::TurnFaceUp { .. })
}

fn manifested_game(hidden: CardDefinition, mountains: usize, on_turn: bool) -> Game {
    manifested_game_with_mana(
        hidden, mountains, on_turn, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    )
}

fn manifested_game_with_mana(
    mut hidden: CardDefinition, producers: usize, on_turn: bool, mana: CardDefinition,
) -> Game {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

    let mut manifest = v6_card(BOLT, "Manifest", CardType::Sorcery, ManaColor::Red, Some(fixed_cost(0)));
    manifest.abilities[0].instructions = vec![Operation::ManifestTop];
    if on_turn {
        let mut trigger = hidden.abilities[0].clone();
        trigger.id = format!("{}:on_turn", hidden.id);
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Source,
                    actor: PlayerRelation::Controller,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        };
        trigger.instructions = vec![Operation::GainLife { amount: 2 }];
        hidden.abilities.push(trigger);
    }
    let mut instant = v6_card(ELVES, "Respond", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    instant.keywords.push(crate::game::artifacts::Keyword::SplitSecond);
    instant.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut cards = vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(ELVES, B, Zone::Hand),
        fixture_card(&hidden.id, A, Zone::Library),
    ];
    cards.extend((0..producers).map(|_| fixture_card(&mana.id, A, Zone::Battlefield)));
    let mut game = v6_game(
        vec![manifest, hidden, instant, mana],
        cards,
    );
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    game
}

#[test]
fn manifest_dread_private_choice_replays_graveyard_successor_and_paid_flip() {
    use crate::game::artifacts::instruction::{
        ChooseGraveyardReturnSpec, GraveyardReturnActor, GraveyardReturnDestination,
    };
    use crate::game::state::FaceDownForm;

    let mut dread = v6_card(BOLT, "Dread witness", CardType::Sorcery, ManaColor::Red, Some(fixed_cost(0)));
    dread.abilities[0].instructions = vec![
        Operation::ManifestDread,
        Operation::ChooseGraveyardCardToZone { spec: Box::new(ChooseGraveyardReturnSpec {
            actor: GraveyardReturnActor::Controller,
            destination: GraveyardReturnDestination::Hand,
            types_any: vec![CardType::Artifact, CardType::Battle, CardType::Creature,
                CardType::Enchantment, CardType::Land, CardType::Planeswalker],
            types_all: vec![],
            alternate_subtype: None,
            excluded_creature_subtype: None,
            mana_value_max: None,
            total_mana_value_max: None,
            max_count: Some(1),
            tapped: false,
            optional: true,
            greatest_power_only: false,
            different_names: false,
            draw_if_none_returned: false,
        }) },
    ];
    let mut game = v6_game(vec![
        dread,
        card(TURN_TEST_CARD, "Face-down witness", CardType::Creature, ManaColor::Red),
        card(ELVES, "Returned witness", CardType::Creature, ManaColor::Green),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Library),
        fixture_card(TURN_TEST_CARD, A, Zone::Library),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
    ]);
    let chosen = stable_object(&game, TURN_TEST_CARD);
    let other = stable_object(&game, ELVES);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let pending = decision(&game, A);
    let [offer] = pending.offers.as_slice() else { panic!("one Manifest Dread choice") };
    let [slot] = offer.choices.as_slice() else { panic!("one inspected top-two slot") };
    let value = |object| ChoiceValue::Target { target: Target::Object { object } };
    assert_eq!((slot.min, slot.max), (1, 1));
    assert_eq!(slot.options.len(), 2);
    assert!(slot.options.contains(&value(chosen)) && slot.options.contains(&value(other)));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());
    assert!(!game.state.library_known_to(B, chosen));

    let pick = command(&game, A, |action| *action == Action::Choose,
        vec![choice(&slot.id, vec![value(chosen)])]);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    reject_unchanged(&mut restored, &Command { pilot: B, ..pick.clone() }, ErrorCode::ForeignPilot);
    assert_eq!(restored.submit(&pick).unwrap().events, game.submit(&pick).unwrap().events);
    assert_eq!(snapshot(&restored), snapshot(&game));
    let face_down = stable_object(&restored, TURN_TEST_CARD);
    let graveyard = stable_object(&restored, ELVES);
    assert_eq!(restored.state.face_down_form(face_down), Some(FaceDownForm::Manifest));
    assert_eq!(restored.state.object(graveyard).unwrap().zone, Zone::Graveyard);
    for viewer in [Viewer::Seat(B), Viewer::Spectator] {
        let view = restored.observe(viewer).unwrap();
        let card = view.players.iter().flat_map(|p| p.battlefield.iter())
            .find(|card| card.reference == face_down).unwrap();
        assert!(card.face_down && card.name.is_none() && card.definition.is_none());
    }
    let followup = decision(&restored, A);
    let [offer] = followup.offers.as_slice() else { panic!("one graveyard return choice") };
    let [slot] = offer.choices.as_slice() else { panic!("one graveyard return slot") };
    assert_eq!(slot.options, vec![value(graveyard), ChoiceValue::Option { id: "decline".into() }]);
    let mut declined = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    let decline = command(&declined, A, |action| *action == Action::Choose,
        vec![choice(&slot.id, vec![ChoiceValue::Option { id: "decline".into() }])]);
    declined.submit(&decline).unwrap();
    assert_eq!(declined.state.card(other.id).unwrap().zone, Zone::Graveyard);
    let mut resumed = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    let recover = command(&resumed, A, |action| *action == Action::Choose,
        vec![choice(&slot.id, vec![value(graveyard)])]);
    resumed.submit(&recover).unwrap();
    assert_eq!(resumed.state.card(other.id).unwrap().zone, Zone::Hand);

    let priority = decision(&resumed, A);
    let flip = priority.offers.iter().find(|offer|
        offer.action == Action::TurnFaceUp { source: face_down }).unwrap();
    let price = current_quote(&resumed, A, flip, vec![]).unwrap().price.unwrap();
    assert_eq!((price.generic, price.colored), (0, [0, 0, 0, 1, 0, 0]));
    let turn = command(&resumed, A, turn_witness_action, vec![]);
    resumed.submit(&turn).unwrap();
    let card = resumed.state.object(face_down).unwrap();
    assert!(!card.face_down);
    assert_eq!(card.definition, TURN_TEST_CARD);
}

#[test]
fn tap_free_life_payment_keeps_its_graveyard_only_lot() {
    use crate::game::artifacts::{ManaSpendRestriction, fixture_ability};
    let mut source = v6_card(TURN_TEST_CARD, "Life paid mana fixture", CardType::Creature,
        ManaColor::Black, Some(fixed_cost(1)));
    let mut mana = ActivationSpec::from_v1(ManaColor::Colorless);
    mana.cost.tap_source = false;
    mana.cost.life_payment = 1;
    mana.spend_restriction = Some(ManaSpendRestriction::SpellFromZone(Zone::Graveyard));
    source.abilities.push(fixture_ability(format!("{TURN_TEST_CARD}:mana"),
        AbilityKind::Activated { activation: mana }, vec![], vec![]));
    let mut game = v6_game(vec![source], vec![fixture_card(TURN_TEST_CARD, A, Zone::Battlefield)]);
    let reference = stable_object(&game, TURN_TEST_CARD);
    let act = command(&game, A, |action| matches!(action, Action::Activate { source, .. } if *source == reference), vec![]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let result = game.submit(&act).unwrap();
    assert_eq!(replay.submit(&act).unwrap().events, result.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert_eq!(game.state.player(A).unwrap().life, 39);
    assert!(!game.state.object(reference).unwrap().tapped);
    let lots = game.state.mana_source_lots(A).unwrap();
    let [lot] = lots else { panic!("expected one life-paid mana lot"); };
    assert_eq!(lot.source, reference);
    assert_eq!(lot.bundle, [0,0,0,0,0,1]);
    assert_eq!(lot.restriction, Some(ManaSpendRestriction::SpellFromZone(Zone::Graveyard)));
    let price = Price::new(&fixed_cost(1), 0);
    let window = |origin| PaymentWindow::for_player(
        &game.state, game.state.player(A).unwrap(), &game.catalog,
        SpendScope::Context(resources::SpendContext::spell([CardType::Sorcery], [], origin, false)),
        price, &[], None, false,
    ).unwrap();
    assert!(!window(Zone::Hand).payable());
    assert!(window(Zone::Graveyard).payable());
}

#[test]
fn turn_face_up_restricted_mana_is_paid_from_the_actual_producer() {
    use crate::game::artifacts::ManaSpendRestriction;
    let hidden = v6_card(TURN_TEST_CARD, "Hidden witness", CardType::Creature,
        ManaColor::Red, Some(ManaCost { generic: 0, colored: [0,0,0,1,0,0] }));
    let mut land = card(MOUNTAIN, "Face-up mana", CardType::Land, ManaColor::Red);
    land.basic = false;
    land.subtypes.clear();
    let AbilityKind::Activated { activation } = &mut land.abilities[0].kind else { unreachable!() };
    activation.spend_restriction = Some(ManaSpendRestriction::FaceUpPermanent);
    let mut game = manifested_game_with_mana(hidden, 1, false, land);
    let producer = stable_object(&game, MOUNTAIN);
    let face = stable_object(&game, TURN_TEST_CARD);
    let turn = command(&game, A, turn_witness_action, vec![]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let result = game.submit(&turn).unwrap();
    assert_eq!(replay.submit(&turn).unwrap().events, result.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(!game.state.object(face).unwrap().face_down);
    assert!(game.state.object(producer).unwrap().tapped);
    assert!(result.events.iter().any(|event| matches!(&event.kind,
        crate::game::events::EventKind::TurnedFaceUp { permanent, spent_sources, .. }
            if *permanent == face && spent_sources.iter().any(|lot| lot.source == producer))));
    assert!(!SpendScope::CreatureSpell.permits_restriction(&ManaSpendRestriction::FaceUpPermanent));
    assert!(!SpendScope::Other.permits_restriction(&ManaSpendRestriction::FaceUpPermanent));
}

#[test]
fn manifest_special_action_is_private_paid_in_place_and_replays_trigger() {
    let cost = ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] };
    let hidden = v6_card(TURN_TEST_CARD, "Hidden witness", CardType::Creature, ManaColor::Red, Some(cost));
    let mut game = manifested_game(hidden, 2, true);
    let reference = stable_object(&game, TURN_TEST_CARD);
    assert_eq!(game.state.face_down_form(reference), Some(crate::game::state::FaceDownForm::Manifest));
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.player(A).unwrap().life, 40);
    for viewer in [Viewer::Seat(B), Viewer::Spectator] {
        let view = game.observe(viewer).unwrap();
        assert!(view.decision.is_none());
        let face = view.players.iter().flat_map(|p| p.battlefield.iter())
            .find(|card| card.reference == reference).unwrap();
        assert!(face.face_down && face.name.is_none() && face.definition.is_none());
        assert_eq!((face.power, face.toughness), (Some(2), Some(2)));
    }
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer|
        offer.action == Action::TurnFaceUp { source: reference }).unwrap();
    let quote = current_quote(&game, A, offer, vec![]).unwrap();
    assert!(quote.can_finish);
    let price = quote.price.unwrap();
    assert_eq!((price.generic, price.colored), (1, [0, 0, 0, 1, 0, 0]));
    let turn = command(&game, A, turn_witness_action, vec![]);
    let request = PaymentQuoteRequest {
        expected_revision: turn.expected_revision,
        decision_id: turn.decision_id,
        offer_id: turn.offer_id,
        prefix: Selection::default(),
    };
    assert!(game.quote_payment(Viewer::Seat(B), &request).is_err());
    assert!(game.quote_payment(Viewer::Spectator, &request).is_err());
    reject_unchanged(&mut game, &Command { pilot: B, ..turn.clone() }, ErrorCode::ForeignPilot);
    let before = snapshot(&game);
    let invalid = command(&game, A, turn_witness_action, vec![manual()]);
    assert!(game.submit(&invalid).is_err());
    assert_eq!(snapshot(&game), before);

    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let result = game.submit_with_declared_price(&turn, Some(price)).unwrap();
    assert_eq!(replay.submit(&turn).unwrap().events, result.events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    reject_unchanged(&mut game, &turn, ErrorCode::StaleRevision);
    assert_eq!(game.decision_owner(), Some(A));
    assert_eq!(stable_object(&game, TURN_TEST_CARD), reference);
    assert_eq!(game.state.face_down_form(reference), None);
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    assert_eq!(game.state.cards().filter(|card| card.definition == MOUNTAIN && card.tapped).count(), 2);
    let shown = game.observe(Viewer::Seat(B)).unwrap();
    assert!(shown.players.iter().flat_map(|p| p.battlefield.iter()).any(|card|
        card.reference == reference && !card.face_down && card.definition.as_deref() == Some(TURN_TEST_CARD)
    ));
    assert_eq!(shown.stack.len(), 1);
    assert_eq!(shown.stack[0].kind, StackKind::TriggeredAbility);
    let turns: Vec<_> = result.events.iter().filter(|row| matches!(&row.kind,
        EventKind::TurnedFaceUp {
            permanent, controller: A, spent: [0, 0, 0, 2, 0, 0], facts, ..
        } if *permanent == reference && facts.reference == reference
    )).collect();
    assert_eq!(turns.len(), 1);
    assert_eq!(turns[0].cause, game.state.manifest_origin(reference));
    assert!(!result.events.iter().any(|row| matches!(row.kind,
        EventKind::ZoneChanged { .. } | EventKind::SpellCast { .. } | EventKind::AbilityActivated { .. }
    )));
    let discoveries: Vec<_> = result.events.iter().filter_map(|row| match &row.kind {
        EventKind::TriggerDiscovered { occurrence } => Some(occurrence),
        _ => None,
    }).collect();
    assert_eq!(discoveries.len(), 1);
    let trigger = discoveries[0];
    assert_eq!(trigger.cause, turns[0].id);
    assert_eq!(trigger.context, crate::game::events::TriggerContext::TurnedFaceUp {
        event: turns[0].id, permanent: reference,
    });
    crate::game::events::validate_trigger_receipt(&game.state, &game.catalog, trigger).unwrap();
    let mut forged = (*trigger).clone();
    forged.context = crate::game::events::TriggerContext::Entry { permanent: reference };
    assert!(crate::game::events::validate_trigger_receipt(&game.state, &game.catalog, &forged).is_err());
    let mut saved = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        let advance = command(&game, actor, |action| *action == Action::Pass, vec![]);
        assert_eq!(game.submit(&advance).unwrap().events, saved.submit(&advance).unwrap().events);
    }
    assert_eq!(snapshot(&game), snapshot(&saved));
    assert_eq!(game.state.player(A).unwrap().life, 42);
    assert!(!decision(&game, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
}

#[test]
fn manifest_from_hand_uses_its_private_choice_and_restores_the_paid_turn() {
    let mut source = v6_card(STONE, "Manifest from hand", CardType::Artifact, ManaColor::Red,
        Some(fixed_cost(1)));
    source.abilities.push(activated(STONE, "manifest", ActivationCost {
        mana: fixed_cost(0), tap_source: true, untap_source: false, sacrifice_source: false,
        exile_source: false, discard_source: false, life_payment: 0, loyalty_delta: None,
        crew_power: None, energy_payment: 0, selected_cost: None, station: None,
    }, ActivationResult::Stack, vec![Operation::ManifestHand]));
    let hidden = v6_card(TURN_TEST_CARD, "Hand creature", CardType::Creature, ManaColor::Red,
        Some(fixed_cost(1)));
    let mut game = v6_game(vec![source, hidden, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(STONE, A, Zone::Battlefield), fixture_card(TURN_TEST_CARD, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
    let activate = command(&game, A, |a| matches!(a, Action::Activate { ability, .. }
        if ability.ends_with(":manifest")), vec![]);
    game.submit(&activate).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let selected = stable_object(&game, TURN_TEST_CARD);
    let choose = command(&game, A, |a| *a == Action::Choose, vec![choice(
        crate::game::scheduler::replies::SELECTION_CARDS,
        vec![ChoiceValue::Target { target: Target::Object { object: selected } }],
    )]);
    for viewer in [Viewer::Seat(B), Viewer::Spectator] {
        assert!(game.observe(viewer).unwrap().decision.is_none());
    }
    reject_unchanged(&mut game, &Command { pilot: B, ..choose.clone() }, ErrorCode::ForeignPilot);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let entered = game.submit(&choose).unwrap();
    assert_eq!(entered.events, replay.submit(&choose).unwrap().events);
    let arrival = stable_object(&game, TURN_TEST_CARD);
    assert_ne!(selected, arrival);
    assert!(entered.events.iter().any(|row| matches!(row.kind, EventKind::ZoneChanged {
        from: None, origin: Zone::Hand, destination: Zone::Battlefield, to: Some(actual), ..
    } if actual == arrival)));
    let public = game.observe(Viewer::Spectator).unwrap();
    assert!(public.players.iter().flat_map(|p| &p.battlefield).any(|card|
        card.reference == arrival && card.face_down && card.definition.is_none()));
    let turn = command(&game, A, turn_witness_action, vec![]);
    let turned = game.submit(&turn).unwrap();
    assert_eq!(turned.events, replay.submit(&turn).unwrap().events);
    assert_eq!(game.state.object(arrival).unwrap().reference(), arrival);
    assert!(turned.events.iter().any(|row| matches!(row.kind, EventKind::TurnedFaceUp {
        permanent, controller: A, spent: [0, 0, 0, 1, 0, 0], ..
    } if permanent == arrival)));
    assert_eq!(game.state.face_down_form(arrival), None);
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&game), snapshot(&restored));

    let mut invalid = serde_json::to_value(game.snapshot()).unwrap();
    let mut changed = false;
    for row in invalid["state"]["events"]["journal"].as_array_mut().unwrap() {
        let event = &mut row["kind"];
        if event["kind"] == "zone_changed" && event["data"]["origin"] == "hand"
            && event["data"]["destination"] == "battlefield"
        {
            event["data"]["origin"] = serde_json::json!("graveyard");
            changed = true;
        }
    }
    assert!(changed);
    assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(invalid).unwrap()).is_err());
}

#[test]
fn manifest_special_action_distinguishes_free_unpayable_and_noncreature_cards() {
    let creature = |cost| v6_card(
        TURN_TEST_CARD, "Manifest witness", CardType::Creature, ManaColor::Red, cost,
    );
    for hidden in [
        creature(None),
        creature(Some(fixed_cost(2))),
        v6_card(TURN_TEST_CARD, "White creature", CardType::Creature, ManaColor::White,
            Some(ManaCost { generic: 0, colored: [1, 0, 0, 0, 0, 0] })),
        v6_card(TURN_TEST_CARD, "Artifact", CardType::Artifact, ManaColor::Red, Some(fixed_cost(0))),
    ] {
        let game = manifested_game(hidden, 1, false);
        assert!(game.state.object(stable_object(&game, TURN_TEST_CARD)).unwrap().face_down);
        assert!(!decision(&game, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
    }
    let mut game = manifested_game(creature(Some(fixed_cost(0))), 0, false);
    let source = stable_object(&game, TURN_TEST_CARD);
    assert!(game.state.manifest_turn_price(&game.catalog, B, source).is_none());
    let special = command(&game, A, turn_witness_action, vec![]);
    game.submit(&special).unwrap();
    assert_eq!(game.decision_owner(), Some(A));
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.face_down_form(source), None);
    let mut tampered = serde_json::to_value(game.snapshot()).unwrap();
    let rows = tampered["state"]["events"]["journal"].as_array_mut().unwrap();
    let row = rows.iter_mut().find(|row| row["kind"]["kind"] == "turned_face_up").unwrap();
    row["kind"]["data"]["spent"][0] = serde_json::json!(1);
    let bad = serde_json::from_value(tampered).unwrap();
    assert!(Game::restore(Arc::clone(&game.catalog), bad).is_err());
}

#[test]
fn manifest_special_action_follows_live_control_and_requires_the_original_incarnation() {
    let hidden = v6_card(TURN_TEST_CARD, "Controlled creature", CardType::Creature,
        ManaColor::Red, Some(fixed_cost(0)));
    let mut game = manifested_game(hidden, 0, false);
    let source = stable_object(&game, TURN_TEST_CARD);
    let stale = ObjectRef { incarnation: source.incarnation + 1, ..source };
    assert!(game.state.manifest_turn_price(&game.catalog, A, stale).is_none());
    game.state.change_control(source, B).unwrap();
    crate::game::events::emit(&mut game.state, EventKind::ControlChanged {
        permanent: source, owner: A, previous: A, controller: B,
    }).unwrap();
    assert!(game.state.manifest_turn_price(&game.catalog, A, source).is_none());
    assert_eq!(game.state.manifest_turn_price(&game.catalog, B, source), Some(fixed_cost(0)));
    assert!(!decision(&game, A).offers.iter().any(|offer| turn_witness_action(&offer.action)));
    pass(&mut game, A);
    let turn = command(&game, B, turn_witness_action, vec![]);
    game.submit(&turn).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let live = game.state.object(source).unwrap();
    assert_eq!((live.owner, live.controller, live.face_down), (A, B, false));
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn manifest_special_action_preserves_an_existing_split_second_stack() {
    let hidden = v6_card(TURN_TEST_CARD, "Responding creature", CardType::Creature,
        ManaColor::Red, Some(fixed_cost(0)));
    let mut game = manifested_game(hidden, 0, false);
    pass(&mut game, A);
    let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, B);
    let pending = game.observe(Viewer::Seat(A)).unwrap();
    assert_eq!(pending.stack.len(), 1);
    let turn = command(&game, A, turn_witness_action, vec![]);
    game.submit(&turn).unwrap();
    assert_eq!(game.decision_owner(), Some(A));
    let after = game.observe(Viewer::Seat(A)).unwrap();
    assert_eq!(after.stack.len(), 1);
    assert_eq!(after.stack[0].kind, StackKind::Spell);
    assert_eq!(game.state.player(B).unwrap().life, 40);
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(B).unwrap().life, 41);
}

#[test]
fn manifest_special_action_rejects_spell_and_ability_only_mana() {
    use crate::game::artifacts::ManaSpendRestriction;
    let scope = SpendScope::Context(resources::SpendContext::SPECIAL_ACTION);
    assert!(!scope.permits_restriction(&ManaSpendRestriction::AbilityAny));
    assert!(!scope.permits_restriction(&ManaSpendRestriction::CreatureSpellOnly));
    assert!(scope.permits_restriction(&ManaSpendRestriction::NonartifactSpellProhibited));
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
#[ignore = "requires the separate Morph casting and turn-up cost route"]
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
#[ignore = "requires the separate Morph casting and turn-up cost route"]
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

fn evoke_fixture_card(permission: CastPermission, other_entry_trigger: bool) -> CardDefinition {
    use crate::game::artifacts::{fixture_ability, TriggerEvent};
    use crate::game::artifacts::cast_permissions::evoke_entry_subscription;

    let mut evoke = card(ISAMARU, "Evoke witness", CardType::Creature, ManaColor::Red);
    evoke.abilities.extend([
        fixture_ability(
            format!("{ISAMARU}:evoke"),
            AbilityKind::CastPermission { permission },
            vec![],
            vec![],
        ),
        fixture_ability(
            format!("{ISAMARU}:evoke:evoke-entry"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(evoke_entry_subscription()),
            },
            vec![],
            vec![Operation::SacrificeSourceByCurrentController],
        ),
    ]);
    if other_entry_trigger {
        evoke.abilities.push(fixture_ability(
            format!("{ISAMARU}:etb"),
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            vec![],
            vec![Operation::GainLife { amount: 2 }],
        ));
    }
    evoke
}

fn evoke_cast(game: &Game, route: OfferedCastRoute, choices: Vec<ChoiceInput>) -> Command {
    let pending = decision(game, A);
    let offer = pending.offers.iter()
        .find(|offer| offered_cast_route(offer) == Some(route)).unwrap();
    Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

#[test]
fn fixed_mana_evoke_keeps_a_response_window_and_uses_current_controller() {
    let evoke = evoke_fixture_card(CastPermission::Evoke {
        mana: ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] },
        extended_mana: None,
    }, false);
    let setup = |lands| {
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Hand)];
        cards.extend((0..lands).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        v6_game(vec![evoke.clone(), card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards)
    };
    let short = setup(1);
    let routes = decision(&short, A).offers.iter().filter_map(offered_cast_route).collect::<Vec<_>>();
    assert!(routes.contains(&OfferedCastRoute::Printed));
    assert!(!routes.contains(&OfferedCastRoute::Evoke));

    let mut printed = setup(2);
    printed.submit(&evoke_cast(&printed, OfferedCastRoute::Printed, vec![])).unwrap();
    pass(&mut printed, A);
    pass(&mut printed, B);
    assert!(crate::game::scheduler::stack(&printed.state).is_empty());
    assert_eq!(printed.state.object(stable_object(&printed, ISAMARU)).unwrap().zone, Zone::Battlefield);

    let mut game = setup(2);
    game.submit(&evoke_cast(&game, OfferedCastRoute::Evoke, vec![])).unwrap();
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let paid = entry.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::Evoke);
    assert_eq!(paid.mana_spent[ManaColor::Red.index()], 2);
    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().declaration.cast_method = CastMethod::Printed;
    assert!(validate_cast_method_receipt(
        &game.state, &game.catalog, &forged, evoke.spell_ability().unwrap(), Zone::Hand,
    ).is_err());

    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let permanent = stable_object(&game, ISAMARU);
    let [trigger] = crate::game::scheduler::stack(&game.state) else {
        panic!("evoke must create a trigger on the stack");
    };
    assert_eq!(trigger.object.kind, StackKind::TriggeredAbility);
    assert_eq!(trigger.object.source, Some(permanent));
    assert_eq!(game.state.object(permanent).unwrap().zone, Zone::Battlefield);

    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    crate::game::events::change_permanent_control(&mut game.state, permanent, B).unwrap();
    assert_eq!(game.state.object(permanent).unwrap().controller, B);
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(crate::game::events::journal(&game.state).iter().any(|event| matches!(
        &event.kind,
        EventKind::ZoneChanged {
            from: Some(source), origin: Zone::Battlefield, to: Some(arrival),
            destination: Zone::Graveyard, details: Some(details), ..
        } if *source == permanent && details.sacrificed
            && game.state.object(*arrival).is_ok_and(|card| card.owner == A)
    )));
}

#[test]
fn hand_exile_evoke_binds_color_and_joins_other_entry_triggers() {
    let evoke = evoke_fixture_card(CastPermission::EvokeHandExile {
        mana: ManaCost { generic: 0, colored: [0; 6] },
        exile_hand_color: ManaColor::Red,
    }, true);
    let mut pitch = card(BOLT, "Red pitch", CardType::Instant, ManaColor::Red);
    pitch.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    pitch.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];
    let mut game = v6_game(
        vec![
            evoke.clone(),
            pitch,
            card(ELVES, "Green card", CardType::Creature, ManaColor::Green),
        ],
        vec![
            fixture_card(ISAMARU, A, Zone::Hand),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(BOLT, B, Zone::Hand),
            fixture_card(ELVES, A, Zone::Hand),
        ],
    );
    let object = game.state.cards().find(|card| card.definition == BOLT && card.owner == A)
        .unwrap().reference();
    let other = game.state.cards().find(|card| card.definition == BOLT && card.owner == B)
        .unwrap().reference();
    let source = stable_object(&game, ISAMARU);
    let wrong_color = stable_object(&game, ELVES);
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer|
        offered_cast_route(offer) == Some(OfferedCastRoute::Evoke)).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.options.contains(&ChoiceValue::CostObject { object }))
        .unwrap();
    assert_eq!((slot.min, slot.max), (1, 1));
    assert_eq!(slot.options, vec![ChoiceValue::CostObject { object }]);
    for bad in [other, source, wrong_color] {
        let before = snapshot(&game);
        let bad = evoke_cast(&game, OfferedCastRoute::Evoke, vec![
            choice(&slot.id, vec![ChoiceValue::CostObject { object: bad }]),
        ]);
        assert!(game.submit(&bad).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let valid = evoke_cast(&game, OfferedCastRoute::Evoke, vec![
        choice(&slot.id, vec![ChoiceValue::CostObject { object }]),
    ]);
    game.submit(&valid).unwrap();
    assert_eq!(game.state.card(object.id).unwrap().zone, Zone::Exile);
    assert_eq!(game.state.object(other).unwrap().zone, Zone::Hand);
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let paid = entry.paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent, [0; 6]);
    assert_eq!(paid.objects[0].object, object);
    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().objects[0].departure_event = EventId(0);
    assert!(validate_cast_method_receipt(
        &game.state, &game.catalog, &forged, evoke.spell_ability().unwrap(), Zone::Hand,
    ).is_err());

    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let pending = decision(&game, A);
    let order = pending.offers[0].choices.iter().find(|choice| choice.id == "trigger_order").unwrap();
    assert_eq!(order.options.len(), 2);
    let place = command(&game, A, |action| *action == Action::Choose, vec![
        choice(&order.id, order.options.iter().rev().cloned().collect()),
    ]);
    game.submit(&place).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 2);
    assert_eq!(game.state.object(stable_object(&game, ISAMARU)).unwrap().zone, Zone::Battlefield);
    for _ in 0..2 {
        pass(&mut game, A);
        pass(&mut game, B);
    }
    assert_eq!(game.state.player(A).unwrap().life, 42);
    assert_eq!(game.state.object(stable_object(&game, ISAMARU)).unwrap().zone, Zone::Graveyard);
}

#[test]
fn offering_locks_subtype_sacrifice_and_colored_discount_at_instant_speed() {
    use crate::game::artifacts::fixture_ability;

    let mut patron = card(ISAMARU, "Patron", CardType::Creature, ManaColor::Black);
    patron.mana_cost = Some(ManaCost { generic: 3, colored: [0, 0, 2, 0, 0, 0] });
    patron.abilities.push(fixture_ability(
        format!("{ISAMARU}:offering"),
        AbilityKind::CastPermission { permission: CastPermission::Offering { subtype: "rat".into() } },
        vec![],
        vec![],
    ));
    let mut rat = card(ELVES, "Rat", CardType::Creature, ManaColor::Black);
    rat.subtypes = vec!["rat".into()];
    rat.mana_cost = Some(ManaCost { generic: 1, colored: [0, 0, 1, 1, 0, 0] });
    rat.colors.push(ManaColor::Red);
    rat.color_identity.push(ManaColor::Red);
    let mut wrong = card(BOLT, "Mouse", CardType::Creature, ManaColor::Black);
    wrong.subtypes = vec!["mouse".into()];
    wrong.mana_cost = patron.mana_cost;
    let swamp = card(PLAINS, "Swamp", CardType::Land, ManaColor::Black);
    let setup = |valid: bool| {
        let mut cards = vec![
            fixture_card(ISAMARU, B, Zone::Hand),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
        ];
        if valid {
            cards.push(fixture_card(ELVES, B, Zone::Battlefield));
        }
        v6_game(vec![patron.clone(), rat.clone(), wrong.clone(), swamp.clone()], cards)
    };

    let mut no_sacrifice = setup(false);
    pass(&mut no_sacrifice, A);
    assert!(!decision(&no_sacrifice, B).offers.iter().any(|offer|
        offered_cast_route(offer) == Some(OfferedCastRoute::Offering)
    ));

    let mut game = setup(true);
    pass(&mut game, A);
    let pending = decision(&game, B);
    let offer = pending.offers.iter().find(|offer|
        offered_cast_route(offer) == Some(OfferedCastRoute::Offering)).unwrap();
    assert!(!pending.offers.iter().any(|option|
        offered_cast_route(option) == Some(OfferedCastRoute::Printed)));
    let subject = game.state.cards().find(|card| card.definition == ELVES && card.controller == B)
        .unwrap().reference();
    let foreign = game.state.cards().find(|card| card.definition == ELVES && card.controller == A)
        .unwrap().reference();
    let wrong = stable_object(&game, BOLT);
    let slot = offer.choices.iter().find(|slot|
        slot.options.contains(&ChoiceValue::CostObject { object: subject })).unwrap();
    assert_eq!((slot.min, slot.max), (1, 1));
    assert_eq!(slot.options, [ChoiceValue::CostObject { object: subject }]);
    let cast = |object| Command {
        pilot: B, expected_revision: pending.revision, decision_id: pending.id, offer_id: offer.id,
        selection: Selection { choices: vec![choice(&slot.id, vec![ChoiceValue::CostObject { object }])] },
    };
    for illegal in [foreign, wrong] {
        let before = snapshot(&game);
        assert!(game.submit(&cast(illegal)).is_err());
        assert_eq!(snapshot(&game), before);
    }
    game.submit(&cast(subject)).unwrap();
    assert_eq!(game.state.card(subject.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(game.state.object(foreign).unwrap().zone, Zone::Battlefield);
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let paid = entry.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::Offering);
    assert_eq!(paid.mana_spent, [0, 0, 2, 0, 0, 0]);
    let announcement = entry.action_announcement.unwrap();
    assert!(matches!(&crate::game::events::event_at(&game.state, announcement).unwrap().kind,
        EventKind::SpellCast { offering: Some(proof), .. }
        if proof.departure < announcement && proof.subject == subject
            && proof.colored == [0, 0, 1, 0, 0, 0] && proof.generic == 1));

    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().objects[0].departure_event = EventId(0);
    assert!(validate_cast_method_receipt(
        &game.state, &game.catalog, &forged, patron.spell_ability().unwrap(), Zone::Hand,
    ).is_err());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&game));
    pass(&mut restored, B);
    pass(&mut restored, A);
    assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
}

#[test]
fn web_slinging_offers_exact_return_and_restores_paid_stack() {
    use crate::game::artifacts::cast_permissions::AlternativeCastCondition;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};

    let mut spell = card(ISAMARU, "Return witness", CardType::Creature, ManaColor::White);
    let permission = CastPermission::AlternateCostWithObjectCost {
        mana: ManaCost { generic: 0, colored: [1, 0, 0, 0, 0, 0] },
        condition: AlternativeCastCondition::Always,
        object_cost: SelectedCost {
            operation: SelectedOperation::ReturnToOwnerHand,
            access: PayerAccess::ControlledBattlefield,
            source_relation: SourceRelation::Eligible,
            count: 1,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                tapped: Some(true),
                ..Default::default()
            }),
        },
    };
    assert_eq!(permission.cast_method(), Some(CastMethod::WebSlinging));
    let mut sibling = permission.clone();
    if let CastPermission::AlternateCostWithObjectCost { object_cost, .. } = &mut sibling {
        object_cost.predicate.as_mut().unwrap().tapped = None;
    }
    assert_eq!(sibling.cast_method(), None);
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:return"),
        AbilityKind::CastPermission { permission },
        vec![],
        vec![],
    ));
    let setup = |tapped: bool| {
        let mut own = fixture_card(ELVES, A, Zone::Battlefield);
        own.tapped = tapped;
        let mut theirs = fixture_card(ELVES, B, Zone::Battlefield);
        theirs.tapped = true;
        let mut tapped_land = fixture_card(PLAINS, A, Zone::Battlefield);
        tapped_land.tapped = true;
        v6_game(
            vec![
                spell.clone(),
                card(ELVES, "Helper", CardType::Creature, ManaColor::Green),
                card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            ],
            vec![
                fixture_card(ISAMARU, A, Zone::Hand), own, theirs, tapped_land,
                fixture_card(PLAINS, A, Zone::Battlefield),
            ],
        )
    };
    let no_return = setup(false);
    let routes = decision(&no_return, A).offers.iter().filter_map(offered_cast_route).collect::<Vec<_>>();
    assert!(routes.contains(&OfferedCastRoute::Printed));
    assert!(!routes.contains(&OfferedCastRoute::WebSlinging));

    let mut game = setup(true);
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|o| {
        offered_cast_route(o) == Some(OfferedCastRoute::WebSlinging)
    }).unwrap();
    let object = game.state.cards().find(|c| c.definition == ELVES && c.controller == A).unwrap().reference();
    let other = game.state.cards().find(|c| c.definition == ELVES && c.controller == B).unwrap().reference();
    let slot = offer.choices.iter().find(|slot| {
        slot.options.contains(&ChoiceValue::CostObject { object })
    }).unwrap();
    assert_eq!(slot.options, vec![ChoiceValue::CostObject { object }]);
    assert_eq!((slot.min, slot.max), (1, 1));
    let make = |values| Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection { choices: vec![choice(&slot.id, values)] },
    };
    for bad in [vec![], vec![ChoiceValue::CostObject { object: other }],
        vec![ChoiceValue::CostObject { object }; 2]]
    {
        let before = snapshot(&game);
        assert!(game.submit(&make(bad)).is_err());
        assert_eq!(snapshot(&game), before);
    }
    let cmd = make(vec![ChoiceValue::CostObject { object }]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&cmd).unwrap().events, replay.submit(&cmd).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert_eq!(game.state.card(object.id).unwrap().zone, Zone::Hand);
    assert!(game.state.object(other).unwrap().tapped);
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let paid = entry.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::WebSlinging);
    assert_eq!(paid.objects[0].object, object);
    let ability = spell.spell_ability().unwrap();
    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().objects[0].departure_event = EventId(0);
    assert!(validate_cast_method_receipt(&game.state, &game.catalog, &forged, ability, Zone::Hand).is_err());
    assert!(validate_cast_method_receipt(&game.state, &game.catalog, entry, ability, Zone::Graveyard).is_err());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
}

#[test]
fn keep_power_apnap_rejects_over_limit_and_restores_before_final_choice() {
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
    let mut spell = card(BOLT, "Keep", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::AllPlayers, zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..Default::default()
            },
            count: 1, count_expr: None, minimum: Some(0), alternative_discard: None,
            hidden: false, action: ApnapAction::KeepCreaturesByPower { limit: 4 },
        },
    }];
    let mut high = card(ELVES, "High", CardType::Creature, ManaColor::Green);
    high.power = Some(5);
    let mut negative = card(ISAMARU, "Negative", CardType::Creature, ManaColor::White);
    negative.power = Some(-1);
    let mut game = v6_game(vec![
        spell, high, negative, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Battlefield), fixture_card(ISAMARU, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield),
    ]);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let choose = |game: &Game, player, objects: Vec<ObjectRef>| {
        let values = objects.into_iter().map(|object| ChoiceValue::Target {
            target: Target::Object { object },
        }).collect();
        command(game, player, |action| matches!(action, Action::Choose), vec![
            choice(crate::game::scheduler::replies::SELECTION_CARDS, values),
        ])
    };
    let high = game.state.cards().find(|c| c.controller == A && c.definition == ELVES).unwrap().reference();
    let negative = stable_object(&game, ISAMARU);
    let bad = choose(&game, A, vec![high]);
    let initial = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), initial);
    let keep = choose(&game, A, vec![high, negative]);
    let response = game.submit(&keep).unwrap();
    assert_eq!(response.events.iter().filter(|e| matches!(e.kind, EventKind::CreatureKept { .. })).count(), 2);
    assert!(game.state.objects_in(B,Zone::Graveyard).is_empty());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let none = command(&game, B, |action| matches!(action, Action::Choose), vec![]);
    assert_eq!(game.submit(&none).unwrap().events, restored.submit(&none).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.objects_in(B,Zone::Graveyard).len(), 1);
    assert_eq!(game.state.object(high).unwrap().zone, Zone::Battlefield);
    assert_eq!(game.state.object(negative).unwrap().zone, Zone::Battlefield);
}

#[test]
fn fixed_alternate_prices_bind_life_hand_exile_distinct_discard_and_replay() {
    use crate::game::artifacts::cast_permissions::{AlternativeCastCondition, FixedAlternatePayment};
    use crate::game::artifacts::cost::CostSlotId;

    let find_alternate = |game: &Game| {
        let decision = decision(game, A);
        decision.offers.into_iter().find(|offer|
            offered_cast_route(offer) == Some(OfferedCastRoute::AlternativeFixedMana))
            .map(|offer| (decision.id, decision.revision, offer.id))
    };
    let make = |payment, condition, lands, cards| {
        let mut spell = card(BOLT, "Fixed Alternate Fixture", CardType::Instant, ManaColor::Red);
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        spell.abilities.push(crate::game::artifacts::fixture_ability(format!("{BOLT}:fixed-alternate"),
            AbilityKind::CastPermission { permission: CastPermission::AlternativeFixedPayment { condition, payment } },
            vec![], vec![]));
        let mut swamp = card(FOREST, "Swamp", CardType::Land, ManaColor::Black);
        swamp.subtypes = vec!["swamp".into()];
        let mut island = card(PLAINS, "Island", CardType::Land, ManaColor::Blue);
        island.subtypes = vec!["island".into()];
        let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
        fixtures.extend(lands);
        fixtures.extend(cards);
        v6_game(vec![spell, swamp, island, card(ELVES,"Hand card",CardType::Creature,ManaColor::Blue)],
            fixtures)
    };
    let life = FixedAlternatePayment::Life { amount: 4 };
    let swamp_check = AlternativeCastCondition::ControlsBasicLandType { subtype: "swamp".into() };
    let mut wrong_control = make(life.clone(), swamp_check.clone(),
        vec![fixture_card(FOREST, B, Zone::Battlefield)], vec![]);
    assert!(find_alternate(&wrong_control).is_none());
    let land = stable_object(&wrong_control, FOREST);
    wrong_control.state.change_control(land, A).unwrap();
    assert!(find_alternate(&wrong_control).is_some());

    wrong_control.state.player_mut(A).unwrap().life = 3;
    assert!(find_alternate(&wrong_control).is_none());

    let only_island = make(FixedAlternatePayment::DiscardIslandAndAnother, AlternativeCastCondition::Always,
        vec![], vec![fixture_card(PLAINS,A,Zone::Hand)]);
    assert!(find_alternate(&only_island).is_none());

    for (payment, condition, life_paid, hand_destination) in [
        (life, swamp_check, 4, None),
        (FixedAlternatePayment::LifeAndHandExile { amount: 1, color: ManaColor::Blue },
            AlternativeCastCondition::Always, 1, Some(Zone::Exile)),
        (FixedAlternatePayment::DiscardIslandAndAnother, AlternativeCastCondition::Always, 0, Some(Zone::Graveyard)),
    ] {
        let lands = if matches!(condition, AlternativeCastCondition::ControlsBasicLandType { .. }) {
            vec![fixture_card(FOREST,A,Zone::Battlefield)]
        } else { vec![] };
        let hand = if hand_destination.is_some() {
            vec![fixture_card(PLAINS,A,Zone::Hand),fixture_card(ELVES,A,Zone::Hand)]
        } else {
            vec![]
        };
        let mut game = make(payment, condition, lands, hand);
        let (decision_id, expected_revision, offer_id) = find_alternate(&game).expect("issued alternate route");
        let mut selections = Vec::new();
        if let Some(destination) = hand_destination {
            let island = stable_object(&game, PLAINS);
            let other = stable_object(&game, ELVES);
            let selected = |slot, object| choice(&object_payment::slot_name(CostSlotId(slot)),
                vec![ChoiceValue::CostObject { object }]);
            if destination == Zone::Exile {
                selections.push(selected(1, other));
                let mut wrong = selections.clone();
                wrong[0] = selected(1, island);
                let before = snapshot(&game);
                assert!(game.submit(&Command { pilot: A, expected_revision, decision_id, offer_id,
                    selection: Selection { choices: wrong }}).is_err());
                assert_eq!(snapshot(&game), before);
            } else {
                selections.extend([selected(0,island), selected(1,other)]);
                let before = snapshot(&game);
                assert!(game.submit(&Command { pilot: A, expected_revision, decision_id, offer_id,
                    selection: Selection { choices: vec![selected(0,island),selected(1,island)] }}).is_err());
                assert_eq!(snapshot(&game), before);
            }
        }
        let response = game.submit(&Command { pilot: A, expected_revision, decision_id, offer_id,
            selection: Selection { choices: selections }}).unwrap();
        assert_eq!(game.state.player(A).unwrap().life, 40 - life_paid);
        assert!(response.events.iter().any(|row| matches!(row.kind,
            EventKind::FixedAlternateAuthorized { seat: A, .. })));
        if let Some(zone) = hand_destination {
            assert!(game.state.cards().any(|card| card.definition == ELVES && card.zone == zone));
            let island_zone = if zone == Zone::Exile { Zone::Hand } else { Zone::Graveyard };
            assert!(game.state.cards().any(|card| card.definition == PLAINS && card.zone == island_zone));
        }
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        if life_paid > 0 {
            let mut forged = serde_json::to_value(game.snapshot()).unwrap();
            forged["state"]["scheduler"]["stack"][0]["paid_cost"]["activation_price"]["option"] = serde_json::json!(1);
            assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(forged).unwrap()).is_err());
        }
        for actor in [A, B] {
            let pass = command(&game, actor, |action| *action == Action::Pass, vec![]);
            assert_eq!(game.submit(&pass).unwrap().events, restored.submit(&pass).unwrap().events);
        }
        assert_eq!(game.state.player(A).unwrap().life, 41 - life_paid);
        assert_eq!(snapshot(&game),snapshot(&restored));
    }
}

#[test]
fn trap_three_opponent_graveyard_arrivals_pays_zero_and_restores() {
    use crate::game::artifacts::cast_permissions::AlternativeCastCondition;
    let mut trap = card(BOLT, "Trap", CardType::Instant, ManaColor::Red);
    trap.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    trap.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:price"), AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana {
                mana: fixed_cost(0), condition: AlternativeCastCondition::OpponentGraveyardArrivals,
            },
        }, vec![], vec![],
    ));
    let mut cards = vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Hand)];
    cards.extend((0..3).map(|_| fixture_card(ELVES, B, Zone::Hand)));
    let mut game = v6_game(vec![trap, card(ELVES, "Other", CardType::Creature, ManaColor::Green)], cards);
    for (seat, allowed) in [(A,false), (B,false), (B,false), (B,true)] {
        let object = game.state.cards().find(|c| c.owner == seat && c.definition == ELVES
            && c.zone == Zone::Hand).unwrap().reference();
        let proposal = ZoneProposal::for_object(&game.state, object, Zone::Graveyard, None).unwrap();
        move_zone(&mut game.state, &game.catalog, proposal).unwrap();
        assert_eq!(decision(&game, A).offers.iter().any(|offer|
            offered_cast_route(offer) == Some(OfferedCastRoute::AlternativeFixedMana)), allowed);
    }
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        let advance = command(&game, actor, |action| *action == Action::Pass, vec![]);
        assert_eq!(game.submit(&advance).unwrap().events, restored.submit(&advance).unwrap().events);
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.player(A).unwrap().life, 41);
}

#[test]
fn ferocious_flash_uses_current_controlled_power_only() {
    use crate::game::artifacts::cast_permissions::FlashCondition;
    for (seat, power, eligible) in [(A, 4, true), (A, 3, false), (B, 4, false)] {
        let mut spell = card(ISAMARU,"Flash witness",CardType::Creature,ManaColor::White);
        spell.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{ISAMARU}:flash"), AbilityKind::CastPermission {
                permission: CastPermission::FlashWithCondition {
                    condition: FlashCondition::ControllerPowerFour,
                }
            }, vec![], vec![],
        ));
        let mut helper = card(ELVES, "Power witness", CardType::Creature, ManaColor::Green);
        helper.power = Some(power);
        let game = v6_game(vec![spell,helper],vec![
            fixture_card(ISAMARU, A, Zone::Hand), fixture_card(ELVES, seat, Zone::Battlefield),
        ]);
        let paths = np_rules_actions_casting::cast_paths::source_paths(
            &super::hosts::RuntimeCastingHost,
            &game.state,&game.catalog,game.state.player(A).unwrap(),
            np_rules_actions_casting::PriorityContext {is_active_player:false,in_main_phase:false,stack_is_empty:true},
            game.state.object(stable_object(&game,ISAMARU)).unwrap(),game.catalog.card(ISAMARU).unwrap(),
        ).unwrap();
        assert_eq!(!paths.is_empty(),eligible);
    }
}

fn public_cast_witness(
    permission: CastPermission, zone: Zone, mut extra: Vec<FixtureCard>,
) -> Game {
    let mut source = card(ISAMARU, "Source", CardType::Creature, ManaColor::White);
    source.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:permission"), AbilityKind::CastPermission { permission },
        vec![], vec![],
    ));
    let mut helper = card(ELVES, "Helper", CardType::Creature, ManaColor::Green);
    helper.subtypes = vec!["faerie".into(), "pirate".into()];
    let mut lesson = card(BOLT, "Study", CardType::Sorcery, ManaColor::Red);
    lesson.subtypes = vec!["lesson".into()];
    lesson.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    extra.push(fixture_card(ISAMARU, A, zone));
    v6_game(
        vec![
            source, helper, lesson,
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            card(FOREST, "Source", CardType::Creature, ManaColor::Blue),
        ],
        extra,
    )
}

fn public_cast_threshold(
    domain: crate::game::artifacts::quantity::QueryDomain,
    predicate: ObjectPredicate, minimum: i32,
) -> Box<crate::game::artifacts::quantity::PublicCondition> {
    use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition, QueryQuantity, QueryReduction};
    Box::new(PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity { domain, predicate, reduction: QueryReduction::Count },
        minimum,
    })
}

fn public_cast_available(game: &Game, actor: SeatId, main: bool) -> bool {
    let source = stable_object(game, ISAMARU);
    let card = game.state.object(source).unwrap();
    let definition = game.catalog.card(ISAMARU).unwrap();
    !np_rules_actions_casting::cast_paths::source_paths(
        &super::hosts::RuntimeCastingHost,
        &game.state, &game.catalog, game.state.player(actor).unwrap(),
        np_rules_actions_casting::PriorityContext { is_active_player: main, in_main_phase: main, stack_is_empty: true },
        card, definition,
    ).unwrap().is_empty()
}

#[test]
fn distributed_tokens_exclude_the_legal_target_from_one_arrival_cohort() {
    use crate::game::artifacts::{TokenDefinition, fixture_catalog_v6_with_tokens};
    use crate::game::artifacts::recipient::RecipientRef;

    let mut spell = card(BOLT, "Distributed tokens", CardType::Sorcery, ManaColor::Red);
    let token_id = format!("token:{BOLT}:spell:0");
    let token = TokenDefinition {
        id: token_id.clone(), parent_card: BOLT.into(), parent_ability: format!("{BOLT}:spell"),
        instruction_path: None, definition_sha256: String::new(), name: "Dragon".into(),
        card_types: vec![CardType::Creature], subtypes: vec!["dragon".into()],
        colors: vec![ManaColor::Red], power: Some(5), toughness: Some(5),
        keywords: vec![crate::game::artifacts::Keyword::Flying], abilities: vec![], legendary: false,
    };
    spell.abilities[0].targets = vec![TargetRequirement::Player];
    spell.abilities[0].instructions = vec![Operation::CreateToken {
        token: token_id.clone(), count: 1,
        recipient: Some(RecipientRef::AllPlayersExceptTarget { slot: 0 }),
        tapped: false, attacking: false, cleanup: None,
    }];
    let mut malformed = spell.clone();
    malformed.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(fixture_catalog_v6_with_tokens(vec![malformed], vec![token.clone()]).is_err());
    let mut malformed = spell.clone();
    let Operation::CreateToken { recipient, .. } = &mut malformed.abilities[0].instructions[0] else {
        unreachable!()
    };
    *recipient = Some(RecipientRef::AllPlayersExceptTarget { slot: 1 });
    assert!(fixture_catalog_v6_with_tokens(vec![malformed], vec![token.clone()]).is_err());

    let catalog = Arc::new(fixture_catalog_v6_with_tokens(
        vec![spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![token],
    ).unwrap());
    let seats = [A, B, SeatId(2)];
    for excluded in [A, B] {
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "distributed-token-cohort".into(), seed: 49, first_player: A,
            config: GameConfig::default(),
            players: seats.iter().map(|seat| FixturePlayer {
                label: format!("Pilot {}", seat.0), life: 40,
            }).collect(),
            cards: vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield)],
        }).unwrap();
        let source = stable_object(&game, BOLT);
        let pick = |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
        let invalid = command(&game, A, pick, vec![target(Target::Player { seat: SeatId(3) })]);
        let before = snapshot(&game);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
        let cast = command(&game, A, pick, vec![target(Target::Player { seat: excluded })]);
        game.submit(&cast).unwrap();
        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        for seat in seats { pass(&mut restored, seat); }
        let owners: Vec<_> = restored.state.battlefield().filter(|object| object.definition == token_id)
            .map(|object| (object.owner, object.controller)).collect();
        assert_eq!(owners, seats.into_iter().filter(|seat| *seat != excluded)
            .map(|seat| (seat, seat)).collect::<Vec<_>>());
        let journal = crate::game::events::journal(&restored.state);
        let creates: Vec<_> = journal.iter().filter_map(|row| match &row.kind {
            crate::game::events::EventKind::TokensCreated { creator, objects, .. } if !objects.is_empty() => Some(*creator),
            _ => None,
        }).collect();
        assert_eq!(creates, seats.into_iter().filter(|seat| *seat != excluded).collect::<Vec<_>>());
        for seat in seats {
            assert_eq!(
                crate::game::events::controller_tokens_created_this_turn(&restored.state, seat).unwrap(),
                if seat == excluded { 0 } else { 1 },
            );
        }
    }
}

#[test]
fn conditional_flash_checks_live_controller_and_graveyard_without_granting_origin() {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::artifacts::quantity::{QueryDomain, ZoneScope};
    let base = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        ..Default::default()
    };
    for predicate in [
        ObjectPredicate { colors_any: vec![ManaColor::Green, ManaColor::Blue], ..base.clone() },
        ObjectPredicate { subtypes_all: vec!["faerie".into()], ..base },
    ] {
        let permission = CastPermission::FlashIf {
            condition: public_cast_threshold(QueryDomain::Battlefield, predicate, 1),
        };
        let make = |zone, seat| public_cast_witness(
            permission.clone(), zone, vec![fixture_card(ELVES, seat, Zone::Battlefield)],
        );
        assert!(public_cast_available(&make(Zone::Hand, A), A, false));
        assert!(!public_cast_available(&make(Zone::Hand, B), A, false));
        assert!(public_cast_available(&make(Zone::Hand, B), A, true));
        assert!(!public_cast_available(&make(Zone::Graveyard, A), A, true));
    }
    for (minimum, filter) in [
        (2, ObjectPredicate { types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default() }),
        (3, ObjectPredicate { subtypes_all: vec!["lesson".into()], ..Default::default() }),
    ] {
        let condition = public_cast_threshold(
            QueryDomain::Graveyard { scope: ZoneScope::Controller },
            ObjectPredicate { zones: vec![Zone::Graveyard], token: Some(false), ..filter },
            minimum,
        );
        for n in [minimum - 1, minimum] {
            let mut extra: Vec<_> = (0..n).map(|_| fixture_card(BOLT, A, Zone::Graveyard)).collect();
            extra.push(fixture_card(BOLT, B, Zone::Graveyard));
            let game = public_cast_witness(
                CastPermission::FlashIf { condition: condition.clone() }, Zone::Hand, extra,
            );
            assert_eq!(public_cast_available(&game, A, false), n == minimum);
        }
    }
}

#[test]
fn bounded_hand_cast_declares_target_before_parent_retires_and_restores() {
    use crate::game::artifacts::instruction::{BoundedHandCastLimit, BoundedHandCastOrigin};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::scheduler::{SchedulerEvent, stack};

    let mut parent = card(ISAMARU, "Bounded parent", CardType::Sorcery, ManaColor::Red);
    parent.abilities[0].targets = vec![TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            ..Default::default()
        },
    }];
    parent.abilities[0].instructions = vec![
        Operation::ReturnToHand { target: 0 },
        Operation::BoundedHandCast {
            origin: BoundedHandCastOrigin::ControllerHand,
            limit: BoundedHandCastLimit::Amount(AmountExpr::Fixed(2)),
            types_any: vec![], exclude_land: true, or_put_land_onto_battlefield: false,
        },
    ];
    let mut child = card(BOLT, "Bounded child", CardType::Sorcery, ManaColor::Blue);
    child.mana_cost.as_mut().unwrap().generic = 1;
    child.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    child.abilities[0].instructions = vec![Operation::Damage { amount: 3, target: 0 }];
    let mut over_limit = card(FOREST, "Big child", CardType::Sorcery, ManaColor::Red);
    over_limit.mana_cost.as_mut().unwrap().generic = 2;
    over_limit.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut tax = card(PLAINS, "Blue spell tax", CardType::Creature, ManaColor::White);
    tax.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{PLAINS}:tax"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack], colors_all: vec![ManaColor::Blue],
                    ..Default::default()
                },
                generic_reduction: 0, generic_increase: 1,
                affected_controller: AffectedSpellController::Opponents,
                quantity: None, applies_to_self: false, condition: None, target_condition: None,
            },
        },
        vec![], vec![],
    ));
    let mut game = v6_game(
        vec![
            parent, child, over_limit, tax, card(ELVES, "Returned child", CardType::Creature, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(ISAMARU, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield), fixture_card(BOLT, B, Zone::Hand),
        ],
    );
    let parent_source = stable_object(&game, ISAMARU);
    let bounce = stable_object(&game, ELVES);
    let setup = command(&game, A, |action| matches!(action,
        Action::Cast { source, .. } if *source == parent_source),
        vec![target(Target::Object { object: bounce })]);
    game.submit(&setup).unwrap();
    let parent_id = stack(&game.state)[0].id;
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(stack(&game.state).last().unwrap().id, parent_id);
    assert!(crate::game::scheduler::turn(&game.state).priority.is_none());
    let bounced = stable_object(&game, ELVES);
    assert_ne!(bounced, bounce);
    let initial = decision(&game, A);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(decision(&restored, A), initial);
    let target_child = restored.state.cards().find(|card| card.owner == A && card.definition == BOLT)
        .unwrap().reference();
    let casts = initial.offers.iter().filter_map(|offer| match &offer.action {
        Action::Cast { source, .. } => Some(*source),
        _ => None,
    }).collect::<Vec<_>>();
    assert_eq!(casts.len(), 2);
    assert!(casts.contains(&target_child) && casts.contains(&bounced));
    let cast = initial.offers.iter().find(|offer| matches!(&offer.action,
        Action::Cast { source, .. } if *source == target_child)).unwrap();
    let bad = Command {
        pilot: A, expected_revision: initial.revision, decision_id: initial.id, offer_id: cast.id,
        selection: Selection::default(),
    };
    let before = snapshot(&restored);
    assert!(restored.submit(&bad).is_err());
    assert_eq!(snapshot(&restored), before);
    let selection = Selection { choices: vec![target(Target::Player { seat: B })] };
    let quote = PaymentQuoteRequest {
        expected_revision: initial.revision, decision_id: initial.id, offer_id: cast.id,
        prefix: selection.clone(),
    };
    assert!(restored.quote_payment(Viewer::Seat(B), &quote).is_err());
    let priced = restored.quote_payment(Viewer::Seat(A), &quote).unwrap();
    assert!(priced.can_finish);
    let price = priced.price.unwrap();
    assert_eq!((price.colored, price.generic), ([0; 6], 1));
    restored.submit(&Command { selection, ..bad }).unwrap();
    let [child] = stack(&restored.state) else { panic!("the parent should retire below its child") };
    let paid = child.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.resolution_parent, Some(parent_id));
    assert_eq!(paid.declaration.cast_method, CastMethod::WithoutManaCost);
    assert_eq!(paid.mana_spent, [0, 0, 0, 1, 0, 0]);
    assert_eq!(restored.state.player(B).unwrap().life, 40);
    assert!(restored.state.resolution_free_cast(A, target_child).is_none());
    let journal = crate::game::events::journal(&restored.state);
    let committed = journal.iter().find(|entry| matches!(entry.kind,
        EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { .. }))).unwrap().id;
    let retired = journal.iter().find(|entry| matches!(&entry.kind,
        EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion })
        if conclusion.stack == parent_id)).unwrap().id;
    assert!(committed < retired);
    let mut restored = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(B).unwrap().life, 37);

    let decline = command(&game, A, |action| *action == Action::Choose,
        vec![choice("bounded_hand_cast", vec![ChoiceValue::Option { id: "decline".into() }])]);
    game.submit(&decline).unwrap();
    assert!(stack(&game.state).is_empty());
    assert!(game.state.resolution_free_cast(A, target_child).is_none());
    assert_eq!(game.state.object(target_child).unwrap().zone, Zone::Hand);
}

#[test]
fn conditional_flash_can_respond_with_paid_spell_and_restore() {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::artifacts::quantity::QueryDomain;
    let permission = CastPermission::FlashIf {
        condition: public_cast_threshold(QueryDomain::Battlefield, ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_all: vec!["faerie".into()], ..Default::default()
        }, 1),
    };
    let mut source = card(ISAMARU, "Response", CardType::Creature, ManaColor::White);
    source.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:timing"), AbilityKind::CastPermission { permission },
        vec![], vec![],
    ));
    let mut helper = card(ELVES, "Helper", CardType::Creature, ManaColor::Green);
    helper.subtypes = vec!["faerie".into()];
    let mut game = v6_game(
        vec![source, helper, card(PLAINS, "Plains", CardType::Land, ManaColor::White)],
        vec![fixture_card(ISAMARU, B, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
             fixture_card(PLAINS, B, Zone::Battlefield)],
    );
    pass(&mut game, A);
    let cast = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    let entry = &crate::game::scheduler::stack(&game.state)[0];
    let paid = entry.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::Printed);
    assert_eq!(paid.mana_spent, [1, 0, 0, 0, 0, 0]);
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&game));
}

#[test]
fn controlled_subtype_graveyard_cast_rechecks_the_current_controller_and_zone() {
    use crate::game::artifacts::{ControllerRelation, quantity::QueryDomain};

    let mut spell = card(ISAMARU, "Graveyard witness", CardType::Creature, ManaColor::White);
    let condition = public_cast_threshold(QueryDomain::Battlefield, ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        subtypes_all: vec!["zombie".into()], ..ObjectPredicate::default()
    }, 1);
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{ISAMARU}:zombie"), AbilityKind::CastPermission {
            permission: CastPermission::GraveyardIf { condition },
        }, vec![], vec![],
    ));
    let mut witness = card(ELVES, "Zombie", CardType::Creature, ManaColor::Black);
    witness.subtypes = vec!["zombie".into()];
    let setup = |actor, zone| v6_game(
        vec![spell.clone(), witness.clone(), card(PLAINS, "Plains", CardType::Land, ManaColor::White)],
        vec![fixture_card(ISAMARU, A, Zone::Graveyard), fixture_card(ELVES, actor, zone),
            fixture_card(PLAINS, A, Zone::Battlefield)],
    );
    assert!(!public_cast_available(&setup(B, Zone::Battlefield), A, true));
    assert!(!public_cast_available(&setup(A, Zone::Graveyard), A, true));
    let mut game = setup(A, Zone::Battlefield);
    assert!(public_cast_available(&game, A, true));
    let source = stable_object(&game, ISAMARU);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { source: object, .. } if *object == source), vec![]);
    game.submit(&cast).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
}

#[test]
fn public_graveyard_cast_pays_printed_cost_replays_and_survives_condition_loss() {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::artifacts::quantity::QueryDomain;
    let permission = CastPermission::GraveyardIf {
        condition: public_cast_threshold(QueryDomain::Battlefield, ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            colors_any: vec![ManaColor::Black, ManaColor::Green], ..Default::default()
        }, 1),
    };
    let short = public_cast_witness(permission.clone(), Zone::Graveyard,
        vec![fixture_card(ELVES, A, Zone::Battlefield)]);
    assert!(!decision(&short, A).offers.iter().any(|o| {
        offered_cast_route(o) == Some(OfferedCastRoute::PrintedPublicZone)
    }));
    let mut game = public_cast_witness(permission, Zone::Graveyard, vec![
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield),
    ]);
    assert!(!public_cast_available(&game, A, false));
    assert!(!public_cast_available(&game, B, true));
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&cast).unwrap().events, replay.submit(&cast).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    let stack = crate::game::scheduler::stack(&game.state);
    let receipt = stack[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.cast_method, CastMethod::Printed);
    assert_eq!(receipt.mana_spent, [1, 0, 0, 0, 0, 0]);
    let helper = stable_object(&game, ELVES);
    let exit = ZoneProposal::for_object(&game.state, helper, Zone::Graveyard, None).unwrap();
    move_zone(&mut game.state, &game.catalog, exit).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
}

#[test]
fn public_graveyard_cast_filters_deaths_gains_and_tapped_subtype_union() {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::artifacts::quantity::{QueryDomain, TurnMetric, ZoneScope};
    use crate::game::events;
    let mut game = public_cast_witness(
        CastPermission::GraveyardAfterDifferentNameDeath, Zone::Graveyard,
        vec![fixture_card(FOREST, B, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield)],
    );
    assert!(!public_cast_available(&game, A, true));
    for (subject, expected) in [(FOREST, false), (ELVES, true)] {
        let victim = stable_object(&game, subject);
        let death = ZoneProposal::for_object(&game.state, victim, Zone::Graveyard, None).unwrap();
        move_zone(&mut game.state, &game.catalog, death).unwrap();
        assert_eq!(public_cast_available(&game, A, true), expected);
    }
    let mut game = public_cast_witness(CastPermission::GraveyardIf {
        condition: public_cast_threshold(
            QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }),
            ObjectPredicate::default(), 1,
        ),
    }, Zone::Graveyard, vec![]);
    events::apply_life_gain(&mut game.state, &game.catalog, B, 1, None).unwrap();
    assert!(!public_cast_available(&game, A, true));
    events::apply_life_gain(&mut game.state, &game.catalog, A, 1, None).unwrap();
    assert!(public_cast_available(&game, A, true));
    for n in [2, 3] {
        let mut cards = vec![fixture_card(ELVES, A, Zone::Battlefield)];
        for _ in 0..n {
            let mut permanent = fixture_card(ELVES, A, Zone::Battlefield);
            permanent.tapped = true;
            cards.push(permanent);
        }
        let game = public_cast_witness(CastPermission::GraveyardIf {
            condition: public_cast_threshold(QueryDomain::Battlefield, ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                tapped: Some(true), subtypes_any: vec!["pirate".into(), "vehicle".into()],
                ..Default::default()
            }, 3),
        }, Zone::Graveyard, cards);
        assert_eq!(public_cast_available(&game, A, true), n == 3);
    }
}

#[test]
fn opponent_blue_spell_price_uses_commit_color_and_survives_restore() {
    use crate::game::artifacts::cast_permissions::AlternativeCastCondition;

    let mut trap = card(BOLT, "History price", CardType::Instant, ManaColor::Red);
    trap.mana_cost.as_mut().unwrap().generic = 3;
    trap.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    trap.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:price"),
        AbilityKind::CastPermission { permission: CastPermission::AlternativeFixedMana {
            condition: AlternativeCastCondition::OpponentCastBlueSpell,
            mana: ManaCost { generic: 0, colored: [0,0,0,1,0,0] },
        }},
        vec![],
        vec![],
    ));
    let route = Some(OfferedCastRoute::AlternativeFixedMana);
    let offered = |game: &Game| decision(game, A).offers.iter()
        .any(|offer| offered_cast_route(offer) == route);
    for (color, caster) in [(ManaColor::Blue, B), (ManaColor::Green, B), (ManaColor::Blue, A)] {
        let mut prior = card(COUNTERSPELL, "Prior spell", CardType::Instant, color);
        prior.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        let mut game = v6_game(
            vec![trap.clone(), prior,
                 card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                 card(PLAINS, if color == ManaColor::Blue { "Island" } else { "Forest" }, CardType::Land, color)],
            vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                 fixture_card(COUNTERSPELL, caster, Zone::Hand), fixture_card(PLAINS, caster, Zone::Battlefield)],
        );
        assert!(!offered(&game));
        if caster == B { pass(&mut game, A); }
        let prior = stable_object(&game, COUNTERSPELL);
        let cast = command(&game, caster, |action| matches!(action, Action::Cast { source, .. } if *source == prior), vec![]);
        game.submit(&cast).unwrap();
        if caster == B {
            pass(&mut game, B);
            pass(&mut game, A);
        } else {
            pass(&mut game, A);
            pass(&mut game, B);
        }
        assert_eq!(game.state.object(stable_object(&game, COUNTERSPELL)).unwrap().zone, Zone::Graveyard);
        let qualifies = caster == B && color == ManaColor::Blue;
        assert_eq!(offered(&game), qualifies);
        if qualifies {
            let spell = stable_object(&game, BOLT);
            let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
            game.submit(&cast).unwrap();
            let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            let entry = &crate::game::scheduler::stack(&restored.state)[0];
            let paid = entry.paid_cost.as_ref().unwrap();
            assert_eq!(paid.declaration.cast_method, CastMethod::AlternativeFixedMana);
            assert_eq!(paid.mana_spent, [0,0,0,1,0,0]);
        }
    }
}

#[test]
fn graveyard_discard_cost_checks_count_distinctness_and_restore() {
    for count in [1u16, 2] {
        let mut spell = card(ISAMARU, "Discard witness", CardType::Creature, ManaColor::White);
        spell.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{ISAMARU}:graveyard"),
            AbilityKind::CastPermission {
                permission: CastPermission::GraveyardDiscard { count },
            },
            vec![],
            vec![],
        ));
        let setup = |hand: u16| {
            let mut cards = vec![
                fixture_card(ISAMARU, A, Zone::Graveyard),
                fixture_card(PLAINS, A, Zone::Battlefield),
                fixture_card(ELVES, B, Zone::Hand),
            ];
            cards.extend((0..hand).map(|_| fixture_card(ELVES, A, Zone::Hand)));
            v6_game(
                vec![
                    spell.clone(),
                    card(PLAINS, "Plains", CardType::Land, ManaColor::White),
                    card(ELVES, "Payment", CardType::Creature, ManaColor::Green),
                ],
                cards,
            )
        };
        let route = Some(OfferedCastRoute::GraveyardDiscard);
        assert!(!decision(&setup(count - 1), A).offers.iter().any(|o| offered_cast_route(o) == route));
        let mut game = setup(count);
        let pending = decision(&game, A);
        let offer = pending.offers.iter().find(|o| offered_cast_route(o) == route).unwrap();
        let slot = offer.choices.iter().find(|s| matches!(
            s.options.first(), Some(ChoiceValue::CostObject { .. })
        )).unwrap();
        assert_eq!((slot.min, slot.max), (count, count));
        assert_eq!(slot.options.len(), usize::from(count));
        let make = |values| Command {
            pilot: A,
            expected_revision: pending.revision,
            decision_id: pending.id,
            offer_id: offer.id,
            selection: Selection { choices: vec![choice(&slot.id, values)] },
        };
        let before = snapshot(&game);
        assert!(game.submit(&make(vec![])).is_err());
        if count == 2 {
            assert!(game.submit(&make(vec![slot.options[0].clone(); 2])).is_err());
        }
        assert_eq!(snapshot(&game), before);
        let cmd = make(slot.options.clone());
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(game.submit(&cmd).unwrap().events, replay.submit(&cmd).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&replay));
        let entry = &crate::game::scheduler::stack(&game.state)[0];
        let paid = entry.paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.cast_method, CastMethod::GraveyardDiscard);
        assert_eq!(paid.objects.len(), usize::from(count));
        assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), usize::from(count));
        assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 1);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.object(stable_object(&restored, ISAMARU)).unwrap().zone, Zone::Battlefield);
    }
}

#[test]
fn jump_start_uses_its_own_hand_discard_and_exiles_on_stack_departure() {
    let mut spell = card(BOLT, "Jump-start witness", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:jump-start"),
        AbilityKind::CastPermission { permission: CastPermission::JumpStart },
        vec![],
        vec![],
    ));
    let mut counter = card(COUNTERSPELL, "Counter", CardType::Instant, ManaColor::Blue);
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    }];
    counter.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target: 0,
        destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
    }];
    let setup = |origin, own_payment| {
        let mut cards = vec![
            fixture_card(BOLT, A, origin),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Hand),
            fixture_card(COUNTERSPELL, B, Zone::Hand),
        ];
        if own_payment {
            cards.push(fixture_card(ELVES, A, Zone::Hand));
        }
        v6_game(
            vec![
                spell.clone(),
                counter.clone(),
                card(ELVES, "Payment", CardType::Creature, ManaColor::Green),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
            ],
            cards,
        )
    };
    let is_jump_start = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::JumpStart);
    assert!(!decision(&setup(Zone::Graveyard, false), A).offers.iter().any(is_jump_start));
    assert!(!decision(&setup(Zone::Exile, true), A).offers.iter().any(is_jump_start));

    let mut printed = setup(Zone::Hand, false);
    assert!(!decision(&printed, A).offers.iter().any(is_jump_start));
    let printed_cast = command(&printed, A, |a| matches!(a, Action::Cast { .. }), vec![]);
    printed.submit(&printed_cast).unwrap();
    pass(&mut printed, A);
    pass(&mut printed, B);
    assert_eq!(printed.state.object(stable_object(&printed, BOLT)).unwrap().zone, Zone::Graveyard);

    for is_countered in [false, true] {
        let mut game = setup(Zone::Graveyard, true);
        let decision = decision(&game, A);
        let offer = decision.offers.iter().find(|offer| is_jump_start(offer)).unwrap();
        let payment = offer.choices.iter().find(|slot| matches!(
            slot.options.as_slice(), [ChoiceValue::CostObject { .. }]
        )).unwrap();
        assert_eq!((payment.min, payment.max), (1, 1));
        let foreign_card = game.state.cards().find(|card| card.owner == B && card.definition == ELVES)
            .unwrap().reference();
        let cast = |values| Command {
            pilot: A, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: offer.id, selection: Selection { choices: vec![choice(&payment.id, values)] },
        };
        let before = snapshot(&game);
        assert!(game.submit(&cast(vec![])).is_err());
        assert!(game.submit(&cast(vec![ChoiceValue::CostObject { object: foreign_card }])).is_err());
        assert_eq!(snapshot(&game), before);

        game.submit(&cast(payment.options.clone())).unwrap();
        let entry = &crate::game::scheduler::stack(&game.state)[0];
        assert_eq!(entry.paid_cost.as_ref().unwrap().declaration.cast_method, CastMethod::JumpStart);
        assert_eq!(entry.paid_cost.as_ref().unwrap().objects.len(), 1);
        assert_eq!(game.state.objects_in(A, Zone::Graveyard).len(), 1);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        if is_countered {
            let stack = crate::game::scheduler::stack(&restored.state)[0].id;
            let counter = command(&restored, B, |a| matches!(a, Action::Cast { .. }),
                vec![target(Target::Stack { stack })]);
            restored.submit(&counter).unwrap();
            pass(&mut restored, B);
            pass(&mut restored, A);
        } else {
            pass(&mut restored, B);
        }
        assert_eq!(restored.state.object(stable_object(&restored, BOLT)).unwrap().zone, Zone::Exile);
        assert_eq!(restored.state.player(A).unwrap().life, if is_countered { 40 } else { 42 });
    }
}

#[test]
fn jump_start_rejects_permanent_and_missing_printed_mana_programs() {
    for (kind, mana) in [(CardType::Creature, Some(ManaCost { generic: 0, colored: [0; 6] })),
        (CardType::Sorcery, None)] {
        let mut spell = card(BOLT, "Invalid Jump-start source", kind, ManaColor::Red);
        spell.mana_cost = mana;
        if kind == CardType::Sorcery {
            spell.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
        }
        spell.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{BOLT}:jump-start"),
            AbilityKind::CastPermission { permission: CastPermission::JumpStart },
            vec![],
            vec![],
        ));
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![spell]).is_err());
    }
}

#[test]
fn aftermath_casts_only_the_secondary_graveyard_spell_and_replaces_its_departure() {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout};

    let mut split = card(BOLT, "First // Second", CardType::Instant, ManaColor::Red);
    split.layout = CardLayout::Split;
    split.color_identity.push(ManaColor::Blue);
    split.abilities[0].id = format!("{BOLT}:spell:First");
    split.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut second = split.abilities[0].clone();
    second.id = format!("{BOLT}:spell:Second");
    second.instructions = vec![Operation::GainLife { amount: 3 }];
    let aftermath = crate::game::artifacts::fixture_ability(
        format!("{BOLT}:static:Second:n1"),
        AbilityKind::CastPermission { permission: CastPermission::Aftermath },
        vec![],
        vec![],
    );
    split.secondary_face = Some(CardFaceDefinition {
        face_id: "Second".into(), name: "Second".into(), card_types: vec![CardType::Sorcery],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![],
        colors: vec![ManaColor::Blue], mana_cost: Some(ManaCost { generic: 0, colored: [0,1,0,0,0,0] }),
        aura_enchant: None, saga_final_chapter: None, abilities: vec![second, aftermath.clone()],
    });
    let mut illegal_face = split.clone();
    illegal_face.abilities.push(aftermath);
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![illegal_face]).is_err());
    let make = |origin, mana| {
        v6_game(
            vec![
                split.clone(),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
            ],
            vec![fixture_card(BOLT, A, origin), fixture_card(mana, A, Zone::Battlefield)],
        )
    };
    let first = format!("{BOLT}:spell:First");
    let second = format!("{BOLT}:spell:Second");
    let cast_first = |action: &Action| matches!(action, Action::Cast { ability, .. } if *ability == first);
    let cast_second = |action: &Action| matches!(action, Action::Cast { ability, .. } if *ability == second);
    let mut hand = make(Zone::Hand, MOUNTAIN);
    assert!(!decision(&hand, A).offers.iter().any(|offer| cast_second(&offer.action)));
    let order = command(&hand, A, cast_first, vec![]);
    hand.submit(&order).unwrap();
    pass(&mut hand, A);
    pass(&mut hand, B);
    assert_eq!(hand.state.object(stable_object(&hand, BOLT)).unwrap().zone, Zone::Graveyard);
    assert_eq!(hand.state.player(A).unwrap().life, 41);

    assert!(!decision(&make(Zone::Exile, PLAINS), A).offers.iter().any(|offer| cast_second(&offer.action)));
    assert!(!decision(&make(Zone::Graveyard, MOUNTAIN), A).offers.iter().any(|offer| cast_second(&offer.action)));
    let mut game = make(Zone::Graveyard, PLAINS);
    let current = decision(&game, A);
    assert!(!current.offers.iter().any(|offer| cast_first(&offer.action)));
    let offer = current.offers.iter().find(|offer| cast_second(&offer.action)).unwrap();
    assert_eq!(offered_cast_route(offer), Some(OfferedCastRoute::Aftermath));
    let cast = command(&game, A, cast_second, vec![]);
    game.submit(&cast).unwrap();
    let on_stack = &crate::game::scheduler::stack(&game.state)[0];
    let source = on_stack.object.source.unwrap();
    assert_eq!(game.state.object(source).unwrap().face_state(), crate::game::state::FaceState::Back);
    assert_eq!(on_stack.object.program.ability.as_deref(), Some(second.as_str()));
    let paid = on_stack.paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.cast_method, CastMethod::Aftermath);
    assert_eq!(paid.mana_spent, [0,1,0,0,0,0]);

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    let moved = restored.state.object(stable_object(&restored, BOLT)).unwrap();
    assert_eq!(moved.zone, Zone::Exile);
    assert_eq!(moved.face_state(), crate::game::state::FaceState::Front);
    assert_eq!(restored.state.player(A).unwrap().life, 43);
}

#[test]
fn opponent_library_cohort_grants_the_exact_cards_and_charges_the_entrant_owner() {
    use crate::game::artifacts::{
        CardType, ControllerRelation, ObjectPredicate, SeatRelation, TriggerEvent,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::quantity::{
        AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
    };
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing, ZoneTiming};
    use crate::game::scheduler::Step;

    let mut observer = card(BOLT, "Library witness", CardType::Creature, ManaColor::Black);
    let make_end = |step, player| fixture_ability(
        format!("{BOLT}:trigger:end"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step, player, only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }, vec![], vec![Operation::Library { instruction: LibraryInstruction::PlayOpponentsTopWhileExiled }],
    );
    let make_loss = |owner| fixture_ability(
        format!("{BOLT}:trigger:entry"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        owner: Some(owner), types_none: vec![CardType::Land], ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }, vec![], vec![Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                characteristic: PaidObjectCharacteristic::ManaValue,
                read: ObjectRead::CurrentOrDeparture,
            }),
            losers: RecipientRef::OccurrenceOwner, gain: CompanionGain::None,
        }}],
    );
    for bad in [
        make_end(Step::Upkeep, StepPlayer::Controller(PlayerRelation::Controller)),
        make_end(Step::End, StepPlayer::Controller(PlayerRelation::Opponent)),
        make_loss(SeatRelation::ContextController),
    ] {
        let mut malformed = observer.clone();
        malformed.abilities.push(bad);
        assert!(fixture_catalog_v6(vec![malformed]).is_err());
    }
    observer.abilities.extend([
        make_end(Step::End, StepPlayer::Controller(PlayerRelation::Controller)),
        make_loss(SeatRelation::Opponent),
    ]);
    let first = card(ELVES, "First foreign permanent", CardType::Creature, ManaColor::Green);
    let second = card(ISAMARU, "Second foreign permanent", CardType::Creature, ManaColor::Blue);
    let own = card(PLAINS, "Own library land", CardType::Land, ManaColor::White);
    let mana = card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red);
    let catalog = Arc::new(fixture_catalog_v6(vec![observer, first, second, own, mana]).unwrap());
    let c = SeatId(2);
    let seats = [A, B, c];
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "opponent-library-cohort".into(),
        seed: 956, first_player: A, config: GameConfig { strict_timing: false, ..Default::default() },
        players: seats.into_iter().map(|seat| FixturePlayer { label: format!("Pilot {}", seat.0), life: 40 }).collect(),
        cards: vec![fixture_card(BOLT, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Library), fixture_card(ISAMARU, c, Zone::Library),
            fixture_card(PLAINS, A, Zone::Library)],
    }).unwrap();
    for _ in 0..60 {
        if crate::game::scheduler::turn(&game.state).step == Step::End {
            break;
        }
        let seat = game.decision_owner().unwrap();
        let next = command(&game, seat, |action| matches!(action,
            Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
        game.submit(&next).unwrap();
    }
    assert_eq!(crate::game::scheduler::turn(&game.state).step, Step::End);
    for seat in seats { pass(&mut game, seat); }
    for id in [ELVES, ISAMARU] {
        let exiled = stable_object(&game, id);
        assert_eq!(game.state.object(exiled).unwrap().zone, Zone::Exile);
        assert!(game.state.play_permission(A, exiled).is_some());
        assert!(game.state.play_permission(B, exiled).is_none());
    }
    assert_ne!(game.state.object(stable_object(&game, PLAINS)).unwrap().zone, Zone::Exile);

    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    let chosen = stable_object(&restored, ISAMARU);
    let cast = command(&restored, A, |action| matches!(action, Action::Cast { source, .. } if *source == chosen), vec![]);
    restored.submit(&cast).unwrap();
    for seat in seats { pass(&mut restored, seat); }
    let entrant = stable_object(&restored, ISAMARU);
    assert_eq!(restored.state.object(entrant).unwrap().controller, A);
    assert_eq!(restored.state.object(entrant).unwrap().owner, c);
    assert!(restored.state.play_permission(A, chosen).is_none());
    for seat in seats { pass(&mut restored, seat); }
    assert_eq!(restored.state.player(B).unwrap().life, 40);
    assert_eq!(restored.state.player(c).unwrap().life, 39);
}

#[test]
fn controlled_landfall_damages_before_mountain_mana_and_rejects_other_shapes() {
    use crate::game::artifacts::{ControllerRelation, RecipientRef, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::DamageBatch;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

    let mut observer = card(BOLT, "Landfall observer", CardType::Creature, ManaColor::Red);
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Land], ..Default::default()
    };
    let trigger = |predicate| TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
            predicate, token: None, mana_value_at_most: None, equipped: None,
        },
    });
    observer.abilities.push(fixture_ability(format!("{BOLT}:trigger:land"),
        AbilityKind::Triggered { event: trigger(predicate.clone()) }, vec![], vec![
            Operation::DamageBatch { batch: DamageBatch {
                amount: AmountExpr::Fixed(1), recipients: vec![RecipientRef::Opponents],
            }},
            Operation::AddManaForEntryLandSubtype { color: ManaColor::Red, subtype: "mountain".into() },
        ]));
    let mut changed_damage = observer.clone();
    let Operation::DamageBatch { batch } = &mut changed_damage.abilities[1].instructions[0] else { unreachable!() };
    batch.amount = AmountExpr::Fixed(2);
    assert!(fixture_catalog_v6(vec![changed_damage]).is_err());
    let mut filtered = observer.clone();
    filtered.abilities[1].kind = AbilityKind::Triggered {
        event: trigger(ObjectPredicate { subtypes_all: vec!["mountain".into()], ..predicate }),
    };
    assert!(fixture_catalog_v6(vec![filtered]).is_err());

    for (land, name, color, adds_mana) in [
        (MOUNTAIN, "Mountain", ManaColor::Red, true),
        (PLAINS, "Plains", ManaColor::White, false),
    ] {
        let mut game = v6_game(vec![observer.clone(), card(land, name, CardType::Land, color)],
            vec![fixture_card(BOLT, A, Zone::Battlefield), fixture_card(land, A, Zone::Hand)]);
        let play = command(&game, A, |action| matches!(action, Action::PlayLand { .. }), vec![]);
        game.submit(&play).unwrap();
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
        pass(&mut game, A);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let result = pass(&mut game, B);
        assert_eq!(result.events, pass(&mut restored, B).events);
        assert_eq!(game.state.player(B).unwrap().life, 39);
        assert_eq!(game.state.player(A).unwrap().mana[ManaColor::Red.index()], u32::from(adds_mana));
        let damage = result.events.iter().position(|row| matches!(row.kind, events::EventKind::Damage {
            target: events::DamageTarget::Player(B), dealt: 1, ..
        })).unwrap();
        let mana = result.events.iter().position(|row| matches!(row.kind,
            events::EventKind::ManaProduced { seat: A, .. }));
        if adds_mana {
            assert!(mana.is_some_and(|mana| damage < mana));
        } else {
            assert_eq!(mana, None);
        }
    }
}

#[test]
fn opponent_land_entry_exiles_that_players_prefix_before_observer_draw() {
    use crate::game::artifacts::{ControllerRelation, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::library::{LibraryInstruction, MillPlayer};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

    let mut observer = card(BOLT, "Land entry witness", CardType::Creature, ManaColor::Blue);
    let mut ability = fixture_ability(format!("{BOLT}:trigger:land"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    controller: ControllerRelation::Opponent,
                    ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![], vec![
        Operation::Library { instruction: LibraryInstruction::ExileTop {
            count: 2, player: MillPlayer::EntrantController, face_down: false,
        }},
        Operation::Draw { amount: 2 }
    ]);
    observer.abilities.push(ability.clone());
    let invalid_body = Operation::Library { instruction: LibraryInstruction::Mill {
        count: 2, player: MillPlayer::EntrantController,
    }};
    ability.instructions[0] = invalid_body;
    let mut malformed = observer.clone();
    malformed.abilities[1] = ability;
    assert!(fixture_catalog_v6(vec![malformed]).is_err());
    let catalog = Arc::new(fixture_catalog_v6(vec![
        observer, card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        card(ELVES, "Library witness", CardType::Creature, ManaColor::Green),
    ]).unwrap());
    for land_pilot in [A, B] {
        let mut cards = vec![fixture_card(BOLT, A, Zone::Battlefield), fixture_card(PLAINS, land_pilot, Zone::Hand)];
        for seat in [A, B] {
            cards.extend((0..3).map(|_| fixture_card(ELVES, seat, Zone::Library)));
        }
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "land-entry-prefix".into(), seed: 34, first_player: land_pilot,
            config: GameConfig::default(),
            players: [A, B].into_iter().map(|seat| FixturePlayer {
                label: format!("Pilot {}", seat.0), life: 40,
            }).collect(), cards,
        }).unwrap();
        let command = command(&game, land_pilot, |a| matches!(a, Action::PlayLand { .. }), vec![]);
        game.submit(&command).unwrap();
        if land_pilot == A {
            assert!(crate::game::scheduler::stack(&game.state).is_empty());
            assert_eq!(game.state.objects_in(B, Zone::Exile).len(), 0);
            continue;
        }
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut restored, B);
        pass(&mut restored, A);
        assert_eq!(restored.state.objects_in(B, Zone::Exile).len(), 2);
        assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 2);
        assert_eq!(restored.state.objects_in(A, Zone::Exile).len(), 0);
        assert!(restored.state.objects_in(B, Zone::Exile).iter().all(|id| {
            let card=restored.state.card(*id).unwrap();
            !card.face_down && restored.state.play_permission(A, card.reference()).is_none()
        }));
    }
}

#[test]
fn foreign_prefix_has_actor_only_next_own_turn_access_and_any_type_payment() {
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::state::{PermittedPlayPrice, PlayPermissionDuration};

    let mut exile = card(BOLT, "Foreign library prefix", CardType::Sorcery, ManaColor::Red);
    exile.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
    exile.abilities[0].instructions = vec![Operation::Library {
        instruction: LibraryInstruction::PlayOpponentTopThreeNextOwnTurn,
    }];
    let colorless = card(ELVES, "Colorless payment", CardType::Creature, ManaColor::Colorless);
    let mut wrong = exile.clone();
    wrong.abilities[0].targets = vec![TargetRequirement::Player];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    let mut game = v6_game(vec![exile, colorless,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], vec![
        fixture_card(BOLT, A, Zone::Hand),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Library),
        fixture_card(ELVES, B, Zone::Library),
        fixture_card(ELVES, B, Zone::Library),
        fixture_card(ELVES, B, Zone::Library),
    ]);
    let pick = |action: &Action| matches!(action, Action::Cast { .. });
    let wrong = command(&game, A, pick, vec![target(Target::Player { seat: A })]);
    let before = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), before);
    let exact = command(&game, A, pick, vec![target(Target::Player { seat: B })]);
    game.submit(&exact).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let exiled: Vec<_> = game.state.objects_in(B, Zone::Exile).iter()
        .map(|id| game.state.card(*id).unwrap().reference()).collect();
    assert_eq!(exiled.len(), 3);
    assert_eq!(game.state.objects_in(B, Zone::Library).len(), 1);
    assert!(exiled.iter().all(|object| game.state.play_permission(A, *object)
        .is_some_and(|permission| permission.price == PermittedPlayPrice::PrintedAnyType)));
    assert!(exiled.iter().all(|object| game.state.play_permission(B, *object).is_none()));
    assert!(crate::game::events::journal(&game.state).iter().any(|event| matches!(&event.kind,
        crate::game::events::EventKind::FaceUpExiled { actor, duration, contents, .. }
            if *actor == A && *duration == PlayPermissionDuration::ThroughNextOwnTurn && contents.len() == 3)));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let chosen = exiled[1];
    let cast = command(&restored, A, |action| matches!(action, Action::Cast { source, .. } if *source == chosen), vec![]);
    restored.submit(&cast).unwrap();
    let paid = crate::game::scheduler::stack(&restored.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.mana_spent, [0,0,0,1,0,0]);
    assert!(restored.state.play_permission(A, chosen).is_none());
    assert!(restored.state.play_permission(A, exiled[0]).is_some());
    Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
}

#[test]
fn harmonize_binds_optional_creature_payment_and_announced_x_through_restore() {
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let mut spell = card(BOLT, "Variable graveyard witness", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].instructions = vec![Operation::Library {
        instruction: LibraryInstruction::ExileAmountAndPermit {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    }];
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:harmonize"),
        AbilityKind::CastPermission { permission: CastPermission::Harmonize {
            mana: ManaCost { generic: 0, colored: [0, 0, 0, 2, 0, 0] },
            announced_x: true,
        }},
        vec![], vec![],
    ));
    let mut creature = card(ELVES, "Creature with power", CardType::Creature, ManaColor::Red);
    creature.power = Some(4);
    creature.keywords.push(crate::game::artifacts::Keyword::Haste);
    creature.abilities.push(mana_activation(ELVES, ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])));
    let mut counter = card(COUNTERSPELL, "Counter", CardType::Instant, ManaColor::Blue);
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
    counter.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target: 0, destination: crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand,
    }];
    let setup = |origin, owner, red_lands| {
        let mut cards = vec![
            fixture_card(BOLT, owner, origin), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(COUNTERSPELL, B, Zone::Hand),
        ];
        let mut tapped = fixture_card(ELVES, A, Zone::Battlefield);
        tapped.tapped = true;
        cards.push(tapped);
        cards.extend((0..red_lands).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        cards.extend((0..4).map(|_| fixture_card(ELVES, A, Zone::Library)));
        v6_game(vec![spell.clone(), creature.clone(), counter.clone(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue)], cards)
    };
    let is_harmonize = |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::Harmonize);
    for (origin, owner) in [(Zone::Hand, A), (Zone::Exile, A), (Zone::Graveyard, B)] {
        assert!(!decision(&setup(origin, owner, 2), A).offers.iter().any(is_harmonize));
    }

    let only_one_other_source = setup(Zone::Graveyard, A, 1);
    let offers = decision(&only_one_other_source, A);
    let harmonize: Vec<_> = offers.offers.iter().filter(|offer| is_harmonize(offer)).collect();
    assert_eq!(harmonize.len(), 1);
    assert!(!harmonize[0].choices.iter().any(|slot| slot.id == "cost_0"));

    for countered in [false, true] {
        let mut game = setup(Zone::Graveyard, A, 2);
        let decision = decision(&game, A);
        let offers: Vec<_> = decision.offers.iter().filter(|offer| is_harmonize(offer)).collect();
        assert_eq!(offers.len(), 2);
        let no_tap = offers.iter().find(|offer| !offer.choices.iter().any(|slot| slot.id == "cost_0")).unwrap();
        let no_tap_x = no_tap.choices.iter().find(|slot| slot.id == "x").unwrap();
        assert!(!no_tap_x.accepts(&ChoiceValue::Number { value: 3 }));
        let with_tap = offers.iter().find(|offer| offer.choices.iter().any(|slot| slot.id == "cost_0")).unwrap();
        let slot = with_tap.choices.iter().find(|slot| slot.id == "cost_0").unwrap();
        let [ChoiceValue::CostObject { object: donor }] = slot.options.as_slice() else {
            panic!("only the untapped controlled creature may provide Harmonize power");
        };
        let foreign = game.state.battlefield().find(|card| card.owner == B && card.definition == ELVES).unwrap().reference();
        let order = |object, x| Command {
            pilot: A, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: with_tap.id,
            selection: Selection { choices: vec![
                choice("cost_0", vec![ChoiceValue::CostObject { object }]),
                choice("x", vec![ChoiceValue::Number { value: x }]),
            ]},
        };
        let before = snapshot(&game);
        assert!(game.submit(&order(foreign, 3)).is_err());
        assert!(game.submit(&order(*donor, 5)).is_err());
        assert_eq!(snapshot(&game), before);
        game.submit(&order(*donor, 3)).unwrap();
        assert!(game.state.object(*donor).unwrap().tapped);
        let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.cast_method, CastMethod::Harmonize);
        assert_eq!(paid.declaration.announced_x, Some(3));
        assert_eq!(paid.mana_spent, [0,0,0,2,0,0]);
        assert_eq!(paid.objects.len(), 1);
        assert!(paid.objects[0].tap_paid);
        let original = &crate::game::scheduler::stack(&game.state)[0];
        let mut forged = original.clone();
        forged.paid_cost.as_mut().unwrap().declaration.announced_x = Some(2);
        let ability = game.catalog.ability(&paid.ability).unwrap();
        assert!(validate_cast_method_receipt(
            &game.state, &game.catalog, &forged, ability, Zone::Graveyard,
        ).is_err());
        let mut forged = original.clone();
        forged.paid_cost.as_mut().unwrap().objects[0].tap_paid = false;
        assert!(validate_cast_method_receipt(
            &game.state, &game.catalog, &forged, ability, Zone::Graveyard,
        ).is_err());

        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        if countered {
            let target_id = crate::game::scheduler::stack(&restored.state)[0].id;
            let counter = command(&restored, B, |action| matches!(action, Action::Cast { .. }),
                vec![target(Target::Stack { stack: target_id })]);
            restored.submit(&counter).unwrap();
            pass(&mut restored, B);
            pass(&mut restored, A);
        } else {
            pass(&mut restored, B);
        }
        assert_eq!(restored.state.object(stable_object(&restored, BOLT)).unwrap().zone, Zone::Exile);
        assert_eq!(restored.state.objects_in(A, Zone::Exile).len(), if countered { 1 } else { 4 });
    }
}

#[test]
fn harmonize_fixed_price_can_be_paid_without_tapping_a_creature() {
    let mut spell = card(BOLT, "Fixed graveyard witness", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:harmonize"),
        AbilityKind::CastPermission { permission: CastPermission::Harmonize {
            mana: ManaCost { generic: 1, colored: [0, 0, 0, 1, 0, 0] },
            announced_x: false,
        }}, vec![], vec![],
    ));
    let mut bad = spell.clone();
    bad.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![bad]).is_err());
    let mut game = v6_game(
        vec![spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(BOLT, A, Zone::Graveyard),
             fixture_card(MOUNTAIN, A, Zone::Battlefield),
             fixture_card(MOUNTAIN, A, Zone::Battlefield)],
    );
    let decision = decision(&game, A);
    let offer = decision.offers.iter().find(|offer|
        offered_cast_route(offer) == Some(OfferedCastRoute::Harmonize)).unwrap();
    assert!(offer.choices.iter().all(|slot| !matches!(slot.id.as_str(), "x" | "cost_0")));
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    let [entry] = crate::game::scheduler::stack(&game.state) else { panic!("expected a paid spell") };
    let announcement = entry.action_announcement.unwrap();
    assert!(np_rules_actions_casting::cast_paths::committed_graveyard_cast_arrival(&super::hosts::RuntimeCastingHost, &game.state, entry, announcement).is_some());
    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().announced_source.incarnation += 1;
    assert!(np_rules_actions_casting::cast_paths::committed_graveyard_cast_arrival(&super::hosts::RuntimeCastingHost, &game.state, &forged, announcement).is_none());
    let mut misplaced = entry.clone();
    misplaced.id = crate::game::state::StackId(entry.id.0 + 1);
    assert!(np_rules_actions_casting::cast_paths::committed_graveyard_cast_arrival(&super::hosts::RuntimeCastingHost, &game.state, &misplaced, announcement).is_none());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.player(A).unwrap().life, 42);
    assert_eq!(restored.state.object(stable_object(&restored, BOLT)).unwrap().zone, Zone::Exile);
}

#[test]
fn commander_flashback_prices_only_owned_commanders_in_the_two_printed_zones() {
    let mut spell = card(BOLT, "Commander Flashback witness", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    spell.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{BOLT}:static:front:n1"),
        AbilityKind::CastPermission { permission: CastPermission::CommanderFlashback {
            mana: ManaCost { generic: 4, colored: [0,0,0,1,0,0] },
        }}, vec![], vec![],
    ));
    let mut commander = card(ISAMARU, "Owned commander", CardType::Creature, ManaColor::White);
    commander.legendary = true;
    commander.mana_cost.as_mut().unwrap().generic = 1;
    let route = Some(OfferedCastRoute::Flashback);
    for (zone, owner, controller, available) in [
        (Zone::Command, A, A, true),
        (Zone::Battlefield, A, B, true),
        (Zone::Battlefield, B, A, false),
        (Zone::Hand, A, A, false),
    ] {
        let mut field = fixture_card(ISAMARU, owner, zone);
        field.controller = controller;
        field.commander = true;
        let mut game = v6_game(
            vec![spell.clone(), commander.clone(), card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],
            vec![field, fixture_card(BOLT,A,Zone::Graveyard),
                fixture_card(MOUNTAIN,A,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(MOUNTAIN,A,Zone::Battlefield)],
        );
        let pending = decision(&game,A);
        let offered = pending.offers.iter().find(|offer| offered_cast_route(offer) == route);
        assert_eq!(offered.is_some(),available);
        if let Some(offer) = offered {
            let order = Command {
                pilot:A, expected_revision:pending.revision, decision_id:pending.id, offer_id:offer.id,
                selection:Selection::default(),
            };
            game.submit(&order).unwrap();
            let entry = &crate::game::scheduler::stack(&game.state)[0];
            let paid = entry.paid_cost.as_ref().unwrap();
            assert_eq!(paid.declaration.cast_method,CastMethod::Flashback);
            assert_eq!(paid.mana_spent,[0,0,0,3,0,0]);
            let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
            pass(&mut restored,A);
            pass(&mut restored,B);
            assert_eq!(restored.state.player(A).unwrap().life,42);
            assert_eq!(restored.state.object(stable_object(&restored,BOLT)).unwrap().zone,Zone::Exile);
        }
    }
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
    use np_rules_actions_payment::resources::{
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
fn source_counter_placement_cost_replays_pending_untap_at_priority() {
    use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
    let id = "46000000-0000-0000-0000-000000000081";
    let mut creature = card(id, "Source payment fixture", CardType::Creature, ManaColor::Green);
    let mut ability = activated(
        id, "self-untap", ActivationCost {
            mana: fixed_cost(0), tap_source: false, untap_source: false, sacrifice_source: false,
            exile_source: false, discard_source: false, life_payment: 0, loyalty_delta: None,
            crew_power: None, energy_payment: 0, selected_cost: None, station: None,
        }, ActivationResult::Stack, vec![Operation::UntapSource],
    );
    let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
    activation.requirements.source_payment = Some(ActivationSourcePayment::PlaceMinusOneMinusOne);
    creature.abilities.push(ability);
    let mut start = fixture_card(id, A, Zone::Battlefield);
    start.tapped = true;
    let mut game = v6_game(vec![creature], vec![start]);
    let source = stable_object(&game, id);
    let pick = |action: &Action| matches!(action, Action::Activate { source: object, .. } if *object == source);
    let stale = command(&game, A, pick, vec![target(Target::Player { seat: B })]);
    let before = snapshot(&game);
    assert!(game.submit(&stale).is_err());
    assert_eq!(snapshot(&game), before);

    let pay = command(&game, A, pick, vec![]);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(game.submit(&pay).unwrap().events, replay.submit(&pay).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(game.state.object(source).unwrap().tapped);
    assert_eq!(game.state.counter_count(source, "-1/-1").unwrap(), 1);
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        assert_eq!(snapshot(&game), snapshot(&restored));
    }
    assert!(!game.state.object(source).unwrap().tapped);
    assert_eq!(game.state.counter_count(source, "-1/-1").unwrap(), 1);

    // A second activation may pay on an untapped source. At zero toughness
    // state-based actions remove it before the old ability can untap it.
    let lethal = command(&game, A, pick, vec![]);
    game.submit(&lethal).unwrap();
    assert!(game.state.object(source).is_err());
    assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        assert_eq!(snapshot(&game), snapshot(&restored));
    }
    assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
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
fn channel_cohort_damage_uses_the_discarded_source_and_committed_x_after_restore() {
    use crate::game::artifacts::{
        ActivationAccess, Keyword, fixture_ability, fixture_catalog_v6,
        quantity::{AmountExpr, BoundAmountRef}, recipient::{DamageBatch, RecipientRef},
    };

    const SOURCE: &str = "92000000-0000-4000-8000-00000000031a";
    const FLYING: &str = "92000000-0000-4000-8000-00000000031b";
    const GROUND: &str = "92000000-0000-4000-8000-00000000031c";
    let ability_id = format!("{SOURCE}:ability:ab2");
    for (color, pips, flying, land_id, land_name) in [
        (ManaColor::Green, 2, true, FOREST, "Forest"),
        (ManaColor::Red, 3, false, MOUNTAIN, "Mountain"),
    ] {
        let mut authored = card(SOURCE, "Creature with Channel", CardType::Creature, color);
        let mut colored = [0; 6];
        colored[color.index()] = pips;
        let mut activation = fixture_ability(
            ability_id.clone(),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::HandOwner,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 0, colored },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: true,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            vec![],
            vec![Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    recipients: vec![RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            keywords_all: if flying { vec![Keyword::Flying] } else { vec![] },
                            keywords_none: if flying { vec![] } else { vec![Keyword::Flying] },
                            ..Default::default()
                        },
                    }],
                },
            }],
        );
        activation.costs = Some(CostSpec { x_units: 1, ..Default::default() });
        authored.abilities.push(activation);
        let mut wrong_price = authored.clone();
        wrong_price.abilities[1].costs.as_mut().unwrap().x_units = 2;
        assert!(fixture_catalog_v6(vec![wrong_price]).is_err());
        let mut wrong_cost = authored.clone();
        let AbilityKind::Activated { activation } = &mut wrong_cost.abilities[1].kind
            else { unreachable!() };
        activation.cost.discard_source = false;
        assert!(fixture_catalog_v6(vec![wrong_cost]).is_err());
        let mut wrong_cohort = authored.clone();
        let Operation::DamageBatch { batch } = &mut wrong_cohort.abilities[1].instructions[0]
            else { unreachable!() };
        batch.recipients.push(RecipientRef::Opponents);
        assert!(fixture_catalog_v6(vec![wrong_cohort]).is_err());

        let mut flyer = card(FLYING, "Flying creature", CardType::Creature, ManaColor::White);
        flyer.keywords.push(Keyword::Flying);
        let mut cards = vec![
            fixture_card(SOURCE, A, Zone::Hand),
            fixture_card(FLYING, B, Zone::Battlefield),
            fixture_card(GROUND, B, Zone::Battlefield),
        ];
        cards.extend((0..u32::from(pips) + 2).map(|_| fixture_card(land_id, A, Zone::Battlefield)));
        let mut game = v6_game(vec![
            authored, flyer, card(GROUND, "Ground creature", CardType::Creature, ManaColor::White),
            card(land_id, land_name, CardType::Land, color),
        ], cards);
        let source = stable_object(&game, SOURCE);
        let action = |action: &Action| matches!(action, Action::Activate { source: object, ability }
            if *object == source && *ability == ability_id);
        let selection = |x| vec![choice("x", vec![ChoiceValue::Number { value: x }])];
        let before = snapshot(&game);
        let too_much = command(&game, A, action, selection(3));
        assert!(game.submit(&too_much).is_err());
        assert_eq!(snapshot(&game), before);
        let paid = command(&game, A, action, selection(2));
        game.submit(&paid).unwrap();
        let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.declaration.announced_x, Some(2));
        assert_eq!(receipt.mana_spent[color.index()], u32::from(pips) + 2);
        assert_eq!(receipt.source_payment.as_ref().unwrap().object, source);
        assert!(receipt.source_damage.is_some());
        assert!(game.state.object(source).is_err());
        assert!(events::journal(&game.state).iter().any(|row| matches!(&row.kind,
            events::EventKind::AbilityActivated { ability, channel_x: Some(2), .. }
                if *ability == ability_id)));

        let saved = game.snapshot();
        let mut changed = serde_json::to_value(&saved).unwrap();
        changed["state"]["scheduler"]["stack"][0]["paid_cost"]["declaration"]["announced_x"] =
            serde_json::json!(1);
        let changed = serde_json::from_value(changed).unwrap();
        assert!(Game::restore(Arc::clone(&game.catalog), changed).is_err());
        let mut game = Game::restore(Arc::clone(&game.catalog), saved).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let victim = if flying { FLYING } else { GROUND };
        let survivor = if flying { GROUND } else { FLYING };
        assert!(game.state.cards().any(|card| card.definition == victim && card.zone == Zone::Graveyard));
        assert!(game.state.cards().any(|card| card.definition == survivor && card.zone == Zone::Battlefield
            && card.marked_damage == 0));
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn activated_amass_checks_death_and_paid_x_then_restores_army_choice() {
    use crate::game::artifacts::activation::ActivationAccess;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, QueryDomain, TurnMetric, ZoneScope};
    use crate::game::artifacts::fixture_ability;

    let mut land = card(PLAINS, "Amass land", CardType::Land, ManaColor::Black);
    land.basic = false;
    land.subtypes.clear();
    let activation_id = format!("{PLAINS}:ability:ab2");
    let mut activation = fixture_ability(
        activation_id.clone(),
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 0, colored: [0, 0, 1, 0, 0, 0] },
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
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: crate::game::artifacts::ActivationRequirements {
                    condition: Some(*public_cast_threshold(
                        QueryDomain::TurnHistory(TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers }),
                        ObjectPredicate::default(),
                        1,
                    )),
                    ..Default::default()
                },
            },
        },
        vec![],
        vec![Operation::Amass {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            subtype: "orc".into(),
        }],
    );
    activation.costs = Some(CostSpec { x_units: 2, ..Default::default() });
    land.abilities.push(activation);
    let mut unpriced = land.clone();
    unpriced.abilities[1].costs = None;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![unpriced]).is_err());

    let mut army = card(ELVES, "Army", CardType::Creature, ManaColor::Green);
    army.subtypes = vec!["army".into()];
    let mut cards = vec![fixture_card(PLAINS, A, Zone::Battlefield),
        fixture_card(ELVES, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield)];
    cards.extend((0..5).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    let mut game = v6_game(vec![land, army,
        card(ISAMARU, "Creature", CardType::Creature, ManaColor::White),
        card(FOREST, "Swamp", CardType::Land, ManaColor::Black)], cards);
    let source = stable_object(&game, PLAINS);
    let pick = |action: &Action| matches!(action, Action::Activate { source: obj, ability }
        if *obj == source && *ability == activation_id);
    assert!(!decision(&game, A).offers.iter().any(|offer| pick(&offer.action)));
    let dead = stable_object(&game, ISAMARU);
    let proposal = events::ZoneProposal::for_object(&game.state, dead, Zone::Graveyard, None).unwrap();
    events::move_zone(&mut game.state, &game.catalog, proposal).unwrap();
    let select_x = |x| vec![choice("x", vec![ChoiceValue::Number { value: x }])];
    let too_large = command(&game, A, pick, select_x(3));
    let before = snapshot(&game);
    assert!(game.submit(&too_large).is_err());
    assert_eq!(snapshot(&game), before);
    let announce = command(&game, A, pick, select_x(2));
    game.submit(&announce).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    let paid = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.announced_x, Some(2));
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), 5);

    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let pending = decision(&game, A);
    let slot_id = crate::game::scheduler::replies::SELECTION_CARDS;
    let offer = pending.offers.iter().find(|offer| offer.choices.iter().any(|s| s.id == slot_id)).unwrap();
    let slot = offer.choices.iter().find(|s| s.id == slot_id).unwrap();
    assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 2));
    let opponent = game.state.cards().find(|card| card.definition == ELVES && card.owner == B)
        .unwrap().reference();
    let reply = |value| Command {
        pilot: A, expected_revision: pending.revision, decision_id: pending.id,
        offer_id: offer.id, selection: Selection { choices: vec![choice(slot_id, vec![value])] },
    };
    let before = snapshot(&game);
    assert!(game.submit(&reply(ChoiceValue::Target { target: Target::Object { object: opponent } })).is_err());
    assert_eq!(snapshot(&game), before);
    let ChoiceValue::Target { target: Target::Object { object: chosen } } = slot.options[1] else {
        panic!("amass must choose an Army occurrence");
    };
    game.submit(&reply(slot.options[1].clone())).unwrap();
    assert_eq!(game.state.object(chosen).unwrap().counters.get("+1/+1"), Some(&2));
    assert!(crate::game::layers::current_characteristics(&game.state, &game.catalog, chosen)
        .unwrap().unwrap().subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("orc")));
    assert_eq!(game.state.object(opponent).unwrap().counters.get("+1/+1"), None);
}

#[test]
fn artifact_search_uses_the_announced_and_paid_loyalty_x_after_restore() {
    use crate::game::artifacts::{
        ActivationAccess, ActivationRequirements, CounterKind, LibraryCardFilter,
        LibraryInstruction, LibrarySearchDestination, LibrarySelection, fixture_catalog_v6,
    };
    use crate::game::events::LibraryActionKind;

    const WALKER: &str = "4aeafdf3-7828-4114-8c74-3bd46357caec";
    const ZERO: &str = "46000000-0000-0000-0000-000000000090";
    const EXACT: &str = "46000000-0000-0000-0000-000000000091";
    const ABOVE: &str = "46000000-0000-0000-0000-000000000092";
    let mut walker = v6_card(
        WALKER, "Tezzeret the Seeker", CardType::Planeswalker, ManaColor::Blue,
        Some(ManaCost { generic: 3, colored: [0, 2, 0, 0, 0, 0] }),
    );
    walker.legendary = true;
    let search = |kind| Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLibrary {
                filter: LibraryCardFilter {
                    types_all: vec![kind],
                    mana_value_at_most_announced_x: true,
                    ..Default::default()
                },
                max_count: 1,
                destination: LibrarySearchDestination::Battlefield,
                reveal: false,
                max_count_expr: None,
                ordered: false,
                exile_free_cast_this_turn: false,
            },
        },
    };
    let mut ability = walker.abilities[0].clone();
    ability.id = format!("{WALKER}:ability:ab2");
    ability.kind = AbilityKind::Activated {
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
                loyalty_delta: Some(0),
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    };
    ability.costs = Some(CostSpec { loyalty_x: true, ..Default::default() });
    ability.instructions = vec![search(CardType::Artifact)];
    walker.abilities.push(ability);

    let mut wrong_type = walker.clone();
    wrong_type.abilities[1].instructions = vec![search(CardType::Creature)];
    assert!(fixture_catalog_v6(vec![wrong_type]).is_err());
    let mut unpriced = walker.clone();
    unpriced.abilities[1].costs = None;
    assert!(fixture_catalog_v6(vec![unpriced]).is_err());

    let catalog = Arc::new(fixture_catalog_v6(vec![
        walker,
        v6_card(ZERO, "Zero mana artifact", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(0))),
        v6_card(EXACT, "Three mana artifact", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(3))),
        v6_card(ABOVE, "Four mana artifact", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(4))),
        card(ELVES, "Nonartifact creature", CardType::Creature, ManaColor::Green),
    ]).unwrap());
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "loyalty-x-artifact-search".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B].map(|seat| FixturePlayer {
                label: format!("Pilot {}", seat.0),
                life: 40,
            }).to_vec(),
            cards: std::iter::once(fixture_card(WALKER, A, Zone::Battlefield))
                .chain([ZERO, EXACT, ABOVE, ELVES].map(|id| fixture_card(id, A, Zone::Library)))
                .collect(),
        },
    ).unwrap();
    let source = state.cards().find(|card| card.definition == WALKER).unwrap().reference();
    state.add_counters(source, "loyalty", 4).unwrap();
    let initial = Game::initialize(
        catalog.clone(), state, crate::game::scheduler::initialize_fixture,
    ).unwrap();
    let activate = |action: &Action| matches!(action, Action::Activate { source: object, .. } if *object == source);
    let x = |value| choice("x", vec![ChoiceValue::Number { value }]);
    let mut invalid = Game::restore(catalog.clone(), initial.snapshot()).unwrap();
    let too_much = command(&invalid, A, activate, vec![x(5)]);
    assert!(invalid.submit(&too_much).is_err());
    assert_eq!(snapshot(&invalid), snapshot(&initial));

    for (value, selected_id) in [(0, ZERO), (3, EXACT)] {
        let mut game = Game::restore(catalog.clone(), initial.snapshot()).unwrap();
        let activation = command(&game, A, activate, vec![x(value)]);
        let announced = game.submit(&activation).unwrap();
        assert!(announced.events.iter().any(|event| matches!(
            event.kind,
            EventKind::AbilityActivated { source: object, loyalty_x: Some(paid), .. }
                if object == source && paid == value
        )));
        assert_eq!(game.state.counter_kind_count(source, CounterKind::Loyalty).unwrap(), 4 - value);
        assert!(!game.state.object(source).unwrap().tapped);
        assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
        }
        assert_eq!(snapshot(&game), snapshot(&replay));

        let picked = stable_object(&game, selected_id);
        let zero = stable_object(&game, ZERO);
        let search_offer = |action: &Action| *action == Action::Choose;
        let options = decision(&game, A).offers.into_iter()
            .find(|offer| search_offer(&offer.action)).unwrap().choices.remove(0);
        let target = |object| ChoiceValue::Target { target: Target::Object { object } };
        assert_eq!(options.id, crate::game::scheduler::replies::SELECTION_CARDS);
        assert_eq!((options.min, options.max), (0, 1));
        assert!(options.options.contains(&target(zero)));
        assert!(options.options.contains(&target(picked)));
        assert_eq!(options.options.len(), if value == 0 { 1 } else { 2 });
        for illegal in [stable_object(&game, ABOVE), stable_object(&game, ELVES)] {
            let bad = command(&game, A, search_offer, vec![choice(crate::game::scheduler::replies::SELECTION_CARDS, vec![target(illegal)])]);
            assert!(game.submit(&bad).is_err());
            assert_eq!(snapshot(&game), snapshot(&replay));
        }

        let respond = command(&game, A, search_offer, vec![choice(crate::game::scheduler::replies::SELECTION_CARDS, vec![target(picked)])]);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let resolved = game.submit(&respond).unwrap();
        assert_eq!(resolved.events, restored.submit(&respond).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        let arrived = game.state.card(picked.id).unwrap();
        assert_eq!(arrived.zone, Zone::Battlefield);
        assert!(!arrived.tapped);
        assert!(resolved.events.iter().any(|event| matches!(event.kind,
            EventKind::LibraryAction {
                actor: A, owner: A,
                action: LibraryActionKind::Search { searched: true, moved: 1, shuffled: true },
            }
        )));
    }
}

#[test]
fn owned_creature_flash_changes_timing_only_and_follows_its_source() {
    let mut grantor = v6_card(CLAW, "Timing source", CardType::Creature, ManaColor::White, Some(fixed_cost(2)));
    let mut flash = grantor.abilities[0].clone();
    flash.id = format!("{CLAW}:static");
    flash.kind = AbilityKind::OwnedCreatureFlash;
    grantor.abilities.push(flash);
    let mut game = v6_game(vec![grantor], vec![
        fixture_card(CLAW, A, Zone::Battlefield),
        fixture_card(CLAW, A, Zone::Hand),
        fixture_card(CLAW, B, Zone::Hand),
        fixture_card(CLAW, A, Zone::Graveyard),
    ]);
    let paths = |game: &Game, seat: SeatId, zone: Zone| {
        let player = game.state.player(seat).unwrap();
        let card = game.state.card(game.state.objects_in(seat, zone)[0]).unwrap();
        let ctx = np_rules_actions_casting::PriorityContext { is_active_player: false, in_main_phase: false, stack_is_empty: false };
        np_rules_actions_casting::cast_paths::source_paths(&super::hosts::RuntimeCastingHost, &game.state, &game.catalog, player, ctx,
            card, game.catalog.card(CLAW).unwrap()).unwrap().len()
    };
    assert_eq!(paths(&game, A, Zone::Hand), 1);
    assert_eq!(paths(&game, B, Zone::Hand), 0);
    assert_eq!(paths(&game, A, Zone::Graveyard), 0);
    let source = game.state.objects_in(A, Zone::Battlefield)[0];
    let reference = game.state.card(source).unwrap().reference();
    game.state.change_control(reference, B).unwrap();
    assert_eq!(paths(&game, A, Zone::Hand), 0);
    assert_eq!(paths(&game, B, Zone::Hand), 1);
    game.state.object_mut(reference).unwrap().phased_out = true;
    assert_eq!(paths(&game, B, Zone::Hand), 0);
}

#[test]
fn crew_toughness_offer_and_commit_use_the_same_live_stat() {
    use crate::game::artifacts::continuous::{ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding};
    let vehicle_id = "40000000-0000-0000-0000-000000000085";
    let mut vehicle = v6_card(vehicle_id, "Vehicle", CardType::Artifact, ManaColor::Colorless, Some(fixed_cost(2)));
    vehicle.subtypes = vec!["vehicle".into()];
    let mut creature = v6_card(CLAW, "Pilot", CardType::Creature, ManaColor::White, Some(fixed_cost(2)));
    creature.power = Some(0);
    creature.toughness = Some(6);
    let base = ContinuousModifier {
        recipients: RecipientBinding::SourceObject { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
        } },
        modifier: Default::default(),
    };
    let modifier: QualifiedContinuousModifier = serde_json::from_value(serde_json::json!({
        "base":base, "granted_abilities":[GrantedAbility::CrewWithToughness]
    })).unwrap();
    let mut bonus = creature.abilities[0].clone();
    bonus.id = format!("{CLAW}:static");
    bonus.kind = AbilityKind::QualifiedContinuous { modifier };
    creature.abilities.push(bonus);
    let game = v6_game(vec![vehicle, creature], vec![
        fixture_card(vehicle_id, A, Zone::Battlefield), fixture_card(CLAW, A, Zone::Battlefield)
    ]);
    let vehicle = stable_object(&game, vehicle_id);
    let pilot = stable_object(&game, CLAW);
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    assert_eq!(frame.current(pilot).unwrap().unwrap().power, Some(0));
    assert!(np_rules_actions_casting::activation::can_crew(&super::hosts::RuntimeCastingHost, &game.state, &game.catalog, A, vehicle, 6).unwrap());
    assert!(!np_rules_actions_casting::activation::can_crew(&super::hosts::RuntimeCastingHost, &game.state, &game.catalog, A, vehicle, 7).unwrap());
    assert_eq!(object_payment::validate_crew_tap(&frame, A, vehicle, 6, &[pilot]).unwrap(), 6);
    assert!(object_payment::validate_crew_tap(&frame, A, vehicle, 7, &[pilot]).is_err());
    assert!(object_payment::validate_saddle_tap(&frame, A, vehicle, 1, &[pilot]).is_err());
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
    use super::object_payment::validate_crew_tap;
    use np_rules_actions_payment::object_payment::crew_power_bonus_for_object;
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
    let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(&super::hosts::RuntimePaymentHost, frame.state(), frame.catalog());
    assert_eq!(crew_power_bonus_for_object(&p_frame, crew_ref, false).unwrap(), 2);
    assert_eq!(crew_power_bonus_for_object(&p_frame, crew_ref, true).unwrap(), 0);
    assert_eq!(
        validate_crew_tap(&frame, A, vehicle_ref, 3, &[crew_ref]).unwrap(),
        3
    );
    assert!(validate_crew_tap(&frame, A, vehicle_ref, 4, &[crew_ref]).is_err());

    assert_eq!(frame.current(saddle_ref).unwrap().unwrap().power, Some(1));
    // 1/1 Pilot with saddle_mounts=true contributes +2 for both Crew and Saddle.
    assert_eq!(crew_power_bonus_for_object(&p_frame, saddle_ref, false).unwrap(), 2);
    assert_eq!(crew_power_bonus_for_object(&p_frame, saddle_ref, true).unwrap(), 2);
    assert_eq!(
        validate_crew_tap(&frame, A, vehicle_ref, 3, &[saddle_ref]).unwrap(),
        3
    );
    assert!(np_rules_actions_casting::activation::can_crew(&super::hosts::RuntimeCastingHost, &game.state, &game.catalog, A, vehicle_ref, 6).unwrap());
    assert!(!np_rules_actions_casting::activation::can_crew(&super::hosts::RuntimeCastingHost, &game.state, &game.catalog, A, vehicle_ref, 7).unwrap());
    let mut hidden = game.state.clone();
    hidden.object_mut(saddle_ref).unwrap().face_down = true;
    hidden.set_face_down_form_for_test(
        saddle_ref, Some(crate::game::state::FaceDownForm::Manifest),
    ).unwrap();
    assert!(!np_rules_actions_casting::activation::can_crew(&super::hosts::RuntimeCastingHost, &hidden, &game.catalog, A, vehicle_ref, 6).unwrap());
    let frame = CharacteristicRead::new(&hidden, &game.catalog);
    let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(&super::hosts::RuntimePaymentHost, frame.state(), frame.catalog());
    assert_eq!(crew_power_bonus_for_object(&p_frame, saddle_ref, true).unwrap(), 0);
    assert_eq!(crew_power_bonus_for_object(&p_frame, saddle_ref, false).unwrap(), 0);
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
fn counter_price_uses_announced_x_and_restores_the_target_controller_choice() {
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let mut creature = card(ELVES, "Free creature", CardType::Creature, ManaColor::Green);
    creature.mana_cost = Some(fixed_cost(0));
    let mut counter = card(COUNTERSPELL, "Variable tax", CardType::Instant, ManaColor::Blue);
    counter.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true, predicate: None,
    }];
    counter.abilities[0].instructions = vec![Operation::CounterUnlessPaidAmount {
        target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), result: None,
    }];
    let mut game = v6_game(vec![
        creature, counter, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
    ], vec![
        fixture_card(ELVES, A, Zone::Hand), fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(COUNTERSPELL, B, Zone::Hand),
        fixture_card(PLAINS, B, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield),
    ]);
    let cast = |a: &Action| matches!(a, Action::Cast { .. });
    let creature_order = command(&game, A, cast, vec![]);
    game.submit(&creature_order).unwrap();
    let id = crate::game::scheduler::stack(&game.state)[0].id;
    pass(&mut game, A);
    let counter_order = command(&game, B, cast, vec![
        choice("x", vec![ChoiceValue::Number { value: 1 }]),
        target(Target::Stack { stack: id }),
    ]);
    game.submit(&counter_order).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert_eq!(game.decision_owner(), Some(A));
    for (answer, survives) in [("pay", true), ("decline", false)] {
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let response = command(&restored, A, |a| *a == Action::Choose, vec![
            choice("resolution_payment", vec![ChoiceValue::Option { id: answer.into() }]),
        ]);
        restored.submit(&response).unwrap();
        assert_eq!(crate::game::scheduler::stack(&restored.state).iter().any(|entry| entry.id == id), survives);
        assert_eq!(restored.state.object(stable_object(&restored, FOREST)).unwrap().tapped, survives);
    }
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
    let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(frame.state(), frame.catalog(), &super::hosts::RuntimeTargetsHost);
    let offered = np_rules_actions_targets::actions::grouped_targets::group_slots(&t_frame, context, None, &groups).unwrap().unwrap();
    assert_eq!(offered[0].options, vec![ChoiceValue::Target { target: Target::Player { seat: B } }]);
    let missing = Selection { choices: vec![choice("target_group_0", vec![
        ChoiceValue::Target { target: Target::Player { seat: SeatId(2) } }
    ])] };
    assert!(grouped_targets::quote_groups(&frame, context, None, &groups, &[], &missing).is_err());
    groups[1].count = TargetCount::up_to(1);
    let optional = np_rules_actions_targets::actions::grouped_targets::group_slots(&t_frame, context, None, &groups).unwrap().unwrap();
    assert_eq!(optional[0].options.len(), 2);
    groups[1].count = TargetCount::Fixed(1);
    let only = game.state.card(game.state.objects_in(B, Zone::Battlefield)[0]).unwrap().reference();
    game.state.object_mut(only).unwrap().phased_out = true;
    let frame = CharacteristicRead::new(&game.state, &game.catalog);
    let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(frame.state(), frame.catalog(), &super::hosts::RuntimeTargetsHost);
    assert!(np_rules_actions_targets::actions::grouped_targets::group_slots(&t_frame, context, None, &groups).unwrap().is_none());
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

#[test]
fn public_zero_activation_is_offered_to_noncontroller_without_exposing_other_actions() {
    use crate::game::artifacts::{ActivationAccess, RecipientRef, fixture_ability, fixture_catalog_v6};
    let mut enchantment = card(ELVES,"Public Source",CardType::Enchantment,ManaColor::Black);
    let mut spec = ActivationSpec::from_v1(ManaColor::Black);
    spec.result = ActivationResult::Stack;
    spec.cost.tap_source = false;
    let mut restricted = fixture_ability(format!("{ELVES}:private"),
        AbilityKind::Activated {activation:spec.clone()},vec![],vec![Operation::GainLife {amount:1}]);
    enchantment.abilities.push(restricted.clone());
    spec.access = ActivationAccess::BattlefieldAnyPlayer;
    assert!(spec.validate_for_version(None,5).is_err());
    restricted.id = format!("{ELVES}:public");
    restricted.kind = AbilityKind::Activated {activation:spec};
    enchantment.abilities.push(restricted);
    assert!(fixture_catalog_v6(vec![enchantment.clone()]).is_err());
    enchantment.abilities[2].instructions = vec![Operation::DestroySource,Operation::ScheduleTurnSkip {
        recipient:RecipientRef::Controller,
        boundary:crate::game::scheduler::SkippableBoundary::NextTurn,
        count:1,scope:crate::game::artifacts::instruction::TurnSkipScope::Next,
    }];
    let mut game = v6_game(vec![enchantment],vec![fixture_card(ELVES,B,Zone::Battlefield)]);
    let public = |act:&Action| matches!(act,Action::Activate { ability,.. } if ability.ends_with(":public"));
    assert!(!decision(&game,A).offers.iter().any(|offer| matches!(&offer.action,
        Action::Activate {ability,..} if ability.ends_with(":private"))));
    let select = command(&game,A,public,vec![]);
    game.submit(&select).unwrap();
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&game));
}

#[test]
fn power_gated_activation_replays_at_threshold_and_rejects_lower_power() {
    use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, Keyword};
    let mut creature = card(ELVES, "Test Adept", CardType::Creature, ManaColor::Green);
    creature.keywords.push(Keyword::Haste);
    let mut spec = ActivationSpec::from_v1(ManaColor::Green);
    spec.requirements.minimum_source_power = Some(4);
    assert!(spec.validate_for_version(None, 6).is_err());
    spec.result = ActivationResult::Stack;
    assert!(spec.validate_for_version(None, 5).is_err());
    spec.validate_for_version(None, 6).unwrap();
    creature.abilities.push(fixture_ability(
        format!("{ELVES}:power"), AbilityKind::Activated { activation: spec },
        vec![], vec![Operation::GainLife { amount: 1 }],
    ));
    let catalog = Arc::new(fixture_catalog_v6(vec![creature]).unwrap());
    let create = |counters| {
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "power-gate".into(), seed: 950, first_player: A,
            config: GameConfig::default(),
            players: [A, B].map(|seat| FixturePlayer { label: format!("P{}", seat.0), life: 40 }).to_vec(),
            cards: vec![fixture_card(ELVES, A, Zone::Battlefield)],
        }).unwrap();
        let object = state.battlefield().next().unwrap().reference();
        state.add_counters(object, "+1/+1", counters).unwrap();
        Game::initialize(catalog.clone(), state, crate::game::scheduler::initialize_fixture).unwrap()
    };
    let is_activation = |action: &Action| matches!(action, Action::Activate { ability, .. } if ability.ends_with(":power"));
    let below = create(1);
    assert!(!decision(&below, A).offers.iter().any(|o| is_activation(&o.action)));
    let mut first = create(2);
    let mut replay = create(2);
    let action = command(&first, A, is_activation, vec![]);
    first.submit(&action).unwrap();
    replay.submit(&action).unwrap();
    assert_eq!(snapshot(&first), snapshot(&replay));
    assert!(!decision(&first, A).offers.iter().any(|o| is_activation(&o.action)));
}

mod exile_for_later;

mod suspend;

fn room_witness() -> CardDefinition {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability};
    use crate::game::state::RoomDoor;

    let id = "46000000-0000-4000-8000-000000000085";
    let name = "West Door // East Door";
    let mut room = card(id, name, CardType::Enchantment, ManaColor::Red);
    room.layout = CardLayout::Split;
    room.color_identity.push(ManaColor::Green);
    room.subtypes = vec!["room".into()];
    room.abilities[0].id = format!("{id}:spell:West Door");
    let left = fixture_ability(format!("{id}:left"), AbilityKind::Triggered {
        event: TriggerEvent::SelfRoomUnlocked { door: Some(RoomDoor::Left) },
    }, vec![], vec![Operation::GainLife { amount: 1 }]);
    let right = fixture_ability(format!("{id}:right"), AbilityKind::Triggered {
        event: TriggerEvent::SelfRoomUnlocked { door: Some(RoomDoor::Right) },
    }, vec![], vec![Operation::GainLife { amount: 2 }]);
    let full = fixture_ability(format!("{id}:full"), AbilityKind::Triggered {
        event: TriggerEvent::SelfRoomUnlocked { door: None },
    }, vec![], vec![Operation::GainLife { amount: 4 }]);
    room.abilities.push(left);
    let mut secondary = room.abilities[0].clone();
    secondary.id = format!("{id}:spell:East Door");
    room.secondary_face = Some(CardFaceDefinition {
        name: "East Door".into(), face_id: "East Door".into(), card_types: vec![CardType::Enchantment],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec!["room".into()],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![],
        colors: vec![ManaColor::Green],
        mana_cost: Some(ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] }),
        aura_enchant: None, saga_final_chapter: None, abilities: vec![secondary, right, full],
    });
    room
}

#[test]
fn room_cast_faces_open_only_the_resolving_door_and_unlock_replays() {
    use crate::game::state::RoomDoor;
    for first in [RoomDoor::Left, RoomDoor::Right] {
        let room = room_witness();
        let id = room.id.clone();
        let mut game = v6_game(
            vec![room, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
            vec![fixture_card(&id, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield)],
        );
        let face = match first { RoomDoor::Left => "West Door", RoomDoor::Right => "East Door" };
        let spell = format!("{id}:spell:{face}");
        let initial = decision(&game, A);
        assert_eq!(initial.offers.iter().filter(|offer| matches!(offer.action, Action::Cast { .. })).count(), 2);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { ability, .. } if *ability == spell), vec![]);
        game.submit(&cast).unwrap();
        assert!(decision(&game, A).offers.iter().all(|offer| !matches!(offer.action, Action::UnlockRoom { .. })));
        pass(&mut game, A);
        let arrival = pass(&mut game, B);
        let permanent = game.state.battlefield().find(|card| card.definition == id).unwrap().reference();
        assert!(arrival.events.iter().any(|entry| matches!(entry.kind, EventKind::RoomUnlocked {
            permanent: actual, door, unlocked_mask, ..
        } if actual == permanent && door == first && unlocked_mask == first.bit())));
        assert_eq!(game.state.object(permanent).unwrap().unlocked_doors.as_ref().unwrap().unlocked_names(), vec![face]);
        let facts = current_characteristics(&game.state, &game.catalog, permanent).unwrap().unwrap();
        assert_eq!(facts.name, face);
        assert_eq!(facts.mana_value, Some(1));
        assert!(!decision(&game, A).offers.iter().any(|offer| matches!(offer.action, Action::UnlockRoom { .. })));
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(A).unwrap().life, 40 + if first == RoomDoor::Left { 1 } else { 2 });

        let second = first.other();
        let allowed = |action: &Action| matches!(action,
            Action::UnlockRoom { source, door } if *source == permanent && *door == second);
        let unlock = command(&game, A, allowed, vec![]);
        let offer = decision(&game, A).offers.into_iter().find(|offer| allowed(&offer.action)).unwrap();
        assert!(current_quote(&game, A, &offer, vec![]).unwrap().can_finish);
        let foreign = Command { pilot: B, ..unlock.clone() };
        reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let transition = game.submit(&unlock).unwrap();
        assert_eq!(transition.events, restored.submit(&unlock).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert!(transition.events.iter().any(|entry| matches!(entry.kind, EventKind::RoomUnlocked {
            permanent: actual, door, unlocked_mask: 3, ..
        } if actual == permanent && door == second)));
        for suffix in [if second == RoomDoor::Left { "left" } else { "right" }, "full"] {
            assert!(transition.events.iter().any(|entry| matches!(&entry.kind,
                EventKind::TriggerDiscovered { occurrence } if occurrence.ability == format!("{id}:{suffix}"))));
        }
        let facts = current_characteristics(&game.state, &game.catalog, permanent).unwrap().unwrap();
        assert_eq!(facts.name, "West Door // East Door");
        assert_eq!(facts.mana_value, Some(2));
    }
}

#[test]
fn room_fixture_without_a_cast_starts_locked_and_only_its_controller_can_pay() {
    use crate::game::state::RoomDoor;
    let room = room_witness();
    let id = room.id.clone();
    let game = v6_game(
        vec![room, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(&id, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield)],
    );
    let room = game.state.battlefield().find(|card| card.definition == id).unwrap();
    let source = room.reference();
    assert!(room.unlocked_doors.as_ref().unwrap().is_empty());
    let facts = current_characteristics(&game.state, &game.catalog, source).unwrap().unwrap();
    assert_eq!(facts.types, vec![CardType::Enchantment]);
    assert_eq!(facts.name, "");
    assert_eq!(facts.mana_value, Some(0));
    assert!(facts.colors.is_empty());
    let timing = PriorityContext { is_active_player: true, in_main_phase: true, stack_is_empty: true };
    let a = priority_offers(&game.state, &game.catalog, &A, timing).unwrap();
    assert!(a.iter().any(|offer| offer.action == Action::UnlockRoom { source, door: RoomDoor::Left }));
    assert!(!a.iter().any(|offer| offer.action == Action::UnlockRoom { source, door: RoomDoor::Right }));
    let b = priority_offers(&game.state, &game.catalog, &B, timing).unwrap();
    assert!(!b.iter().any(|offer| matches!(offer.action, Action::UnlockRoom { .. })));
    let response = priority_offers(&game.state, &game.catalog, &A,
        PriorityContext { stack_is_empty: false, ..timing }).unwrap();
    assert!(!response.iter().any(|offer| matches!(offer.action, Action::UnlockRoom { .. })));
}

mod miracle;
mod amount_resolution;
mod trigger_counter_transactions;

#[test]
fn copy_target_prompt_can_decline_and_cannot_restore_a_different_source() {
    use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};

    fn forged_copy_source(value: &mut serde_json::Value, replacement: &serde_json::Value) -> usize {
        match value {
            serde_json::Value::Object(fields) => {
                if fields.get("kind").and_then(serde_json::Value::as_str) == Some("copy_retarget") {
                    fields.get_mut("request").unwrap()["original"] = replacement.clone();
                    return 1;
                }
                fields.values_mut().map(|child| forged_copy_source(child, replacement)).sum()
            }
            serde_json::Value::Array(values) =>
                values.iter_mut().map(|child| forged_copy_source(child, replacement)).sum(),
            _ => 0,
        }
    }

    let mut original = card(BOLT, "Original instant", CardType::Instant, ManaColor::Red);
    original.abilities[0].targets = vec![TargetRequirement::Player];
    original.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
    let mut copier = card(COUNTERSPELL, "Copy instant", CardType::Instant, ManaColor::Blue);
    copier.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true, predicate: None,
    }];
    copier.abilities[0].instructions = vec![Operation::CopyStackItem {
        source: StackCopySource::Target { slot: 0 },
        target_mode: StackCopyTargetMode::Retarget,
    }];
    let mut game = v6_game(
        vec![original, copier, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield)],
    );
    let casts = |action: &Action| matches!(action, Action::Cast { .. });
    let old_target = Target::Player { seat: B };
    game.submit(&command(&game, A, casts, vec![target(old_target)])).unwrap();
    let original_id = crate::game::scheduler::stack(&game.state)[0].id;
    pass(&mut game, A);
    game.submit(&command(&game, B, casts, vec![target(Target::Stack { stack: original_id })])).unwrap();
    let resolver_id = crate::game::scheduler::stack(&game.state)[1].id;
    pass(&mut game, B);
    pass(&mut game, A);

    let mut forged = serde_json::to_value(game.snapshot()).unwrap();
    assert_eq!(forged_copy_source(&mut forged, &serde_json::to_value(resolver_id).unwrap()), 1);
    assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(forged).unwrap()).is_err());

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let decline = command(&game, B, |action| *action == Action::Choose, vec![]);
    let result = game.submit(&decline).unwrap();
    assert_eq!(result.events, restored.submit(&decline).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let stack = crate::game::scheduler::stack(&game.state);
    assert_eq!(stack.len(), 2);
    assert_eq!(stack[0].id, original_id);
    assert!(result.events.iter().any(|event| matches!(
        event.kind, crate::game::events::EventKind::Scheduler(
            crate::game::scheduler::SchedulerEvent::StackResolved { stack }
        ) if stack == resolver_id
    )));
    assert_eq!(stack[0].object.targets, [old_target]);
    assert!(stack[1].is_copy);
    assert_eq!(stack[1].object.controller, B);
    assert_eq!(stack[1].object.targets, [old_target]);
}

mod attack_history_activation;

#[test]
fn colored_life_cast_offers_price_pays_and_restores_each_color() {
    use crate::game::artifacts::{ControllerRelation, TriggerEvent, fixture_ability};
    use crate::game::events::{self, EventKind};
    use crate::game::scheduler::StackKind;

    for color in ManaColor::ALL.into_iter().filter(|color| *color != ManaColor::Colorless) {
        let mut grant = card(ISAMARU, "Life reduction source", CardType::Creature, color);
        let mut ability = grant.abilities[0].clone();
        ability.id = format!("{ISAMARU}:life");
        ability.kind = AbilityKind::CastCost {
            modifier: CastCostModifier::optional_life_colored_reduction(color),
        };
        grant.abilities.push(ability);
        let mut predicate = CastCostModifier::optional_life_colored_reduction(color).predicate;
        predicate.controller = ControllerRelation::ContextController;
        grant.abilities.push(fixture_ability(
            format!("{ISAMARU}:trigger"),
            AbilityKind::Triggered { event: TriggerEvent::SpellCast { predicate } },
            vec![], vec![Operation::GainLife { amount: 1 }],
        ));
        let spell = card(ELVES, "Permanent spell", CardType::Creature, color);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let mut game = v6_game(vec![grant, spell], vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Hand),
        ]);
        let offer = decision(&game, A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
        let slot = offer.choices.iter().find(|slot| slot.id == "colored_life_0").unwrap();
        assert_eq!((slot.min, slot.max), (0, 1));
        let chosen = choice(&slot.id, slot.options.clone());
        let unpaid = command(&game, A, cast, vec![]);
        assert!(game.submit(&unpaid).is_err());
        assert_eq!(game.state.player(A).unwrap().life, 40);
        let quoted = current_quote(&game, A, &offer, vec![chosen.clone()]).unwrap();
        assert_eq!(quoted.price.unwrap().colored, [0; 6]);
        let order = command(&game, A, cast, vec![chosen]);
        game.submit(&order).unwrap();
        assert_eq!(game.state.player(A).unwrap().life, 38);
        let stack = crate::game::scheduler::stack(&game.state);
        assert_eq!(stack.iter().filter(|entry| entry.object.kind == StackKind::TriggeredAbility).count(), 1);
        let spell_entry = stack.iter().find(|entry| entry.object.kind == StackKind::Spell).unwrap();
        let receipt = spell_entry.paid_cost.as_ref().unwrap();
        assert_eq!(receipt.mana_spent, [0; 6]);
        let payments = events::journal(&game.state).iter().find_map(|row| match &row.kind {
            EventKind::ColoredLifeReductionPaid { spell, payments, .. }
                if Some(*spell) == spell_entry.object.source => Some(payments),
            _ => None,
        }).unwrap();
        assert_eq!(receipt.declaration.colored_life_sources, vec![payments[0].authority.clone()]);
        assert_eq!(payments.len(), 1);
        assert_eq!(payments[0].authority.color, color);
        assert!(matches!(events::event_at(&game.state, payments[0].debit).map(|row| &row.kind),
            Some(EventKind::LifeChanged { seat: A, delta: -2 })));
        Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }
}

#[test]
fn colored_life_cast_rejects_other_caster_type_color_and_insufficient_life() {
    for (source_owner, kind, color, life) in [
        (B, CardType::Creature, ManaColor::Green, 40),
        (A, CardType::Instant, ManaColor::Green, 40),
        (A, CardType::Creature, ManaColor::Red, 40),
        (A, CardType::Creature, ManaColor::Green, 1),
    ] {
        let mut grant = card(ISAMARU, "Life reduction source", CardType::Creature, ManaColor::Green);
        let mut ability = grant.abilities[0].clone();
        ability.id = format!("{ISAMARU}:life");
        ability.kind = AbilityKind::CastCost {
            modifier: CastCostModifier::optional_life_colored_reduction(ManaColor::Green),
        };
        grant.abilities.push(ability);
        let mut spell = card(ELVES, "Excluded spell", kind, color);
        if kind == CardType::Instant {
            spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut game = v6_game(vec![grant, spell], vec![
            fixture_card(ISAMARU, source_owner, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Hand),
        ]);
        game.state.player_mut(A).unwrap().life = life;
        assert!(decision(&game, A).offers.iter().all(|offer| !matches!(offer.action, Action::Cast { .. })));
    }
}

#[test]
fn hybrid_announced_x_sets_only_the_resolving_creature_cohort_after_restore() {
    use crate::game::artifacts::cost::{ExtendedManaCost, SpecialManaSymbol};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let mut spell = card(BOLT, "Mixed mana base spell", CardType::Instant, ManaColor::Red);
    spell.colors = vec![ManaColor::Red, ManaColor::Blue];
    spell.color_identity = spell.colors.clone();
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    spell.abilities[0].costs = Some(CostSpec {
        x_units: 1,
        extended_mana: Some(ExtendedManaCost { symbols: vec![
            SpecialManaSymbol::Hybrid { left: ManaColor::Blue, right: ManaColor::Red },
        ], x_count: 0 }),
        ..Default::default()
    });
    spell.abilities[0].targets.clear();
    spell.abilities[0].instructions = vec![Operation::SetControlledCreatureBaseToX {
        all_creature_types: false,
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    }];
    let mut creature = card(ELVES, "Cohort fixture", CardType::Creature, ManaColor::Green);
    creature.power = Some(4);
    creature.toughness = Some(5);
    let cards = vec![
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
    ];
    let mut game = v6_game(vec![spell, creature,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
    let source = stable_object(&game, BOLT);
    let cast = |action: &Action| matches!(action, Action::Cast { source: card, .. } if *card == source);
    let order = command(&game, A, cast, vec![choice("x", vec![ChoiceValue::Number { value: 2 }])]);
    let mut too_expensive = order.clone();
    too_expensive.selection.choices[0].values = vec![ChoiceValue::Number { value: 3 }];
    let before = game.snapshot();
    assert!(game.submit(&too_expensive).is_err());
    assert_eq!(game.snapshot(), before);
    game.submit(&order).unwrap();
    let paid = crate::game::scheduler::stack(&game.state).last().unwrap().paid_cost.as_ref().unwrap();
    assert_eq!(paid.declaration.announced_x, Some(2));
    assert_eq!(paid.mana_spent.iter().sum::<u32>(), 3);
    assert_eq!(paid.mana_spent[ManaColor::Red.index()], 3);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for game in [&mut game, &mut restored] {
        pass(game, A);
        pass(game, B);
        for (controller, expected) in [(A, (Some(2), Some(2))), (B, (Some(4), Some(5)))] {
            let object = game.state.battlefield().find(|card|
                card.controller == controller && card.definition == ELVES).unwrap().reference();
            let facts = crate::game::layers::current_characteristics(&game.state, &game.catalog, object)
                .unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness), expected);
        }
    }
    assert_eq!(game.snapshot(), restored.snapshot());
}
