#![cfg(feature = "native-game")]

use std::process::Command;
use std::sync::Arc;

use _quorune_rules_native::game::{
    Catalog, Game,
    combat::declaration_slot_id,
    policy::{ExpectedPolicy, Policy, PolicyVersion},
    scheduler::Step,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
    view::Observation,
    wire::{
        Action, ChoiceInput, ChoiceValue, Command as GameCommand, ErrorCode, OfferId, Selection,
        Target, Viewer,
    },
};

#[test]
fn cli_rejects_partial_roster_instead_of_adding_a_deck() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "play",
            "--artifact",
            "unopened.json",
            "--format",
            "duel",
            "--deck",
            "only-one",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("exactly 2 --deck")
    );
}

#[test]
fn cli_cannot_override_a_checkpoint_review_profile() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "play",
            "--artifact",
            "unopened-artifact.json",
            "--resume",
            "unopened-save.json",
            "--review-profile",
            "commander_duel",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("resume and fresh setup arguments cannot be combined")
    );
}

#[test]
fn interactive_session_cannot_receive_a_file_of_privileged_commands() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "session",
            "--artifact",
            "unopened.json",
            "--resume",
            "checkpoint.json",
            "--principal",
            "0",
            "--commands",
            "commands.json",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("--commands is unavailable")
    );
}

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn interaction_game(cards: &[(&str, SeatId, Zone)]) -> Game {
    fixture_game("NP_NATIVE_GAME_PACK", cards)
}

