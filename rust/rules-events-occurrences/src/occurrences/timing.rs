use super::*;

pub fn publish_day_night_observers(
    host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, event: EventId,
) -> Result<(), EventError> {
    if !matches!(crate::events::event_at(state, event).map(|row| &row.kind),
        Some(EventKind::DayNightChanged { previous: Some(previous), current }) if previous != current)
    {
        return Err(EventError::Invalid("day/night trigger requires an actual toggle"));
    }
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield],
        |subscription, _| Ok(matches!(subscription.timing, crate::events::Timing::DayNightChanged)
            .then_some(TriggerContext::DayNightChanged { event })))
}

pub fn publish_timing_subscribers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &crate::events::Subscription,
        Observer,
    ) -> Result<Option<TriggerContext>, EventError>,
) -> Result<(), EventError> {
    publish_timing_subscribers_with_read(host, 
        state,
        catalog,
        event,
        zones,
        |_, _, subscription, observer| resolve(subscription, observer),
    )
}

pub fn publish_timing_subscribers_with_read<Contexts: IntoIterator<Item = TriggerContext>>(
    host: &dyn EventOccurrencesHost,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &State,
        &crate::game::layers::CharacteristicRead<'_>,
        &crate::events::Subscription,
        Observer,
    ) -> Result<Contexts, EventError>,
) -> Result<(), EventError> {
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for seat in state.live_seats() {
            for &zone in zones {
                for &id in state.objects_in(seat, zone) {
                    let card = state
                        .card(id)
                        .ok_or(EventError::Invalid("timing roster has a stale member"))?;
                    let printed = observer_programs(state, &read, catalog, card, zone)?;
                    let granted = if zone == Zone::Battlefield {
                        active_granted_trigger_programs(&read, catalog, card)?
                    } else {
                        Vec::new()
                    };
                    if printed.is_none() && granted.is_empty() {
                        continue;
                    }
                    let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
                    let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
                    let observer = Observer {
                        source: card.reference(),
                        owner: card.owner,
                        controller: card.controller,
                        zone,
                    };
                    for (ability, is_granted) in printed_programs
                        .iter()
                        .map(|ability| (ability, false))
                        .chain(granted.iter().map(|ability| (ability, true)))
                    {
                        let AbilityKind::Triggered {
                            event: trigger_event,
                        } = &ability.kind
                        else {
                            continue;
                        };
                        // Class children must be active at discovery, before
                        // testing subscriptions or consuming turn limits.
                        if !is_granted && zone == Zone::Battlefield
                            && let Some((definition, _)) = printed
                            && !host.component_ability_active(
                                state,
                                card, definition, &ability.id,
                            )
                        {
                            continue;
                        }
                        if matches!(ability.instructions.as_slice(), [
                            crate::game::artifacts::Operation::OfferManaForOpponentsIslands
                        ]) && host.mana_added_by_ability_this_turn(
                            state, observer.controller, observer.source, &ability.id,
                        )? {
                            continue;
                        }
                        for subscription in trigger_event.subscriptions() {
                            let mut contexts = resolve(state, &read, subscription, observer)?
                                .into_iter().peekable();
                            if contexts.peek().is_none() {
                                continue;
                            }
                            if !condition_holds(host, 
                                state,
                                catalog,
                                subscription,
                                observer.controller,
                                Some(observer.source),
                            )? {
                                continue;
                            }
                            let spec_card = if is_granted {
                                card.definition.clone()
                            } else {
                                printed_card_id
                                    .unwrap_or(card.definition.as_str())
                                    .to_string()
                            };
                            let granted_body =
                                is_granted.then(|| pack_granted_trigger_body(ability));
                            let spec = TriggerSpec {
                                source: Some(observer.source),
                                controller: observer.controller,
                                card: spec_card,
                                ability: ability.id.clone(),
                            };
                            let damage = damage_source_for_object(host, state, catalog, observer.source)?;
                            pending.extend(contexts.map(|context| (
                                spec.clone(), context, damage, observer,
                                subscription.limit, granted_body.clone(),
                            )));
                            break;
                        }
                    }
                }
            }
        }
    }
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, observer, limit, granted_body) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage, limit.is_none(), granted_body));
        }
    }
    enqueue_granted_discoveries_with_multipliers(host, state, catalog, event, admitted)
}

/// Use only after the scheduler accepts the actual boundary, including any
/// skip/extra-step rules. Ordinary and delayed abilities reach the same queue.
pub fn publish_step(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    number: u64,
    active: SeatId,
    step: Step,
) -> Result<EventId, EventError> {
    if turn(state).number != number || turn(state).step != step || active_player(state) != active {
        return Err(EventError::Invalid(
            "step event does not match the actual boundary",
        ));
    }
    let event = emit(
        state,
        EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }),
    )?;
    if step == Step::Untap && crate::events::has_event_time(state) && state.player(active)?.in_game {
        commit_untap_phasing(host, state, catalog, event)?;
    }
    let records_upkeep = catalog.schema_version() >= 5
        && step == Step::Upkeep
        && state.player(active)?.in_game
        && state.rules_profile().state_modes().control_history.records_acquisition_timestamps();
    if records_upkeep {
        crate::events::turn_occurrences::record_upkeep(host, state, catalog, active, event)?;
    }
    host.initiative_publish_upkeep(state, catalog, active, step, event)?;
    let echo_eligible = if records_upkeep {
        crate::events::turn_occurrences::echo_upkeep_eligible(state, event, active).to_vec()
    } else {
        Vec::new()
    };
    let step_zones: &[Zone] = if catalog.schema_version() >= 6 {
        &[Zone::Battlefield, Zone::Graveyard, Zone::Command]
    } else {
        &[Zone::Battlefield, Zone::Graveyard]
    };
    let allow_attached_step = catalog.schema_version() >= 6;
    publish_timing_subscribers_with_read(host, 
        state,
        catalog,
        event,
        step_zones,
        |state, read, subscription, observer| {
            if subscription.timing == crate::events::Timing::Echo {
                return Ok((observer.zone == Zone::Battlefield
                    && observer.controller == active
                    && echo_eligible.contains(&observer.source))
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }));
            }
            Ok(
                step_matches_in_state(host, 
                    state,
                    read,
                    allow_attached_step,
                    subscription,
                    observer,
                    event,
                    number,
                    active,
                    step,
                )?
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }),
            )
        },
    )?;
    if step == Step::Upkeep {
        for (source, _) in host.suspend_upkeep_candidates(state, active) {
            enqueue_suspend(host, state, catalog, source, event, TriggerContext::ActualStep {
                event, turn: number, source_owner: active,
            })?;
        }
    }
    if crate::events::has_event_time(state) {
        host.advance_delays_at(state, event)?;
        return Ok(event);
    }
    match step {
        Step::Upkeep => host.advance_delays(
            state,
            crate::events::DelayClock::Upkeep {
                turn: number,
                active,
            },
        )?,
        Step::EndCombat => {
            host.advance_delays(state, crate::events::DelayClock::EndOfCombat { turn: number })?
        }
        Step::End => host.advance_delays(state, crate::events::DelayClock::EndStep { turn: number })?,
        _ => {}
    }
    Ok(event)
}

