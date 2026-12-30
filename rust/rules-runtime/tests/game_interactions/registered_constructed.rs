use super::{
    A, B, FOREST, ISLAND, command, observe, pass, pass_round, reject_unchanged, snapshot, store,
    submit,
};
use _quorune_rules_native::game::artifacts::{
    CapabilityProfile, ManaColor, RegistrationRole, RegistrationScope,
};
use _quorune_rules_native::game::events::{DamageTarget, EventKind};
use _quorune_rules_native::game::scheduler::Step;
use _quorune_rules_native::game::state::{
    GameConfig, GameFormat, RegisteredMatchSetup, RegisteredSeatSetup,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceValue, ErrorCode, ManaModeId, Target, Viewer,
};
use _quorune_rules_native::game::{Catalog, Game};
use serde_json::json;
use std::fs;
use std::path::PathBuf;
use std::sync::Arc;

const CITY: &str = "f25351e3-539b-4bbc-b92d-6480acf4d722";
const SEED: u64 = 361_002;
const BLUE: [u32; 6] = [0, 1, 0, 0, 0, 0];

#[test]
#[ignore = "requires the real separate Constructed City of Brass V5 registration artifact"]
fn native_constructed_city_ordinary_registration_tap_and_held_replay() {
    let path = std::env::var_os("NP_NATIVE_CONSTRUCTED_PACK_V5")
        .expect("set the exact separate registered Constructed City artifact");
    let catalog = Arc::new(
        Catalog::from_json_for(&fs::read(path).unwrap(), CapabilityProfile::CommanderReview)
            .expect("accept the real artifact's reviewed source"),
    );
    assert_eq!(catalog.schema_version(), 5);
    let registrations = catalog.registered_decks();
    assert_eq!(registrations.len(), 2);
    let players = [
        ("A", "City and Forests", &[(CITY, 4), (FOREST, 56)][..]),
        ("B", "Islands", &[(ISLAND, 60)][..]),
    ]
    .into_iter()
    .map(|(seat, name, expected)| {
        let registered = registrations
            .iter()
            .find(|row| row.name == name)
            .expect("exact registered list");
        assert_eq!(registered.scope, RegistrationScope::ConstructedPrivate);
        assert_eq!(
            registered
                .entries
                .iter()
                .map(|entry| {
                    assert_eq!(entry.role, RegistrationRole::Main);
                    (entry.card.as_str(), entry.quantity)
                })
                .collect::<Vec<_>>(),
            expected
        );
        RegisteredSeatSetup {
            label: seat.into(),
            registration_id: registered.id.clone(),
        }
    })
    .collect();
    let setup = RegisteredMatchSetup {
        game_id: "certify-ordinary-city".into(),
        first_player: A,
        seed: SEED,
        config: GameConfig {
            format: GameFormat::Constructed,
            starting_life: 20,
            ..GameConfig::default()
        },
        players,
    };
    for profile in [
        CapabilityProfile::Traditional,
        CapabilityProfile::CommanderDuel,
    ] {
        let mut wrong = setup.clone();
        wrong.config.review_profile = profile;
        let error = Game::create_registered(catalog.clone(), wrong)
            .err()
            .expect("wrong review profile");
        assert_eq!(error.code, ErrorCode::UnsupportedCapability);
        assert!(
            error
                .detail
                .contains("Constructed opening or review profile"),
            "{error}"
        );
    }
    let mut wrong = setup.clone();
    wrong.config.format = GameFormat::Traditional;
    let error = Game::create_registered(catalog.clone(), wrong)
        .err()
        .expect("unsupported Traditional setup");
    assert_eq!(error.code, ErrorCode::UnsupportedCapability);
    assert!(
        error.detail.contains("no native setup and turn contract"),
        "{error}"
    );

    let mut game = Game::create_registered(catalog.clone(), setup.clone())
        .expect("normal native Constructed registration");
    let initial = game.snapshot();
    for seat in [A, B] {
        let own = observe(&game, Viewer::Seat(seat));
        let player = own.player(seat).unwrap();
        assert_eq!(
            (player.life, player.hand_count, player.library_count),
            (20, 7, 53)
        );
        assert!(player.command.is_empty());
        assert_eq!(
            game.trusted_state()
                .cards()
                .filter(|card| card.owner == seat)
                .count(),
            60
        );
    }
    let mut commands = Vec::new();
    for actor in [A, B] {
        let keep = command(&game, actor, |action| *action == Action::Keep, None);
        submit(&mut game, &mut commands, keep);
    }
    assert_eq!(observe(&game, Viewer::Spectator).turn.step, Step::Upkeep);
    pass_round(&mut game, &mut commands, A);
    let first_main = observe(&game, Viewer::Seat(A));
    assert_eq!(
        (first_main.turn.active, first_main.turn.step),
        (A, Step::PrecombatMain)
    );
    assert_eq!(first_main.player(A).unwrap().hand_count, 7);

    let city = (0..512)
        .find_map(|_| {
            let own = observe(&game, Viewer::Seat(A));
            if own.turn.active == A
                && own.turn.step == Step::PrecombatMain
                && game.decision_owner() == Some(A)
            {
                if let Some(city) = own
                    .player(A)
                    .unwrap()
                    .hand
                    .iter()
                    .find(|row| row.definition.as_deref() == Some(CITY))
                {
                    return Some(city.reference);
                }
            }
            let actor = game.decision_owner().expect("ordinary priority continues");
            let current = observe(&game, Viewer::Seat(actor));
            let decision = current.decision.as_ref().expect("current owner's offer");
            let hand = &current.player(actor).unwrap().hand;
            let basic = |object| hand.iter().any(|card| card.reference == object
                && matches!(card.definition.as_deref(), Some(FOREST | ISLAND)));
            if current.turn.step == Step::Cleanup {
                if let Some(slot) = decision.offers.iter().filter(|offer| offer.action == Action::Choose)
                    .flat_map(|offer| &offer.choices).find(|slot| slot.id == "discard") {
                    assert_eq!((slot.min, slot.max), (1, 1));
                    assert!(observe(&game, Viewer::Spectator).decision.is_none());
                    let choice = slot.options.iter().find(|option| matches!(
                        option, ChoiceValue::Target { target: Target::Object { object } } if basic(*object)
                    )).expect("offered ordinary basic discard").clone();
                    let discard = command(&game, actor, |action| *action == Action::Choose, Some(choice));
                    submit(&mut game, &mut commands, discard);
                    return None;
                }
            }
            if current.turn.step == Step::PrecombatMain && current.turn.active == actor {
                if let Some(offer) = decision.offers.iter().find(|offer| matches!(
                    offer.action, Action::PlayLand { source } if basic(source)
                )) {
                    let play = command(&game, actor, |action| action == &offer.action, None);
                    submit(&mut game, &mut commands, play);
                    return None;
                }
            }
            pass(&mut game, &mut commands, actor);
            None
        })
        .expect("naturally dealt City reached A's offered main within the fixed bound");
    let native_city_turn = observe(&game, Viewer::Seat(A)).turn.number;
    let land = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { source } if *source == city),
        None,
    );
    submit(&mut game, &mut commands, land);
    let city = game
        .trusted_state()
        .card(city.id)
        .expect("same registered City");
    assert!(!city.tapped);
    let city = city.reference();
    let activate = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == city),
        Some(ChoiceValue::ManaOutput {
            mode: ManaModeId::Color(ManaColor::Blue),
        }),
    );
    assert!(observe(&game, Viewer::Seat(B)).decision.is_none());
    let mut foreign = activate.clone();
    foreign.pilot = B;
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut stale = activate.clone();
    stale.expected_revision -= 1;
    reject_unchanged(&mut game, &stale, ErrorCode::StaleRevision);
    let produced = submit(&mut game, &mut commands, activate);
    let counts = game.trusted_state().player(A).unwrap();
    assert_eq!((counts.life, counts.mana), (20, BLUE));
    let discovered = produced
        .events
        .iter()
        .filter(|event| {
            matches!(
                &event.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.card == CITY && occurrence.controller == A
            )
        })
        .count();
    assert_eq!(discovered, 1);
    assert!(
        produced
            .events
            .iter()
            .all(|event| !matches!(event.kind, EventKind::Damage { .. }))
    );
    assert!(game.trusted_state().object(city).unwrap().tapped);
    assert_eq!(observe(&game, Viewer::Spectator).stack.len(), 1);
    assert!(
        !observe(&game, Viewer::Seat(A))
            .decision
            .unwrap()
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Activate { source, .. } if source == city))
    );

    let held = game.snapshot();
    let held_index = commands.len();
    let result = pass_round(&mut game, &mut commands, A);
    let mut resumed =
        Game::restore(catalog.clone(), held.clone()).expect("normal held trigger restore");
    for reply in &commands[held_index..] {
        resumed
            .submit(reply)
            .expect("repeat issued authoritative passes");
    }
    assert_eq!(snapshot(&resumed), snapshot(&game));
    assert_eq!(game.trusted_state().player(A).unwrap().life, 19);
    assert_eq!(game.trusted_state().player(B).unwrap().life, 20);
    assert_eq!(game.trusted_state().player(A).unwrap().mana, BLUE);
    assert!(observe(&game, Viewer::Spectator).stack.is_empty());
    assert_eq!(result.events.iter().filter(|event| matches!(
        &event.kind, EventKind::Damage { source, target: DamageTarget::Player(A), dealt: 1, .. }
        if source.object == Some(city) && source.controller == A
    )).count(), 1);

    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_3_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("registered-constructed-city.json"),
            &json!({
                "catalog_fingerprint": catalog.fingerprint(), "profile": catalog.profile(),
            "runtime_format": GameFormat::Constructed, "seed": SEED,
            "registered_setup": setup, "initial": initial,
            "first_main_turn": first_main.turn.number, "first_main_hand": first_main.player(A).unwrap().hand_count,
            "native_city_turn": native_city_turn,
                "held": held, "commands_to_held": &commands[..held_index],
                "commands_after_restore": &commands[held_index..],
                "tap_events": produced.events, "resolved_events": result.events, "terminal_snapshot": game.snapshot(),
            }),
        );
    }
}