fn fixture_game(pack_env: &str, cards: &[(&str, SeatId, Zone)]) -> Game {
    let path = std::env::var_os(pack_env)
        .unwrap_or_else(|| panic!("set {pack_env} to the reviewed real card artifact"));
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let cards = cards
        .iter()
        .map(|(name, owner, zone)| {
            let definition = catalog
                .cards()
                .find(|definition| definition.name == *name)
                .unwrap_or_else(|| panic!("the reviewed pack needs {name}"));
            FixtureCard {
                definition: definition.id.clone(),
                owner: *owner,
                controller: *owner,
                zone: *zone,
                tapped: false,
                commander: *zone == Zone::Command,
            }
        })
        .collect();
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "bounded-tactics-policy".into(),
            seed: 17,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B"]
                .into_iter()
                .map(|name| FixturePlayer {
                    label: name.into(),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn tactics() -> Policy {
    Policy::with_version(A, 17, PolicyVersion::V2)
}

fn tactics_v3() -> Policy {
    Policy::with_version(A, 17, PolicyVersion::V3)
}

fn pending(game: &Game) -> Observation {
    game.observe(Viewer::Seat(
        game.decision_owner().expect("current decision owner"),
    ))
    .unwrap()
}

fn command(view: &Observation, action: Action) -> GameCommand {
    let decision = view.decision.as_ref().unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.action == action)
        .unwrap();
    GameCommand {
        pilot: decision.actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    }
}

fn advance_to(game: &mut Game, ready: impl Fn(&Observation) -> bool) -> Observation {
    for _ in 0..16 {
        let view = pending(game);
        if ready(&view) {
            return view;
        }
        game.submit(&command(&view, Action::Pass)).unwrap();
    }
    panic!("did not reach the requested ordinary priority or combat decision");
}

#[test]
#[ignore = "requires the frozen M1 interaction artifact in NP_NATIVE_GAME_PACK"]
fn tactics_preserves_growth_until_combat_and_targets_the_engaged_creature() {
    let mut game = interaction_game(&[
        ("Forest", A, Zone::Battlefield),
        ("Grizzly Bears", A, Zone::Battlefield),
        ("Hill Giant", A, Zone::Battlefield),
        ("Giant Growth", A, Zone::Hand),
        ("Grizzly Bears", B, Zone::Battlefield),
    ]);
    let mut policy = tactics();
    game.submit_pilot(A, &mut policy).unwrap().unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert!(public.stack.is_empty());
    assert_eq!(public.player(A).unwrap().hand_count, 1);
    let attacker = public
        .player(A)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.name.as_deref() == Some("Grizzly Bears"))
        .unwrap()
        .reference;
    let view = advance_to(&mut game, |view| {
        view.decision.as_ref().is_some_and(|decision| {
            decision
                .offers
                .iter()
                .any(|offer| offer.action == Action::DeclareAttackers)
        })
    });
    let mut declare = command(&view, Action::DeclareAttackers);
    declare.selection.choices.push(ChoiceInput {
        slot: declaration_slot_id(attacker),
        values: vec![ChoiceValue::Target {
            target: Target::Player { seat: B },
        }],
    });
    game.submit(&declare).unwrap();
    let view = advance_to(&mut game, |view| {
        view.decision.as_ref().is_some_and(|decision| {
            decision
                .offers
                .iter()
                .any(|offer| offer.action == Action::DeclareBlockers)
        })
    });
    game.submit(&command(&view, Action::DeclareBlockers))
        .unwrap();
    let view = pending(&game);
    assert_eq!(view.turn.step, Step::DeclareBlockers);
    assert_eq!(view.viewer, Viewer::Seat(A));
    game.submit_pilot(A, &mut policy).unwrap().unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(public.stack[0].name.as_deref(), Some("Giant Growth"));
    assert_eq!(
        public.stack[0].targets,
        [Target::Object { object: attacker }]
    );
}

#[test]
#[ignore = "requires the frozen M1 interaction artifact in NP_NATIVE_GAME_PACK"]
fn tactics_keeps_unsummon_for_a_visible_threat() {
    let prefix = [
        ("Island", A, Zone::Battlefield),
        ("Unsummon", A, Zone::Hand),
        ("Flying Men", B, Zone::Battlefield),
    ];
    let mut weak = interaction_game(&prefix);
    weak.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    let public = weak.observe(Viewer::Spectator).unwrap();
    assert!(public.stack.is_empty());
    assert_eq!(public.player(A).unwrap().hand_count, 1);

    let mut threatened =
        interaction_game(&[prefix.as_slice(), &[("Hill Giant", B, Zone::Battlefield)]].concat());
    let public = threatened.observe(Viewer::Spectator).unwrap();
    let threat = public
        .player(B)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.name.as_deref() == Some("Hill Giant"))
        .unwrap()
        .reference;
    // Make an unbound offer in the observation copy. The fabricated data and
    // resulting reply stay outside the authoritative game.
    let mut unknown = threatened.observe(Viewer::Seat(A)).unwrap();
    let unbound_id = OfferId(u32::MAX);
    let offer = unknown
        .decision
        .as_mut()
        .unwrap()
        .offers
        .iter_mut()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap();
    assert_ne!(offer.id, unbound_id);
    offer.id = unbound_id;
    assert!(unknown.offer_effects(unbound_id).is_none());
    let reply = tactics().choose(&unknown).unwrap().unwrap();
    assert_eq!(reply, command(&unknown, Action::Pass));
    threatened.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    let public = threatened.observe(Viewer::Spectator).unwrap();
    assert_eq!(public.stack[0].name.as_deref(), Some("Unsummon"));
    assert_eq!(public.stack[0].targets, [Target::Object { object: threat }]);
}

