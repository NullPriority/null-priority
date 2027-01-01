#![cfg(feature = "native-game")]

#[path = "game_scheduler/death_receipts.rs"]
mod death_receipts;
#[path = "game_scheduler/keyword_sources.rs"]
mod keyword_sources;

#[path = "game_scheduler/reanimation.rs"]
mod reanimation;

#[path = "game_scheduler/printed_symbol_prices.rs"]
mod printed_symbol_prices;

use _np_rules_native::game::combat::{AttackRecipient, CombatEvent, declaration_slot_id};
use _np_rules_native::game::events::{
    DamageModifierEffect, DamageScope, DamageTarget, EventKind, NewDamageModifier,
    PreventionAmount, TriggerContext, register_damage_modifier,
};
use _np_rules_native::game::scheduler::{SchedulerEvent, Step};
use _np_rules_native::game::state::{
    DeckSetup, Fixture, FixtureCard, FixturePlayer, GameConfig, PlayerSetup, SeatId, Snapshot, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Decision, PaymentQuoteRequest, Selection, Target,
};
use _np_rules_native::game::{Catalog, Command, ErrorCode, Game, Transition, Viewer};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};
use std::sync::Arc;

const PLAINS: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const GRIZZLY_BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const LIGHTNING_BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";

#[test]
#[ignore = "requires the approved V6 trigger mode source"]
fn tectonic_giant_announces_its_actual_mode_before_priority_and_replays() {
    use _np_rules_native::game::scheduler::stack;
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "tectonic-targeted-mode",
        &[
            ("Tectonic Giant", a, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
            ("Unsummon", b, Zone::Hand),
        ],
        2,
        a,
        GameConfig::default(),
    );
    let giant = game
        .observe(Viewer::Seat(a))
        .unwrap()
        .player(a)
        .unwrap()
        .battlefield[0]
        .reference;
    run(&mut game, |action| *action == Action::Pass);
    cast_named(
        &mut game,
        b,
        "Unsummon",
        Some(Target::Object { object: giant }),
    );
    let nomination = decision(&game);
    assert_eq!(a, nomination.actor);
    assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
    let [offer] = nomination.offers.as_slice() else {
        panic!("expected one actual triggered nomination")
    };
    let Action::ChooseTriggerTargets { ability } = &offer.action else {
        panic!("expected Tectonic Giant mode")
    };
    let definition = catalog.ability(ability).unwrap();
    let [first, second] = definition.modes.as_slice() else {
        panic!("expected both authored Tectonic Giant modes")
    };
    let slot = offer.choices.iter().find(|slot| slot.id == "mode").unwrap();
    assert_eq!((1, 1), (slot.min, slot.max));
    assert_eq!(2, slot.options.len());
    let chosen = slot.options.iter().find(|value| matches!(value, ChoiceValue::Option { id } if id == &format!("mode_{}", first.id.0))).unwrap().clone();
    assert!(slot.options.iter().any(|value| matches!(value, ChoiceValue::Option { id } if id == &format!("mode_{}", second.id.0))));
    let pick = command(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![ChoiceInput {
            slot: "mode".into(),
            values: vec![chosen],
        }],
    );
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut forged = pick.clone();
    forged.pilot = b;
    assert_eq!(
        ErrorCode::ForeignPilot,
        game.submit(&forged).unwrap_err().code
    );
    assert_eq!(held, serde_json::to_vec(&game.snapshot()).unwrap());
    let mut restored =
        Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
    let accepted = game.submit(&pick).unwrap();
    assert_eq!(accepted.events, restored.submit(&pick).unwrap().events);
    assert!(accepted.events.iter().any(|event| matches!(&event.kind,
        EventKind::Scheduler(SchedulerEvent::TriggerDeclared { controller, modes, targets, .. })
            if *controller == a && modes == &[first.id] && targets.is_empty())));
    assert_eq!(2, stack(game.snapshot().state()).len());
    let holder = game.decision_owner().unwrap();
    let other = if holder == a { b } else { a };
    let resolved = pass_round(&mut game, [holder, other]);
    assert_eq!(
        resolved.events,
        pass_round(&mut restored, [holder, other]).events
    );
    assert_eq!(37, game.snapshot().state().player(b).unwrap().life);
    assert_eq!(1, stack(game.snapshot().state()).len());
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
#[ignore = "requires the approved V6 conditional counter source"]
fn mana_leak_holds_the_targeted_spell_controllers_payment() {
    use _np_rules_native::game::scheduler::stack;
    let [a, b] = [SeatId(0), SeatId(1)];
    let mut cards = vec![
        ("Mana Leak", a, Zone::Hand),
        ("Island", a, Zone::Battlefield),
        ("Island", a, Zone::Battlefield),
        ("Grizzly Bears", b, Zone::Hand),
    ];
    cards.extend(std::iter::repeat_n(("Forest", b, Zone::Battlefield), 5));
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "counter-unless-controller-pays",
        &cards,
        2,
        b,
        GameConfig::default(),
    );
    cast_named(&mut game, b, "Grizzly Bears", None);
    let announced = game.snapshot();
    let target = stack(announced.state()).last().unwrap();
    let creature = target.object.source.unwrap();
    run(&mut game, |action| *action == Action::Pass);
    cast_named(
        &mut game,
        a,
        "Mana Leak",
        Some(Target::Stack { stack: target.id }),
    );
    pass_round(&mut game, [a, b]);
    let payment = decision(&game);
    assert_eq!(b, payment.actor);
    assert!(game.observe(Viewer::Seat(a)).unwrap().decision.is_none());
    let [offer] = payment.offers.as_slice() else {
        panic!("expected only the resolving payment")
    };
    assert_eq!(Action::Choose, offer.action);
    let prefix = PaymentQuoteRequest {
        decision_id: payment.id,
        offer_id: offer.id,
        expected_revision: payment.revision,
        prefix: Selection::default(),
    };
    assert_eq!(
        ErrorCode::ForeignPilot,
        game.quote_payment(Viewer::Seat(a), &prefix)
            .unwrap_err()
            .code
    );
    assert_eq!(
        "resolution_payment",
        game.quote_payment(Viewer::Seat(b), &prefix).unwrap().next[0].id
    );
    let checkpoint = serde_json::to_vec(&game.snapshot()).unwrap();
    for (value, zone) in [("decline", Zone::Graveyard), ("pay", Zone::Stack)] {
        let mut restored = Game::restore(
            catalog.clone(),
            serde_json::from_slice(&checkpoint).unwrap(),
        )
        .unwrap();
        let answer = command(
            &restored,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: value.into() }],
            }],
        );
        let applied = restored.submit(&answer).unwrap();
        assert_eq!(
            zone,
            restored.snapshot().state().card(creature.id).unwrap().zone
        );
        assert_eq!(value == "decline", applied.events.iter().any(|event| matches!(event.kind,
            EventKind::Scheduler(SchedulerEvent::StackCountered { stack, .. }) if stack == target.id)));
        assert_eq!(
            value == "pay",
            applied
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
        );
        assert_eq!(
            ErrorCode::StaleRevision,
            restored.submit(&answer).unwrap_err().code
        );
    }
}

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
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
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
fn cleanup_discard_authenticates_every_hand_departure_without_an_observer() {
    let seats = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let active = seats[0];
    let catalog = catalog();
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "cleanup-discard-history".into(),
            seed: 104,
            first_player: active,
            config: GameConfig { max_hand_size: 1, ..GameConfig::default() },
            players: seats.map(|seat| FixturePlayer {
                label: format!("S{}", seat.0),
                life: 40,
            }).to_vec(),
            cards: [PLAINS, MOUNTAIN, MOUNTAIN].map(|id| FixtureCard {
                definition: id.into(),
                owner: active,
                controller: active,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }).to_vec(),
        },
    ).unwrap();
    for _ in 0..12 {
        if step(&game) == Step::Cleanup {
            break;
        }
        pass_round(&mut game, seats);
    }
    assert_eq!(step(&game), Step::Cleanup);
    let values = game.observe(Viewer::Seat(active)).unwrap()
        .player(active).unwrap().hand.iter().take(2)
        .map(|card| ChoiceValue::Target { target: Target::Object { object: card.reference } })
        .collect();
    let cmd = command(&game, |a| *a == Action::Choose,
        vec![ChoiceInput { slot: "discard".into(), values }]);
    let before = game.snapshot();
    let mut replay = Game::restore(catalog, before.clone()).unwrap();
    let mut duplicate = cmd.clone();
    let chosen = &mut duplicate.selection.choices[0].values;
    chosen[1] = chosen[0].clone();
    assert!(game.submit(&duplicate).is_err());
    assert_eq!(game.snapshot(), before);
    let step = game.submit(&cmd).unwrap();
    let moved: Vec<_> = step.events.iter().filter_map(|event| match event.kind {
        EventKind::ZoneChanged { origin: Zone::Hand, destination: Zone::Graveyard, .. } => Some(event.id),
        _ => None,
    }).collect();
    assert_eq!(moved.len(), 2);
    let reports: Vec<_> = step.events.iter().filter_map(|event| match &event.kind {
        EventKind::EffectDiscarded { actor, owner, members } => Some((*actor, *owner, members)),
        _ => None,
    }).collect();
    assert_eq!(reports, vec![(active, active, &moved)]);
    assert_eq!(serde_json::to_vec(&step).unwrap(), serde_json::to_vec(&replay.submit(&cmd).unwrap()).unwrap());
    assert_eq!(game.snapshot(), replay.snapshot());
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

// CR 508.4. These are separate from the pack-free lowering test. The
// starting fixture is before combat, and the only stack entry must be
// obtained from an actual attack in the four-seat session.
fn attack_token_pod(id: &str, name: &str, oracle: &str) -> (Arc<Catalog>, Game) {
    attack_token_pod_with(id, name, oracle, &[])
}

fn attack_token_pod_with(
    id: &str, name: &str, oracle: &str, additional: &[(&str, SeatId, Zone)],
) -> (Arc<Catalog>, Game) {
    use _np_rules_native::game::{combat, scheduler};
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        id,
        &[(name, a, Zone::Battlefield)].into_iter().chain(additional.iter().copied()).collect::<Vec<_>>(),
        4,
        a,
        GameConfig::default(),
    );
    assert_eq!(catalog.schema_version(), 6);
    let board = game.observe(Viewer::Spectator).unwrap();
    let attacker = board.player(a).unwrap().battlefield[0].reference;
    assert_eq!(
        game.snapshot().state().object(attacker).unwrap().definition.as_str(),
        oracle,
    );
    pass_round(&mut game, [a, b, c, d]);
    assert_eq!(step(&game), Step::BeginningCombat);
    pass_round(&mut game, [a, b, c, d]);
    assert_eq!(step(&game), Step::DeclareAttackers);
    let attack = command(
        &game,
        |action| *action == Action::DeclareAttackers,
        vec![ChoiceInput {
            slot: declaration_slot_id(attacker),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: b } }],
        }],
    );
    game.submit(&attack).unwrap();
    let declared = game.snapshot();
    assert_eq!(scheduler::stack(declared.state()).len(), 1);
    assert_eq!(combat::last_declared_attacks(declared.state()).unwrap().len(), 1);
    assert_eq!(combat::attack_recipient(declared.state(), attacker), Some(AttackRecipient::Player(b)));
    assert_eq!(game.decision_owner(), Some(a));
    (catalog, game)
}

