#![cfg(feature = "native-game")]

use _quorune_rules_native::game::combat::{AttackRecipient, CombatEvent, declaration_slot_id};
use _quorune_rules_native::game::events::{
    DamageModifierEffect, DamageScope, DamageTarget, EventKind, NewDamageModifier,
    PreventionAmount, TriggerContext, register_damage_modifier,
};
use _quorune_rules_native::game::scheduler::{SchedulerEvent, Step};
use _quorune_rules_native::game::state::{
    DeckSetup, Fixture, FixtureCard, FixturePlayer, GameConfig, PlayerSetup, SeatId, Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Decision, PaymentQuoteRequest, Selection, Target,
};
use _quorune_rules_native::game::{Catalog, Command, ErrorCode, Game, Transition, Viewer};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};
use std::sync::Arc;

const PLAINS: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const GRIZZLY_BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const LIGHTNING_BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";

// The four rows model these real card definitions. This self-contained suite tests
// scheduling; the independent frozen-pack tests cover offline compiler/export evidence.
fn catalog() -> Arc<Catalog> {
    let pin = "1".repeat(64);
    let mut plains = basic(PLAINS, "Plains", "white");
    let mut mountain = basic(MOUNTAIN, "Mountain", "red");
    let mut isamaru = json!({
        "id": ISAMARU, "name": "Isamaru, Hound of Konda", "card_types": ["creature"],
        "legendary": true, "basic": false, "token": false, "subtypes": ["Dog"],
        "power": 2, "toughness": 2, "keywords": [], "color_identity": ["white"],
        "mana_cost": { "generic": 0, "colored": [1, 0, 0, 0, 0, 0] },
        "abilities": [{
            "id": format!("{ISAMARU}:resolve"), "kind": { "kind": "spell" },
            "targets": [], "instructions": []
        }],
        "static_modifiers": []
    });
    let mut bolt = json!({
        "id": LIGHTNING_BOLT, "name": "Lightning Bolt", "card_types": ["instant"],
        "legendary": false, "basic": false, "token": false, "subtypes": [],
        "power": null, "toughness": null, "keywords": [], "color_identity": ["red"],
        "mana_cost": { "generic": 0, "colored": [0, 0, 0, 1, 0, 0] },
        "abilities": [{
            "id": format!("{LIGHTNING_BOLT}:resolve"), "kind": { "kind": "spell" },
            "targets": ["any_target"], "instructions": [{ "op": "damage", "amount": 3, "target": 0 }]
        }],
        "static_modifiers": []
    });
    let mut bears = json!({
        "id": GRIZZLY_BEARS, "name": "Grizzly Bears", "card_types": ["creature"],
        "legendary": false, "basic": false, "token": false, "subtypes": ["Bear"],
        "power": 2, "toughness": 2, "keywords": [], "color_identity": ["green"],
        "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 1, 0] },
        "abilities": [{
            "id": format!("{GRIZZLY_BEARS}:resolve"),
            "kind": { "kind": "spell" }, "targets": [], "instructions": []
        }],
        "static_modifiers": []
    });
    for card in [
        &mut plains,
        &mut mountain,
        &mut isamaru,
        &mut bolt,
        &mut bears,
    ] {
        card["source"] = json!({
            "oracle_source_hash": pin, "rulings_source_hash": pin,
            "card_program_fingerprint": pin, "commander_legal": true
        });
    }
    let mut pack = json!({
        "schema_version": 1,
        "provenance": {
            "source_revision": "61f1bf3d3450f673b629dc68837fc374109252dc",
            "compiler_version": "oracle-ir-v54", "card_program_schema_version": 2,
            "profile": "commander_review", "rules_source_sha256": pin,
            "oracle_source_sha256": pin, "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin, "capability_evidence_fingerprint": pin
        },
        "cards": [plains, mountain, isamaru, bolt, bears],
        "decks": []
    });
    pack["fingerprint"] = Value::String(
        digest(&SHA256, &serde_json::to_vec(&pack).unwrap())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect(),
    );
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn basic(id: &str, name: &str, color: &str) -> Value {
    json!({
        "id": id, "name": name, "card_types": ["land"],
        "legendary": false, "basic": true, "token": false, "subtypes": [name],
        "power": null, "toughness": null, "keywords": [], "color_identity": [color],
        "mana_cost": null, "abilities": [{
            "id": format!("{id}:mana"), "kind": { "kind": "mana", "output": color },
            "targets": [], "instructions": []
        }],
        "static_modifiers": []
    })
}

fn decision(game: &Game) -> Decision {
    let actor = game.decision_owner().unwrap();
    game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap()
}

fn command(game: &Game, matches: impl Fn(&Action) -> bool, choices: Vec<ChoiceInput>) -> Command {
    let decision = decision(game);
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches(&offer.action))
        .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
    Command {
        pilot: decision.actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn run(game: &mut Game, matches: impl Fn(&Action) -> bool) -> Transition {
    game.submit(&command(game, matches, Vec::new())).unwrap()
}

fn step(game: &Game) -> Step {
    game.observe(Viewer::Spectator).unwrap().turn.step
}

fn pass_round(game: &mut Game, seats: impl IntoIterator<Item = SeatId>) -> Transition {
    seats
        .into_iter()
        .map(|seat| {
            assert_eq!(game.decision_owner(), Some(seat));
            run(game, |action| *action == Action::Pass)
        })
        .last()
        .expect("a pass round visits at least one pilot")
}

#[test]
fn initial_commander_turn_draw_uses_starting_roster() {
    for (count, draw_step) in [(2_u16, false), (4, true)] {
        let first = SeatId(1);
        let roster: Vec<_> = (0..count)
            .map(|offset| SeatId((first.0 + offset) % count))
            .collect();
        let mut game = Game::create(
            catalog(),
            DeckSetup {
                game_id: format!("opening-{count}"),
                players: (0..count)
                    .map(|index| PlayerSetup {
                        label: format!("seat-{index}"),
                        library: vec![PLAINS.into(); 99],
                        commanders: vec![ISAMARU.into()],
                    })
                    .collect(),
                seed: 2718,
                first_player: first,
                config: GameConfig::default(),
            },
        )
        .unwrap();
        for seat in &roster {
            assert_eq!(Some(*seat), game.decision_owner());
            assert_eq!(
                7,
                game.observe(Viewer::Seat(*seat))
                    .unwrap()
                    .player(*seat)
                    .unwrap()
                    .hand_count
            );
            run(&mut game, |action| *action == Action::Keep);
        }
        assert_eq!(Step::Upkeep, step(&game));
        let transition = pass_round(&mut game, roster.iter().copied());
        assert_eq!(
            if draw_step {
                Step::Draw
            } else {
                Step::PrecombatMain
            },
            step(&game)
        );
        let draw = transition
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::CardDrawn { seat, .. } if seat == first));
        assert_eq!(draw_step, draw);
        assert_eq!(
            7 + usize::from(draw_step),
            game.observe(Viewer::Seat(first))
                .unwrap()
                .player(first)
                .unwrap()
                .hand_count
        );
        assert_eq!(Some(first), game.decision_owner());
    }
}

