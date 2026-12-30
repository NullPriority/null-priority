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
        .unwrap();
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