#[test]
#[ignore = "requires the frozen M2 mechanics artifact in NP_NATIVE_GAME_PACK_V2"]
fn tactics_equips_a_useful_carrier_and_does_not_pay_to_move_it() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V2",
        &[
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Bonesplitter", A, Zone::Battlefield),
            ("Grizzly Bears", A, Zone::Battlefield),
            ("Hill Giant", A, Zone::Battlefield),
        ],
    );
    let opening = game.observe(Viewer::Spectator).unwrap();
    let carrier = opening
        .player(A)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.name.as_deref() == Some("Hill Giant"))
        .unwrap()
        .reference;
    game.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    let announced = pending(&game);
    assert_eq!(
        announced.stack[0].targets,
        [Target::Object { object: carrier }]
    );
    let after = advance_to(&mut game, |view| view.stack.is_empty());
    assert_eq!(after.viewer, Viewer::Seat(A));
    assert_eq!(after.visible_card(carrier).unwrap().power, Some(5));
    // The other Plains can pay for another legal Equip. A new policy has no
    // previous activation memory and must still prefer keeping this carrier.
    assert!(after.decision.as_ref().unwrap().offers.iter().any(|offer| {
        matches!(offer.action, Action::Activate { .. })
            && offer.choices.iter().any(|slot| {
                slot.options
                    .iter()
                    .any(|value| matches!(value, ChoiceValue::Target { .. }))
            })
    }));
    game.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert!(public.stack.is_empty());
    assert_eq!(public.visible_card(carrier).unwrap().power, Some(5));
}

#[test]
#[ignore = "requires the frozen mechanics artifact in NP_NATIVE_GAME_PACK_V2"]
fn tactics_v3_separates_unconditional_protection_from_conditional_stats() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V2",
        &[
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Grizzly Bears", A, Zone::Battlefield),
            ("Blacksmith's Skill", A, Zone::Hand),
            ("Blacksmith's Skill", A, Zone::Hand),
            ("Island", B, Zone::Battlefield),
            ("Unsummon", B, Zone::Hand),
        ],
    );
    let mut policy = tactics_v3();
    let public = game.observe(Viewer::Spectator).unwrap();
    let ally = public
        .player(A)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.name.as_deref() == Some("Grizzly Bears"))
        .unwrap()
        .reference;
    game.submit_pilot(A, &mut policy).unwrap().unwrap();
    let opponent = pending(&game);
    assert_eq!(opponent.viewer, Viewer::Seat(B));
    assert!(
        opponent.stack.is_empty(),
        "off-stack protection should have stayed in hand"
    );
    let mut remove = command(
        &opponent,
        opponent
            .decision
            .as_ref()
            .unwrap()
            .offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .unwrap()
            .action
            .clone(),
    );
    remove.selection.choices.push(ChoiceInput {
        slot: "target_0".into(),
        values: vec![ChoiceValue::Target {
            target: Target::Object { object: ally },
        }],
    });
    game.submit(&remove).unwrap();
    advance_to(&mut game, |view| view.viewer == Viewer::Seat(A));
    game.submit_pilot(A, &mut policy).unwrap().unwrap();
    assert_eq!(
        pending(&game).stack.last().unwrap().name.as_deref(),
        Some("Blacksmith's Skill")
    );
    let after_guard = advance_to(&mut game, |view| {
        view.stack.len() == 1 && view.viewer == Viewer::Seat(A)
    });
    let bear = after_guard.visible_card(ally).unwrap();
    assert_eq!(bear.power, Some(2));
    assert_eq!(bear.toughness, Some(2));
    assert!(
        bear.keywords
            .contains(&_quorune_rules_native::game::artifacts::Keyword::Hexproof)
    );
    assert!(
        after_guard
            .decision
            .as_ref()
            .unwrap()
            .offers
            .iter()
            .any(|offer| {
                matches!(offer.action, Action::Cast { .. })
                    && offer.choices.iter().any(|slot| {
                        slot.options.contains(&ChoiceValue::Target {
                            target: Target::Object { object: ally },
                        })
                    })
            })
    );
    game.submit_pilot(A, &mut policy).unwrap().unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert_ne!(
        public.stack.last().and_then(|item| item.name.as_deref()),
        Some("Blacksmith's Skill")
    );
    assert_eq!(public.player(A).unwrap().hand_count, 1);
}