#[test]
fn final_pass_on_a_spell_resumes_once_after_declining_commander_move() {
    let a = SeatId(0);
    let b = SeatId(1);
    let c = SeatId(2);
    let d = SeatId(3);
    let catalog = catalog();
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "scheduler-commander-remain".into(),
            seed: 2718,
            first_player: a,
            config: GameConfig::default(),
            players: ["A", "B", "C", "D"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: [
                (MOUNTAIN, a, Zone::Hand, false),
                (LIGHTNING_BOLT, a, Zone::Hand, false),
                (ISAMARU, b, Zone::Battlefield, true),
            ]
            .into_iter()
            .map(|(definition, owner, zone, commander)| FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander,
            })
            .collect(),
        },
    )
    .unwrap();
    let isamaru = game
        .observe(Viewer::Spectator)
        .unwrap()
        .player(b)
        .unwrap()
        .battlefield[0]
        .reference;
    run(&mut game, |action| {
        matches!(action, Action::PlayLand { .. })
    });
    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    let cast = command(
        &game,
        |action| matches!(action, Action::Cast { .. }),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: isamaru },
            }],
        }],
    );
    game.submit(&cast).unwrap();

    let transition = pass_round(&mut game, [a, b, c, d]);
    let damage = transition.events.iter().position(|event| matches!(event.kind,
        EventKind::Damage { target: DamageTarget::Object(object), dealt: 3, .. } if object == isamaru
    )).expect("spell actually dealt damage");
    let resolved = transition
        .events
        .iter()
        .position(|event| {
            matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::StackResolved { .. })
            )
        })
        .expect("spell finished resolving");
    assert!(damage < resolved);
    assert_eq!(Some(b), game.decision_owner());
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut altered: Value = serde_json::from_slice(&before).unwrap();
    let pending = altered["state"]["scheduler"]["pending"]
        .as_object_mut()
        .unwrap();
    let original = pending
        .remove("issued_revision")
        .expect("new decisions store their revision");
    let legacy = serde_json::from_value::<Snapshot>(altered.clone()).unwrap();
    assert_eq!(
        decision(&game),
        decision(&Game::restore(catalog.clone(), legacy).unwrap())
    );
    altered["state"]["scheduler"]["pending"]["issued_revision"] =
        json!(original.as_u64().unwrap() + 1);
    let invalid = serde_json::from_value::<Snapshot>(altered).unwrap();
    assert_eq!(
        ErrorCode::InvalidState,
        Game::restore(catalog.clone(), invalid).err().unwrap().code
    );
    let mut restored = Game::restore(
        catalog,
        serde_json::from_slice::<Snapshot>(&before).unwrap(),
    )
    .unwrap();
    assert_eq!(decision(&game), decision(&restored));
    let decline = command(
        &restored,
        |action| matches!(action, Action::CommanderZone { .. }),
        vec![ChoiceInput {
            slot: "commander_zone".into(),
            values: vec![ChoiceValue::Option {
                id: "remain".into(),
            }],
        }],
    );
    let mut foreign = decline.clone();
    foreign.pilot = a;
    assert_eq!(
        ErrorCode::ForeignPilot,
        restored.submit(&foreign).unwrap_err().code
    );
    assert_eq!(before, serde_json::to_vec(&restored.snapshot()).unwrap());
    let continuation = restored.submit(&decline).unwrap();
    assert!(
        !continuation
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { .. }))
    );
    assert_eq!(Some(a), restored.decision_owner());
    let view = restored.observe(Viewer::Spectator).unwrap();
    assert!(view.stack.is_empty());
    assert_eq!(1, view.player(b).unwrap().graveyard.len());
    assert_eq!(1, view.player(a).unwrap().graveyard.len());
    assert_eq!(
        ErrorCode::StaleRevision,
        restored.submit(&decline).unwrap_err().code
    );
}

#[test]
fn empty_blocker_domains_keep_other_defenders_and_the_full_priority_round() {
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let order = [b, c, d, a];
    let catalog = catalog();
    let game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "automatic-blockers-pod".into(),
            seed: 127,
            first_player: b,
            config: GameConfig::default(),
            players: ["A", "B", "C", "D"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: [b, b, d]
                .into_iter()
                .map(|owner| FixtureCard {
                    definition: GRIZZLY_BEARS.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap();
    let mut state = game.snapshot().state().clone();
    for effect in [
        DamageModifierEffect::Multiply { factor: 2 },
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::Shield { remaining: 1 },
            aftermath: None,
        },
    ] {
        register_damage_modifier(
            &mut state,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(c)),
                effect,
                label: "combat fixture private modifier label".into(),
                expires_after_turn: Some(1),
            },
        )
        .unwrap();
    }
    let mut game = Game::restore(catalog.clone(), state.snapshot(catalog.fingerprint())).unwrap();
    let board = game.observe(Viewer::Spectator).unwrap();
    let attackers = &board.player(b).unwrap().battlefield;
    let blocker = board.player(d).unwrap().battlefield[0].reference;
    let toward_c = attackers[0].reference;
    let toward_d = attackers[1].reference;
    pass_round(&mut game, order);
    assert_eq!(Step::BeginningCombat, step(&game));
    pass_round(&mut game, order);
    assert_eq!(Step::DeclareAttackers, step(&game));
    let attack = command(
        &game,
        |action| *action == Action::DeclareAttackers,
        vec![
            ChoiceInput {
                slot: declaration_slot_id(toward_c),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: c },
                }],
            },
            ChoiceInput {
                slot: declaration_slot_id(toward_d),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: d },
                }],
            },
        ],
    );
    game.submit(&attack).unwrap();
    let entered = pass_round(&mut game, order);
    assert_eq!(Step::DeclareBlockers, step(&game));
    assert_eq!(Some(d), game.decision_owner());
    assert!(entered.events.iter().any(|event| matches!(event.kind,
        EventKind::Combat(CombatEvent::BlockersDeclared { player, automatic: true, .. }) if player == c
    )));
    assert!(game.observe(Viewer::Seat(c)).unwrap().decision.is_none());
    assert_eq!(
        40,
        game.observe(Viewer::Spectator)
            .unwrap()
            .player(c)
            .unwrap()
            .life
    );
    let block = command(
        &game,
        |action| *action == Action::DeclareBlockers,
        vec![ChoiceInput {
            slot: declaration_slot_id(blocker),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: toward_d },
            }],
        }],
    );
    game.submit(&block).unwrap();
    assert_eq!(Step::DeclareBlockers, step(&game));
    assert_eq!(Some(b), game.decision_owner());
    let damage_proposed = pass_round(&mut game, order);
    assert_eq!(Step::CombatDamage, step(&game));
    assert_eq!(Some(c), game.decision_owner());
    assert!(
        !damage_proposed
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { .. }))
    );
    assert!(game.observe(Viewer::Seat(d)).unwrap().decision.is_none());
    let undecided = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(40, undecided.player(c).unwrap().life);
    assert!(undecided.player(d).unwrap().graveyard.is_empty());
    let offered = decision(&game);
    let [offer] = offered.offers.as_slice() else {
        panic!("expected one replacement grant")
    };
    assert_eq!(Action::Choose, offer.action);
    let [slot] = offer.choices.as_slice() else {
        panic!("expected one replacement slot")
    };
    let key = |id: &str| ChoiceValue::Option { id: id.into() };
    assert_eq!("replacement", slot.id);
    assert_eq!(
        vec![key("replacement:0"), key("replacement:1")],
        slot.options
    );
    let checkpoint = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut game = Game::restore(
        catalog,
        serde_json::from_slice::<Snapshot>(&checkpoint).unwrap(),
    )
    .unwrap();
    let mut apply_prevention_first = command(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "replacement".into(),
            values: vec![key("1")],
        }],
    );
    assert_eq!(
        ErrorCode::InvalidSelection,
        game.submit(&apply_prevention_first).unwrap_err().code
    );
    assert_eq!(checkpoint, serde_json::to_vec(&game.snapshot()).unwrap());
    apply_prevention_first.selection.choices[0].values[0] = key("replacement:1");
    game.submit(&apply_prevention_first).unwrap();
    let after = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(Step::CombatDamage, after.turn.step);
    assert_eq!(Some(b), game.decision_owner());
    // Prevention first leaves one point, which is then doubled.
    assert_eq!(38, after.player(c).unwrap().life);
    assert_eq!(40, after.player(d).unwrap().life);
    assert_eq!(1, after.player(b).unwrap().graveyard.len());
    assert_eq!(1, after.player(d).unwrap().graveyard.len());
}