/// Publish one actual goad designation from the current effect resolver.
pub fn commit_goad(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<Option<EventId>, EventError> {
    use crate::game::artifacts::CardType;
    use crate::game::state::GoadDesignation;

    let goader = entry.object.controller;
    let cause = host.effect_cause(entry)
        .filter(|&cause| crate::events::event_at(state, cause).is_some())
        .ok_or(EventError::Invalid("goad requires its originally announced effect"))?;
    if !crate::events::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
        || !host.current_characteristics(state, catalog, permanent).map_err(facts_error)?
            .is_some_and(|facts| facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))
    {
        return Err(EventError::Invalid("goad requires a resolving effect and current creature"));
    }
    let Some(expiry) = host.prepare_goad_designation(state, permanent, goader, rest_of_game)? else {
        return Ok(None);
    };
    let created = emit_caused(state, cause, EventKind::PermanentGoaded { permanent, goader, expiry })?;
    host.commit_goad_designation(state, permanent, GoadDesignation { goader, expiry, created })?;
    Ok(Some(created))
}

/// Commit the exact current untap plan before any actual untapping.
pub fn commit_untap_phasing(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    boundary: EventId,
) -> Result<(), EventError> {
    let active = active_player(state);
    if catalog.schema_version() < 6
        || !matches!(event_kind(state, boundary),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active: owner, step: Step::Untap }))
                if *owner == active)
        || crate::events::event_time(state, boundary) != Some(crate::events::EventTimeStamp::capture(state))
        || !crate::events::events_after(state, boundary).is_empty()
    {
        return Err(EventError::Invalid("phasing requires the current untap boundary"));
    }

    let updates = host.plan_untap_phasing(state, catalog, active)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(());
    }
    next_event_id(state, "event ID exhausted")?;
    let phased_in = updates.iter().filter(|row| row.after.is_none()).map(|row| row.object).collect();
    let phased_out: Vec<_> = updates.iter().filter(|row| row.after.is_some()).map(|row| row.object).collect();
    let enlisted_power = host.phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = host.phasing_attached_damage_sources(state, catalog, &phased_out)?;
    host.apply_phase_status_updates(state, &updates)?;
    emit_caused(state, boundary, EventKind::PermanentPhased {
        active, phased_in, phased_out, enlisted_power, attached_damage_sources,
    })?;
    Ok(())
}

/// Release the cohorts linked to sources that actually left the battlefield.
pub fn commit_departure_phase_returns(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    arrivals: &[crate::events::ZoneArrival],
) -> Result<(), EventError> {
    let mut updates = Vec::new();
    let mut events = Vec::new();
    for arrival in arrivals.iter().filter(|arrival|
        arrival.departure.origin == Zone::Battlefield && arrival.destination != Zone::Battlefield)
    {
        let released = host.plan_departure_phase_in(state, &[arrival.previous])
            .map_err(EventError::Dependency)?;
        if !released.is_empty() {
            let mut phased_in: Vec<_> = released.iter().map(|row| row.object).collect();
            phased_in.sort_unstable();
            events.push((arrival.event, arrival.departure.controller, phased_in));
            updates.extend(released);
        }
    }
    if events.is_empty() {
        return Ok(());
    }
    if !crate::events::has_event_time(state) {
        return Err(EventError::Invalid("phase hold returns require their exact event time"));
    }
    crate::events::history::reserve_event_ids(state, events.len(), "phase release event ID exhausted")?;
    host.apply_phase_status_updates(state, &updates)?;
    for (cause, controller, phased_in) in events {
        emit_caused(state, cause, EventKind::PermanentPhased {
            active: controller,
            phased_in,
            phased_out: Vec::new(),
            enlisted_power: Vec::new(),
            attached_damage_sources: Vec::new(),
        })?;
    }
    Ok(())
}

/// Publish one effect-driven phase-out (CR 702.26) from the current effect resolver.
pub fn commit_effect_phase_out(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    roots: &[ObjectRef],
    requested: crate::game::layers::PhaseReturn,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6
        || !crate::events::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
    {
        return Err(EventError::Invalid(
            "effect phase-out requires a resolving v6 effect with event time",
        ));
    }
    let cause = host.effect_cause(entry)
        .or_else(|| host.copied_phase_trigger_event(state, entry))
        .or_else(|| host.equipped_phasing_activation(state, entry).map(|(event, _)| event.id))
        .or(entry.public_announcement)
        .filter(|&id| crate::events::event_at(state, id).is_some())
        .ok_or(EventError::Invalid(
            "effect phase-out requires its originally announced effect",
        ))?;
    let updates = host.plan_phase_out(state, roots, requested)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(None);
    }
    if !updates.iter().all(|row| row.after.is_some()) {
        return Err(EventError::Invalid(
            "effect phase-out plan may only phase permanents out",
        ));
    }
    let mut phased_out: Vec<ObjectRef> = updates.iter().map(|row| row.object).collect();
    phased_out.sort();
    phased_out.dedup();
    next_event_id(state, "event ID exhausted")?;
    let enlisted_power = host.phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = host.phasing_attached_damage_sources(state, catalog, &phased_out)?;
    host.apply_phase_status_updates(state, &updates)?;
    let id = emit_caused(
        state,
        cause,
        EventKind::PermanentPhased {
            active: entry.object.controller,
            phased_in: Vec::new(),
            phased_out,
            enlisted_power,
            attached_damage_sources,
        },
    )?;
    Ok(Some(id))
}