fn mobilize_split_attack(additional: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
    use _np_rules_native::game::{combat, state::ObjectKind};
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let (catalog, mut game) = attack_token_pod_with(
        "mobilize-split", "Dalkovan Packbeasts", "cdd1a043-bd47-4197-be26-e2f7d3f1d209", additional,
    );
    pass_round(&mut game, [a, b, c, d]);
    let prompt = decision(&game);
    assert_eq!(prompt.actor, a);
    assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
    let [offer] = prompt.offers.as_slice() else { panic!("expected an attack choice") };
    assert_eq!(offer.action, Action::Choose);
    assert_eq!(offer.choices.len(), 3);
    let player = |seat| ChoiceValue::Target { target: Target::Player { seat } };
    for slot in &offer.choices {
        assert_eq!((slot.min, slot.max), (1, 1));
        assert_eq!(slot.options, vec![player(b), player(c), player(d)]);
    }
    let pick = command(&game, |action| *action == Action::Choose,
        [c, d, c].into_iter().enumerate().map(|(i, seat)| ChoiceInput {
            slot: offer.choices[i].id.clone(), values: vec![player(seat)],
        }).collect());
    let before = game.snapshot();
    let mut invalid = pick.clone();
    invalid.selection.choices[1].values = vec![player(a)];
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before);
    let mut restored = Game::restore(
        catalog.clone(), serde_json::from_slice(&serde_json::to_vec(&before).unwrap()).unwrap(),
    ).unwrap();
    assert_eq!(decision(&restored), prompt);
    let result = game.submit(&pick).unwrap();
    assert_eq!(result.events, restored.submit(&pick).unwrap().events);
    let after = game.snapshot();
    assert_eq!(after, restored.snapshot());
    let state = after.state();
    assert_eq!(combat::last_declared_attacks(state).unwrap().len(), 1);
    assert_eq!(combat::current_attackers(state).count(), 4);
    let mut defenders = Vec::new();
    for card in state.cards().filter(|card| card.kind == ObjectKind::Token) {
        assert!(card.tapped);
        assert_eq!(card.controller, a);
        let token = catalog.token(&card.definition).unwrap();
        assert_eq!((token.power, token.toughness), (Some(1), Some(1)));
        assert!(token.subtypes.iter().any(|s| s.eq_ignore_ascii_case("warrior")));
        defenders.push(combat::attack_recipient(state, card.reference()).unwrap());
    }
    assert_eq!(defenders.len(), 3);
    assert_eq!(defenders.iter().filter(|aim| **aim == AttackRecipient::Player(c)).count(), 2);
    assert_eq!(defenders.iter().filter(|aim| **aim == AttackRecipient::Player(d)).count(), 1);
    (catalog, game)
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Dalkovan Packbeasts"]
fn mobilize_independent_defenders_reject_self_and_replay() {
    let _ = mobilize_split_attack(&[]);
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Dalkovan Packbeasts and delayed sacrifice"]
fn mobilize_delayed_sacrifice_uses_the_stack_before_removing_tokens() {
    use _np_rules_native::game::{events, scheduler, state::ObjectKind};
    let (catalog, mut game) = mobilize_split_attack(&[]);
    let seats = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let restore = |game: &Game| Game::restore(
        catalog.clone(),
        serde_json::from_slice(&serde_json::to_vec(&game.snapshot()).unwrap()).unwrap(),
    ).unwrap();
    let initial = game.snapshot();
    let tokens: Vec<_> = initial.state().battlefield()
        .filter(|card| card.kind == ObjectKind::Token)
        .map(|card| card.reference()).collect();
    assert_eq!(tokens.len(), 3);

    // Restore before the next boundary so a missing registration cannot
    // masquerade as a valid reconstructed trigger.
    let mut replay = restore(&game);
    for expected in [
        Step::DeclareBlockers, Step::CombatDamage, Step::EndCombat, Step::PostcombatMain, Step::End,
    ] {
        let actual = pass_round(&mut game, seats);
        assert_eq!(actual.events, pass_round(&mut replay, seats).events);
        assert_eq!(step(&game), expected);
        assert_eq!(game.snapshot(), replay.snapshot());
    }
    let before = game.snapshot();
    assert!(tokens.iter().all(|token| before.state().object(*token)
        .is_ok_and(|card| card.zone == Zone::Battlefield)));
    assert_eq!(scheduler::stack(before.state()).len(), 1);
    assert_eq!(game.decision_owner(), Some(seats[0]));
    let fired: Vec<_> = events::journal(before.state()).iter()
        .filter_map(|event| match &event.kind {
            EventKind::DelayedTriggerFired { referred, controller, boundary: Some(_), .. }
                if *controller == seats[0] => Some(referred),
            _ => None,
        }).collect();
    assert_eq!(fired.len(), 1);
    assert_eq!(fired[0].len(), 3);
    assert!(tokens.iter().all(|token| fired[0].contains(token)));

    // Restore a second time after firing but before anyone passes priority.
    let mut pending = restore(&game);
    assert_eq!(decision(&pending), decision(&game));
    let resolved = pass_round(&mut game, seats);
    assert_eq!(resolved.events, pass_round(&mut pending, seats).events);
    let after = game.snapshot();
    assert_eq!(after, pending.snapshot());
    assert!(scheduler::stack(after.state()).is_empty());
    let sacrificed: Vec<_> = resolved.events.iter().filter_map(|event| match &event.kind {
        EventKind::ZoneChanged {
            from: Some(object), origin: Zone::Battlefield, destination: Zone::Graveyard,
            details: Some(details), ..
        } if details.sacrificed => Some(*object),
        _ => None,
    }).collect();
    assert_eq!(sacrificed.len(), tokens.len());
    assert!(tokens.iter().all(|token| sacrificed.contains(token)
        && after.state().object(*token).is_err()));
    assert_eq!(events::journal(after.state()).iter()
        .filter(|row| matches!(&row.kind, EventKind::DelayedTriggerFired { .. })).count(), 1);
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Dalkovan Packbeasts, Stifle and Island"]
fn mobilize_end_step_sacrifice_can_be_countered_as_one_trigger() {
    use _np_rules_native::game::{scheduler, state::ObjectKind};
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let (_, mut game) = mobilize_split_attack(&[("Stifle", b, Zone::Hand), ("Island", b, Zone::Battlefield)]);
    while step(&game) != Step::End {
        pass_round(&mut game, [a, b, c, d]);
    }
    let before = game.snapshot();
    let [trigger] = scheduler::stack(before.state()) else { panic!("expected one cleanup trigger") };
    run(&mut game, |action| *action == Action::Pass);
    run(&mut game, |action| matches!(action, Action::Activate { .. }));
    cast_named(&mut game, b, "Stifle", Some(Target::Stack { stack: trigger.id }));
    pass_round(&mut game, [b, c, d, a]);
    let after = game.snapshot();
    assert!(scheduler::stack(after.state()).is_empty());
    assert_eq!(after.state().battlefield().filter(|card| card.kind == ObjectKind::Token).count(), 3);
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Dalkovan Packbeasts and Rest in Peace"]
fn mobilize_preserves_sacrifice_on_all_replaced_departures() {
    use _np_rules_native::game::state::ObjectKind;
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let (_, mut game) = mobilize_split_attack(&[("Rest in Peace", b, Zone::Battlefield)]);
    while step(&game) != Step::End {
        pass_round(&mut game, [a, b, c, d]);
    }
    let before = game.snapshot();
    let tokens: Vec<_> = before.state().battlefield().filter(|card| card.kind == ObjectKind::Token)
        .map(|card| card.reference()).collect();
    let result = pass_round(&mut game, [a, b, c, d]);
    let sacrificed: Vec<_> = result.events.iter().filter_map(|event| match &event.kind {
        EventKind::ZoneChanged { from: Some(object), origin: Zone::Battlefield,
            destination: Zone::Exile, details: Some(details), .. } if details.sacrificed => Some(*object),
        _ => None,
    }).collect();
    assert_eq!(tokens.len(), 3);
    assert_eq!(sacrificed.len(), tokens.len());
    assert!(tokens.iter().all(|object| sacrificed.contains(object)));
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Leonin Warleader"]
fn attacking_tokens_warleader_split_repeat_reject_and_replay() {
    use _np_rules_native::game::{artifacts::Keyword, combat, events, scheduler, state::ObjectKind};
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    let (catalog, mut game) = attack_token_pod(
        "warleader-split",
        "Leonin Warleader",
        "8b1351e6-165e-4ca3-96d5-4774b3176362",
    );
    pass_round(&mut game, [a, b, c, d]);
    let prompt = decision(&game);
    assert_eq!(prompt.actor, a);
    for viewer in [Viewer::Spectator, Viewer::Seat(b), Viewer::Seat(c), Viewer::Seat(d)] {
        assert!(game.observe(viewer).unwrap().decision.is_none());
    }
    let [offer] = prompt.offers.as_slice() else { panic!("expected a single choice offer") };
    assert_eq!(offer.action, Action::Choose);
    assert_eq!(offer.choices.len(), 2);
    let player = |seat| ChoiceValue::Target { target: Target::Player { seat } };
    for (index, slot) in offer.choices.iter().enumerate() {
        assert_eq!(slot.id, format!("attack_token_{index}"));
        assert_eq!((slot.min, slot.max), (1, 1));
        assert_eq!(slot.options, vec![player(b), player(c), player(d)]);
    }
    let before = game.snapshot();
    let frozen = serde_json::to_vec(&before).unwrap();
    assert_eq!(combat::current_attackers(before.state()).count(), 1);
    assert_eq!(before.state().cards().filter(|card| card.kind == ObjectKind::Token).count(), 0);
    let input = |index: usize, seat| ChoiceInput {
        slot: offer.choices[index].id.clone(),
        values: vec![player(seat)],
    };
    // Supply the slots out of order. The stable ordinal, never the reply
    // order, determines which of the two arrivals is assigned which aim.
    let pick = command(
        &game,
        |action| *action == Action::Choose,
        vec![input(1, d), input(0, c)],
    );
    let mut foreign = pick.clone();
    foreign.pilot = b;
    assert_eq!(game.submit(&foreign).unwrap_err().code, ErrorCode::ForeignPilot);
    assert_eq!(game.snapshot(), before);
    for choices in [
        vec![input(0, c)],
        vec![input(0, c), input(0, d)],
        vec![input(0, a), input(1, d)],
        vec![input(0, c), ChoiceInput {
            slot: offer.choices[1].id.clone(),
            values: vec![player(b), player(d)],
        }],
    ] {
        let mut bad = pick.clone();
        bad.selection.choices = choices;
        assert_eq!(game.submit(&bad).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), before);
        assert_eq!(events::journal(game.snapshot().state()), events::journal(before.state()));
    }

    let restore = || Game::restore(catalog.clone(), serde_json::from_slice(&frozen).unwrap()).unwrap();
    let mut replay = restore();
    assert_eq!(decision(&replay), prompt);
    let applied = game.submit(&pick).unwrap();
    assert_eq!(applied.events, replay.submit(&pick).unwrap().events);
    let after = game.snapshot();
    assert_eq!(after, replay.snapshot());
    assert_eq!(serde_json::to_vec(&after).unwrap(), serde_json::to_vec(&replay.snapshot()).unwrap());
    let state = after.state();
    assert_eq!(step(&game), Step::DeclareAttackers);
    assert_eq!(game.decision_owner(), Some(a));
    assert!(scheduler::stack(state).is_empty());
    assert_eq!(combat::current_attackers(state).count(), 3);
    assert_eq!(combat::last_declared_attacks(state), combat::last_declared_attacks(before.state()));
    let arrivals: Vec<_> = applied.events.iter().filter_map(|event| match &event.kind {
        EventKind::ZoneChanged {
            origin: Zone::Outside, to: Some(object), destination: Zone::Battlefield, ..
        } => Some((event.id, *object)),
        _ => None,
    }).collect();
    assert_eq!(arrivals.len(), 2);
    assert_ne!(arrivals[0].1, arrivals[1].1);
    let entries: Vec<_> = applied.events.iter().filter_map(|event| match &event.kind {
        EventKind::Combat(CombatEvent::EnteredAttacking { assignment, arrival, .. }) => {
            Some((event.id, event.cause, assignment.attacker, *arrival))
        }
        _ => None,
    }).collect();
    assert_eq!(entries.len(), 2);
    assert!(arrivals[1].0 < entries[0].0, "publish both arrivals before combat receipts");
    assert!(!applied.events.iter().any(|event| matches!(&event.kind,
        EventKind::Combat(CombatEvent::AttackersDeclared { .. }) | EventKind::TriggerDiscovered { .. }
    )));
    for (index, seat) in [c, d].into_iter().enumerate() {
        let (arrival, token) = arrivals[index];
        let (_, cause, assigned, receipt) = entries[index];
        assert_eq!((cause, assigned, receipt), (Some(arrival), token, arrival));
        let card = state.object(token).unwrap();
        assert_eq!((card.kind, card.owner, card.controller), (ObjectKind::Token, a, a));
        assert!(card.tapped);
        let cat = catalog.token(&card.definition).unwrap();
        assert_eq!((cat.power, cat.toughness), (Some(1), Some(1)));
        assert!(cat.subtypes.iter().any(|s| s.eq_ignore_ascii_case("cat")));
        assert!(cat.keywords.contains(&Keyword::Lifelink));
        assert_eq!(combat::attack_recipient(state, token), Some(AttackRecipient::Player(seat)));
    }
    assert!(game.submit(&pick).is_err());
    assert_eq!(game.snapshot(), after);

    // Two tokens may share a destination. Reject duplicate slot IDs only.
    let mut same = restore();
    let mut repeat = pick.clone();
    repeat.selection.choices = vec![input(0, c), input(1, c)];
    same.submit(&repeat).unwrap();
    let repeated = same.snapshot();
    assert_eq!(
        combat::current_attackers(repeated.state())
            .filter(|attacker| combat::attack_recipient(repeated.state(), *attacker)
                == Some(AttackRecipient::Player(c)))
            .count(),
        2,
    );
    let next = pass_round(&mut game, [a, b, c, d]);
    assert_eq!(next.events, pass_round(&mut replay, [a, b, c, d]).events);
    assert_eq!(step(&game), Step::DeclareBlockers);
    for defender in [b, c, d] {
        assert_eq!(next.events.iter().filter(|event| matches!(&event.kind,
            EventKind::Combat(CombatEvent::BlockersDeclared { player, automatic: true, .. })
                if *player == defender
        )).count(), 1);
    }
    assert_eq!(game.snapshot(), replay.snapshot());
    let damage = pass_round(&mut game, [a, b, c, d]);
    assert_eq!(damage.events, pass_round(&mut replay, [a, b, c, d]).events);
    assert_eq!(step(&game), Step::CombatDamage);
    let view = game.observe(Viewer::Spectator).unwrap();
    for (seat, life) in [(a, 42), (b, 36), (c, 39), (d, 39)] {
        assert_eq!(view.player(seat).unwrap().life, life);
    }
    assert_eq!(game.snapshot(), replay.snapshot());
}

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Stampede Surfer and Adeline"]
fn attacking_tokens_per_opponent_without_walkers_have_three_forced_aims() {
    use _np_rules_native::game::{combat, scheduler, state::ObjectKind};
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    for (name, id, oracle, subtype) in [
        ("Stampede Surfer", "surfer-forced", "22640b75-8db6-4264-a4aa-9174c159a228", "boar"),
        ("Adeline, Resplendent Cathar", "adeline-forced", "38515f89-348b-4cf3-b7bd-1f6fe4ce2fba", "human"),
    ] {
        let (catalog, mut game) = attack_token_pod(id, name, oracle);
        let before = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut replay = Game::restore(catalog.clone(), serde_json::from_slice(&before).unwrap()).unwrap();
        let resolved = pass_round(&mut game, [a, b, c, d]);
        assert_eq!(resolved.events, pass_round(&mut replay, [a, b, c, d]).events);
        let after = game.snapshot();
        assert_eq!(after, replay.snapshot());
        let state = after.state();
        assert!(scheduler::stack(state).is_empty(), "forced assignments need no reply");
        assert_eq!(combat::last_declared_attacks(state).unwrap().len(), 1);
        assert_eq!(combat::current_attackers(state).count(), 4);
        let tokens: Vec<_> = state.cards().filter(|card| card.kind == ObjectKind::Token).collect();
        assert_eq!(tokens.len(), 3);
        for token in &tokens {
            assert_eq!((token.zone, token.controller, token.tapped), (Zone::Battlefield, a, true));
            assert!(catalog.token(&token.definition).unwrap().subtypes.iter()
                .any(|s| s.eq_ignore_ascii_case(subtype)));
        }
        for defender in [b, c, d] {
            assert_eq!(tokens.iter().filter(|token| combat::attack_recipient(state, token.reference())
                == Some(AttackRecipient::Player(defender))).count(), 1);
        }
    }
}

#[test]
#[ignore = "requires the successor NP_NATIVE_GAME_PACK_V6 with Airbending Lesson"]
fn airbend_permission_uses_the_owner_incarnation_and_fixed_alternative_price() {
    use _np_rules_native::game::state::PermittedPlayPrice;

    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6", "airbend-fixed-alternative",
        &[
            ("Airbending Lesson", a, Zone::Hand), ("Island", a, Zone::Library),
            ("Island", a, Zone::Battlefield), ("Island", a, Zone::Battlefield),
            ("Island", a, Zone::Battlefield), ("Island", a, Zone::Battlefield),
            ("Plains", a, Zone::Battlefield), ("Plains", a, Zone::Battlefield),
            ("Plains", a, Zone::Battlefield), ("Plains", a, Zone::Battlefield),
            ("Grizzly Bears", b, Zone::Battlefield),
            ("Plains", b, Zone::Battlefield), ("Plains", b, Zone::Battlefield),
        ], 2, a, GameConfig { auto_draw: false, ..GameConfig::default() },
    );
    let original = game.observe(Viewer::Seat(b)).unwrap().player(b).unwrap().battlefield.iter()
        .find(|card| card.name.as_deref() == Some("Grizzly Bears")).unwrap().reference;
    cast_named(&mut game, a, "Airbending Lesson", Some(Target::Object { object: original }));
    let resolution = pass_round(&mut game, [a, b]);
    let grants: Vec<_> = resolution.events.iter().filter_map(|event| match &event.kind {
        EventKind::FaceUpExiled { actor, price: PermittedPlayPrice::AirbendTwo, contents, .. }
            if *actor == b => contents.first().map(|card| (event.id, card.object)),
        _ => None,
    }).collect();
    let [(permission_event, exiled)] = grants.as_slice() else { panic!("one actual owner permission") };
    let (permission_event, exiled) = (*permission_event, *exiled);
    assert_ne!(original, exiled);
    assert!(!decision(&game).offers.iter().any(|offer| matches!(offer.action,
        Action::Cast { source, .. } if source == exiled)));
    run(&mut game, |action| *action == Action::Pass);
    assert_eq!(game.decision_owner(), Some(b));
    assert!(!decision(&game).offers.iter().any(|offer| matches!(offer.action,
        Action::Cast { source, .. } if source == exiled)));
    for _ in 0..60 {
        if game.decision_owner() == Some(b)
            && decision(&game).offers.iter().any(|offer| matches!(offer.action,
                Action::Cast { source, .. } if source == exiled))
        {
            break;
        }
        run(&mut game, |action| *action == Action::Pass);
    }
    assert_eq!(step(&game), Step::PrecombatMain);
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut forged: Value = serde_json::from_slice(&held).unwrap();
    let grant = forged["state"]["events"]["journal"].as_array_mut().unwrap().iter_mut()
        .find(|row| row["id"] == permission_event.0).unwrap();
    let wrong_face = catalog.cards().find(|def| def.name == "Island").unwrap().id.clone();
    grant["kind"]["data"]["contents"][0]["definition"] = json!(wrong_face);
    assert!(Game::restore(catalog.clone(), serde_json::from_value(forged).unwrap()).is_err());

    let mut restored = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
    let cast = command(&game, |action| matches!(action, Action::Cast { source, .. } if *source == exiled), vec![]);
    let replayed = restored.submit(&cast).unwrap();
    let accepted = game.submit(&cast).unwrap();
    assert_eq!(accepted.events, replayed.events);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert!(game.trusted_state().object(exiled).is_err());
    assert_eq!(game.trusted_state().battlefield().filter(|card| card.controller == b && card.tapped).count(), 2);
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
#[ignore = "requires reviewed NP_NATIVE_GAME_PACK_V6 with Panharmonicon, Soul Warden, Elvish Visionary and Forest"]
fn panharmonicon_uses_the_trigger_controller_across_seats_and_replays() {
    use _np_rules_native::game::scheduler::stack;

    const MULTIPLIER: &str = "76678885-3674-443d-b9a2-2a460cf6aac0";
    const WARDEN: &str = "f3fad295-1af2-4ecc-8546-b121ad6be27b";
    const VISIONARY: &str = "c6a3a882-a127-4590-93d7-679ef4313efe";
    const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";

    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    // B is always active and casts the Visionary. CR 603.2d, 603.3b and
    // Panharmonicon ruling 2021-03-19, independent of the engine's result.
    for (label, multiplier, watcher, gains, draws) in [
        ("opposing-observers", a, c, 1_usize, 1_usize),
        ("caster-multiplier", b, a, 1, 2),
        ("opposing-entrant", a, a, 2, 1),
    ] {
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6",
            label,
            &[
                ("Panharmonicon", multiplier, Zone::Battlefield),
                ("Soul Warden", watcher, Zone::Battlefield),
                ("Elvish Visionary", b, Zone::Hand),
                ("Forest", b, Zone::Battlefield),
                ("Forest", b, Zone::Battlefield),
                ("Forest", b, Zone::Library),
                ("Forest", b, Zone::Library),
            ],
            4,
            b,
            GameConfig::default(),
        );
        assert_eq!(catalog.schema_version(), 6);
        for (name, id) in [
            ("Panharmonicon", MULTIPLIER),
            ("Soul Warden", WARDEN),
            ("Elvish Visionary", VISIONARY),
            ("Forest", FOREST),
        ] {
            let actual = catalog.cards().find(|def| def.name == name).unwrap();
            assert_eq!(actual.id.as_str(), id, "wrong pack entry for {name}");
        }
        assert_eq!(step(&game), Step::PrecombatMain);
        assert_eq!(game.decision_owner(), Some(b));
        cast_named(&mut game, b, "Elvish Visionary", None);
        let cast = game.observe(Viewer::Seat(b)).unwrap();
        assert_eq!(cast.stack.len(), 1);
        assert_eq!(cast.player(b).unwrap().hand_count, 0);
        assert_eq!(
            cast.player(b).unwrap().battlefield.iter().filter(|card| {
                card.definition.as_deref() == Some(FOREST) && card.tapped
            }).count(),
            2
        );
        pass_round(&mut game, [b, c, d, a]);

        // Identical occurrences may be placed automatically by the profile.
        // If an order is offered, answer the actual authorized decision.
        let pending = decision(&game);
        if let Some(slot) = pending
            .offers
            .iter()
            .filter(|offer| offer.action == Action::Choose)
            .flat_map(|offer| &offer.choices)
            .find(|slot| slot.id == "trigger_order")
        {
            assert_eq!(pending.actor, multiplier);
            assert_eq!(slot.options.len(), 2);
            let order = command(
                &game,
                |action| *action == Action::Choose,
                vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: slot.options.clone(),
                }],
            );
            game.submit(&order).unwrap();
        }

        let placed = stack(game.trusted_state());
        assert_eq!(
            placed.len(),
            gains + draws,
            "{label}: count actual triggers before resolving any"
        );
        // Bottom to top in APNAP order. B's own draws resolve last.
        let public = game.observe(Viewer::Spectator).unwrap();
        assert_eq!(public.player(watcher).unwrap().life, 40);
        assert_eq!(public.player(b).unwrap().hand_count, 0);
        let mut ids = std::collections::BTreeSet::new();
        let mut occurrences = std::collections::BTreeSet::new();
        for (index, entry) in placed.iter().enumerate() {
            let (seat, card) = if index < draws { (b, VISIONARY) } else { (watcher, WARDEN) };
            let permanent = public
                .player(seat)
                .unwrap()
                .battlefield
                .iter()
                .find(|permanent| permanent.definition.as_deref() == Some(card))
                .unwrap();
            assert_eq!(entry.object.controller, seat);
            assert_eq!(entry.object.source, Some(permanent.reference));
            assert_eq!(entry.object.program.card.as_str(), card);
            assert_eq!(
                entry.object.program.ability.as_ref().unwrap(),
                &format!("{card}:trigger:front:n1")
            );
            assert!(ids.insert(entry.id));
            assert!(occurrences.insert(entry.trigger_occurrence.unwrap().id));
        }

        // Resume from priority with all triggers placed. Submit the very same
        // pass commands to each branch and compare the entire ordered stream.
        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut foreign = command(&game, |action| *action == Action::Pass, vec![]);
        foreign.pilot = d;
        assert_eq!(game.submit(&foreign).unwrap_err().code, ErrorCode::ForeignPilot);
        assert_eq!(held, serde_json::to_vec(&game.snapshot()).unwrap());
        let mut restored =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        for i in 0..(gains + draws) {
            let mut life = Vec::new();
            let mut drawn = Vec::new();
            for seat in [b, c, d, a] {
                assert_eq!(game.decision_owner(), Some(seat));
                assert_eq!(restored.decision_owner(), Some(seat));
                let pass = command(&game, |action| *action == Action::Pass, vec![]);
                let transition = game.submit(&pass).unwrap();
                assert_eq!(transition.events, restored.submit(&pass).unwrap().events);
                for event in &transition.events {
                    match &event.kind {
                        EventKind::LifeGained { seat, amount, .. } => life.push((*seat, *amount)),
                        EventKind::CardDrawn { seat, .. } => drawn.push(*seat),
                        _ => {}
                    }
                }
            }
            if i < gains {
                assert_eq!(life, vec![(watcher, 1)]);
                assert!(drawn.is_empty());
            } else {
                assert!(life.is_empty());
                assert_eq!(drawn, vec![b]);
            }
            assert_eq!(stack(game.trusted_state()).len(), gains + draws - i - 1);
            assert_eq!(
                serde_json::to_vec(&game.snapshot()).unwrap(),
                serde_json::to_vec(&restored.snapshot()).unwrap()
            );
        }
        for seat in [a, b, c, d] {
            let view = game.observe(Viewer::Seat(seat)).unwrap();
            let player = view.player(seat).unwrap();
            assert_eq!(player.life, if seat == watcher { 40 + gains as i32 } else { 40 });
            assert_eq!(player.hand_count, if seat == b { draws } else { 0 });
            if seat == b {
                assert_eq!(player.hand.len(), draws);
                assert!(player.hand.iter().all(|card| card.name.as_deref() == Some("Forest")));
            } else {
                assert!(view.player(b).unwrap().hand.is_empty());
            }
        }
        assert!(game.observe(Viewer::Spectator).unwrap().player(b).unwrap().hand.is_empty());
    }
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
    let entries = _np_rules_native::game::scheduler::stack(snapshot.state());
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
#[ignore = "requires the reviewed V6 pack with both entry triggers and their support cards"]
fn entry_attachment_live_declarations_responses_and_restore() {
    use _np_rules_native::game::scheduler::stack;
    use _np_rules_native::game::state::AttachmentTarget;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum Case {
        SelfEntry,
        OtherEntry,
        Decline,
        BounceSource,
        BounceEntrant,
        DestroyEquipment,
        WrongSubtype,
        OpposingEntrant,
    }
    use Case::*;
    let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    for (source, source_id, other, other_id) in [
        (
            "Kemba, Kha Enduring",
            "93c97e1a-bd7e-4307-8ada-58f53a887cf8",
            "Savannah Lions",
            "60ba93eb-39e6-4af2-9c66-cd38f72daff2",
        ),
        (
            "Sokka and Suki",
            "e84becc0-6e15-4a74-aec0-9746b86ab5cc",
            "Expedition Envoy",
            "8bc7c769-33e0-4482-95fc-b344b772e174",
        ),
    ] {
        for case in [
            SelfEntry, OtherEntry, Decline, BounceSource, BounceEntrant, DestroyEquipment,
            WrongSubtype, OpposingEntrant,
        ] {
            let mut cards = vec![
                ("Bonesplitter", a, Zone::Battlefield),
                ("Bonesplitter", b, Zone::Battlefield),
                ("Plains", a, Zone::Battlefield),
            ];
            let entering = match case {
                SelfEntry => {
                    cards.push(("Island", a, Zone::Battlefield));
                    if source == "Sokka and Suki" {
                        cards.push(("Mountain", a, Zone::Battlefield));
                    }
                    source
                }
                _ => {
                    cards.push((source, if case == OpposingEntrant { b } else { a }, Zone::Battlefield));
                    if case == WrongSubtype { "Elite Vanguard" } else { other }
                }
            };
            cards.push((entering, a, Zone::Hand));
            match case {
                BounceSource | BounceEntrant => {
                    cards.push(("Island", b, Zone::Battlefield));
                    cards.push(("Unsummon", b, Zone::Hand));
                }
                DestroyEquipment => {
                    cards.push(("Plains", b, Zone::Battlefield));
                    cards.push(("Plains", b, Zone::Battlefield));
                    cards.push(("Disenchant", b, Zone::Hand));
                }
                _ => {}
            }
            let (catalog, mut game) = packed_game(
                "NP_NATIVE_GAME_PACK_V6", "entry-attachment", &cards, 4, a,
                GameConfig::default(),
            );
            assert_eq!(catalog.schema_version(), 6);
            for (name, id) in [
                (source, source_id),
                (other, other_id),
                ("Bonesplitter", "452e3f5f-ce17-4682-966b-5cc100210aee"),
            ] {
                assert_eq!(catalog.cards().find(|def| def.name == name).unwrap().id.as_str(), id);
            }
            cast_named(&mut game, a, entering, None);
            let arrived = pass_round(&mut game, [a, b, c, d]);
            if matches!(case, WrongSubtype | OpposingEntrant) {
                assert!(!arrived.events.iter().any(|event| matches!(&event.kind,
                    EventKind::TriggerDiscovered { occurrence } if occurrence.card == source_id)));
                assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
                assert!(!decision(&game).offers.iter().any(|offer|
                    matches!(offer.action, Action::ChooseTriggerTargets { .. })));
                continue;
            }
            let battlefield = game.observe(Viewer::Spectator).unwrap();
            let permanent = |seat, name: &str| battlefield.player(seat).unwrap().battlefield
                .iter().find(|card| card.name.as_deref() == Some(name)).unwrap().reference;
            let observer = permanent(a, source);
            let entrant = permanent(a, entering);
            let equipment = permanent(a, "Bonesplitter");
            let foreign = permanent(b, "Bonesplitter");
            let discoveries: Vec<_> = arrived.events.iter().filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } if occurrence.card == source_id => {
                    Some((event.id, occurrence))
                }
                _ => None,
            }).collect();
            assert_eq!(discoveries.len(), 1, "{source} {case:?}");
            let (discovery, occurrence) = discoveries[0];
            assert_eq!(occurrence.source, Some(observer));
            assert_eq!(occurrence.controller, a);
            assert!(matches!(occurrence.context, TriggerContext::SubscribedZone { subject, event }
                if subject == entrant && event == occurrence.cause));

            let offered = decision(&game);
            assert_eq!(offered.actor, a);
            for viewer in [Viewer::Seat(b), Viewer::Seat(c), Viewer::Seat(d), Viewer::Spectator] {
                assert!(game.observe(viewer).unwrap().decision.is_none());
            }
            let [offer] = offered.offers.as_slice() else { panic!("one private declaration") };
            assert!(matches!(&offer.action, Action::ChooseTriggerTargets { ability }
                if *ability == occurrence.ability));
            let [slot] = offer.choices.as_slice() else { panic!("one Equipment group") };
            assert_eq!((slot.id.as_str(), slot.min, slot.max), ("target_group_0", 0, 1));
            let value = |object| ChoiceValue::Target { target: Target::Object { object } };
            assert_eq!(slot.options, vec![value(equipment)]);
            let choices = |object| vec![ChoiceInput {
                slot: slot.id.clone(),
                values: vec![value(object)],
            }];
            let trigger = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
            let held = serde_json::to_vec(&game.snapshot()).unwrap();
            let mut stale = equipment;
            stale.incarnation += 1;
            for illegal in [foreign, stale, entrant] {
                let forged = command(&game, trigger, choices(illegal));
                assert_eq!(game.submit(&forged).unwrap_err().code, ErrorCode::InvalidSelection);
                assert_eq!(held, serde_json::to_vec(&game.snapshot()).unwrap());
            }
            let pick = command(&game, trigger, if case == Decline { vec![] } else { choices(equipment) });
            let mut replay = Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
            let submitted = game.submit(&pick).unwrap();
            assert_eq!(submitted.events, replay.submit(&pick).unwrap().events);
            let declared = if case == Decline { vec![] } else { vec![Target::Object { object: equipment }] };
            assert!(submitted.events.iter().any(|event| matches!(&event.kind,
                EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                    controller, targets, target_groups, ..
                }) if *controller == a && *targets == declared && target_groups.len() == 1
                    && target_groups[0].group.0 == 0
                    && usize::from(target_groups[0].count) == declared.len())));
            let pending = game.snapshot();
            let [frame] = stack(pending.state()) else { panic!("one trigger on stack") };
            assert_eq!(frame.object.source, Some(observer));
            assert_eq!(frame.object.targets, declared);
            assert_eq!(frame.trigger_context, occurrence.context);
            let stack_id = frame.id;
            let both = |game: &mut Game, replay: &mut Game, cmd: Command| {
                let step = game.submit(&cmd).unwrap();
                assert_eq!(step.events, replay.submit(&cmd).unwrap().events);
                assert_eq!(game.snapshot(), replay.snapshot());
                step
            };
            let pass = |game: &mut Game, replay: &mut Game, seat| {
                assert_eq!(game.decision_owner(), Some(seat));
                let cmd = command(game, |act| *act == Action::Pass, vec![]);
                both(game, replay, cmd)
            };
            if matches!(case, BounceSource | BounceEntrant | DestroyEquipment) {
                pass(&mut game, &mut replay, a);
                let object = match case {
                    BounceSource => observer,
                    BounceEntrant => entrant,
                    _ => equipment,
                };
                let hand = game.observe(Viewer::Seat(b)).unwrap();
                let [response] = hand.player(b).unwrap().hand.as_slice() else { panic!("one response") };
                let reply = command(
                    &game,
                    |act| matches!(act, Action::Cast { source, .. } if *source == response.reference),
                    vec![ChoiceInput { slot: "target_0".into(), values: vec![value(object)] }],
                );
                both(&mut game, &mut replay, reply);
                for seat in [b, c, d, a] {
                    pass(&mut game, &mut replay, seat);
                }
                assert!(game.snapshot().state().object(object).is_err());
            }
            for seat in [a, b, c] {
                pass(&mut game, &mut replay, seat);
            }
            let result = pass(&mut game, &mut replay, d);
            let changes: Vec<_> = result.events.iter().filter_map(|ev| match &ev.kind {
                EventKind::AttachmentChanged { source, target, previous } =>
                    Some((*source, *target, *previous, ev.cause)),
                _ => None,
            }).collect();
            assert_eq!(result.events.iter().any(|ev| matches!(ev.kind,
                EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == stack_id
            )), case == DestroyEquipment);
            let end = game.snapshot();
            assert!(stack(end.state()).is_empty());
            if matches!(case, SelfEntry | OtherEntry | BounceSource) {
                assert_eq!(changes, [(equipment, entrant, None, Some(discovery))]);
                assert_eq!(end.state().object(equipment).unwrap().attached_to,
                    Some(AttachmentTarget::Object(entrant)));
                assert!(end.state().object(entrant).unwrap().attachments.contains(&equipment));
                let post = game.observe(Viewer::Spectator).unwrap();
                let body = post.player(a).unwrap().battlefield.iter()
                    .find(|item| item.reference == entrant).unwrap();
                let (power, toughness) = match (source, case) {
                    ("Kemba, Kha Enduring", SelfEntry) => (5, 3),
                    ("Kemba, Kha Enduring", OtherEntry) => (5, 2),
                    ("Sokka and Suki", SelfEntry) => (5, 3),
                    _ => (4, 1),
                };
                assert_eq!((body.power, body.toughness), (Some(power), Some(toughness)));
            } else {
                assert!(changes.is_empty());
                if case != DestroyEquipment {
                    assert_eq!(end.state().object(equipment).unwrap().attached_to, None);
                }
            }
            let fingerprint = |g: &Game| digest(&SHA256, &serde_json::to_vec(&g.snapshot()).unwrap());
            assert_eq!(fingerprint(&game).as_ref(), fingerprint(&replay).as_ref());
        }
    }
}