#[test]
fn cleanup_priority_depends_on_a_performed_commander_move() {
    let a = SeatId(0);
    let b = SeatId(1);
    let catalog = catalog();
    // A commander can already be in hand because its owner previously
    // selected the normal destination for a return-to-hand spell.
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "cleanup-commander-priority".into(),
            seed: 5143,
            first_player: a,
            config: GameConfig {
                max_hand_size: 0,
                ..GameConfig::default()
            },
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: vec![FixtureCard {
                definition: ISAMARU.into(),
                owner: a,
                controller: a,
                zone: Zone::Hand,
                tapped: false,
                commander: true,
            }],
        },
    )
    .unwrap();
    for _ in 0..12 {
        if step(&game) == Step::Cleanup {
            break;
        }
        pass_round(&mut game, [a, b]);
    }
    assert_eq!(Step::Cleanup, step(&game));
    let original = game
        .observe(Viewer::Seat(a))
        .unwrap()
        .player(a)
        .unwrap()
        .hand[0]
        .reference;
    let discard = command(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "discard".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: original },
            }],
        }],
    );
    game.submit(&discard).unwrap();
    let waiting = serde_json::to_vec(&game.snapshot()).unwrap();

    for (answer, moves) in [("remain", false), ("command", true)] {
        let mut fork =
            Game::restore(catalog.clone(), serde_json::from_slice(&waiting).unwrap()).unwrap();
        let decide = command(
            &fork,
            |action| matches!(action, Action::CommanderZone { .. }),
            vec![ChoiceInput {
                slot: "commander_zone".into(),
                values: vec![ChoiceValue::Option { id: answer.into() }],
            }],
        );
        fork.submit(&decide).unwrap();
        let view = fork.observe(Viewer::Spectator).unwrap();
        if moves {
            assert_eq!(Step::Cleanup, view.turn.step);
            assert_eq!(1, view.turn.number);
            assert_eq!(Some(a), fork.decision_owner());
            assert_eq!(1, view.player(a).unwrap().command.len());
            let repeat = pass_round(&mut fork, [a, b]);
            assert!(repeat.events.iter().any(|event| matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan {
                    step: Step::Cleanup,
                    ..
                })
            )));
            assert_eq!(Step::Upkeep, step(&fork));
            assert_eq!(Some(b), fork.decision_owner());
        } else {
            assert_eq!(Step::Upkeep, view.turn.step);
            assert_eq!(2, view.turn.number);
            assert_eq!(Some(b), fork.decision_owner());
            assert_eq!(1, view.player(a).unwrap().graveyard.len());
        }
    }
}

fn mechanic_game(
    game_id: &str,
    cards: &[(&str, SeatId, Zone)],
    seats: u16,
    first: SeatId,
) -> (Arc<Catalog>, Game) {
    packed_game(
        "NP_NATIVE_GAME_PACK_V2",
        game_id,
        cards,
        seats,
        first,
        GameConfig::default(),
    )
}

fn packed_game(
    variable: &str,
    game_id: &str,
    cards: &[(&str, SeatId, Zone)],
    seats: u16,
    first: SeatId,
    config: GameConfig,
) -> (Arc<Catalog>, Game) {
    let path = std::env::var_os(variable)
        .unwrap_or_else(|| panic!("set {variable} to the approved real card pack"));
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let fixture = Fixture {
        game_id: game_id.into(),
        seed: 137,
        first_player: first,
        config,
        players: (0..seats)
            .map(|seat| FixturePlayer {
                label: format!("Seat {seat}"),
                life: 40,
            })
            .collect(),
        cards: cards
            .iter()
            .map(|(name, owner, zone)| FixtureCard {
                definition: catalog
                    .cards()
                    .find(|card| card.name == *name)
                    .unwrap_or_else(|| panic!("missing {name} in pinned M2 pack"))
                    .id
                    .clone(),
                owner: *owner,
                controller: *owner,
                zone: *zone,
                tapped: false,
                commander: false,
            })
            .collect(),
    };
    let game = Game::from_checked_fixture(catalog.clone(), fixture).unwrap();
    (catalog, game)
}

