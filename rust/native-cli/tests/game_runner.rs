#![cfg(feature = "native-game")]

use std::process::Command;
use std::sync::Arc;

use _np_rules_native::game::{
    Catalog, Game,
    combat::declaration_slot_id,
    scheduler::Step,
    state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
    view::Observation,
    wire::{
        Action, ChoiceInput, ChoiceValue, Command as GameCommand, ErrorCode, OfferId, Selection,
        Target, Viewer,
    },
};
use np_ai::policy::{ExpectedPolicy, Policy, PolicyVersion};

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
fn cli_fixed_repetitions_require_a_trusted_start_checkpoint() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "play",
            "--artifact",
            "unopened-artifact.json",
            "--format",
            "duel",
            "--deck",
            "one",
            "--deck",
            "two",
            "--commands",
            "unopened-commands.json",
            "--repeat-fixed",
            "2",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("--repeat-fixed requires --resume and --commands")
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

#[test]
fn check_pack_accepts_only_explicit_artifact_and_profile() {
    let invoke = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_np_native"))
            .args(["check-pack", "--artifact", "must-not-be-opened.json"])
            .args(args)
            .output()
            .unwrap()
    };
    for (args, expected) in [
        (vec![], "--review-profile is required"),
        (
            vec!["--review-profile", "latest"],
            "commander_review, commander_duel or traditional",
        ),
        (
            vec!["--review-profile", "commander_review", "--deck", "none"],
            "--deck is unavailable",
        ),
        (
            vec!["--review-profile", "commander_review", "--resume", "none"],
            "--resume is unavailable",
        ),
    ] {
        let result = invoke(&args);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(String::from_utf8(result.stderr).unwrap().contains(expected));
    }
}

#[test]
#[ignore = "requires the reviewed V1 artifact in NP_NATIVE_GAME_PACK"]
fn check_pack_admits_a_real_catalog_and_reports_wrong_profile_as_envelope_failure() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK").expect("set the reviewed V1 artifact");
    let invoke = |profile| {
        let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
            .args(["check-pack", "--artifact"])
            .arg(&path)
            .args(["--review-profile", profile])
            .output()
            .unwrap();
        let body: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
        (result.status.code(), body)
    };
    let (code, body) = invoke("commander_review");
    let checked = Catalog::diagnose_json(&std::fs::read(&path).unwrap()).unwrap();
    assert_eq!(code, Some(0));
    assert_eq!(body["status"], "pack_admitted");
    assert_eq!(body["profile"], "commander_review");
    assert_eq!(body["fingerprint"], checked.fingerprint);
    assert_eq!(body["cards_checked"], checked.cards_checked);
    assert_eq!(body["issues"], serde_json::json!([]));
    assert!(body.get("attempts").is_none());

    let (code, body) = invoke("traditional");
    assert_eq!(code, Some(4));
    assert_eq!(body["status"], "pack_envelope_rejected");
    assert_eq!(body["stage"], "envelope");
    assert_eq!(body["profile"], "traditional");
    assert!(body.get("issues").is_none());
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
            .contains(&_np_rules_native::game::artifacts::Keyword::Hexproof)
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

fn context_v4(seat: SeatId) -> Policy {
    Policy::with_version(seat, 17, PolicyVersion::V4)
}

fn cast_named(view: &Observation, seat: SeatId, name: &str) -> GameCommand {
    let hand = view.player(seat).unwrap();
    let source = hand
        .hand
        .iter()
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap()
        .reference;
    let offered = view.decision.as_ref().unwrap().offers.iter().find(|offer| {
        matches!(offer.action, Action::Cast { source: candidate, .. } if candidate == source)
    }).expect("live cast offer for named real test card");
    command(view, offered.action.clone())
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_protects_creatures_from_a_real_wipe_without_redundant_cast() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Alpine Grizzly", A, Zone::Battlefield),
            ("Wrath of God", A, Zone::Hand),
            ("Forest", B, Zone::Battlefield),
            ("Forest", B, Zone::Battlefield),
            ("Forest", B, Zone::Battlefield),
            ("Forest", B, Zone::Battlefield),
            ("Grizzly Bears", B, Zone::Battlefield),
            ("Heroic Intervention", B, Zone::Hand),
            ("Heroic Intervention", B, Zone::Hand),
        ],
    );
    game.submit(&cast_named(&pending(&game), A, "Wrath of God"))
        .unwrap();
    let offer = advance_to(&mut game, |view| view.viewer == Viewer::Seat(B));
    let cast = cast_named(&offer, B, "Heroic Intervention");
    let mut policy = context_v4(B);
    let (selected, _) = game
        .submit_pilot_with_command(B, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(selected, cast);
    let pre_wipe = advance_to(&mut game, |view| {
        view.viewer == Viewer::Seat(B) && view.stack.len() == 1
    });
    let _ = cast_named(&pre_wipe, B, "Heroic Intervention");
    let (selected, _) = game
        .submit_pilot_with_command(B, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(selected, command(&pre_wipe, Action::Pass));
    let resolved = advance_to(&mut game, |view| view.stack.is_empty());
    assert!(
        resolved
            .player(A)
            .unwrap()
            .graveyard
            .iter()
            .any(|card| card.name.as_deref() == Some("Alpine Grizzly"),)
    );
    assert!(
        resolved
            .player(B)
            .unwrap()
            .battlefield
            .iter()
            .any(|card| card.name.as_deref() == Some("Grizzly Bears"),)
    );
    assert_eq!(resolved.player(B).unwrap().hand_count, 1);
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_preserves_group_protection_for_lands_under_an_unblocked_attack() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Alpine Grizzly", A, Zone::Battlefield),
            ("Forest", B, Zone::Battlefield),
            ("Forest", B, Zone::Battlefield),
            ("Heroic Intervention", B, Zone::Hand),
        ],
    );
    let attackers = advance_to(&mut game, |view| {
        view.decision.as_ref().is_some_and(|decision| {
            decision
                .offers
                .iter()
                .any(|offer| offer.action == Action::DeclareAttackers)
        })
    });
    let attacker = attackers.player(A).unwrap().battlefield[0].reference;
    let mut declaration = command(&attackers, Action::DeclareAttackers);
    declaration.selection.choices.push(ChoiceInput {
        slot: declaration_slot_id(attacker),
        values: vec![ChoiceValue::Target {
            target: Target::Player { seat: B },
        }],
    });
    game.submit(&declaration).unwrap();
    let response = advance_to(&mut game, |view| {
        view.viewer == Viewer::Seat(B) && view.turn.step == Step::DeclareBlockers
    });
    assert!(response.blocks.is_empty());
    assert!(!response.attacks.is_empty());
    let _ = cast_named(&response, B, "Heroic Intervention");
    let (selected, _) = game
        .submit_pilot_with_command(B, &mut context_v4(B))
        .unwrap()
        .unwrap();
    assert_eq!(selected, command(&response, Action::Pass));
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_searches_only_the_scoped_basic_and_resumes_real_entry() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Forest", A, Zone::Battlefield),
            ("Forest", A, Zone::Battlefield),
            ("Rampant Growth", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Plains", A, Zone::Library),
            ("Grizzly Bears", B, Zone::Library),
        ],
    );
    let mut policy = context_v4(A);
    let expected = cast_named(&pending(&game), A, "Rampant Growth");
    let (declared, _) = game
        .submit_pilot_with_command(A, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(declared, expected);
    let search = advance_to(&mut game, |view| view.library_advice().is_some());
    let advice = search.library_advice().unwrap();
    let expected_choice = advice
        .options
        .iter()
        .find(|candidate| candidate.title == "Plains")
        .unwrap()
        .issued
        .clone();
    let other = game.observe(Viewer::Seat(B)).unwrap();
    assert!(other.library_advice().is_none() && other.decision.is_none());
    let restored = Game::restore(
        Arc::new(
            Catalog::from_json(
                &std::fs::read(std::env::var_os("NP_NATIVE_GAME_PACK_V4").unwrap()).unwrap(),
            )
            .unwrap(),
        ),
        game.snapshot(),
    )
    .unwrap();
    let (selected, _) = game
        .submit_pilot_with_command(A, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(selected.selection.choices[0].values, [expected_choice]);
    let mut restored = restored;
    restored.submit(&selected).unwrap();
    assert_eq!(
        serde_json::to_vec(&game.snapshot()).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    let after = game.observe(Viewer::Spectator).unwrap();
    assert!(
        after
            .player(A)
            .unwrap()
            .battlefield
            .iter()
            .any(|card| card.name.as_deref() == Some("Plains") && card.tapped,)
    );
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_declarations_bind_real_x_and_kicker_prices() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Secure the Wastes", A, Zone::Hand),
        ],
    );
    let expected = cast_named(&pending(&game), A, "Secure the Wastes");
    let (proposed, _) = game
        .submit_pilot_with_command(A, &mut context_v4(A))
        .unwrap()
        .unwrap();
    assert_eq!(proposed.offer_id, expected.offer_id);
    assert!(
        proposed.selection.choices.iter().any(|input| {
            input.slot == "x" && input.values == [ChoiceValue::Number { value: 2 }]
        })
    );

    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Into the Roil", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Forest", A, Zone::Library),
            ("Alpine Grizzly", B, Zone::Battlefield),
        ],
    );
    let expected = cast_named(&pending(&game), A, "Into the Roil");
    let (proposed, _) = game
        .submit_pilot_with_command(A, &mut context_v4(A))
        .unwrap()
        .unwrap();
    assert_eq!(proposed.offer_id, expected.offer_id);
    assert!(proposed.selection.choices.iter().any(|input| {
        input.slot == "kicker" && input.values == [ChoiceValue::Option { id: "pay".into() }]
    }));
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_places_only_the_opt_inspection_on_bottom_and_draws_the_next_card() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Grizzly Bears", A, Zone::Library),
            ("Forest", A, Zone::Library),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Opt", A, Zone::Hand),
        ],
    );
    let mut policy = context_v4(A);
    let expected = cast_named(&pending(&game), A, "Opt");
    let (cast, _) = game
        .submit_pilot_with_command(A, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(cast, expected);

    let inspected = advance_to(&mut game, |view| view.library_advice().is_some());
    let scoped = inspected.library_advice().unwrap();
    let [card] = scoped.options.as_slice() else {
        panic!("Opt grants only the current top card");
    };
    assert_eq!(card.title, "Forest");
    assert!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .library_advice()
            .is_none()
    );
    let (selected, _) = game
        .submit_pilot_with_command(A, &mut policy)
        .unwrap()
        .unwrap();
    assert_eq!(
        selected.selection.choices,
        [
            ChoiceInput {
                slot: "scry_top".into(),
                values: vec![]
            },
            ChoiceInput {
                slot: "scry_bottom".into(),
                values: vec![card.issued.clone()]
            },
        ]
    );
    let after = game.observe(Viewer::Seat(A)).unwrap();
    assert_eq!(
        after.player(A).unwrap().hand[0].name.as_deref(),
        Some("Grizzly Bears")
    );
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_uses_the_issued_hand_cycling_activation() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Swamp", A, Zone::Battlefield),
            ("Swamp", A, Zone::Battlefield),
            ("Forest", A, Zone::Library),
            ("Forest", A, Zone::Library),
            ("Unearth", A, Zone::Hand),
        ],
    );
    let before = pending(&game);
    let source = before.player(A).unwrap().hand[0].reference;
    let offer = before
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .find(
            |offer| matches!(offer.action, Action::Activate { source: card, .. } if card == source),
        )
        .expect("actual authorized cycling activation");
    let (chosen, _) = game
        .submit_pilot_with_command(A, &mut context_v4(A))
        .unwrap()
        .unwrap();
    assert_eq!(chosen.offer_id, offer.id);
    let live = pending(&game);
    assert!(
        live.player(A)
            .unwrap()
            .graveyard
            .iter()
            .any(|card| card.name.as_deref() == Some("Unearth"),)
    );
    let after = advance_to(&mut game, |view| view.stack.is_empty());
    assert_eq!(after.player(A).unwrap().hand_count, 1);
}