#[test]
#[ignore = "requires the reviewed V6 pack with Sokka and Suki and the Ally token derivative"]
fn entry_attachment_empty_then_token_then_move_keeps_the_exact_previous_recipient() {
    use _np_rules_native::game::scheduler::stack;
    use _np_rules_native::game::state::{AttachmentTarget, ObjectKind};
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "entry-attachment-chain",
        &[
            ("Sokka and Suki", a, Zone::Hand),
            ("Bonesplitter", a, Zone::Hand),
            ("Expedition Envoy", a, Zone::Hand),
            ("Island", a, Zone::Battlefield),
            ("Mountain", a, Zone::Battlefield),
            ("Plains", a, Zone::Battlefield),
            ("Plains", a, Zone::Battlefield),
            ("Plains", a, Zone::Battlefield),
        ],
        2, a, GameConfig::default(),
    );
    let choose = |act: &Action| matches!(act, Action::ChooseTriggerTargets { .. });
    cast_named(&mut game, a, "Sokka and Suki", None);
    pass_round(&mut game, [a, b]);
    let first = decision(&game);
    let [offer] = first.offers.as_slice() else { panic!("empty Equipment declaration") };
    let [slot] = offer.choices.as_slice() else { panic!("one declared zero-width group") };
    assert_eq!((slot.id.as_str(), slot.min, slot.max), ("target_group_0", 0, 0));
    assert!(slot.options.is_empty());
    let zero = run(&mut game, choose);
    assert!(zero.events.iter().any(|ev| matches!(&ev.kind,
        EventKind::Scheduler(SchedulerEvent::TriggerDeclared { target_groups, targets, .. })
            if target_groups.len() == 1 && target_groups[0].count == 0 && targets.is_empty())));
    let skipped = pass_round(&mut game, [a, b]);
    assert!(!skipped.events.iter().any(|ev| matches!(ev.kind,
        EventKind::AttachmentChanged { .. } | EventKind::Scheduler(SchedulerEvent::StackFizzled { .. }))));
    assert!(stack(game.trusted_state()).is_empty());

    // The Equipment enters first. Its entry creates an Ally only when the
    // separate token trigger resolves. That token is the next trigger's subject.
    cast_named(&mut game, a, "Bonesplitter", None);
    pass_round(&mut game, [a, b]);
    assert_eq!(stack(game.trusted_state()).len(), 1);
    let equipment = game.observe(Viewer::Spectator).unwrap().player(a).unwrap()
        .battlefield.iter().find(|card| card.name.as_deref() == Some("Bonesplitter"))
        .unwrap().reference;
    let created = pass_round(&mut game, [a, b]);
    let tokens: Vec<_> = created.events.iter().filter_map(|ev| match &ev.kind {
        EventKind::ZoneChanged { origin: Zone::Outside, to: Some(object),
            destination: Zone::Battlefield, .. } => Some(*object),
        _ => None,
    }).collect();
    assert_eq!(tokens.len(), 1);
    let token = tokens[0];
    assert_eq!(game.trusted_state().object(token).unwrap().kind, ObjectKind::Token);
    let move_to = |game: &mut Game, recipient, previous| {
        let pick = command(game, choose, vec![ChoiceInput {
            slot: "target_group_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Object { object: equipment } }],
        }]);
        game.submit(&pick).unwrap();
        let pending = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut copy = Game::restore(catalog.clone(), serde_json::from_slice(&pending).unwrap()).unwrap();
        let resolved = pass_round(game, [a, b]);
        assert_eq!(resolved.events, pass_round(&mut copy, [a, b]).events);
        assert_eq!(game.snapshot(), copy.snapshot());
        let changes: Vec<_> = resolved.events.iter().filter_map(|ev| match &ev.kind {
            EventKind::AttachmentChanged { source, target, previous } =>
                Some((*source, *target, *previous)),
            _ => None,
        }).collect();
        assert_eq!(changes, [(equipment, recipient, previous)]);
        assert_eq!(game.trusted_state().object(equipment).unwrap().attached_to,
            Some(AttachmentTarget::Object(recipient)));
        assert!(game.trusted_state().object(recipient).unwrap().attachments.contains(&equipment));
    };
    move_to(&mut game, token, None);
    cast_named(&mut game, a, "Expedition Envoy", None);
    pass_round(&mut game, [a, b]);
    let envoy = game.observe(Viewer::Spectator).unwrap().player(a).unwrap()
        .battlefield.iter().find(|card| card.name.as_deref() == Some("Expedition Envoy"))
        .unwrap().reference;
    move_to(&mut game, envoy, Some(token));
    assert!(!game.trusted_state().object(token).unwrap().attachments.contains(&equipment));
    let end = game.observe(Viewer::Spectator).unwrap();
    let stats = |object| {
        let body = end.player(a).unwrap().battlefield.iter()
            .find(|item| item.reference == object).unwrap();
        (body.power, body.toughness)
    };
    assert_eq!(stats(token), (Some(1), Some(1)));
    assert_eq!(stats(envoy), (Some(4), Some(1)));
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
                        _np_rules_native::game::artifacts::Operation::Draw { amount: 1 }
                    )
                })
            })
    });
    let snapshot = game.snapshot();
    let [entry] = _np_rules_native::game::scheduler::stack(snapshot.state()) else {
        panic!("paid non-mana activation must use the stack")
    };
    assert_eq!(
        _np_rules_native::game::scheduler::StackKind::ActivatedAbility,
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
    use _np_rules_native::game::scheduler::{
        PriorityEdit, PriorityHoldView, PriorityWindowOutcome,
    };
    use _np_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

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
    use _np_rules_native::game::scheduler::PriorityWindowOutcome;
    use _np_rules_native::priority::yield_policy::YieldInvalidation;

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
    use _np_rules_native::game::scheduler::PriorityWindowOutcome;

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
    use _np_rules_native::game::scheduler::{PriorityEdit, PriorityHoldView};
    use _np_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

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
    use _np_rules_native::game::policy::{PilotError, Policy};
    use _np_rules_native::game::scheduler::{PriorityEdit, PriorityHoldView};
    use _np_rules_native::priority::{window::HoldStop, yield_policy::Step as PolicyStep};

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
    let (selected, pilot_profile) = _np_rules_native::game::profile::capture(select).unwrap();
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
        _np_rules_native::game::profile::capture(|| direct.submit(&accepted)).unwrap();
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
        use _np_rules_native::game::profile::Profile;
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
    use _np_rules_native::game::scheduler::PriorityWindowOutcome;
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
    use _np_rules_native::game::artifacts::ManaColor;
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
    let origin = &_np_rules_native::game::scheduler::stack(held.state())[0];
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


fn advance_without_optional_combat(game: &mut Game) -> Transition {
    // A declaration step may offer only the explicit combat action. Empty
    // declarations are legal in these fixtures and keep all permanents live.
    run(game, |action| matches!(action,
        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers))
}

#[test]
#[ignore = "requires a v6 card pack containing the pinned phasing ability"]
fn controlled_land_phasing_preserves_the_trigger_and_returns_at_untap() {
    use _np_rules_native::game::artifacts::Operation;
    use _np_rules_native::game::scheduler::stack;

    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "controlled-land-phasing",
        &[
            ("Taniwha", a, Zone::Battlefield),
            ("Island", a, Zone::Battlefield),
            ("Forest", a, Zone::Battlefield),
            ("Grizzly Bears", a, Zone::Battlefield),
            ("Island", b, Zone::Battlefield),
        ],
        2,
        a,
        GameConfig { auto_draw: false, ..GameConfig::default() },
    );
    let permanent = |name: &str, controller| {
        game.trusted_state().battlefield().find(|card| {
            card.controller == controller
                && catalog.cards().any(|def| def.id == card.definition && def.name == name)
        }).unwrap().reference()
    };
    let island = permanent("Island", a);
    let forest = permanent("Forest", a);
    let bear = permanent("Grizzly Bears", a);
    let opposing_land = permanent("Island", b);
    let source = permanent("Taniwha", a);

    for _ in 0..120 {
        if !stack(game.trusted_state()).is_empty() {
            break;
        }
        advance_without_optional_combat(&mut game);
    }
    assert_eq!(step(&game), Step::Upkeep);
    let [trigger] = stack(game.trusted_state()) else { panic!("expected one upkeep trigger"); };
    assert_eq!(trigger.object.controller, a);
    assert!(trigger.object.targets.is_empty());
    assert!(catalog.cards().any(|def| def.name == "Taniwha"
        && def.abilities.iter().any(|ab| ab.instructions == [Operation::PhaseOutControlledLands])));
    assert!(!game.trusted_state().object(source).unwrap().phased_out);

    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut restored = Game::restore(catalog.clone(), serde_json::from_slice(&before).unwrap()).unwrap();
    let result = pass_round(&mut game, [a, b]);
    assert_eq!(result.events, pass_round(&mut restored, [a, b]).events);
    assert!(result.events.iter().any(|event| matches!(&event.kind,
        EventKind::PermanentPhased { active, phased_out, phased_in, .. }
        if *active == a && phased_in.is_empty() && phased_out.len() == 2
            && phased_out.contains(&island) && phased_out.contains(&forest))));
    for object in [island, forest] {
        assert!(game.trusted_state().object(object).unwrap().phased_out);
    }
    for object in [bear, opposing_land, source] {
        assert!(!game.trusted_state().object(object).unwrap().phased_out);
    }

    let mut returned_at_untap = false;
    for _ in 0..120 {
        if !game.trusted_state().object(island).unwrap().phased_out {
            break;
        }
        let transition = advance_without_optional_combat(&mut game);
        assert_eq!(transition.events, advance_without_optional_combat(&mut restored).events);
        returned_at_untap |= transition.events.iter().any(|event| matches!(&event.kind,
            EventKind::PermanentPhased { active, phased_in, phased_out, .. }
                if *active == a && phased_in.contains(&island) && phased_in.contains(&forest)
                    && phased_out.contains(&source)));
    }
    assert!(returned_at_untap);
    assert!(!game.trusted_state().object(island).unwrap().phased_out);
    assert!(!game.trusted_state().object(forest).unwrap().phased_out);
    assert!(game.trusted_state().object(source).unwrap().phased_out);
}


#[test]
#[ignore = "requires a v6 card pack containing both source-and-attacker activations"]
fn exile_source_and_attacker_uses_one_batch_and_rejects_flying() {
    use _np_rules_native::game::{combat::attack_recipient, scheduler};

    let [a, b] = [SeatId(0), SeatId(1)];
    for name in ["Hunting Kavu", "Giant Trap Door Spider"] {
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6",
            "source-with-attacker-exile",
            &[
                ("Grizzly Bears", a, Zone::Battlefield),
                ("Storm Crow", a, Zone::Battlefield),
                (name, b, Zone::Battlefield),
                ("Mountain", b, Zone::Battlefield),
                ("Forest", b, Zone::Battlefield),
                ("Plains", b, Zone::Battlefield),
            ],
            2, b, GameConfig { auto_draw: false, ..GameConfig::default() },
        );
        let reference = |name: &str| {
            game.trusted_state().battlefield().find(|card| {
                catalog.cards().any(|def| def.id == card.definition && def.name == name)
            }).unwrap().reference()
        };
        let bear = reference("Grizzly Bears");
        let flyer = reference("Storm Crow");
        let source = reference(name);
        let lands = [reference("Mountain"), reference("Forest"), reference("Plains")];
        // The defending creature must have been controlled since the start of
        // B's turn before it can pay its printed tap-symbol cost on A's turn.
        for _ in 0..80 {
            let turn = scheduler::turn(game.trusted_state());
            if turn.active == a && turn.step == Step::PrecombatMain {
                break;
            }
            advance_without_optional_combat(&mut game);
        }
        assert_eq!(scheduler::turn(game.trusted_state()).active, a);
        assert_eq!(step(&game), Step::PrecombatMain);
        assert!(game.trusted_state().player(b).unwrap().turns_begun > 0);
        pass_round(&mut game, [a, b]);
        pass_round(&mut game, [a, b]);
        assert_eq!(step(&game), Step::DeclareAttackers);
        let attack = command(
            &game, |action| *action == Action::DeclareAttackers,
            [bear, flyer].into_iter().map(|attacker| ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: b } }],
            }).collect(),
        );
        game.submit(&attack).unwrap();
        for attacker in [bear, flyer] {
            assert_eq!(attack_recipient(game.trusted_state(), attacker), Some(AttackRecipient::Player(b)));
        }
        pass_round(&mut game, [a]);
        assert_eq!(game.decision_owner(), Some(b));
        for land in lands {
            run(&mut game, |action| matches!(action, Action::Activate {source,..} if *source == land));
        }
        let activate = |object| command(
            &game,
            |action| matches!(action, Action::Activate {source: candidate,..} if *candidate == source),
            vec![ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        );
        let bad = activate(flyer);
        let good = activate(bear);
        let offer = decision(&game).offers.into_iter().find(|offer| offer.id == good.offer_id).unwrap();
        let slot = offer.choices.iter().find(|slot| slot.id == "target_0").unwrap();
        assert!(slot.options.contains(&ChoiceValue::Target { target: Target::Object { object: bear } }));
        assert!(!slot.options.contains(&ChoiceValue::Target { target: Target::Object { object: flyer } }));
        let before = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), before);
        game.submit(&good).unwrap();
        let [ability] = scheduler::stack(game.trusted_state()) else { panic!("one paid activation") };
        assert_eq!(ability.object.source, Some(source));
        assert_eq!(ability.object.targets, [Target::Object { object: bear }]);
        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut replay = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
        let result = pass_round(&mut game, [b, a]);
        assert_eq!(result.events, pass_round(&mut replay, [b, a]).events);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.trusted_state().objects_in(a, Zone::Exile).len(), 1);
        assert_eq!(game.trusted_state().objects_in(b, Zone::Exile).len(), 1);
        assert!(game.trusted_state().object(flyer).is_ok());
        let moves: Vec<_> = result.events.iter().filter_map(|event| match event.kind {
            EventKind::ZoneChanged { from: Some(object), origin: Zone::Battlefield, destination: Zone::Exile, .. } =>
                Some((object, event.cause)),
            _ => None,
        }).collect();
        assert_eq!(moves.len(), 2);
        assert!(moves.iter().any(|(object, _)| *object == source));
        assert!(moves.iter().any(|(object, _)| *object == bear));
        assert!(moves[0].1.is_some());
        assert_eq!(moves[0].1, moves[1].1);
    }
}


