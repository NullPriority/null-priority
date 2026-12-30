//! Source-backed follow-up witnesses for the previously unexercised M2.1 cards.

use super::{A, B, command, observe, snapshot, store, submit};
use _quorune_rules_native::game::artifacts::Operation;
use _quorune_rules_native::game::combat::declaration_slot_id;
use _quorune_rules_native::game::events::{DamageTarget, Event, EventKind};
use _quorune_rules_native::game::scheduler::SchedulerEvent;
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Viewer,
};
use _quorune_rules_native::game::{Catalog, Game};
use serde_json::{Value, json};
use std::fs;
use std::path::PathBuf;
use std::sync::Arc;

const C: SeatId = SeatId(2);
const D: SeatId = SeatId(3);

fn artifact() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("sealed Commander review V3 pack");
    let catalog =
        Catalog::from_json(&fs::read(path).unwrap()).expect("checked V3 native definitions");
    assert_eq!(catalog.schema_version(), 3);
    Arc::new(catalog)
}

fn record(name: &str, catalog: &Catalog, cases: &[Value]) {
    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_2_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join(name),
            &json!({"catalog_fingerprint": catalog.fingerprint(), "review_profile": catalog.profile(), "cases": cases}),
        );
    }
}

fn definition<'a>(catalog: &'a Catalog, name: &str) -> &'a str {
    catalog
        .cards()
        .find(|card| card.name == name)
        .expect("actual fixture card")
        .id
        .as_str()
}

fn card(
    catalog: &Catalog,
    name: &str,
    owner: SeatId,
    controller: SeatId,
    zone: Zone,
) -> FixtureCard {
    FixtureCard {
        definition: definition(catalog, name).to_owned(),
        owner,
        controller,
        zone,
        tapped: false,
        commander: false,
    }
}

fn fixture(catalog: Arc<Catalog>, name: String, lives: &[i32], cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: name,
            seed: 41,
            first_player: A,
            config: GameConfig::default(),
            players: lives
                .iter()
                .enumerate()
                .map(|(index, &life)| FixturePlayer {
                    label: char::from(b'A' + index as u8).to_string(),
                    life,
                })
                .collect(),
            cards,
        },
    )
    .expect("real cards through the ordinary checked fixture entry")
}

fn object(game: &Game, catalog: &Catalog, name: &str, owner: SeatId, zone: Zone) -> ObjectRef {
    let expected = definition(catalog, name);
    game.snapshot()
        .state()
        .cards()
        .find(|card| card.definition == expected && card.owner == owner && card.zone == zone)
        .unwrap_or_else(|| panic!("expected {name} in {zone:?} for {owner:?}"))
        .reference()
}

fn cast(
    game: &mut Game,
    commands: &mut Vec<Command>,
    actor: SeatId,
    source: ObjectRef,
    target: Option<Target>,
) {
    let chosen = command(
        game,
        actor,
        |action| matches!(action, Action::Cast { source: card, .. } if *card == source),
        target.map(|target| ChoiceValue::Target { target }),
    );
    submit(game, commands, chosen);
}

fn pass_priority(game: &mut Game, commands: &mut Vec<Command>) -> Vec<Event> {
    let actor = game.decision_owner().expect("live actor");
    let input = command(game, actor, |action| matches!(action, Action::Pass), None);
    submit(game, commands, input).events
}

fn settle_stack(game: &mut Game, commands: &mut Vec<Command>) -> Vec<Event> {
    let mut events = Vec::new();
    for _ in 0..48 {
        let Some(actor) = game.decision_owner() else {
            return events;
        };
        let view = observe(game, Viewer::Seat(actor));
        let decision = view.decision.expect("current owned decision");
        if let Some((offer, slot)) = decision.offers.iter().find_map(|offer| {
            offer
                .choices
                .iter()
                .find(|slot| slot.id == "trigger_order")
                .map(|slot| (offer, slot))
        }) {
            let input = Command {
                pilot: actor,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                selection: Selection {
                    choices: vec![ChoiceInput {
                        slot: slot.id.clone(),
                        values: slot.options.clone(),
                    }],
                },
            };
            events.extend(submit(game, commands, input).events);
        } else if view.stack.is_empty() {
            return events;
        } else {
            events.extend(pass_priority(game, commands));
        }
    }
    panic!("controlled interaction failed to reach an empty stack");
}