#[test]
#[ignore = "requires the frozen M2.2 witness artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_quotes_only_the_useful_current_mode_and_its_targets() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V4",
        &[
            ("Forest", A, Zone::Battlefield),
            ("Forest", A, Zone::Battlefield),
            ("Return to Nature", A, Zone::Hand),
            ("Snare Thopter", B, Zone::Battlefield),
            ("Grizzly Bears", B, Zone::Graveyard),
        ],
    );
    let view = pending(&game);
    let live = cast_named(&view, A, "Return to Nature");
    let artifact = view.player(B).unwrap().battlefield[0].reference;
    let (selected, _) = game
        .submit_pilot_with_command(A, &mut context_v4(A))
        .unwrap()
        .unwrap();
    assert_eq!(selected.offer_id, live.offer_id);
    assert_eq!(
        selected.selection.choices,
        [
            ChoiceInput {
                slot: "mode".into(),
                values: vec![ChoiceValue::Option {
                    id: "mode_0".into()
                }]
            },
            ChoiceInput {
                slot: "mode_0_target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: artifact }
                }]
            },
        ]
    );
    let result = advance_to(&mut game, |view| view.stack.is_empty());
    assert!(
        result
            .player(B)
            .unwrap()
            .graveyard
            .iter()
            .any(|card| card.name.as_deref() == Some("Snare Thopter"))
    );
}

#[test]
#[ignore = "requires the frozen M2.2 artifact in NP_NATIVE_GAME_PACK_V4"]
fn context_v4_bite_requires_an_observed_beneficial_creature_pair() {
    for (striker, lethal) in [("Llanowar Elves", false), ("Alpine Grizzly", true)] {
        let mut game = fixture_game(
            "NP_NATIVE_GAME_PACK_V4",
            &[
                ("Forest", A, Zone::Battlefield),
                ("Forest", A, Zone::Battlefield),
                (striker, A, Zone::Battlefield),
                ("Bite Down", A, Zone::Hand),
                ("Grizzly Bears", B, Zone::Battlefield),
            ],
        );
        let view = pending(&game);
        let live = cast_named(&view, A, "Bite Down");
        let (selected, _) = game
            .submit_pilot_with_command(A, &mut context_v4(A))
            .unwrap()
            .unwrap();
        if !lethal {
            assert_eq!(selected, command(&view, Action::Pass));
            continue;
        }
        assert_eq!(selected.offer_id, live.offer_id);
        assert_eq!(selected.selection.choices.len(), 2);
        let resolved = advance_to(&mut game, |view| view.stack.is_empty());
        assert!(resolved.player(B).unwrap().battlefield.is_empty());
        assert!(
            resolved
                .player(A)
                .unwrap()
                .battlefield
                .iter()
                .any(|card| card.name.as_deref() == Some(striker))
        );
    }
}

#[test]
#[ignore = "requires the exact V4 witness catalog in NP_NATIVE_GAME_PACK_V4"]
fn issued_pilot_quotes_match_cold_direct_commit_and_preserve_failed_grants() {
    use _np_rules_native::game::wire::PaymentQuoteRequest;
    use np_ai::policy::PilotError;

    for pay_kicker in [false, true] {
        let mut cards = vec![
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Into the Roil", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Alpine Grizzly", B, Zone::Battlefield),
        ];
        if pay_kicker {
            cards.push(("Forest", A, Zone::Library));
        }
        let mut pilot_game = fixture_game("NP_NATIVE_GAME_PACK_V4", &cards);
        let mut direct = fixture_game("NP_NATIVE_GAME_PACK_V4", &cards);
        let mut policy = context_v4(A);
        let first = pending(&pilot_game);
        let cast = cast_named(&first, A, "Into the Roil");
        assert_eq!(first.decision, pending(&pilot_game).decision);
        assert!(
            pilot_game
                .observe(Viewer::Seat(B))
                .unwrap()
                .decision
                .is_none()
        );
        assert!(
            pilot_game
                .observe(Viewer::Spectator)
                .unwrap()
                .decision
                .is_none()
        );
        let snapshot = |game: &Game| serde_json::to_vec(&game.snapshot()).unwrap();
        let before = snapshot(&pilot_game);
        let old_memory = serde_json::to_vec(&policy.checkpoint(1)).unwrap();
        let rejected = pilot_game
            .submit_pilot_with_command(B, &mut policy)
            .unwrap_err();
        assert!(
            matches!(rejected, PilotError::Authority(error) if error.code == ErrorCode::ForeignPilot)
        );

        let mut quote = PaymentQuoteRequest {
            expected_revision: cast.expected_revision,
            decision_id: cast.decision_id,
            offer_id: cast.offer_id,
            prefix: Selection::default(),
        };
        assert_eq!(
            pilot_game
                .quote_payment(Viewer::Seat(B), &quote)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot,
        );
        let quote_a = pilot_game.quote_payment(Viewer::Seat(A), &quote).unwrap();
        assert_eq!(
            quote_a,
            pilot_game.quote_payment(Viewer::Seat(A), &quote).unwrap()
        );
        quote.prefix.choices.push(ChoiceInput {
            slot: "target_9".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        });
        assert_eq!(
            pilot_game
                .quote_payment(Viewer::Seat(A), &quote)
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection,
        );
        assert_eq!(snapshot(&pilot_game), before);
        assert_eq!(
            serde_json::to_vec(&policy.checkpoint(1)).unwrap(),
            old_memory
        );

        let (selected, pilot_transition) = pilot_game
            .submit_pilot_with_command(A, &mut policy)
            .unwrap()
            .unwrap();
        assert_eq!(selected.offer_id, cast.offer_id);
        assert_eq!(
            selected.selection.choices.iter().any(|choice| {
                choice.slot == "kicker"
                    && choice.values == [ChoiceValue::Option { id: "pay".into() }]
            }),
            pay_kicker
        );
        let submitted = direct.submit(&selected).unwrap();
        assert_eq!(
            serde_json::to_vec(&submitted).unwrap(),
            serde_json::to_vec(&pilot_transition).unwrap()
        );
        let after = snapshot(&pilot_game);
        assert_eq!(snapshot(&direct), after);
        assert_eq!(
            pilot_game.submit(&selected).unwrap_err().code,
            ErrorCode::StaleRevision
        );
        assert_eq!(snapshot(&pilot_game), after);
    }
}

#[test]
fn cli_constructed_requires_registered_seats_without_commander_setup_arguments() {
    let run = |tail: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_np_native"))
            .args(["play", "--artifact", "never-opened.json"])
            .args(tail)
            .output()
            .unwrap()
    };
    for (tail, expected) in [
        (
            &[
                "--format",
                "constructed",
                "--deck",
                "Commander A",
                "--deck",
                "Commander B",
            ][..],
            "constructed requires exactly 2 --registration",
        ),
        (
            &[
                "--format",
                "duel",
                "--registration",
                "left",
                "--registration",
                "right",
                "--deck",
                "ineligible-mixed-input",
            ][..],
            "--deck and --registration cannot be combined",
        ),
        (
            &[
                "--format",
                "constructed",
                "--registration",
                "left",
                "--registration",
                "right",
                "--life",
                "40",
            ][..],
            "constructed starts at 20 life",
        ),
        (
            &[
                "--resume",
                "never-opened-save.json",
                "--registration",
                "left",
            ][..],
            "resume and fresh setup arguments cannot be combined",
        ),
    ] {
        let result = run(tail);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(String::from_utf8_lossy(&result.stderr).contains(expected));
    }
}

fn continuations_v5(seat: SeatId) -> Policy {
    Policy::with_version(seat, 17, PolicyVersion::V5)
}

fn selection_is_pending(view: &Observation, slot: &str) -> bool {
    view.decision.as_ref().is_some_and(|decision| {
        decision
            .offers
            .iter()
            .any(|offer| offer.choices.iter().any(|choice| choice.id == slot))
    })
}

#[test]
#[ignore = "requires the frozen V5 native catalog in NP_NATIVE_GAME_PACK_V5"]
fn v5_ponder_ranks_the_actor_only_look_and_keeps_the_refined_order() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V5",
        &[
            ("Island", A, Zone::Battlefield),
            ("Ponder", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Grizzly Bears", A, Zone::Library),
            ("Unsummon", A, Zone::Library),
        ],
    );
    let mut pilot = continuations_v5(A);
    let expected = cast_named(&pending(&game), A, "Ponder");
    assert_eq!(
        game.submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap()
            .0,
        expected
    );
    let observed = advance_to(&mut game, |view| {
        selection_is_pending(view, "selection_cards")
    });
    let scoped = &observed.player(A).unwrap().known_library_top;
    assert_eq!(scoped.len(), 3);
    let forest = scoped
        .iter()
        .find(|card| card.name.as_deref() == Some("Forest"))
        .unwrap()
        .reference;
    let opponent = game.observe(Viewer::Seat(B)).unwrap();
    assert!(
        opponent.decision.is_none() && opponent.player(A).unwrap().known_library_top.is_empty()
    );
    let reorder = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    assert_eq!(reorder.selection.choices[0].values.len(), 3);
    assert_eq!(
        reorder.selection.choices[0].values[0],
        ChoiceValue::Target {
            target: Target::Object { object: forest },
        }
    );
    let _ = advance_to(&mut game, |view| {
        selection_is_pending(view, "optional_effect")
    });
    let shuffle = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    assert_eq!(
        shuffle.selection.choices[0].values,
        [ChoiceValue::Option {
            id: "decline".into()
        }]
    );
    assert_eq!(
        game.observe(Viewer::Seat(A))
            .unwrap()
            .player(A)
            .unwrap()
            .hand[0]
            .name
            .as_deref(),
        Some("Forest")
    );
}

#[test]
#[ignore = "requires the frozen V5 native catalog in NP_NATIVE_GAME_PACK_V5"]
fn v5_uses_ordered_search_roles_and_actual_hand_discard_cardinality() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V5",
        &[
            ("Forest", A, Zone::Battlefield),
            ("Forest", A, Zone::Battlefield),
            ("Forest", A, Zone::Battlefield),
            ("Cultivate", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Island", A, Zone::Library),
            ("Mountain", A, Zone::Library),
        ],
    );
    let mut pilot = continuations_v5(A);
    let cast = cast_named(&pending(&game), A, "Cultivate");
    assert_eq!(
        game.submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap()
            .0,
        cast
    );
    let _ = advance_to(&mut game, |view| {
        selection_is_pending(view, "selection_cards")
    });
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let answer = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    assert_eq!(answer.selection.choices[0].values.len(), 2);
    assert_ne!(
        answer.selection.choices[0].values[0],
        answer.selection.choices[0].values[1]
    );
    let own = game.observe(Viewer::Seat(A)).unwrap();
    let owner = own.player(A).unwrap();
    assert_eq!(owner.battlefield.len(), 4);
    assert!(
        owner
            .battlefield
            .iter()
            .any(|card| card.tapped && card.name.as_deref().is_some_and(|name| name != "Forest"))
    );
    assert_eq!(owner.hand_count, 1);

    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V5",
        &[
            ("Mountain", A, Zone::Battlefield),
            ("Faithless Looting", A, Zone::Hand),
            ("Forest", A, Zone::Hand),
            ("Island", A, Zone::Hand),
            ("Grizzly Bears", A, Zone::Hand),
            ("Forest", A, Zone::Library),
            ("Hill Giant", A, Zone::Library),
        ],
    );
    let mut pilot = continuations_v5(A);
    let initial = pending(&game);
    let (land, _) = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap();
    let actual_offer = initial
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .find(|offer| offer.id == land.offer_id)
        .unwrap();
    let Action::PlayLand { source } = actual_offer.action else {
        panic!("the pilot should spend its available land play before casting");
    };
    assert!(initial.player(A).unwrap().hand.iter().any(|card| {
        card.reference == source
            && card
                .card_types
                .contains(&_np_rules_native::game::artifacts::CardType::Land)
    }));
    let after_land = pending(&game);
    assert_eq!(after_land.viewer, Viewer::Seat(A));
    assert_eq!(after_land.player(A).unwrap().battlefield.len(), 2);
    assert_eq!(after_land.player(A).unwrap().hand_count, 3);
    let cast = cast_named(&after_land, A, "Faithless Looting");
    assert_eq!(
        game.submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap()
            .0,
        cast
    );
    let discard = advance_to(&mut game, |view| {
        selection_is_pending(view, "selection_cards")
    });
    assert_eq!(discard.viewer, Viewer::Seat(A));
    let slot = discard
        .decision
        .as_ref()
        .unwrap()
        .offers
        .iter()
        .flat_map(|offer| &offer.choices)
        .find(|slot| slot.id == "selection_cards")
        .unwrap();
    assert_eq!((slot.min, slot.max), (2, 2));
    let eligible_lands: Vec<_> = slot
        .options
        .iter()
        .filter(|value| {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = value
            else {
                return false;
            };
            discard.player(A).unwrap().hand.iter().any(|card| {
                card.reference == *object
                    && card
                        .card_types
                        .contains(&_np_rules_native::game::artifacts::CardType::Land)
            })
        })
        .collect();
    assert_eq!(eligible_lands.len(), 2);
    let answer = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    let chosen = &answer.selection.choices[0].values;
    assert_eq!(chosen.len(), 2);
    assert_ne!(chosen[0], chosen[1]);
    assert!(chosen.iter().all(|value| eligible_lands.contains(&value)));
}