#[test]
#[ignore = "requires the successor NP_NATIVE_GAME_PACK_V6 with Out of Time"]
fn counted_creature_phase_hold_uses_committed_roots_and_departure() {
    use _np_rules_native::game::scheduler::stack;

    let [a, b] = [SeatId(0), SeatId(1)];
    for (remove_before_entry_trigger, let_vanishing_resolve) in [(false, false), (true, false), (false, true)] {
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6", "counted-creature-phase",
            &[
                ("Out of Time", a, Zone::Hand),
                ("Llanowar Elves", a, Zone::Battlefield),
                ("Plains", a, Zone::Battlefield), ("Plains", a, Zone::Battlefield),
                ("Grizzly Bears", b, Zone::Battlefield),
                ("Plains", b, Zone::Battlefield), ("Plains", b, Zone::Battlefield),
                ("Disenchant", b, Zone::Hand),
            ], 2, a, GameConfig { auto_draw: false, ..GameConfig::default() },
        );
        let named = |game: &Game, name: &str| {
            game.trusted_state().battlefield().find(|card| {
                catalog.card(&card.definition).is_some_and(|def| def.name == name)
            }).unwrap().reference()
        };
        let elf = named(&game, "Llanowar Elves");
        let bear = named(&game, "Grizzly Bears");
        run(&mut game, |action| matches!(action, Action::Activate {source,..} if *source == elf));
        cast_named(&mut game, a, "Out of Time", None);
        pass_round(&mut game, [a, b]);
        let source = named(&game, "Out of Time");
        assert_eq!(stack(game.trusted_state()).len(), 1);
        assert!(game.trusted_state().object(elf).unwrap().tapped);

        let destroy_source = |game: &mut Game| {
            pass_round(game, [a]);
            cast_named(game, b, "Disenchant", Some(Target::Object { object: source }));
            pass_round(game, [b, a])
        };
        if remove_before_entry_trigger {
            destroy_source(&mut game);
        }
        let before = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut restored = Game::restore(catalog.clone(), serde_json::from_slice(&before).unwrap()).unwrap();
        let result = pass_round(&mut game, [a, b]);
        assert_eq!(result.events, pass_round(&mut restored, [a, b]).events);
        assert!(!game.trusted_state().object(elf).unwrap().tapped);
        let phased = result.events.iter().any(|event| matches!(&event.kind,
            EventKind::PermanentPhased { phased_out, .. }
                if phased_out.len() == 2 && phased_out.contains(&elf) && phased_out.contains(&bear)));
        assert_eq!(phased, !remove_before_entry_trigger);
        if !remove_before_entry_trigger {
            assert_eq!(game.trusted_state().counter_count(source, "time").unwrap(), 2);
            assert!(game.trusted_state().object(bear).unwrap().phased_out);
            let departure = if let_vanishing_resolve {
                let mut removals = Vec::new();
                let mut final_transition = None;
                for _ in 0..160 {
                    if game.trusted_state().object(source).is_err() {
                        break;
                    }
                    let transition = advance_without_optional_combat(&mut game);
                    removals.extend(transition.events.iter().filter_map(|event| match &event.kind {
                        EventKind::CounterRemoved { subject, counter, amount, .. }
                            if *subject == source && counter == "time" => Some(*amount),
                        _ => None,
                    }));
                    final_transition = Some(transition);
                }
                assert_eq!(removals, [1, 1]);
                assert!(game.trusted_state().object(source).is_err());
                final_transition.unwrap()
            } else {
                destroy_source(&mut game)
            };
            let source_move = departure.events.iter().find(|event| matches!(event.kind,
                EventKind::ZoneChanged { from: Some(object), origin: Zone::Battlefield,
                    destination: Zone::Graveyard, .. } if object == source)).unwrap();
            assert!(departure.events.iter().any(|event| event.cause == Some(source_move.id) && matches!(&event.kind,
                EventKind::PermanentPhased { phased_in, phased_out, .. }
                    if phased_out.is_empty() && phased_in.len() == 2
                        && phased_in.contains(&elf) && phased_in.contains(&bear))));
            let snapshot = game.snapshot();
            assert_eq!(Game::restore(catalog.clone(), snapshot.clone()).unwrap().snapshot(), snapshot);
        }
        for creature in [elf, bear] {
            assert!(!game.trusted_state().object(creature).unwrap().phased_out);
        }
    }
}

#[test]
#[ignore = "requires the successor NP_NATIVE_GAME_PACK_V6 with The Phasing of Zhalfir"]
fn saga_control_phase_hold_preserves_read_ahead_and_original_source_lifetime() {
    use _np_rules_native::game::layers::PhaseReturn;
    use _np_rules_native::game::scheduler::stack;

    let [a, b] = [SeatId(0), SeatId(1)];
    for remove_before_resolution in [false, true] {
        let (_, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6", "saga-control-phase-hold",
            &[
                ("The Phasing of Zhalfir", a, Zone::Hand),
                ("Island", a, Zone::Battlefield), ("Island", a, Zone::Battlefield),
                ("Island", a, Zone::Battlefield), ("Island", a, Zone::Battlefield),
                ("Grizzly Bears", b, Zone::Battlefield),
                ("Plains", b, Zone::Battlefield), ("Plains", b, Zone::Battlefield),
                ("Disenchant", b, Zone::Hand),
            ], 2, a, GameConfig { auto_draw: false, ..GameConfig::default() },
        );
        let bear = game.observe(Viewer::Seat(b)).unwrap().player(b).unwrap().battlefield
            .iter().find(|card| card.name.as_deref() == Some("Grizzly Bears")).unwrap().reference;
        cast_named(&mut game, a, "The Phasing of Zhalfir", None);
        pass_round(&mut game, [a, b]);
        let choose = command(&game, |action| *action == Action::Choose, vec![ChoiceInput {
            slot: "entry_read_ahead".into(), values: vec![ChoiceValue::Option { id: "2".into() }],
        }]);
        game.submit(&choose).unwrap();
        let saga = game.observe(Viewer::Seat(a)).unwrap().player(a).unwrap().battlefield
            .iter().find(|card| card.name.as_deref() == Some("The Phasing of Zhalfir")).unwrap().reference;
        assert_eq!(game.trusted_state().counter_count(saga, "lore").unwrap(), 2);
        let nominate = command(&game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![
                ChoiceValue::Target { target: Target::Object { object: bear } },
            ] }]);
        game.submit(&nominate).unwrap();
        let [chapter] = stack(game.trusted_state()) else { panic!("read ahead must skip chapter I"); };
        assert_eq!(chapter.object.source, Some(saga));
        if remove_before_resolution {
            pass_round(&mut game, [a]);
            cast_named(&mut game, b, "Disenchant", Some(Target::Object {object:saga}));
            pass_round(&mut game, [b, a]);
        }
        pass_round(&mut game, [a, b]);
        let target = game.trusted_state().object(bear).unwrap();
        assert!(target.phased_out);
        let duration = target.phasing_record.unwrap().return_rule;
        if remove_before_resolution {
            assert_eq!(duration, PhaseReturn::Untap);
        } else {
            assert!(matches!(duration, PhaseReturn::WhileSourceControlled { source, controller, .. }
                if source == saga && controller == a));
        }
    }
}


#[test]
#[ignore = "requires the successor NP_NATIVE_GAME_PACK_V6 with Robe of Stars"]
fn equipped_phasing_preserves_live_attachment_and_activation_lki() {
    use _np_rules_native::game::artifacts::Operation;

    let [a, b] = [SeatId(0), SeatId(1)];
    for remove_equipment in [false, true] {
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6", "equipped-phasing-attachment",
            &[
                ("Robe of Stars", a, Zone::Battlefield),
                ("Grizzly Bears", a, Zone::Battlefield),
                ("Plains", a, Zone::Battlefield), ("Plains", a, Zone::Battlefield),
                ("Plains", a, Zone::Battlefield),
                ("Plains", b, Zone::Battlefield), ("Plains", b, Zone::Battlefield),
                ("Disenchant", b, Zone::Hand),
            ], 2, a, GameConfig::default(),
        );
        let named = |game: &Game, name: &str| {
            game.observe(Viewer::Seat(a)).unwrap().player(a).unwrap().battlefield.iter()
                .find(|card| card.name.as_deref() == Some(name)).unwrap().reference
        };
        let robe = named(&game, "Robe of Stars");
        let creature = named(&game, "Grizzly Bears");
        let phase_ability = catalog.cards().find(|def| def.name == "Robe of Stars").unwrap()
            .abilities.iter().find(|ab| ab.instructions == [Operation::PhaseOutEquippedCreature])
            .unwrap().id.clone();
        let equip = command(&game, |action| matches!(action, Action::Activate {source, ability}
            if *source == robe && *ability != phase_ability),
            vec![ChoiceInput {slot:"target_0".into(), values:vec![
                ChoiceValue::Target { target:Target::Object { object:creature } },
            ]}]);
        game.submit(&equip).unwrap();
        pass_round(&mut game, [a, b]);
        let activated = run(&mut game, |action| matches!(action, Action::Activate {source, ability}
            if *source == robe && *ability == phase_ability));
        assert!(activated.events.iter().any(|event| matches!(&event.kind,
            EventKind::AbilityActivated { source, equipment_attachment: Some(snapshot), .. }
            if *source == robe && snapshot.equipped == Some(creature))));
        if remove_equipment {
            pass_round(&mut game, [a]);
            cast_named(&mut game, b, "Disenchant", Some(Target::Object {object:robe}));
            pass_round(&mut game, [b, a]);
            assert!(game.trusted_state().object(robe).is_err());
        }
        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut restored = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
        assert_eq!(pass_round(&mut game, [a, b]).events, pass_round(&mut restored, [a, b]).events);
        assert!(game.trusted_state().object(creature).unwrap().phased_out);
        if !remove_equipment {
            assert!(game.trusted_state().object(robe).unwrap().phased_out);
        }
    }
}

#[test]
fn turn_step_automatic_actions_follow_the_native_config() {
    use _np_rules_native::game::scheduler::{phase_index, step_occurrence, turn, upkeep_completed};

    let [a, b] = [SeatId(0), SeatId(1)];
    let catalog = catalog();
    let mut observations = Vec::new();
    for enabled in [false, true] {
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: format!("automatic-actions-{enabled}"),
                seed: 55,
                first_player: a,
                config: GameConfig {
                    auto_draw: enabled,
                    auto_untap: enabled,
                    ..GameConfig::default()
                },
                players: [a, b].iter().map(|seat| FixturePlayer {
                    label: format!("Seat {}", seat.0),
                    life: 40,
                }).collect(),
                cards: vec![
                    FixtureCard {
                        definition: PLAINS.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: PLAINS.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        ).unwrap();
        let read = |game: &Game| {
            let view = game.observe(Viewer::Seat(b)).unwrap();
            let player = view.player(b).unwrap();
            json!({
                "turn": turn(game.trusted_state()).number,
                "step": view.turn.step,
                "phase_index": phase_index(game.trusted_state()),
                "step_occurrence": step_occurrence(game.trusted_state()),
                "auto_untap": game.trusted_state().config().auto_untap,
                "auto_draw": game.trusted_state().config().auto_draw,
                "tapped": player.battlefield[0].tapped,
                "hand": player.hand_count,
                "library": player.library_count,
                "upkeep_completed": upkeep_completed(game.trusted_state()),
                "turns_begun": player.turns_begun,
            })
        };
        let before = read(&game);
        assert_eq!(true, before["tapped"]);
        assert_eq!(0, before["hand"]);
        while step(&game) != Step::Upkeep {
            pass_round(&mut game, [a, b]);
        }
        assert_eq!(2, turn(game.trusted_state()).number);
        assert_eq!(Some(b), game.decision_owner());
        let upkeep = read(&game);
        assert_eq!(!enabled, upkeep["tapped"]);
        assert_eq!(1, upkeep["phase_index"]);
        assert!(upkeep["step_occurrence"].as_u64().unwrap() > before["step_occurrence"].as_u64().unwrap());
        assert_eq!(1, upkeep["turns_begun"]);
        assert!(upkeep["upkeep_completed"].is_null());
        let bound = game.snapshot();
        let reply = command(&game, |a| *a == Action::Pass, Vec::new());
        let mut foreign = reply.clone();
        foreign.pilot = a;
        let denied = game.submit(&foreign).unwrap_err().code;
        assert_eq!(denied, ErrorCode::ForeignPilot);
        assert_eq!(bound, game.snapshot());
        let refused = read(&game);
        let mut restored = Game::restore(catalog.clone(), serde_json::from_slice(
            &serde_json::to_vec(&bound).unwrap()
        ).unwrap()).unwrap();
        let restore = read(&restored);
        assert_eq!(upkeep, restore);
        let draw_result = pass_round(&mut game, [b, a]);
        assert_eq!(Step::Draw, step(&game));
        assert_eq!(draw_result.events, pass_round(&mut restored, [b, a]).events);
        let drew = draw_result.events.iter().any(|event| matches!(event.kind,
            EventKind::CardDrawn { seat, .. } if seat == b));
        assert_eq!(enabled, drew);
        let draw = read(&game);
        assert_eq!(2, draw["phase_index"]);
        assert_eq!(upkeep["step_occurrence"].as_u64().unwrap() + 1, draw["step_occurrence"]);
        assert_eq!(usize::from(enabled), draw["hand"]);
        assert_eq!(usize::from(!enabled), draw["library"]);
        assert_eq!(game.snapshot(), restored.snapshot());
        observations.push(json!({
            "before": before,
            "after_untap": upkeep,
            "after_draw": draw,
            "drew": drew,
            "restored": restore,
            "refused": refused,
            "error": denied,
        }));
    }
    write_scheduler_observation("turn-step-automatic-actions.json", &json!(observations));
}

#[test]
#[ignore = "requires the approved V6 native source with Plains and Isamaru"]
fn paid_london_mulligan_uses_actual_guard_then_a_separate_keeper_choice() {
    use _np_rules_native::game::scheduler::{
        MulliganStatus, OpeningDecisionKind, mulligan_penalty, mulligan_round, mulligan_status,
        opening_decision_scope, upkeep_completed,
    };

    let [a, b] = [SeatId(0), SeatId(1)];
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("approved V6 native pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let mut observations = Vec::new();
    for guard in [false, true] {
        let mut game = Game::create(catalog.clone(), DeckSetup {
            game_id: format!("paid-london-{guard}"),
            players: [a, b].iter().map(|seat| PlayerSetup {
                label: format!("Seat {}", seat.0),
                library: vec![PLAINS.into(); 99],
                commanders: vec![ISAMARU.into()],
            }).collect(),
            seed: 903,
            first_player: a,
            config: GameConfig {
                opening_hand_size: 3,
                free_mulligans: Some(0),
                first_player_draws_on_turn_one: Some(true),
                realistic_mulligan_guard: guard,
                ..GameConfig::default()
            },
        }).unwrap();
        let read = |game: &Game| {
            let state = game.trusted_state();
            let view = game.observe(Viewer::Seat(a)).unwrap();
            let player = view.player(a).unwrap();
            let other = game.observe(Viewer::Seat(b)).unwrap();
            json!({
                "opening_hand_size": state.config().opening_hand_size,
                "free_mulligans": state.config().free_mulligans,
                "first_player_draws": state.config().first_player_draws_on_turn_one,
                "guard": state.config().realistic_mulligan_guard,
                "round": mulligan_round(state),
                "penalty": mulligan_penalty(state, a).unwrap(),
                "status": mulligan_status(state, a).unwrap(),
                "taken": state.player(a).unwrap().mulligans_taken,
                "kept": state.player(a).unwrap().kept_hand,
                "own_hand": player.hand_count,
                "foreign_visible_hand": other.player(a).unwrap().hand.len(),
                "scope": opening_decision_scope(state, a).unwrap(),
                "foreign_scope": opening_decision_scope(state, b).unwrap(),
                "decision": game.decision_owner(),
                "decision_id": view.decision.as_ref().map(|decision| decision.id),
                "step": view.turn.step,
                "upkeep_completed": upkeep_completed(state),
            })
        };
        let before = read(&game);
        let missing = command(&game, |action| *action == Action::Mulligan, Vec::new());
        let unauthorized = game.snapshot();
        let denial = if guard {
            let error = game.submit(&missing).unwrap_err();
            assert_eq!(error.code, ErrorCode::InvalidSelection);
            let blank = command(&game, |action| *action == Action::Mulligan, vec![
                ChoiceInput { slot: "override_reason".into(), values: vec![
                    ChoiceValue::Text { text: "  ".into() }
                ]},
            ]);
            assert_eq!(game.submit(&blank).unwrap_err().code, ErrorCode::InvalidSelection);
            assert_eq!(unauthorized, game.snapshot());
            Some(error.code)
        } else {
            None
        };
        let refused = read(&game);
        let reasons = if guard {
            vec![ChoiceInput { slot: "override_reason".into(), values: vec![
                ChoiceValue::Text { text: "Exercise the paid redraw".into() }
            ]}]
        } else {
            Vec::new()
        };
        let request = command(&game, |action| *action == Action::Mulligan, reasons);
        game.submit(&request).unwrap();
        assert_eq!(mulligan_penalty(game.trusted_state(), a).unwrap(), 0);
        assert_eq!(mulligan_round(game.trusted_state()), 1);
        let declaration_wait = read(&game);
        assert_eq!(Some(b), game.decision_owner());
        run(&mut game, |action| *action == Action::Keep);
        assert_eq!(mulligan_round(game.trusted_state()), 2);
        assert_eq!(mulligan_penalty(game.trusted_state(), a).unwrap(), 1);
        assert_eq!(mulligan_status(game.trusted_state(), a).unwrap(), MulliganStatus::Pending);
        assert_eq!(3, game.observe(Viewer::Seat(a)).unwrap().player(a).unwrap().hand_count);
        let redrawn = read(&game);
        run(&mut game, |action| *action == Action::Keep);
        assert_eq!(mulligan_status(game.trusted_state(), a).unwrap(), MulliganStatus::Bottoming);
        let scope = opening_decision_scope(game.trusted_state(), a).unwrap().unwrap();
        assert_eq!(OpeningDecisionKind::Bottom, scope.kind);
        assert!(!scope.simultaneous);
        assert_eq!(1, scope.penalty);
        assert_eq!(None, opening_decision_scope(game.trusted_state(), b).unwrap());
        assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
        let held = read(&game);
        let frozen = game.snapshot();
        assert_eq!(game.submit(&request).unwrap_err().code, ErrorCode::StaleRevision);
        assert_eq!(frozen, game.snapshot());
        let bottom = decision(&game).offers[0].choices[0].options[0].clone();
        let reply = command(&game, |action| *action == Action::Choose, vec![
            ChoiceInput { slot: "bottom".into(), values: vec![bottom] },
        ]);
        let mut restored = Game::restore(catalog.clone(), serde_json::from_slice(
            &serde_json::to_vec(&frozen).unwrap()
        ).unwrap()).unwrap();
        let replayed = read(&restored);
        assert_eq!(held, replayed);
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let kept = read(&game);
        assert_eq!(MulliganStatus::Kept, mulligan_status(game.trusted_state(), a).unwrap());
        assert_eq!(2, kept["own_hand"]);
        assert_eq!(Step::Upkeep, step(&game));
        assert_eq!(Some(false), upkeep_completed(game.trusted_state()));
        let draw_result = pass_round(&mut game, [a, b]);
        assert_eq!(Some(true), upkeep_completed(game.trusted_state()));
        assert_eq!(Step::Draw, step(&game));
        assert!(draw_result.events.iter().any(|event| matches!(event.kind,
            EventKind::CardDrawn { seat, .. } if seat == a)));
        let after_upkeep = read(&game);
        while step(&game) != Step::Upkeep {
            pass_round(&mut game, [a, b]);
        }
        let next_turn = read(&game);
        assert_eq!(Some(false), upkeep_completed(game.trusted_state()));
        observations.push(json!({
            "before": before,
            "refused": refused,
            "guard_error": denial,
            "declared": declaration_wait,
            "redrawn": redrawn,
            "held": held,
            "restored": replayed,
            "kept": kept,
            "after_upkeep": after_upkeep,
            "next_turn": next_turn,
        }));
    }
    write_scheduler_observation("paid-london-mulligan.json", &json!(observations));
}

fn write_scheduler_observation(name: &str, observed: &Value) {
    if let Some(directory) = std::env::var_os("NP_NATIVE_SCHEDULER_EVIDENCE") {
        let out = std::path::PathBuf::from(directory);
        std::fs::create_dir_all(&out).unwrap();
        std::fs::write(out.join(name), serde_json::to_vec_pretty(observed).unwrap()).unwrap();
    }
}

#[test]
#[ignore = "requires the approved V6 native Lightning Bolt source"]
fn cast_note_is_owned_by_the_authentic_stack_author_and_reopens_privately() {
    use _np_rules_native::game::events::{EventScope, event_scope};
    use _np_rules_native::game::scheduler::{stack, stack_note};
    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "lightning-bolt-private-note",
        &[("Mountain", a, Zone::Battlefield), ("Lightning Bolt", a, Zone::Hand)],
        2,
        a,
        GameConfig::default(),
    );
    let read = |game: &Game| {
        let state = game.trusted_state();
        let entry = stack(state).last();
        json!({
            "stack": entry.map(|entry| entry.id),
            "note_receipt": entry.and_then(|entry| entry.note),
            "author": entry.and_then(|entry| stack_note(state, entry, a)).map(|note| note.author),
            "other_seat_can_read": entry.and_then(|entry| stack_note(state, entry, b)).is_some(),
        })
    };
    let before = read(&game);
    let accepted_text = "Resolve when my opponent confirms this priority pass";
    let cast = command(&game, |action| matches!(action, Action::Cast { .. }), vec![
        ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: b } }],
        },
        ChoiceInput {
            slot: "note".into(),
            values: vec![ChoiceValue::Text { text: accepted_text.into() }],
        },
    ]);
    let mut foreign = cast.clone();
    foreign.pilot = b;
    let before_forged = game.snapshot();
    let denied = game.submit(&foreign).unwrap_err().code;
    assert_eq!(ErrorCode::ForeignPilot, denied);
    assert_eq!(before_forged, game.snapshot());
    let refused = read(&game);
    let cast = game.submit(&cast).unwrap();
    let [entry] = stack(game.trusted_state()) else {
        panic!("the actual cast places a physical spell")
    };
    let note = stack_note(game.trusted_state(), entry, a).unwrap();
    assert_eq!(a, note.author);
    assert_eq!(accepted_text, note.text);
    assert_eq!(None, stack_note(game.trusted_state(), entry, b));
    let receipt = cast.events.iter().find(|event| Some(event.id) == entry.note).unwrap();
    assert_eq!(EventScope::Seat(a), event_scope(receipt));
    assert_eq!(entry.action_announcement, receipt.cause);
    let held = read(&game);
    let snapshot = game.snapshot();
    let mut lost: Value = serde_json::to_value(&snapshot).unwrap();
    lost["state"]["scheduler"]["stack"][0].as_object_mut().unwrap().remove("note");
    let missing = Game::restore(catalog.clone(), serde_json::from_value(lost).unwrap())
        .err().unwrap().code;
    assert_eq!(ErrorCode::InvalidState, missing);
    let mut restored = Game::restore(catalog, serde_json::from_slice(
        &serde_json::to_vec(&snapshot).unwrap()
    ).unwrap()).unwrap();
    let reopened = read(&restored);
    assert_eq!(held, reopened);
    let saved = stack(restored.trusted_state())[0].clone();
    assert_eq!(accepted_text, stack_note(restored.trusted_state(), &saved, a).unwrap().text);
    assert_eq!(
        pass_round(&mut game, [a, b]).events,
        pass_round(&mut restored, [a, b]).events,
    );
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(None, stack_note(game.trusted_state(), &saved, a));
    assert_eq!(37, game.trusted_state().player(b).unwrap().life);
    write_scheduler_observation("cast-private-stack-note.json", &json!({
        "before": before, "refused": refused, "foreign_error": denied, "held": held,
        "restored": reopened, "tampered_error": missing, "terminal": read(&game),
    }));
}

