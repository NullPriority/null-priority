#![cfg(feature = "native-game")]

use std::sync::Arc;

use _quorune_rules_native::game::{
    Catalog, Game,
    events::EventKind,
    scheduler::stack,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone},
    wire::{
        Action, ChoiceInput, ChoiceValue, Command, ErrorCode, ManaModeId, Selection, Target, Viewer,
    },
};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn choose(slot: &str, value: ChoiceValue) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: vec![value],
    }
}

fn command(
    game: &Game,
    actor: SeatId,
    accept: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| accept(&offer.action))
        .unwrap_or_else(|| {
            panic!(
                "No requested action is offered for {actor:?}: {:?}",
                decision.offers
            )
        });
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn source(game: &Game, card: &str) -> ObjectRef {
    let snapshot = game.snapshot();
    snapshot
        .state()
        .cards()
        .find(|object| object.definition == card)
        .unwrap()
        .reference()
}

fn apply(game: &mut Game, journal: &mut Vec<Command>, command: Command) -> Vec<EventKind> {
    let transition = game.submit(&command).unwrap();
    journal.push(command);
    transition
        .events
        .into_iter()
        .map(|event| event.kind)
        .collect()
}

fn pass(game: &mut Game, journal: &mut Vec<Command>, actor: SeatId) {
    let next = command(game, actor, |action| *action == Action::Pass, Vec::new());
    apply(game, journal, next);
}