#[test]
#[ignore = "requires the frozen mechanics artifact in NP_NATIVE_GAME_PACK_V2"]
fn tactics_v3_keeps_the_only_color_source_available_without_a_payable_followup() {
    let cards = [
        ("Command Tower", A, Zone::Battlefield),
        ("The Lady of the Mountain", A, Zone::Command),
        ("Unsummon", A, Zone::Hand),
    ];
    let mut game = fixture_game("NP_NATIVE_GAME_PACK_V2", &cards);
    let before = pending(&game);
    let offers = &before.decision.as_ref().unwrap().offers;
    assert!(offers.iter().any(|offer| offer.choices.iter().any(|slot| {
        slot.options
            .iter()
            .any(|value| matches!(value, ChoiceValue::ManaOutput { .. }))
    })));
    assert!(
        !offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { .. }))
    );
    game.submit_pilot(A, &mut tactics_v3()).unwrap().unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert!(!public.player(A).unwrap().battlefield[0].tapped);
    assert_eq!(public.player(A).unwrap().mana, [0; 6]);
    assert!(public.stack.is_empty());

    let mut historic = fixture_game("NP_NATIVE_GAME_PACK_V2", &cards);
    historic.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    assert!(
        historic
            .observe(Viewer::Spectator)
            .unwrap()
            .player(A)
            .unwrap()
            .battlefield[0]
            .tapped
    );
}

#[test]
#[ignore = "requires the frozen mechanics artifact in NP_NATIVE_GAME_PACK_V2"]
fn reopened_pilot_preserves_a_same_turn_guard_after_paid_equip() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").unwrap();
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V2",
        &[
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Bonesplitter", A, Zone::Battlefield),
            ("Grizzly Bears", A, Zone::Battlefield),
            ("Hill Giant", A, Zone::Battlefield),
            ("Island", B, Zone::Battlefield),
            ("Unsummon", B, Zone::Hand),
        ],
    );
    let mut original = tactics();
    game.submit_pilot(A, &mut original).unwrap().unwrap();
    let equip = pending(&game).stack[0].targets[0];
    advance_to(&mut game, |view| view.stack.is_empty());
    let first = pending(&game);
    game.submit(&command(&first, Action::Pass)).unwrap();
    let opposing = pending(&game);
    assert_eq!(opposing.viewer, Viewer::Seat(B));
    let action = opposing
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap()
        .action
        .clone();
    let mut bounce = command(&opposing, action);
    bounce.selection.choices.push(ChoiceInput {
        slot: "target_0".into(),
        values: vec![ChoiceValue::Target { target: equip }],
    });
    game.submit(&bounce).unwrap();
    let waiting = advance_to(&mut game, |view| view.stack.is_empty());
    assert_eq!(waiting.viewer, Viewer::Seat(A));
    let available = waiting
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .find(|offer| {
            matches!(offer.action, Action::Activate { .. })
                && offer.choices.iter().any(|slot| {
                    slot.options
                        .iter()
                        .any(|choice| matches!(choice, ChoiceValue::Target { .. }))
                })
        })
        .unwrap()
        .id;

    let saved = serde_json::to_vec(&original.checkpoint(73)).unwrap();
    let game_state = game.snapshot();
    let copy = Game::restore(Arc::clone(&catalog), game_state.clone()).unwrap();
    let mut reopened = Policy::restore(
        serde_json::from_slice(&saved).unwrap(),
        ExpectedPolicy {
            seat: A,
            preset: PolicyVersion::V2,
            config_epoch: 73,
        },
        waiting.turn.number,
    )
    .unwrap();
    assert_eq!(serde_json::to_vec(&reopened.checkpoint(73)).unwrap(), saved);
    let fresh_reply = copy.observe(Viewer::Seat(A)).unwrap();
    // The actual Game pilot entry supplies current equipment advice. A fresh
    // pilot may spend another equip, while the restored pilot must preserve it.
    let mut fresh_game = copy;
    fresh_game.submit_pilot(A, &mut tactics()).unwrap().unwrap();
    assert!(
        !pending(&fresh_game).stack.is_empty(),
        "offered Equip {available:?} is useful"
    );
    let mut preserved = Game::restore(catalog, game_state).unwrap();
    let mut stale = command(&fresh_reply, Action::Pass);
    stale.expected_revision -= 1;
    let before = serde_json::to_vec(&preserved.snapshot()).unwrap();
    assert_eq!(
        preserved.submit(&stale).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    assert_eq!(serde_json::to_vec(&preserved.snapshot()).unwrap(), before);
    assert_eq!(serde_json::to_vec(&reopened.checkpoint(73)).unwrap(), saved);
    preserved.submit_pilot(A, &mut reopened).unwrap().unwrap();
    assert!(pending(&preserved).stack.is_empty());
}

