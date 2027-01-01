use crate::game::events::subscriptions::SubscriptionRuntime;
use super::execution::Work;
use super::turn::directed_from;
use super::types::{AfterChecks, PendingKind};
use super::turn;
use super::{
    SchedulerEvent, StackKind, active_player, apnap_order, invalid_state, live, record, stack,
};
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::combat;
use crate::game::events::{self, EventKind, InterveningCondition, Timing, TriggerSpec};
use crate::game::layers::{MatchContext, public_condition_holds};
use crate::game::sba::{self, SbaCommit, SbaProgress};
use crate::game::state::{GameResult, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub(super) fn check_priority(anchor: SeatId) -> Work {
    Work::Check(AfterChecks::Priority { anchor })
}

pub(super) fn check_resolution_priority(state: &State, terminal: events::EventId) -> Work {
    let anchor = active_player(state);
    if state.rules_profile().scheduler_modes().tracks_post_resolution_priority() {
        Work::Check(AfterChecks::ResolutionPriority { anchor, terminal })
    } else {
        check_priority(anchor)
    }
}

pub fn priority_concession_resume_from(state: &State) -> Option<SeatId> {
    let pending = state.scheduler.pending.as_ref()?;
    match pending.kind.after_checks()? {
        AfterChecks::ConcessionPriority { departed, .. } => Some(*departed),
        _ => None,
    }
}

pub fn post_resolution_priority_seat(state: &State) -> Option<SeatId> {
    let pending = state.scheduler.pending.as_ref()?;
    match pending.kind.after_checks()? {
        AfterChecks::ResolutionPriority { anchor, .. } => Some(*anchor),
        _ => None,
    }
}

pub(super) fn validate_priority_fence(state: &State, resume: &AfterChecks) -> Result<(), Error> {
    let modes = state.rules_profile().scheduler_modes();
    let (event, valid) = match *resume {
        AfterChecks::ConcessionPriority { departed, departure } => {
            state.player(departed)?;
            (departure, modes.stabilizes_priority_concessions() && !live(state, departed)
                && matches!(events::event_at(state, departure).map(|event| &event.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }))
                        if departed == *seat))
        }
        AfterChecks::ResolutionPriority { anchor, terminal } => {
            let committed = match events::event_at(state, terminal).map(|event| &event.kind) {
                    Some(EventKind::Scheduler(
                        SchedulerEvent::StackResolved { .. }
                        | SchedulerEvent::StackFizzled { .. }
                        | SchedulerEvent::StackTriggerConditionFailed { .. }
                    )) => true,
                    Some(EventKind::Combat(combat::CombatEvent::DamageCommitted { turn: sequence, .. })) => {
                        *sequence == turn(state).number
                            && combat::damage_stage_facts(state).is_some_and(|facts| facts.receipt == Some(terminal))
                    }
                    _ => false,
            };
            (terminal, modes.tracks_post_resolution_priority()
                && active_player(state) == anchor && committed)
        }
        _ => return Ok(()),
    };
    if !valid || !events::event_time(state, event).is_some_and(|time| {
        time.turn_sequence == turn(state).number
            && time.step_occurrence == state.scheduler.step_occurrence
    }) {
        return Err(invalid_state("Saved priority fence differs from its exact committed boundary"));
    }
    Ok(())
}

pub(super) fn settle(
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
) -> Result<Work, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.settle");
    combat::reconcile_after_departure(catalog, state)?;
    state.reconcile_soulbond(catalog)?;
    match crate::game::effects::linked_exile::reconcile_linked_exile_departures(
        catalog, state, None,
    )? {
        crate::game::effects::linked_exile::LinkedReturnOutcome::None
        | crate::game::effects::linked_exile::LinkedReturnOutcome::Returned(_) => {}
        crate::game::effects::linked_exile::LinkedReturnOutcome::Awaiting { .. } => {
            return Err(invalid_state(
                "linked exile departure return requires an awaiting choice before PendingKind::LinkedExileReturn exists",
            ));
        }
    }
    match crate::game::effects::earthbend::reconcile_earthbend_returns(
        catalog, state, None,
    )? {
        crate::game::effects::earthbend::EarthbendReturnOutcome::None
        | crate::game::effects::earthbend::EarthbendReturnOutcome::Returned(_) => {}
        crate::game::effects::earthbend::EarthbendReturnOutcome::Awaiting { .. } => {
            return Err(invalid_state(
                "earthbend return requires an awaiting choice before PendingKind::EarthbendReturn exists",
            ));
        }
    }
    crate::game::effects::designations::reconcile_static_ascend(catalog, state)?;
    let progress = sba::prepare(catalog, state, &apnap_order(state))?;
    continue_sba(catalog, state, resume, progress)
}