fn cast_named(game: &mut Game, pilot: SeatId, name: &str, target: Option<Target>) {
    let view = game.observe(Viewer::Seat(pilot)).unwrap();
    let card = view
        .player(pilot)
        .unwrap()
        .hand
        .iter()
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap_or_else(|| panic!("{name} absent from pilot hand"))
        .reference;
    let choices = target
        .into_iter()
        .map(|target| ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target { target }],
        })
        .collect();
    let cast = command(
        game,
        |action| matches!(action, Action::Cast { source, .. } if *source == card),
        choices,
    );
    game.submit(&cast).unwrap();
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn tatyova_triggers_from_a_committed_land_play_and_resolves_in_order() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (_, mut game) = mechanic_game(
        "tatyova-live-priority",
        &[
            ("Tatyova, Benthic Druid", a, Zone::Battlefield),
            ("Island", a, Zone::Hand),
            ("Mountain", a, Zone::Library),
        ],
        2,
        a,
    );
    let played = run(&mut game, |action| {
        matches!(action, Action::PlayLand { .. })
    });
    assert!(
        played
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::LandPlayed { seat, .. } if seat == a))
    );
    let observed = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(Some(a), game.decision_owner());
    assert_eq!(1, observed.stack.len());
    assert_eq!(
        Some("Tatyova, Benthic Druid"),
        observed.stack[0].name.as_deref()
    );
    assert_eq!(40, observed.player(a).unwrap().life);
    let resolved = pass_round(&mut game, [a, b]);
    let life = resolved
        .events
        .iter()
        .position(|event| matches!(event.kind, EventKind::LifeGained { .. }))
        .unwrap();
    let draw = resolved
        .events
        .iter()
        .position(|event| matches!(event.kind, EventKind::CardDrawn { seat, .. } if seat == a))
        .unwrap();
    assert!(life < draw);
    let observed = game.observe(Viewer::Seat(a)).unwrap();
    assert!(observed.stack.is_empty());
    assert_eq!(41, observed.player(a).unwrap().life);
    assert_eq!(
        Some("Mountain"),
        observed.player(a).unwrap().hand[0].name.as_deref()
    );
    assert_eq!(Some(a), game.decision_owner());
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn counterspell_uses_the_live_lower_spell_binding_in_the_response_window() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (_, mut game) = mechanic_game(
        "counterspell-live-response",
        &[
            ("Shock", a, Zone::Hand),
            ("Mountain", a, Zone::Battlefield),
            ("Counterspell", b, Zone::Hand),
            ("Island", b, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
        ],
        2,
        a,
    );
    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    cast_named(&mut game, a, "Shock", Some(Target::Player { seat: b }));
    let lower = game.observe(Viewer::Spectator).unwrap().stack[0].id;
    run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    for _ in 0..2 {
        run(&mut game, |action| {
            matches!(action, Action::Activate { .. })
        });
    }
    let issued = decision(&game);
    let counter = issued
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Cast { .. }))
        .unwrap();
    let before_quote = serde_json::to_vec(&game.snapshot()).unwrap();
    let unauthorized = PaymentQuoteRequest {
        expected_revision: issued.revision,
        decision_id: issued.id,
        offer_id: counter.id,
        prefix: Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: a },
                }],
            }],
        },
    };
    assert_eq!(
        ErrorCode::InvalidSelection,
        game.quote_payment(Viewer::Seat(b), &unauthorized)
            .unwrap_err()
            .code
    );
    assert_eq!(before_quote, serde_json::to_vec(&game.snapshot()).unwrap());
    cast_named(
        &mut game,
        b,
        "Counterspell",
        Some(Target::Stack { stack: lower }),
    );
    let top = game
        .observe(Viewer::Spectator)
        .unwrap()
        .stack
        .last()
        .unwrap()
        .id;
    assert_ne!(lower, top);
    let resolved = pass_round(&mut game, [b, a]);
    assert!(resolved.events.iter().any(|event| matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackCountered { stack, by }) if stack == lower && by == top
    )));
    assert!(
        !resolved
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { .. }))
    );
    let after = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(40, after.player(b).unwrap().life);
    assert!(after.stack.is_empty());
    assert_eq!(
        Some("Shock"),
        after.player(a).unwrap().graveyard[0].name.as_deref()
    );
    assert_eq!(
        Some("Counterspell"),
        after.player(b).unwrap().graveyard[0].name.as_deref()
    );
    assert_eq!(Some(a), game.decision_owner());
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn raid_bombardment_preserves_two_distinct_recipients_through_a_response() {
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let order = [b, c, d, a];
    let (catalog, mut game) = mechanic_game(
        "raid-declared-recipients",
        &[
            ("Raid Bombardment", b, Zone::Battlefield),
            ("Runeclaw Bear", b, Zone::Battlefield),
            ("Runeclaw Bear", b, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
            ("Unsummon", b, Zone::Hand),
        ],
        4,
        b,
    );
    let board = game.observe(Viewer::Spectator).unwrap();
    let bears = board
        .player(b)
        .unwrap()
        .battlefield
        .iter()
        .filter(|card| card.name.as_deref() == Some("Runeclaw Bear"))
        .map(|card| card.reference)
        .collect::<Vec<_>>();
    pass_round(&mut game, order);
    pass_round(&mut game, order);
    let attack = command(
        &game,
        |action| *action == Action::DeclareAttackers,
        vec![
            ChoiceInput {
                slot: declaration_slot_id(bears[0]),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: c },
                }],
            },
            ChoiceInput {
                slot: declaration_slot_id(bears[1]),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: d },
                }],
            },
        ],
    );
    let declaration = game.submit(&attack).unwrap();
    assert!(
        !declaration
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { .. }))
    );
    assert!(game.observe(Viewer::Seat(c)).unwrap().decision.is_none());
    assert!(
        game.observe(Viewer::Seat(b))
            .unwrap()
            .equivalent_trigger_order()
            .is_none()
    );
    let waiting = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut game = Game::restore(catalog, serde_json::from_slice(&waiting).unwrap()).unwrap();
    let prompt = decision(&game);
    let [offer] = prompt.offers.as_slice() else {
        panic!("expected one trigger-order offer")
    };
    let [slot] = offer.choices.as_slice() else {
        panic!("expected a trigger-order slot")
    };
    assert_eq!("trigger_order", slot.id);
    assert_eq!(2, slot.min);
    assert_eq!(2, slot.options.len());
    let mut values = slot.options.clone();
    values.reverse();
    let ChoiceValue::Option { id: expected_top } = &values[1] else {
        panic!("expected a trigger option")
    };
    let expected_top = expected_top.clone();
    let reorder = command(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "trigger_order".into(),
            values,
        }],
    );
    game.submit(&reorder).unwrap();
    let snapshot = game.snapshot();
    let entries = _quorune_rules_native::game::scheduler::stack(snapshot.state());
    assert_eq!(2, entries.len());
    let top = entries.last().unwrap();
    assert_eq!(
        expected_top,
        format!("trigger:{}", top.trigger_occurrence.unwrap().id.0)
    );
    let TriggerContext::Attack {
        attacker,
        recipient: AttackRecipient::Player(first_recipient),
        ..
    } = top.trigger_context
    else {
        panic!("Raid lost the exact declared attack context")
    };
    let TriggerContext::Attack {
        recipient: AttackRecipient::Player(second_recipient),
        ..
    } = entries[0].trigger_context
    else {
        panic!("Raid lost the other declared attack context")
    };
    assert_ne!(first_recipient, second_recipient);

    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    cast_named(
        &mut game,
        b,
        "Unsummon",
        Some(Target::Object { object: attacker }),
    );
    let response = pass_round(&mut game, order);
    assert!(
        !response
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { .. }))
    );
    assert!(game.snapshot().state().object(attacker).is_err());
    let first = pass_round(&mut game, order);
    assert!(first.events.iter().any(|event| matches!(event.kind,
        EventKind::Damage { target: DamageTarget::Player(seat), dealt: 1, combat: false, .. } if seat == first_recipient
    )));
    let second = pass_round(&mut game, order);
    assert!(second.events.iter().any(|event| matches!(event.kind,
        EventKind::Damage { target: DamageTarget::Player(seat), dealt: 1, combat: false, .. } if seat == second_recipient
    )));
    let view = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(39, view.player(c).unwrap().life);
    assert_eq!(39, view.player(d).unwrap().life);
    assert!(view.stack.is_empty());
    assert_eq!(Some(b), game.decision_owner());
    assert_eq!(Step::DeclareAttackers, view.turn.step);
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn triggered_targets_are_nominated_from_the_live_offer_and_rechecked_on_resolution() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = mechanic_game(
        "targeted-entry-nomination",
        &[
            ("Man-o'-War", a, Zone::Hand),
            ("Island", a, Zone::Battlefield),
            ("Island", a, Zone::Battlefield),
            ("Island", a, Zone::Battlefield),
            ("Runeclaw Bear", b, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
            ("Unsummon", b, Zone::Hand),
        ],
        2,
        a,
    );
    let chosen = game
        .observe(Viewer::Spectator)
        .unwrap()
        .player(b)
        .unwrap()
        .battlefield
        .iter()
        .find(|item| item.name.as_deref() == Some("Runeclaw Bear"))
        .unwrap()
        .reference;
    for _ in 0..3 {
        run(&mut game, |action| {
            matches!(action, Action::Activate { .. })
        });
    }
    cast_named(&mut game, a, "Man-o'-War", None);
    pass_round(&mut game, [a, b]);
    assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
    assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut game = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
    let target = |object| {
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        }]
    };
    let mut stale = chosen;
    stale.incarnation += 1;
    let denied = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        target(stale),
    );
    assert_eq!(
        ErrorCode::InvalidSelection,
        game.submit(&denied).unwrap_err().code
    );
    assert_eq!(held, serde_json::to_vec(&game.snapshot()).unwrap());
    let authorized = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        target(chosen),
    );
    game.submit(&authorized).unwrap();
    let entered = game.observe(Viewer::Spectator).unwrap();
    let nominated = entered.stack[0].id;
    assert_eq!(
        vec![Target::Object { object: chosen }],
        entered.stack[0].targets
    );
    run(&mut game, |action| *action == Action::Pass);
    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    cast_named(
        &mut game,
        b,
        "Unsummon",
        Some(Target::Object { object: chosen }),
    );
    pass_round(&mut game, [b, a]);
    let finished = pass_round(&mut game, [a, b]);
    assert!(finished.events.iter().any(|event| matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == nominated
    )));
    let after = game.observe(Viewer::Seat(b)).unwrap();
    assert_eq!(1, after.player(b).unwrap().hand_count);
    assert_eq!(
        Some("Runeclaw Bear"),
        after.player(b).unwrap().hand[0].name.as_deref()
    );
    assert!(after.stack.is_empty());
    assert_eq!(Some(a), game.decision_owner());
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn paid_mind_stone_activation_keeps_its_original_source_after_sacrifice() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = mechanic_game(
        "mind-stone-activation-response",
        &[
            ("Mind Stone", a, Zone::Battlefield),
            ("Mountain", a, Zone::Battlefield),
            ("Shock", a, Zone::Library),
            ("Counterspell", b, Zone::Hand),
            ("Island", b, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
        ],
        2,
        a,
    );
    let observed = game.observe(Viewer::Spectator).unwrap();
    let permanent = |name| {
        observed
            .player(a)
            .unwrap()
            .battlefield
            .iter()
            .find(|card| card.name.as_deref() == Some(name))
            .unwrap()
            .reference
    };
    let stone = permanent("Mind Stone");
    let land = permanent("Mountain");
    run(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
    );
    run(&mut game, |action| {
        let Action::Activate { source, ability } = action else {
            return false;
        };
        *source == stone
            && catalog.ability(ability).is_some_and(|definition| {
                definition.instructions.iter().any(|operation| {
                    matches!(
                        operation,
                        _quorune_rules_native::game::artifacts::Operation::Draw { amount: 1 }
                    )
                })
            })
    });
    let snapshot = game.snapshot();
    let [entry] = _quorune_rules_native::game::scheduler::stack(snapshot.state()) else {
        panic!("paid non-mana activation must use the stack")
    };
    assert_eq!(
        _quorune_rules_native::game::scheduler::StackKind::ActivatedAbility,
        entry.object.kind
    );
    assert_eq!(Some(stone), entry.object.source);
    assert!(snapshot.state().object(stone).is_err());
    assert_eq!(
        0,
        game.observe(Viewer::Seat(a))
            .unwrap()
            .player(a)
            .unwrap()
            .hand_count
    );
    let mut game = Game::restore(
        catalog,
        serde_json::from_slice(&serde_json::to_vec(&snapshot).unwrap()).unwrap(),
    )
    .expect("paid activation restores with the old source incarnation");
    run(&mut game, |action| *action == Action::Pass);
    let offered = decision(&game);
    assert_eq!(b, offered.actor);
    assert!(
        !offered
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { .. }))
    );
    run(&mut game, |action| *action == Action::Pass);
    let after = game.observe(Viewer::Seat(a)).unwrap();
    assert_eq!(
        Some("Shock"),
        after.player(a).unwrap().hand[0].name.as_deref()
    );
    assert_eq!(
        Some("Mind Stone"),
        after.player(a).unwrap().graveyard[0].name.as_deref()
    );
    assert_eq!(Some(a), game.decision_owner());
    assert!(after.stack.is_empty());
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V2 artifact"]
fn equivalent_raid_order_is_a_private_suggestion_and_keeps_six_stack_items() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let mut cards = vec![("Raid Bombardment", a, Zone::Battlefield)];
    cards.extend(std::iter::repeat_n(
        ("Runeclaw Bear", a, Zone::Battlefield),
        6,
    ));
    let (_, mut game) = mechanic_game("raid-equivalent-order", &cards, 2, a);
    let creatures = game
        .observe(Viewer::Spectator)
        .unwrap()
        .player(a)
        .unwrap()
        .battlefield
        .iter()
        .filter(|card| card.name.as_deref() == Some("Runeclaw Bear"))
        .map(|card| card.reference)
        .collect::<Vec<_>>();
    pass_round(&mut game, [a, b]);
    pass_round(&mut game, [a, b]);
    let declare = command(
        &game,
        |action| *action == Action::DeclareAttackers,
        creatures
            .into_iter()
            .map(|source| ChoiceInput {
                slot: declaration_slot_id(source),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: b },
                }],
            })
            .collect(),
    );
    game.submit(&declare).unwrap();
    let owner = game.observe(Viewer::Seat(a)).unwrap();
    let opponent = game.observe(Viewer::Seat(b)).unwrap();
    let spectator = game.observe(Viewer::Spectator).unwrap();
    assert!(opponent.equivalent_trigger_order().is_none());
    assert!(spectator.equivalent_trigger_order().is_none());
    let owner_prompt = owner.decision.as_ref().unwrap();
    let [slot] = owner_prompt.offers[0].choices.as_slice() else {
        panic!("expected trigger-order slot")
    };
    let suggestion = owner
        .equivalent_trigger_order()
        .expect("same-recipient declarative damage has a suggested order")
        .to_vec();
    assert_eq!(6, suggestion.len());
    assert_eq!(slot.options, suggestion);
    assert!(owner.stack.is_empty());
    let apply = command(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "trigger_order".into(),
            values: suggestion,
        }],
    );
    game.submit(&apply).unwrap();
    let public = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(6, public.stack.len());
    assert_eq!(
        6,
        public
            .stack
            .iter()
            .map(|entry| entry.id)
            .collect::<std::collections::BTreeSet<_>>()
            .len()
    );
    pass_round(&mut game, [a, b]);
    let after_one = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(5, after_one.stack.len());
    assert_eq!(39, after_one.player(b).unwrap().life);
    assert_eq!(Some(a), game.decision_owner());
}

