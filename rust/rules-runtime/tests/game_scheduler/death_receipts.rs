//! Four-player regression for death and mill triggers on the same permanent.

use super::*;

#[test]
#[ignore = "requires NP_NATIVE_GAME_PACK_V6 with Dreadhound, Arcane interaction, Isamaru and basics"]
fn dreadhound_opponent_death_and_library_arrival_bind_distinct_receipts() {
    use _np_rules_native::game::{
        events,
        scheduler::{StackKind, stack},
        state::ObjectRef,
    };

    const HOUND: &str = "5ed533a7-82b0-4a71-a9e9-4dffe9d18851";
    const WATCH: &str = "5ed533a7-82b0-4a71-a9e9-4dffe9d18851:trigger:front:n2";
    const RAY: &str = "e65a8ab8-84a7-4fe2-b009-ceb87bec6b4e";
    const VORTEX: &str = "863bb8d8-4571-4775-87e3-d6f3ec88c835";
    const MILL: &str = "fa0ef984-b4e0-4c48-978c-0648e49d53f5";
    const ISLAND_ID: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
    const FOREST_ID: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";

    fn object(game: &Game, owner: SeatId, zone: Zone, id: &str) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|card| card.owner == owner && card.zone == zone && card.definition == id)
            .unwrap_or_else(|| panic!("missing {id} in {zone:?}"))
            .reference()
    }

    fn submit(game: &mut Game, tape: &mut Vec<Command>, pilot: SeatId, cmd: Command) {
        assert_eq!(cmd.pilot, pilot);
        game.submit(&cmd).unwrap();
        tape.push(cmd);
    }

    fn cast(game: &mut Game, tape: &mut Vec<Command>, pilot: SeatId, id: &str, target: Target) {
        let spell = object(game, pilot, Zone::Hand, id);
        let cmd = command(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target }],
            }],
        );
        submit(game, tape, pilot, cmd);
    }

    fn passes(game: &mut Game, tape: &mut Vec<Command>, order: &[SeatId]) {
        for &seat in order {
            let cmd = command(game, |action| *action == Action::Pass, vec![]);
            submit(game, tape, seat, cmd);
        }
    }

    fn life(game: &Game) -> [i32; 4] {
        std::array::from_fn(|i| game.trusted_state().player(SeatId(i as u16)).unwrap().life)
    }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum Case {
        SaveVictim,
        BounceWatcher,
        MillCreature,
        MillLands,
    }
    let seats @ [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
    for case in [
        Case::SaveVictim,
        Case::BounceWatcher,
        Case::MillCreature,
        Case::MillLands,
    ] {
        let mill = matches!(case, Case::MillCreature | Case::MillLands);
        let mut cards = vec![("Dreadhound", a, Zone::Battlefield)];
        if mill {
            cards.extend([
                ("Island", a, Zone::Battlefield),
                ("Island", a, Zone::Battlefield),
                ("Dampen Thought", a, Zone::Hand),
                ("Forest", d, Zone::Library),
                ("Forest", d, Zone::Library),
                ("Forest", d, Zone::Library),
                (
                    if case == Case::MillCreature {
                        "Isamaru, Hound of Konda"
                    } else {
                        "Forest"
                    },
                    d,
                    Zone::Library,
                ),
            ]);
        } else {
            cards.extend([
                ("Mountain", a, Zone::Battlefield),
                ("Mountain", a, Zone::Battlefield),
                ("Glacial Ray", a, Zone::Hand),
                ("Isamaru, Hound of Konda", d, Zone::Battlefield),
                ("Island", b, Zone::Battlefield),
                ("Island", b, Zone::Battlefield),
                ("Consuming Vortex", b, Zone::Hand),
            ]);
        }
        let (catalog, mut game) = packed_game(
            "NP_NATIVE_GAME_PACK_V6",
            "dreadhound-four-seat",
            &cards,
            4,
            a,
            GameConfig::default(),
        );
        assert_eq!(catalog.schema_version(), 6);
        for (name, id) in [
            ("Dreadhound", HOUND),
            ("Glacial Ray", RAY),
            ("Consuming Vortex", VORTEX),
            ("Dampen Thought", MILL),
            ("Isamaru, Hound of Konda", ISAMARU),
            ("Island", ISLAND_ID),
            ("Mountain", MOUNTAIN),
            ("Forest", FOREST_ID),
        ] {
            assert_eq!(catalog.card(id).unwrap().name, name);
        }
        assert_eq!(step(&game), Step::PrecombatMain);
        assert_eq!(game.decision_owner(), Some(a));
        assert_eq!(life(&game), [40; 4]);
        assert!(stack(game.trusted_state()).is_empty());
        let watcher = object(&game, a, Zone::Battlefield, HOUND);
        let initial = game.snapshot();
        let mut tape = Vec::new();
        let victim = if mill {
            cast(&mut game, &mut tape, a, MILL, Target::Player { seat: d });
            None
        } else {
            let victim = object(&game, d, Zone::Battlefield, ISAMARU);
            cast(
                &mut game,
                &mut tape,
                a,
                RAY,
                Target::Object { object: victim },
            );
            Some(victim)
        };
        let [spell] = stack(game.trusted_state()) else {
            panic!("expected the cast spell")
        };
        let first_id = spell.id;
        assert_eq!(spell.object.kind, StackKind::Spell);
        passes(&mut game, &mut tape, &[a]);
        if case == Case::SaveVictim {
            // CR 608.2b. The sole target leaves before the damage spell resolves.
            cast(
                &mut game,
                &mut tape,
                b,
                VORTEX,
                Target::Object {
                    object: victim.unwrap(),
                },
            );
            passes(&mut game, &mut tape, &[b, c, d, a]);
            assert_eq!(object(&game, d, Zone::Hand, ISAMARU).id, victim.unwrap().id);
            passes(&mut game, &mut tape, &seats);
            assert!(events::journal(game.trusted_state()).iter().any(|e|
                matches!(e.kind, EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == first_id)));
        } else {
            passes(&mut game, &mut tape, &[b, c, d]);
        }
        let state = game.trusted_state();
        assert_eq!(life(&game), [40; 4]);
        if mill {
            assert_eq!(state.objects_in(d, Zone::Graveyard).len(), 4);
            assert!(state.objects_in(d, Zone::Library).is_empty());
        }
        let discoveries: Vec<_> = events::journal(state).iter().filter(|e| matches!(
            &e.kind, EventKind::TriggerDiscovered { occurrence } if occurrence.ability == WATCH
        )).collect();
        if matches!(case, Case::SaveVictim | Case::MillLands) {
            assert!(discoveries.is_empty(), "{case:?}");
            assert!(stack(state).is_empty());
        } else {
            assert_eq!(discoveries.len(), 1);
            let [trigger] = stack(state) else {
                panic!("one Dreadhound trigger in {case:?}")
            };
            assert_eq!(trigger.object.kind, StackKind::TriggeredAbility);
            assert_eq!(trigger.object.controller, a);
            assert_eq!(trigger.object.program.ability.as_deref(), Some(WATCH));
            assert_eq!(trigger.object.source, Some(watcher));
            let receipt = trigger.trigger_occurrence.unwrap();
            let discovery = discoveries[0].id;
            assert_eq!(receipt.discovery, Some(discovery));
            assert_eq!(discoveries[0].cause, Some(receipt.cause));
            let arrived = object(&game, d, Zone::Graveyard, ISAMARU);
            let subject = victim.unwrap_or(arrived);
            assert_eq!(
                trigger.trigger_context,
                TriggerContext::SubscribedZone {
                    subject,
                    event: receipt.cause
                }
            );
            let EventKind::ZoneChanged {
                from,
                origin,
                to,
                destination,
                ..
            } = &events::event_at(state, receipt.cause).unwrap().kind
            else {
                panic!("missing actual move")
            };
            assert_eq!(
                (*origin, *destination, *to),
                (
                    if mill {
                        Zone::Library
                    } else {
                        Zone::Battlefield
                    },
                    Zone::Graveyard,
                    Some(arrived)
                )
            );
            assert_eq!(*from, victim);
            if let Some(old) = victim {
                assert_eq!(arrived.id, old.id);
                assert_ne!(arrived, old);
                assert!(events::journal(state).iter().any(|e| e.id < receipt.cause &&
                    matches!(e.kind, EventKind::Damage { target: DamageTarget::Object(hit), dealt: 2, combat: false, .. } if hit == old)));
            }

            // Restore while priority is open over the exact pending trigger.
            let saved = serde_json::to_vec(&game.snapshot()).unwrap();
            let mut forged: Value = serde_json::from_slice(&saved).unwrap();
            let slot = &mut forged["state"]["scheduler"]["stack"][0]["trigger_context"]["subject"];
            assert_eq!(*slot, json!(subject));
            *slot = json!(watcher);
            let changed: Snapshot = serde_json::from_value(forged).unwrap();
            assert!(Game::restore(catalog.clone(), changed).is_err());
            let mut restored =
                Game::restore(catalog.clone(), serde_json::from_slice(&saved).unwrap()).unwrap();
            assert_eq!(decision(&restored), decision(&game));
            let resume_at = tape.len();
            if case == Case::BounceWatcher {
                // CR 113.7a. The source changes zones after triggering.
                passes(&mut game, &mut tape, &[a]);
                cast(
                    &mut game,
                    &mut tape,
                    b,
                    VORTEX,
                    Target::Object { object: watcher },
                );
                passes(&mut game, &mut tape, &[b, c, d, a]);
                let returned = object(&game, a, Zone::Hand, HOUND);
                assert_eq!(returned.id, watcher.id);
                assert_ne!(returned, watcher);
                assert_eq!(life(&game), [40; 4]);
                assert_eq!(stack(game.trusted_state()).len(), 1);
            }
            passes(&mut game, &mut tape, &seats);
            assert!(stack(game.trusted_state()).is_empty());
            assert_eq!(life(&game), [40, 39, 39, 39]);
            let mut losses: Vec<_> = events::events_after(game.trusted_state(), discovery)
                .iter()
                .filter_map(|event| match event.kind {
                    EventKind::LifeLost {
                        seat,
                        amount,
                        source,
                    } => {
                        assert_eq!(event.cause, Some(discovery));
                        assert_eq!(source.object, Some(watcher));
                        Some((seat, amount))
                    }
                    EventKind::Damage { .. } => panic!("life loss was converted to damage"),
                    _ => None,
                })
                .collect();
            losses.sort();
            assert_eq!(losses, [(b, 1), (c, 1), (d, 1)]);
            for cmd in &tape[resume_at..] {
                restored.submit(cmd).unwrap();
            }
            assert_eq!(restored.snapshot(), game.snapshot());
        }
        let mut replay = Game::restore(catalog, initial).unwrap();
        for cmd in &tape {
            replay.submit(cmd).unwrap();
        }
        assert_eq!(replay.snapshot(), game.snapshot(), "{case:?}");
    }
}
