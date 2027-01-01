use super::*;
use crate::game::artifacts::{LibraryInstruction, MillPlayer, TriggerEvent, fixture_ability};
use crate::game::combat::declaration_slot_id;
use crate::game::scheduler::{SchedulerEvent, stack};

const CIPHER: &str = "129cec2c-fc1b-4ce6-98f2-2123e4dbd1ae";

fn cipher_spell() -> CardDefinition {
    let mut spell = card(
        CIPHER,
        "Paranoid Delusions",
        CardType::Sorcery,
        ManaColor::Blue,
    );
    spell.colors.push(ManaColor::Black);
    spell.color_identity.push(ManaColor::Black);
    spell.mana_cost.as_mut().unwrap().colored[ManaColor::Black.index()] = 1;
    spell.abilities[0].targets = vec![TargetRequirement::Player];
    spell.abilities[0].instructions = vec![
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 3,
                player: MillPlayer::Target { slot: 0 },
            },
        },
        Operation::EncodeCipher,
    ];
    spell.abilities.push(fixture_ability(
        format!("{CIPHER}:static:front:n2"),
        AbilityKind::Triggered {
            event: TriggerEvent::EncodedCombatDamage,
        },
        vec![],
        vec![Operation::CastEncodedCopy],
    ));
    spell
}

fn advance_to(game: &mut Game, action: Action, seat: SeatId) {
    for _ in 0..36 {
        let actor = game.decision_owner().unwrap();
        if actor == seat
            && decision(game, actor)
                .offers
                .iter()
                .any(|offer| offer.action == action)
        {
            return;
        }
        pass(game, actor);
    }
    panic!("did not reach {action:?}");
}