#[test]
#[ignore = "requires the frozen real-card V2 pack in NP_NATIVE_GAME_PACK_V2"]
fn real_chosen_and_fixed_mana_pay_counter_and_paid_activation_then_replay() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("pinned mechanic pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone, commander| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-paid-actions-real".into(),
            seed: 1229,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Jedit Ojanen", A, Zone::Command, true),
                card("Command Tower", A, Zone::Hand, false),
                card("Arcane Signet", A, Zone::Battlefield, false),
                card("Sol Ring", A, Zone::Battlefield, false),
                card("Mind Stone", A, Zone::Battlefield, false),
                card("Counterspell", A, Zone::Hand, false),
                card("Island", A, Zone::Library, false),
                card("Mountain", B, Zone::Battlefield, false),
                card("Lightning Bolt", B, Zone::Hand, false),
            ],
        },
    )
    .unwrap();
    let initial = game.snapshot();
    let mut journal = Vec::new();
    let next = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { .. }),
        Vec::new(),
    );
    apply(&mut game, &mut journal, next);
    let ring = source(&game, &id("Sol Ring"));
    let next = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==ring),
        Vec::new(),
    );
    assert!(
        apply(&mut game, &mut journal, next)
            .iter()
            .any(|event| matches!(event,
        EventKind::ManaProduced { source,bundle:[0,0,0,0,0,2],.. } if *source==ring))
    );
    pass(&mut game, &mut journal, A);
    let next = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { .. }),
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: A },
            },
        )],
    );
    apply(&mut game, &mut journal, next);
    pass(&mut game, &mut journal, B);
    let bolt = stack(game.snapshot().state())[0].id;
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let counter = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap();
    let tower = source(&game, &id("Command Tower"));
    let signet = source(&game, &id("Arcane Signet"));
    let source_options = &counter
        .choices
        .iter()
        .find(|slot| slot.id == "mana_sources")
        .unwrap()
        .options;
    let blue = |expected| {
        source_options.iter().find(|value| matches!(value,
        ChoiceValue::ManaSourceMode {source,mode:ManaModeId::Color(_quorune_rules_native::game::artifacts::ManaColor::Blue),..} if *source==expected
    )).unwrap().clone()
    };
    let choices = vec![
        choose(
            "payment",
            ChoiceValue::Option {
                id: "manual".into(),
            },
        ),
        ChoiceInput {
            slot: "mana_sources".into(),
            values: vec![blue(tower), blue(signet)],
        },
        choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Stack { stack: bolt },
            },
        ),
        choose("reserve_c", ChoiceValue::Number { value: 2 }),
    ];
    let next = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        choices,
    );
    let mut double = next.clone();
    double.selection.choices[1].values[1] = source_options.iter().find(|value| matches!(value,
        ChoiceValue::ManaSourceMode{source,mode:ManaModeId::Color(_quorune_rules_native::game::artifacts::ManaColor::White),..} if *source==tower
    )).unwrap().clone();
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&double).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    apply(&mut game, &mut journal, next);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().player(A).unwrap().life, 40);
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 0, 0, 0, 0, 2]
    );

    let stone = source(&game, &id("Mind Stone"));
    let next = command(
        &game,
        A,
        |action| matches!(action,Action::Activate { source,ability } if *source==stone && ability.ends_with(":ab2")),
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("reserve_c", ChoiceValue::Number { value: 1 }),
        ],
    );
    let events = apply(&mut game, &mut journal, next);
    assert!(events.iter().any(|event| matches!(event,EventKind::AbilityActivated{source,spent:[0,0,0,0,0,1],..} if *source==stone)));
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 0);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 1);
    assert_eq!(
        game.snapshot().state().card(stone.id).unwrap().zone,
        Zone::Graveyard
    );
    let final_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut replay = Game::restore(catalog, initial).unwrap();
    for command in journal {
        replay.submit(&command).unwrap();
    }
    assert_eq!(serde_json::to_vec(&replay.snapshot()).unwrap(), final_bytes);
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_priced_source_then_paid_sacrifice_uses_the_actual_departure_and_replays() {
    use _quorune_rules_native::game::artifacts::ManaColor;
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: id(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-prices-real".into(),
            seed: 39,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Simic Signet", Zone::Battlefield),
                card("Llanowar Elves", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Fling", Zone::Hand),
            ],
        },
    )
    .unwrap();
    let start = game.snapshot();
    let stage = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let fling = source(&game, &id("Fling"));
    let signet = source(&game, &id("Simic Signet"));
    let elf = source(&game, &id("Llanowar Elves"));
    let mountain = source(&game, &id("Mountain"));
    let select = |action: &Action| matches!(action, Action::Cast {source,..} if *source==fling);
    let offer = stage
        .offers
        .iter()
        .find(|offer| select(&offer.action))
        .unwrap();
    let sources = &offer
        .choices
        .iter()
        .find(|slot| slot.id == "mana_sources")
        .unwrap()
        .options;
    let standard = |wanted| {
        sources
            .iter()
            .find(|value| {
                matches!(value,
                    ChoiceValue::ManaSourceMode {source,..} if *source==wanted
                )
            })
            .unwrap()
            .clone()
    };
    let paid = sources
        .iter()
        .find(|value| {
            matches!(value,ChoiceValue::PaidManaSource {
        source,input:ManaColor::Green,..
    } if *source==signet)
        })
        .unwrap()
        .clone();
    let choices = |funding| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            ),
            choose("cost_0", ChoiceValue::CostObject { object: elf }),
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("reserve_u", ChoiceValue::Number { value: 1 }),
            ChoiceInput {
                slot: "mana_sources".into(),
                values: funding,
            },
        ]
    };

    let read = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: stage.revision,
                decision_id: stage.id,
                offer_id: offer.id,
                prefix: Selection {
                    choices: choices(Vec::new()),
                },
            },
        )
        .unwrap();
    assert!(!read.can_finish);
    assert!(
        !read
            .next
            .iter()
            .find(|slot| slot.id == "mana_sources")
            .unwrap()
            .options
            .contains(&paid)
    );

    let bad = command(
        &game,
        A,
        select,
        choices(vec![paid.clone(), standard(elf), standard(mountain)]),
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let error = game.submit(&bad).unwrap_err();
    assert_eq!(error.code, ErrorCode::InvalidSelection);
    let context = error.context.unwrap();
    assert_eq!(context.source, Some(signet));
    assert_eq!(context.slot.as_deref(), Some("mana_sources"));
    assert_eq!(context.controller, Some(A));
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let valid = command(
        &game,
        A,
        select,
        choices(vec![standard(elf), paid, standard(mountain)]),
    );
    let mut journal = Vec::new();
    let events = apply(&mut game, &mut journal, valid);
    assert!(
        events
            .iter()
            .any(|event| matches!(event,EventKind::ManaProduced {
        source,bundle:[0,1,0,0,1,0],input_spent:Some([0,0,0,0,1,0]),..
    } if *source==signet))
    );
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 1, 0, 0, 0, 0]
    );
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.announced_source, fling);
    assert_eq!(receipt.objects.len(), 1);
    assert_eq!(receipt.objects[0].object, elf);
    assert_eq!(held.state().card(elf.id).unwrap().zone, Zone::Graveyard);

    let mut restored = Game::restore(catalog.clone(), held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for action in &journal[1..] {
        restored.submit(action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 39);
    let mut replay = Game::restore(catalog, start).unwrap();
    for action in journal {
        replay.submit(&action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_thrill_only_discloses_and_discards_another_card_from_the_payers_hand() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-thrill-real".into(),
            seed: 305,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Thrill of Possibility", A, Zone::Hand),
                card("Island", A, Zone::Hand),
                card("Lightning Bolt", B, Zone::Hand),
                card("Mountain", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Plains", A, Zone::Library),
                card("Swamp", A, Zone::Library),
            ],
        },
    )
    .unwrap();
    let thrill = source(&game, &id("Thrill of Possibility"));
    let own = source(&game, &id("Island"));
    let foreign = source(&game, &id("Lightning Bolt"));
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==thrill);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let issued = decision
        .offers
        .iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let options = &issued
        .choices
        .iter()
        .find(|slot| slot.id == "cost_0")
        .unwrap()
        .options;
    assert_eq!(options, &[ChoiceValue::CostObject { object: own }]);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    for rejected in [thrill, foreign] {
        let bad = command(
            &game,
            A,
            cast,
            vec![choose(
                "cost_0",
                ChoiceValue::CostObject { object: rejected },
            )],
        );
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    }
    let chosen = command(
        &game,
        A,
        cast,
        vec![choose("cost_0", ChoiceValue::CostObject { object: own })],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    assert!(game.snapshot().state().objects_in(A, Zone::Hand).is_empty());
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(
        game.snapshot().state().card(own.id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_undo_mana_reverses_latest_exact_source_and_does_not_survive_pass() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-undo-live".into(),
            seed: 233,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: ["Mountain", "Forest"]
                .into_iter()
                .map(|name| FixtureCard {
                    definition: id(name),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap();
    let mountain = source(&game, &id("Mountain"));
    let forest = source(&game, &id("Forest"));
    let mut journal = Vec::new();
    for source in [mountain, forest] {
        let tap = command(
            &game,
            A,
            |action| matches!(action,Action::Activate{source:found,..} if *found==source),
            Vec::new(),
        );
        apply(&mut game, &mut journal, tap);
    }
    let ready = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offered: Vec<_> = ready
        .offers
        .iter()
        .filter_map(|row| match row.action {
            Action::UndoMana { source } => Some(source),
            _ => None,
        })
        .collect();
    assert_eq!(offered, vec![forest]);
    let latest = command(
        &game,
        A,
        |action| matches!(action,Action::UndoMana{source} if *source==forest),
        Vec::new(),
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut foreign = latest.clone();
    foreign.pilot = B;
    assert_eq!(
        game.submit(&foreign).unwrap_err().code,
        ErrorCode::ForeignPilot
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    let events = apply(&mut game, &mut journal, latest.clone());
    assert!(events.iter().any(|event| matches!(event,EventKind::ManaUndone {source,bundle:[0,0,0,0,1,0],..} if *source==forest)));
    let after = game.snapshot();
    assert_eq!(after.state().player(A).unwrap().mana, [0, 0, 0, 1, 0, 0]);
    assert!(!after.state().object(forest).unwrap().tapped);
    assert!(after.state().object(mountain).unwrap().tapped);
    assert_eq!(
        game.submit(&latest).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    let earlier = command(
        &game,
        A,
        |action| matches!(action,Action::UndoMana{source} if *source==mountain),
        Vec::new(),
    );
    apply(&mut game, &mut journal, earlier);
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0; 6]);

    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==mountain),
        Vec::new(),
    );
    apply(&mut game, &mut journal, tap);
    pass(&mut game, &mut journal, A);
    let snapshot = game.snapshot();
    assert!(
        snapshot
            .state()
            .mana_source_lots(A)
            .unwrap()
            .iter()
            .all(|lot| lot.reversible.is_none())
    );
}

#[test]
#[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
fn real_owner_relative_trigger_recovers_rites_and_pays_its_own_creature_cost() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("pinned M2.1 pack path");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let id = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: id(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut cards = vec![
        card("Ardent Elementalist", A, Zone::Hand),
        card("Village Rites", A, Zone::Graveyard),
        card("Arcane Signet", A, Zone::Graveyard),
        card("Fling", B, Zone::Graveyard),
        card("Swamp", A, Zone::Battlefield),
        card("Island", A, Zone::Library),
        card("Forest", A, Zone::Library),
    ];
    cards.extend((0..4).map(|_| card("Mountain", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-1-own-graveyard-real".into(),
            seed: 136,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let swamp = source(&game, &id("Swamp"));
    let rites = source(&game, &id("Village Rites"));
    let mut journal = Vec::new();
    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==swamp),
        vec![],
    );
    apply(&mut game, &mut journal, tap);
    let elementalist = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![choose("reserve_b", ChoiceValue::Number { value: 1 })],
    );
    apply(&mut game, &mut journal, elementalist);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let place = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let targets: Vec<_> = place
        .offers
        .iter()
        .flat_map(|offer| &offer.choices)
        .filter(|slot| slot.id == "target_0")
        .flat_map(|slot| slot.options.clone())
        .collect();
    assert_eq!(
        targets,
        vec![ChoiceValue::Target {
            target: Target::Object { object: rites }
        }]
    );
    let choose_rites = command(
        &game,
        A,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![choose("target_0", targets[0].clone())],
    );
    apply(&mut game, &mut journal, choose_rites);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let rites = source(&game, &id("Village Rites"));
    let creature = source(&game, &id("Ardent Elementalist"));
    assert_eq!(
        game.snapshot().state().object(rites).unwrap().zone,
        Zone::Hand
    );
    assert_eq!(
        game.snapshot().state().player(A).unwrap().mana,
        [0, 0, 1, 0, 0, 0]
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..} if *source==rites),
        vec![choose(
            "cost_0",
            ChoiceValue::CostObject { object: creature },
        )],
    );
    apply(&mut game, &mut journal, cast);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(
        game.snapshot().state().card(creature.id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_printed_x_issues_an_exact_bound_and_seals_the_value_through_restore() {
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-declared-x".into(),
            seed: 41,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Secure the Wastes", Zone::Hand),
                card("Plains", Zone::Battlefield),
                card("Forest", Zone::Battlefield),
                card("Forest", Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let wanted = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision
        .offers
        .iter()
        .find(|row| wanted(&row.action))
        .unwrap();
    let x = offer.choices.iter().find(|slot| slot.id == "x").unwrap();
    assert!(matches!(
        x.options.as_slice(),
        [ChoiceValue::NumberRange {
            minimum: 0,
            maximum: 2,
            ..
        }]
    ));
    let partial = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                prefix: Selection::default(),
            },
        )
        .unwrap();
    assert!(!partial.can_finish);
    assert!(partial.next.iter().any(|slot| slot.id == "x"));

    let bad = command(
        &game,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 3 })],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let mut zero = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut zero_journal = Vec::new();
    let zero_command = command(
        &zero,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 0 })],
    );
    apply(&mut zero, &mut zero_journal, zero_command);
    assert_eq!(
        stack(zero.snapshot().state())[0]
            .paid_cost
            .as_ref()
            .unwrap()
            .mana_spent,
        [1, 0, 0, 0, 0, 0]
    );
    pass(&mut zero, &mut zero_journal, A);
    pass(&mut zero, &mut zero_journal, B);
    assert!(
        !zero
            .snapshot()
            .state()
            .battlefield()
            .any(|card| card.physical.is_none())
    );

    let chosen = command(
        &game,
        A,
        wanted,
        vec![choose("x", ChoiceValue::Number { value: 2 })],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.announced_x, Some(2));
    assert_eq!(receipt.mana_spent, [1, 0, 0, 0, 2, 0]);

    let mut replay = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[1..] {
        replay.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
    let final_state = game.snapshot();
    let tokens = final_state
        .state()
        .battlefield()
        .filter(|card| card.controller == A && card.physical.is_none())
        .count();
    assert_eq!(tokens, 2);
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_kicker_is_paid_only_when_selected_before_the_stack_and_no_land_is_a_target() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, seat, zone| FixtureCard {
        definition: definition(name),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-kicker".into(),
            seed: 37,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Into the Roil", A, Zone::Hand),
                card("Plains", A, Zone::Library),
                card("Island", A, Zone::Battlefield),
                card("Island", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Mountain", B, Zone::Battlefield),
                card("Sol Ring", B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();
    let land = source(&game, &definition("Mountain"));
    let artifact = source(&game, &definition("Sol Ring"));
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let selection = |object| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ),
            choose("kicker", ChoiceValue::Option { id: "pay".into() }),
        ]
    };
    let bad = command(&game, A, cast, selection(land));
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let mut base = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut base_journal = Vec::new();
    let base_command = command(
        &base,
        A,
        cast,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: artifact },
            },
        )],
    );
    apply(&mut base, &mut base_journal, base_command);
    assert!(
        !stack(base.snapshot().state())[0]
            .paid_cost
            .as_ref()
            .unwrap()
            .declaration
            .kicker_paid
    );
    pass(&mut base, &mut base_journal, A);
    pass(&mut base, &mut base_journal, B);
    assert!(base.snapshot().state().objects_in(A, Zone::Hand).is_empty());

    let kicked = command(&game, A, cast, selection(artifact));
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, kicked);
    let held = game.snapshot();
    let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert!(receipt.declaration.kicker_paid);
    assert_eq!(receipt.mana_spent, [0, 2, 0, 0, 2, 0]);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let final_state = game.snapshot();
    assert_eq!(
        final_state.state().card(artifact.id).unwrap().zone,
        Zone::Hand
    );
    assert_eq!(final_state.state().objects_in(A, Zone::Hand).len(), 1);
}