#[test]
#[ignore = "requires the approved V6 Lightning Bolt and commander source"]
fn resolved_spell_holds_actual_post_resolution_priority_during_commander_choice() {
    use _np_rules_native::game::scheduler::{
        post_resolution_priority_seat, priority_concession_resume_from,
    };
    let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("approved V6 native pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
        game_id: "post-resolution-commander".into(),
        seed: 73,
        first_player: a,
        config: GameConfig::default(),
        players: [a, b, c].iter().map(|seat| FixturePlayer {
            label: format!("Seat {}", seat.0),
            life: 40,
        }).collect(),
        cards: [
            (MOUNTAIN, a, Zone::Battlefield, false),
            (LIGHTNING_BOLT, a, Zone::Hand, false),
            (ISAMARU, b, Zone::Battlefield, true),
        ].into_iter().map(|(definition, owner, zone, commander)| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone,
            tapped: false, commander,
        }).collect(),
    }).unwrap();
    let isamaru = game.observe(Viewer::Seat(a)).unwrap().player(b).unwrap().battlefield[0].reference;
    let read = |game: &Game| {
        let state = game.trusted_state();
        json!({
            "concession_resume": priority_concession_resume_from(state),
            "post_resolution": post_resolution_priority_seat(state),
            "pilot": game.decision_owner(),
            "stack_items": _np_rules_native::game::scheduler::stack(state).len(),
        })
    };
    let before = read(&game);
    assert!(before["post_resolution"].is_null());
    run(&mut game, |action| matches!(action, Action::Activate { .. }));
    cast_named(&mut game, a, "Lightning Bolt", Some(Target::Object { object: isamaru }));
    let cast = read(&game);
    assert_eq!(1, cast["stack_items"]);
    assert!(cast["post_resolution"].is_null());
    let resolved = pass_round(&mut game, [a, b, c]);
    let terminal = resolved.events.iter().find(|event| matches!(
        event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { .. })
    )).expect("the granted spell actually resolved").id;
    let held = read(&game);
    assert_eq!(Some(a), post_resolution_priority_seat(game.trusted_state()));
    assert_eq!(Some(b), game.decision_owner());
    assert_eq!(0, held["stack_items"]);
    let grant = command(&game, |action| matches!(action, Action::CommanderZone { .. }), vec![
        ChoiceInput { slot: "commander_zone".into(), values: vec![
            ChoiceValue::Option { id: "remain".into() }
        ]},
    ]);
    let snapshot = game.snapshot();
    let mut foreign = grant.clone();
    foreign.pilot = c;
    let error = game.submit(&foreign).unwrap_err().code;
    assert_eq!(ErrorCode::ForeignPilot, error);
    let refused = read(&game);
    assert_eq!(held, refused);
    assert_eq!(snapshot, game.snapshot());
    let mut restored = Game::restore(catalog.clone(), serde_json::from_slice(
        &serde_json::to_vec(&snapshot).unwrap()
    ).unwrap()).unwrap();
    let reopened = read(&restored);
    assert_eq!(held, reopened);
    assert_eq!(game.submit(&grant).unwrap().events, restored.submit(&grant).unwrap().events);
    assert_eq!(game.snapshot(), restored.snapshot());
    let resumed = read(&game);
    assert_eq!(None, post_resolution_priority_seat(game.trusted_state()));
    assert_eq!(Some(a), game.decision_owner());
    write_scheduler_observation("post-resolution-priority.json", &json!({
        "before":before, "cast":cast, "held":held, "terminal":terminal, "refused":refused,
        "error": error, "restored":reopened, "resumed":resumed,
    }));
}
#[test]
#[ignore = "requires the approved V6 StateAuthority source"]
fn explicit_native_yield_binds_terms_to_the_actual_pass_and_expires_after_restore() {
    use _np_rules_native::game::scheduler::PriorityWindowOutcome;
    use _np_rules_native::game::view::browser;
    use _np_rules_native::priority::yield_policy::YieldInvalidation;

    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "native-explicit-yield-lifetime",
        &[("Forest", a, Zone::Library), ("Forest", b, Zone::Library)],
        2,
        a,
        GameConfig {
            priority_controls: true,
            auto_pass_empty_priority: Some(false),
            manual_active_main_phase: Some(false),
            ..GameConfig::default()
        },
    );
    assert_eq!(Some(a), game.decision_owner());
    let first = run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    assert!(first.events.iter().any(|event| matches!(
        &event.kind,
        EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat,
            outcome: PriorityWindowOutcome::Issued,
            facts: Some(facts), ..
        }) if *seat == b && facts.meaningful_offers.is_empty()
    )));

    fn option(slot: &str, id: &str) -> ChoiceInput {
        ChoiceInput {
            slot: slot.into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }
    }
    let proposed = command(&game, |action| *action == Action::Pass, vec![
        option("yield", "auto_if_no_response"),
        option("yield_expire_on_stack_change", "no"),
        option("yield_expire_on_hand_change", "yes"),
        option("yield_expire_on_battlefield_change", "no"),
        option("yield_stop_phase", "combat"),
        option("yield_stop_step", "beginning_combat"),
        ChoiceInput {
            slot: "yield_expires_turn_sequence".into(),
            values: vec![ChoiceValue::WideNumber { value: 4 }],
        },
        ChoiceInput {
            slot: "yield_note".into(),
            values: vec![ChoiceValue::Text { text: "Seat B combat stop".into() }],
        },
    ]);
    let before = game.snapshot();
    let mut foreign = proposed.clone();
    foreign.pilot = a;
    assert_eq!(ErrorCode::ForeignPilot, game.submit(&foreign).unwrap_err().code);
    assert_eq!(before, game.snapshot());

    let pass_id = proposed.offer_id;
    let response = json!({
        "expected_revision": proposed.expected_revision,
        "decision_id": proposed.decision_id,
        "offer_id": pass_id,
        "choices": {
            "yield": "auto_if_no_response",
            "yield_expires_turn_sequence": "4",
            "yield_expire_on_stack_change": "no",
            "yield_expire_on_hand_change": "yes",
            "yield_expire_on_battlefield_change": "no",
            "yield_stop_phase": "combat",
            "yield_stop_step": "beginning_combat",
            "yield_note": "Seat B combat stop",
        },
    });
    let own_offer = browser::capture(&game.observe(Viewer::Seat(b)).unwrap()).unwrap();
    assert!(own_offer.to_string().contains("\"maximum\":\"18446744073709551615\""));
    assert!(!browser::capture(&game.observe(Viewer::Seat(a)).unwrap()).unwrap()
        .to_string().contains("yield_lifetime"));
    assert_eq!(ErrorCode::ForeignPilot, browser::submit(
        &mut game, a, &serde_json::to_vec(&response).unwrap()
    ).unwrap_err().code);
    let mut malformed = response.clone();
    malformed["choices"]["yield_expires_turn_sequence"] = json!(4);
    assert_eq!(ErrorCode::InvalidSelection, browser::submit(
        &mut game, b, &serde_json::to_vec(&malformed).unwrap()
    ).unwrap_err().code);
    malformed["choices"]["yield_expires_turn_sequence"] = json!("04");
    assert_eq!(ErrorCode::InvalidSelection, browser::submit(
        &mut game, b, &serde_json::to_vec(&malformed).unwrap()
    ).unwrap_err().code);
    malformed["choices"]["yield_expires_turn_sequence"] = json!("1");
    assert_eq!(ErrorCode::InvalidSelection, browser::submit(
        &mut game, b, &serde_json::to_vec(&malformed).unwrap()
    ).unwrap_err().code);
    malformed["choices"]["yield_expires_turn_sequence"] = json!("4");
    malformed["choices"]["yield_stop_phase"] = json!("ending");
    assert_eq!(ErrorCode::InvalidSelection, browser::submit(
        &mut game, b, &serde_json::to_vec(&malformed).unwrap()
    ).unwrap_err().code);
    assert_eq!(before, game.snapshot());

    let mut browser_game = Game::restore(catalog.clone(), before).unwrap();
    let submitted = browser::submit(&mut browser_game, b, &serde_json::to_vec(&response).unwrap())
        .unwrap();
    let accepted = game.submit(&proposed).unwrap();
    assert_eq!(accepted.revision, submitted["revision"]);
    assert_eq!(game.snapshot(), browser_game.snapshot());
    assert_eq!(Some(a), game.decision_owner());
    assert_eq!(Step::BeginningCombat, step(&game));
    let installed = game.snapshot();
    let raw = serde_json::to_value(&installed).unwrap();
    let policy = raw.pointer("/state/scheduler/priority_controls/seats/1/yielded/policy").unwrap();
    assert_eq!(policy["mode"], "auto_if_no_response");
    assert_eq!(policy["created_revision"], accepted.revision);
    assert_eq!(policy["created_active_player"], 0);
    assert_eq!(policy["created_phase"], "precombat_main");
    assert_eq!(policy["created_step"], "precombat_main");
    assert_eq!(policy["expires_turn_sequence"], 4);
    assert_eq!(policy["expires_on_stack_change"], false);
    assert_eq!(policy["expires_on_hand_change"], true);
    assert_eq!(policy["expires_on_battlefield_change"], false);
    assert_eq!(policy["stop_phase"], "combat");
    assert_eq!(policy["stop_step"]["exact"], "beginning_combat");
    assert_eq!(policy["note"], "Seat B combat stop");

    let own_view = browser::capture(&game.observe(Viewer::Seat(b)).unwrap()).unwrap();
    assert_eq!("Seat B combat stop", own_view["lifecycle"]["active_yield"]["note"]);
    assert_eq!("4", own_view["lifecycle"]["active_yield"]["expires_turn_sequence"]);
    let mut corrupted = raw.clone();
    *corrupted.pointer_mut("/state/scheduler/priority_controls/seats/1/yielded/policy/note").unwrap()
        = json!("Unauthorized alteration");
    let corrupted = serde_json::from_value::<Snapshot>(corrupted).unwrap();
    assert!(Game::restore(catalog.clone(), corrupted).is_err());

    for viewer in [Viewer::Seat(a), Viewer::Spectator] {
        let view = browser::capture(&game.observe(viewer).unwrap()).unwrap();
        assert!(!view.to_string().contains("Seat B combat stop"));
    }

    let mut reopened = Game::restore(catalog, installed.clone()).unwrap();
    assert_eq!(installed, reopened.snapshot());
    assert_eq!(ErrorCode::StaleRevision, reopened.submit(&proposed).unwrap_err().code);
    assert_eq!(installed, reopened.snapshot());
    let pass = command(&game, |action| *action == Action::Pass, Vec::new());
    let original = game.submit(&pass).unwrap();
    let resumed = reopened.submit(&pass).unwrap();
    assert_eq!(original.events, resumed.events);
    assert_eq!(reopened.snapshot(), game.snapshot());
    assert!(resumed.events.iter().any(|event| matches!(
        &event.kind,
        EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat,
            outcome: PriorityWindowOutcome::Issued,
            yield_invalidation: Some(YieldInvalidation::Phase), ..
        }) if *seat == b
    )));
    assert_eq!(Some(b), reopened.decision_owner());
    let restored = serde_json::to_value(reopened.snapshot()).unwrap();
    assert!(restored.pointer("/state/scheduler/priority_controls/seats/1/yielded").unwrap().is_null());
    write_scheduler_observation("priority-explicit-lifetime.json", &json!({
        "issued": first.events,
        "accepted": accepted.events,
        "consent": policy,
        "visible_to_owner": own_view["lifecycle"]["active_yield"],
        "resumed": resumed.events,
        "retired": restored.pointer("/state/scheduler/priority_controls/seats/1/yielded").unwrap(),
    }));
}


#[test]
#[ignore = "requires the approved V6 StateAuthority source"]
fn explicit_native_yield_deadline_issues_a_grant_with_empty_auto_pass_enabled() {
    use _np_rules_native::game::scheduler::{PriorityEdit, PriorityHoldView, PriorityWindowOutcome};
    use _np_rules_native::priority::{
        window::HoldStop,
        yield_policy::{Step as PolicyStep, YieldInvalidation},
    };

    let [a, b] = [SeatId(0), SeatId(1)];
    let (catalog, mut game) = packed_game(
        "NP_NATIVE_GAME_PACK_V6",
        "native-explicit-yield-deadline",
        &[("Forest", a, Zone::Library), ("Forest", b, Zone::Library)],
        2,
        a,
        GameConfig {
            priority_controls: true,
            auto_pass_empty_priority: Some(true),
            manual_active_main_phase: Some(true),
            ..GameConfig::default()
        },
    );
    assert_eq!(Some(a), game.decision_owner());
    assert!(game.priority_status(Viewer::Seat(a)).unwrap().manual_active_main);
    game.edit_priority(Viewer::Seat(b), &PriorityEdit {
        expected_policy_revision: 0,
        request_id: "e".repeat(32),
        holds: PriorityHoldView {
            preserve_empty: false,
            steps: vec![HoldStop::Step(PolicyStep::PrecombatMain)],
            seat_steps: vec![],
            resume_turn_after: None,
            concede_on_return: false,
        },
    }).unwrap();
    run(&mut game, |action| *action == Action::Pass);
    assert_eq!(Some(b), game.decision_owner());
    let choice = command(&game, |action| *action == Action::Pass, vec![
        ChoiceInput {
            slot: "yield".into(),
            values: vec![ChoiceValue::Option { id: "until_public_change".into() }],
        },
        ChoiceInput {
            slot: "yield_expires_turn_sequence".into(),
            values: vec![ChoiceValue::WideNumber { value: 2 }],
        },
    ]);
    let accepted = game.submit(&choice).unwrap();
    assert_eq!(Some(a), game.decision_owner());
    assert_eq!(Step::PostcombatMain, step(&game));
    assert!(accepted.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat,
            outcome: PriorityWindowOutcome::AutoEmpty,
            ..
        }) if seat == b
    )));
    let saved = game.snapshot();
    let mut reopened = Game::restore(catalog, saved).unwrap();
    let ordinary = command(&game, |action| *action == Action::Pass, vec![]);
    let released = game.submit(&ordinary).unwrap();
    assert_eq!(released.events, reopened.submit(&ordinary).unwrap().events);
    assert_eq!(game.snapshot(), reopened.snapshot());
    assert_eq!(Some(b), game.decision_owner());
    assert_eq!(Step::Upkeep, step(&game));
    let deadline = released.events.iter().find(|event| matches!(
        &event.kind,
        EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat,
            outcome: PriorityWindowOutcome::Issued,
            yield_invalidation: Some(YieldInvalidation::TurnExpired),
            facts: Some(facts),
            ..
        }) if *seat == b && facts.time.turn.turn_sequence == 2 && facts.meaningful_offers.is_empty()
    )).unwrap();
    write_scheduler_observation("priority-explicit-deadline.json", &json!({
        "installed": accepted.events,
        "deadline": deadline,
        "resumed": released.events,
        "config": game.trusted_state().config(),
    }));
}

#[test]
fn native_wide_priority_values_round_trip_without_json_number_coercion() {
    use _np_rules_native::game::wire::ChoiceSlot;
    let large = ChoiceValue::WideNumber { value: u64::MAX };
    let wire = json!({"kind": "wide_number", "value": "18446744073709551615"});
    assert_eq!(wire, serde_json::to_value(&large).unwrap());
    assert_eq!(large, serde_json::from_value(wire).unwrap());
    for invalid in [json!(4), json!("01"), json!("+4"), json!("18446744073709551616")] {
        assert!(serde_json::from_value::<ChoiceValue>(json!({
            "kind": "wide_number", "value": invalid
        })).is_err());
    }
    let range = ChoiceValue::WideNumberRange {
        minimum: 2,
        maximum: u64::MAX,
        suggested: Some(2),
    };
    let advertised = serde_json::to_value(&range).unwrap();
    assert_eq!("18446744073709551615", advertised["maximum"]);
    assert_eq!("2", advertised["suggested"]);
    let slot = ChoiceSlot { id: "yield_expires_turn_sequence".into(), min: 0, max: 1, options: vec![range.clone()] };
    assert!(slot.accepts(&large));
    assert!(!slot.accepts(&range));
    assert!(!slot.accepts(&ChoiceValue::WideNumber { value: 1 }));
}