pub(super) fn continue_sba(
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
    progress: SbaProgress,
) -> Result<Work, Error> {
    match progress {
        SbaProgress::Stable => {
            check_state_triggers(catalog, state)?;
            Ok(Work::PlaceWaiting {
                resume,
                recheck: false,
            })
        }
        SbaProgress::Awaiting(continuation) => {
            let actor = sba::choice(&continuation).actor();
            Ok(Work::Issue(
                actor,
                PendingKind::StateBased {
                    continuation,
                    resume,
                },
            ))
        }
        SbaProgress::AwaitingDestruction(continuation) => Ok(Work::Issue(
            sba::destruction_choice(&continuation).actor,
            PendingKind::StateBasedDestruction {
                continuation,
                resume,
            },
        )),
        SbaProgress::Ready(plan) => {
            let committed = sba::commit(catalog, state, plan)?;
            after_commit(catalog, state, resume, committed)
        }
    }
}

pub(super) fn after_commit(
    catalog: &Catalog,
    state: &mut State,
    mut resume: AfterChecks,
    committed: SbaCommit,
) -> Result<Work, Error> {
    // A commander owner may decline. Merely waiting for the answer or
    // retiring its eligibility marker isn't a performed state-based action.
    if committed.performed || !committed.defeated.is_empty() {
        require_cleanup_priority(&mut resume);
    }
    if !committed.defeated.is_empty() && eliminate(catalog, state, &committed.defeated)? {
        return Ok(Work::Done);
    }
    if committed.state_changed || committed.performed || !committed.defeated.is_empty() {
        Ok(Work::Check(resume))
    } else {
        check_state_triggers(catalog, state)?;
        Ok(Work::PlaceWaiting {
            resume,
            recheck: false,
        })
    }
}

/// Returns whether a state-triggered instance for `(source, ability_id)` is
/// currently waiting to be placed or already on the stack (CR 603.8).
fn state_trigger_pending(state: &State, source: ObjectRef, ability_id: &str) -> bool {
    state.scheduler.stack.iter().any(|entry| {
        entry.object.source == Some(source)
            && entry.object.program.ability.as_deref() == Some(ability_id)
    }) || events::waiting_triggers_for_source(state, source)
        .iter()
        .any(|trigger| trigger.ability == ability_id)
}

/// Evaluates CR 603.8 `Timing::StateCondition` abilities on live battlefield
/// permanents at the rules checkpoint (after SBAs stabilize). Inhibits
/// duplicate enqueues while an instance from the same `(source, ability)` is
/// still waiting or on the stack; allows re-triggering once it leaves.
pub(super) fn check_state_triggers(catalog: &Catalog, state: &mut State) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(cause) = events::last_event_id(state) else {
        return Ok(false);
    };
    let mut to_enqueue: Vec<TriggerSpec> = Vec::new();
    for seat in apnap_order(state) {
        for obj_id in state.objects_in(seat, Zone::Battlefield) {
            let Some(card) = state.card(*obj_id) else {
                continue;
            };
            if card.phased_out {
                continue;
            }
            let source = card.reference();
            let controller = card.controller;
            let Some(def) = catalog.card(&card.definition) else {
                continue;
            };
            let ctx = MatchContext {
                controller,
                source: Some(source),
            };
            for ability in &def.abilities {
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                if state_trigger_pending(state, source, &ability.id) {
                    continue;
                }
                let mut matched = false;
                for sub in event.subscriptions() {
                    if !sub.state_condition_holds(state, catalog, ctx)? {
                        continue;
                    }
                    if let Some(inter) = &sub.intervening {
                        match inter {
                            InterveningCondition::Public { condition: inter_cond } => {
                                if !public_condition_holds(state, catalog, inter_cond, ctx, None)? {
                                    continue;
                                }
                            }
                            _ => continue,
                        }
                    }
                    matched = true;
                    break;
                }
                if matched {
                    to_enqueue.push(TriggerSpec {
                        source: Some(source),
                        controller,
                        card: def.id.clone(),
                        ability: ability.id.clone(),
                    });
                }
            }
        }
    }
    let mut queued = false;
    for spec in to_enqueue {
        queued |= events::enqueue_state_trigger(state, spec, cause)?;
    }
    Ok(queued)
}