#[test]
fn cipher_encodes_then_casts_a_new_targeted_copy_through_commands() {
    use crate::game::artifacts::fixture_catalog_v6;
    let spell = cipher_spell();
    let mut missing = spell.clone();
    missing.abilities.pop();
    assert!(fixture_catalog_v6(vec![missing]).is_err());
    let mut duplicate = spell.clone();
    duplicate.abilities[0]
        .instructions
        .insert(0, Operation::EncodeCipher);
    assert!(fixture_catalog_v6(vec![duplicate]).is_err());
    let mut wrong_trigger = spell.clone();
    wrong_trigger.abilities[1].instructions = vec![Operation::Draw { amount: 1 }];
    assert!(fixture_catalog_v6(vec![wrong_trigger]).is_err());
    let mut targeted_trigger = spell.clone();
    targeted_trigger.abilities[1].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![targeted_trigger]).is_err());

    let mut fixtures = vec![
        fixture_card(CIPHER, A, Zone::Hand),
        fixture_card(ELVES, A, Zone::Battlefield),
        fixture_card(ISAMARU, B, Zone::Battlefield),
        fixture_card(PLAINS, A, Zone::Battlefield),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
    ];
    fixtures.extend(
        [A, B]
            .into_iter()
            .flat_map(|seat| (0..4).map(move |_| fixture_card(PLAINS, seat, Zone::Library))),
    );
    let mut game = v6_game(
        vec![
            spell,
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue),
            card(MOUNTAIN, "Swamp", CardType::Land, ManaColor::Black),
            card(ELVES, "Host", CardType::Creature, ManaColor::Green),
            card(
                ISAMARU,
                "Foreign creature",
                CardType::Creature,
                ManaColor::White,
            ),
        ],
        fixtures,
    );
    let host = stable_object(&game, ELVES);
    let foreign = stable_object(&game, ISAMARU);
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { ability, .. } if ability == &format!("{CIPHER}:spell")),
        vec![target(Target::Player { seat: B })],
    );
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let choose = |game: &Game, object| {
        command(
            game,
            A,
            |action| *action == Action::Choose,
            vec![choice(
                "encode_cipher",
                vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            )],
        )
    };
    let malformed = choose(&game, foreign);
    let before = snapshot(&game);
    assert!(game.submit(&malformed).is_err());
    assert_eq!(snapshot(&game), before);
    let encode = choose(&game, host);
    let parent = stack(&game.state).last().unwrap().id;
    let before_encoding = events::tail(&game.state);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let transition = game.submit(&encode).unwrap();
    assert_eq!(transition.events, restored.submit(&encode).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let encoded = stable_object(&game, CIPHER);
    let committed = events::events_after(&game.state, before_encoding);
    let mut replies = committed.iter().filter(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted { actor, decision, stack, objects, .. })
            if *actor == A && *decision == encode.decision_id && *stack == parent && objects.as_slice() == [host]));
    let acceptance = replies.next().expect("one committed encode choice").id;
    assert!(replies.next().is_none());
    assert!(committed.iter().any(|row| row.cause == Some(acceptance)
        && matches!(row.kind, EventKind::ZoneChanged { origin: Zone::Stack,
            destination: Zone::Exile, to: Some(arrival), .. } if arrival == encoded)));
    assert_eq!(game.state.public_encoded_host(encoded), Some(host));
    assert!(stack(&game.state).is_empty());
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 3);

    advance_to(&mut game, Action::DeclareAttackers, A);
    let attack = command(
        &game,
        A,
        |action| *action == Action::DeclareAttackers,
        vec![choice(
            &declaration_slot_id(host),
            vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        )],
    );
    game.submit(&attack).unwrap();
    advance_to(&mut game, Action::DeclareBlockers, B);
    let no_blocks = command(
        &game,
        B,
        |action| *action == Action::DeclareBlockers,
        vec![],
    );
    game.submit(&no_blocks).unwrap();
    for _ in 0..8 {
        if stack(&game.state)
            .iter()
            .any(|entry| matches!(entry.trigger_context, events::TriggerContext::Cipher { .. }))
        {
            break;
        }
        let actor = game.decision_owner().unwrap();
        pass(&mut game, actor);
    }
    let [trigger] = stack(&game.state) else {
        panic!("expected one Cipher trigger");
    };
    assert_eq!(trigger.object.source, Some(host));
    assert_eq!(trigger.object.program.card, CIPHER);
    assert!(trigger.public_announcement.is_some());
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    // A transient copy can never use an ordinary zone move or a detached
    // creation witness to escape the ceasing-zone rule.
    let mut detached = game.state.clone();
    detached.scheduler.pending = None;
    let transient = detached.create_cipher_copy(A, encoded).unwrap();
    let move_to_stack = events::ZoneProposal::for_object(&detached, transient, Zone::Stack, Some(A)).unwrap();
    assert!(events::prepare_zone_change(&detached, &game.catalog, vec![move_to_stack]).is_err());
    let entry = stack(&detached).last().unwrap();
    let parent = entry.id;
    let announcement = entry.public_announcement.unwrap();
    let false_creation = events::emit_caused(&mut detached, announcement,
        EventKind::Scheduler(SchedulerEvent::CipherCopyMade {
            actor: A, encoded: host, source: transient, parent,
        })).unwrap();
    assert!(events::prepare_zone_with_options(
        &detached, &game.catalog, vec![move_to_stack],
        events::ZoneOptions { cause: Some(false_creation), ..Default::default() },
    ).is_err());
    let copy = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == encoded),
        vec![target(Target::Player { seat: A })],
    );
    let mut decline = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let no_copy = command(
        &decline,
        A,
        |action| *action == Action::Choose,
        vec![choice(
            "decline_cipher_copy",
            vec![ChoiceValue::Option {
                id: "decline".into(),
            }],
        )],
    );
    decline.submit(&no_copy).unwrap();
    assert!(stack(&decline.state).is_empty());
    assert_eq!(decline.state.public_encoded_host(encoded), Some(host));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let mut rejected = copy.clone();
    rejected.selection.choices.clear();
    let before = snapshot(&game);
    assert!(game.submit(&rejected).is_err());
    assert_eq!(snapshot(&game), before);
    assert_eq!(
        game.submit(&copy).unwrap().events,
        restored.submit(&copy).unwrap().events
    );
    assert_eq!(snapshot(&game), snapshot(&restored));
    let [child] = stack(&game.state) else {
        panic!("Cipher should leave one cast child")
    };
    let child_ref = child.object.source.unwrap();
    assert_ne!(child_ref.id, encoded.id);
    let payment = child.paid_cost.as_ref().unwrap();
    assert_eq!(payment.mana_spent, [0; 6]);
    let departure = events::departure(&game.state, payment.announced_source).unwrap();
    let move_event = events::event_at(&game.state, departure.event).unwrap();
    assert!(matches!(
        move_event.cause.and_then(|cause| events::event_at(&game.state, cause)).map(|row| &row.kind),
        Some(EventKind::Scheduler(SchedulerEvent::CipherCopyMade {
            actor, encoded: original, source, parent: created_for,
        })) if *actor == A && *original == encoded && *source == payment.announced_source
            && Some(*created_for) == payment.declaration.resolution_parent
    ));
    assert!(events::journal(&game.state).iter().any(|event|
        matches!(event.kind, EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { child: id, .. }) if id == child.id)));
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(restored.state.objects_in(A, Zone::Graveyard).len(), 3);
    assert_eq!(restored.state.public_encoded_host(encoded), Some(host));
    assert!(restored.state.card(child_ref.id).is_none());
    let reopened = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
    assert_eq!(snapshot(&restored), snapshot(&reopened));
}
