use super::*;
use crate::game::artifacts::fixture_ability;
use crate::game::effects::action_permission_rules::ActionPermissionRule;
use crate::game::effects::static_permissions::{
    LibraryTopScope, LibraryTopVisibility, StaticActionPermission,
};

const POWDER: &str = "4e734493-9cb8-4409-8a30-cc15d519a27e";
const CITADEL: &str = "2bd111bb-ce02-414c-b5b7-e0e037d8d96b";

fn permission(card: &mut CardDefinition, rule: ActionPermissionRule) {
    card.abilities.push(fixture_ability(
        format!("{}:permission", card.id),
        AbilityKind::ActionPermissionRule { rule },
        vec![],
        vec![],
    ));
}

#[test]
fn opening_hand_exile_redraw_preserves_the_mulligan_and_replays_exact_draws() {
    use crate::game::state::{DeckSetup, PlayerSetup};
    let mut powder = card(
        POWDER,
        "Serum Powder",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    powder.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0; 6],
    });
    powder.abilities.push(fixture_ability(
        format!("{POWDER}:mana"),
        AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Colorless),
        },
        vec![],
        vec![],
    ));
    permission(&mut powder, ActionPermissionRule::OpeningHandExileRedraw);
    let mut commander = card(
        ISAMARU,
        "Isamaru, Hound of Konda",
        CardType::Creature,
        ManaColor::White,
    );
    commander.legendary = true;
    let catalog = Arc::new(
        crate::game::artifacts::fixture_catalog_v6(vec![
            powder,
            commander,
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ])
        .unwrap(),
    );
    let mut decks = [
        PlayerSetup {
            label: "A".into(),
            commanders: vec![ISAMARU.into()],
            library: vec![PLAINS.into(); 99],
        },
        PlayerSetup {
            label: "B".into(),
            commanders: vec![ISAMARU.into()],
            library: vec![PLAINS.into(); 99],
        },
    ];
    decks[0].library[0] = POWDER.into();
    let mut game = (0..96)
        .find_map(|seed| {
            let game = Game::create(
                Arc::clone(&catalog),
                DeckSetup {
                    game_id: "opening-exile-test".into(),
                    players: decks.to_vec(),
                    seed,
                    first_player: A,
                    config: GameConfig {
                        realistic_mulligan_guard: false,
                        ..GameConfig::default()
                    },
                },
            )
            .unwrap();
            game.state
                .objects_in(A, Zone::Hand)
                .iter()
                .any(|id| game.state.card(*id).unwrap().definition == POWDER)
                .then_some(game)
        })
        .expect("deterministic test deals contain an opening source");
    let source = stable_object(&game, POWDER);
    let old_hand = game.state.objects_in(A, Zone::Hand).to_vec();
    let members = old_hand.len();
    let pending = decision(&game, A);
    let offer = pending
        .offers
        .iter()
        .find(|offer| offer.action == Action::Choose)
        .unwrap();
    let slot = &offer.choices[0];
    assert_eq!(
        slot.options,
        vec![ChoiceValue::Target {
            target: Target::Object { object: source }
        }]
    );
    let choose = |object| Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection {
            choices: vec![choice(
                &slot.id,
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )],
        },
    };
    let other = game
        .state
        .card(*old_hand.iter().find(|id| **id != source.id).unwrap())
        .unwrap()
        .reference();
    reject_unchanged(&mut game, &choose(other), ErrorCode::InvalidSelection);
    let command = choose(source);
    reject_unchanged(
        &mut game,
        &Command {
            pilot: B,
            ..command.clone()
        },
        ErrorCode::ForeignPilot,
    );
    let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&command).unwrap().events,
        restored.submit(&command).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    for id in old_hand {
        assert_eq!(game.state.card(id).unwrap().zone, Zone::Exile);
    }
    assert_eq!(game.state.objects_in(A, Zone::Hand).len(), members);
    assert_eq!(game.state.player(A).unwrap().mulligans_taken, 0);
    assert!(
        decision(&game, A)
            .offers
            .iter()
            .any(|offer| offer.action == Action::Mulligan)
    );
    Game::restore(catalog, game.snapshot()).unwrap();
}

#[test]
fn library_top_life_uses_an_active_provider_pays_exact_value_and_restores() {
    let mut citadel = card(
        CITADEL,
        "Bolas's Citadel",
        CardType::Artifact,
        ManaColor::Black,
    );
    citadel.legendary = true;
    citadel.mana_cost = Some(ManaCost {
        generic: 3,
        colored: [0, 0, 3, 0, 0, 0],
    });
    permission(&mut citadel, ActionPermissionRule::LibraryTopLife);
    citadel.abilities.push(fixture_ability(
        format!("{CITADEL}:visibility"),
        AbilityKind::StaticActionPermission {
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Controller,
            },
        },
        vec![],
        vec![],
    ));
    let definitions = vec![
        citadel,
        card(
            ELVES,
            "Library creature",
            CardType::Creature,
            ManaColor::Green,
        ),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ];
    let mut game = v6_game(
        definitions.clone(),
        vec![
            fixture_card(CITADEL, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
            fixture_card(ELVES, A, Zone::Library),
        ],
    );
    let is_life =
        |offer: &Offer| offered_cast_route(offer) == Some(OfferedCastRoute::LibraryTopLife);
    let missing = v6_game(
        definitions,
        vec![
            fixture_card(CITADEL, B, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Library),
            fixture_card(ELVES, A, Zone::Library),
        ],
    );
    assert!(!decision(&missing, A).offers.iter().any(is_life));
    let top = stable_object(&game, ELVES);
    assert!(
        game.observe(Viewer::Seat(A))
            .unwrap()
            .visible_card(top)
            .is_some()
    );
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(top)
            .is_none()
    );
    let pending = decision(&game, A);
    let offer = pending.offers.iter().find(|offer| is_life(offer)).unwrap();
    let order = Command {
        pilot: A,
        expected_revision: pending.revision,
        decision_id: pending.id,
        offer_id: offer.id,
        selection: Selection::default(),
    };
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&order).unwrap().events,
        replay.submit(&order).unwrap().events
    );
    assert_eq!(game.state.player(A).unwrap().life, 39);
    assert_eq!(game.state.card(top.id).unwrap().zone, Zone::Stack);
    assert_eq!(snapshot(&game), snapshot(&replay));
    let mut forged = serde_json::to_value(game.snapshot()).unwrap();
    let events = forged["state"]["events"]["journal"].as_array_mut().unwrap();
    let authority = events
        .iter_mut()
        .find(|event| {
            event["kind"]["kind"] == "scheduler"
                && event["kind"]["data"]["kind"] == "library_top_life_authorized"
        })
        .unwrap();
    authority["kind"]["data"]["amount"] = serde_json::json!(0);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(forged).unwrap()
        )
        .is_err()
    );
    let mut saved = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut saved, A);
    pass(&mut saved, B);
    assert!(
        decision(&saved, A)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::PlayLand { .. }))
    );
}