/// Public "draw" never discloses the drawn card. Opening draws and mulligans
/// are recorded without in-game ordinal or associated trigger publication.
pub fn publish_committed_draw(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: crate::events::DrawMode,
) -> Result<EventId, EventError> {
    publish_committed_draw_with_cause(host, state, catalog, seat, mode, None)
}

pub fn publish_committed_draw_with_cause(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: crate::events::DrawMode,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("draw recipient is not live"));
    }
    let actual = turn(state);
    let number = actual.number;
    let own_step = actual.step == Step::Draw && active_player(state) == seat;
    if crate::events::has_event_time(state) {
        host.validate_draw_arrival(state, seat, cause)?;
    }
    let facts = if mode == crate::events::DrawMode::DuringPlay {
        Some(state.events.draws.advance(seat, number, own_step)?)
    } else {
        None
    };
    let kind = EventKind::CardDrawn { seat, facts };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
    if let Some(facts) = facts {
        let zones: &[Zone] = if catalog.schema_version() >= 6 {
            &[Zone::Battlefield, Zone::Graveyard]
        } else {
            &[Zone::Battlefield]
        };
        publish_timing_subscribers_with_read(host, 
            state, catalog, event, zones,
            |state, _, subscription, observer| {
                let matched = match subscription.timing {
                    crate::events::Timing::AttachedPlayerDraw | crate::events::Timing::AttachedOpponentDraw => {
                        observer.zone == Zone::Battlefield
                            && subscription.source.zone() == observer.zone
                            && (subscription.timing != crate::events::Timing::AttachedOpponentDraw
                                || seat != observer.controller)
                            && state.object(observer.source).is_ok_and(|source|
                                source.attached_to == Some(AttachmentTarget::Player(seat)))
                    }
                    crate::events::Timing::ActivePlayerSecondDraw => observer.zone == Zone::Battlefield
                        && facts.ordinal == 2 && event_active_player(state, event) == Some(seat),
                    crate::events::Timing::OpponentDrawExceptFirstDrawStep => catalog.schema_version() >= 6
                        && observer.zone == Zone::Battlefield && seat != observer.controller
                        && host.is_draw_beyond_first_own_step(state, seat, event),
                    crate::events::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                        && observer.zone == Zone::Battlefield && seat != observer.controller
                        && event_active_player(state, event).is_some_and(|active| active != seat),
                    _ => host.matches_draw(subscription, observer, seat, facts),
                };
                Ok(matched.then_some(TriggerContext::Draw { event }))
            },
        )?;
    }
    Ok(event)
}

pub(super) fn condition_holds(
    host: &dyn EventOccurrencesHost,
    state: &State,
    catalog: &Catalog,
    subscription: &crate::events::Subscription,
    controller: SeatId,
    source: Option<ObjectRef>,
) -> Result<bool, EventError> {
    match &subscription.intervening {
        Some(condition) => condition.holds(host, state, catalog, MatchContext { controller, source }),
        None => Ok(true),
    }
}