fn advance_to(game: &mut Game, commands: &mut Vec<Command>, wanted: impl Fn(&Action) -> bool) {
    for _ in 0..80 {
        let actor = game
            .decision_owner()
            .expect("live priority while advancing");
        let view = observe(game, Viewer::Seat(actor));
        let decision = view.decision.unwrap();
        if decision.offers.iter().any(|offer| wanted(&offer.action)) {
            return;
        }
        let inputs = |action: &Action| {
            matches!(
                action,
                Action::DeclareBlockers | Action::DeclareAttackers | Action::Pass
            )
        };
        let next = command(game, actor, inputs, None);
        submit(game, commands, next);
    }
    panic!("requested legal offer never appeared");
}

#[derive(Clone, Copy, Debug)]
enum Protection {
    None,
    OpposingHeroic,
    OwnHeroic,
}

#[test]
#[ignore = "requires the sealed V3 review pack with both real removal spells and Heroic Intervention"]
fn removal_captures_actual_controller_across_heroic_intervention() {
    let catalog = artifact();
    let mut cases = Vec::new();
    for (spell_name, token_name, land) in [
        ("Beast Within", "Beast Token", "Forest"),
        ("Generous Gift", "Elephant Token", "Plains"),
    ] {
        let tokens: Vec<_> = catalog
            .card(definition(&catalog, spell_name))
            .unwrap()
            .spell_ability()
            .unwrap()
            .instructions
            .iter()
            .filter_map(Operation::token_definition)
            .collect();
        let [expected_token] = tokens.as_slice() else {
            panic!("expected the one source-bound printed derivative")
        };
        for protection in [
            Protection::None,
            Protection::OpposingHeroic,
            Protection::OwnHeroic,
        ] {
            let target_controller = if matches!(protection, Protection::OwnHeroic) {
                A
            } else {
                C
            };
            let mut cards = vec![
                card(&catalog, spell_name, A, A, Zone::Hand),
                card(
                    &catalog,
                    "Grizzly Bears",
                    B,
                    target_controller,
                    Zone::Battlefield,
                ),
            ];
            cards.extend((0..3).map(|_| card(&catalog, land, A, A, Zone::Battlefield)));
            if !matches!(protection, Protection::None) {
                cards.push(card(
                    &catalog,
                    "Heroic Intervention",
                    target_controller,
                    target_controller,
                    Zone::Hand,
                ));
                cards.extend((0..2).map(|_| {
                    card(
                        &catalog,
                        "Forest",
                        target_controller,
                        target_controller,
                        Zone::Battlefield,
                    )
                }));
            }
            let mut game = fixture(
                Arc::clone(&catalog),
                format!("removal-{spell_name}-{protection:?}"),
                &[40; 3],
                cards,
            );
            let target = object(&game, &catalog, "Grizzly Bears", B, Zone::Battlefield);
            let initial = game.snapshot();
            let original = initial.state().object(target).unwrap().physical;
            let spell = object(&game, &catalog, spell_name, A, Zone::Hand);
            let mut commands = Vec::new();
            cast(
                &mut game,
                &mut commands,
                A,
                spell,
                Some(Target::Object { object: target }),
            );
            if !matches!(protection, Protection::None) {
                if target_controller == C {
                    pass_priority(&mut game, &mut commands);
                    assert_eq!(game.decision_owner(), Some(B));
                    pass_priority(&mut game, &mut commands);
                }
                assert_eq!(game.decision_owner(), Some(target_controller));
                let heroic = object(
                    &game,
                    &catalog,
                    "Heroic Intervention",
                    target_controller,
                    Zone::Hand,
                );
                cast(&mut game, &mut commands, target_controller, heroic, None);
            }

            let held = game.snapshot();
            let boundary = commands.len();
            let outcomes = settle_stack(&mut game, &mut commands);
            let mut reopened = Game::restore(Arc::clone(&catalog), held.clone())
                .expect("restore the paid response window");
            for input in &commands[boundary..] {
                reopened
                    .submit(input)
                    .expect("exact restored priority choice");
            }
            assert_eq!(snapshot(&game), snapshot(&reopened));
            let final_state = game.snapshot();
            let target_card = final_state.state().card(target.id).unwrap();
            assert_eq!(target_card.physical, original);
            let tokens: Vec<_> = final_state
                .state()
                .battlefield()
                .filter(|card| catalog.token(&card.definition).is_some())
                .collect();
            let fizzles = outcomes
                .iter()
                .filter(|event| {
                    matches!(
                        event.kind,
                        EventKind::Scheduler(SchedulerEvent::StackFizzled { .. })
                    )
                })
                .count();
            match protection {
                Protection::None => {
                    assert_eq!(target_card.zone, Zone::Graveyard);
                    assert_eq!((target_card.owner, target_card.controller), (B, B));
                    assert_eq!(target_card.reference().incarnation, target.incarnation + 1);
                    assert_eq!(fizzles, 0);
                }
                Protection::OpposingHeroic => {
                    assert_eq!(target_card.reference(), target);
                    assert_eq!(
                        (target_card.zone, target_card.controller),
                        (Zone::Battlefield, C)
                    );
                    assert_eq!(fizzles, 1);
                }
                Protection::OwnHeroic => {
                    assert_eq!(target_card.reference(), target);
                    assert_eq!(
                        (target_card.zone, target_card.controller),
                        (Zone::Battlefield, A)
                    );
                    assert_eq!(fizzles, 0);
                }
            }
            if matches!(protection, Protection::OpposingHeroic) {
                assert!(tokens.is_empty());
            } else {
                let [token] = tokens.as_slice() else {
                    panic!("one parent-linked token must reach the target controller")
                };
                assert_eq!(token.definition.as_str(), expected_token.as_str());
                assert_eq!(catalog.token(&token.definition).unwrap().name, token_name);
                assert_eq!(
                    (token.owner, token.controller),
                    (target_controller, target_controller)
                );
                assert!(token.physical.is_none());
                let shown = observe(&game, Viewer::Spectator);
                let token_view = shown.visible_card(token.reference()).unwrap();
                assert_eq!((token_view.power, token_view.toughness), (Some(3), Some(3)));
            }
            cases.push(
                json!({"card": spell_name, "protection": format!("{protection:?}"),
                "original_target": target, "initial": initial, "held": held, "commands": commands,
                "resolution_events": outcomes, "final_snapshot": final_state}),
            );
        }
    }
    record("target-controller-removal.json", &catalog, &cases);
}