mod v6_scheduler_witnesses {
    use _np_rules_native::game::artifacts::instruction::TokenCleanup;
    use _np_rules_native::game::artifacts::instruction_path::InstructionPath;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog,
        Keyword, ManaColor, ManaCost, ManaOutput, Operation, TargetRequirement, TokenDefinition,
    };
    use _np_rules_native::game::events::{self, EventId, EventKind};
    use _np_rules_native::game::layers::{self, Modifier};
    use _np_rules_native::game::sba::SbaEvent;
    use _np_rules_native::game::scheduler::{
        self, BoundarySkipQueue, Direction, MulliganStatus, OpeningDecisionKind, PhaseBoundary,
        SchedulerEvent, SkippableBoundary, Step, TurnGrantSource, TurnSkipResumeKind,
    };
    use _np_rules_native::game::state::{
        DeckSetup, Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult, ObjectKind,
        ObjectRef, PlayPermissionDuration, PlayerSetup, SeatId, Snapshot, StackId, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Transition,
        Viewer,
    };
    use _np_rules_native::game::Game;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const D: SeatId = SeatId(3);

    const EXTRA_TURN: &str = "64000000-0000-0000-0000-000000000001";
    const SKIP_TURN: &str = "64000000-0000-0000-0000-000000000002";
    const MOUNTAIN: &str = "64000000-0000-0000-0000-000000000003";
    const BEAR: &str = "64000000-0000-0000-0000-000000000004";
    const SPARK: &str = "64000000-0000-0000-0000-000000000005";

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
                    serde_json::to_writer(&mut *bytes, key).unwrap();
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
            _ => serde_json::to_writer(bytes, value).unwrap(),
        }
    }

    fn canonical_sha256(value: &Value, omitted_field: &str) -> String {
        let mut payload = value.clone();
        if !omitted_field.is_empty() {
            payload.as_object_mut().unwrap().remove(omitted_field);
        }
        let mut bytes = Vec::new();
        write_canonical(&payload, &mut bytes);
        digest(&SHA256, &bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }

    fn pin() -> String {
        "4".repeat(64)
    }

    fn provenance() -> CardProvenance {
        let hash = pin();
        CardProvenance {
            oracle_source_hash: hash.clone(),
            rulings_source_hash: hash.clone(),
            card_program_fingerprint: hash,
            commander_legal: true,
        }
    }

    fn spell_ability(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Arc<Catalog> {
        fixture_catalog_v6_with_tokens(cards, Vec::new())
    }

    fn fixture_catalog_v6_with_tokens(
        cards: Vec<CardDefinition>,
        mut token_definitions: Vec<TokenDefinition>,
    ) -> Arc<Catalog> {
        let hash = pin();
        for token in &mut token_definitions {
            if token.definition_sha256.is_empty() {
                let raw = serde_json::to_value(&*token).unwrap();
                token.definition_sha256 = canonical_sha256(&raw, "definition_sha256");
            }
        }
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_tokens = serde_json::to_value(&token_definitions).unwrap();
        let raw_card_rows = raw_cards.as_array().unwrap();
        let mut slot_cards = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(raw_card_rows) {
            let raw_abilities = raw_card["abilities"].as_array().unwrap();
            let mut slots = Vec::new();
            for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "ability",
                        "keywords": if matches!(ability.kind, AbilityKind::Spell) {
                            raw_card["keywords"].clone()
                        } else {
                            json!([])
                        },
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": canonical_sha256(raw_ability, "")
                    }
                }));
            }
            slot_cards.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": hash,
                "implicit_permanent_spell": false,
                "slots": slots
            }));
        }
        let mut source_slots = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": slot_cards
        });
        source_slots["receipt_sha256"] = canonical_sha256(&source_slots, "receipt_sha256").into();
        let programs: Vec<_> = cards
            .iter()
            .map(|card| json!([card.id, card.source.card_program_fingerprint]))
            .collect();
        let card_programs_sha256 = canonical_sha256(
            &json!({ "profile": "commander_review", "programs": programs }),
            "",
        );
        let mut pack = json!({
            "schema_version": 6,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v54",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": hash,
                "oracle_source_sha256": hash,
                "rulings_source_sha256": hash,
                "capability_registry_fingerprint": hash,
                "capability_evidence_fingerprint": hash,
                "authoring_inputs_sha256": hash,
                "producer_extension_sha256": hash,
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256
                }
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": raw_tokens,
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn mountain_def() -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[ManaColor::Red.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: MOUNTAIN.into(),
            name: "Mountain".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Mountain".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::Red],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{MOUNTAIN}:mana"),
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
                        requirements: Default::default(),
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

    fn bear_def() -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: BEAR.into(),
            name: "Scheduler Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(BEAR, Vec::new(), Vec::new())],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn sorcery_def(id: &str, name: &str, op: Operation) -> CardDefinition {
        CardDefinition {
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
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(id, vec![TargetRequirement::Player], vec![op])],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn spark_def() -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: SPARK.into(),
            name: "Scheduler Spark".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                SPARK,
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn card(definition: &str, owner: SeatId, zone: Zone, tapped: bool) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped,
            commander: false,
        }
    }

    fn game_with(catalog: Arc<Catalog>, seats: usize, cards: Vec<FixtureCard>) -> Game {
        let labels = ["A", "B", "C", "D"];
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "v6-scheduler-witness".into(),
                seed: 404,
                first_player: A,
                config: GameConfig::default(),
                players: (0..seats)
                    .map(|i| FixturePlayer {
                        label: labels[i].into(),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap()
    }

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Transition {
        let actor = game.decision_owner().expect("live pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        })
        .unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit_matching(game, |action| *action == Action::Pass, Vec::new())
    }

    #[test]
    fn reanimated_form_is_present_in_entry_receipt_and_survives_restore() {
        use _np_rules_native::game::artifacts::{ObjectPredicate, instruction::ReanimatedForm};
        use _np_rules_native::game::layers::current_characteristics;

        let spell = "64000000-0000-0000-0000-000000000081";
        let op = Operation::ReanimateWithForm { target: 0, form: ReanimatedForm::BlackZombie };
        let mut raise = sorcery_def(spell, "Additive Reanimation", op.clone());
        raise.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        raise.abilities = vec![spell_ability(spell, vec![TargetRequirement::Object {
            predicate: ObjectPredicate { zones:vec![Zone::Graveyard], types_any:vec![CardType::Creature],
                ..Default::default() },
        }], vec![op])];
        let mut bear = bear_def();
        bear.subtypes = vec!["bear".into()];
        bear.colors = vec![ManaColor::Green];
        bear.color_identity = bear.colors.clone();
        let catalog = fixture_catalog_v6(vec![raise, bear, mountain_def()]);
        let mut game = game_with(catalog.clone(), 2, vec![
            card(spell, A, Zone::Hand, false),
            card(BEAR, B, Zone::Graveyard, false),
            card(MOUNTAIN, B, Zone::Graveyard, false),
        ]);
        let state = game.trusted_state();
        let reference = |definition| state.cards().find(|card| card.definition == definition).unwrap().reference();
        let source = reference(spell);
        let creature = reference(BEAR);
        let land = reference(MOUNTAIN);
        let cast = |action: &Action| matches!(action, Action::Cast { source: actual, .. } if *actual == source);
        let choose = |object| vec![ChoiceInput { slot:"target_0".into(),
            values:vec![ChoiceValue::Target { target:Target::Object { object } }] }];
        let held = game.snapshot();
        let wrong = super::command(&game, cast, choose(land));
        assert_eq!(game.submit(&wrong).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), held);
        submit_matching(&mut game, cast, choose(creature));
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let actual = pass_round(&mut game, &[A,B]);
        assert_eq!(actual.events, pass_round(&mut restored, &[A,B]).events);
        let (arrived, facts) = actual.events.iter().find_map(|event| match &event.kind {
            EventKind::ZoneChanged { from:Some(from), to:Some(arrived), destination:Zone::Battlefield,
                entry:Some(facts), .. } if *from == creature => Some((*arrived, facts)),
            _ => None,
        }).expect("committed reanimation");
        assert!(facts.subtypes.iter().any(|kind| kind == "zombie"));
        assert!(facts.subtypes.iter().any(|kind| kind == "bear"));
        assert!(facts.colors.contains(&ManaColor::Green) && facts.colors.contains(&ManaColor::Black));
        assert_eq!(facts.controller, A);
        assert_eq!(restored.trusted_state().object(arrived).unwrap().owner, B);
        let reopened = Game::restore(catalog.clone(), restored.snapshot()).unwrap();
        assert_eq!(game.snapshot(), reopened.snapshot());
        assert_eq!(current_characteristics(reopened.trusted_state(), &catalog, arrived).unwrap().as_ref(), Some(facts));
    }

    #[test]
    fn reanimate_opponent_graveyards_binds_distinct_owners_and_restores_nomination() {
        use _np_rules_native::game::artifacts::{TriggerEvent, action_targets::TargetGroup};
        let source = "64000000-0000-0000-0000-000000000082";
        let mut observer = bear_def();
        observer.id = source.into();
        observer.name = "Graveyard Cohort".into();
        observer.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        observer.abilities = vec![spell_ability(source, vec![], vec![])];
        let mut trigger = spell_ability(source, vec![], vec![Operation::ReanimateOpposingGraveyardCohort]);
        trigger.id = format!("{source}:triggered:front:0");
        trigger.kind = AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
        trigger.target_groups = vec![TargetGroup::opposing_graveyard_creatures_per_owner()];
        observer.abilities.push(trigger);
        let mut bear = bear_def();
        bear.legendary = false;
        let catalog = fixture_catalog_v6(vec![observer, bear]);
        let mut game = game_with(catalog.clone(), 3, vec![
            card(source, A, Zone::Hand, false),
            card(BEAR, A, Zone::Graveyard, false),
            card(BEAR, B, Zone::Graveyard, false),
            card(BEAR, B, Zone::Graveyard, false),
            card(BEAR, C, Zone::Graveyard, false),
        ]);
        let get = |game: &Game, owner| game.trusted_state().objects_in(owner, Zone::Graveyard)
            .iter().map(|&id| game.trusted_state().card(id).unwrap().reference()).collect::<Vec<_>>();
        let own = get(&game, A)[0];
        let pairs = get(&game, B);
        let opposite = get(&game, C)[0];
        submit_matching(&mut game, |action| matches!(action, Action::Cast { .. }), vec![]);
        pass_round(&mut game, &[A,B,C]);

        let select = |objects: &[ObjectRef]| vec![ChoiceInput { slot:"target_group_0".into(),
            values:objects.iter().map(|&object| ChoiceValue::Target { target:Target::Object { object } }).collect() }];
        let triggered = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
        let held = game.snapshot();
        for invalid in [vec![own], pairs.clone()] {
            let forged = super::command(&game, triggered, select(&invalid));
            assert_eq!(game.submit(&forged).unwrap_err().code, ErrorCode::InvalidSelection);
            assert_eq!(game.snapshot(), held);
        }
        let chosen = super::command(&game, triggered, select(&[pairs[0], opposite]));
        let wire = serde_json::to_vec(&held).unwrap();
        let mut replay = Game::restore(catalog, serde_json::from_slice(&wire).unwrap()).unwrap();
        assert_eq!(game.submit(&chosen).unwrap().events, replay.submit(&chosen).unwrap().events);
        assert_eq!(pass_round(&mut game, &[A,B,C]).events, pass_round(&mut replay, &[A,B,C]).events);
        assert_eq!(game.snapshot(), replay.snapshot());
        let landed: Vec<_> = game.trusted_state().battlefield().filter(|card| card.definition == BEAR)
            .map(|card| (card.owner, card.controller)).collect();
        assert_eq!(landed.len(), 2);
        assert!(landed.contains(&(B, A)) && landed.contains(&(C, A)));
        assert_eq!(get(&game, A), vec![own]);
        assert_eq!(get(&game, B), vec![pairs[1]]);
    }

    #[test]
    fn damaged_death_return_needs_exact_source_and_survives_restore() {
        use _np_rules_native::game::artifacts::{TriggerEvent, instruction::ReanimatedForm};
        use _np_rules_native::game::events::{SourceRoster, death_observers::DiesObserverFilter};

        let source = "64000000-0000-0000-0000-000000000083";
        let other = "64000000-0000-0000-0000-000000000084";
        let damage = |id: &str| {
            let mut card = bear_def();
            card.id = id.into();
            card.name = format!("Damage {id}");
            let mut pinger = spell_ability(id, vec![TargetRequirement::Creature],
                vec![Operation::Damage { amount: 2, target: 0 }]);
            pinger.id = format!("{id}:activated:front:0");
            pinger.kind = AbilityKind::Activated { activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 0, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                    loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            } };
            card.abilities = vec![spell_ability(id, vec![], vec![]), pinger];
            card
        };
        let mut observer = damage(source);
        let mut trigger = spell_ability(source, vec![], vec![Operation::ReanimateObservedDeathWithForm {
            form: ReanimatedForm::BlackZombie,
        }]);
        trigger.id = format!("{source}:triggered:front:1");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source:SourceRoster::Battlefield,
            filter:DiesObserverFilter { require_creature:true, source_dealt_damage_this_turn:true, ..Default::default() },
            intervening:None,
        } };
        observer.abilities.push(trigger);
        let mut bear = bear_def();
        bear.legendary = false;
        let catalog = fixture_catalog_v6(vec![observer, damage(other), bear]);
        let mut game = game_with(catalog.clone(), 2, vec![
            card(source, A, Zone::Battlefield, false),
            card(other, A, Zone::Battlefield, false),
            card(BEAR, B, Zone::Battlefield, false),
            card(BEAR, B, Zone::Battlefield, false),
        ]);
        let victims: Vec<_> = game.trusted_state().battlefield().filter(|card| card.definition == BEAR)
            .map(|card| card.reference()).collect();
        for (observer, victim, pending) in [(other, victims[0], 0), (source, victims[1], 1)] {
            let pinger = game.trusted_state().battlefield().find(|card| card.definition == observer).unwrap().reference();
            submit_matching(&mut game, |a| matches!(a, Action::Activate { source, .. } if *source == pinger),
                vec![ChoiceInput {slot:"target_0".into(),values:vec![ChoiceValue::Target {
                    target:Target::Object { object:victim },
                }]}]);
            pass_round(&mut game, &[A,B]);
            assert_eq!(scheduler::stack(game.trusted_state()).len(), pending);
        }
        let wire = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut reopened = Game::restore(catalog, serde_json::from_slice(&wire).unwrap()).unwrap();
        assert_eq!(pass_round(&mut game, &[A,B]).events, pass_round(&mut reopened, &[A,B]).events);
        assert_eq!(game.snapshot(), reopened.snapshot());
        assert_eq!(game.trusted_state().card(victims[0].id).unwrap().zone, Zone::Graveyard);
        let returned = game.trusted_state().card(victims[1].id).unwrap();
        assert_eq!((returned.zone, returned.controller, returned.owner), (Zone::Battlefield, A, B));
    }

    #[test]
    fn optional_reanimation_animates_a_real_artifact_during_entry_after_restore() {
        use _np_rules_native::game::artifacts::{
            CounterKind, ObjectPredicate, TriggerEvent,
            action_targets::{TargetCount, TargetGroup, TargetGroupId}, instruction::ReanimatedForm,
        };

        let source = "64000000-0000-0000-0000-000000000085";
        let artifact = "64000000-0000-0000-0000-000000000086";
        let mut attacker = bear_def();
        attacker.id = source.into();
        attacker.name = "Hasty Entry Observer".into();
        attacker.keywords = vec![Keyword::Haste];
        attacker.abilities = vec![spell_ability(source, vec![], vec![])];

        let base = ObjectPredicate { zones:vec![Zone::Graveyard], ..Default::default() };
        let any_of = [CardType::Artifact, CardType::Creature, CardType::Enchantment].map(|kind| ObjectPredicate {
            types_all:vec![kind],
            subtypes_none: if kind == CardType::Enchantment { vec!["aura".into()] } else { vec![] },
            ..base.clone()
        }).to_vec();
        let mut trigger = spell_ability(source, vec![], vec![Operation::ReanimateWithForm {
            target:0, form:ReanimatedForm::FlyingSpiritCreature,
        }]);
        trigger.id = format!("{source}:triggered:front:1");
        trigger.kind = AbilityKind::Triggered { event:TriggerEvent::SelfAttacked };
        trigger.target_groups = vec![TargetGroup::new(TargetGroupId(0),
            TargetRequirement::OwnGraveyard { predicate:ObjectPredicate { any_of, ..base }, maximum_mana_value:Some(3) },
            TargetCount::UpTo(1))];
        attacker.abilities.push(trigger);

        let mut relic = mountain_def();
        relic.id = artifact.into();
        relic.name = "Dormant Test Relic".into();
        relic.card_types = vec![CardType::Artifact];
        relic.basic = false;
        relic.subtypes.clear();
        relic.mana_cost = Some(ManaCost {generic:2,colored:[0;6]});
        relic.abilities = vec![spell_ability(artifact, vec![], vec![])];
        let catalog = fixture_catalog_v6(vec![attacker, relic]);
        let mut game = game_with(catalog.clone(), 2, vec![
            card(source, A, Zone::Battlefield, false),
            card(artifact, A, Zone::Graveyard, false),
            card(artifact, B, Zone::Graveyard, false),
        ]);
        let state = game.trusted_state();
        let attacker = state.battlefield().next().unwrap().reference();
        let own = state.card(state.objects_in(A, Zone::Graveyard)[0]).unwrap().reference();
        let foreign = state.card(state.objects_in(B, Zone::Graveyard)[0]).unwrap().reference();
        pass_round(&mut game, &[A,B]);
        pass_round(&mut game, &[A,B]);
        submit_matching(&mut game, |a| *a == Action::DeclareAttackers, vec![ChoiceInput {
            slot:super::declaration_slot_id(attacker),
            values:vec![ChoiceValue::Target { target:Target::Player { seat:B } }],
        }]);

        let trigger = |a: &Action| matches!(a, Action::ChooseTriggerTargets { .. });
        let options = |object| vec![ChoiceInput {slot:"target_group_0".into(),
            values:vec![ChoiceValue::Target { target:Target::Object { object } }]}];
        let held = game.snapshot();
        let wrong = super::command(&game, trigger, options(foreign));
        assert_eq!(game.submit(&wrong).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), held);
        let pick = super::command(&game, trigger, options(own));
        let mut replay = Game::restore(catalog, held).unwrap();
        assert_eq!(game.submit(&pick).unwrap().events, replay.submit(&pick).unwrap().events);
        let actual = pass_round(&mut game, &[A,B]);
        assert_eq!(actual.events, pass_round(&mut replay, &[A,B]).events);
        assert_eq!(game.snapshot(), replay.snapshot());
        let arrived = actual.events.iter().find_map(|event| match &event.kind {
            EventKind::ZoneChanged { from:Some(from), to:Some(arrived), destination:Zone::Battlefield,
                entry:Some(facts), .. } if *from == own => {
                assert!(facts.types.contains(&CardType::Artifact) && facts.types.contains(&CardType::Creature));
                assert!(facts.subtypes.iter().any(|kind| kind == "spirit"));
                assert!(facts.keywords.contains(&Keyword::Flying));
                assert_eq!((facts.power, facts.toughness), (Some(1), Some(1)));
                Some(*arrived)
            }
            _ => None,
        }).expect("entered as a Spirit artifact creature");
        assert_eq!(game.trusted_state().counter_kind_count(arrived, CounterKind::Finality).unwrap(), 1);
    }

    fn pass_round(game: &mut Game, seats: &[SeatId]) -> Transition {
        let mut last = None;
        for &seat in seats {
            assert_eq!(game.decision_owner(), Some(seat));
            last = Some(pass(game));
        }
        last.unwrap()
    }

    fn find_ref(game: &Game, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|c| c.owner == owner && c.zone == zone && c.definition == definition)
            .unwrap()
            .reference()
    }

    #[test]
    fn targeted_combat_skip_binds_extra_turn_after_priority_and_restore() {
        use _np_rules_native::game::artifacts::instruction::TurnSkipScope;
        let catalog = fixture_catalog_v6(vec![
            sorcery_def(EXTRA_TURN, "Extra Turn", Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }),
            sorcery_def(SKIP_TURN, "Skip Combats", Operation::ScheduleTurnSkip {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                boundary: SkippableBoundary::CombatPhase,
                scope: TurnSkipScope::AllOfNextTurn,
                count: 1,
            }),
            mountain_def(),
        ]);
        let mut cards = vec![
            card(SKIP_TURN, A, Zone::Hand, false),
            card(EXTRA_TURN, A, Zone::Hand, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
        ];
        for seat in [A, B, C] {
            cards.extend(std::iter::repeat_n(card(MOUNTAIN, seat, Zone::Library, false), 5));
        }
        let mut game = game_with(Arc::clone(&catalog), 3, cards);
        for definition in [SKIP_TURN, EXTRA_TURN] {
            let land = game.trusted_state().cards()
                .find(|c| c.owner == A && c.zone == Zone::Battlefield && !c.tapped)
                .unwrap().reference();
            submit_matching(&mut game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                Vec::new());
            assert!(scheduler::stack(game.trusted_state()).is_empty());
            let spell = find_ref(&game, A, Zone::Hand, definition);
            submit_matching(
                &mut game,
                |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
                }],
            );
            assert_eq!(scheduler::stack(game.trusted_state()).len(), 1);
            pass(&mut game);
            assert_eq!(game.decision_owner(), Some(B));
            assert!(scheduler::extra_turns(game.trusted_state()).next().is_none());
            if definition == SKIP_TURN {
                assert!(!events::journal(game.trusted_state()).iter()
                    .any(|e| matches!(e.kind, EventKind::Scheduler(SchedulerEvent::BoundarySkipScheduled { .. }))));
            }
            game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
            pass_round(&mut game, &[B, C]);
            assert!(scheduler::stack(game.trusted_state()).is_empty());
        }
        assert_eq!(scheduler::extra_turns(game.trusted_state()).next().unwrap().player, B);
        game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        let mut combats = Vec::new();
        let mut skipped = Vec::new();
        for _ in 0..150 {
            let transition = pass(&mut game);
            for event in transition.events {
                match event.kind {
                    EventKind::Scheduler(SchedulerEvent::BoundarySkipConsumed {
                        player, boundary: SkippableBoundary::CombatPhase, turn_number, ..
                    }) => {
                        skipped.push((player, turn_number));
                        game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
                    }
                    EventKind::Scheduler(SchedulerEvent::StepBegan {
                        active, step: Step::BeginningCombat,
                    }) => combats.push((active, game.trusted_state().turn_sequence())),
                    _ => {}
                }
            }
            if combats.len() >= 2 { break; }
        }
        assert_eq!(skipped, [(B, 2)]);
        assert_eq!(combats, [(A, 1), (B, 3)]);
    }

    #[test]
    fn extra_turns_run_newest_first_before_resuming_normal_rotation() {
        let catalog = fixture_catalog_v6(vec![
            sorcery_def(
                EXTRA_TURN,
                "Grant Extra Turn",
                Operation::ExtraTurn {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                },
            ),
            mountain_def(),
        ]);
        let mut cards = vec![
            card(EXTRA_TURN, A, Zone::Hand, false),
            card(EXTRA_TURN, A, Zone::Hand, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
        ];
        for seat in [A, B, C] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                6,
            ));
        }
        let mut game = game_with(catalog, 3, cards);
        for target in [B, C] {
            let land = game
                .trusted_state()
                .cards()
                .find(|c| c.owner == A && c.zone == Zone::Battlefield && !c.tapped)
                .unwrap()
                .reference();
            submit_matching(
                &mut game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                Vec::new(),
            );
            let spell = find_ref(&game, A, Zone::Hand, EXTRA_TURN);
            submit_matching(
                &mut game,
                |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: target },
                    }],
                }],
            );
            pass_round(&mut game, &[A, B, C]);
        }
        let queued: Vec<_> = scheduler::extra_turns(game.trusted_state())
            .map(|entry| entry.player)
            .collect();
        assert_eq!(queued, vec![C, B]);
        assert_eq!(scheduler::last_normal_turn_player(game.trusted_state()), Some(A));

        let mut begun = Vec::new();
        for _ in 0..150 {
            let tr = pass(&mut game);
            for event in tr.events {
                if let EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) =
                    event.kind
                {
                    begun.push((active, number));
                }
            }
            if begun.len() == 4 {
                break;
            }
        }
        assert_eq!(begun, vec![(C, 2), (B, 3), (B, 4), (C, 5)]);
    }

    #[test]
    fn phase_boundary_round_trips_with_exact_step_event_anchor() {
        let boundary = PhaseBoundary {
            actor: A,
            turn: 2,
            occurrence: 9,
            step_event: EventId(14),
        };
        let wire = serde_json::to_value(boundary).unwrap();
        assert_eq!(serde_json::from_value::<PhaseBoundary>(wire.clone()).unwrap(), boundary);
        let mut extra = wire;
        extra["unexpected"] = json!(true);
        assert!(serde_json::from_value::<PhaseBoundary>(extra).is_err());
    }

    #[test]
    fn skip_next_turn_skips_targeted_seat_and_advances_normal_anchor() {
        let mut skip_turn = sorcery_def(
            SKIP_TURN,
            "Skip Turn",
            Operation::Draw { amount: 4 },
        );
        skip_turn.card_types = vec![CardType::Instant];
        skip_turn.abilities = vec![spell_ability(
            SKIP_TURN,
            Vec::new(),
            vec![
                Operation::Draw { amount: 4 },
                Operation::SkipNextTurn {
                    recipient: RecipientRef::Controller,
                },
            ],
        )];
        let catalog = fixture_catalog_v6(vec![skip_turn, mountain_def()]);
        let mut cards = vec![
            card(SKIP_TURN, B, Zone::Hand, false),
            card(MOUNTAIN, B, Zone::Battlefield, false),
        ];
        for seat in [A, B, C] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                6,
            ));
        }
        let mut game = game_with(catalog, 3, cards);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(B));
        let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let spell = find_ref(&game, B, Zone::Hand, SKIP_TURN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            Vec::new(),
        );
        pass_round(&mut game, &[B, C, A]);
        let skips: Vec<_> = scheduler::scheduled_turn_skips(game.trusted_state()).collect();
        assert_eq!(skips, vec![(B, 1)]);

        let mut next_turn = None;
        for _ in 0..40 {
            let tr = pass(&mut game);
            if let Some((active, number)) = tr.events.iter().find_map(|e| match e.kind {
                EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) => {
                    Some((active, number))
                }
                _ => None,
            }) {
                next_turn = Some((active, number));
                break;
            }
        }
        assert_eq!(next_turn, Some((C, 2)));
        assert!(scheduler::scheduled_turn_skips(game.trusted_state()).next().is_none());
    }

    #[test]
    fn turn_order_reversal_rotates_correctly_in_two_and_four_player_pods() {
        let catalog = fixture_catalog_v6(vec![mountain_def()]);
        for (seats, expected) in [
            (2_usize, vec![(B, 2), (A, 3)]),
            (4_usize, vec![(D, 2), (C, 3), (B, 4)]),
        ] {
            let mut cards = Vec::new();
            for i in 0..seats {
                cards.extend(std::iter::repeat_n(
                    card(MOUNTAIN, SeatId(i as u16), Zone::Library, false),
                    6,
                ));
            }
            let game = game_with(catalog.clone(), seats, cards);
            let mut state = game.snapshot().restore(&catalog).unwrap();
            let instruction: InstructionPath =
                serde_json::from_value(json!({ "root": 0, "children": [] })).unwrap();
            events::emit(
                &mut state,
                EventKind::Scheduler(SchedulerEvent::TurnOrderReversed {
                    count: 1,
                    source: TurnGrantSource {
                        stack: StackId(1),
                        object: None,
                        instruction,
                    },
                }),
            )
            .unwrap();
            let mut raw = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
            raw["state"]["scheduler"]["turn"]["direction"] =
                serde_json::to_value(Direction::Reverse).unwrap();
            raw["state"]["scheduler"]["turn_agenda"]["reversals"] = json!(1);
            let mut reversed =
                Game::restore(catalog.clone(), serde_json::from_value::<Snapshot>(raw).unwrap())
                    .unwrap();
            assert_eq!(scheduler::turn_reversal_count(reversed.trusted_state()), 1);
            assert_eq!(scheduler::turn(reversed.trusted_state()).direction, Direction::Reverse);

            let mut begun = Vec::new();
            for _ in 0..160 {
                let tr = pass(&mut reversed);
                for event in tr.events {
                    if let EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) =
                        event.kind
                    {
                        begun.push((active, number));
                    }
                }
                if begun.len() == expected.len() {
                    break;
                }
            }
            assert_eq!(begun, expected);
        }
    }

    #[test]
    fn expire_on_turn_advance_drops_until_next_turn_and_retains_until_end_of_next_turn() {
        let catalog = fixture_catalog_v6(vec![bear_def(), mountain_def()]);
        let mut cards = vec![card(BEAR, A, Zone::Battlefield, false)];
        for seat in [A, B] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                4,
            ));
        }
        let game = game_with(catalog.clone(), 2, cards);
        let bear = find_ref(&game, A, Zone::Battlefield, BEAR);
        let mut state = game.snapshot().restore(&catalog).unwrap();
        layers::add_until_end_of_turn(
            &mut state,
            &catalog,
            bear,
            Modifier {
                granted_abilities: Vec::new(),
                power: 2,
                toughness: 2,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        )
        .unwrap();
        layers::add_until_end_of_turn(
            &mut state,
            &catalog,
            bear,
            Modifier {
                granted_abilities: Vec::new(),
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        )
        .unwrap();
        let mut raw = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
        raw["state"]["continuous_effects"][0]["duration"] = json!("until_next_turn");
        raw["state"]["continuous_effects"][1]["duration"] = json!("until_end_of_next_turn");
        let mut restored =
            Game::restore(catalog, serde_json::from_value::<Snapshot>(raw).unwrap()).unwrap();

        while scheduler::turn(restored.trusted_state()).number < 2 {
            submit_matching(
                &mut restored,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            );
        }
        let after_second = serde_json::to_value(restored.snapshot()).unwrap();
        let remaining = after_second["state"]["continuous_effects"].as_array().unwrap();
        assert_eq!(remaining.len(), 1);
        assert_eq!(remaining[0]["duration"], json!("until_end_of_next_turn"));

        while scheduler::turn(restored.trusted_state()).number < 3 {
            submit_matching(
                &mut restored,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            );
        }
        let after_third = serde_json::to_value(restored.snapshot()).unwrap();
        assert!(after_third["state"]["continuous_effects"].as_array().unwrap().is_empty());
    }

    #[test]
    fn play_permission_upkeep_durations_expire_at_and_after_upkeep() {
        let until_upkeep = PlayPermissionDuration::UntilNextUpkeep;
        assert!(until_upkeep.is_retained_at(1, Some(1), 1, 1, true, Step::PrecombatMain));
        assert!(until_upkeep.is_retained_at(1, Some(1), 2, 1, false, Step::PrecombatMain));
        assert!(!until_upkeep.is_retained_at(1, Some(1), 3, 2, true, Step::Upkeep));

        let rebound = PlayPermissionDuration::ReboundNextUpkeep;
        assert!(rebound.is_retained_at(1, Some(1), 1, 1, true, Step::PrecombatMain));
        assert!(!rebound.is_active_at(1, Some(1), 1, 1, true, Step::PrecombatMain));
        assert!(rebound.is_active_at(1, Some(1), 3, 2, true, Step::Upkeep));
        assert!(!rebound.is_retained_at(1, Some(1), 3, 2, true, Step::Draw));
        assert!(!rebound.is_active_at(1, Some(1), 3, 2, true, Step::Draw));
    }

    #[test]
    fn untap_step_partitions_stun_counter_permanents_from_ordinary_untaps() {
        let catalog = fixture_catalog_v6(vec![mountain_def()]);
        let game = game_with(
            catalog.clone(),
            2,
            vec![
                card(MOUNTAIN, A, Zone::Battlefield, true),
                card(MOUNTAIN, A, Zone::Battlefield, true),
                card(MOUNTAIN, A, Zone::Library, false),
                card(MOUNTAIN, B, Zone::Library, false),
            ],
        );
        let ids: Vec<_> = game.trusted_state().objects_in(A, Zone::Battlefield).to_vec();
        let (stunned, ordinary) = (ids[0], ids[1]);
        let mut raw = serde_json::to_value(game.snapshot()).unwrap();
        let ts = raw["state"]["timestamp"].as_u64().unwrap().max(1);
        raw["state"]["timestamp"] = json!(ts);
        let stunned_key = stunned.0.to_string();
        raw["state"]["cards"][&stunned_key]["counters"] = json!({ "stun": 2 });
        raw["state"]["cards"][&stunned_key]["counter_timestamps"] = json!({ "stun": ts });
        let mut restored =
            Game::restore(catalog, serde_json::from_value::<Snapshot>(raw).unwrap()).unwrap();

        while scheduler::turn(restored.trusted_state()).number < 3 {
            pass(&mut restored);
        }
        assert_eq!(scheduler::turn(restored.trusted_state()).step, Step::Upkeep);
        let stunned_card = restored.trusted_state().card(stunned).unwrap();
        let ordinary_card = restored.trusted_state().card(ordinary).unwrap();
        assert!(stunned_card.tapped);
        assert_eq!(stunned_card.counters.get("stun"), Some(&1));
        assert!(!ordinary_card.tapped);
    }

    #[test]
    fn london_mulligan_bottom_on_keep_moves_selected_card_to_library_bottom() {
        let mut commander = bear_def();
        commander.color_identity = vec![ManaColor::Red];
        let catalog = fixture_catalog_v6(vec![mountain_def(), commander]);
        let mut game = Game::create(
            catalog,
            DeckSetup {
                game_id: "v6-london-bottom".into(),
                players: [A, B]
                    .into_iter()
                    .map(|seat| PlayerSetup {
                        label: format!("Seat {}", seat.0),
                        library: vec![MOUNTAIN.into(); 99],
                        commanders: vec![BEAR.into()],
                    })
                    .collect(),
                seed: 505,
                first_player: A,
                config: GameConfig {
                    opening_hand_size: 4,
                    free_mulligans: Some(0),
                    realistic_mulligan_guard: false,
                    ..GameConfig::default()
                },
            },
        )
        .unwrap();
        submit_matching(&mut game, |action| *action == Action::Mulligan, Vec::new());
        submit_matching(&mut game, |action| *action == Action::Keep, Vec::new());
        assert_eq!(scheduler::mulligan_penalty(game.trusted_state(), A).unwrap(), 1);
        submit_matching(&mut game, |action| *action == Action::Keep, Vec::new());
        assert_eq!(
            scheduler::mulligan_status(game.trusted_state(), A).unwrap(),
            MulliganStatus::Bottoming
        );
        let offered = game
            .observe(Viewer::Seat(A))
            .unwrap()
            .decision
            .unwrap()
            .offers[0]
            .choices[0]
            .options[0]
            .clone();
        let lib_before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().library_count;
        submit_matching(
            &mut game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "bottom".into(),
                values: vec![offered],
            }],
        );
        assert_eq!(
            scheduler::mulligan_status(game.trusted_state(), A).unwrap(),
            MulliganStatus::Kept
        );
        let view = game.observe(Viewer::Seat(A)).unwrap();
        assert_eq!(view.player(A).unwrap().hand_count, 3);
        assert_eq!(view.player(A).unwrap().library_count, lib_before + 1);
        assert_eq!(view.turn.step, Step::Upkeep);
    }

    #[test]
    fn concession_mid_stack_keeps_spell_in_three_player_and_ends_two_player_game() {
        let catalog = fixture_catalog_v6(vec![spark_def(), mountain_def()]);

        // 3-player pod: B conceding mid-stack keeps A's spell on the stack and passes priority to C.
        let mut pod = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "v6-concede-3p".into(),
                seed: 606,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    card(SPARK, A, Zone::Hand, false),
                    card(MOUNTAIN, A, Zone::Battlefield, false),
                ],
            },
        )
        .unwrap();
        let land = find_ref(&pod, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut pod,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let spark = find_ref(&pod, A, Zone::Hand, SPARK);
        submit_matching(
            &mut pod,
            |action| matches!(action, Action::Cast { source, .. } if *source == spark),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: C },
                }],
            }],
        );
        pass(&mut pod);
        assert_eq!(pod.decision_owner(), Some(B));
        submit_matching(
            &mut pod,
            |action| *action == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        );
        assert!(!pod.trusted_state().player(B).unwrap().in_game);
        assert_eq!(scheduler::stack(pod.trusted_state()).len(), 1);
        assert_eq!(pod.decision_owner(), Some(C));
        pass_round(&mut pod, &[C, A]);
        assert!(scheduler::stack(pod.trusted_state()).is_empty());
        assert_eq!(pod.trusted_state().player(C).unwrap().life, 38);

        // 2-player duel: B conceding mid-stack immediately ends the game with A winning.
        let mut duel = game_with(
            catalog,
            2,
            vec![
                card(SPARK, A, Zone::Hand, false),
                card(MOUNTAIN, A, Zone::Battlefield, false),
            ],
        );
        let land = find_ref(&duel, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut duel,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let spark = find_ref(&duel, A, Zone::Hand, SPARK);
        submit_matching(
            &mut duel,
            |action| matches!(action, Action::Cast { source, .. } if *source == spark),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass(&mut duel);
        assert_eq!(duel.decision_owner(), Some(B));
        submit_matching(
            &mut duel,
            |action| *action == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        );
        assert_eq!(duel.observe(Viewer::Spectator).unwrap().result, Some(GameResult::Winner(A)));
    }

    #[test]
    fn v6_sweep2_apnap_selection_zones_actions_and_hidden_hand_rules() {
        let valid_discard: Operation = serde_json::from_value(serde_json::json!({
            "op": "choose_cards_apnap",
            "selection": {
                "players": "all_players",
                "zone": "hand",
                "predicate": { "zones": ["hand"] },
                "count": 2,
                "hidden": true,
                "action": "discard"
            }
        }))
        .unwrap();
        assert!(valid_discard.validate().is_ok());

        let valid_sac: Operation = serde_json::from_value(serde_json::json!({
            "op": "choose_cards_apnap",
            "selection": {
                "players": "opponents",
                "zone": "battlefield",
                "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
                "count": 1,
                "hidden": false,
                "action": "sacrifice"
            }
        }))
        .unwrap();
        assert!(valid_sac.validate().is_ok());

        // Reject hidden battlefield, discard from battlefield, sacrifice from hand, and zero count.
        for bad_json in [
            serde_json::json!({
                "op": "choose_cards_apnap",
                "selection": {
                    "players": "all_players",
                    "zone": "battlefield",
                    "predicate": { "zones": ["battlefield"] },
                    "count": 1,
                    "hidden": true,
                    "action": "sacrifice"
                }
            }),
            serde_json::json!({
                "op": "choose_cards_apnap",
                "selection": {
                    "players": "all_players",
                    "zone": "battlefield",
                    "predicate": { "zones": ["battlefield"] },
                    "count": 1,
                    "hidden": false,
                    "action": "discard"
                }
            }),
            serde_json::json!({
                "op": "choose_cards_apnap",
                "selection": {
                    "players": "all_players",
                    "zone": "hand",
                    "predicate": { "zones": ["hand"] },
                    "count": 1,
                    "hidden": false,
                    "action": "sacrifice"
                }
            }),
            serde_json::json!({
                "op": "choose_cards_apnap",
                "selection": {
                    "players": "all_players",
                    "zone": "hand",
                    "predicate": { "zones": ["hand"] },
                    "count": 0,
                    "hidden": true,
                    "action": "discard"
                }
            }),
        ] {
            let bad: Operation = serde_json::from_value(bad_json).unwrap();
            assert!(bad.validate().is_err());
        }
    }

    const TOK_END_SAC: &str = "64000000-0000-0000-0000-000000000011";
    const TOK_END_EXILE: &str = "64000000-0000-0000-0000-000000000012";
    const TOK_EOC_SAC: &str = "64000000-0000-0000-0000-000000000013";
    const TOK_EOC_EXILE: &str = "64000000-0000-0000-0000-000000000014";
    const BOLT: &str = "64000000-0000-0000-0000-000000000015";

    fn token_spell_def(
        id: &str,
        name: &str,
        cleanup: TokenCleanup,
    ) -> (CardDefinition, TokenDefinition) {
        let token_id = format!("token:{id}:spell:0");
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
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                id,
                Vec::new(),
                vec![Operation::CreateToken {
                    token: token_id.clone(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: Some(cleanup),
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        };
        let token = TokenDefinition {
            id: token_id,
            parent_card: id.into(),
            parent_ability: format!("{id}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: format!("{name} Token"),
            card_types: vec![CardType::Creature],
            subtypes: vec!["elemental".into()],
            colors: vec![ManaColor::Red],
            power: Some(3),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        (card, token)
    }

    fn bolt_def() -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: BOLT.into(),
            name: "Scheduler Bolt".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                BOLT,
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Damage {
                    amount: 3,
                    target: 0,
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn tap_mountain_and_cast(game: &mut Game, caster: SeatId, spell_def: &str, seats: &[SeatId]) {
        let land = game
            .trusted_state()
            .cards()
            .find(|c| c.owner == caster && c.zone == Zone::Battlefield && !c.tapped)
            .unwrap()
            .reference();
        submit_matching(
            game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let spell = find_ref(game, caster, Zone::Hand, spell_def);
        submit_matching(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            Vec::new(),
        );
        pass_round(game, seats);
    }

    fn end_cleanup_entries(game: &Game) -> Vec<Value> {
        let raw = serde_json::to_value(game.snapshot()).unwrap();
        raw["state"]["scheduler"]["end_cleanups"]["entries"]
            .as_array()
            .cloned()
            .unwrap_or_default()
    }

    fn advance_until_step(game: &mut Game, target: Step) -> Transition {
        for _ in 0..80 {
            let tr = submit_matching(
                game,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            );
            if scheduler::turn(game.trusted_state()).step == target {
                return tr;
            }
        }
        panic!("did not reach step {target:?}");
    }

    fn token_ref(game: &Game, seat: SeatId, spell_id: &str) -> ObjectRef {
        let token_id = format!("token:{spell_id}:spell:0");
        game.trusted_state()
            .cards()
            .find(|c| {
                c.controller == seat && c.zone == Zone::Battlefield && c.definition == token_id
            })
            .unwrap()
            .reference()
    }

    #[test]
    fn live_end_cleanups_drain_end_of_combat_and_end_step_tokens() {
        let (end_sac_card, end_sac_tok) =
            token_spell_def(TOK_END_SAC, "End Sac", TokenCleanup::SacrificeAtEndStep);
        let (end_exile_card, end_exile_tok) =
            token_spell_def(TOK_END_EXILE, "End Exile", TokenCleanup::ExileAtEndStep);
        let (eoc_sac_card, eoc_sac_tok) =
            token_spell_def(TOK_EOC_SAC, "EoC Sac", TokenCleanup::SacrificeAtEndOfCombat);
        let (eoc_exile_card, eoc_exile_tok) =
            token_spell_def(TOK_EOC_EXILE, "EoC Exile", TokenCleanup::ExileAtEndOfCombat);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                mountain_def(),
                end_sac_card,
                end_exile_card,
                eoc_sac_card,
                eoc_exile_card,
            ],
            vec![end_sac_tok, end_exile_tok, eoc_sac_tok, eoc_exile_tok],
        );
        let mut cards = vec![
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(TOK_END_SAC, A, Zone::Hand, false),
            card(TOK_END_EXILE, A, Zone::Hand, false),
            card(TOK_EOC_SAC, A, Zone::Hand, false),
            card(TOK_EOC_EXILE, A, Zone::Hand, false),
        ];
        for seat in [A, B] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                4,
            ));
        }
        let mut game = game_with(catalog, 2, cards);
        for spell_id in [TOK_END_SAC, TOK_END_EXILE, TOK_EOC_SAC, TOK_EOC_EXILE] {
            tap_mountain_and_cast(&mut game, A, spell_id, &[A, B]);
        }
        let tok_end_sac = token_ref(&game, A, TOK_END_SAC);
        let tok_end_exile = token_ref(&game, A, TOK_END_EXILE);
        let tok_eoc_sac = token_ref(&game, A, TOK_EOC_SAC);
        let tok_eoc_exile = token_ref(&game, A, TOK_EOC_EXILE);
        assert_eq!(end_cleanup_entries(&game).len(), 4);

        let eoc = advance_until_step(&mut game, Step::EndCombat);
        assert!(eoc.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                ..
            } if from == tok_eoc_sac
        )));
        assert!(eoc.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                ..
            } if from == tok_eoc_exile
        )));
        let remaining_after_eoc = game.trusted_state().objects_in(A, Zone::Battlefield);
        assert!(remaining_after_eoc.contains(&tok_end_sac.id));
        assert!(remaining_after_eoc.contains(&tok_end_exile.id));
        assert!(!remaining_after_eoc.contains(&tok_eoc_sac.id));
        assert!(!remaining_after_eoc.contains(&tok_eoc_exile.id));
        assert_eq!(end_cleanup_entries(&game).len(), 2);

        let end = advance_until_step(&mut game, Step::End);
        assert!(end.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                ..
            } if from == tok_end_sac
        )));
        assert!(end.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                ..
            } if from == tok_end_exile
        )));
        let remaining_after_end = game.trusted_state().objects_in(A, Zone::Battlefield);
        assert!(!remaining_after_end.contains(&tok_end_sac.id));
        assert!(!remaining_after_end.contains(&tok_end_exile.id));
        assert!(end_cleanup_entries(&game).is_empty());
    }

    #[test]
    fn live_end_cleanup_skips_sacrifice_after_controller_change_but_still_exiles() {
        let (end_sac_card, end_sac_tok) =
            token_spell_def(TOK_END_SAC, "End Sac", TokenCleanup::SacrificeAtEndStep);
        let (end_exile_card, end_exile_tok) =
            token_spell_def(TOK_END_EXILE, "End Exile", TokenCleanup::ExileAtEndStep);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![mountain_def(), end_sac_card, end_exile_card],
            vec![end_sac_tok, end_exile_tok],
        );
        let mut cards = vec![
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(TOK_END_SAC, A, Zone::Hand, false),
            card(TOK_END_EXILE, A, Zone::Hand, false),
        ];
        for seat in [A, B] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                4,
            ));
        }
        let mut game = game_with(catalog.clone(), 2, cards);
        tap_mountain_and_cast(&mut game, A, TOK_END_SAC, &[A, B]);
        tap_mountain_and_cast(&mut game, A, TOK_END_EXILE, &[A, B]);
        let sac_tok = token_ref(&game, A, TOK_END_SAC);
        let exile_tok = token_ref(&game, A, TOK_END_EXILE);
        assert_eq!(end_cleanup_entries(&game).len(), 2);

        // Transfer both tokens from A to B while keeping queued cleanup entries owned by A.
        let mut raw = serde_json::to_value(game.snapshot()).unwrap();
        for tok in [sac_tok, exile_tok] {
            let key = tok.id.0.to_string();
            raw["state"]["cards"][&key]["controller"] = json!(B.0);
            raw["state"]["cards"][&key]
                .as_object_mut()
                .unwrap()
                .remove("acquired_control_turn_count");
            let a_bf = raw["state"]["players"][0]["zones"]["battlefield"]
                .as_array_mut()
                .unwrap();
            a_bf.retain(|value| value.as_u64() != Some(tok.id.0));
            let b_zones = raw["state"]["players"][1]["zones"].as_object_mut().unwrap();
            b_zones
                .entry("battlefield")
                .or_insert_with(|| json!([]))
                .as_array_mut()
                .unwrap()
                .push(json!(tok.id.0));
        }
        let mut restored =
            Game::restore(catalog, serde_json::from_value::<Snapshot>(raw).unwrap()).unwrap();
        let end = advance_until_step(&mut restored, Step::End);
        assert!(end_cleanup_entries(&restored).is_empty());
        assert!(
            restored
                .trusted_state()
                .objects_in(B, Zone::Battlefield)
                .contains(&sac_tok.id)
        );
        assert!(
            !restored
                .trusted_state()
                .objects_in(B, Zone::Battlefield)
                .contains(&exile_tok.id)
        );
        assert!(!end.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged { from: Some(from), .. } if from == sac_tok
        )));
        assert!(end.events.iter().any(|e| matches!(
            e.kind,
            EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                ..
            } if from == exile_tok
        )));
    }

    #[test]
    fn live_end_cleanup_retires_queued_entries_on_seat_elimination() {
        let (end_sac_card, end_sac_tok) =
            token_spell_def(TOK_END_SAC, "End Sac", TokenCleanup::SacrificeAtEndStep);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![mountain_def(), end_sac_card],
            vec![end_sac_tok],
        );
        let mut cards = vec![
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(TOK_END_SAC, A, Zone::Hand, false),
        ];
        for seat in [A, B, C] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                4,
            ));
        }
        let mut game = game_with(catalog, 3, cards);
        tap_mountain_and_cast(&mut game, A, TOK_END_SAC, &[A, B, C]);
        assert_eq!(end_cleanup_entries(&game).len(), 1);
        assert_eq!(game.decision_owner(), Some(A));

        submit_matching(
            &mut game,
            |action| *action == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            }],
        );
        assert!(!game.trusted_state().player(A).unwrap().in_game);
        assert!(end_cleanup_entries(&game).is_empty());
        assert_eq!(game.observe(Viewer::Spectator).unwrap().result, None);
    }

    #[test]
    fn extra_turn_plus_skip_and_boundary_skip_queue_in_four_player_pod() {
        let mut skip_turn = sorcery_def(SKIP_TURN, "Skip Next Turn", Operation::Draw { amount: 4 });
        skip_turn.card_types = vec![CardType::Instant];
        skip_turn.abilities = vec![spell_ability(
            SKIP_TURN,
            Vec::new(),
            vec![
                Operation::Draw { amount: 4 },
                Operation::SkipNextTurn {
                    recipient: RecipientRef::Controller,
                },
            ],
        )];
        let catalog = fixture_catalog_v6(vec![
            sorcery_def(
                EXTRA_TURN,
                "Grant Extra Turn",
                Operation::ExtraTurn {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                },
            ),
            skip_turn,
            mountain_def(),
        ]);
        let mut cards = vec![
            card(EXTRA_TURN, A, Zone::Hand, false),
            card(EXTRA_TURN, A, Zone::Hand, false),
            card(SKIP_TURN, C, Zone::Hand, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, A, Zone::Battlefield, false),
            card(MOUNTAIN, C, Zone::Battlefield, false),
        ];
        for seat in [A, B, C, D] {
            cards.extend(std::iter::repeat_n(
                card(MOUNTAIN, seat, Zone::Library, false),
                6,
            ));
        }
        let mut game = game_with(catalog, 4, cards);
        for target in [B, C] {
            let land = game
                .trusted_state()
                .cards()
                .find(|c| c.owner == A && c.zone == Zone::Battlefield && !c.tapped)
                .unwrap()
                .reference();
            submit_matching(
                &mut game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                Vec::new(),
            );
            let spell = find_ref(&game, A, Zone::Hand, EXTRA_TURN);
            submit_matching(
                &mut game,
                |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: target },
                    }],
                }],
            );
            pass_round(&mut game, &[A, B, C, D]);
        }
        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(C));
        let c_land = find_ref(&game, C, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == c_land),
            Vec::new(),
        );
        let skip_spell = find_ref(&game, C, Zone::Hand, SKIP_TURN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == skip_spell),
            Vec::new(),
        );
        pass_round(&mut game, &[C, D, A, B]);
        let queued: Vec<_> = scheduler::extra_turns(game.trusted_state())
            .map(|entry| entry.player)
            .collect();
        assert_eq!(queued, vec![C, B]);
        assert!(scheduler::turn_start_skip_required(game.trusted_state(), C));
        assert!(!scheduler::turn_start_skip_required(game.trusted_state(), B));

        // Verify standalone step-skip resolution and resume classification against the pod seats.
        let mut step_skips = BoundarySkipQueue::default();
        let draw_id = step_skips
            .schedule(B, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        assert_eq!(
            scheduler::classify_skip_resume(SkippableBoundary::DrawStep),
            TurnSkipResumeKind::TurnBoundarySkip
        );
        assert_eq!(
            scheduler::classify_skip_resume(SkippableBoundary::NextTurn),
            TurnSkipResumeKind::TurnStartSkip
        );
        assert_eq!(
            scheduler::resolve_step_skip(Step::Draw, step_skips.entries(), B).unwrap(),
            Some(Step::PrecombatMain)
        );
        assert_eq!(
            scheduler::resolve_step_skip(Step::Upkeep, step_skips.entries(), B).unwrap(),
            None
        );
        assert_eq!(
            scheduler::resolve_step_skip(Step::Draw, step_skips.entries(), D).unwrap(),
            None
        );
        let roundtrip: BoundarySkipQueue =
            serde_json::from_value(serde_json::to_value(&step_skips).unwrap()).unwrap();
        assert_eq!(roundtrip, step_skips);
        let consumed = step_skips
            .consume(draw_id, B, SkippableBoundary::DrawStep)
            .unwrap();
        assert_eq!(consumed.player, B);
        assert!(step_skips.is_empty());

        let mut begun = Vec::new();
        let mut skipped = Vec::new();
        for _ in 0..200 {
            let tr = submit_matching(
                &mut game,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            );
            for event in tr.events {
                match event.kind {
                    EventKind::Scheduler(SchedulerEvent::TurnSkipped { entry, .. }) => {
                        skipped.push((entry.player, entry.is_extra()));
                    }
                    EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) => {
                        begun.push((active, number));
                    }
                    _ => {}
                }
            }
            if begun.len() == 3 {
                break;
            }
        }
        assert_eq!(skipped, vec![(C, true)]);
        assert_eq!(begun, vec![(B, 2), (B, 3), (C, 4)]);
        assert!(!scheduler::turn_start_skip_required(game.trusted_state(), C));
    }

    #[test]
    fn post_resolution_priority_retention_survives_commander_choice_and_restore() {
        let catalog = fixture_catalog_v6(vec![mountain_def(), bolt_def(), bear_def()]);
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "v6-post-resolution-priority".into(),
                seed: 73,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: MOUNTAIN.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: BOLT.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: BEAR.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: true,
                    },
                ],
            },
        )
        .unwrap();
        let commander = find_ref(&game, B, Zone::Battlefield, BEAR);
        assert_eq!(
            scheduler::post_resolution_priority_seat(game.trusted_state()),
            None
        );
        let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let bolt = find_ref(&game, A, Zone::Hand, BOLT);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == bolt),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: commander },
                }],
            }],
        );
        assert_eq!(
            scheduler::post_resolution_priority_seat(game.trusted_state()),
            None
        );
        let resolved = pass_round(&mut game, &[A, B, C]);
        assert!(resolved.events.iter().any(|event| matches!(
            event.kind,
            EventKind::Scheduler(SchedulerEvent::StackResolved { .. })
        )));
        assert_eq!(
            scheduler::post_resolution_priority_seat(game.trusted_state()),
            Some(A)
        );
        assert_eq!(game.decision_owner(), Some(B));

        let actor = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| matches!(offer.action, Action::CommanderZone { .. }))
            .unwrap();
        let reply = Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection {
                choices: vec![ChoiceInput {
                    slot: "commander_zone".into(),
                    values: vec![ChoiceValue::Option {
                        id: "remain".into(),
                    }],
                }],
            },
        };
        let snapshot = game.snapshot();
        let mut foreign = reply.clone();
        foreign.pilot = C;
        assert_eq!(
            game.submit(&foreign).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            scheduler::post_resolution_priority_seat(game.trusted_state()),
            Some(A)
        );
        assert_eq!(snapshot, game.snapshot());

        let mut restored = Game::restore(
            catalog,
            serde_json::from_slice(&serde_json::to_vec(&snapshot).unwrap()).unwrap(),
        )
        .unwrap();
        assert_eq!(
            scheduler::post_resolution_priority_seat(restored.trusted_state()),
            Some(A)
        );
        assert_eq!(
            game.submit(&reply).unwrap().events,
            restored.submit(&reply).unwrap().events
        );
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(
            scheduler::post_resolution_priority_seat(game.trusted_state()),
            None
        );
        assert_eq!(game.decision_owner(), Some(A));
    }

    #[test]
    fn london_mulligan_guard_roundtrip_enforces_override_reason_and_restores() {
        let mut commander = bear_def();
        commander.color_identity = vec![ManaColor::Red];
        let catalog = fixture_catalog_v6(vec![mountain_def(), commander]);

        for guard in [true, false] {
            let mut game = Game::create(
                catalog.clone(),
                DeckSetup {
                    game_id: format!("v6-london-guard-{guard}"),
                    players: [A, B]
                        .into_iter()
                        .map(|seat| PlayerSetup {
                            label: format!("Seat {}", seat.0),
                            library: vec![MOUNTAIN.into(); 99],
                            commanders: vec![BEAR.into()],
                        })
                        .collect(),
                    seed: 903,
                    first_player: A,
                    config: GameConfig {
                        opening_hand_size: 3,
                        free_mulligans: Some(0),
                        first_player_draws_on_turn_one: Some(true),
                        realistic_mulligan_guard: guard,
                        ..GameConfig::default()
                    },
                },
            )
            .unwrap();

            let scope = scheduler::opening_decision_scope(game.trusted_state(), A)
                .unwrap()
                .unwrap();
            assert_eq!(scope.kind, OpeningDecisionKind::Declare);
            assert_eq!(scope.penalty, 0);
            assert_eq!(
                scheduler::opening_decision_scope(game.trusted_state(), B).unwrap(),
                None
            );

            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let mull_offer = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Mulligan)
                .unwrap();
            let has_reason_slot = mull_offer
                .choices
                .iter()
                .any(|slot| slot.id == "override_reason" && slot.min == 1 && slot.max == 1);
            assert_eq!(has_reason_slot, guard);

            if guard {
                let held = game.snapshot();
                let missing = Command {
                    pilot: A,
                    expected_revision: decision.revision,
                    decision_id: decision.id,
                    offer_id: mull_offer.id,
                    selection: Selection::default(),
                };
                assert_eq!(
                    game.submit(&missing).unwrap_err().code,
                    ErrorCode::InvalidSelection
                );
                let mut blank = missing.clone();
                blank.selection.choices.push(ChoiceInput {
                    slot: "override_reason".into(),
                    values: vec![ChoiceValue::Text { text: "  ".into() }],
                });
                assert_eq!(
                    game.submit(&blank).unwrap_err().code,
                    ErrorCode::InvalidSelection
                );
                assert_eq!(held, game.snapshot());

                let mut restored = Game::restore(
                    catalog.clone(),
                    serde_json::from_slice(&serde_json::to_vec(&held).unwrap()).unwrap(),
                )
                .unwrap();
                assert_eq!(
                    scheduler::opening_decision_scope(restored.trusted_state(), A).unwrap(),
                    Some(scope)
                );
                assert_eq!(
                    restored.submit(&missing).unwrap_err().code,
                    ErrorCode::InvalidSelection
                );
                let mut accepted = missing;
                accepted.selection.choices.push(ChoiceInput {
                    slot: "override_reason".into(),
                    values: vec![ChoiceValue::Text {
                        text: "All lands, no action".into(),
                    }],
                });
                assert_eq!(
                    game.submit(&accepted).unwrap().events,
                    restored.submit(&accepted).unwrap().events
                );
                assert_eq!(game.snapshot(), restored.snapshot());
            } else {
                submit_matching(&mut game, |action| *action == Action::Mulligan, Vec::new());
            }

            assert_eq!(
                scheduler::mulligan_penalty(game.trusted_state(), A).unwrap(),
                0
            );
            assert_eq!(scheduler::mulligan_round(game.trusted_state()), 1);
            assert_eq!(game.decision_owner(), Some(B));
            submit_matching(&mut game, |action| *action == Action::Keep, Vec::new());
            assert_eq!(scheduler::mulligan_round(game.trusted_state()), 2);
            assert_eq!(
                scheduler::mulligan_penalty(game.trusted_state(), A).unwrap(),
                1
            );
            assert_eq!(
                scheduler::mulligan_status(game.trusted_state(), A).unwrap(),
                MulliganStatus::Pending
            );
            assert_eq!(
                scheduler::mulligan_status(game.trusted_state(), B).unwrap(),
                MulliganStatus::Kept
            );
            submit_matching(&mut game, |action| *action == Action::Keep, Vec::new());
            assert_eq!(
                scheduler::mulligan_status(game.trusted_state(), A).unwrap(),
                MulliganStatus::Bottoming
            );
            let bottom_scope = scheduler::opening_decision_scope(game.trusted_state(), A)
                .unwrap()
                .unwrap();
            assert_eq!(bottom_scope.kind, OpeningDecisionKind::Bottom);
            assert!(!bottom_scope.simultaneous);
            assert_eq!(bottom_scope.penalty, 1);
            assert_eq!(
                scheduler::opening_decision_scope(game.trusted_state(), B).unwrap(),
                None
            );

            let bottom_snap = serde_json::to_vec(&game.snapshot()).unwrap();
            let mut restored =
                Game::restore(catalog.clone(), serde_json::from_slice(&bottom_snap).unwrap())
                    .unwrap();
            let offered = restored
                .observe(Viewer::Seat(A))
                .unwrap()
                .decision
                .unwrap()
                .offers[0]
                .choices[0]
                .options[0]
                .clone();
            submit_matching(
                &mut restored,
                |action| *action == Action::Choose,
                vec![ChoiceInput {
                    slot: "bottom".into(),
                    values: vec![offered],
                }],
            );
            assert_eq!(
                scheduler::mulligan_status(restored.trusted_state(), A).unwrap(),
                MulliganStatus::Kept
            );
            let view = restored.observe(Viewer::Seat(A)).unwrap();
            assert_eq!(view.player(A).unwrap().hand_count, 2);
            assert_eq!(view.turn.step, Step::Upkeep);
            assert_eq!(
                scheduler::upkeep_completed(restored.trusted_state()),
                Some(false)
            );
        }
    }

    #[test]
    fn storm_spell_places_copy_on_stack_validates_restore_and_ceases_without_rebound() {
        const STORM_SPARK: &str = "64000000-0000-0000-0000-000000000099";

        let storm_spark = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: STORM_SPARK.into(),
            name: "Storm Spark".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: vec![Keyword::Storm, Keyword::Rebound],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                STORM_SPARK,
                vec![TargetRequirement::Player],
                vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![mountain_def(), spark_def(), storm_spark]);
        let mut game = game_with(
            catalog.clone(),
            2,
            vec![
                card(MOUNTAIN, A, Zone::Battlefield, false),
                card(MOUNTAIN, A, Zone::Battlefield, false),
                card(SPARK, A, Zone::Hand, false),
                card(STORM_SPARK, A, Zone::Hand, false),
            ],
        );

        let tap_next_mountain = |game: &mut Game| {
            let land = game
                .trusted_state()
                .cards()
                .find(|c| c.owner == A && c.zone == Zone::Battlefield && !c.tapped)
                .unwrap()
                .reference();
            submit_matching(
                game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                Vec::new(),
            );
        };

        // 1. Cast and resolve 1 ordinary spell so storm count for this turn is 1.
        tap_next_mountain(&mut game);
        let first_spell = find_ref(&game, A, Zone::Hand, SPARK);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == first_spell),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut game, &[A, B]);
        assert_eq!(game.observe(Viewer::Spectator).unwrap().player(B).unwrap().life, 38);
        assert_eq!(game.trusted_state().objects_in(A, Zone::Graveyard).len(), 1);

        // 2. Cast the Storm+Rebound spell: 1 real ObjectKind::Copy must appear on top of the stack.
        tap_next_mountain(&mut game);
        let storm_hand = find_ref(&game, A, Zone::Hand, STORM_SPARK);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == storm_hand),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );

        let stack_now = scheduler::stack(game.trusted_state());
        assert_eq!(stack_now.len(), 2);
        let original_ref = stack_now[0].object.source.unwrap();
        let copy_ref = stack_now[1].object.source.unwrap();
        assert_eq!(
            game.trusted_state().object(original_ref).unwrap().kind,
            ObjectKind::Card
        );
        assert_eq!(
            game.trusted_state().object(copy_ref).unwrap().kind,
            ObjectKind::Copy
        );
        assert_eq!(
            stack_now[1].object.targets,
            vec![Target::Player { seat: B }]
        );
        assert!(stack_now[1].action_announcement.is_none());
        assert!(stack_now[1].paid_cost.is_none());

        // 3. Cold save / reopen validates ObjectKind::Copy on the stack cleanly.
        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut restored =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        assert_eq!(scheduler::stack(restored.trusted_state()).len(), 2);
        assert_eq!(
            restored.trusted_state().object(copy_ref).unwrap().kind,
            ObjectKind::Copy
        );

        // 4. Resolve Storm copy first: deals 2 damage, ceases, and does NOT stay in graveyard or rebound.
        let copy_resolved = pass_round(&mut restored, &[A, B]);
        assert_eq!(
            restored
                .observe(Viewer::Spectator)
                .unwrap()
                .player(B)
                .unwrap()
                .life,
            36
        );
        assert!(copy_resolved.events.iter().any(|event| matches!(
            event.kind,
            EventKind::StateBased(SbaEvent::ObjectCeased { object, origin: Zone::Graveyard, owner })
                if object.id == copy_ref.id && owner == A
        )));
        assert!(restored.trusted_state().card(copy_ref.id).is_none());
        assert_eq!(restored.trusted_state().objects_in(A, Zone::Graveyard).len(), 1);
        assert!(restored.trusted_state().objects_in(A, Zone::Exile).is_empty());
        assert_eq!(scheduler::stack(restored.trusted_state()).len(), 1);

        // 5. Resolve original spell: deals 2 more damage (4 total = 2x) and only the physical card rebounds to exile.
        pass_round(&mut restored, &[A, B]);
        assert_eq!(
            restored
                .observe(Viewer::Spectator)
                .unwrap()
                .player(B)
                .unwrap()
                .life,
            34
        );
        assert!(scheduler::stack(restored.trusted_state()).is_empty());
        assert_eq!(restored.trusted_state().objects_in(A, Zone::Graveyard).len(), 1);
        let exiled = restored.trusted_state().objects_in(A, Zone::Exile);
        assert_eq!(exiled.len(), 1);
        let exiled_card = restored.trusted_state().card(exiled[0]).unwrap();
        assert_eq!(exiled_card.kind, ObjectKind::Card);
        assert_eq!(exiled_card.definition, STORM_SPARK);

        // 6. Final cold save / reopen after the Storm copy has ceased validates cleanly.
        let final_snap = serde_json::to_vec(&restored.snapshot()).unwrap();
        let reopened =
            Game::restore(catalog, serde_json::from_slice(&final_snap).unwrap()).unwrap();
        assert!(reopened.trusted_state().card(copy_ref.id).is_none());
    }
}