pub(super) fn require_cleanup_priority(resume: &mut AfterChecks) {
    if let AfterChecks::Cleanup { force_priority } = resume {
        *force_priority = true;
    }
}

pub(super) fn finish_checks(state: &mut State, resume: AfterChecks) -> Result<Work, Error> {
    let retained = matches!(resume, AfterChecks::RetainedPriority { .. });
    let anchor = match resume {
        AfterChecks::Priority { anchor }
        | AfterChecks::RetainedPriority { anchor }
        | AfterChecks::ResolutionPriority { anchor, .. } => anchor,
        AfterChecks::ConcessionPriority { departed, .. } => departed,
        AfterChecks::Cleanup {
            force_priority: false,
        } if stack(state).is_empty() => {
            return Ok(Work::BeginTurn { fixture: false });
        }
        AfterChecks::Cleanup { .. } => active_player(state),
    };
    let holder = directed_from(state, anchor, true)
        .into_iter()
        .next()
        .ok_or_else(|| invalid_state("No live pilot can receive priority"))?;
    if !retained {
        super::policies::note_new_round(state)?;
    }
    state.scheduler.turn.priority = Some(holder);
    Ok(Work::Priority(holder))
}

pub(super) fn retire_priority(state: &mut State) {
    state.scheduler.turn.priority = None;
    state.scheduler.passes.clear();
}

fn retain_live_stack(
    state: &State,
    mut prior_stack: Vec<super::StackEntry>,
) -> Vec<super::StackEntry> {
    // Rule abilities can retain a departed source while their controller lives.
    // A spell on the stack also needs its physical object to remain.
    prior_stack.retain(|entry| {
        live(state, entry.object.controller)
            && (entry.object.kind != StackKind::Spell
                || entry.object.source.is_some_and(|source| {
                    state
                        .object(source)
                        .is_ok_and(|card| card.zone == Zone::Stack)
                }))
    });
    prior_stack
}

pub(super) fn eliminate(
    catalog: &Catalog,
    state: &mut State,
    seats: &[SeatId],
) -> Result<bool, Error> {
    eliminate_caused(catalog, state, seats, None)
}