#[test]
#[ignore = "requires the sealed V3 review pack with the original stateful attack and damage cards"]
fn declared_attack_recipients_and_mass_damage_keep_their_own_causal_facts() {
    let catalog = artifact();
    let mut cases = Vec::new();
    for fourth_creature in [false, true] {
        let fourth = if fourth_creature {
            "Grizzly Bears"
        } else {
            "Bonesplitter"
        };
        let mut cards = vec![
            card(&catalog, "Hellrider", A, A, Zone::Battlefield),
            card(&catalog, "Scorch Spitter", A, A, Zone::Battlefield),
            card(&catalog, "Serrated Scorpion", C, C, Zone::Battlefield),
            card(&catalog, fourth, B, B, Zone::Battlefield),
            card(&catalog, "Chain Reaction", A, A, Zone::Hand),
        ];
        cards.extend((0..4).map(|_| card(&catalog, "Mountain", A, A, Zone::Battlefield)));
        let mut game = fixture(
            Arc::clone(&catalog),
            format!("real-attack-and-cohort-{fourth_creature}"),
            &[40; 4],
            cards,
        );
        let hellrider = object(&game, &catalog, "Hellrider", A, Zone::Battlefield);
        let spitter = object(&game, &catalog, "Scorch Spitter", A, Zone::Battlefield);
        let scorpion = object(&game, &catalog, "Serrated Scorpion", C, Zone::Battlefield);
        let fourth = object(&game, &catalog, fourth, B, Zone::Battlefield);
        let initial = game.snapshot();
        let mut commands = Vec::new();
        advance_to(&mut game, &mut commands, |action| {
            matches!(action, Action::DeclareAttackers)
        });
        let mut attack = command(
            &game,
            A,
            |action| matches!(action, Action::DeclareAttackers),
            None,
        );
        attack.selection.choices = [(hellrider, B), (spitter, C)]
            .into_iter()
            .map(|(source, seat)| ChoiceInput {
                slot: declaration_slot_id(source),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat },
                }],
            })
            .collect();
        submit(&mut game, &mut commands, attack);
        let raids = settle_stack(&mut game, &mut commands);
        for (object, recipient) in [(hellrider, B), (hellrider, C), (spitter, C)] {
            assert_eq!(raids.iter().filter(|event| matches!(event.kind,
                EventKind::Damage { source, target: DamageTarget::Player(seat), dealt: 1, combat: false, .. }
                    if source.object == Some(object) && seat == recipient && event.cause.is_some())).count(), 1);
        }
        assert_eq!(
            raids
                .iter()
                .filter(|event| matches!(event.kind, EventKind::Damage { combat: false, .. }))
                .count(),
            3
        );

        // The sorcery cannot be cast at attacker declaration. Drive genuine
        // blocker/priority decisions until the later legal postcombat offer.
        let mass = object(&game, &catalog, "Chain Reaction", A, Zone::Hand);
        advance_to(
            &mut game,
            &mut commands,
            |action| matches!(action, Action::Cast { source, .. } if *source == mass),
        );
        let before = game.snapshot();
        let count = if fourth_creature { 4 } else { 3 };
        cast(&mut game, &mut commands, A, mass, None);
        let held = game.snapshot();
        let boundary = commands.len();
        let resolution = settle_stack(&mut game, &mut commands);
        let mut resumed = Game::restore(Arc::clone(&catalog), held.clone())
            .expect("restore the actual mass-damage response window");
        for input in &commands[boundary..] {
            resumed.submit(input).expect("exact resumed decision");
        }
        assert_eq!(snapshot(&game), snapshot(&resumed));

        let mut cohort = vec![hellrider, spitter, scorpion];
        if fourth_creature {
            cohort.push(fourth);
        }
        for target in cohort {
            assert_eq!(
                resolution
                    .iter()
                    .filter(|event| matches!(event.kind,
                EventKind::Damage { target: DamageTarget::Object(object), dealt, combat: false, .. }
                    if object == target && dealt == count))
                    .count(),
                1
            );
            assert_eq!(resolution.iter().filter(|event| matches!(event.kind,
                EventKind::ZoneChanged { from: Some(old), origin: Zone::Battlefield, destination: Zone::Graveyard, .. }
                    if old == target)).count(), 1);
        }
        let end = game.snapshot();
        if !fourth_creature {
            assert_eq!(end.state().object(fourth).unwrap().zone, Zone::Battlefield);
        }
        for enemy in [A, B, D] {
            assert_eq!(resolution.iter().filter(|event| matches!(event.kind,
                EventKind::Damage { source, target: DamageTarget::Player(seat), dealt: 2, combat: false, .. }
                    if source.object == Some(scorpion) && seat == enemy && event.cause.is_some())).count(), 1);
            assert_eq!(
                end.state().player(enemy).unwrap().life,
                before.state().player(enemy).unwrap().life - 2
            );
        }
        assert_eq!(
            end.state().player(C).unwrap().life,
            before.state().player(C).unwrap().life + 2
        );
        cases.push(
            json!({"fourth_is_creature": fourth_creature, "initial": initial,
            "held": held, "commands": commands, "attack_trigger_events": raids,
            "resolution_events": resolution, "final_snapshot": end}),
        );
    }
    record("attack-and-damage-cohort.json", &catalog, &cases);
}