/// Check a represented intervening-if against current state at the actual
/// resolution boundary; use the original controller and source binding.
pub fn intervening_condition_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<bool, EventError> {
    let Some(key) = entry.object.program.ability.as_deref() else {
        return Ok(true);
    };
    let ability = catalog
        .ability(key)
        .or_else(|| host.granted_definition(catalog, entry))
        .ok_or(EventError::Invalid("resolving trigger ability is absent"))?;
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Ok(true);
    };
    let subscription = match event {
        TriggerEvent::SelfSpellCastAfterPriorCast => {
            let TriggerContext::Cast { spell, caster } = entry.trigger_context else { return Ok(false) };
            let Some(receipt) = entry.trigger_occurrence else { return Ok(false) };
            return Ok(entry.object.source == Some(spell) && entry.object.controller == caster
                && crate::events::event_time(state, receipt.cause).is_some_and(|time| time.turn_sequence == state.turn_sequence())
                && self_cast_after_prior_cast(state, receipt.cause, spell, caster));
        }
        TriggerEvent::Subscription(subscription) => subscription,
        TriggerEvent::Subscriptions(subscriptions) => {
            if subscriptions
                .iter()
                .all(|sub| sub.intervening.is_none() && sub.timing != crate::events::Timing::Echo)
            {
                return Ok(true);
            }
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            let Some(receipt) = entry.trigger_occurrence else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger lacks its exact trigger occurrence",
                ));
            };
            let Some(occurrence) =
                bound_occurrence(host, state, catalog, receipt.cause, entry.trigger_context)?
            else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger lacks its bound occurrence",
                ));
            };
            let Some(matched) = occurrence.matching_subscription(host, 
                Some(state),
                Some(catalog),
                event,
                source,
                entry.object.controller,
            )
            else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger does not match its originating occurrence",
                ));
            };
            matched
        }
        TriggerEvent::DamageDealtFiltered {
            intervening: Some(condition),
            ..
        }
        | TriggerEvent::DiesObserverFiltered {
            intervening: Some(condition),
            ..
        } => {
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            return condition.holds(
                host,
                state,
                catalog,
                MatchContext {
                    controller: entry.object.controller,
                    source: Some(source),
                },
            );
        }
        _ => return Ok(true),
    };
    if matches!(subscription.timing, Timing::Attack {
        subject: AttackSubject::SourceFirstAttackAtMostLife,
    }) {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
            else { return Ok(false) };
        if entry.object.source != Some(attacker) || !declared_member(state, declaration, member, attacker, recipient) {
            return Ok(false);
        }
        let Some(AttackRecipient::Player(defender)) =
            host.attack_recipient_for_declaration(state, declaration, attacker).map_err(facts_error)?
        else {
            return Ok(false);
        };
        let player = state.player(defender)?;
        return Ok(player.in_game && state.live_seats().all(|seat|
            state.player(seat).is_ok_and(|candidate| candidate.life <= player.life)));
    }
    // Solved text grants an ability while solved. Once that ability has
    // triggered, it resolves independently of the current source.
    if subscription.intervening == Some(crate::events::InterveningCondition::CaseSolved) {
        return Ok(true);
    }
    if is_grouped_life_attack(subscription) {
        let TriggerContext::Attack { recipient, .. } = entry.trigger_context
            else { return Err(EventError::Invalid("grouped attack lost its attacked seat")) };
        return opponent_has_more_life(state, entry.object.controller, recipient, false);
    }
    if tracks_defended_attack(ability) {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
        else { return Err(EventError::Invalid("defended attack lacks its declaration")) };
        if !declared_member(state, declaration, member, attacker, recipient) {
            return Err(EventError::Invalid("defended attack changed its declaration member"));
        }
        let decl = event_kind(state, declaration).and_then(attack_declaration)
            .ok_or(EventError::Invalid("defended attack lost its declaration"))?;
        let mut count = 0;
        for (index, row) in decl.members.iter().enumerate() {
            let context = TriggerContext::Attack {
                declaration,
                member: u32::try_from(index).map_err(|_| EventError::Invalid("attack member overflow"))?,
                attacker: row.facts.reference,
                recipient: row.recipient,
            };
            if attack_recipient_for_trigger(host, state, &context)?
                .is_some_and(|target| defends_player_or_walker(target, entry.object.controller))
            {
                count += 1;
            }
        }
        return Ok(count >= 2);
    }
    if matches!(subscription.timing, crate::events::Timing::SpellCast {
        increment_paid_mana_exceeds_source_size: true, ..
    }) {
        let (Some(source), Some(receipt), TriggerContext::Cast { spell, caster }) =
            (entry.object.source, entry.trigger_occurrence, entry.trigger_context)
        else {
            return Err(EventError::Invalid("Increment lacks its bound cast"));
        };
        let Some(EventKind::SpellCast { source: actual, seat, spent, facts: Some(facts), .. }) =
            event_kind_at(state, receipt.cause)
        else {
            return Err(EventError::Invalid("Increment lacks its committed payment"));
        };
        if *actual != spell || *seat != caster || caster != entry.object.controller
            || facts.reference != spell || facts.controller != caster
        {
            return Err(EventError::Invalid("Increment cast context differs from receipt"));
        }
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        return increment_holds(&read, source, *spent);
    }
    if subscription.timing == crate::events::Timing::Echo {
        return Ok(
            matches!(entry.trigger_context, TriggerContext::ActualStep { event, .. }
            if entry.object.source.is_some_and(|source| crate::events::turn_occurrences::echo_upkeep_condition_holds(
                state, event, entry.object.controller, source,
            ))),
        );
    }
    if let Some(guard @ (crate::events::InterveningCondition::EnteringOpponentHadOtherLand
        | crate::events::InterveningCondition::EnteringOpponentHasMoreLands)) = subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("land entry condition lacks its arrival"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("land entry condition changed its occurrence"));
        }
        return opponent_land_condition(host, state, catalog, guard, entry.object.controller, subject, event);
    }
    if let Some(crate::events::InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("other-land condition lacks its exact arrival"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("other-land condition changed its occurrence"));
        }
        return host.other_entered_land_subtype_count(
            state, catalog, entry.object.controller, subject, event, subtype, *minimum,
        );
    }
    if subscription.intervening == Some(crate::events::InterveningCondition::EntrantNameAbsent) {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry name check lacks its exact originating event"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("entry name check differs from its actual trigger occurrence"));
        }
        return host.entrant_name_absent(
            state, catalog, entry.object.controller, subject, event, true,
        );
    }
    if let Some(crate::events::InterveningCondition::EntryComparison { comparison }) = &subscription.intervening {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry comparison lacks its member"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("entry comparison changed the occurrence"));
        }
        let Some(source) = entry.object.source else { return Ok(false) };
        return entry_comparison_holds(host, state, catalog, *comparison, source, entry.object.controller, subject, event);
    }
    if subscription.intervening == Some(crate::events::InterveningCondition::EvolveEntrantLarger) {
        let Some(source) = entry.object.source else {
            return Ok(false);
        };
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "evolve check lacks its exact originating event",
            ));
        };
        if !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "evolve check differs from its actual trigger occurrence",
            ));
        }
        return evolve_entrant_larger_holds(host, state, catalog, source, subject);
    }
    if let Some(crate::events::InterveningCondition::SourceEntryCastPopulation { population }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry cast population lacks its originating arrival"));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid("entry cast population differs from the original trigger"));
        }
        return host.entry_cast_population_holds(state, catalog, entry.object.controller, subject, event, population, &|s, ctrl, subj, ev, orig, caster| source_entry_cast_holds(host, s, ctrl, subj, ev, orig, caster, None, false));
    }
    if let Some(crate::events::InterveningCondition::SourceEntryCast {
        origin,
        caster,
        spent_color,
        paid_treasure,
    }) = subscription.intervening.as_ref()
    {
        if entry.is_copy
            && crate::game::artifacts::Operation::is_cast_entry_graveyard_exchange(&ability.instructions)
        {
            let subject = entry.object.source.ok_or(EventError::Invalid("copied entry exchange lost its source"))?;
            let event = host.original_trigger_cause(state, entry)
                .map_err(|_| EventError::Invalid("copied entry exchange lost its original cast occurrence"))?;
            return Ok(source_entry_cast_holds(host, 
                state, entry.object.controller, subject, event, *origin, *caster, *spent_color, *paid_treasure,
            ));
        }
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "entry cast check lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "entry cast check differs from its actual trigger occurrence",
            ));
        }
        return Ok(source_entry_cast_holds(host, 
            state,
            entry.object.controller,
            subject,
            event,
            *origin,
            *caster,
            *spent_color,
            *paid_treasure,
        ));
    }
    if let Some(guard @ (crate::events::InterveningCondition::RavenousEntry
        | crate::events::InterveningCondition::TributeUnpaid
        | crate::events::InterveningCondition::SourceMadnessPaid
        | crate::events::InterveningCondition::SourceEvoked
        | crate::events::InterveningCondition::SourceSurgePaid
        | crate::events::InterveningCondition::SourceGiftPromised)) = subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry condition lacks its exact arrival"));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid("entry condition differs from the trigger occurrence"));
        }
        return Ok(entry_receipt_holds(state, guard, subject, event));
    }
    if let Some(crate::events::InterveningCondition::SourceEntryDeclaredCastCost { instance_ids }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "entry declared-cost check lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "entry declared-cost check differs from its actual trigger occurrence",
            ));
        }
        return Ok(source_entry_bargained_holds(host, 
            state,
            catalog,
            subject,
            event,
            instance_ids,
        ));
    }
    if subscription.intervening.as_ref().is_some_and(|condition| condition.soulbond_other_entry().is_some()) {
        let Some(source) = entry.object.source else { return Ok(false) };
        let entrant = bound_soulbond_entry(state, entry)?;
        return soulbond_available(host, state, catalog, source, entry.object.controller, entrant);
    }
    // Persist / Undying (CR 702.79a / CR 702.93a): a source-counter condition
    // on a self-departure trigger is a lookback check already enforced on the
    // live battlefield object in `zone_observers(host, BeforeDeparture)` and is not
    // re-read against the departed object in its new zone.
    if let crate::events::Timing::Zone {
        transition:
            transition
            @ (crate::events::ZoneTiming::Dies
            | crate::events::ZoneTiming::Leave
            | crate::events::ZoneTiming::PutIntoGraveyard),
        subject: crate::events::SubjectRelation::Source,
        ..
    } = &subscription.timing
        && matches!(
            subscription.intervening.as_ref(),
            Some(
                crate::events::InterveningCondition::SourceCounterAtLeast { .. }
                    | crate::events::InterveningCondition::SourceCounterAbsent { .. }
            )
        )
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "departure counter condition lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            || !matches!(
                event_kind(state, event),
                Some(EventKind::ZoneChanged {
                    origin: Zone::Battlefield,
                    destination,
                    from: Some(prior),
                    ..
                }) if *prior == subject
                    && (matches!(transition, crate::events::ZoneTiming::Leave)
                        || *destination == Zone::Graveyard)
            )
        {
            return Err(EventError::Invalid(
                "departure counter condition differs from its actual departure receipt",
            ));
        }
        return Ok(true);
    }
    condition_holds(host, 
        state,
        catalog,
        subscription,
        entry.object.controller,
        entry.object.source,
    )
}