fn priority_control_fixture(cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog(),
        Fixture {
            game_id: "native-priority-control".into(),
            seed: 5942,
            first_player: SeatId(0),
            config: GameConfig {
                priority_controls: true,
                ..GameConfig::default()
            },
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

#[test]
fn scoped_hold_edit_keeps_the_current_grant_and_explicit_pass_advances() {
    use _quorune_rules_native::game::scheduler::{
        PriorityEdit, PriorityHoldView, PriorityWindowOutcome,
    };
    use _quorune_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

    let [a, b] = [SeatId(0), SeatId(1)];
    let mut game = priority_control_fixture(Vec::new());
    let original = decision(&game);
    let edit = PriorityEdit {
        expected_policy_revision: 0,
        request_id: "1".repeat(32),
        holds: PriorityHoldView {
            preserve_empty: false,
            steps: vec![HoldStop::Step(PolicyStep::PrecombatMain)],
            seat_steps: Vec::new(),
            resume_turn_after: None,
            concede_on_return: false,
        },
    };
    let receipt = game.edit_priority(Viewer::Seat(b), &edit).unwrap();
    assert_eq!(1, receipt.policy_revision);
    assert_eq!(original.revision, receipt.applies_after.state_revision);
    assert_eq!(original, decision(&game));
    let before_conflict = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(receipt, game.edit_priority(Viewer::Seat(b), &edit).unwrap());
    assert_eq!(
        before_conflict,
        serde_json::to_vec(&game.snapshot()).unwrap()
    );
    let conflict = PriorityEdit {
        request_id: "2".repeat(32),
        ..edit
    };
    assert_eq!(
        ErrorCode::StaleRevision,
        game.edit_priority(Viewer::Seat(b), &conflict)
            .unwrap_err()
            .code
    );
    assert_eq!(
        before_conflict,
        serde_json::to_vec(&game.snapshot()).unwrap()
    );

    run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    assert_eq!(Step::PrecombatMain, step(&game));
    let resumed = run(&mut game, |action| *action == Action::Pass);
    assert!(resumed.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            outcome: PriorityWindowOutcome::AutoEmpty,
            ..
        })
    )));
    assert_eq!(Step::PostcombatMain, step(&game));
    assert_eq!(Some(a), game.decision_owner());
}

#[test]
fn no_response_yield_reopens_for_a_meaningful_current_activation() {
    use _quorune_rules_native::game::scheduler::PriorityWindowOutcome;
    use _quorune_rules_native::priority::yield_policy::YieldInvalidation;

    let b = SeatId(1);
    let mut game = priority_control_fixture(vec![
        FixtureCard {
            definition: LIGHTNING_BOLT.into(),
            owner: b,
            controller: b,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        },
        FixtureCard {
            definition: MOUNTAIN.into(),
            owner: b,
            controller: b,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        },
    ]);
    run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    assert!(
        decision(&game)
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Activate { .. }))
    );
    let pass = command(
        &game,
        |action| *action == Action::Pass,
        vec![ChoiceInput {
            slot: "yield".into(),
            values: vec![ChoiceValue::Option {
                id: "auto_if_no_response".into(),
            }],
        }],
    );
    let resumed = game.submit(&pass).unwrap();
    assert_eq!(Some(b), game.decision_owner());
    assert_eq!(Step::BeginningCombat, step(&game));
    assert!(
        resumed
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Scheduler(
        SchedulerEvent::PriorityOpportunity { seat, outcome: PriorityWindowOutcome::Issued,
            yield_invalidation: Some(YieldInvalidation::ActionChange | YieldInvalidation::PublicChange), .. }
    ) if seat == b))
    );
}

