#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::Keyword;
use crate::game::events::{TriggerContext, journal};
use crate::game::scheduler::{SchedulerEvent, StackKind, cascade, stack};

const AGENT: &str = "2afbaa9a-c171-4a8b-90f3-5250d8498356";
const APEX: &str = "b4d6747c-3516-4e71-be30-af007c6b1dc4";
const EQUAL: &str = "46000000-0000-0000-0000-00000000c001";
const KEEP: &str = "46000000-0000-0000-0000-00000000c002";

fn bolt() -> CardDefinition {
    let mut card = card(BOLT, "Lightning Bolt", CardType::Instant, ManaColor::Red);
    card.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    card.abilities[0].instructions = vec![Operation::Damage {
        amount: 3,
        target: 0,
    }];
    card
}

fn priced_creature(id: &str, name: &str, mana: ManaCost, cascade: usize) -> CardDefinition {
    let mut card = card(id, name, CardType::Creature, ManaColor::Green);
    card.mana_cost = Some(mana);
    card.colors = ManaColor::ALL
        .into_iter()
        .filter(|color| *color != ManaColor::Colorless && mana.colored[color.index()] > 0)
        .collect();
    card.color_identity = card.colors.clone();
    card.keywords = vec![Keyword::Cascade; cascade];
    card
}

fn layout(game: &Game) -> Vec<String> {
    game.state
        .library_objects(A)
        .unwrap()
        .into_iter()
        .map(|reference| game.state.object(reference).unwrap().definition.clone())
        .collect()
}

fn replay(game: &mut Game, command: &Command) {
    let mut replica = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(
        game.submit(command).unwrap().events,
        replica.submit(command).unwrap().events
    );
    assert_eq!(snapshot(game), snapshot(&replica));
}

#[test]
fn shardless_agent_cascade_resolves_exact_child_or_bottoms_the_whole_declined_batch() {
    let agent = ManaCost {
        generic: 1,
        colored: [0, 1, 0, 0, 1, 0],
    };
    let three = ManaCost {
        generic: 3,
        colored: [0; 6],
    };
    let island = "46000000-0000-0000-0000-00000000c003";
    let mut definitions = vec![
        priced_creature(AGENT, "Shardless Agent", agent, 1),
        priced_creature(EQUAL, "Equal mana value", three, 0),
        priced_creature(KEEP, "Unscanned suffix", three, 0),
        card(island, "Island", CardType::Land, ManaColor::Blue),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        bolt(),
    ];
    definitions[0].card_types = vec![CardType::Artifact, CardType::Creature];
    definitions[0].colors = vec![ManaColor::Blue, ManaColor::Green];
    definitions[0].color_identity = definitions[0].colors.clone();
    let mut game = v6_game(
        definitions,
        vec![
            fixture_card(AGENT, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(island, A, Zone::Battlefield),
            fixture_card(KEEP, A, Zone::Library),
            fixture_card(BOLT, A, Zone::Library),
            fixture_card(FOREST, A, Zone::Library),
            fixture_card(EQUAL, A, Zone::Library),
        ],
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    replay(&mut game, &cast);
    assert_eq!(
        stack(&game.state)
            .iter()
            .map(|entry| entry.object.kind)
            .collect::<Vec<_>>(),
        vec![StackKind::Spell, StackKind::TriggeredAbility]
    );
    let trigger = &stack(&game.state)[1];
    assert!(matches!(
        trigger.trigger_context,
        TriggerContext::Cascade {
            ceiling: 3,
            ordinal: 0,
            ..
        }
    ));
    let mut forged_trigger = serde_json::to_value(game.snapshot()).unwrap();
    let context = &mut forged_trigger["state"]["scheduler"]["stack"][1]["trigger_context"];
    assert_eq!(context["ordinal"], 0);
    context["ordinal"] = serde_json::json!(1);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(forged_trigger).unwrap(),
        )
        .is_err()
    );
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(layout(&game), vec![KEEP]);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());

    let mut decline = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let decline_command = command(
        &decline,
        A,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: cascade::DECLINE_SLOT.into(),
            values: vec![ChoiceValue::Option {
                id: "decline".into(),
            }],
        }],
    );
    replay(&mut decline, &decline_command);
    let bottom = layout(&decline);
    assert_eq!(bottom.first().map(String::as_str), Some(KEEP));
    assert_eq!(
        bottom[1..]
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>(),
        BTreeSet::from([BOLT, FOREST, EQUAL])
    );
    assert_eq!(stack(&decline.state).len(), 1);
    assert!(decline.state.objects_in(A, Zone::Exile).is_empty());

    let order = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: B })],
    );
    let foreign = Command {
        pilot: B,
        ..order.clone()
    };
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut forged = order.clone();
    forged.selection.choices[0].values.clear();
    reject_unchanged(&mut game, &forged, ErrorCode::InvalidSelection);
    replay(&mut game, &order);
    let entries = stack(&game.state);
    assert_eq!(entries.len(), 2);
    assert_eq!(entries[0].object.program.card, AGENT);
    assert_eq!(entries[1].object.program.card, BOLT);
    assert_eq!(entries[1].paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
    assert_eq!(
        layout(&game)
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>(),
        BTreeSet::from([KEEP, FOREST, EQUAL])
    );
    let mut stored = serde_json::to_value(game.snapshot()).unwrap();
    let events = stored["state"]["events"]["journal"].as_array_mut().unwrap();
    let scan = events
        .iter_mut()
        .find(|row| {
            row["kind"]["kind"] == "scheduler" && row["kind"]["data"]["kind"] == "cascade_scan"
        })
        .unwrap();
    scan["kind"]["data"]["actor"] = serde_json::json!(1);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(stored).unwrap()
        )
        .is_err()
    );
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(B).unwrap().life, 37);
}