#[test]
#[ignore = "requires the reviewed restricted-mana V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_creature_only_mana_cannot_seed_signet_before_a_creature_cast() {
    use _quorune_rules_native::game::artifacts::{ManaColor, ManaSpendRestriction};
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-restricted".into(),
            seed: 94,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Ancient Ziggurat", Zone::Battlefield),
                card("Simic Signet", Zone::Battlefield),
                card("Llanowar Elves", Zone::Hand),
            ],
        },
    )
    .unwrap();
    let land = source(&game, &definition("Ancient Ziggurat"));
    let signet = source(&game, &definition("Simic Signet"));
    let elf = source(&game, &definition("Llanowar Elves"));
    let tap = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==land),
        vec![choose(
            "mana_output",
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Color(ManaColor::Green),
            },
        )],
    );
    let mut journal = Vec::new();
    let events = apply(&mut game, &mut journal, tap);
    assert!(
        events
            .iter()
            .any(|event| matches!(event,EventKind::ManaProduced {
        source,bundle:[0,0,0,0,1,0],restriction:Some(ManaSpendRestriction::CreatureSpellOnly),..
    } if *source==land))
    );
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    assert!(
        !decision
            .offers
            .iter()
            .any(|offer| matches!(offer.action,Action::Activate{source,..} if source==signet))
    );
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==elf);
    let wrong = command(
        &game,
        A,
        cast,
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("restrict_g", ChoiceValue::Number { value: 0 }),
        ],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&wrong).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let approved = command(
        &game,
        A,
        cast,
        vec![
            choose(
                "payment",
                ChoiceValue::Option {
                    id: "manual".into(),
                },
            ),
            choose("restrict_g", ChoiceValue::Number { value: 1 }),
        ],
    );
    apply(&mut game, &mut journal, approved);
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0; 6]);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(
        game.snapshot().state().card(elf.id).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_unearth_limits_printed_graveyard_value_and_cycles_through_a_paid_hand_departure() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-unearth-cycling".into(),
            seed: 27,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Unearth", A, Zone::Hand),
                card("Mountain", A, Zone::Library),
                card("Swamp", A, Zone::Battlefield),
                card("Swamp", A, Zone::Battlefield),
                card("Llanowar Elves", A, Zone::Graveyard),
                card("Ghalta, Primal Hunger", A, Zone::Graveyard),
                card("Grizzly Bears", B, Zone::Graveyard),
            ],
        },
    )
    .unwrap();
    let spell = source(&game, &definition("Unearth"));
    let elf = source(&game, &definition("Llanowar Elves"));
    let costly = source(&game, &definition("Ghalta, Primal Hunger"));
    let foreign = source(&game, &definition("Grizzly Bears"));
    let cast = |action: &Action| matches!(action,Action::Cast{source,..} if *source==spell);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let options = &decision
        .offers
        .iter()
        .find(|row| cast(&row.action))
        .unwrap()
        .choices
        .iter()
        .find(|slot| slot.id == "target_0")
        .unwrap()
        .options;
    assert_eq!(
        options,
        &[ChoiceValue::Target {
            target: Target::Object { object: elf }
        }]
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    for object in [costly, foreign] {
        let bad = command(
            &game,
            A,
            cast,
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            )],
        );
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    }
    let mut cast_game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let ordinary = command(
        &cast_game,
        A,
        cast,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: elf },
            },
        )],
    );
    let mut cast_log = Vec::new();
    apply(&mut cast_game, &mut cast_log, ordinary);
    pass(&mut cast_game, &mut cast_log, A);
    pass(&mut cast_game, &mut cast_log, B);
    assert_eq!(
        cast_game.snapshot().state().card(elf.id).unwrap().zone,
        Zone::Battlefield
    );

    let cycle = command(
        &game,
        A,
        |action| matches!(action,Action::Activate{source,..} if *source==spell),
        vec![],
    );
    let mut journal = Vec::new();
    let emitted = apply(&mut game, &mut journal, cycle);
    assert!(
        emitted
            .iter()
            .any(|event| matches!(event,EventKind::Cycled{seat:A,source,..} if *source==spell))
    );
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert_eq!(
        entry
            .paid_cost
            .as_ref()
            .unwrap()
            .source_payment
            .unwrap()
            .object,
        spell
    );
    assert_eq!(held.state().card(spell.id).unwrap().zone, Zone::Graveyard);
    let mut missing_discard = serde_json::to_value(&held).unwrap();
    missing_discard["state"]["scheduler"]["stack"][0]["paid_cost"]
        .as_object_mut()
        .unwrap()
        .remove("source_payment")
        .unwrap();
    assert_eq!(
        Game::restore(
            catalog.clone(),
            serde_json::from_value(missing_discard).unwrap(),
        )
        .err()
        .unwrap()
        .code,
        ErrorCode::InvalidState
    );
    let mut restored = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for action in &journal[1..] {
        restored.submit(action).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 1);
}