pub fn opponent_land_condition(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    guard: &crate::events::InterveningCondition,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    let Some(EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, to: Some(entered), entry: Some(facts), ..
    }) = event_kind(state, event) else {
        return Ok(false);
    };
    let entrant = facts.controller;
    if *origin == Zone::Battlefield || *entered != subject || facts.reference != subject
        || !facts.has_type(CardType::Land) || entrant == controller
        || !state.player(entrant)?.in_game || !state.player(controller)?.in_game
    {
        return Ok(false);
    }
    match guard {
        crate::events::InterveningCondition::EnteringOpponentHadOtherLand => {
            // All committed members of a simultaneous entry count. The first
            // journal row alone cannot establish which land entered first.
            let rows = host.current_turn_events(state).map_err(EventError::Dependency)?;
            Ok(rows.iter().any(|row| row.id == event) && rows.iter().any(|row| {
                matches!(&row.kind, EventKind::ZoneChanged {
                    origin, destination: Zone::Battlefield, to: Some(other), entry: Some(before), ..
                } if *origin != Zone::Battlefield && *other != subject && before.reference == *other
                    && before.controller == entrant && before.has_type(CardType::Land))
            }))
        }
        crate::events::InterveningCondition::EnteringOpponentHasMoreLands => {
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
            let mut ours = 0usize;
            let mut theirs = 0usize;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                if let Some(facts) = read.current(card.reference()).map_err(EventError::Dependency)?
                    && facts.has_type(CardType::Land)
                {
                    if facts.controller == controller { ours += 1; }
                    if facts.controller == entrant { theirs += 1; }
                }
            }
            Ok(theirs > ours)
        }
        _ => Err(EventError::Invalid("invalid opponent land condition")),
    }
}

/// CR 702.100a: evolve compares live power and toughness of the entering
/// creature against the evolve source (`entrant.power > source.power ||
/// entrant.toughness > source.toughness`).
pub(super) fn evolve_entrant_larger_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    subject: ObjectRef,
) -> Result<bool, EventError> {
    let Some(source_facts) =
        host.current_characteristics(state, catalog, source).map_err(facts_error)?
    else {
        return Ok(false);
    };
    let Some(subject_facts) =
        host.current_characteristics(state, catalog, subject).map_err(facts_error)?
    else {
        return Ok(false);
    };
    let (Some(sp), Some(st), Some(ep), Some(et)) = (
        source_facts.power,
        source_facts.toughness,
        subject_facts.power,
        subject_facts.toughness,
    ) else {
        return Ok(false);
    };
    Ok(ep > sp || et > st)
}

pub fn entry_comparison_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    comparison: crate::events::EntryComparison,
    source: ObjectRef,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    use crate::events::EntryComparison;
    let Some(EventKind::ZoneChanged {
        origin, from, destination: Zone::Battlefield, to: Some(arrived), entry: Some(facts), details, ..
    }) = event_kind(state, event) else { return Ok(false) };
    if *origin == Zone::Battlefield || *arrived != subject || facts.reference != subject {
        return Ok(false);
    }
    let controlled = facts.controller == controller && facts.has_type(CardType::Creature);
    match comparison {
        EntryComparison::ControlledOneOne => {
            if !controlled || !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(false);
            }
            Ok(host.current_characteristics(state, catalog, subject).map_err(facts_error)?
                .is_some_and(|live| live.power == Some(1) && live.toughness == Some(1)))
        }
        EntryComparison::OtherGreaterPower => {
            if !controlled || source == subject
                || !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(false);
            }
            let source_power = host.current_characteristics(state, catalog, source).map_err(facts_error)?
                .and_then(|live| live.power);
            let power = if state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                host.current_characteristics(state, catalog, subject).map_err(facts_error)?.and_then(|live| live.power)
            } else {
                crate::events::departures::departure(state, subject)
                    .filter(|receipt| receipt.event > event && receipt.before.origin == Zone::Battlefield)
                    .and_then(|receipt| receipt.effective()).and_then(|prior| prior.power)
            };
            Ok(matches!((source_power, power), (Some(a), Some(b)) if b > a))
        }
        EntryComparison::TwoOtherCreatures => {
            if !facts.has_type(CardType::Creature) { return Ok(false); }
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
            let mut found = 0;
            for card in state.battlefield().filter(|card| !card.phased_out && card.reference() != subject) {
                if read.current(card.reference()).map_err(facts_error)?.is_some_and(|live| live.has_type(CardType::Creature)) {
                    found += 1;
                    if found >= 2 { return Ok(true); }
                }
            }
            Ok(false)
        }
        EntryComparison::SelfOrControlledHigherToughness => Ok(source == subject ||
            (controlled && matches!((facts.power, facts.toughness), (Some(p), Some(t)) if t > p))),
        EntryComparison::ControlledNontokenNotCastFromOwnHand => {
            if !controlled || details.as_ref().is_none_or(|details| details.token) {
                return Ok(false);
            }
            if *origin != Zone::Stack {
                return Ok(true);
            }
            let Some(spell) = from else { return Ok(false) };
            if spell.id != subject.id || spell.incarnation.checked_add(1) != Some(subject.incarnation) {
                return Ok(false);
            }
            let cast = event_at(state, event).and_then(|row| row.cause)
                .and_then(|cause| event_kind(state, cause));
            Ok(matches!(cast, Some(EventKind::SpellCast { source, seat, origin, .. })
                if source == spell && (*seat != controller || *origin != Zone::Hand)))
        }
        EntryComparison::SelfOrControlledNonhandCast | EntryComparison::OtherUncastNontoken => {
            let cast = if *origin == Zone::Stack {
                let Some(spell) = from else { return Ok(false) };
                if spell.id != subject.id || spell.incarnation.checked_add(1) != Some(subject.incarnation) {
                    return Ok(false);
                }
                crate::events::journal(state).iter().rev().skip_while(|row| row.id >= event)
                    .find_map(|row| match &row.kind {
                        EventKind::SpellCast { source, seat, origin, .. } if source == spell => Some((*seat, *origin)),
                        _ => None,
                    })
            } else { None };
            if comparison == EntryComparison::SelfOrControlledNonhandCast {
                Ok((source == subject || controlled)
                    && cast.is_some_and(|(seat, zone)| seat == controller && zone != Zone::Hand))
            } else {
                // Non-token creatures arriving from the stack require an
                // actual cast receipt. A missing record cannot prove noncast.
                Ok(controlled && source != subject && *origin != Zone::Stack)
            }
        }
    }
}