#[test]
fn auto_pass_reaches_the_real_commander_choice_without_answering_it() {
    use _quorune_rules_native::game::scheduler::PriorityWindowOutcome;

    let [a, b] = [SeatId(0), SeatId(1)];
    let mut game = priority_control_fixture(
        [
            (LIGHTNING_BOLT, a, Zone::Hand, false),
            (MOUNTAIN, a, Zone::Battlefield, false),
            (ISAMARU, b, Zone::Battlefield, true),
        ]
        .into_iter()
        .map(|(definition, owner, zone, commander)| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            commander,
            tapped: false,
        })
        .collect(),
    );
    let target = game
        .observe(Viewer::Spectator)
        .unwrap()
        .player(b)
        .unwrap()
        .battlefield[0]
        .reference;
    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    let cast = command(
        &game,
        |action| matches!(action, Action::Cast { .. }),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: target },
            }],
        }],
    );
    // Both pilots have pass-only windows after the paid cast. The same
    // accepted command can automatically finish that round and suspend.
    let answered = game.submit(&cast).unwrap();
    assert_eq!(cast.expected_revision + 1, answered.revision);
    assert!(
        answered
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Scheduler(
        SchedulerEvent::PriorityOpportunity { seat, outcome: PriorityWindowOutcome::AutoEmpty, .. }
    ) if seat == b))
    );
    let pending = decision(&game);
    assert_eq!(b, pending.actor);
    assert!(
        pending
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::CommanderZone { .. }))
    );
    assert!(
        !pending
            .offers
            .iter()
            .any(|offer| offer.action == Action::Pass)
    );
    assert!(game.observe(Viewer::Seat(a)).unwrap().decision.is_none());
    let after = game.observe(Viewer::Spectator).unwrap();
    assert_eq!(1, after.player(b).unwrap().graveyard.len());
    assert!(after.player(b).unwrap().command.is_empty());
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V4 artifact"]
fn opt_holds_one_private_scry_and_does_not_draw_before_its_authorized_reply() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V4",
        "private-opt-continues-once",
        &[
            ("Opt", a, Zone::Hand),
            ("Island", a, Zone::Battlefield),
            ("Mountain", a, Zone::Library),
            ("Forest", a, Zone::Library),
        ],
        2,
        a,
        GameConfig::default(),
    );
    let original = game.snapshot();
    let library = original.state().objects_in(a, Zone::Library);
    let inspected = original
        .state()
        .card(*library.last().unwrap())
        .unwrap()
        .reference();
    let next = original
        .state()
        .card(library[0])
        .unwrap()
        .definition
        .clone();

    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    cast_named(&mut game, a, "Opt", None);
    let settled = pass_round(&mut game, [a, b]);
    assert!(
        !settled
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::CardDrawn { .. }))
    );
    assert_eq!(Some(a), game.decision_owner());
    let prompt = decision(&game);
    let [offer] = prompt.offers.as_slice() else {
        panic!("one held private choice")
    };
    assert_eq!(Action::Choose, offer.action);
    assert_eq!(2, offer.choices.len());
    for id in ["scry_top", "scry_bottom"] {
        let lane = offer.choices.iter().find(|slot| slot.id == id).unwrap();
        assert_eq!(
            lane.options,
            [ChoiceValue::Target {
                target: Target::Object { object: inspected }
            }]
        );
    }
    let public = game.observe(Viewer::Spectator).unwrap();
    let opponent = game.observe(Viewer::Seat(b)).unwrap();
    assert!(public.decision.is_none() && opponent.decision.is_none());
    assert!(public.visible_card(inspected).is_none());
    assert!(opponent.visible_card(inspected).is_none());

    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut unstamped: Value = serde_json::from_slice(&saved).unwrap();
    unstamped["state"]["scheduler"]["pending"]
        .as_object_mut()
        .unwrap()
        .remove("issued_revision")
        .expect("V4 issues an explicit revision");
    assert_eq!(
        ErrorCode::InvalidState,
        Game::restore(catalog.clone(), serde_json::from_value(unstamped).unwrap())
            .err()
            .unwrap()
            .code
    );
    let mut game = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
    game.fork_timeline(52).unwrap();
    assert_eq!(prompt, decision(&game));
    let mut old_incarnation = inspected;
    old_incarnation.incarnation += 1;
    let answer = |object| ChoiceInput {
        slot: "scry_bottom".into(),
        values: vec![ChoiceValue::Target {
            target: Target::Object { object },
        }],
    };
    let stale = command(
        &game,
        |action| *action == Action::Choose,
        vec![answer(old_incarnation)],
    );
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        ErrorCode::InvalidSelection,
        game.submit(&stale).unwrap_err().code
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());
    let accepted = command(
        &game,
        |action| *action == Action::Choose,
        vec![answer(inspected)],
    );
    let mut foreign = accepted.clone();
    foreign.pilot = b;
    assert_eq!(
        ErrorCode::ForeignPilot,
        game.submit(&foreign).unwrap_err().code
    );
    assert_eq!(before, serde_json::to_vec(&game.snapshot()).unwrap());

    let finished = game.submit(&accepted).unwrap();
    assert_eq!(
        1,
        finished
            .events
            .iter()
            .filter(|event| matches!(event.kind,
                EventKind::CardDrawn { seat, .. } if seat == a
            ))
            .count()
    );
    let view = game.observe(Viewer::Seat(a)).unwrap();
    assert!(view.stack.is_empty());
    assert_eq!(Some(a), game.decision_owner());
    let hand = &view.player(a).unwrap().hand;
    assert_eq!(1, hand.len());
    assert_eq!(Some(next.as_str()), hand[0].definition.as_deref());
    let recorded = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        ErrorCode::StaleRevision,
        game.submit(&accepted).unwrap_err().code
    );
    assert_eq!(recorded, serde_json::to_vec(&game.snapshot()).unwrap());
}

#[test]
fn timeline_fork_keeps_pending_priority_and_retires_transient_controls() {
    use _quorune_rules_native::game::scheduler::{PriorityEdit, PriorityHoldView};
    use _quorune_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

    let a = SeatId(0);
    let mut game = priority_control_fixture(Vec::new());
    let pending = decision(&game);
    let edit = PriorityEdit {
        expected_policy_revision: 0,
        request_id: "4".repeat(32),
        holds: PriorityHoldView {
            preserve_empty: true,
            steps: vec![HoldStop::Step(PolicyStep::Upkeep)],
            seat_steps: Vec::new(),
            resume_turn_after: Some(1),
            concede_on_return: true,
        },
    };
    let recorded = game.edit_priority(Viewer::Seat(a), &edit).unwrap();
    let original = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        ErrorCode::StaleRevision,
        game.fork_timeline(0).unwrap_err().code
    );
    assert_eq!(original, serde_json::to_vec(&game.snapshot()).unwrap());

    game.fork_timeline(94).unwrap();
    assert_eq!(pending, decision(&game));
    let rebased = game.priority_status(Viewer::Seat(a)).unwrap();
    assert_eq!(recorded.policy_revision, rebased.policy_revision);
    assert_eq!(pending.revision, rebased.applies_after.state_revision);
    assert!(rebased.request_id.is_none());
    let holds = rebased.holds.unwrap();
    assert!(holds.preserve_empty);
    assert_eq!(edit.holds.steps, holds.steps);
    assert_eq!(None, holds.resume_turn_after);
    assert!(!holds.concede_on_return);

    let rebased_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let error = game.edit_priority(Viewer::Seat(a), &edit).unwrap_err();
    assert_eq!(ErrorCode::StaleRevision, error.code);
    assert_eq!(rebased_bytes, serde_json::to_vec(&game.snapshot()).unwrap());
    let mut restored =
        Game::restore(catalog(), serde_json::from_slice(&rebased_bytes).unwrap()).unwrap();
    assert_eq!(pending, decision(&restored));
    assert_eq!(
        rebased_bytes,
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
    assert_eq!(
        ErrorCode::StaleRevision,
        restored.fork_timeline(94).unwrap_err().code
    );
    assert_eq!(
        rebased_bytes,
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}

#[test]
fn trusted_pilot_reuses_only_the_current_issuance_and_matches_fresh_submit() {
    use _quorune_rules_native::game::policy::{PilotError, Policy};
    use _quorune_rules_native::game::scheduler::{PriorityEdit, PriorityHoldView};
    use _quorune_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

    let [a, b] = [SeatId(0), SeatId(1)];
    let mut game = priority_control_fixture(Vec::new());
    let original = decision(&game);
    let edit = PriorityEdit {
        expected_policy_revision: 0,
        request_id: "8".repeat(32),
        holds: PriorityHoldView {
            preserve_empty: true,
            steps: vec![HoldStop::Step(PolicyStep::PrecombatMain)],
            seat_steps: Vec::new(),
            resume_turn_after: None,
            concede_on_return: false,
        },
    };
    game.edit_priority(Viewer::Seat(b), &edit).unwrap();
    game.fork_timeline(88).unwrap();
    assert_eq!(original, decision(&game));

    let checkpoint = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut direct =
        Game::restore(catalog(), serde_json::from_slice(&checkpoint).unwrap()).unwrap();
    let mut policy = Policy::new(a, 5942);
    assert!(matches!(
        game.submit_pilot_with_command(b, &mut policy),
        Err(PilotError::Authority(error)) if error.code == ErrorCode::ForeignPilot
    ));
    assert_eq!(checkpoint, serde_json::to_vec(&game.snapshot()).unwrap());

    let select = || game.submit_pilot_with_command(a, &mut policy);
    #[cfg(feature = "native-profile")]
    let (selected, pilot_profile) = _quorune_rules_native::game::profile::capture(select).unwrap();
    #[cfg(not(feature = "native-profile"))]
    let selected = {
        let mut select = select;
        select()
    };
    let (accepted, pilot) = selected.unwrap().unwrap();
    let pass = original
        .offers
        .iter()
        .find(|offer| offer.action == Action::Pass)
        .unwrap();
    assert_eq!(pass.id, accepted.offer_id);
    assert_eq!(original.id, accepted.decision_id);
    assert_eq!(original.revision, accepted.expected_revision);

    #[cfg(feature = "native-profile")]
    let (fresh, direct_profile) =
        _quorune_rules_native::game::profile::capture(|| direct.submit(&accepted)).unwrap();
    #[cfg(not(feature = "native-profile"))]
    let fresh = direct.submit(&accepted);
    let fresh = fresh.unwrap();
    assert_eq!(fresh.revision, pilot.revision);
    assert_eq!(fresh.events, pilot.events);
    assert_eq!(Some(b), game.decision_owner());
    let settled = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(settled, serde_json::to_vec(&direct.snapshot()).unwrap());
    assert_eq!(
        ErrorCode::StaleRevision,
        game.submit(&accepted).unwrap_err().code
    );
    assert_eq!(settled, serde_json::to_vec(&game.snapshot()).unwrap());

    #[cfg(feature = "native-profile")]
    {
        use _quorune_rules_native::game::profile::Profile;
        let calls = |profile: &Profile, suffix: &[&str]| -> u64 {
            assert_eq!(0, profile.omitted_spans);
            profile
                .paths
                .iter()
                .filter(|row| row.scopes.ends_with(suffix))
                .map(|row| row.calls)
                .sum()
        };
        assert_eq!(
            1,
            calls(&pilot_profile, &["scheduler.decision", "actions.offers"])
        );
        assert_eq!(
            1,
            calls(
                &pilot_profile,
                &["scheduler.submit", "scheduler.validate_issued"]
            )
        );
        assert_eq!(
            0,
            calls(&pilot_profile, &["scheduler.submit", "actions.offers"])
        );
        assert_eq!(
            1,
            calls(&direct_profile, &["scheduler.submit", "actions.offers"])
        );
        assert_eq!(0, calls(&direct_profile, &["scheduler.validate_issued"]));
    }
}

#[test]
#[ignore = "requires the approved NP_NATIVE_GAME_PACK_V4 artifact"]
fn ordinary_mana_can_be_skipped_but_an_attached_mana_observer_keeps_the_window() {
    use _quorune_rules_native::game::scheduler::PriorityWindowOutcome;
    let [a, b] = [SeatId(0), SeatId(1)];
    let (_, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V4",
        "priority-meaningful-mana-observer",
        &[
            ("Wild Growth", a, Zone::Hand),
            ("Forest", a, Zone::Battlefield),
            ("Forest", b, Zone::Battlefield),
        ],
        2,
        a,
        GameConfig {
            priority_controls: true,
            ..GameConfig::default()
        },
    );
    let early = run(&mut game, |action| *action == Action::Pass);
    assert!(
        early
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Scheduler(
        SchedulerEvent::PriorityOpportunity { seat, outcome: PriorityWindowOutcome::AutoEmpty, .. }
    ) if seat == b))
    );
    assert_eq!(Some(a), game.decision_owner());
    assert_eq!(Step::PostcombatMain, step(&game));

    let land = game
        .observe(Viewer::Spectator)
        .unwrap()
        .player(b)
        .unwrap()
        .battlefield[0]
        .reference;
    run(&mut game, |action| {
        matches!(action, Action::Activate { .. })
    });
    cast_named(
        &mut game,
        a,
        "Wild Growth",
        Some(Target::Object { object: land }),
    );
    for _ in 0..2 {
        if game.observe(Viewer::Spectator).unwrap().stack.is_empty() {
            break;
        }
        run(&mut game, |action| *action == Action::Pass);
    }
    assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
    assert_eq!(Some(a), game.decision_owner());
    let held = game.snapshot();
    assert!(!held.state().object(land).unwrap().attachments.is_empty());
    let later = run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    assert!(decision(&game).offers.iter().any(|offer| {
        matches!(offer.action, Action::Activate { source, .. } if source == land)
    }));
    assert!(
        later
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Scheduler(
        SchedulerEvent::PriorityOpportunity { seat, outcome: PriorityWindowOutcome::Issued, .. }
    ) if seat == b))
    );
}
// Merge into the existing game_scheduler integration target when the exact
// shared M2.3 artifact is admitted. These use already-exported Game helpers.

