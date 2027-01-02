pub use np_rules_sba_artifacts::sba::pass::{
    PassBasis, PassBasisExt, SbaDestructionContinuation, SbaDestructionContinuationExt, SbaPlan,
};

#[cfg(test)]
use super::{RuntimeSbaCallbacks, SbaChoice, SbaCommit, SbaProgress, SbaSelection};
#[cfg(test)]
use crate::game::artifacts::{CardType, Catalog};
#[cfg(test)]
use crate::game::events;
#[cfg(test)]
use crate::game::layers::CharacteristicRead;
#[cfg(test)]
use crate::game::state::{AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
#[cfg(test)]
use crate::game::wire::Error;
#[cfg(test)]
use std::collections::BTreeSet;

#[cfg(test)]
pub(super) fn capture(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
) -> Result<PassBasis, Error> {
    np_rules_sba_artifacts::sba::pass::capture(&RuntimeSbaCallbacks, catalog, state, apnap)
}

#[cfg(test)]
pub(super) fn inputs(
    state: &State,
    basis: &PassBasis,
    accepted: &[SbaSelection],
) -> Result<np_rules_sba_artifacts::sba::pass::PassInputs, Error> {
    np_rules_sba_artifacts::sba::pass::inputs(state, basis, accepted)
}

#[cfg(test)]
pub(super) fn plan(
    catalog: &Catalog,
    state: &State,
    basis: PassBasis,
    accepted: Vec<SbaSelection>,
) -> Result<SbaProgress, Error> {
    np_rules_sba_artifacts::sba::pass::plan(&RuntimeSbaCallbacks, catalog, state, basis, accepted)
}

#[cfg(test)]
pub(super) fn commit(
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    np_rules_sba_artifacts::sba::pass::commit(&RuntimeSbaCallbacks, catalog, state, plan)
}
#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::{
        artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CounterKind, ManaCost,
            entry::{EntryRule, IntrinsicCounterType},
            fixture_catalog_v6,
        },
        sba::{SbaContinuation, choices::CONTINUATION_VERSION},
        scheduler::{ProgramRef, StackEntry, StackKind, StackObject, apnap_order},
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, StackId},
    };

    fn provenance() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        }
    }

    fn spell_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        }
    }

    fn card_def(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(&format!("{id}:spell"))],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn make_state(catalog: &Catalog, players: usize, cards: Vec<FixtureCard>) -> State {
        let fixture = Fixture {
            game_id: "sba-pass-test".into(),
            seed: 7,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: (0..players)
                .map(|index| FixturePlayer {
                    label: format!("seat-{index}"),
                    life: 40,
                })
                .collect(),
            cards,
        };
        State::from_fixture(catalog, fixture).unwrap()
    }

    #[test]
    fn speed_starts_from_current_control_and_first_opponent_life_loss_waits_for_apnap() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::layers::{MatchContext, component_ability_active, public_condition_holds};

        let own = SeatId(0);
        let next = SeatId(1);
        let other = SeatId(2);
        let id = "60000000-0000-4000-8000-000000000089";
        let mut card = card_def(id, "Starter", vec![CardType::Artifact]);
        let mut starter = spell_ability(&format!("{id}:static:starter"));
        starter.kind = AbilityKind::StartYourEngines;
        card.abilities.push(starter);
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = make_state(&catalog, 3, vec![
            FixtureCard {
                definition: id.into(), owner: other, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            },
            FixtureCard {
                definition: id.into(), owner: own, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            },
            FixtureCard {
                definition: id.into(), owner: other, controller: other,
                zone: Zone::Hand, tapped: false, commander: false,
            },
        ]);
        events::enable_event_time(&mut state).unwrap();
        assert_eq!(state.player(own).unwrap().speed, None);
        events::lose_life(&mut state, &catalog, other, 1, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&state));

        let order = crate::game::scheduler::apnap_order(&state);
        assert!(matches!(crate::game::sba::prepare(&catalog, &state, &order).unwrap(), SbaProgress::Ready(_)));
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        assert_eq!(state.player(own).unwrap().speed, Some(1));
        assert_eq!(state.player(other).unwrap().speed, None);
        assert_eq!(events::journal(&state).iter().filter(|row| matches!(
            row.kind, events::EventKind::PlayerSpeedChanged { seat, before: None, after: 1 } if seat == own
        )).count(), 1);
        assert!(matches!(crate::game::sba::prepare(&catalog, &state, &order).unwrap(), SbaProgress::Stable));

        let source = state.battlefield().next().unwrap().reference();
        let body = &state.object(source).unwrap().definition;
        let mut definition = catalog.card(body).unwrap().clone();
        let child = format!("{id}:child");
        let mut scope = spell_ability(&format!("{id}:scope"));
        scope.kind = AbilityKind::MaxSpeedScope { child_ability_id: child.clone() };
        definition.abilities.push(scope);
        assert!(!component_ability_active(&state, state.object(source).unwrap(), &definition, &child));
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::ControllerMaxSpeed,
            MatchContext { source: Some(source), controller: own }, None).unwrap());

        events::lose_life(&mut state, &catalog, own, 1, None, None).unwrap();
        events::lose_life(&mut state, &catalog, next, 0, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&state));
        let losses =
            events::lose_life_batch(&mut state, &catalog, &[(next, 1), (other, 1)], None, None).unwrap();
        let [first_loss, _] = losses.as_slice() else {
            panic!("expected two committed positive life losses");
        };
        events::lose_life(&mut state, &catalog, next, 1, None, None).unwrap();
        assert_eq!(state.player(own).unwrap().speed, Some(1));

        let wire = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let snapshot: crate::game::state::Snapshot = serde_json::from_slice(&wire).unwrap();
        let mut restored = snapshot.restore(&catalog).unwrap();
        let events::TriggerProgress::Ready(waiting) = events::next_triggers(&mut restored, &order).unwrap()
            else { panic!("one inherent trigger needs no APNAP order choice"); };
        let [trigger] = waiting.as_slice() else { panic!("only one trigger per turn"); };
        assert_eq!(trigger.source, None);
        assert_eq!(trigger.controller, own);
        assert_eq!(trigger.cause, *first_loss);
        events::validate_trigger_receipt(&restored, &catalog, trigger).unwrap();
        let mut forged = trigger.clone();
        forged.controller = next;
        assert!(events::validate_trigger_receipt(&restored, &catalog, &forged).is_err());
        events::lose_life(&mut restored, &catalog, other, 1, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&restored));
    }

    #[test]
    fn outcome_prohibitions_check_live_controller_and_empty_draw_once() {
        use crate::game::layers::match_outcome_prohibited;
        let own = SeatId(0);
        let opponent = SeatId(1);
        for (kind, protects_own) in [
            (AbilityKind::ControllerCannotLose, true),
            (AbilityKind::ControllerCannotWin, false),
        ] {
            let id = "60000000-0000-4000-8000-000000000018";
            let mut card = card_def(id, "Rule", vec![CardType::Enchantment]);
            let mut rule = spell_ability(&format!("{id}:static:rule"));
            rule.kind = kind;
            card.abilities.push(rule);
            let catalog = fixture_catalog_v6(vec![card]).unwrap();
            let mut state = make_state(&catalog, 3, vec![FixtureCard {
                definition: id.into(), owner: opponent, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let source = state.battlefield().next().unwrap().reference();
            let read = CharacteristicRead::new(&state, &catalog);
            assert_eq!(match_outcome_prohibited(&read, own, true).unwrap(), !protects_own);
            assert_eq!(match_outcome_prohibited(&read, opponent, true).unwrap(), protects_own);
            let protected = if protects_own { own } else { opponent };
            let blocked_winner = if protects_own { opponent } else { own };
            let draw = events::commit_win_empty_library(&mut state, &catalog, blocked_winner, None).unwrap();
            assert!(matches!(draw, events::DrawReplacementOutcome::WinProhibited));
            assert!(state.result().is_none());
            assert!(!state.player(blocked_winner).unwrap().attempted_empty_draw);
            state.mark_empty_draw_attempt(protected).unwrap();
            let basis = capture(&catalog, &state, &apnap_order(&state)).unwrap();
            assert_eq!(basis.protected_draws, [protected]);
            assert!(basis.defeated.is_empty());
            assert!(!basis.is_stable());
            let SbaProgress::Ready(pass) = plan(&catalog, &state, basis, vec![]).unwrap() else {
                panic!("protected empty draw must clear without a choice");
            };
            assert!(commit(&catalog, &mut state, pass).unwrap().state_changed);
            assert!(!state.player(protected).unwrap().attempted_empty_draw);
            state.object_mut(source).unwrap().phased_out = true;
            assert!(capture(&catalog, &state, &apnap_order(&state)).unwrap().is_stable());
            state.mark_empty_draw_attempt(protected).unwrap();
            let basis = capture(&catalog, &state, &apnap_order(&state)).unwrap();
            assert_eq!(basis.defeated, [protected]);
            assert!(basis.protected_draws.is_empty());
        }
    }

    #[test]
    fn newest_role_is_scoped_to_one_controller_and_one_host() {
        use crate::game::artifacts::{AuraEnchant, ObjectPredicate, TargetRequirement};
        let mut creature = card_def("60000000-0000-4000-8000-000000000011", "Host", vec![CardType::Creature]);
        creature.power = Some(2);
        creature.toughness = Some(2);
        let mut aura = card_def("60000000-0000-4000-8000-000000000012", "Role", vec![CardType::Enchantment]);
        aura.subtypes = vec!["aura".into(), "role".into()];
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            exclude_source: true, ..Default::default()
        };
        aura.aura_enchant = Some(AuraEnchant {
            ability: format!("{}:static:front:n1", aura.id),
            predicate: Some(predicate.clone()), player: None,
        });
        aura.abilities[0].targets = vec![TargetRequirement::Object { predicate }];
        let catalog = fixture_catalog_v6(vec![creature.clone(), aura.clone()]).unwrap();
        let first = SeatId(0);
        let second = SeatId(1);
        let fixture_row = |definition: &str, owner, zone, commander| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander,
        };
        let mut state = make_state(&catalog, 2, vec![
            fixture_row(&creature.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, second, Zone::Battlefield, false),
        ]);
        let refs = state.battlefield().map(|card| card.reference()).collect::<Vec<_>>();
        for &aura in &refs[1..] {
            state.attach_to_object(aura, refs[0]).unwrap();
        }
        let pass = capture(&catalog, &state, &apnap_order(&state)).unwrap();
        assert_eq!(pass.graveyard, BTreeSet::from([refs[1]]));
    }

    #[test]
    fn world_rule_keeps_newest_and_clears_ties_and_ignores_phased_out() {
        let mut world_a = card_def(
            "60000000-0000-4000-8000-000000000001",
            "World A",
            vec![CardType::Enchantment],
        );
        world_a.world = true;
        let mut world_b = card_def(
            "60000000-0000-4000-8000-000000000002",
            "World B",
            vec![CardType::Enchantment],
        );
        world_b.world = true;
        let catalog = fixture_catalog_v6(vec![world_a.clone(), world_b.clone()]).unwrap();

        let cards = vec![
            FixtureCard {
                definition: world_a.id.clone(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: world_b.id.clone(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ];
        let mut state = make_state(&catalog, 2, cards);
        let refs: Vec<ObjectRef> = state.battlefield().map(Card::reference).collect();
        let (first, second) = (refs[0], refs[1]);

        // Newer timestamp survives; older goes to graveyard.
        state.object_mut(first).unwrap().timestamp = 1;
        state.object_mut(second).unwrap().timestamp = 2;
        let apnap = apnap_order(&state);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.graveyard, BTreeSet::from([first]));

        // Exact timestamp tie puts both World permanents into their graveyards.
        state.object_mut(second).unwrap().timestamp = 1;
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.graveyard, BTreeSet::from([first, second]));

        // Phased-out World is ignored, leaving the active World stable.
        state.object_mut(second).unwrap().phased_out = true;
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.is_stable());
    }

    #[test]
    fn legend_planeswalker_battle_counter_annihilation_and_commander_damage_sbas() {
        let mut legend_a = card_def(
            "60000000-0000-4000-8000-000000000003",
            "Hero",
            vec![CardType::Creature],
        );
        legend_a.legendary = true;
        legend_a.power = Some(3);
        legend_a.toughness = Some(3);

        let mut pw = card_def(
            "60000000-0000-4000-8000-000000000004",
            "Walker",
            vec![CardType::Planeswalker],
        );
        pw.legendary = true;
        pw.abilities.push(AbilityDefinition {
            id: format!("{}:entry:loyalty", pw.id),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Loyalty,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Planeswalker),
                },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        });

        let mut battle = card_def(
            "60000000-0000-4000-8000-000000000005",
            "Siege",
            vec![CardType::Battle],
        );
        battle.abilities.push(AbilityDefinition {
            id: format!("{}:entry:defense", battle.id),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Battle),
                },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        });

        let catalog =
            fixture_catalog_v6(vec![legend_a.clone(), pw.clone(), battle.clone()]).unwrap();
        let fixture_row = |definition: &str, owner: SeatId, zone: Zone, commander: bool| {
            FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander,
            }
        };
        let mut state = make_state(
            &catalog,
            3,
            vec![
                fixture_row(&legend_a.id, SeatId(0), Zone::Battlefield, true),
                fixture_row(&legend_a.id, SeatId(0), Zone::Battlefield, false),
                fixture_row(&pw.id, SeatId(0), Zone::Battlefield, false),
                fixture_row(&battle.id, SeatId(0), Zone::Battlefield, false),
            ],
        );
        let refs: Vec<ObjectRef> = state.battlefield().map(Card::reference).collect();
        let (cmd, legend_dup, pw_ref, battle_ref) = (refs[0], refs[1], refs[2], refs[3]);
        let designation = state.object(cmd).unwrap().commander.unwrap();

        // Opposing +1/+1 and -1/-1 counters annihilate to their minimum count.
        state.add_counters(cmd, "+1/+1", 3).unwrap();
        state.add_counters(cmd, "-1/-1", 2).unwrap();

        // Planeswalker with 0 loyalty goes to graveyard.
        state
            .object_mut(pw_ref)
            .unwrap()
            .counters
            .insert("loyalty".into(), 0);

        // Battle with 0 defense and a triggered ability on the stack stays alive
        // and prompts for protector reassignment (CR 704.5v/w).
        state
            .object_mut(battle_ref)
            .unwrap()
            .counters
            .insert("defense".into(), 0);
        state.scheduler.stack.push(StackEntry {
            id: StackId(1),
            trigger_context: events::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::TriggeredAbility,
                source: Some(battle_ref),
                program: ProgramRef {
                    card: battle.id.clone(),
                    ability: None,
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });

        // Simultaneous multiplayer elimination: seat 1 at 21 commander damage,
        // seat 2 at 0 life and 10 poison counters (CR 704.5a/c/u).
        state.commander_damage(SeatId(1), designation, 21).unwrap();
        state.player_mut(SeatId(2)).unwrap().life = 0;
        state.player_mut(SeatId(2)).unwrap().poison = 10;

        let apnap = apnap_order(&state);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.defeated, vec![SeatId(1), SeatId(2)]);
        assert!(basis.graveyard.contains(&pw_ref));
        assert!(!basis.graveyard.contains(&battle_ref));
        assert_eq!(basis.opposed_counters, vec![(cmd, 2)]);
        assert!(basis.choices.iter().any(|choice| matches!(
            choice,
            SbaChoice::Legend { controller, candidates }
                if *controller == SeatId(0) && *candidates == vec![cmd, legend_dup]
        )));
        assert!(basis.choices.iter().any(|choice| matches!(
            choice,
            SbaChoice::BattleProtector { controller, object, .. }
                if *controller == SeatId(0) && *object == battle_ref
        )));

        // Legend rule choice resumption validates prefix and sends non-kept legend to graveyard.
        let legend_choice = basis
            .choices
            .iter()
            .find(|choice| matches!(choice, SbaChoice::Legend { .. }))
            .unwrap()
            .clone();
        assert!(legend_choice.accepts(&SbaSelection::KeepLegend { object: cmd }));
        assert!(!legend_choice.accepts(&SbaSelection::KeepLegend { object: pw_ref }));
        let accepted: Vec<SbaSelection> = basis
            .choices
            .iter()
            .map(|choice| match choice {
                SbaChoice::Legend { .. } => SbaSelection::KeepLegend { object: cmd },
                SbaChoice::BattleProtector { options, .. } => SbaSelection::BattleProtector {
                    protector: options[0],
                },
                SbaChoice::Commander(_) => SbaSelection::CommanderZone {
                    move_to_command: false,
                },
            })
            .collect();
        let pass_inputs = inputs(&state, &basis, &accepted).unwrap();
        assert!(
            pass_inputs
                .proposals
                .iter()
                .any(|proposal| proposal.object == legend_dup && proposal.destination == Zone::Graveyard)
        );
        assert!(
            !pass_inputs
                .proposals
                .iter()
                .any(|proposal| proposal.object == cmd)
        );

        // Once the Battle's pending trigger leaves the stack, 0 defense sends it to graveyard.
        state.scheduler.stack.clear();
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&battle_ref));
    }

    #[test]
    fn saga_final_chapter_ignores_non_chapter_trigger_on_stack() {
        use crate::game::artifacts::Operation;

        let mut saga = card_def(
            "60000000-0000-4000-8000-000000000010",
            "Test Saga",
            vec![CardType::Enchantment],
        );
        saga.subtypes = vec!["Saga".into()];
        let chapter_ability_id = format!("{}:chapter:3", saga.id);
        let non_chapter_ability_id = format!("{}:non_chapter", saga.id);
        use crate::game::artifacts::TriggerEvent;
        saga.abilities.push(AbilityDefinition {
            id: chapter_ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 3 },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: vec![Operation::GainLife { amount: 1 }],
        });
        saga.abilities.push(AbilityDefinition {
            id: non_chapter_ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Constellation,
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: vec![Operation::GainLife { amount: 1 }],
        });

        let catalog = fixture_catalog_v6(vec![saga.clone()]).unwrap();
        let mut state = make_state(
            &catalog,
            2,
            vec![FixtureCard {
                definition: saga.id.clone(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        );
        let saga_ref = state.battlefield().next().unwrap().reference();
        state.set_saga_final_chapter(&catalog, saga_ref, 3).unwrap();
        state.add_counters(saga_ref, "lore", 3).unwrap();
        let apnap = apnap_order(&state);

        let push_trigger = |state: &mut State, stack_id: u64, ability_id: &str| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(stack_id),
                trigger_context: events::TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                counter_target_snapshot: None,
                is_copy: false,
                ward_payment: None,
                object: StackObject {
                    controller: SeatId(0),
                    kind: StackKind::TriggeredAbility,
                    source: Some(saga_ref),
                    program: ProgramRef {
                        card: saga.id.clone(),
                        ability: Some(ability_id.into()),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };

        // Pending chapter trigger keeps the Saga on the battlefield (CR 704.5s).
        push_trigger(&mut state, 1, &chapter_ability_id);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(!basis.graveyard.contains(&saga_ref));

        // Non-chapter triggered ability from the same Saga does NOT delay sacrifice.
        state.scheduler.stack.clear();
        push_trigger(&mut state, 2, &non_chapter_ability_id);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&saga_ref));

        // With no pending triggers, the Saga at final chapter is sacrificed.
        state.scheduler.stack.clear();
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&saga_ref));
    }

    #[test]
    fn mandatory_choice_checkpoint_encodes_simultaneous_object_actions_as_rows() {
        let first = ObjectRef {
            id: ObjectId(1),
            incarnation: 2,
        };
        let second = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let equipped = ObjectRef {
            id: ObjectId(3),
            incarnation: 9,
        };
        let choice = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![first, second],
        };
        let continuation = SbaContinuation {
            version: CONTINUATION_VERSION,
            basis: PassBasis {
                start_speed: Vec::new(),
                apnap: vec![SeatId(0), SeatId(1)],
                defeated: vec![],
                protected_draws: vec![],
                graveyard: BTreeSet::new(),
                destruction: BTreeSet::new(),
                detach: vec![(equipped, AttachmentTarget::Object(first))],
                opposed_counters: vec![(second, 1)],
                deathtouch: BTreeSet::new(),
                finished_dungeons: Vec::new(),
                cease: BTreeSet::new(),
                choices: vec![choice.clone()],
            },
            accepted: vec![],
            pending: choice,
        };
        let encoded = serde_json::to_vec(&continuation).unwrap();
        let restored: SbaContinuation = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(restored, continuation);
    }
}