#[test]
#[ignore = "requires the sealed V3 review pack with real creature-entry and draw observers"]
fn entry_recipients_and_once_per_turn_draw_survive_an_opponent_elimination() {
    let catalog = artifact();
    let mut cards = vec![
        card(&catalog, "Soul Warden", A, A, Zone::Battlefield),
        card(&catalog, "Impact Tremors", A, A, Zone::Battlefield),
        card(&catalog, "Tocasia's Welcome", A, A, Zone::Battlefield),
        card(&catalog, "Rumbling Baloth", A, A, Zone::Hand),
        card(&catalog, "Filigree Familiar", A, A, Zone::Hand),
        card(&catalog, "Grizzly Bears", A, A, Zone::Hand),
        card(&catalog, "Plains", A, A, Zone::Library),
        card(&catalog, "Island", A, A, Zone::Library),
        card(&catalog, "Mountain", B, B, Zone::Battlefield),
        card(&catalog, "Lightning Bolt", B, B, Zone::Hand),
    ];
    cards.extend((0..9).map(|_| card(&catalog, "Forest", A, A, Zone::Battlefield)));
    let mut game = fixture(
        catalog.clone(),
        "entry-draw-and-one-eliminated-opponent".into(),
        &[40, 40, 40, 2],
        cards,
    );
    let tremors = object(&game, &catalog, "Impact Tremors", A, Zone::Battlefield);
    let baloth = object(&game, &catalog, "Rumbling Baloth", A, Zone::Hand);
    let familiar = object(&game, &catalog, "Filigree Familiar", A, Zone::Hand);
    let bears = object(&game, &catalog, "Grizzly Bears", A, Zone::Hand);
    let initial = game.snapshot();
    let mut commands = Vec::new();
    cast(&mut game, &mut commands, A, baloth, None);
    let high_value = settle_stack(&mut game, &mut commands);
    assert!(
        !high_value
            .iter()
            .any(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
    );
    assert_eq!(observe(&game, Viewer::Spectator).player(D).unwrap().life, 1);
    assert_eq!(
        observe(&game, Viewer::Spectator).player(A).unwrap().life,
        41
    );

    let intended_draw = game.snapshot().state().top_of_library(A).unwrap();
    cast(&mut game, &mut commands, A, familiar, None);
    let held = game.snapshot();
    let boundary = commands.len();
    let entered = settle_stack(&mut game, &mut commands);
    let mut resumed = Game::restore(Arc::clone(&catalog), held.clone())
        .expect("restore the authentic paid creature spell");
    for input in &commands[boundary..] {
        resumed
            .submit(input)
            .expect("exact restored trigger-order and priority decisions");
    }
    assert_eq!(snapshot(&game), snapshot(&resumed));
    let after = game.snapshot();
    let drawn = after.state().card(intended_draw.id).unwrap();
    assert_eq!((drawn.owner, drawn.zone), (A, Zone::Hand));
    assert_eq!(drawn.reference().incarnation, intended_draw.incarnation + 1);
    assert_eq!(
        entered
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
            .count(),
        1
    );
    assert_eq!(after.state().player(A).unwrap().life, 44);
    assert!(!after.state().player(D).unwrap().in_game);
    assert!(after.state().result().is_none());
    assert!(
        observe(&game, Viewer::Seat(A))
            .visible_card(drawn.reference())
            .is_some()
    );
    for viewer in [Viewer::Seat(B), Viewer::Seat(D), Viewer::Spectator] {
        assert!(
            observe(&game, viewer)
                .visible_card(drawn.reference())
                .is_none()
        );
    }

    cast(&mut game, &mut commands, A, bears, None);
    let repeat = settle_stack(&mut game, &mut commands);
    assert!(
        !repeat
            .iter()
            .any(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
    );
    for opponent in [B, C] {
        assert_eq!(repeat.iter().filter(|event| matches!(event.kind,
            EventKind::Damage { source, target: DamageTarget::Player(seat), dealt: 1, combat: false, .. }
                if source.object == Some(tremors) && seat == opponent)).count(), 1);
    }
    assert!(!repeat.iter().any(|event| matches!(
        event.kind,
        EventKind::Damage {
            target: DamageTarget::Player(D),
            ..
        }
    )));

    let familiar = object(&game, &catalog, "Filigree Familiar", A, Zone::Battlefield);
    pass_priority(&mut game, &mut commands);
    assert_eq!(game.decision_owner(), Some(B));
    let bolt = object(&game, &catalog, "Lightning Bolt", B, Zone::Hand);
    cast(
        &mut game,
        &mut commands,
        B,
        bolt,
        Some(Target::Object { object: familiar }),
    );
    let died = settle_stack(&mut game, &mut commands);
    let final_state = game.snapshot();
    assert_eq!(
        final_state.state().card(familiar.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        died.iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
            .count(),
        1
    );
    assert_eq!(final_state.state().player(A).unwrap().life, 45);
    assert!(observe(&game, Viewer::Seat(D)).decision.is_none());
    record(
        "entry-and-elimination.json",
        &catalog,
        &[json!({"initial": initial, "held": held,
        "commands": commands, "large_entry_events": high_value, "qualifying_entry_events": entered,
        "same_turn_repeat_events": repeat, "dies_events": died, "final_snapshot": final_state})],
    );
}