pub fn entry_receipt_holds(
    state: &State,
    guard: &crate::events::InterveningCondition,
    subject: ObjectRef,
    event: EventId,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from, origin, to: Some(entered), destination: Zone::Battlefield, details, ..
    }) = event_kind(state, event) else {
        return false;
    };
    if *entered != subject || *origin == Zone::Battlefield {
        return false;
    }
    match guard {
        crate::events::InterveningCondition::SourceSurgePaid => {
            let Some(crate::game::events::EntryPaidMethod::Surge(cast)) =
                details.as_ref().and_then(|d| d.entry_paid_method)
            else {
                return false;
            };
            let Some(spell) = from else { return false };
            *origin == Zone::Stack
                && spell.id == subject.id
                && spell.incarnation.checked_add(1) == Some(subject.incarnation)
                && crate::events::event_at(state, event).and_then(|row| row.cause) == Some(cast)
                && cast < event
                && matches!(
                    event_kind(state, cast),
                    Some(EventKind::SpellCast { source, origin: Zone::Hand, .. }) if source == spell
                )
        }
        crate::events::InterveningCondition::SourceEvoked => {
            let Some(spell) = from else { return false };
            if *origin != Zone::Stack || spell.id != subject.id
                || spell.incarnation.checked_add(1) != Some(subject.incarnation)
            {
                return false;
            }
            crate::events::event_at(state, event).and_then(|arrival| arrival.cause)
                .is_some_and(|cast| cast < event && matches!(
                    event_kind(state, cast),
                    Some(EventKind::SpellCast { source, origin: Zone::Hand, evoked: true, .. })
                        if source == spell
                ))
        }
        crate::events::InterveningCondition::SourceMadnessPaid | crate::events::InterveningCondition::SourceGiftPromised => {
            let (Some(spell), Some(details)) = (from, details) else { return false };
            if *origin != Zone::Stack || spell.id != subject.id
                || spell.incarnation.checked_add(1) != Some(subject.incarnation)
            { return false; }
            let madness = *guard == crate::events::InterveningCondition::SourceMadnessPaid;
            let cast = if madness { details.madness_cast } else { details.promised_gift.map(|pair| pair.0) };
            cast.is_some_and(|cast| cast < event && matches!(
                event_kind(state, cast),
                Some(EventKind::SpellCast { source, seat, origin, .. })
                    if source == spell && (if madness { *origin == Zone::Exile }
                        else { details.promised_gift.is_some_and(|(_, recipient)| recipient != *seat) })
            ))
        }
        crate::events::InterveningCondition::TributeUnpaid => {
            details.as_ref().and_then(|d| d.unpaid_tribute_link.as_deref()) == Some("tribute")
        }
        crate::events::InterveningCondition::RavenousEntry if *origin == Zone::Stack => {
            let Some(spell) = from else { return false };
            if spell.id != entered.id || spell.incarnation.checked_add(1) != Some(entered.incarnation) {
                return false;
            }
            crate::events::journal(state).iter().rev().skip_while(|row| row.id >= event)
                .find_map(|row| match &row.kind {
                    EventKind::SpellCast { source, announced_x, .. } if source == spell =>
                        Some(announced_x.is_some_and(|x| x >= 5)),
                    _ => None,
                }).unwrap_or(false)
        }
        _ => false,
    }
}

#[allow(clippy::too_many_arguments)]
pub(super) fn source_entry_bargained_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
    event: EventId,
    instance_ids: &[String],
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(stack_ref),
        origin: Zone::Stack,
        to: Some(entering),
        destination: Zone::Battlefield,
        ..
    }) = event_kind(state, event)
    else {
        return false;
    };
    if *entering != subject {
        return false;
    }
    let Some((cast_id, cast_seat, cast_ability)) = crate::events::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= event)
        .find_map(|row| match &row.kind {
            EventKind::SpellCast {
                seat,
                source,
                ability,
                ..
            } if *source == *stack_ref => Some((row.id, *seat, ability.as_str())),
            _ => None,
        })
    else {
        return false;
    };
    let Some(bargain) = catalog
        .ability(cast_ability)
        .and_then(|ab| ab.costs.as_ref())
        .and_then(|spec| spec.bargain.as_ref())
    else {
        return false;
    };
    if !instance_ids.iter().any(|id| id == &bargain.instance_id) {
        return false;
    }
    // Stop at any earlier cast of the same (seat, ability) so a prior bargained
    // cast cannot leak into a later unpaid recast.
    for row in crate::events::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= cast_id)
    {
        match &row.kind {
            EventKind::SpellCast { seat, ability, .. }
                if *seat == cast_seat && ability.as_str() == cast_ability =>
            {
                break;
            }
            EventKind::ZoneChanged {
                from: Some(sacrificed),
                origin: Zone::Battlefield,
                ..
            } if host.paid_selected_departure(
                state,
                *sacrificed,
                row.id,
                cast_seat,
                cast_ability,
                crate::game::artifacts::cost::CostSlotId::BARGAIN_SACRIFICE,
                0,
                crate::events::PaidDepartureKind::Sacrifice,
            )
            .is_ok_and(|receipt| receipt.before.controller == cast_seat) =>
            {
                return true;
            }
            _ => {}
        }
    }
    false
}