#[test]
#[ignore = "requires the approved scheduler continuation artifact"]
fn time_warp_replays_latest_extra_before_older_and_keeps_the_normal_anchor() {
    let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
    let mut cards = vec![("Time Warp", a, Zone::Hand); 2];
    cards.extend(std::iter::repeat_n(("Island", a, Zone::Battlefield), 10));
    for seat in [a, b, c] {
        cards.extend(std::iter::repeat_n(("Island", seat, Zone::Library), 4));
    }
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V5",
        "time-warp-agenda",
        &cards,
        3,
        a,
        GameConfig::default(),
    );
    for seat in [b, c] {
        cast_named(&mut game, a, "Time Warp", Some(Target::Player { seat }));
        pass_round(&mut game, [a, b, c]);
        assert_eq!(Some(a), game.decision_owner());
    }
    let checkpoint = serde_json::to_vec(&game.snapshot()).unwrap();
    let original: Value = serde_json::from_slice(&checkpoint).unwrap();
    let mut omitted = original.clone();
    let newest = omitted["state"]["scheduler"]["turn_agenda"]["extra"]
        .as_array_mut()
        .unwrap()
        .pop()
        .unwrap();
    let reject = |saved| {
        let error = Game::restore(catalog.clone(), serde_json::from_value(saved).unwrap())
            .err()
            .expect("tampered agenda must be rejected");
        assert_eq!(ErrorCode::InvalidState, error.code);
    };
    reject(omitted);
    let mut stale_normal = original;
    stale_normal["state"]["scheduler"]["turn_agenda"]["last_normal"] = json!(b.0);
    reject(stale_normal);
    let mut leaving = Game::restore(
        catalog.clone(),
        serde_json::from_slice(&checkpoint).unwrap(),
    )
    .unwrap();
    pass_round(&mut leaving, [a, b]);
    assert_eq!(Some(c), leaving.decision_owner());
    let concede = command(
        &leaving,
        |action| *action == Action::Concede,
        vec![ChoiceInput {
            slot: "concede".into(),
            values: vec![ChoiceValue::Option {
                id: "confirm".into(),
            }],
        }],
    );
    leaving.submit(&concede).unwrap();
    let mut leaving = Game::restore(catalog.clone(), leaving.snapshot()).unwrap();
    let mut retired_c = false;
    let mut begun_b = false;
    for _ in 0..20 {
        let passed = run(&mut leaving, |action| *action == Action::Pass);
        for event in passed.events {
            match event.kind {
                EventKind::Scheduler(SchedulerEvent::ExtraTurnDeparted { entry }) => {
                    assert_eq!(entry.player, c);
                    retired_c = true;
                }
                EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) => {
                    assert_eq!((b, 2), (active, number));
                    begun_b = true;
                }
                _ => {}
            }
        }
        if begun_b {
            break;
        }
    }
    assert!(retired_c && begun_b);
    Game::restore(catalog.clone(), leaving.snapshot()).unwrap();
    let mut restored = Game::restore(
        catalog.clone(),
        serde_json::from_slice(&checkpoint).unwrap(),
    )
    .unwrap();
    let mut beginnings = Vec::new();
    for _ in 0..105 {
        let reply = command(&game, |action| *action == Action::Pass, Vec::new());
        let observed = game.submit(&reply).unwrap();
        let replayed = restored.submit(&reply).unwrap();
        assert_eq!(observed.revision, replayed.revision);
        assert_eq!(observed.events, replayed.events);
        for event in observed.events {
            if let EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number, .. }) =
                event.kind
            {
                beginnings.push((active, number));
                if beginnings.len() == 2 {
                    let mut repeated = serde_json::to_value(game.snapshot()).unwrap();
                    repeated["state"]["scheduler"]["turn_agenda"]["extra"]
                        .as_array_mut()
                        .unwrap()
                        .push(newest.clone());
                    reject(repeated);
                }
            }
        }
        if beginnings.len() == 4 {
            break;
        }
    }
    assert_eq!([(c, 2), (b, 3), (b, 4), (c, 5)], beginnings.as_slice());
    let final_snapshot = game.snapshot();
    let state = final_snapshot.state();
    assert_eq!(1, state.player(a).unwrap().turns_begun);
    assert_eq!(2, state.player(b).unwrap().turns_begun);
    assert_eq!(2, state.player(c).unwrap().turns_begun);
    assert_eq!(
        serde_json::to_vec(&final_snapshot).unwrap(),
        serde_json::to_vec(&restored.snapshot()).unwrap()
    );
}