#[test]
fn battlefield_cascade_grants_stack_distinct_instances_and_survive_the_grantor_leaving() {
    use crate::game::artifacts::{cast_permissions::CascadeGrant, fixture_ability};
    use crate::game::events::{ZoneProposal, move_zone};

    let double = CascadeGrant::ColorlessHand {
        minimum: 2,
        instances: 2,
    };
    let mut provider = card(
        EQUAL,
        "Colorless hand grant",
        CardType::Creature,
        ManaColor::Green,
    );
    provider.abilities.push(fixture_ability(
        format!("{EQUAL}:static:front:n1"),
        AbilityKind::CascadeGrant {
            rule: double.clone(),
        },
        vec![],
        vec![],
    ));
    let mut first = card(
        KEEP,
        "First cast grant",
        CardType::Creature,
        ManaColor::Green,
    );
    first.abilities.push(fixture_ability(
        format!("{KEEP}:static:front:n1"),
        AbilityKind::CascadeGrant {
            rule: CascadeGrant::FirstSpell,
        },
        vec![],
        vec![],
    ));
    let mut malformed = provider.clone();
    malformed.abilities[1].kind = AbilityKind::CascadeGrant {
        rule: CascadeGrant::ColorlessHand {
            minimum: 2,
            instances: 3,
        },
    };
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![malformed]).is_err());

    let child = priced_creature(
        APEX,
        "Actual colorless hand spell",
        ManaCost {
            generic: 2,
            colored: [0; 6],
        },
        1,
    );
    let mut game = v6_game(
        vec![
            provider,
            first,
            child,
            bolt(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(APEX, A, Zone::Hand),
            fixture_card(EQUAL, A, Zone::Battlefield),
            fixture_card(EQUAL, B, Zone::Battlefield),
            fixture_card(KEEP, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Library),
        ],
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    replay(&mut game, &cast);
    let pending = decision(&game, A);
    let order = pending
        .offers
        .iter()
        .find_map(|offer| offer.choices.iter().find(|slot| slot.id == "trigger_order"))
        .unwrap();
    assert_eq!(order.options.len(), 4);
    let command_order = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: order.id.clone(),
            values: order.options.clone(),
        }],
    );
    replay(&mut game, &command_order);
    let ordinals: BTreeSet<_> = stack(&game.state)
        .iter()
        .filter_map(|entry| match entry.trigger_context {
            TriggerContext::Cascade {
                ceiling: 2,
                ordinal,
                ..
            } => Some(ordinal),
            _ => None,
        })
        .collect();
    assert_eq!(ordinals, BTreeSet::from([0, 1, 2, 3]));
    let grantor = game
        .state
        .battlefield()
        .find(|card| card.definition == EQUAL && card.controller == A)
        .unwrap()
        .reference();
    let departure = ZoneProposal::for_object(&game.state, grantor, Zone::Graveyard, None).unwrap();
    move_zone(&mut game.state, &game.catalog, departure).unwrap();

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    let child = command(
        &restored,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: B })],
    );
    replay(&mut restored, &child);
    // The resolving library cast is neither the first cast nor from hand.
    assert_eq!(
        stack(&restored.state)
            .iter()
            .filter(|entry| matches!(entry.trigger_context, TriggerContext::Cascade { .. }))
            .count(),
        3
    );
}