#[test]
#[ignore = "requires the exact registered V5 Constructed control"]
fn cli_registered_constructed_keeps_the_pinned_sixty_card_private_setup() {
    use _np_rules_native::game::{
        artifacts::RegistrationScope,
        state::{GameFormat, Snapshot},
    };
    let pack = std::env::var_os("NP_NATIVE_CONSTRUCTED_PACK_V5")
        .expect("set the approved real Constructed registrations");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(&pack).unwrap()).unwrap());
    let registrations: Vec<_> = catalog
        .registered_decks()
        .iter()
        .filter(|deck| deck.scope == RegistrationScope::ConstructedPrivate)
        .collect();
    let [first, second] = registrations.as_slice() else {
        panic!("the actual approved control must carry exactly two registrations");
    };
    let output = std::env::temp_dir().join(format!(
        "np-registered-{}-{}.json",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos(),
    ));
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args(["checkpoint", "--artifact"])
        .arg(&pack)
        .args([
            "--format",
            "constructed",
            "--registration",
            &first.id,
            "--registration",
            &second.id,
            "--review-profile",
            "commander_review",
            "--output",
        ])
        .arg(&output)
        .output()
        .unwrap();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stdout)
    );
    let saved = std::fs::read(&output).unwrap();
    std::fs::remove_file(&output).unwrap();
    let snapshot: Snapshot = serde_json::from_slice(&saved).unwrap();
    assert_eq!(snapshot.state().config().format, GameFormat::Constructed);
    assert_eq!(snapshot.state().config().starting_life, 20);
    let game = Game::restore(catalog, snapshot).unwrap();
    let view = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(view.players.len(), 2);
    for player in view.players {
        assert_eq!(player.life, 20);
        assert_eq!(player.library_count + player.hand_count, 60);
        assert!(player.command.is_empty());
    }
}

#[test]
#[ignore = "requires the verified whole V5 Powder companion fixture"]
fn v5_only_pays_kicked_entry_for_a_visible_early_attack_benefit() {
    for useful_attack in [false, true] {
        let mut cards = vec![
            ("Mountain", A, Zone::Battlefield),
            ("Mountain", A, Zone::Battlefield),
            ("Goblin Bushwhacker", A, Zone::Hand),
            ("Mountain", B, Zone::Battlefield),
        ];
        if useful_attack {
            cards.push(("Raging Goblin", A, Zone::Battlefield));
        }
        let mut game = fixture_game("NP_NATIVE_GAME_PACK_V5", &cards);
        let expected = cast_named(&pending(&game), A, "Goblin Bushwhacker");
        let (cast, _) = game
            .submit_pilot_with_command(A, &mut continuations_v5(A))
            .unwrap()
            .unwrap();
        assert_eq!(cast.offer_id, expected.offer_id);
        let paid = cast.selection.choices.iter().any(|input| {
            input.slot == "kicker" && input.values == [ChoiceValue::Option { id: "pay".into() }]
        });
        assert_eq!(paid, useful_attack);
        let resolved = advance_to(&mut game, |view| view.stack.is_empty());
        let battlefield = &resolved.player(A).unwrap().battlefield;
        assert!(
            battlefield
                .iter()
                .any(|card| card.name.as_deref() == Some("Goblin Bushwhacker"))
        );
        if useful_attack {
            let attacker = battlefield
                .iter()
                .find(|card| card.name.as_deref() == Some("Raging Goblin"))
                .unwrap();
            assert_eq!(attacker.power, Some(2));
        }
    }
}

fn combinations_v6(seat: SeatId) -> Policy {
    Policy::with_version(seat, 17, PolicyVersion::V6)
}

#[test]
#[ignore = "requires the real V6 Arc Lightning fixture in NP_NATIVE_GAME_PACK_V6"]
fn v6_pilot_commits_one_exact_ordered_damage_division() {
    let mut game = fixture_game(
        "NP_NATIVE_GAME_PACK_V6",
        &[
            ("Mountain", A, Zone::Battlefield),
            ("Mountain", A, Zone::Battlefield),
            ("Mountain", A, Zone::Battlefield),
            ("Arc Lightning", A, Zone::Hand),
            ("Grizzly Bears", B, Zone::Battlefield),
            ("Raging Goblin", B, Zone::Battlefield),
        ],
    );
    let start = pending(&game);
    let expected = cast_named(&start, A, "Arc Lightning");
    let (cast, _) = game
        .submit_pilot_with_command(A, &mut combinations_v6(A))
        .unwrap()
        .unwrap();
    assert_eq!(cast.offer_id, expected.offer_id);
    let selections = &cast.selection.choices;
    let group = selections
        .iter()
        .find(|input| input.slot == "target_group_0")
        .unwrap();
    assert_eq!(group.values.len(), 2);
    assert_ne!(group.values[0], group.values[1]);
    let shares: Vec<_> = selections
        .iter()
        .filter(|input| input.slot.starts_with("share_0_"))
        .map(|input| {
            let [ChoiceValue::Number { value }] = input.values.as_slice() else {
                panic!("expected exact positive share")
            };
            *value
        })
        .collect();
    assert_eq!(shares.len(), 2);
    assert!(shares.contains(&1) && shares.contains(&2));
    let resolved = advance_to(&mut game, |view| view.stack.is_empty());
    assert!(resolved.player(B).unwrap().battlefield.is_empty());
}

#[test]
#[ignore = "requires the real V6 Comet Storm fixture in NP_NATIVE_GAME_PACK_V6"]
fn v6_pilot_binds_x_and_paid_kicker_to_both_genuine_targets() {
    let mut cards = vec![("Mountain", A, Zone::Battlefield); 5];
    cards.extend([
        ("Comet Storm", A, Zone::Hand),
        ("Grizzly Bears", B, Zone::Battlefield),
        ("Raging Goblin", B, Zone::Battlefield),
    ]);
    let mut game = fixture_game("NP_NATIVE_GAME_PACK_V6", &cards);
    let start = pending(&game);
    let expected = cast_named(&start, A, "Comet Storm");
    let (cast, _) = game
        .submit_pilot_with_command(A, &mut combinations_v6(A))
        .unwrap()
        .unwrap();
    assert_eq!(cast.offer_id, expected.offer_id);
    assert!(
        cast.selection
            .choices
            .iter()
            .any(|input| input.slot == "x" && input.values == [ChoiceValue::Number { value: 2 }])
    );
    assert!(
        cast.selection
            .choices
            .iter()
            .any(|input| input.slot.starts_with("addon_")
                && input.values == [ChoiceValue::Number { value: 1 }])
    );
    let group = cast
        .selection
        .choices
        .iter()
        .find(|input| input.slot == "target_group_0")
        .unwrap();
    assert_eq!(group.values.len(), 2);
    assert_ne!(group.values[0], group.values[1]);
    let resolved = advance_to(&mut game, |view| view.stack.is_empty());
    assert!(resolved.player(B).unwrap().battlefield.is_empty());
}