#[test]
#[ignore = "requires the reviewed grouped-target V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_bite_down_preserves_two_target_roles_and_cannot_use_a_replaced_source() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-bite-roles".into(),
            seed: 28,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Bite Down", A, Zone::Hand),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Llanowar Elves", A, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Battlefield),
                card("Island", B, Zone::Battlefield),
                card("Unsummon", B, Zone::Hand),
            ],
        },
    )
    .unwrap();
    let elf = source(&game, &definition("Llanowar Elves"));
    let bear = source(&game, &definition("Grizzly Bears"));
    let choose_target = |slot, object| {
        choose(
            slot,
            ChoiceValue::Target {
                target: Target::Object { object },
            },
        )
    };
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let bad = command(
        &game,
        A,
        cast,
        vec![
            choose_target("target_0", bear),
            choose_target("target_1", elf),
        ],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&bad).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let chosen = command(
        &game,
        A,
        cast,
        vec![
            choose_target("target_0", elf),
            choose_target("target_1", bear),
        ],
    );
    let mut control = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    let mut control_log = Vec::new();
    apply(&mut control, &mut control_log, chosen.clone());
    pass(&mut control, &mut control_log, A);
    pass(&mut control, &mut control_log, B);
    assert_eq!(
        control
            .snapshot()
            .state()
            .object(bear)
            .unwrap()
            .marked_damage,
        1
    );

    let mut journal = Vec::new();
    apply(&mut game, &mut journal, chosen);
    pass(&mut game, &mut journal, A);
    let response = command(&game, B, cast, vec![choose_target("target_0", elf)]);
    apply(&mut game, &mut journal, response);
    pass(&mut game, &mut journal, B);
    pass(&mut game, &mut journal, A);
    assert!(game.snapshot().state().object(elf).is_err());
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(
        game.snapshot().state().object(bear).unwrap().marked_damage,
        0
    );
}
#[test]
#[ignore = "requires the reviewed real-card V4 pack in NP_NATIVE_GAME_PACK_V4"]
fn real_v4_total_cost_freezes_power_sum_and_all_creature_count() {
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("audited V4 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for spell in ["Ghalta, Primal Hunger", "Blasphemous Act"] {
        let ghalta = spell == "Ghalta, Primal Hunger";
        let land = if ghalta { "Forest" } else { "Mountain" };
        let mut cards = vec![
            card(spell, A, Zone::Hand),
            card("Grizzly Bears", A, Zone::Battlefield),
            card("Wind Drake", A, Zone::Battlefield),
            card("Canopy Baloth", B, Zone::Battlefield),
            card("Ornithopter", B, Zone::Battlefield),
            card("Sol Ring", A, Zone::Battlefield),
            card("Mind Stone", A, Zone::Battlefield),
            card(land, A, Zone::Battlefield),
            card(land, A, Zone::Battlefield),
        ];
        if ghalta {
            cards.extend([
                card(land, A, Zone::Battlefield),
                card("Giant Growth", A, Zone::Hand),
            ]);
        }
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-2-real-price-{spell}"),
                seed: 112,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let spell_ref = source(&game, &definition(spell));
        let bears = source(&game, &definition("Grizzly Bears"));
        let cast_spell =
            |action: &Action| matches!(action, Action::Cast { source, .. } if *source == spell_ref);
        let initial = game.snapshot();
        let land_id = definition(land);
        let lands: Vec<_> = initial
            .state()
            .battlefield()
            .filter(|card| card.controller == A && card.definition == land_id)
            .map(|card| card.reference())
            .collect();
        let mut journal = Vec::new();
        let tap = |game: &mut Game, journal: &mut Vec<Command>, object| {
            let next = command(
                game,
                A,
                |action| matches!(action, Action::Activate { source, .. } if *source == object),
                Vec::new(),
            );
            apply(game, journal, next);
        };
        let mut unused_lands = lands.into_iter();
        if ghalta {
            let open = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert!(!open.offers.iter().any(|offer| cast_spell(&offer.action)));
            tap(&mut game, &mut journal, unused_lands.next().unwrap());
            let growth = source(&game, &definition("Giant Growth"));
            let pump = command(
                &game,
                A,
                |action| matches!(action, Action::Cast { source, .. } if *source == growth),
                vec![choose(
                    "target_0",
                    ChoiceValue::Target {
                        target: Target::Object { object: bears },
                    },
                )],
            );
            apply(&mut game, &mut journal, pump);
            pass(&mut game, &mut journal, A);
            pass(&mut game, &mut journal, B);
        }
        for land in unused_lands {
            tap(&mut game, &mut journal, land);
        }
        for name in ["Sol Ring", "Mind Stone"] {
            let mana_source = source(&game, &definition(name));
            tap(&mut game, &mut journal, mana_source);
        }
        let cast = command(&game, A, cast_spell, Vec::new());
        let request = PaymentQuoteRequest {
            expected_revision: cast.expected_revision,
            decision_id: cast.decision_id,
            offer_id: cast.offer_id,
            prefix: Selection::default(),
        };
        let price = game
            .quote_payment(Viewer::Seat(A), &request)
            .unwrap()
            .price
            .unwrap();
        let (generic, fixed, spent) = if ghalta {
            (3, [0, 0, 0, 0, 2, 0], [0, 0, 0, 0, 2, 3])
        } else {
            (4, [0, 0, 0, 1, 0, 0], [0, 0, 0, 2, 0, 3])
        };
        assert_eq!((price.generic, price.colored), (generic, fixed));
        assert_eq!(
            game.quote_payment(Viewer::Seat(B), &request)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        apply(&mut game, &mut journal, cast);
        let held = game.snapshot();
        let receipt = stack(held.state())[0].paid_cost.as_ref().unwrap();
        assert_eq!(receipt.mana_spent, spent);
        assert_eq!(held.state().player(A).unwrap().mana, [0; 6]);
        let mut replay = Game::restore(catalog.clone(), held).unwrap();
        let before = journal.len();
        pass(&mut game, &mut journal, A);
        pass(&mut game, &mut journal, B);
        for command in &journal[before..] {
            replay.submit(command).unwrap();
        }
        let resolved = game.snapshot();
        assert_eq!(
            serde_json::to_vec(&resolved).unwrap(),
            serde_json::to_vec(&replay.snapshot()).unwrap()
        );
        let state = resolved.state();
        if ghalta {
            assert_eq!(state.card(spell_ref.id).unwrap().zone, Zone::Battlefield);
        } else {
            assert_eq!(state.card(spell_ref.id).unwrap().zone, Zone::Graveyard);
            assert_eq!(state.card(bears.id).unwrap().zone, Zone::Graveyard);
            assert_eq!(state.objects_in(B, Zone::Graveyard).len(), 2);
        }
    }
}

#[test]
#[ignore = "requires the reviewed Return to Nature V4 diagnostic pack"]
fn real_modal_return_to_nature_keeps_branch_targets_and_receipt_exact() {
    use _quorune_rules_native::game::artifacts::cost::ModeId;
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("reviewed V4 modal diagnostic pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-v4-modal-return-to-nature".into(),
            seed: 64,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Return to Nature", A, Zone::Hand),
                card("Forest", A, Zone::Battlefield),
                card("Forest", A, Zone::Battlefield),
                card("Sol Ring", B, Zone::Battlefield),
                card("Grizzly Bears", B, Zone::Graveyard),
            ],
        },
    )
    .unwrap();

    let artifact = source(&game, &definition("Sol Ring"));
    let graveyard = source(&game, &definition("Grizzly Bears"));
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let modes = &offer
        .choices
        .iter()
        .find(|slot| slot.id == "mode")
        .unwrap()
        .options;
    assert_eq!(
        modes,
        &[
            ChoiceValue::Option {
                id: "mode_0".into()
            },
            ChoiceValue::Option {
                id: "mode_2".into()
            },
        ],
    );

    let choose_exile = || {
        choose(
            "mode",
            ChoiceValue::Option {
                id: "mode_2".into(),
            },
        )
    };
    let target_object = |slot, object| {
        choose(
            slot,
            ChoiceValue::Target {
                target: Target::Object { object },
            },
        )
    };
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                prefix: Selection {
                    choices: vec![choose_exile()],
                },
            },
        )
        .unwrap();
    assert!(!quote.can_finish);
    let target = quote
        .next
        .iter()
        .find(|slot| slot.id == "mode_2_target_0")
        .unwrap();
    assert_eq!(
        target.options,
        vec![ChoiceValue::Target {
            target: Target::Object { object: graveyard }
        }]
    );
    assert!(!quote.next.iter().any(|slot| slot.id == "mode_0_target_0"));

    let cross_mode = command(
        &game,
        A,
        cast,
        vec![choose_exile(), target_object("mode_0_target_0", artifact)],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&cross_mode).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
    let actual = command(
        &game,
        A,
        cast,
        vec![choose_exile(), target_object("mode_2_target_0", graveyard)],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, actual);
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert_eq!(
        entry.paid_cost.as_ref().unwrap().declaration.mode,
        Some(ModeId(2))
    );
    assert_eq!(
        entry.object.targets,
        vec![Target::Object { object: graveyard }]
    );
    let mut replay = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[1..] {
        replay.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&replay.snapshot()).unwrap()
    );
    assert_eq!(
        game.snapshot().state().card(graveyard.id).unwrap().zone,
        Zone::Exile
    );
    assert_eq!(
        game.snapshot().state().object(artifact).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
#[ignore = "requires the reviewed M2.3 shared native playthrough pack"]
fn real_fixed_flashback_exiles_only_the_actual_countered_graveyard_cast() {
    use _quorune_rules_native::game::artifacts::cast_permissions::CastMethod;
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for (origin, chosen_method, expected_generic, terminal) in [
        (Zone::Graveyard, CastMethod::Flashback, 4, Zone::Exile),
        (Zone::Hand, CastMethod::Printed, 0, Zone::Graveyard),
    ] {
        let mut cards = vec![
            fixture_card("Firebolt", A, origin),
            fixture_card("Counterspell", B, Zone::Hand),
        ];
        cards.extend((0..5).map(|_| fixture_card("Mountain", A, Zone::Battlefield)));
        cards.extend((0..2).map(|_| fixture_card("Island", B, Zone::Battlefield)));
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-3-firebolt-from-{origin:?}"),
                seed: 34,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();

        let original = source(&game, &definition("Firebolt"));
        let counterspell = source(&game, &definition("Counterspell"));
        let cast =
            |action: &Action| matches!(action, Action::Cast { source, .. } if *source == original);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| cast(&offer.action))
            .unwrap();
        let target = choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: B },
            },
        );
        let quote = game
            .quote_payment(
                Viewer::Seat(A),
                &PaymentQuoteRequest {
                    expected_revision: decision.revision,
                    decision_id: decision.id,
                    offer_id: offer.id,
                    prefix: Selection {
                        choices: vec![target.clone()],
                    },
                },
            )
            .unwrap();
        assert!(quote.can_finish);
        let price = quote.price.unwrap();
        assert_eq!(price.generic, expected_generic);
        assert_eq!(price.colored, [0, 0, 0, 1, 0, 0]);
        let mut journal = Vec::new();
        let announce = command(&game, A, cast, vec![target]);
        let emitted = apply(&mut game, &mut journal, announce);
        assert!(
            emitted
                .iter()
                .any(|event| matches!(event, EventKind::SpellCast {
                    seat: A, origin: from, .. } if *from == origin
                ))
        );
        let held = game.snapshot();
        let entry = &stack(held.state())[0];
        assert_eq!(
            entry.paid_cost.as_ref().unwrap().declaration.cast_method,
            chosen_method
        );
        let firebolt = entry.id;
        let mut recovered = Game::restore(catalog.clone(), held).unwrap();

        pass(&mut game, &mut journal, A);
        let counter = command(
            &game,
            B,
            |action| matches!(action, Action::Cast { source, .. } if *source == counterspell),
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Stack { stack: firebolt },
                },
            )],
        );
        apply(&mut game, &mut journal, counter);
        pass(&mut game, &mut journal, B);
        pass(&mut game, &mut journal, A);
        assert_eq!(
            game.snapshot().state().card(original.id).unwrap().zone,
            terminal
        );
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 40);
        for command in &journal[1..] {
            recovered.submit(command).unwrap();
        }
        assert_eq!(
            serde_json::to_vec(&game.snapshot()).unwrap(),
            serde_json::to_vec(&recovered.snapshot()).unwrap()
        );
    }
}