#[test]
fn apex_devastator_discovers_four_distinct_cascades_and_empty_scans_conclude() {
    let apex = priced_creature(
        APEX,
        "Apex Devastator",
        ManaCost {
            generic: 8,
            colored: [0, 0, 0, 0, 2, 0],
        },
        4,
    );
    let mut cards = vec![fixture_card(APEX, A, Zone::Hand)];
    cards.extend((0..10).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    let mut game = v6_game(
        vec![
            apex,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        cards,
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    replay(&mut game, &cast);
    let pending = decision(&game, A);
    let order = pending
        .offers
        .iter()
        .find_map(|offer| offer.choices.iter().find(|slot| slot.id == "trigger_order"))
        .unwrap();
    assert_eq!(order.options.len(), 4);
    let order = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: order.id.clone(),
            values: order.options.clone(),
        }],
    );
    replay(&mut game, &order);
    assert_eq!(stack(&game.state).len(), 5);
    let ordinals = stack(&game.state)
        .iter()
        .filter_map(|entry| match entry.trigger_context {
            TriggerContext::Cascade {
                ordinal,
                ceiling: 10,
                ..
            } => Some(ordinal),
            _ => None,
        })
        .collect::<BTreeSet<_>>();
    assert_eq!(ordinals, BTreeSet::from([0, 1, 2, 3]));
    for _ in 0..4 {
        pass(&mut game, A);
        pass(&mut game, B);
    }
    assert_eq!(stack(&game.state).len(), 1);
    assert_eq!(journal(&game.state).iter().filter(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::CascadeScan { missed, hit: None, .. }) if missed.is_empty())).count(), 4);
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn bloodbraid_can_cast_shardless_then_cascade_again_before_either_resolves() {
    let elf = "3f0c9466-5ab9-4205-a84f-b4b27b5a678e";
    let root = priced_creature(
        elf,
        "Bloodbraid Elf",
        ManaCost {
            generic: 2,
            colored: [0, 0, 0, 1, 1, 0],
        },
        1,
    );
    let mut child = priced_creature(
        AGENT,
        "Shardless Agent",
        ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 1, 0],
        },
        1,
    );
    child.card_types = vec![CardType::Artifact, CardType::Creature];
    let mut game = v6_game(
        vec![
            root,
            child,
            bolt(),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
        ],
        vec![
            fixture_card(elf, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Library),
            fixture_card(AGENT, A, Zone::Library),
        ],
    );
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    replay(&mut game, &cast);
    pass(&mut game, A);
    pass(&mut game, B);
    let cast_child = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![],
    );
    replay(&mut game, &cast_child);
    assert_eq!(stack(&game.state).len(), 3);
    assert_eq!(stack(&game.state)[0].object.program.card, elf);
    assert_eq!(stack(&game.state)[1].object.program.card, AGENT);
    assert!(matches!(
        stack(&game.state)[2].trigger_context,
        TriggerContext::Cascade { ceiling: 3, .. }
    ));
    pass(&mut game, A);
    pass(&mut game, B);
    let cast_bolt = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: B })],
    );
    replay(&mut game, &cast_bolt);
    assert_eq!(
        stack(&game.state)
            .iter()
            .map(|entry| entry.object.program.card.as_str())
            .collect::<Vec<_>>(),
        vec![elf, AGENT, BOLT]
    );
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}