#[test]
#[ignore = "requires the exact V6 pack with all four ordered original Commander registrations"]
fn registered_commander_cli_retains_actual_stock_role_order_and_opening_seats() {
    use _np_rules_native::game::artifacts::{RegistrationRole, RegistrationScope};
    use _np_rules_native::game::state::Snapshot;
    use std::collections::BTreeSet;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("set exact ordered V6 pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(&path).unwrap()).unwrap());
    let seat_labels = ["A", "B", "C", "D"];
    let names = [
        "The Runebinder",
        "The Wild Stampede",
        "The Cinder Choir",
        "The Living Tide",
    ];
    let registrations: Vec<_> = names
        .iter()
        .map(|name| {
            catalog
                .registered_decks()
                .iter()
                .find(|deck| deck.scope == RegistrationScope::Commander && deck.name == *name)
                .expect("exact authored stock registration")
        })
        .collect();

    for (format, seats, seed) in [("duel", 2, "6173001"), ("pod", 4, "6173002")] {
        let output = std::env::temp_dir().join(format!(
            "np-registered-commander-{}-{format}-{}.json",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
        ));
        let mut spawn = Command::new(env!("CARGO_BIN_EXE_np_native"));
        spawn
            .args(["checkpoint", "--artifact"])
            .arg(&path)
            .args([
                "--format",
                format,
                "--seed",
                seed,
                "--first",
                "0",
                "--life",
                "40",
                "--review-profile",
                "commander_review",
                "--output",
            ])
            .arg(&output);
        for (deck, label) in registrations[..seats].iter().zip(&seat_labels[..seats]) {
            spawn.args(["--registration", deck.id.as_str(), "--label", label]);
        }
        let result = spawn.output().unwrap();
        assert!(
            result.status.success(),
            "{}",
            String::from_utf8_lossy(&result.stdout)
        );
        let payload = std::fs::read(&output).unwrap();
        std::fs::remove_file(&output).unwrap();
        let value: serde_json::Value = serde_json::from_slice(&payload).unwrap();
        let cards = match &value["state"]["cards"] {
            serde_json::Value::Object(rows) => rows.values().collect::<Vec<_>>(),
            serde_json::Value::Array(rows) => rows.iter().collect::<Vec<_>>(),
            _ => panic!("canonical snapshot did not include physical registrations"),
        };
        assert_eq!(cards.len(), 100 * seats);
        let snapshot: Snapshot = serde_json::from_slice(&payload).unwrap();
        let game = Game::restore(catalog.clone(), snapshot).unwrap();
        let view = game.observe(Viewer::Spectator).unwrap();
        assert_eq!(view.players.len(), seats);
        assert_eq!(view.turn.active, A);
        for (index, (deck, label)) in registrations[..seats]
            .iter()
            .zip(&seat_labels[..seats])
            .enumerate()
        {
            assert_eq!(view.players[index].label, *label);
            assert_eq!(view.players[index].life, 40);
            assert_eq!(
                game.trusted_state().registration_id(SeatId(index as u16)),
                Some(deck.id.as_str())
            );
            let own: Vec<_> = cards
                .iter()
                .filter(|card| card["owner"].as_u64() == Some(index as u64))
                .collect();
            assert_eq!(own.len(), 100);
            let mut copies = BTreeSet::new();
            for card in own {
                let slot = card["registered_copy"]["slot"].as_u64().unwrap() as usize;
                let copy = card["registered_copy"]["copy"].as_u64().unwrap();
                let entry = &deck.entries[slot];
                assert_eq!(usize::from(entry.slot), slot);
                assert!(copy < u64::from(entry.quantity));
                assert!(copies.insert((slot, copy)));
                assert_eq!(card["definition"], entry.card);
                assert!(!card["physical"].is_null());
                match entry.role {
                    RegistrationRole::Commander { ordinal } => {
                        assert_eq!(ordinal, 0);
                        assert_eq!(slot + 1, deck.entries.len());
                        assert_eq!(copy, 0);
                        assert_eq!(card["zone"], "command");
                        assert!(!card["commander"].is_null());
                    }
                    RegistrationRole::Main => {
                        assert!(matches!(card["zone"].as_str(), Some("hand" | "library")));
                        assert!(card["commander"].is_null());
                    }
                }
            }
            assert_eq!(copies.len(), 100);
        }
    }
}

mod autonomous_commander_smoke {
    use std::collections::{BTreeMap, BTreeSet};
    use std::fmt::Write as _;
    use std::sync::Arc;

    use _np_rules_native::game::{
        Catalog, Game,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationCost, ActivationRequirements,
            ActivationResult, ActivationSpec, ActivationTiming, CapabilityProfile, CardDefinition,
            CardProvenance, CardType, ManaColor, ManaCost, ManaOutput,
        },
        state::{DeckSetup, GameConfig, PlayerSetup, SeatId, Snapshot},
        view::Observation,
        wire::{Command as GameCommand, Viewer},
    };
    use np_ai::policy::{ExpectedPolicy, Policy, PolicyVersion};
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};

    const PLAINS_ID: &str = "10000000-0000-4000-8000-000000000001";
    const ISLAND_ID: &str = "10000000-0000-4000-8000-000000000002";
    const MOUNTAIN_ID: &str = "10000000-0000-4000-8000-000000000003";
    const FOREST_ID: &str = "10000000-0000-4000-8000-000000000004";

    const CREATURES_PER_DECK: usize = 39;
    const LANDS_PER_DECK: usize = 60;

    fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                bytes.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, value)) in fields.into_iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    serde_json::to_writer(&mut *bytes, key).expect("encode key");
                    bytes.push(b':');
                    write_canonical(value, bytes);
                }
                bytes.push(b'}');
            }
            Value::Array(values) => {
                bytes.push(b'[');
                for (index, value) in values.iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    write_canonical(value, bytes);
                }
                bytes.push(b']');
            }
            _ => serde_json::to_writer(bytes, value).expect("encode scalar"),
        }
    }

    fn sha256_hex(bytes: &[u8]) -> String {
        let mut hex = String::with_capacity(64);
        for byte in digest(&SHA256, bytes).as_ref() {
            write!(hex, "{byte:02x}").expect("format digest");
        }
        hex
    }

    fn canonical_sha256(value: &Value) -> String {
        let mut bytes = Vec::new();
        write_canonical(value, &mut bytes);
        sha256_hex(&bytes)
    }

    fn canonical_snapshot_hash(game: &Game) -> String {
        let value = serde_json::to_value(game.snapshot()).expect("serialize snapshot");
        canonical_sha256(&value)
    }

    fn card_id(group: u8, index: usize) -> String {
        format!("20000000-0000-4000-80{group:02x}-{index:012x}")
    }

    fn provenance() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        }
    }

    fn basic_land(id: &str, name: &str, subtype: &str, color: ManaColor) -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![subtype.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: _np_rules_native::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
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
            }],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn creature_card(
        id: String,
        name: String,
        color: ManaColor,
        legendary: bool,
        generic: u16,
        power: i32,
        toughness: i32,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.clone(),
            name,
            card_types: vec![CardType::Creature],
            legendary,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["soldier".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords: Vec::new(),
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost { generic, colored }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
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
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    struct SmokeFixture {
        catalog: Arc<Catalog>,
        players: Vec<PlayerSetup>,
    }

    fn build_commander_fixture(seats: usize) -> SmokeFixture {
        assert!((2..=4).contains(&seats));
        let specs = [
            ("A", PLAINS_ID, "Plains", "plains", ManaColor::White, 1u8),
            ("B", ISLAND_ID, "Island", "island", ManaColor::Blue, 2u8),
            (
                "C",
                MOUNTAIN_ID,
                "Mountain",
                "mountain",
                ManaColor::Red,
                3u8,
            ),
            ("D", FOREST_ID, "Forest", "forest", ManaColor::Green, 4u8),
        ];
        let mut cards = Vec::new();
        let mut players = Vec::new();
        for &(label, land_id, land_name, subtype, color, group) in &specs[..seats] {
            cards.push(basic_land(land_id, land_name, subtype, color));
            let commander_id = card_id(group, 0);
            cards.push(creature_card(
                commander_id.clone(),
                format!("Commander {label}"),
                color,
                true,
                1,
                2,
                2,
            ));
            let mut library = Vec::with_capacity(CREATURES_PER_DECK + LANDS_PER_DECK);
            for index in 1..=CREATURES_PER_DECK {
                let id = card_id(group, index);
                let generic = (index % 4) as u16;
                let power = 1 + (index % 4) as i32;
                let toughness = 1 + ((index + 1) % 4) as i32;
                cards.push(creature_card(
                    id.clone(),
                    format!("Troop {label}-{index}"),
                    color,
                    false,
                    generic,
                    power,
                    toughness,
                ));
                library.push(id);
            }
            for _ in 0..LANDS_PER_DECK {
                library.push(land_id.to_owned());
            }
            assert_eq!(library.len(), 99);
            players.push(PlayerSetup {
                label: label.into(),
                library,
                commanders: vec![commander_id],
            });
        }
        let programs: Vec<(&str, &str)> = cards
            .iter()
            .map(|card| {
                (
                    card.id.as_str(),
                    card.source.card_program_fingerprint.as_str(),
                )
            })
            .collect();
        let profile_sha = canonical_sha256(&json!({
            "profile": CapabilityProfile::CommanderReview,
            "programs": programs,
        }));
        let mut pack = json!({
            "schema_version": 3,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v0-test-fixture",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": "0".repeat(64),
                "oracle_source_sha256": "0".repeat(64),
                "rulings_source_sha256": "0".repeat(64),
                "capability_registry_fingerprint": "0".repeat(64),
                "capability_evidence_fingerprint": "0".repeat(64),
                "authoring_inputs_sha256": "0".repeat(64),
                "producer_extension_sha256": "0".repeat(64),
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": profile_sha,
                },
            },
            "cards": cards,
            "decks": [],
            "token_definitions": [],
        });
        let fp = canonical_sha256(&pack);
        pack["fingerprint"] = json!(fp);
        let bytes = serde_json::to_vec(&pack).expect("serialize synthetic pack");
        let catalog = Arc::new(Catalog::from_json(&bytes).expect("admit synthetic v3 catalog"));
        SmokeFixture { catalog, players }
    }

    fn collect_json_strings(value: &Value, out: &mut BTreeSet<String>) {
        match value {
            Value::String(text) => {
                out.insert(text.clone());
            }
            Value::Array(items) => {
                for item in items {
                    collect_json_strings(item, out);
                }
            }
            Value::Object(map) => {
                for item in map.values() {
                    collect_json_strings(item, out);
                }
            }
            _ => {}
        }
    }

    fn all_visible_public_refs(view: &Observation) -> BTreeSet<String> {
        let mut refs = BTreeSet::new();
        for player in &view.players {
            for card in player
                .hand
                .iter()
                .chain(&player.known_library_top)
                .chain(&player.battlefield)
                .chain(&player.graveyard)
                .chain(&player.exile)
                .chain(&player.command)
            {
                refs.insert(card.public_ref.clone());
            }
        }
        refs
    }

    fn assert_no_hidden_info_leakage(game: &Game, seats: u16) {
        let owner_views: Vec<Observation> = (0..seats)
            .map(|seat| game.observe(Viewer::Seat(SeatId(seat))).expect("seat view"))
            .collect();
        let spectator = game.observe(Viewer::Spectator).expect("spectator view");
        assert!(spectator.decision.is_none(), "spectator received decision");
        assert!(
            spectator.library_advice().is_none(),
            "spectator received library advice"
        );
        let decision_owner = game.decision_owner();
        let state = game.trusted_state();

        for (seat_idx, other_view) in owner_views.iter().enumerate() {
            let other = SeatId(seat_idx as u16);
            if decision_owner != Some(other) {
                assert!(
                    other_view.decision.is_none(),
                    "non-actor seat {other:?} received decision"
                );
                assert!(
                    other_view.library_advice().is_none(),
                    "non-actor seat {other:?} received library advice"
                );
            }
        }

        let mut spectator_event_strings = BTreeSet::new();
        collect_json_strings(
            &serde_json::to_value(
                game.event_page(Viewer::Spectator, 0, 200, false, None)
                    .expect("spectator event page"),
            )
            .expect("serialize spectator events"),
            &mut spectator_event_strings,
        );
        collect_json_strings(
            &serde_json::to_value(
                game.trace_page(Viewer::Spectator, 0, 200, false, None)
                    .expect("spectator trace page"),
            )
            .expect("serialize spectator traces"),
            &mut spectator_event_strings,
        );
        let spectator_refs = all_visible_public_refs(&spectator);

        for owner_idx in 0..usize::from(seats) {
            let owner = SeatId(owner_idx as u16);
            let owner_player = owner_views[owner_idx].player(owner).expect("owner player");
            assert_eq!(
                spectator.player(owner).expect("spectator owner").hand_count,
                owner_player.hand.len()
            );

            let private_cards: Vec<_> = owner_player
                .hand
                .iter()
                .chain(&owner_player.known_library_top)
                .collect();

            for viewer_idx in 0..usize::from(seats) {
                if viewer_idx == owner_idx {
                    continue;
                }
                let viewer = SeatId(viewer_idx as u16);
                let viewer_view = &owner_views[viewer_idx];
                assert_eq!(
                    viewer_view.player(owner).expect("viewer owner").hand_count,
                    owner_player.hand.len()
                );
                let viewer_refs = all_visible_public_refs(viewer_view);
                let mut viewer_event_strings = BTreeSet::new();
                collect_json_strings(
                    &serde_json::to_value(
                        game.event_page(Viewer::Seat(viewer), 0, 200, false, None)
                            .expect("viewer event page"),
                    )
                    .expect("serialize viewer events"),
                    &mut viewer_event_strings,
                );
                collect_json_strings(
                    &serde_json::to_value(
                        game.trace_page(Viewer::Seat(viewer), 0, 200, false, None)
                            .expect("viewer trace page"),
                    )
                    .expect("serialize viewer traces"),
                    &mut viewer_event_strings,
                );
                let mut viewer_decision_strings = BTreeSet::new();
                if let Some(dec) = &viewer_view.decision {
                    collect_json_strings(
                        &serde_json::to_value(dec).expect("serialize decision"),
                        &mut viewer_decision_strings,
                    );
                }

                for card in &private_cards {
                    let stored = state.card(card.reference.id).expect("stored card");
                    if stored.known_to.contains(&viewer) || stored.revealed_to.contains(&viewer) {
                        continue;
                    }
                    assert!(
                        viewer_view.visible_card(card.reference).is_none(),
                        "seat {viewer:?} saw private card {:?} owned by {owner:?}",
                        card.reference
                    );
                    assert!(
                        !viewer_refs.contains(&card.public_ref),
                        "seat {viewer:?} saw private public_ref {} owned by {owner:?}",
                        card.public_ref
                    );
                    assert!(
                        !viewer_event_strings.contains(&card.public_ref),
                        "seat {viewer:?} event/trace page leaked {} owned by {owner:?}",
                        card.public_ref
                    );
                    assert!(
                        !viewer_decision_strings.contains(&card.public_ref),
                        "seat {viewer:?} decision leaked {} owned by {owner:?}",
                        card.public_ref
                    );
                }
            }

            for card in &private_cards {
                let stored = state.card(card.reference.id).expect("stored card");
                if !stored.revealed_to.is_empty() {
                    continue;
                }
                assert!(
                    spectator.visible_card(card.reference).is_none(),
                    "spectator saw private card {:?} owned by {owner:?}",
                    card.reference
                );
                assert!(
                    !spectator_refs.contains(&card.public_ref),
                    "spectator saw private public_ref {} owned by {owner:?}",
                    card.public_ref
                );
                assert!(
                    !spectator_event_strings.contains(&card.public_ref),
                    "spectator event/trace page leaked {} owned by {owner:?}",
                    card.public_ref
                );
            }
        }
    }

    fn run_autonomous_commander_game(seats: u16, seed: u64, max_steps: usize) {
        let fixture = build_commander_fixture(usize::from(seats));
        let catalog = fixture.catalog;
        let setup = DeckSetup {
            game_id: format!("autonomous-smoke-{seats}p-{seed}"),
            players: fixture.players,
            seed,
            first_player: SeatId(0),
            config: GameConfig::default(),
        };
        let mut live = Game::create(Arc::clone(&catalog), setup).expect("create commander game");
        let start_snapshot = serde_json::to_vec(&live.snapshot()).expect("encode start snapshot");
        let version = PolicyVersion::V1_1;
        let config_epoch = 41u64;
        let mut policies: Vec<Policy> = (0..seats)
            .map(|seat| Policy::with_version(SeatId(seat), seed, version))
            .collect();

        let midpoint = max_steps / 2;
        let mut accepted_commands: Vec<GameCommand> = Vec::new();
        let mut expected_revisions: Vec<u64> = Vec::new();
        let mut event_counts_by_step: Vec<usize> = Vec::new();
        let mut mid_snapshot: Option<Vec<u8>> = None;
        let mut mid_policy_bytes: Option<Vec<Vec<u8>>> = None;
        let mut mid_command_index: usize = 0;
        let mut mid_turn: u64 = 0;
        let mut saw_land_or_cast_or_combat = BTreeMap::<&'static str, usize>::new();

        assert_no_hidden_info_leakage(&live, seats);

        for step in 0..max_steps {
            if live.is_over() {
                break;
            }
            if step == midpoint {
                let saved = serde_json::to_vec(&live.snapshot()).expect("save mid-game snapshot");
                let saved_policies: Vec<Vec<u8>> = policies
                    .iter()
                    .map(|policy| {
                        serde_json::to_vec(&policy.checkpoint(config_epoch))
                            .expect("encode policy checkpoint")
                    })
                    .collect();
                mid_turn = live.trusted_state().turn_sequence();
                mid_command_index = accepted_commands.len();
                mid_snapshot = Some(saved);
                mid_policy_bytes = Some(saved_policies);
            }
            let owner = live.decision_owner().expect("pending decision owner");
            let (cmd, transition) = live
                .submit_pilot_with_command(owner, &mut policies[usize::from(owner.0)])
                .expect("pilot submit succeeds")
                .expect("pilot produces command for owner");
            for event in &transition.events {
                let tag = match &event.kind {
                    _np_rules_native::game::events::EventKind::LandPlayed { .. } => Some("land"),
                    _np_rules_native::game::events::EventKind::SpellCast { .. } => Some("cast"),
                    _np_rules_native::game::events::EventKind::Combat(_) => Some("combat"),
                    _ => None,
                };
                if let Some(tag) = tag {
                    *saw_land_or_cast_or_combat.entry(tag).or_default() += 1;
                }
            }
            accepted_commands.push(cmd);
            expected_revisions.push(transition.revision);
            event_counts_by_step.push(transition.events.len());
            assert_no_hidden_info_leakage(&live, seats);
        }

        let live_hash = canonical_snapshot_hash(&live);
        assert!(
            !accepted_commands.is_empty(),
            "autonomous game produced no commands"
        );
        assert!(
            live.trusted_state().turn_sequence() >= 2,
            "expected autonomous game to advance past turn 1 (reached turn {})",
            live.trusted_state().turn_sequence()
        );
        assert!(
            saw_land_or_cast_or_combat.get("land").copied().unwrap_or(0) > 0,
            "expected autonomous game to play at least one land"
        );
        assert!(
            saw_land_or_cast_or_combat.get("cast").copied().unwrap_or(0) > 0,
            "expected autonomous game to cast at least one spell"
        );

        // 1. Full replay from start matches live snapshot hash and revisions.
        let mut full_replay = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<Snapshot>(&start_snapshot).expect("decode start snapshot"),
        )
        .expect("restore start snapshot");
        for (idx, cmd) in accepted_commands.iter().enumerate() {
            let transition = full_replay.submit(cmd).expect("replay command from start");
            assert_eq!(transition.revision, expected_revisions[idx]);
            assert_eq!(transition.events.len(), event_counts_by_step[idx]);
        }
        assert_eq!(
            canonical_snapshot_hash(&full_replay),
            live_hash,
            "full replay hash diverged from live game ({seats}p)"
        );

        // 2. Mid-game save/reopen replay matches live snapshot hash.
        let mid_bytes = mid_snapshot.expect("mid-game checkpoint captured");
        let mut mid_replay = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<Snapshot>(&mid_bytes).expect("decode mid snapshot"),
        )
        .expect("restore mid snapshot");
        assert_no_hidden_info_leakage(&mid_replay, seats);
        for (offset, cmd) in accepted_commands[mid_command_index..].iter().enumerate() {
            let idx = mid_command_index + offset;
            let transition = mid_replay
                .submit(cmd)
                .expect("replay command from mid-game");
            assert_eq!(transition.revision, expected_revisions[idx]);
            assert_eq!(transition.events.len(), event_counts_by_step[idx]);
        }
        assert_eq!(
            canonical_snapshot_hash(&mid_replay),
            live_hash,
            "mid-game save/reopen replay hash diverged from live game ({seats}p)"
        );

        // 3. Autonomous policy resume from mid-game checkpoints matches live game identically.
        let saved_policy_bytes = mid_policy_bytes.expect("mid-game policy checkpoints captured");
        let mut reopened_game = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<Snapshot>(&mid_bytes).expect("decode mid snapshot again"),
        )
        .expect("reopen mid snapshot for autonomous resume");
        let mut reopened_policies: Vec<Policy> = saved_policy_bytes
            .iter()
            .enumerate()
            .map(|(seat, bytes)| {
                Policy::restore(
                    serde_json::from_slice(bytes).expect("decode policy checkpoint"),
                    ExpectedPolicy {
                        seat: SeatId(seat as u16),
                        preset: version,
                        config_epoch,
                    },
                    mid_turn,
                )
                .expect("restore policy checkpoint")
            })
            .collect();
        let remaining_steps = accepted_commands.len() - mid_command_index;
        for step_offset in 0..remaining_steps {
            let owner = reopened_game.decision_owner().expect("reopened owner");
            let (cmd, transition) = reopened_game
                .submit_pilot_with_command(owner, &mut reopened_policies[usize::from(owner.0)])
                .expect("reopened pilot submit")
                .expect("reopened pilot command");
            let idx = mid_command_index + step_offset;
            assert_eq!(cmd, accepted_commands[idx]);
            assert_eq!(transition.revision, expected_revisions[idx]);
        }
        assert_eq!(
            canonical_snapshot_hash(&reopened_game),
            live_hash,
            "autonomous policy resume hash diverged from live game ({seats}p)"
        );
    }

    #[test]
    fn autonomous_duel_commander_smoke_save_reopen_replay_and_privacy() {
        run_autonomous_commander_game(2, 20261230, 120);
    }

    #[test]
    fn autonomous_four_player_commander_smoke_save_reopen_replay_and_privacy() {
        run_autonomous_commander_game(4, 20261231, 200);
    }

    #[test]
    fn v6_sweep2_attack_tax_default_empty_and_serde_roundtrip() {
        use _np_rules_native::game::combat::restrictions::{
            AttackTaxQuote, AttackTaxScope, AttackTaxSource, calculate_attack_tax,
            can_afford_attack_tax, ghostly_prison_tax,
        };

        assert_eq!(calculate_attack_tax(&[], &[]), AttackTaxQuote::default());
        assert!(can_afford_attack_tax(&[], &[], 0));

        let prison = ghostly_prison_tax(SeatId(1));
        assert_eq!(prison.scope, AttackTaxScope::PlayerOnly);
        let decoded: AttackTaxSource =
            serde_json::from_value(serde_json::to_value(prison).unwrap()).unwrap();
        assert_eq!(decoded, prison);
    }
}

