#![cfg(feature = "native-game")]

use _quorune_rules_native::game::Game;
use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::events::{DamageTarget, EventKind};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Offer, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(cards: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("set the reviewed M2.2 witness pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let card = |name: &str, owner, zone| FixtureCard {
        definition: catalog
            .cards()
            .find(|row| row.name == name)
            .unwrap_or_else(|| panic!("fixture pack lacks {name}"))
            .id
            .clone(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-tap-events".into(),
            seed: 144,
            config: GameConfig::default(),
            first_player: A,
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: cards
                .iter()
                .map(|&(name, owner, zone)| card(name, owner, zone))
                .collect(),
        },
    )
    .unwrap();
    (catalog, game)
}

fn object(game: &Game, pilot: SeatId, name: &str) -> ObjectRef {
    let observed = game.observe(Viewer::Seat(pilot)).unwrap();
    let player = observed.player(pilot).unwrap();
    player
        .hand
        .iter()
        .chain(&player.battlefield)
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap()
        .reference
}

fn issue(
    game: &mut Game,
    action: impl Fn(&Action) -> bool,
    select: impl Fn(&Offer) -> Selection,
) -> Transition {
    let actor = game.decision_owner().expect("current pilot");
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| action(&offer.action))
        .unwrap_or_else(|| panic!("missing legal action: {:#?}", decision.offers));
    game.submit(&Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: select(offer),
    })
    .unwrap()
}

fn pass(game: &mut Game) -> Transition {
    issue(
        game,
        |action| matches!(action, Action::Pass),
        |_| Selection::default(),
    )
}

fn announce_at(game: &mut Game, spell: ObjectRef, object: ObjectRef) {
    issue(
        game,
        |action| matches!(action, Action::Cast {source,..} if *source==spell),
        |offer| {
            let value = ChoiceValue::Target {
                target: Target::Object { object },
            };
            let slot = offer
                .choices
                .iter()
                .find(|slot| slot.accepts(&value))
                .unwrap();
            Selection {
                choices: vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![value],
                }],
            }
        },
    );
}

fn cast_at(game: &mut Game, spell: ObjectRef, object: ObjectRef) {
    announce_at(game, spell, object);
    pass(game);
    pass(game);
    assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
}

#[test]
#[ignore = "requires the approved M2.2 V4 real-card pack"]
fn attached_land_credits_its_activator_and_loses_bonus_after_aura_departure() {
    let (catalog, mut game) = fixture(&[
        ("Wild Growth", A, Zone::Hand),
        ("Into the Roil", A, Zone::Hand),
        ("Forest", A, Zone::Battlefield),
        ("Island", A, Zone::Battlefield),
        ("Island", A, Zone::Battlefield),
        ("Mountain", B, Zone::Battlefield),
    ]);
    let land = object(&game, B, "Mountain");
    let growth = object(&game, A, "Wild Growth");
    cast_at(&mut game, growth, land);
    let growth = object(&game, A, "Wild Growth");
    let held = serde_json::to_vec(&game.snapshot()).unwrap();

    // Replay both branches from the same exact attached position. The
    // bounce resolves before the future paid tap, not during a mana ability.
    for aura_departed in [false, true] {
        let mut replay =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        if aura_departed {
            let bounce = object(&replay, A, "Into the Roil");
            cast_at(&mut replay, bounce, growth);
            assert!(replay.snapshot().state().object(growth).is_err());
        }
        pass(&mut replay);
        assert_eq!(replay.decision_owner(), Some(B));
        let production = issue(
            &mut replay,
            |action| matches!(action,Action::Activate {source,..} if *source==land),
            |_| Selection::default(),
        );
        let to_b = replay.snapshot().state().player(B).unwrap().mana;
        assert_eq!(to_b, [0, 0, 0, 1, u32::from(!aura_departed), 0]);
        let base = production
            .events
            .iter()
            .find_map(|row| match row.kind {
                EventKind::ManaProduced {
                    seat: B,
                    source,
                    bundle: [0, 0, 0, 1, 0, 0],
                    ..
                } if source == land => Some(row),
                _ => None,
            })
            .expect("actual base lot goes to the activating land controller");
        assert!(
            production
                .events
                .iter()
                .any(|row| row.id == base.cause.unwrap()
                    && matches!(&row.kind,
            EventKind::TapChanged { before, tapped: true, .. } if before.reference==land))
        );
        assert_eq!(
            production
                .events
                .iter()
                .any(|row| row.cause == Some(base.id)
                    && matches!(&row.kind,
             EventKind::TriggeredManaProduced {seat:B,producer,provider,bundle:[0,0,0,0,1,0], ..}
              if *producer==land && *provider==growth)),
            !aura_departed
        );
        assert!(replay.observe(Viewer::Spectator).unwrap().stack.is_empty());
    }
}

#[test]
#[ignore = "requires reviewed City of Brass from the approved M2.2 V4 pack"]
fn city_of_brass_tap_has_mana_now_and_a_separate_stack_trigger() {
    let (catalog, mut game) = fixture(&[
        ("City of Brass", A, Zone::Battlefield),
        ("Beast Within", B, Zone::Hand),
        ("Forest", B, Zone::Battlefield),
        ("Forest", B, Zone::Battlefield),
        ("Forest", B, Zone::Battlefield),
    ]);
    let city = object(&game, A, "City of Brass");
    let transition = issue(
        &mut game,
        |action| matches!(action,Action::Activate {source,..} if *source==city),
        |offer| Selection {
            choices: offer
                .choices
                .iter()
                .filter(|slot| slot.min != 0)
                .map(|slot| ChoiceInput {
                    slot: slot.id.clone(),
                    values: slot
                        .options
                        .iter()
                        .take(usize::from(slot.min))
                        .cloned()
                        .collect(),
                })
                .collect(),
        },
    );
    assert_eq!(
        game.snapshot()
            .state()
            .player(A)
            .unwrap()
            .mana
            .iter()
            .sum::<u32>(),
        1
    );
    assert_eq!(game.snapshot().state().player(A).unwrap().life, 40);
    assert_eq!(game.observe(Viewer::Spectator).unwrap().stack.len(), 1);
    assert!(
        transition
            .events
            .iter()
            .any(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. }))
    );
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    for city_departed in [false, true] {
        let mut replay =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        if city_departed {
            pass(&mut replay);
            assert_eq!(replay.decision_owner(), Some(B));
            let response = object(&replay, B, "Beast Within");
            announce_at(&mut replay, response, city);
            pass(&mut replay);
            let removed = pass(&mut replay);
            assert!(removed.events.iter().any(|row| matches!(row.kind,
                EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield,
                    destination: Zone::Graveyard, .. } if from == city)));
            assert!(replay.snapshot().state().object(city).is_err());
            assert_eq!(replay.observe(Viewer::Spectator).unwrap().stack.len(), 1);
            let still_waiting = serde_json::to_vec(&replay.snapshot()).unwrap();
            replay = Game::restore(
                catalog.clone(),
                serde_json::from_slice(&still_waiting).unwrap(),
            )
            .unwrap();
        }
        assert_eq!(replay.snapshot().state().player(A).unwrap().life, 40);
        pass(&mut replay);
        let resolved = pass(&mut replay);
        assert!(resolved.events.iter().any(|row| matches!(&row.kind,
            EventKind::Damage { source, target: DamageTarget::Player(A), dealt: 1, .. }
                if source.object == Some(city) && source.controller == A)));
        assert_eq!(replay.snapshot().state().player(A).unwrap().life, 39);
        assert_eq!(replay.snapshot().state().player(B).unwrap().life, 40);
    }
}