#[test]
#[ignore = "requires the reviewed M2.3 shared native playthrough pack"]
fn real_printed_flash_issues_off_turn_under_a_live_spell() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-printed-flash".into(),
            seed: 34,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Lightning Bolt", A, Zone::Hand),
                card("Mountain", A, Zone::Battlefield),
                card("Spectral Sailor", B, Zone::Hand),
                card("Grizzly Bears", B, Zone::Hand),
                card("Forest", B, Zone::Battlefield),
                card("Island", B, Zone::Battlefield),
            ],
        },
    )
    .unwrap();

    let bolt_source = source(&game, &definition("Lightning Bolt"));
    let sailor = source(&game, &definition("Spectral Sailor"));
    let grizzly = source(&game, &definition("Grizzly Bears"));
    let bolt = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == bolt_source),
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Player { seat: B },
            },
        )],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, bolt);
    pass(&mut game, &mut journal, A);
    let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    assert!(
        !decision
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == grizzly))
    );
    let cast = command(
        &game,
        B,
        |action| matches!(action, Action::Cast { source, .. } if *source == sailor),
        vec![],
    );
    apply(&mut game, &mut journal, cast);
    assert_eq!(stack(game.snapshot().state()).len(), 2);
    pass(&mut game, &mut journal, B);
    pass(&mut game, &mut journal, A);
    assert_eq!(
        game.snapshot().state().card(sailor.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(stack(game.snapshot().state()).len(), 1);
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_siege_gang_can_sacrifice_its_exact_own_source_for_activated_damage() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone: Zone::Battlefield,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-siege-gang-self-payment".into(),
            seed: 123,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                fixture_card("Siege-Gang Commander", A),
                fixture_card("Goblin Shortcutter", B),
                fixture_card("Mountain", A),
                fixture_card("Mountain", A),
            ],
        },
    )
    .unwrap();

    let siege_gang = source(&game, &definition("Siege-Gang Commander"));
    let opposing_goblin = source(&game, &definition("Goblin Shortcutter"));
    let activation = |action: &Action| matches!(action, Action::Activate { source, .. } if *source == siege_gang);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| activation(&offer.action))
        .unwrap();
    let object_slot = offer
        .choices
        .iter()
        .find(|slot| slot.id == "cost_0")
        .unwrap();
    assert_eq!(
        object_slot.options,
        [ChoiceValue::CostObject { object: siege_gang }]
    );
    let build = |paid_object| {
        vec![
            choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Player { seat: B },
                },
            ),
            choose(
                "cost_0",
                ChoiceValue::CostObject {
                    object: paid_object,
                },
            ),
        ]
    };
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let foreign_cost = command(&game, A, activation, build(opposing_goblin));
    assert_eq!(
        game.submit(&foreign_cost).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let mut journal = Vec::new();
    let legal = command(&game, A, activation, build(siege_gang));
    apply(&mut game, &mut journal, legal);
    let held = game.snapshot();
    assert_eq!(
        held.state().card(siege_gang.id).unwrap().zone,
        Zone::Graveyard
    );
    let paid = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert!(paid.source_payment.is_none());
    assert_eq!(paid.departure_for_source().unwrap().object, siege_gang);
    assert_eq!(
        paid.source_damage.as_ref().unwrap().object,
        Some(siege_gang)
    );

    let mut resumed = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
    for command in &journal[1..] {
        resumed.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&resumed.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the actual Powder Crew V5 pack in the shared gate"]
fn real_bushwhacker_uses_only_its_exact_paid_permanent_cast_for_kicked_entry() {
    use _quorune_rules_native::game::artifacts::Keyword;
    use _quorune_rules_native::game::layers::effective_creature;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed shared V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let fixture_card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    for (origin, kicked) in [
        (Zone::Hand, true),
        (Zone::Hand, false),
        (Zone::Graveyard, false),
    ] {
        let mut cards = vec![
            fixture_card("Goblin Bushwhacker", A, origin),
            fixture_card("Grizzly Bears", A, Zone::Battlefield),
            fixture_card("Llanowar Elves", B, Zone::Battlefield),
            fixture_card("Mountain", A, Zone::Battlefield),
            fixture_card("Mountain", A, Zone::Battlefield),
        ];
        if origin == Zone::Graveyard {
            cards.push(fixture_card("Unearth", A, Zone::Hand));
            cards.push(fixture_card("Swamp", A, Zone::Battlefield));
        }
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("m2-3-native-bushwhacker-{origin:?}-{kicked}"),
                seed: 123,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| FixturePlayer {
                        label: format!("Pilot {}", seat.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        let original = source(&game, &definition("Goblin Bushwhacker"));
        let friend = source(&game, &definition("Grizzly Bears"));
        let opponent = source(&game, &definition("Llanowar Elves"));
        let spell = if origin == Zone::Graveyard {
            source(&game, &definition("Unearth"))
        } else {
            original
        };
        let selection = if origin == Zone::Graveyard {
            vec![choose(
                "target_0",
                ChoiceValue::Target {
                    target: Target::Object { object: original },
                },
            )]
        } else if kicked {
            vec![choose("kicker", ChoiceValue::Option { id: "pay".into() })]
        } else {
            vec![]
        };
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            selection,
        );
        let mut journal = Vec::new();
        let event_list = apply(&mut game, &mut journal, cast);
        assert!(
            event_list
                .iter()
                .any(|event| matches!(event, EventKind::SpellCast {
            kicker_paid, .. } if *kicker_paid == kicked))
        );
        let announced = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), announced).unwrap();
        pass(&mut game, &mut journal, A);
        pass(&mut game, &mut journal, B);
        let entry = game.snapshot();
        let bushwhacker = entry.state().card(original.id).unwrap();
        assert_eq!(bushwhacker.zone, Zone::Battlefield);
        assert_eq!(stack(entry.state()).len(), usize::from(kicked));
        let bushwhacker = bushwhacker.reference();
        if kicked {
            pass(&mut game, &mut journal, A);
            pass(&mut game, &mut journal, B);
        }
        let finish = game.snapshot();
        let check = |object, expected_power, haste| {
            let creature = effective_creature(finish.state(), &catalog, object)
                .unwrap()
                .unwrap();
            assert_eq!(creature.power, expected_power);
            assert_eq!(creature.has_keyword(Keyword::Haste), haste);
        };
        check(friend, if kicked { 3 } else { 2 }, kicked);
        check(bushwhacker, if kicked { 2 } else { 1 }, kicked);
        check(opponent, 1, false);
        for command in &journal[1..] {
            restored.submit(command).unwrap();
        }
        assert_eq!(
            serde_json::to_vec(&finish).unwrap(),
            serde_json::to_vec(&restored.snapshot()).unwrap(),
        );
    }
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_wrenn_exile_permission_can_play_a_land_and_restore_a_paid_stack_spell() {
    use _quorune_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, zone| FixtureCard {
        definition: definition(name),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-wrenn-permits-two-actual-arrivals".into(),
            seed: 89,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards: vec![
                card("Wrenn's Resolve", Zone::Hand),
                card("Mountain", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Mountain", Zone::Battlefield),
                card("Forest", Zone::Library),
                card("Grizzly Bears", Zone::Library),
            ],
        },
    )
    .unwrap();

    let impulse = source(&game, &definition("Wrenn's Resolve"));
    let forest = source(&game, &definition("Forest"));
    let bears = source(&game, &definition("Grizzly Bears"));
    let start = command(
        &game,
        A,
        |action| matches!(action,Action::Cast{source,..} if *source==impulse),
        vec![],
    );
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, start);
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);

    let public = game.snapshot();
    let exiled_forest = public.state().card(forest.id).unwrap();
    let exiled_bears = public.state().card(bears.id).unwrap();
    assert_eq!(
        (exiled_forest.zone, exiled_bears.zone),
        (Zone::Exile, Zone::Exile)
    );
    let exiled_forest = exiled_forest.reference();
    let exiled_bears = exiled_bears.reference();
    let land_start = command(
        &game,
        A,
        |action| matches!(action,Action::PlayLand{source} if *source==exiled_forest),
        vec![],
    );
    apply(&mut game, &mut journal, land_start);
    let after_land = game.snapshot();
    assert_eq!(
        after_land.state().card(forest.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(
        after_land.state().player(A).unwrap().land_plays_remaining,
        0
    );
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::GrantedPrinted))
        .unwrap();
    assert!(matches!(&offer.action, Action::Cast{source,..} if *source==exiled_bears));
    let action = offer.action.clone();
    let cast = command(&game, A, |current| *current == action, vec![]);
    let event_list = apply(&mut game, &mut journal, cast);
    assert!(event_list.iter().any(|event| matches!(
        event,
        EventKind::SpellCast {
            origin: Zone::Exile,
            ..
        }
    )));
    let held = game.snapshot();
    let entry = &stack(held.state())[0];
    assert!(
        entry
            .paid_cost
            .as_ref()
            .unwrap()
            .declaration
            .play_permission
            .is_some()
    );
    let mut restored = Game::restore(catalog, held).unwrap();
    let continued = journal.len();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    for command in &journal[continued..] {
        restored.submit(command).unwrap();
    }
    let finish = game.snapshot();
    assert_eq!(
        finish.state().card(bears.id).unwrap().zone,
        Zone::Battlefield
    );
    assert_eq!(
        serde_json::to_vec(&finish).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the reviewed shared V5 native playthrough pack"]
fn real_mizzium_mortars_overload_has_actual_alternate_price_and_no_target_slots() {
    use _quorune_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
    use _quorune_rules_native::game::artifacts::cast_permissions::CastMethod;
    use _quorune_rules_native::game::wire::PaymentQuoteRequest;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed V5 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let definition = |name| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap()
            .id
            .clone()
    };
    let card = |name, owner, zone| FixtureCard {
        definition: definition(name),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut cards = vec![
        card("Mizzium Mortars", A, Zone::Hand),
        card("Rumbling Baloth", A, Zone::Battlefield),
        card("Grizzly Bears", B, Zone::Battlefield),
        card("Llanowar Elves", B, Zone::Battlefield),
    ];
    cards.extend((0..6).map(|_| card("Mountain", A, Zone::Battlefield)));
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-3-real-mortars-overloads-both-opposing-creatures".into(),
            seed: 89,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .into_iter()
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let own = source(&game, &definition("Rumbling Baloth"));
    let first = source(&game, &definition("Grizzly Bears"));
    let second = source(&game, &definition("Llanowar Elves"));
    let physical = source(&game, &definition("Mizzium Mortars"));

    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let normal = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Printed))
        .unwrap();
    let alternate = decision
        .offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Overload))
        .unwrap();
    assert!(normal.choices.iter().any(|slot| slot.id == "target_0"));
    assert!(
        !alternate
            .choices
            .iter()
            .any(|slot| slot.id.starts_with("target_"))
    );
    let quote = game
        .quote_payment(
            Viewer::Seat(A),
            &PaymentQuoteRequest {
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: alternate.id,
                prefix: Selection::default(),
            },
        )
        .unwrap();
    let price = quote.price.unwrap();
    assert_eq!((price.generic, price.colored), (3, [0, 0, 0, 3, 0, 0]));
    let action = alternate.action.clone();
    let with_wrong_target = command(
        &game,
        A,
        |current| *current == action,
        vec![choose(
            "target_0",
            ChoiceValue::Target {
                target: Target::Object { object: first },
            },
        )],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&with_wrong_target).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let legal = command(&game, A, |current| *current == action, vec![]);
    let mut journal = Vec::new();
    apply(&mut game, &mut journal, legal);
    let held = game.snapshot();
    let paid = stack(held.state())[0].paid_cost.as_ref().unwrap();
    assert_eq!(paid.announced_source, physical);
    assert_eq!(paid.declaration.cast_method, CastMethod::Overload);
    let mut restored = Game::restore(catalog, held).unwrap();
    pass(&mut game, &mut journal, A);
    pass(&mut game, &mut journal, B);
    let finish = game.snapshot();
    for defeated in [first, second] {
        assert_eq!(
            finish.state().card(defeated.id).unwrap().zone,
            Zone::Graveyard
        );
    }
    assert_eq!(finish.state().card(own.id).unwrap().zone, Zone::Battlefield);
    for command in &journal[1..] {
        restored.submit(command).unwrap();
    }
    assert_eq!(
        serde_json::to_vec(&finish).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}