/// Check mana actually spent on this incarnation's cast. The trigger may be
/// controlled by someone other than the caster. A noncast entry spent no mana.
pub fn entry_spent_color(
    host: &dyn EventOccurrencesHost, state: &State,
    subject: ObjectRef,
    event: EventId,
    color: crate::game::artifacts::ManaColor,
) -> Result<bool, EventError> {
    let Some(EventKind::ZoneChanged {
        origin, to: Some(entered), destination: Zone::Battlefield, ..
    }) = event_kind(state, event) else {
        return Err(EventError::Invalid("entry payment has no battlefield arrival"));
    };
    if *entered != subject || *origin == Zone::Battlefield {
        return Err(EventError::Invalid("entry payment belongs to a different incarnation"));
    }
    if *origin != Zone::Stack {
        return Ok(false);
    }
    let controller = state.object(subject)?.controller;
    Ok(source_entry_cast_holds(host, state, controller, subject, event, None,
        crate::events::CasterScope::Any, Some(color), false))
}

pub fn self_entry_mana_spent(
    state: &State,
    source: ObjectRef,
    arrival: EventId,
) -> Result<u32, EventError> {
    let movement = event_at(state, arrival)
        .ok_or(EventError::Invalid("entry mana amount lost its arrival"))?;
    let EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, from, to: Some(entered), ..
    } = &movement.kind else {
        return Err(EventError::Invalid("entry mana amount requires a battlefield arrival"));
    };
    if *entered != source || *origin == Zone::Battlefield {
        return Err(EventError::Invalid("entry mana amount changed its source incarnation"));
    }
    if *origin != Zone::Stack {
        return Ok(0);
    }
    let cast = movement.cause.and_then(|cause| event_at(state, cause))
        .filter(|row| row.id < movement.id)
        .ok_or(EventError::Invalid("entry mana amount lacks its source cast"))?;
    let EventKind::SpellCast { source: spell, spent, .. } = &cast.kind else {
        return Err(EventError::Invalid("entry mana amount lacks a committed cast payment"));
    };
    if *from != Some(*spell) || spell.id != source.id
        || spell.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(EventError::Invalid("entry mana amount changed its cast incarnation"));
    }
    spent.iter().try_fold(0u32, |sum, amount| sum.checked_add(*amount)
        .ok_or(EventError::Invalid("entry mana amount overflowed")))
}

pub(super) fn source_entry_cast_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    origin: Option<Zone>,
    caster: crate::events::CasterScope,
    spent_color: Option<crate::game::artifacts::ManaColor>,
    paid_treasure: bool,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(stack_ref),
        origin: Zone::Stack,
        to: Some(entering),
        destination: Zone::Battlefield,
        ..
    }) = event_kind(state, event)
    else {
        return false;
    };
    if *entering != subject {
        return false;
    }
    let Some((cast_controller, cast_origin, spent, spent_sources)) = crate::events::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= event)
        .find_map(|row| match &row.kind {
            EventKind::SpellCast {
                seat,
                source,
                origin: cast_origin,
                spent,
                spent_sources,
                ..
            } if *source == *stack_ref => {
                Some((*seat, *cast_origin, *spent, spent_sources.as_slice()))
            }
            _ => None,
        })
    else {
        return false;
    };
    if let Some(expected) = origin
        && cast_origin != expected
    {
        return false;
    }
    if !caster.matches(controller, cast_controller) {
        return false;
    }
    if let Some(color) = spent_color
        && spent[color.index()] == 0
    {
        return false;
    }
    if paid_treasure {
        let used_treasure = spent_sources.iter().any(|portion| {
            portion.production_event.is_some_and(|prod_event| {
                host.mana_was_produced_by_treasure(
                    state,
                    prod_event,
                    portion.source,
                ) == Some(true)
            })
        });
        if !used_treasure {
            return false;
        }
    }
    true
}

pub fn bound_soulbond_entry(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<ObjectRef>, EventError> {
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(EventError::Invalid("soulbond requires an exact committed entry context"));
    };
    let source = entry.object.source.ok_or(EventError::Invalid("soulbond has no exact source"))?;
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        || !matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
            origin, to: Some(entering), destination: Zone::Battlefield, entry: Some(facts), ..
        }) if *origin != Zone::Battlefield && *entering == subject && facts.reference == subject
            && facts.has_type(crate::game::artifacts::CardType::Creature))
    {
        return Err(EventError::Invalid("soulbond differs from its original creature arrival"));
    }
    Ok((subject != source).then_some(subject))
}

pub(super) fn soulbond_available(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    entrant: Option<ObjectRef>,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    host.soulbond_candidates(&read, source, controller, entrant)
        .map(|candidates| !candidates.is_empty())
        .map_err(EventError::Dependency)
}

pub fn publish_soulbond(
    state: &mut State,
    pair: crate::game::layers::SoulbondPair,
    cause: EventId,
) -> Result<EventId, EventError> {
    let first = pair.first.object;
    let second = pair.second.object;
    let rows = crate::events::journal(state);
    if !crate::events::has_event_time(state) || !state.soulbond_pairs().contains(&pair)
        || soulbond_pair_trigger(rows, cause, first, second, pair.controller).is_none()
        || crate::events::events_after(state, cause).iter().any(|row| {
            matches!(row.kind, EventKind::SoulbondPaired { pair: existing, .. } if existing == pair.id)
                || (row.cause == Some(cause) && matches!(row.kind, EventKind::SoulbondPaired { .. }))
        })
    {
        return Err(EventError::Invalid("soulbond publication requires one actual triggered pairing"));
    }
    emit_caused(state, cause, EventKind::SoulbondPaired { first, second, controller: pair.controller, pair: pair.id })
}