#[test]
#[ignore = "requires the frozen M2.1 stateful artifact in NP_NATIVE_GAME_PACK_V3"]
fn tactics_v3_pays_a_real_separate_sacrifice_offer() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V3",
        &[
            ("Swamp", A, Zone::Battlefield),
            ("Doomed Dissenter", A, Zone::Battlefield),
            ("Hill Giant", A, Zone::Battlefield),
            ("Village Rites", A, Zone::Hand),
        ],
    );
    let before = pending(&game);
    let cost = before
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .flat_map(|offer| &offer.choices)
        .find(|slot| slot.id == "cost_0")
        .expect("native owner issues a distinct cost domain");
    assert!(
        cost.options
            .iter()
            .filter(|choice| matches!(choice, ChoiceValue::CostObject { .. }))
            .count()
            >= 2
    );
    game.submit_pilot(A, &mut tactics_v3()).unwrap().unwrap();
    let view = game.observe(Viewer::Spectator).unwrap();
    let own = view.player(A).unwrap();
    assert!(
        own.graveyard
            .iter()
            .any(|card| card.name.as_deref() == Some("Doomed Dissenter"))
    );
    assert!(
        own.battlefield
            .iter()
            .any(|card| card.name.as_deref() == Some("Hill Giant"))
    );
    assert!(
        view.stack
            .iter()
            .any(|item| item.name.as_deref() == Some("Village Rites"))
    );
}

#[test]
#[ignore = "requires the frozen M2.1 stateful artifact in NP_NATIVE_GAME_PACK_V3"]
fn tactics_v3_uses_the_issued_packleader_choice_with_library_safety() {
    let permanents = [
        ("Mountain", A, Zone::Battlefield),
        ("Mountain", A, Zone::Battlefield),
        ("Mountain", A, Zone::Battlefield),
        ("Mountain", A, Zone::Battlefield),
        ("Garruk's Packleader", A, Zone::Battlefield),
        ("Hill Giant", A, Zone::Hand),
    ];
    for has_card in [false, true] {
        let mut cards = permanents.to_vec();
        if has_card {
            cards.push(("Plains", A, Zone::Library));
        }
        let mut game = fixture_game("NP_NATIVE_GAME_PACK_V3", &cards);
        let mut policy = tactics_v3();
        game.submit_pilot(A, &mut policy).unwrap().unwrap();
        assert!(
            pending(&game)
                .stack
                .iter()
                .any(|item| item.name.as_deref() == Some("Hill Giant"))
        );
        let pending_choice = advance_to(&mut game, |view| {
            view.decision.as_ref().is_some_and(|decision| {
                decision.offers.iter().any(|offer| {
                    offer
                        .choices
                        .iter()
                        .any(|slot| slot.id == "optional_effect")
                })
            })
        });
        assert_eq!(pending_choice.viewer, Viewer::Seat(A));
        game.submit_pilot(A, &mut policy).unwrap().unwrap();
        let after = game.observe(Viewer::Spectator).unwrap();
        assert_eq!(after.player(A).unwrap().hand_count, usize::from(has_card));
        assert!(
            after.result.is_none(),
            "declining the offered draw preserves the active player"
        );
    }
}