pub(super) fn eliminate_caused(
    catalog: &Catalog,
    state: &mut State,
    seats: &[SeatId],
    cause: Option<events::EventId>,
) -> Result<bool, Error> {
    let artifact_counts = crate::game::effects::damage_recipient_tokens::capture_departing_artifacts(
        state, catalog, seats,
    )?;
    let departures = events::capture_elimination_departures(state, catalog, seats)?;
    events::reveal_foretold_cards(state, Some(seats))?;
    crate::game::actions::disguise::reveal_current(state, Some(seats))?;
    let active_before = super::active_player(state);
    let actual = state.eliminate_many(seats)?;
    if let Some(previous) = state.designations.monarch() {
        if seats.contains(&previous) {
            let next = apnap_order(state).first().copied();
            let change =
                crate::game::effects::designations::DesignationChange::new(Some(previous), next);
            state.designations.apply(change)?;
            // CR 724.4: monarch changed from `previous` to `next` on elimination;
            // no SchedulerEvent::MonarchChanged variant exists in types.rs yet.
        }
    }
    combat::reconcile_after_departure(catalog, state)?;
    let prior_stack = std::mem::take(&mut state.scheduler.stack);
    state.scheduler.stack = retain_live_stack(state, prior_stack);
    retire_priority(state);
    let mut eliminated = Vec::with_capacity(seats.len());
    for seat in seats {
        super::policies::retire_native_yield(state, *seat);
        let _ = turn::retire_scheduled_cleanups_on_elimination(
            &mut state.scheduler.end_cleanups,
            *seat,
        );
        let kind = EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: *seat });
        let event = match cause {
            Some(parent) => events::emit_caused(state, parent, kind)?,
            None => events::emit(state, kind)?,
        };
        eliminated.push((*seat, event));
        if let Some(count) = artifact_counts.get(seat) {
            events::emit_caused(state, event, EventKind::DepartedPlayerArtifactCount {
                seat: *seat, count: *count,
            })?;
        }
        if catalog.schema_version() >= 6 {
            super::departed_turns::retire_on_elimination(state, *seat, event)?;
        }
    }
    events::publish_elimination_departures(state, departures, &actual, &eliminated)?;
    if let Some(holder) = state.initiative()
        && let Some((_, event)) = eliminated.iter().find(|(seat, _)| *seat == holder)
    {
        let next = super::turn::directed_from(state, active_before, true).first().copied();
        events::initiative::departed(state, catalog, *event, active_before, next)?;
    }
    let result = match apnap_order(state).as_slice() {
        [] => GameResult::Draw,
        [winner] => GameResult::Winner(*winner),
        _ => return Ok(false),
    };
    state.set_result(result);
    events::reveal_foretold_cards(state, None)?;
    crate::game::actions::disguise::reveal_current(state, None)?;
    for seat in apnap_order(state) {
        super::policies::retire_native_yield(state, seat);
    }
    record(state, SchedulerEvent::GameEnded { result })?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_with_tokens,
    };
    use crate::game::events::TriggerContext;
    use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};

    fn spell_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Spell".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn stack_entry(
        id: u64,
        controller: SeatId,
        kind: StackKind,
        source: Option<crate::game::state::ObjectRef>,
        card: &str,
    ) -> StackEntry {
        StackEntry {
            id: StackId(id),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: card.into(),
                    ability: None,
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn mid_stack_elimination_retains_living_items_and_drops_departed_spells() {
        let def_id = "40000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_with_tokens(vec![spell_def(def_id)], vec![]).unwrap();
        let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
        let card = |owner| FixtureCard {
            definition: def_id.into(),
            owner,
            controller: owner,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "elim-stack".into(),
                seed: 3,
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
                    FixturePlayer {
                        label: "C".into(),
                        life: 40,
                    },
                ],
                cards: vec![card(a), card(b), card(c)],
            },
        )
        .unwrap();
        let a_hand = state.card(state.objects_in(a, Zone::Hand)[0]).unwrap().reference();
        let b_hand = state.card(state.objects_in(b, Zone::Hand)[0]).unwrap().reference();
        let c_hand = state.card(state.objects_in(c, Zone::Hand)[0]).unwrap().reference();
        let a_spell = state.move_object(a_hand, Zone::Stack, Some(a)).unwrap();
        let b_spell = state.move_object(b_hand, Zone::Stack, Some(b)).unwrap();
        let c_grave = state.move_object(c_hand, Zone::Graveyard, Some(c)).unwrap();

        state.eliminate_many(&[b]).unwrap();
        let entries = vec![
            stack_entry(1, a, StackKind::Spell, Some(a_spell), def_id),
            stack_entry(2, b, StackKind::Spell, Some(b_spell), def_id),
            stack_entry(3, b, StackKind::TriggeredAbility, None, def_id),
            stack_entry(4, c, StackKind::Spell, Some(c_grave), def_id),
            stack_entry(5, c, StackKind::TriggeredAbility, None, def_id),
        ];
        let retained = retain_live_stack(&state, entries);
        let ids: Vec<_> = retained.into_iter().map(|entry| entry.id).collect();
        assert_eq!(ids, vec![StackId(1), StackId(5)]);
    }
}