mod b03_runtime_integration {
    use std::fmt::Write as _;
    use std::sync::Arc;

    use _np_rules_native::game::{
        Catalog, Game,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost,
            ActivationRequirements, ActivationResult, ActivationSpec, ActivationTiming,
            CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, ManaOutput, Operation,
            TokenDefinition, instruction::TokenCleanup,
        },
        events::EventKind,
        scheduler::{SchedulerEvent, Step},
        state::{
            Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef, SeatId,
            Snapshot, Zone,
        },
        view::Observation,
        wire::{
            Action, ChoiceInput, ChoiceValue, Command as GameCommand, Selection, Transition, Viewer,
        },
    };
    use np_ai::policy::{Policy, PolicyVersion};
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};

    const PLAINS_ID: &str = "30000000-0000-4000-8000-000000000001";
    const ISLAND_ID: &str = "30000000-0000-4000-8000-000000000002";
    const MOUNTAIN_ID: &str = "30000000-0000-4000-8000-000000000003";
    const FOREST_ID: &str = "30000000-0000-4000-8000-000000000004";

    const SAC_END_SPELL_ID: &str = "30000000-0000-4000-8000-000000000011";
    const EXILE_END_SPELL_ID: &str = "30000000-0000-4000-8000-000000000012";
    const SAC_EOC_SPELL_ID: &str = "30000000-0000-4000-8000-000000000013";
    const EXILE_EOC_SPELL_ID: &str = "30000000-0000-4000-8000-000000000014";

    const TROOP_A_ID: &str = "30000000-0000-4000-8000-000000000021";
    const GUARD_C_ID: &str = "30000000-0000-4000-8000-000000000023";
    const GUARD_D_ID: &str = "30000000-0000-4000-8000-000000000024";

    fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                bytes.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, value)) in fields.into_iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    serde_json::to_writer(&mut *bytes, key).expect("encode key");
                    bytes.push(b':');
                    write_canonical(value, bytes);
                }
                bytes.push(b'}');
            }
            Value::Array(values) => {
                bytes.push(b'[');
                for (index, value) in values.iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    write_canonical(value, bytes);
                }
                bytes.push(b']');
            }
            _ => serde_json::to_writer(bytes, value).expect("encode scalar"),
        }
    }

    fn sha256_hex(bytes: &[u8]) -> String {
        let mut hex = String::with_capacity(64);
        for byte in digest(&SHA256, bytes).as_ref() {
            write!(hex, "{byte:02x}").expect("format digest");
        }
        hex
    }

    fn canonical_sha256(value: &Value, omitted_field: Option<&str>) -> String {
        let mut payload = value.clone();
        if let (Some(field), Some(map)) = (omitted_field, payload.as_object_mut()) {
            map.remove(field);
        }
        let mut bytes = Vec::new();
        write_canonical(&payload, &mut bytes);
        sha256_hex(&bytes)
    }

    fn canonical_snapshot_hash(game: &Game) -> String {
        let value = serde_json::to_value(game.snapshot()).expect("serialize snapshot");
        canonical_sha256(&value, None)
    }

    fn provenance() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        }
    }

    fn basic_land(id: &str, name: &str, subtype: &str, color: ManaColor) -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![subtype.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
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
            }],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn creature_def(
        id: &str,
        name: &str,
        color: ManaColor,
        generic: u16,
        power: i32,
        toughness: i32,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["soldier".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords: Vec::new(),
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost { generic, colored }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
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
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn token_cleanup_spell(
        id: &str,
        name: &str,
        cleanup: TokenCleanup,
    ) -> (CardDefinition, TokenDefinition) {
        let ability_id = format!("{id}:spell");
        let token_id = format!("token:{ability_id}:0");
        let mut colored = [0u16; 6];
        colored[ManaColor::White.index()] = 1;
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored,
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: ability_id.clone(),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::CreateToken {
                    token: token_id.clone(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: Some(cleanup),
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            saga_final_chapter: None,
        };
        let token = TokenDefinition {
            id: token_id,
            parent_card: id.into(),
            parent_ability: ability_id,
            instruction_path: None,
            definition_sha256: String::new(),
            name: format!("{name} Token"),
            card_types: vec![CardType::Creature],
            subtypes: vec!["soldier".into()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        (card, token)
    }

    fn build_v6_catalog(cards: &[CardDefinition], tokens: &[TokenDefinition]) -> Arc<Catalog> {
        let pin = "0".repeat(64);
        let mut signed_tokens = Vec::with_capacity(tokens.len());
        for token in tokens {
            let mut val = serde_json::to_value(token).expect("serialize token definition");
            if token.definition_sha256.is_empty() {
                val["definition_sha256"] = canonical_sha256(&val, Some("definition_sha256")).into();
            }
            signed_tokens.push(val);
        }
        let raw_cards: Vec<Value> = cards
            .iter()
            .map(|card| serde_json::to_value(card).expect("serialize card definition"))
            .collect();
        let programs: Vec<(&str, &str)> = cards
            .iter()
            .map(|card| {
                (
                    card.id.as_str(),
                    card.source.card_program_fingerprint.as_str(),
                )
            })
            .collect();
        let card_programs_sha256 = canonical_sha256(
            &json!({ "profile": "commander_review", "programs": programs }),
            None,
        );
        let mut card_slots = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(&raw_cards) {
            let raw_abilities = raw_card["abilities"].as_array().expect("abilities array");
            let mut slots = Vec::with_capacity(card.abilities.len());
            for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": canonical_sha256(raw_ability, None),
                    }
                }));
            }
            card_slots.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": pin,
                "implicit_permanent_spell": false,
                "slots": slots,
            }));
        }
        let mut source_slots = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": card_slots,
        });
        source_slots["receipt_sha256"] = canonical_sha256(&source_slots, None).into();
        let mut pack = json!({
            "schema_version": 6,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v6-test",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": pin,
                "oracle_source_sha256": pin,
                "rulings_source_sha256": pin,
                "capability_registry_fingerprint": pin,
                "capability_evidence_fingerprint": pin,
                "authoring_inputs_sha256": pin,
                "producer_extension_sha256": pin,
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256,
                },
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": signed_tokens,
            "source_slots": source_slots,
        });
        pack["fingerprint"] = canonical_sha256(&pack, None).into();
        let bytes = serde_json::to_vec(&pack).expect("serialize v6 pack");
        Arc::new(Catalog::from_json(&bytes).expect("admit synthetic v6 catalog"))
    }

    fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn pending(game: &Game) -> Observation {
        game.observe(Viewer::Seat(
            game.decision_owner().expect("current decision owner"),
        ))
        .expect("observe pending decision")
    }

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
        selection: Selection,
    ) -> Transition {
        let view = pending(game);
        let decision = view.decision.as_ref().expect("decision");
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .expect("matching offer");
        game.submit(&GameCommand {
            pilot: decision.actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection,
        })
        .expect("submit command")
    }

    fn pass_until(
        game: &mut Game,
        max_steps: usize,
        ready: impl Fn(&Observation) -> bool,
    ) -> (Observation, Vec<EventKind>) {
        let mut events = Vec::new();
        for _ in 0..max_steps {
            let view = pending(game);
            if ready(&view) {
                return (view, events);
            }
            let transition =
                submit_matching(game, |action| *action == Action::Pass, Selection::default());
            events.extend(transition.events.into_iter().map(|event| event.kind));
        }
        panic!("did not reach target state within {max_steps} passes");
    }

    fn end_cleanup_entries(game: &Game) -> Vec<Value> {
        let snap = serde_json::to_value(game.snapshot()).expect("serialize snapshot");
        snap["state"]["scheduler"]
            .get("end_cleanups")
            .and_then(|queue| queue.get("entries"))
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
    }

    fn find_battlefield_object(game: &Game, definition: &str, owner: SeatId) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|card| {
                card.definition == definition
                    && card.owner == owner
                    && card.zone == Zone::Battlefield
            })
            .expect("battlefield card")
            .reference()
    }

    fn find_hand_object(game: &Game, definition: &str, owner: SeatId) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|card| {
                card.definition == definition && card.owner == owner && card.zone == Zone::Hand
            })
            .expect("hand card")
            .reference()
    }

    fn live_tokens(game: &Game) -> Vec<ObjectRef> {
        game.trusted_state()
            .cards()
            .filter(|card| card.kind == ObjectKind::Token && card.zone == Zone::Battlefield)
            .map(|card| card.reference())
            .collect()
    }

    fn cast_token_spell_and_resolve(
        catalog: &Arc<Catalog>,
        players: Vec<FixturePlayer>,
        spell_id: &str,
    ) -> (Game, ObjectRef) {
        let seat_a = SeatId(0);
        let mut cards = vec![
            fixture_card(PLAINS_ID, seat_a, Zone::Battlefield),
            fixture_card(spell_id, seat_a, Zone::Hand),
        ];
        for seat in 0..players.len() {
            for _ in 0..6 {
                cards.push(fixture_card(PLAINS_ID, SeatId(seat as u16), Zone::Library));
            }
        }
        let mut game = Game::from_checked_fixture(
            Arc::clone(catalog),
            Fixture {
                game_id: format!("b03-token-cleanup-{spell_id}"),
                seed: 101,
                first_player: seat_a,
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .expect("create token cleanup fixture");
        let plains = find_battlefield_object(&game, PLAINS_ID, seat_a);
        let spell = find_hand_object(&game, spell_id, seat_a);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == plains),
            Selection::default(),
        );
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            Selection::default(),
        );
        pass_until(&mut game, 16, |view| view.stack.is_empty());
        let tokens = live_tokens(&game);
        assert_eq!(tokens.len(), 1, "expected exactly one live token created");
        (game, tokens[0])
    }

    #[test]
    fn live_token_cleanup_advances_moves_skips_control_change_and_retires_on_departure() {
        let plains = basic_land(PLAINS_ID, "Plains", "plains", ManaColor::White);
        let (sac_end, sac_end_tok) = token_cleanup_spell(
            SAC_END_SPELL_ID,
            "Sac End",
            TokenCleanup::SacrificeAtEndStep,
        );
        let (exile_end, exile_end_tok) = token_cleanup_spell(
            EXILE_END_SPELL_ID,
            "Exile End",
            TokenCleanup::ExileAtEndStep,
        );
        let (sac_eoc, sac_eoc_tok) = token_cleanup_spell(
            SAC_EOC_SPELL_ID,
            "Sac EOC",
            TokenCleanup::SacrificeAtEndOfCombat,
        );
        let (exile_eoc, exile_eoc_tok) = token_cleanup_spell(
            EXILE_EOC_SPELL_ID,
            "Exile EOC",
            TokenCleanup::ExileAtEndOfCombat,
        );
        let catalog = build_v6_catalog(
            &[plains, sac_end, exile_end, sac_eoc, exile_eoc],
            &[sac_end_tok, exile_end_tok, sac_eoc_tok, exile_eoc_tok],
        );
        let duel = || {
            vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
            ]
        };

        // 1. Live End-step and End-of-Combat Graveyard/Exile transitions.
        for (spell_id, expected_kind, target_step, expected_dest) in [
            (
                SAC_END_SPELL_ID,
                "token_sacrifice_at_end_step",
                Step::End,
                Zone::Graveyard,
            ),
            (
                EXILE_END_SPELL_ID,
                "token_exile_at_end_step",
                Step::End,
                Zone::Exile,
            ),
            (
                SAC_EOC_SPELL_ID,
                "token_sacrifice_at_end_of_combat",
                Step::EndCombat,
                Zone::Graveyard,
            ),
            (
                EXILE_EOC_SPELL_ID,
                "token_exile_at_end_of_combat",
                Step::EndCombat,
                Zone::Exile,
            ),
        ] {
            let (mut game, token) = cast_token_spell_and_resolve(&catalog, duel(), spell_id);
            let queued = end_cleanup_entries(&game);
            assert_eq!(queued.len(), 1);
            assert_eq!(queued[0]["kind"], expected_kind);
            assert_eq!(queued[0]["controller"], 0);
            assert_eq!(queued[0]["due_turn"], 1);
            let (_, events) = pass_until(&mut game, 40, |view| view.turn.step == target_step);
            assert!(
                events.iter().any(|kind| matches!(
                    kind,
                    EventKind::ZoneChanged {
                        from: Some(from),
                        origin: Zone::Battlefield,
                        destination,
                        ..
                    } if *from == token && *destination == expected_dest
                )),
                "expected {expected_kind} to move {token:?} to {expected_dest:?} at {target_step:?}"
            );
            assert!(end_cleanup_entries(&game).is_empty());
            assert!(live_tokens(&game).is_empty());
        }

        // 2. Controller-change skip on sacrifice cleanup.
        let (game_before_change, token) =
            cast_token_spell_and_resolve(&catalog, duel(), SAC_END_SPELL_ID);
        let mut snap_val = serde_json::to_value(game_before_change.snapshot()).unwrap();
        let token_key = token.id.0.to_string();
        let new_controller_turns = snap_val["state"]["players"][1]["turns_begun"].clone();
        snap_val["state"]["cards"][&token_key]["controller"] = json!(1);
        if snap_val["state"]["cards"][&token_key]
            .get("acquired_control_turn_count")
            .is_some()
        {
            snap_val["state"]["cards"][&token_key]["acquired_control_turn_count"] =
                new_controller_turns;
        }
        if let Some(bf0) = snap_val["state"]["players"][0]["zones"]["battlefield"].as_array_mut() {
            bf0.retain(|id| id.as_u64() != Some(token.id.0));
        }
        snap_val["state"]["players"][1]["zones"]
            .as_object_mut()
            .expect("seat 1 zones object")
            .entry("battlefield")
            .or_insert_with(|| json!([]))
            .as_array_mut()
            .expect("seat 1 battlefield array")
            .push(json!(token.id.0));
        let mut changed = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_value::<Snapshot>(snap_val).expect("decode modified snapshot"),
        )
        .expect("restore snapshot after controller change");
        let (_, events) = pass_until(&mut changed, 40, |view| view.turn.step == Step::End);
        assert!(end_cleanup_entries(&changed).is_empty());
        assert!(
            !events.iter().any(|kind| matches!(
                kind,
                EventKind::ZoneChanged {
                    from: Some(from),
                    origin: Zone::Battlefield,
                    ..
                } if *from == token
            )),
            "sacrifice cleanup must skip a token whose controller changed"
        );
        let retained = changed
            .trusted_state()
            .object(token)
            .expect("retained token");
        assert_eq!(retained.zone, Zone::Battlefield);
        assert_eq!(retained.controller, SeatId(1));

        // 3. Departure retirement in a 3-player pod.
        let pod3 = vec![
            FixturePlayer {
                label: "A".into(),
                life: 40,
            },
            FixturePlayer {
                label: "B".into(),
                life: 40,
            },
            FixturePlayer {
                label: "C".into(),
                life: 40,
            },
        ];
        let (mut pod_game, _) = cast_token_spell_and_resolve(&catalog, pod3, EXILE_END_SPELL_ID);
        assert_eq!(end_cleanup_entries(&pod_game).len(), 1);
        let transition = submit_matching(
            &mut pod_game,
            |action| *action == Action::Concede,
            Selection {
                choices: vec![ChoiceInput {
                    slot: "concede".into(),
                    values: vec![ChoiceValue::Option {
                        id: "confirm".into(),
                    }],
                }],
            },
        );
        assert!(transition.events.iter().any(|event| matches!(
            event.kind,
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == SeatId(0)
        )));
        assert!(!pod_game.trusted_state().player(SeatId(0)).unwrap().in_game);
        assert!(!pod_game.is_over());
        assert!(
            end_cleanup_entries(&pod_game).is_empty(),
            "departing controller's scheduled cleanups must retire immediately"
        );
    }

    #[test]
    fn four_player_commander_pod_progresses_autonomously_through_seat_elimination() {
        let plains = basic_land(PLAINS_ID, "Plains", "plains", ManaColor::White);
        let island = basic_land(ISLAND_ID, "Island", "island", ManaColor::Blue);
        let mountain = basic_land(MOUNTAIN_ID, "Mountain", "mountain", ManaColor::Red);
        let forest = basic_land(FOREST_ID, "Forest", "forest", ManaColor::Green);
        let troop_a = creature_def(TROOP_A_ID, "Troop A", ManaColor::White, 1, 2, 2);
        let guard_c = creature_def(GUARD_C_ID, "Guard C", ManaColor::Red, 3, 4, 4);
        let guard_d = creature_def(GUARD_D_ID, "Guard D", ManaColor::Green, 3, 4, 4);
        let catalog = build_v6_catalog(
            &[plains, island, mountain, forest, troop_a, guard_c, guard_d],
            &[],
        );
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let mut cards = vec![
            fixture_card(PLAINS_ID, a, Zone::Battlefield),
            fixture_card(TROOP_A_ID, a, Zone::Battlefield),
            fixture_card(ISLAND_ID, b, Zone::Battlefield),
            fixture_card(MOUNTAIN_ID, c, Zone::Battlefield),
            fixture_card(GUARD_C_ID, c, Zone::Battlefield),
            fixture_card(FOREST_ID, d, Zone::Battlefield),
            fixture_card(GUARD_D_ID, d, Zone::Battlefield),
        ];
        for (seat, land) in [
            (a, PLAINS_ID),
            (b, ISLAND_ID),
            (c, MOUNTAIN_ID),
            (d, FOREST_ID),
        ] {
            for _ in 0..20 {
                cards.push(fixture_card(land, seat, Zone::Library));
            }
        }
        let mut game = Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "b03-4p-elimination".into(),
                seed: 20261231,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 2,
                    },
                    FixturePlayer {
                        label: "C".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "D".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .expect("create 4p commander fixture");

        let mut policies: Vec<Policy> = (0u16..4)
            .map(|seat| Policy::with_version(SeatId(seat), 20261231, PolicyVersion::V1_1))
            .collect();
        let mut eliminated: Option<SeatId> = None;
        let mut post_elimination_steps = 0usize;
        let mut post_elimination_turns = std::collections::BTreeSet::new();

        for _ in 0..400 {
            if game.is_over() {
                break;
            }
            let owner = game.decision_owner().expect("pending decision owner");
            if let Some(dead) = eliminated {
                assert_ne!(owner, dead, "eliminated seat must never receive priority");
                assert_ne!(
                    game.trusted_state().active_player(),
                    dead,
                    "eliminated seat must never receive a turn"
                );
            }
            let (_, transition) = game
                .submit_pilot_with_command(owner, &mut policies[usize::from(owner.0)])
                .expect("pilot submit succeeds")
                .expect("pilot chooses command");
            for event in transition.events {
                if let EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) = event.kind
                {
                    eliminated = Some(seat);
                }
            }
            if eliminated.is_some() {
                post_elimination_steps += 1;
                post_elimination_turns.insert(game.trusted_state().turn_sequence());
                if post_elimination_steps >= 40 && post_elimination_turns.len() >= 2 {
                    break;
                }
            }
        }

        let dead = eliminated.expect("expected autonomous elimination in 4-player pod");
        assert_eq!(
            dead, b,
            "expected the 2-life unblocked seat B to be eliminated"
        );
        assert!(!game.trusted_state().player(dead).unwrap().in_game);
        assert!(!game.is_over(), "3 surviving seats must keep playing");
        assert!(
            post_elimination_steps >= 40 && post_elimination_turns.len() >= 2,
            "expected continued autonomous turn/priority progression after elimination"
        );
    }

    /// Two equal land offers, then an affordable spell whose mode needs a quote.
    /// The only variable between the privacy twins is an opposing hand identity.
    fn scoring_position(hidden: &str) -> Game {
        use _np_rules_native::game::artifacts::{ModeDefinition, ModeId};
        const CHARM: &str = "30000000-0000-4000-8000-000000000025";
        let (mut charm, _) = token_cleanup_spell(CHARM, "Choice", TokenCleanup::SacrificeAtEndStep);
        let spell = &mut charm.abilities[0];
        spell.instructions.clear();
        spell.mode_count = Some(1);
        spell.modes = [
            Operation::Draw { amount: 1 },
            Operation::GainLife { amount: 3 },
        ]
        .into_iter()
        .enumerate()
        .map(|(i, op)| ModeDefinition {
            distinct_this_turn: false,
            id: ModeId(i as u16),
            targets: vec![],
            target_groups: vec![],
            instructions: vec![op],
        })
        .collect();
        let catalog = build_v6_catalog(
            &[
                basic_land(PLAINS_ID, "Plains", "plains", ManaColor::White),
                basic_land(ISLAND_ID, "Island", "island", ManaColor::Blue),
                basic_land(FOREST_ID, "Forest", "forest", ManaColor::Green),
                charm,
            ],
            &[],
        );
        let [a, b] = [SeatId(0), SeatId(1)];
        scoring_game(
            catalog,
            vec![
                fixture_card(PLAINS_ID, a, Zone::Hand),
                fixture_card(PLAINS_ID, a, Zone::Hand),
                fixture_card(CHARM, a, Zone::Hand),
                fixture_card(PLAINS_ID, a, Zone::Library),
                fixture_card(PLAINS_ID, a, Zone::Library),
                fixture_card(hidden, b, Zone::Hand),
                fixture_card(ISLAND_ID, b, Zone::Library),
            ],
        )
    }

    fn scoring_game(catalog: Arc<Catalog>, cards: Vec<FixtureCard>) -> Game {
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "decision-scoring".into(),
                seed: 17,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .to_vec(),
                cards,
            },
        )
        .expect("admit scoring position")
    }

    #[test]
    fn preview_is_private_and_leaves_memory_unchanged_through_quoted_choices() {
        let seat = SeatId(0);
        let mut game = scoring_position(ISLAND_ID);
        let mut pilot = Policy::with_version(seat, 17, PolicyVersion::V7);
        let alternate = PolicyVersion::V8;
        let mut candidate = pilot.fork_for_comparison(alternate).unwrap();
        candidate.enable_decision_trace();
        let mut other = scoring_position(ISLAND_ID);
        for _ in 0..2 {
            let before = game.snapshot();
            let memory = serde_json::to_value(pilot.checkpoint(0)).unwrap();
            assert!(np_ai::policy::preview_ranker(&game, SeatId(1), &pilot, alternate).is_err());
            let forecast = np_ai::policy::preview_ranker(&game, seat, &pilot, alternate)
                .unwrap()
                .unwrap();
            let again = np_ai::policy::preview_ranker(&game, seat, &pilot, alternate)
                .unwrap()
                .unwrap();
            assert_eq!(forecast, again);
            assert_eq!(game.snapshot(), before);
            assert_eq!(serde_json::to_value(pilot.checkpoint(0)).unwrap(), memory);
            assert!(pilot.take_decision_trace().is_none());
            let (actual, _, issued) = other
                .submit_pilot_recorded(seat, &mut candidate)
                .unwrap()
                .unwrap();
            assert_eq!(forecast.0, actual);
            assert_eq!(forecast.1, issued);
            assert_eq!(forecast.2, candidate.take_decision_trace().unwrap());
            let (accepted, _) = game
                .submit_pilot_with_command(seat, &mut pilot)
                .unwrap()
                .unwrap();
            assert_eq!(accepted, actual);
            assert_eq!(game.snapshot(), other.snapshot());
        }
    }

    #[test]
    fn policy_trace_preserves_issued_order_ties_quotes_and_strategy_memory() {
        use np_ai::policy::ExpectedPolicy;
        for preset in [PolicyVersion::V6, PolicyVersion::V7] {
            let a = SeatId(0);
            let (mut plain, mut traced) =
                (scoring_position(ISLAND_ID), scoring_position(ISLAND_ID));
            let mut control = Policy::with_version(a, 17, preset);
            let mut pilot = Policy::with_version(a, 17, preset);
            pilot.enable_decision_trace();
            for play_land in [true, false] {
                let view = pending(&traced);
                let decision = view.decision.unwrap();
                let (expected, expected_events) = plain
                    .submit_pilot_with_command(a, &mut control)
                    .unwrap()
                    .unwrap();
                let (actual, actual_events) = traced
                    .submit_pilot_with_command(a, &mut pilot)
                    .unwrap()
                    .unwrap();
                assert_eq!(expected, actual);
                assert_eq!(
                    serde_json::to_value(expected_events).unwrap(),
                    serde_json::to_value(actual_events).unwrap()
                );
                assert_eq!(plain.snapshot(), traced.snapshot());
                assert_eq!(
                    serde_json::to_value(control.checkpoint(1)).unwrap(),
                    serde_json::to_value(pilot.checkpoint(1)).unwrap()
                );
                assert!(control.take_decision_trace().is_none());
                let mut reopened = Policy::restore(
                    pilot.checkpoint(1),
                    ExpectedPolicy {
                        seat: a,
                        preset,
                        config_epoch: 1,
                    },
                    view.turn.number,
                )
                .unwrap();
                assert!(reopened.take_decision_trace().is_none());

                let trace = pilot
                    .take_decision_trace()
                    .expect("accepted command has a trace");
                assert_eq!(trace.version, 1);
                assert!(pilot.take_decision_trace().is_none());
                assert_eq!(trace.offers.len(), decision.offers.len());
                assert_eq!(
                    trace
                        .offers
                        .iter()
                        .filter(|row| row.status == "chosen")
                        .count(),
                    1
                );
                assert_eq!(decision.offers[trace.chosen_index].id, actual.offer_id);
                assert_eq!(trace.offers[trace.chosen_index].status, "chosen");
                for (i, row) in trace.offers.iter().enumerate() {
                    assert_eq!(row.index, i);
                    assert!(!row.reason.is_empty());
                    assert_eq!(row.rank.is_none(), row.status == "excluded");
                    assert_eq!(row.score.is_none(), row.status == "excluded");
                    if matches!(decision.offers[i].action, Action::Pass) {
                        assert_eq!(row.score, Some(0));
                        assert_eq!(row.status, "untried");
                    }
                }
                if play_land {
                    let lands: Vec<_> = decision
                        .offers
                        .iter()
                        .enumerate()
                        .filter(|(_, o)| matches!(o.action, Action::PlayLand { .. }))
                        .map(|(idx, _)| &trace.offers[idx])
                        .collect();
                    assert_eq!(lands.len(), 2);
                    assert_eq!(lands[0].index, trace.chosen_index);
                    assert_eq!(lands[0].score, Some(90));
                    assert_eq!(lands[0].score, lands[1].score);
                    assert_eq!(lands[0].tie_break, lands[1].tie_break);
                    assert_eq!((lands[0].rank, lands[1].rank), (Some(0), Some(1)));
                    assert_eq!(trace.quote_calls, 0);
                } else {
                    assert!(matches!(
                        decision.offers[trace.chosen_index].action,
                        Action::Cast { .. }
                    ));
                    assert!(actual.selection.choices.iter().any(|c| c.slot == "mode"
                        && c.values
                            == [ChoiceValue::Option {
                                id: "mode_0".into()
                            }]));
                    assert!(trace.quote_calls > 0);
                    assert_eq!(
                        trace.quote_calls,
                        control.decision_counts().unwrap().quote_calls
                    );
                }
            }
        }
    }

    #[test]
    fn policy_trace_distinguishes_activation_memory_from_legality_after_restore() {
        use np_ai::policy::ExpectedPolicy;
        let a = SeatId(0);
        let plains = basic_land(PLAINS_ID, "Plains", "plains", ManaColor::White);
        let mut reader = creature_def(TROOP_A_ID, "Reader", ManaColor::White, 1, 1, 1);
        let mut draw = plains.abilities[0].clone();
        draw.id = format!("{TROOP_A_ID}:draw");
        let AbilityKind::Activated { activation } = &mut draw.kind else {
            unreachable!()
        };
        activation.cost.tap_source = false;
        activation.cost.life_payment = 1;
        activation.result = ActivationResult::Stack;
        draw.instructions = vec![Operation::Draw { amount: 1 }];
        reader.abilities.push(draw);
        let catalog = build_v6_catalog(&[plains, reader], &[]);
        let mut cards = vec![fixture_card(TROOP_A_ID, a, Zone::Battlefield)];
        cards.extend((0..4).map(|_| fixture_card(PLAINS_ID, a, Zone::Library)));
        let mut game = scoring_game(catalog, cards);
        let mut pilot = Policy::with_version(a, 17, PolicyVersion::V7);
        pilot.enable_decision_trace();
        game.submit_pilot(a, &mut pilot).unwrap().unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace.offers[trace.chosen_index].reason,
            "activate_draw_low_hand"
        );
        assert_eq!(pending(&game).player(a).unwrap().life, 39);

        let (after, _) = pass_until(&mut game, 5, |view| view.stack.is_empty());
        assert_eq!(after.player(a).unwrap().hand_count, 1);
        let offered = after
            .decision
            .as_ref()
            .unwrap()
            .offers
            .iter()
            .position(|o| matches!(o.action, Action::Activate { .. }))
            .expect("a second payment is legal");
        let mut reopened = Policy::restore(
            pilot.checkpoint(1),
            ExpectedPolicy {
                seat: a,
                preset: PolicyVersion::V7,
                config_epoch: 1,
            },
            after.turn.number,
        )
        .unwrap();
        reopened.enable_decision_trace();
        game.submit_pilot(a, &mut reopened).unwrap().unwrap();
        let second = reopened.take_decision_trace().unwrap();
        let excluded = &second.offers[offered];
        assert_eq!(excluded.status, "excluded");
        assert_eq!(excluded.reason, "already_activated");
        assert!(excluded.score.is_none() && excluded.rank.is_none());
        assert_eq!(pending(&game).player(a).unwrap().life, 39);
    }

    #[test]
    fn policy_trace_is_invariant_to_an_opponents_hidden_card() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let run = |hidden| {
            let mut game = scoring_position(hidden);
            let private = game.observe(Viewer::Seat(b)).unwrap();
            assert_eq!(
                private.player(b).unwrap().hand[0].definition.as_deref(),
                Some(hidden)
            );
            let mut pilot = Policy::with_version(a, 17, PolicyVersion::V7);
            pilot.enable_decision_trace();
            (0..2)
                .map(|_| {
                    let (cmd, _) = game
                        .submit_pilot_with_command(a, &mut pilot)
                        .unwrap()
                        .unwrap();
                    let trace = serde_json::to_value(pilot.take_decision_trace().unwrap()).unwrap();
                    (cmd, trace)
                })
                .collect::<Vec<_>>()
        };
        assert_eq!(run(ISLAND_ID), run(FOREST_ID));
    }

    #[test]
    fn policy_trace_clears_unconsumed_pick_on_unauthorized_attempts() {
        use _np_rules_native::game::wire::ErrorCode;
        use np_ai::policy::PilotError;
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut game = scoring_position(ISLAND_ID);
        let mut pilot = Policy::with_version(a, 17, PolicyVersion::V7);
        pilot.enable_decision_trace();
        game.submit_pilot_with_command(a, &mut pilot)
            .unwrap()
            .unwrap();
        let before = game.snapshot();
        let memory = serde_json::to_value(pilot.checkpoint(1)).unwrap();
        assert!(matches!(
            game.submit_pilot_with_command(b, &mut pilot),
            Err(PilotError::Authority(e)) if e.code == ErrorCode::ForeignPilot
        ));
        assert!(pilot.take_decision_trace().is_none());
        assert_eq!(game.snapshot(), before);
        assert_eq!(serde_json::to_value(pilot.checkpoint(1)).unwrap(), memory);
        game.submit_pilot(a, &mut pilot).unwrap().unwrap();
        let spectator = game.observe(Viewer::Spectator).unwrap();
        assert!(pilot.choose(&spectator).is_err());
        assert!(pilot.take_decision_trace().is_none());
    }

    #[test]
    fn timing_phase_separation_preserves_startup_policy_recording_and_execution() {
        let run_phases = || {
            let plains = basic_land(PLAINS_ID, "Plains", "plains", ManaColor::White);
            let island = basic_land(ISLAND_ID, "Island", "island", ManaColor::Blue);
            let troop_a = creature_def(TROOP_A_ID, "Troop A", ManaColor::White, 1, 2, 2);
            let [a, b] = [SeatId(0), SeatId(1)];

            #[cfg(feature = "native-profile")]
            let mut profiles = Vec::new();

            // Phase 1: startup
            let startup_work = || {
                let catalog = build_v6_catalog(&[plains, island, troop_a], &[]);
                let mut cards = vec![
                    fixture_card(PLAINS_ID, a, Zone::Battlefield),
                    fixture_card(PLAINS_ID, a, Zone::Hand),
                    fixture_card(TROOP_A_ID, a, Zone::Hand),
                    fixture_card(ISLAND_ID, b, Zone::Battlefield),
                ];
                for _ in 0..10 {
                    cards.push(fixture_card(PLAINS_ID, a, Zone::Library));
                    cards.push(fixture_card(ISLAND_ID, b, Zone::Library));
                }
                let game = Game::from_checked_fixture(
                    Arc::clone(&catalog),
                    Fixture {
                        game_id: "b03-timing-phase-separation".into(),
                        seed: 77,
                        first_player: a,
                        config: GameConfig::default(),
                        players: vec![
                            FixturePlayer {
                                label: "A".into(),
                                life: 40,
                            },
                            FixturePlayer {
                                label: "B".into(),
                                life: 40,
                            },
                        ],
                        cards,
                    },
                )
                .expect("startup creates game");
                let start_snapshot =
                    serde_json::to_vec(&game.snapshot()).expect("encode start snapshot");
                (catalog, game, start_snapshot)
            };
            #[cfg(feature = "native-profile")]
            let (catalog, mut game, start_snapshot) = {
                let (value, profile) = _np_rules_native::game::profile::capture(|| {
                    let _scope = _np_rules_native::game::profile::scope("phase.startup");
                    startup_work()
                })
                .expect("capture startup profile");
                profiles.push(profile);
                value
            };
            #[cfg(not(feature = "native-profile"))]
            let (catalog, mut game, start_snapshot) = startup_work();

            assert_eq!(game.trusted_state().revision(), 0);
            let mut policies = [
                Policy::with_version(a, 77, PolicyVersion::V1_1),
                Policy::with_version(b, 77, PolicyVersion::V1_1),
            ];
            let mut recorded_commands: Vec<GameCommand> = Vec::new();
            let mut recorded_bytes: usize = 0;
            let mut policy_calls = 0usize;
            let mut recording_calls = 0usize;
            let mut execution_calls = 0usize;

            for _ in 0..24 {
                if game.is_over() {
                    break;
                }
                let rev_before = game.trusted_state().revision();
                let turn_before = game.trusted_state().turn_sequence();
                let owner = game.decision_owner().expect("decision owner");

                // Phase 2: policy (must not mutate authoritative state)
                let mut policy_work = || {
                    let view = game
                        .observe(Viewer::Seat(owner))
                        .expect("observe for policy");
                    let cmd = policies[usize::from(owner.0)]
                        .choose(&view)
                        .expect("policy succeeds")
                        .expect("policy returns command");
                    (view.decision.expect("decision").id, cmd)
                };
                #[cfg(feature = "native-profile")]
                let (decision_id, cmd) = {
                    let (value, profile) = _np_rules_native::game::profile::capture(|| {
                        let _scope = _np_rules_native::game::profile::scope("phase.policy");
                        policy_work()
                    })
                    .expect("capture policy profile");
                    profiles.push(profile);
                    value
                };
                #[cfg(not(feature = "native-profile"))]
                let (decision_id, cmd) = policy_work();
                policy_calls += 1;
                assert_eq!(game.trusted_state().revision(), rev_before);
                assert_eq!(game.trusted_state().turn_sequence(), turn_before);

                // Phase 3: recording (must not mutate authoritative state or decision id)
                let recording_work = || {
                    let encoded = serde_json::to_vec(&cmd).expect("encode command");
                    let _page = game
                        .event_page(Viewer::Spectator, 0, 16, true, None)
                        .expect("read spectator event page");
                    encoded.len()
                };
                #[cfg(feature = "native-profile")]
                let len = {
                    let (value, profile) = _np_rules_native::game::profile::capture(|| {
                        let _scope = _np_rules_native::game::profile::scope("phase.recording");
                        recording_work()
                    })
                    .expect("capture recording profile");
                    profiles.push(profile);
                    value
                };
                #[cfg(not(feature = "native-profile"))]
                let len = recording_work();
                recording_calls += 1;
                recorded_bytes += len;
                assert_eq!(game.trusted_state().revision(), rev_before);
                assert_eq!(
                    pending(&game).decision.expect("same decision").id,
                    decision_id
                );

                // Phase 4: execution (must strictly advance revision)
                let mut execution_work = || game.submit(&cmd).expect("submit command");
                #[cfg(feature = "native-profile")]
                let transition = {
                    let (value, profile) = _np_rules_native::game::profile::capture(|| {
                        let _scope = _np_rules_native::game::profile::scope("phase.execution");
                        execution_work()
                    })
                    .expect("capture execution profile");
                    profiles.push(profile);
                    value
                };
                #[cfg(not(feature = "native-profile"))]
                let transition = execution_work();
                execution_calls += 1;
                assert_eq!(transition.revision, rev_before + 1);
                assert_eq!(game.trusted_state().revision(), rev_before + 1);
                recorded_commands.push(cmd);
            }

            assert!(execution_calls > 0 && recorded_bytes > 0);
            assert_eq!(policy_calls, execution_calls);
            assert_eq!(recording_calls, execution_calls);

            let live_hash = canonical_snapshot_hash(&game);
            let mut replay = Game::restore(
                catalog,
                serde_json::from_slice::<Snapshot>(&start_snapshot).expect("decode start"),
            )
            .expect("restore start");
            for cmd in &recorded_commands {
                replay.submit(cmd).expect("replay recorded command");
            }
            assert_eq!(canonical_snapshot_hash(&replay), live_hash);

            #[cfg(feature = "native-profile")]
            {
                let merged = _np_rules_native::game::profile::Profile::merge(profiles);
                assert_eq!(merged.omitted_spans, 0);
                let phase_calls = |name: &str| {
                    merged
                        .paths
                        .iter()
                        .find(|path| path.scopes == [name])
                        .map(|path| path.calls)
                };
                assert_eq!(phase_calls("phase.startup"), Some(1));
                assert_eq!(phase_calls("phase.policy"), Some(policy_calls as u64));
                assert_eq!(phase_calls("phase.recording"), Some(recording_calls as u64));
                assert_eq!(phase_calls("phase.execution"), Some(execution_calls as u64));
                for path in &merged.paths {
                    let root = path.scopes[0];
                    if path.scopes.contains(&"policy.choose") {
                        assert_eq!(root, "phase.policy");
                    }
                    if path.scopes.contains(&"game.submit") {
                        assert_eq!(root, "phase.execution");
                    }
                    if path.scopes.len() == 1 {
                        let children_inclusive: u64 = merged
                            .paths
                            .iter()
                            .filter(|other| other.scopes.len() == 2 && other.scopes[0] == root)
                            .map(|other| other.inclusive_ns)
                            .sum();
                        assert_eq!(path.inclusive_ns, path.self_ns + children_inclusive);
                    }
                }
            }
        };
        run_phases();
    }
}