#[test]
#[ignore = "requires the approved scheduler continuation artifact"]
fn shock_land_waits_for_the_owner_before_life_land_quota_and_entry_change() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V5",
        "breeding-pool-entry-owner",
        &[("Breeding Pool", a, Zone::Hand)],
        2,
        a,
        GameConfig::default(),
    );
    let source = game
        .observe(Viewer::Seat(a))
        .unwrap()
        .player(a)
        .unwrap()
        .hand[0]
        .reference;
    run(
        &mut game,
        |action| matches!(action, Action::PlayLand { source: offered } if *offered == source),
    );
    assert_eq!(Some(a), game.decision_owner());
    let pending = game.snapshot();
    assert_eq!(1, pending.state().player(a).unwrap().land_plays_remaining);
    assert_eq!(40, pending.state().player(a).unwrap().life);
    assert_eq!(Zone::Hand, pending.state().object(source).unwrap().zone);
    assert!(
        game.observe(Viewer::Seat(b))
            .unwrap()
            .visible_card(source)
            .is_none()
    );
    assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
    let before = serde_json::to_vec(&pending).unwrap();
    for (option, life, tapped) in [("pay_life", 38, false), ("enter_tapped", 40, true)] {
        let mut restored =
            Game::restore(catalog.clone(), serde_json::from_slice(&before).unwrap()).unwrap();
        let reply = command(
            &restored,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "entry_life".into(),
                values: vec![ChoiceValue::Option { id: option.into() }],
            }],
        );
        let mut wrong = reply.clone();
        wrong.pilot = b;
        assert_eq!(
            ErrorCode::ForeignPilot,
            restored.submit(&wrong).unwrap_err().code
        );
        assert_eq!(before, serde_json::to_vec(&restored.snapshot()).unwrap());
        restored.submit(&reply).unwrap();
        assert_eq!(Some(a), restored.decision_owner());
        let end = restored.snapshot();
        assert_eq!(life, end.state().player(a).unwrap().life);
        assert_eq!(0, end.state().player(a).unwrap().land_plays_remaining);
        let arrived = end.state().card(source.id).unwrap();
        assert_eq!(Zone::Battlefield, arrived.zone);
        assert_eq!(tapped, arrived.tapped);
        assert_ne!(source, arrived.reference());
        assert_eq!(
            ErrorCode::StaleRevision,
            restored.submit(&reply).unwrap_err().code
        );
    }
}

#[test]
#[ignore = "requires the approved scheduler continuation artifact"]
fn coldsteel_heart_uses_the_issued_color_after_a_real_entry_restore() {
    use _quorune_rules_native::game::artifacts::ManaColor;
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V5",
        "coldsteel-ordinary-entry",
        &[
            ("Coldsteel Heart", a, Zone::Hand),
            ("Island", a, Zone::Battlefield),
            ("Island", a, Zone::Battlefield),
            ("Plains", a, Zone::Library),
            ("Plains", b, Zone::Library),
        ],
        2,
        a,
        GameConfig::default(),
    );
    cast_named(&mut game, a, "Coldsteel Heart", None);
    pass_round(&mut game, [a, b]);
    assert_eq!(1, game.observe(Viewer::Spectator).unwrap().stack.len());
    assert_eq!(Some(a), game.decision_owner());
    let held = game.snapshot();
    let origin = &_quorune_rules_native::game::scheduler::stack(held.state())[0];
    let saved = serde_json::to_vec(&held).unwrap();
    let mut restored = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
    let reply = |game: &Game, id: &str| {
        command(
            game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "entry_color".into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        )
    };
    assert_eq!(
        ErrorCode::InvalidSelection,
        restored.submit(&reply(&restored, "C")).unwrap_err().code
    );
    assert_eq!(saved, serde_json::to_vec(&restored.snapshot()).unwrap());
    let completed = restored.submit(&reply(&restored, "U")).unwrap();
    let view = restored.observe(Viewer::Seat(a)).unwrap();
    let permanent = view
        .player(a)
        .unwrap()
        .battlefield
        .iter()
        .find(|card| card.name.as_deref() == Some("Coldsteel Heart"))
        .unwrap();
    assert!(permanent.tapped);
    assert!(view.stack.is_empty());
    let object = permanent.reference;
    let (terminal, conclusion) = completed
        .events
        .iter()
        .find_map(|event| match &event.kind {
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) => {
                Some((event.cause.unwrap(), conclusion))
            }
            _ => None,
        })
        .expect("schema V5 commits exact stack conclusion");
    assert_eq!(origin.id, conclusion.stack);
    assert_eq!(origin.object.source, conclusion.source);
    assert_eq!(origin.public_announcement, conclusion.announcement);
    assert_eq!(origin.action_announcement, conclusion.effect_cause);
    assert!(completed.events.iter().any(|event| event.id == terminal
        && matches!(event.kind,
        EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == origin.id)));
    assert!(completed.events.iter().any(|event| Some(event.id) == conclusion.arrival && matches!(event.kind,
        EventKind::ZoneChanged { from, to: Some(to), origin: Zone::Stack, destination: Zone::Battlefield, .. }
            if from == origin.object.source && to == object)));
    for _ in 0..60 {
        let snapshot = restored.snapshot();
        if snapshot.state().turn_sequence() == 3 && restored.decision_owner() == Some(a) {
            break;
        }
        run(&mut restored, |action| *action == Action::Pass);
    }
    run(
        &mut restored,
        |action| matches!(action, Action::Activate { source, .. } if *source == object),
    );
    let snapshot = restored.snapshot();
    let mana = snapshot.state().player(a).unwrap().mana;
    assert_eq!(1, mana[ManaColor::Blue.index()]);
    assert_eq!(1, mana.iter().sum::<u32>());
}

#[test]
#[ignore = "requires the approved M2.3 artifact"]
fn mogg_echo_uses_the_held_upkeep_payment_and_resumes_both_outcomes() {
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V5",
        "mogg-echo-exact-upkeep",
        &[
            ("Mogg War Marshal", a, Zone::Hand),
            ("Mountain", a, Zone::Battlefield),
            ("Mountain", a, Zone::Battlefield),
            ("Mountain", a, Zone::Library),
            ("Mountain", b, Zone::Library),
        ],
        2,
        a,
        GameConfig::default(),
    );
    let original = game
        .observe(Viewer::Seat(a))
        .unwrap()
        .player(a)
        .unwrap()
        .hand[0]
        .reference;
    cast_named(&mut game, a, "Mogg War Marshal", None);
    let is_echo = |decision: &Decision| {
        decision.offers.iter().any(|offer| {
            offer
                .choices
                .iter()
                .any(|slot| slot.id == "resolution_payment")
        })
    };
    for _ in 0..55 {
        if is_echo(&decision(&game)) {
            break;
        }
        run(&mut game, |action| *action == Action::Pass);
    }
    let issued = decision(&game);
    assert!(is_echo(&issued));
    assert_eq!(issued.actor, a);
    assert_eq!(Step::Upkeep, step(&game));
    assert_eq!(3, game.priority_clock().turn.turn_sequence);
    assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
    let [offer] = issued.offers.as_slice() else {
        panic!("one resolving choice expected");
    };
    assert_eq!(Action::Choose, offer.action);
    let quote = PaymentQuoteRequest {
        expected_revision: issued.revision,
        decision_id: issued.id,
        offer_id: offer.id,
        prefix: Selection::default(),
    };
    assert_eq!(
        ErrorCode::ForeignPilot,
        game.quote_payment(Viewer::Seat(b), &quote)
            .unwrap_err()
            .code
    );
    let ownership_quote = game.quote_payment(Viewer::Seat(a), &quote).unwrap();
    assert!(!ownership_quote.can_finish);
    let answer = |id: &str| ChoiceInput {
        slot: "resolution_payment".into(),
        values: vec![ChoiceValue::Option { id: id.into() }],
    };
    let paid_quote = game
        .quote_payment(
            Viewer::Seat(a),
            &PaymentQuoteRequest {
                prefix: Selection {
                    choices: vec![answer("pay")],
                },
                ..quote
            },
        )
        .unwrap();
    assert!(paid_quote.can_finish);
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    let upkeep = game.priority_clock().turn.step_occurrence;
    for (option, zone) in [("pay", Zone::Battlefield), ("decline", Zone::Graveyard)] {
        let mut branched =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        let accepted = command(
            &branched,
            |action| *action == Action::Choose,
            vec![answer(option)],
        );
        branched.submit(&accepted).unwrap();
        assert_eq!(upkeep, branched.priority_clock().turn.step_occurrence);
        let snapshot = branched.snapshot();
        assert_eq!(zone, snapshot.state().card(original.id).unwrap().zone);
        let paid_lands = snapshot
            .state()
            .objects_in(a, Zone::Battlefield)
            .iter()
            .filter(|id| snapshot.state().card(**id).is_some_and(|card| card.tapped))
            .count();
        assert_eq!(if option == "pay" { 2 } else { 0 }, paid_lands);
        assert_eq!(
            ErrorCode::StaleRevision,
            branched.submit(&accepted).unwrap_err().code
        );
    }
}