pub(super) fn soulbond_pair_trigger(
    rows: &[Event],
    discovery: EventId,
    first: ObjectRef,
    second: ObjectRef,
    controller: SeatId,
) -> Option<(&Trigger, bool)> {
    let row = crate::events::event_at_rows(rows, discovery)?;
    let EventKind::TriggerDiscovered { occurrence } = &row.kind else { return None };
    let TriggerContext::SubscribedZone { subject, event } = occurrence.context else { return None };
    if first == second || occurrence.source != Some(first) || occurrence.controller != controller
        || occurrence.discovery != Some(discovery) || row.cause != Some(event)
        || occurrence.cause != event || (subject != first && subject != second)
        || !matches!(crate::events::event_at_rows(rows, event)?.kind, EventKind::ZoneChanged {
            origin, destination: Zone::Battlefield, to: Some(object), ..
        } if origin != Zone::Battlefield && object == subject)
    {
        return None;
    }
    Some((occurrence, subject != first))
}

pub fn validate_soulbond_pair_events(rows: &[Event], catalog: &Catalog) -> Result<(), EventError> {
    use crate::game::artifacts::trigger::SoulbondRole;
    let mut pairs = std::collections::BTreeSet::new();
    let mut sources = std::collections::BTreeSet::new();
    for row in rows {
        let EventKind::SoulbondPaired { first, second, controller, pair } = row.kind else { continue };
        let valid = row.cause.is_some_and(|cause| {
            sources.insert(cause) && soulbond_pair_trigger(rows, cause, first, second, controller)
                .is_some_and(|(trigger, other)| {
                    let expected = if other { SoulbondRole::OtherEntry } else { SoulbondRole::OwnEntry };
                    matches!(catalog.ability(&trigger.ability).map(|ability| &ability.kind),
                        Some(AbilityKind::Triggered { event }) if event.soulbond_role() == Some(expected))
                })
        });
        if !valid || pair == 0 || !pairs.insert(pair) {
            return Err(EventError::Invalid("saved soulbond pairing has no exact authorized occurrence"));
        }
    }
    Ok(())
}

pub fn matches_permanent_activation(
    subscription: &crate::events::Subscription,
    controller: SeatId,
    actor: SeatId,
    permanent_types: &[CardType],
) -> bool {
    let crate::events::Timing::PermanentAbilityActivated { player, types_any } = &subscription.timing
    else { return false };
    subscription.source == crate::events::SourceRoster::Battlefield
        && player.matches(controller, actor)
        && types_any.iter().any(|kind| permanent_types.contains(kind))
}

pub(super) fn first_surveil_at(state: &State, event: EventId, actor: SeatId) -> bool {
    !crate::events::journal(state).iter().rev().filter(|row| row.id < event)
        .take_while(|row| !matches!(row.kind, EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })))
        .any(|row| matches!(row.kind, EventKind::LibraryAction {
            actor: prior, action: crate::events::LibraryActionKind::Surveil { .. }, ..
        } if prior == actor))
}

pub(super) fn matches_library_timing(
    first_surveil: bool,
    subscription: &crate::events::Subscription,
    observer: Observer,
    actor: SeatId,
    owner: SeatId,
    action: crate::events::LibraryActionKind,
) -> bool {
    let crate::events::Timing::Library {
        action: timing,
        player,
    } = &subscription.timing
    else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && (*timing != crate::events::LibraryTiming::FirstSurveilPlayer || first_surveil)
        && timing.actor(actor, owner, action).is_some_and(|seat| {
            let subject = if observer.zone == Zone::Graveyard {
                observer.owner
            } else {
                observer.controller
            };
            player.matches(subject, seat)
        })
}

pub fn publish_library_subscribers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: crate::events::CommittedLibraryAction,
) -> Result<(), EventError> {
    let first_surveil = matches!(result.kind, crate::events::LibraryActionKind::Surveil { .. })
        && first_surveil_at(state, event, result.actor);
    publish_timing_subscribers(host, 
        state,
        catalog,
        event,
        if catalog.schema_version() >= 6 {
            &[Zone::Battlefield, Zone::Graveyard]
        } else {
            &[Zone::Battlefield]
        },
        |subscription, observer| {
            Ok(matches_library_timing(
                first_surveil,
                subscription,
                observer,
                result.actor,
                result.library_owner,
                result.kind,
            )
            .then_some(TriggerContext::Library { event }))
        },
    )
}

pub(super) fn observes_effect_block(
    timing: &crate::events::Timing, source: ObjectRef, controller: SeatId,
    attacker: ObjectRef, attacking_controller: SeatId, attached: &[ObjectRef],
) -> bool {
    use crate::events::BecomesBlockedSubject;
    match timing {
        crate::events::Timing::Block {
            subject: BlockSubject::SourceBecomesBlocked | BlockSubject::SourceBlocksOrBecomesBlocked,
        } | crate::events::Timing::BecomesBlocked { subject: BecomesBlockedSubject::Source } => attacker == source,
        crate::events::Timing::Block { subject: BlockSubject::AttachedCreature }
        | crate::events::Timing::BecomesBlocked { subject: BecomesBlockedSubject::AttachedCreature } => attached.contains(&source),
        crate::events::Timing::BecomesBlocked { subject: BecomesBlockedSubject::Controlled } => attacking_controller == controller,
        _ => false,
    }
}

pub fn discover_effect_block(
    host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, event: EventId, attacker: ObjectRef,
    controller: SeatId, attached: &[ObjectRef],
) -> Result<(), EventError> {
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok(observes_effect_block(&subscription.timing, observer.source, observer.controller,
            attacker, controller, attached).then_some(TriggerContext::None))
    })
}

/// Replay can match this occurrence even after the permanent has left play.
pub(super) fn matches_face_up(host: &dyn EventOccurrencesHost, 
    subscription: &crate::events::Subscription,
    source: ObjectRef,
    controller: SeatId,
    actor: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let crate::events::Timing::TurnedFaceUp { subject, predicate, actor: relation } = &subscription.timing
    else {
        return false;
    };
    subscription.source == crate::events::SourceRoster::Battlefield
        && subscription.cardinality == crate::events::Cardinality::EachMember
        && relation.matches(controller, actor)
        && subject.matches(source, facts.reference)
        && host.matches_facts(facts, predicate, MatchContext { controller, source: Some(source) })
}

