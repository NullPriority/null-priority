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
