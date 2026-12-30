//! Candidate real source witness, staged off the active worktree.

use super::{
    A, B, FOREST, GORECLAW, assert_green_cast, card, command, find_object, observe,
    offered_creature_cast, pass, pass_round, real_two_seat_fixture, reject_unchanged, snapshot,
    store, submit,
};
use _quorune_rules_native::game::artifacts::CapabilityProfile;
use _quorune_rules_native::game::events::EventKind;
use _quorune_rules_native::game::layers::current_characteristics;
use _quorune_rules_native::game::state::{GameConfig, ObjectRef, Zone};
use _quorune_rules_native::game::wire::{
    Action, ChoiceValue, Command, ErrorCode, PaymentQuoteRequest, Target, Viewer,
};
use _quorune_rules_native::game::{Catalog, Game};
use serde_json::json;
use std::fs;
use std::path::PathBuf;
use std::sync::Arc;

const WOODWORM: &str = "75dcdf05-b392-4a96-98ae-5ec4cd425eee";
const BEAST_WITHIN: &str = "7735eeba-693b-47e2-bd51-414379cf1016";

fn remove_opposing_forest(game: &mut Game, commands: &mut Vec<Command>, forest: ObjectRef) {
    pass(game, commands, A);
    let removal = find_object(game, B, BEAST_WITHIN);
    let cast = command(
        game,
        B,
        |action| matches!(action, Action::Cast { source, .. } if *source == removal),
        Some(ChoiceValue::Target {
            target: Target::Object { object: forest },
        }),
    );
    submit(game, commands, cast);
    let resolved = pass_round(game, commands, B);
    assert!(resolved.events.iter().any(|event| matches!(
        event.kind,
        EventKind::ZoneChanged { from: Some(old), origin: Zone::Battlefield,
                                 destination: Zone::Graveyard, .. } if old == forest
    )));
}

#[test]
#[ignore = "requires a separately issued authentic prospective power artifact"]
fn native_goreclaw_prices_coiling_woodworm_from_current_global_forests() {
    let path = std::env::var_os("NP_NATIVE_COST_POWER_PACK")
        .expect("exact controlled prospective price pack");
    let catalog = Arc::new(
        Catalog::from_json_for(&fs::read(path).unwrap(), CapabilityProfile::CommanderReview)
            .expect("accepted real printed CDA and qualifying price scope"),
    );
    assert_eq!(catalog.schema_version(), 5);
    let start = real_two_seat_fixture(
        "real-prospective-woodworm".into(),
        GameConfig::default(),
        vec![
            card(GORECLAW, A, Zone::Battlefield, false),
            card(FOREST, A, Zone::Battlefield, false),
            card(FOREST, B, Zone::Battlefield, false),
            card(FOREST, B, Zone::Battlefield, false),
            card(FOREST, B, Zone::Battlefield, false),
            card(WOODWORM, A, Zone::Hand, false),
            card(BEAST_WITHIN, B, Zone::Hand, false),
        ],
    );
    let mut game = Game::from_checked_fixture(catalog.clone(), start).unwrap();
    let initial = game.snapshot();
    let removal_target = observe(&game, Viewer::Seat(B))
        .player(B)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.definition.as_deref() == Some(FOREST))
        .unwrap()
        .reference;
    let woodworm = find_object(&game, A, WOODWORM);
    let announce = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == woodworm),
        None,
    );
    let request = PaymentQuoteRequest {
        expected_revision: announce.expected_revision,
        decision_id: announce.decision_id,
        offer_id: announce.offer_id,
        prefix: announce.selection.clone(),
    };
    let unquoted = snapshot(&game);
    let quote = game
        .quote_payment(Viewer::Seat(A), &request)
        .expect("actual issued qualified price");
    assert!(quote.can_finish);
    assert_eq!(snapshot(&game), unquoted);

    let mut before = Game::restore(catalog.clone(), initial.clone()).unwrap();
    let mut before_commands = Vec::new();
    remove_opposing_forest(&mut before, &mut before_commands, removal_target);
    assert_eq!(
        current_characteristics(before.trusted_state(), &catalog, woodworm)
            .expect("actual unannounced characteristics")
            .expect("live owner card")
            .power,
        Some(3)
    );
    assert!(!offered_creature_cast(&before, WOODWORM));
    reject_unchanged(&mut before, &announce, ErrorCode::StaleRevision);

    let mut after_commands = Vec::new();
    let green = submit(&mut game, &mut after_commands, announce);
    assert_green_cast(&green, 4, 1);
    let held = game.snapshot();
    remove_opposing_forest(&mut game, &mut after_commands, removal_target);
    let body = game
        .trusted_state()
        .card(woodworm.id)
        .expect("previously paid same physical card");
    assert_eq!(body.zone, Zone::Stack);
    assert_eq!(
        current_characteristics(game.trusted_state(), &catalog, body.reference())
            .expect("actual current stack facts")
            .expect("known live spell")
            .power,
        Some(3)
    );
    pass_round(&mut game, &mut after_commands, A);
    assert!(
        observe(&game, Viewer::Spectator)
            .player(A)
            .unwrap()
            .battlefield
            .iter()
            .any(|card| card.definition.as_deref() == Some(WOODWORM) && card.power == Some(3))
    );

    let mut restored = Game::restore(catalog.clone(), held.clone()).unwrap();
    for issued in &after_commands[1..] {
        restored
            .submit(issued)
            .expect("exact authoritative held replay");
    }
    assert_eq!(snapshot(&restored), snapshot(&game));
    if let Some(directory) = std::env::var_os("NP_NATIVE_COST_POWER_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("coiling-woodworm-goreclaw.json"),
            &json!({
                "profile": catalog.profile(), "catalog_fingerprint": catalog.fingerprint(),
                "initial": initial, "held": held,
                "before": {"commands": before_commands, "terminal_snapshot": before.snapshot()},
                "after": {"commands": after_commands, "cast_events": green.events, "terminal_snapshot": game.snapshot()},
            }),
        );
    }
}
