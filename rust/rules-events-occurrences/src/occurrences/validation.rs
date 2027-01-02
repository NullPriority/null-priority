use super::*;

pub fn validate_trigger_receipt(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    if trigger.id.0 == 0 || trigger.id.0 > state.events.triggers.last_id() {
        return Err(EventError::Invalid(
            "trigger occurrence ID is not allocated",
        ));
    }
    if host.initiative_is_program(catalog, &trigger.card, Some(&trigger.ability)) {
        return host.initiative_validate_trigger(state, catalog, trigger);
    }
    if host.cascade_is_trigger(trigger) {
        return host.cascade_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if host.player_speed_is_inherent_trigger(trigger) {
        return host.player_speed_validate_trigger(state, catalog, trigger);
    }
    if matches!(trigger.context, TriggerContext::Cipher { .. }) {
        return host.validate_cipher_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if matches!(trigger.context, TriggerContext::Ward { .. }) {
        return if catalog.schema_version() >= 6 && host.ward_receipt(state, trigger).is_some() {
            Ok(())
        } else {
            Err(EventError::Invalid("ward trigger lacks its exact targeting occurrence"))
        };
    }
    if trigger.source_damage.is_some_and(|source| {
        source.object != trigger.source || source.controller != trigger.controller
    }) {
        return Err(EventError::Invalid("trigger source receipt diverged"));
    }
    if let Some(EventKind::DungeonEntered { owner, visit, source, .. }) =
        event_kind(state, trigger.cause)
    {
        let Some((card, ability)) = catalog.dungeon_room(visit.room) else {
            return Err(EventError::Invalid("missing dungeon room program"));
        };
        if trigger.controller != *owner
            || trigger.source != Some(*source)
            || trigger.card != card.id
            || trigger.ability != ability.id
            || !trigger.context.is_none()
            || trigger.source_damage.is_some()
            || trigger.granted
            || !trigger.reflexive_body.is_empty()
            || trigger.reflexive_paid_x.is_some()
            || !trigger.discovery.is_some_and(|id| matches!(
                crate::events::event_at(state, id),
                Some(Event { cause: Some(cause), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *cause == trigger.cause && occurrence == trigger
            ))
        {
            return Err(EventError::Invalid("room trigger differs from its committed entry"));
        }
        return Ok(());
    }
    if trigger.granted {
        if trigger.reflexive_body.is_empty() {
            return Err(EventError::Invalid("granted trigger lacks embedded body"));
        }
        if trigger.source.is_none() || event_kind(state, trigger.cause).is_none() {
            return Err(EventError::Invalid("granted trigger lacks source or cause"));
        }
        if (!trigger.context.is_none() || trigger.discovery.is_some())
            && !trigger.discovery.is_some_and(|id| {
                matches!(
                    crate::events::event_at(state, id),
                    Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                        if *parent == trigger.cause && occurrence == trigger
                )
            })
        {
            return Err(EventError::Invalid(
                "trigger discovery receipt does not match this stack occurrence",
            ));
        }
        return Ok(());
    }
    let definition = catalog
        .card(&trigger.card)
        .ok_or(EventError::Invalid("trigger definition is absent"))?;
    let ability = definition
        .all_face_abilities()
        .find(|ability| ability.id == trigger.ability)
        .or_else(|| catalog.reanimation_companion(&trigger.card, &trigger.ability))
        .ok_or(EventError::Invalid(
            "trigger ability does not belong to that card",
        ))?;
    if !trigger.reflexive_body.is_empty()
        && let [source_effect] = ability.instructions.as_slice()
        && let Some(reflexive) = source_effect.paid_creature_power_reflexive()
    {
        if trigger.reflexive_body == [reflexive.clone()] && trigger.discovery.is_none()
            && trigger.reflexive_paid_x.is_none() && trigger.context.is_none()
            && trigger.source.is_some_and(|source| paid_reflexive_creature_facts(
                state, trigger.cause, trigger.controller, source, &trigger.ability,
            ).is_some())
        {
            return Ok(());
        }
        return Err(EventError::Invalid("damage reflexive trigger lost its exact creature sacrifice"));
    }
    if !trigger.reflexive_body.is_empty()
        && let [source_effect] = ability.instructions.as_slice()
        && let Some(crate::game::artifacts::Operation::ReflexiveTrigger { body, .. }) =
            source_effect.source_sacrifice_search()
        && (trigger.reflexive_body != body || trigger.discovery.is_some()
            || trigger.reflexive_paid_x.is_some() || !trigger.context.is_none()
            || !trigger.source.is_some_and(|source|
                is_source_sacrifice_event(state, trigger.cause, source, trigger.controller)))
    {
        return Err(EventError::Invalid("land-search reflexive trigger lost its source sacrifice receipt"));
    }
    if !trigger.reflexive_body.is_empty()
        && let [crate::game::artifacts::Operation::OptionalControlled { optional }] =
            ability.instructions.as_slice()
        && let [crate::game::artifacts::Operation::ExileDeathForReflexive { result }] =
            optional.body.as_slice()
    {
        let valid = trigger.reflexive_body == [result.trigger()]
            && trigger.reflexive_paid_x.is_none() && trigger.context.is_none()
            && trigger.discovery.is_none()
            && trigger.source.and_then(|source| crate::events::departure(state, source)).is_some_and(|death| {
                death.left_battlefield_to_graveyard()
                    && trigger.cause.0 > death.event.0
                    && matches!(event_kind(state, trigger.cause),
                        Some(EventKind::ZoneChanged {
                            from: Some(grave), origin: Zone::Graveyard,
                            destination: Zone::Exile, ..
                        }) if *grave == death.arrival)
            });
        if !valid {
            return Err(EventError::Invalid("reflexive trigger lost its exact death and exile"));
        }
    }
    let cause = trigger.cause;
    if !trigger.context.is_none() && !trigger.discovery.is_some_and(|id| {
        matches!(crate::events::event_at(state, id),
            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *parent == cause && occurrence == trigger)
    }) {
        return Err(EventError::Invalid("trigger discovery receipt does not match this stack occurrence"));
    }
    if host.miracle_is_permission(ability) {
        return host.miracle_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if host.suspend_is_permission(ability) {
        return host.suspend_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Err(EventError::Invalid(
            "receipt does not identify a triggered ability",
        ));
    };
    if matches!(event, TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }) {
        return Err(EventError::Invalid("room trigger requires its entry event"));
    }
    let bound = if let TriggerEvent::FirstDrawRevealed { basic_land } = event {
        host.first_draw_reveal_validates(state, catalog, trigger, *basic_land)
    } else if let TriggerEvent::SelfRoomUnlocked { door } = event {
        trigger.context.is_none() && catalog.schema_version() == 6
            && trigger.discovery.is_some_and(|id| matches!(
                crate::events::event_at(state, id),
                Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *parent == cause && occurrence == trigger
            ))
            && matches!(event_kind_at(state, cause), Some(EventKind::RoomUnlocked {
                permanent, controller, door: actual, unlocked_mask,
            }) if trigger.source == Some(*permanent) && trigger.controller == *controller
                && *unlocked_mask <= 3 && *unlocked_mask & actual.bit() != 0
                && door.map_or(*unlocked_mask == 3, |door| door == *actual)
                && definition.printed_room_faces().is_some()
                && (definition.abilities.iter().any(|item| item.id == ability.id)
                    && *unlocked_mask & crate::game::state::RoomDoor::Left.bit() != 0
                    || definition.secondary_face.as_ref().is_some_and(|face|
                        face.abilities.iter().any(|item| item.id == ability.id))
                    && *unlocked_mask & crate::game::state::RoomDoor::Right.bit() != 0))
    } else if host.is_trample_damage_cohort(event) {
        match trigger.context {
            TriggerContext::CombatHits { event, recipient }
                if event == cause && catalog.schema_version() >= 6 && trigger.source.is_some() =>
            {
                host.controlled_trample_damage_total(state, event, trigger.controller, recipient)? > 0
                    && !crate::events::journal(state).iter().any(|row| {
                        matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
                            if occurrence.id.0 < trigger.id.0 && occurrence.cause == cause
                                && occurrence.context == trigger.context
                                && occurrence.source == trigger.source
                                && occurrence.controller == trigger.controller
                                && occurrence.ability == trigger.ability)
                    })
            }
            _ => false,
        }
    } else if let TriggerContext::Delayed { event } = trigger.context {
        host.valid_delayed_binding(state, trigger, event)
    } else if trigger.context.is_none() {
        if trigger.discovery.is_none() {
            (event == &TriggerEvent::SelfEnteredBattlefield
                || event.subscriptions().iter().any(|sub| matches!(sub.timing, crate::events::Timing::StateCondition { .. }))
                || !trigger.reflexive_body.is_empty())
                && event_kind(state, cause).is_some()
        } else if !trigger.discovery.is_some_and(|id| {
            matches!(
                crate::events::event_at(state, id),
                Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *parent == cause && occurrence == trigger
            )
        }) {
            return Err(EventError::Invalid(
                "trigger discovery receipt does not match this stack occurrence",
            ));
        } else if let Some(source) = trigger.source {
            let mut bound = false;
            for subscription in event.subscriptions() {
                if subscription.timing == crate::events::Timing::FirstInvestigation {
                    bound |= bound_timing_subscription(host, state, catalog, trigger, subscription, source)?;
                }
                if let Some(EventKind::AttackerBecameBlocked { attacker, controller, attached }) =
                    event_kind(state, cause)
                {
                    bound |= catalog.schema_version() >= 6
                        && subscription.source == crate::events::SourceRoster::Battlefield
                        && observes_effect_block(&subscription.timing, source, trigger.controller,
                            *attacker, *controller, attached);
                }
                if let Some(EventKind::PermanentTransformed { after, to_face, .. }) = event_kind(state, cause) {
                    let face = observed_transform_face_programs(definition, *to_face, after)
                        .filter(|(_, programs)| programs.iter().any(|program| program.id == ability.id))
                        .map(|(name, _)| name);
                    bound |= catalog.schema_version() >= 6
                        && observes_transformation(host, subscription, source, trigger.controller, after, face);
                }
                bound |= catalog.schema_version() >= 6
                    && subscription.timing == crate::events::Timing::DungeonCompleted
                    && matches!(event_kind(state, cause),
                        Some(EventKind::DungeonCompleted { owner, .. }) if *owner == trigger.controller);
                bound |= host.committed_tokens_observes(
                    state, catalog, cause, subscription, source, trigger.controller,
                );
                bound |= host.spell_targets_matches_receipt(state, catalog, trigger, subscription, source);
                bound |= bound_crime_subscription(host, state, catalog, trigger, subscription, source);
                bound |= bound_cycled_subscription(host, state, catalog, trigger, subscription, source)?;
                bound |= bound_self_exploited_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_self_became_monstrous_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= matches!(&subscription.timing, crate::events::Timing::SelfEnlisted { reflexive }
                    if bound_enlist_donor(host, state, catalog, cause, source, trigger.controller,
                        &trigger.card, &trigger.ability, *reflexive).is_some());
                bound |= bound_self_exerted_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_land_played_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
            }
            bound
        } else {
            false
        }
    } else if event == &TriggerEvent::HauntedPermanentDied {
        catalog.schema_version() >= 6 && host.haunt_validates(state, trigger)
    } else if let Some(source) = trigger.source.filter(|_| !event.subscriptions().is_empty()) {
        let mut bound = false;
        for subscription in event.subscriptions() {
            bound |= bound_timing_subscription(host, state, catalog, trigger, subscription, source)?;
        }
        bound
    } else {
        match trigger.context {
            TriggerContext::CounterPlaced { .. } => {
                validate_counter_placed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::CounterRemoved { .. } => {
                validate_counter_removed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::AttachmentChanged { .. } => {
                validate_attachment_changed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Mutated { .. } => {
                validate_mutated_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::ClassLevelChanged { .. } => {
                validate_class_level_changed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Discard { .. } => {
                validate_card_discarded_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Damage { event: bound }
                if matches!(event, TriggerEvent::DamageDealtFiltered { .. }) =>
            {
                let TriggerEvent::DamageDealtFiltered { filter, batch, .. } = event else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if bound == cause && catalog.schema_version() >= 6 => {
                        matches_damage_dealt_filtered(host, 
                            state,
                            catalog,
                            cause,
                            filter,
                            source,
                            trigger.controller,
                        )? && (!*batch
                            || !damage_batch_already_discovered(
                                state,
                                cause,
                                source,
                                trigger.controller,
                                ability,
                                Some(trigger.id),
                            ))
                    }
                    _ => false,
                }
            }
            TriggerContext::Cast { spell, caster }
                if matches!(event, TriggerEvent::ControllerCastTargetingPermanent) =>
            {
                catalog.schema_version() == 6 && trigger.controller == caster
                    && cast_targeted_a_permanent(state, cause, spell, caster)
            }
            TriggerContext::Cast { spell, caster } if matches!(event, TriggerEvent::SelfKickedSpellCast) => {
                catalog.schema_version() == 6 && trigger.source == Some(spell) && trigger.controller == caster
                    && self_kicked_spell_cast(state, cause, spell, caster)
            }
            TriggerContext::Cast { spell, caster }
                if matches!(event, TriggerEvent::SelfSpellCastAfterPriorCast) =>
            {
                trigger.source == Some(spell) && trigger.controller == caster
                    && catalog.schema_version() == 6 && self_cast_after_prior_cast(state, cause, spell, caster)
            }
            TriggerContext::Cast {
                spell,
                caster: bound_caster,
            } if matches!(event, TriggerEvent::SpellCastObserved { .. }) => {
                let TriggerEvent::SpellCastObserved {
                    caster,
                    targets_source,
                    spell_number,
                    spell_number_min,
                    off_turn,
                    caster_not_active_player,
                    caster_is_active_player,
                    own_turn,
                } = event
                else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if catalog.schema_version() >= 6 => {
                        matches!(
                            event_kind_at(state, cause),
                            Some(EventKind::SpellCast {
                                source: actual_spell,
                                seat: actual_caster,
                                facts: Some(facts),
                                ..
                            }) if *actual_spell == spell
                                && *actual_caster == bound_caster
                                && facts.reference == spell
                                && facts.controller == bound_caster
                        ) && matches_spell_cast_observed(
                            state,
                            cause,
                            *caster,
                            *targets_source,
                            *spell_number,
                            *spell_number_min,
                            *off_turn,
                            *caster_not_active_player,
                            *caster_is_active_player,
                            *own_turn,
                            source,
                            trigger.controller,
                        )
                    }
                    _ => false,
                }
            }
            TriggerContext::SubscribedZone {
                subject,
                event: bound,
            } if matches!(event, TriggerEvent::DiesObserverFiltered { .. }) => {
                let TriggerEvent::DiesObserverFiltered {
                    source: roster,
                    filter,
                    ..
                } = event
                else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if bound == cause && catalog.schema_version() >= 6 => {
                        validate_dies_observer_filtered(host, 
                            state,
                            source,
                            trigger.controller,
                            roster.zone(),
                            bound,
                            subject,
                            filter,
                        )
                    }
                    _ => false,
                }
            }
            _ => match trigger.source {
                Some(source) => bound_occurrence(host, state, catalog, cause, trigger.context)?
                    .is_some_and(|occurrence| {
                        occurrence.matches(host, state, catalog, event, source, trigger.controller)
                    }),
                None => false,
            },
        }
    };
    if !bound {
        return Err(EventError::Invalid(
            "trigger context differs from its committed event",
        ));
    }
    Ok(())
}

pub(super) fn validate_dies_observer_filtered(host: &dyn EventOccurrencesHost, 
    state: &State,
    observer_source: ObjectRef,
    observer_controller: SeatId,
    observer_zone: Zone,
    event: EventId,
    subject: ObjectRef,
    filter: &crate::game::events::death_observers::DiesObserverFilter,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Battlefield,
        destination: Zone::Graveyard,
        ..
    }) = event_kind_at(state, event)
    else {
        return false;
    };
    if *prior != subject {
        return false;
    }
    let Some(receipt) = crate::events::departures::departure(state, *prior) else {
        return false;
    };
    if receipt.event != event {
        return false;
    }
    let Some(observer_owner) = state
        .object(observer_source)
        .ok()
        .map(|card| card.owner)
        .or_else(|| crate::events::departures::departure(state, observer_source).map(|r| r.before.owner))
        .or_else(|| state.retained_object_owner(observer_source.id))
    else {
        return false;
    };
    let observer = Observer {
        source: observer_source,
        owner: observer_owner,
        controller: observer_controller,
        zone: observer_zone,
    };
    host.matches_dies_observer_with_chosen_type(
        receipt,
        observer,
        filter,
        receipt.counters_before(),
        state.chosen_creature_type(observer_source),
    ) && filter.matches_damage_history(&state.damage_pairs_this_turn, observer.source, *prior)
}

#[allow(clippy::too_many_arguments)]
pub(super) fn self_cast_after_prior_cast(
    state: &State, event: EventId, spell: ObjectRef, caster: SeatId,
) -> bool {
    let Some(time) = crate::events::event_time(state, event) else { return false };
    time.turn_sequence != 0 && matches!(event_kind_at(state, event),
        Some(EventKind::SpellCast { source, seat, .. }) if *source == spell && *seat == caster)
        && crate::events::journal(state).iter().rev().filter(|row| row.id < event).any(|row|
            matches!(row.kind, EventKind::SpellCast { seat, .. } if seat == caster)
                && crate::events::event_time(state, row.id).is_some_and(|prior| prior.turn_sequence == time.turn_sequence))
}

pub(super) fn matches_spell_cast_observed(
    state: &State,
    event: EventId,
    caster: crate::game::artifacts::trigger::PlayerRelation,
    targets_source: bool,
    spell_number: Option<u32>,
    spell_number_min: Option<u32>,
    off_turn: bool,
    caster_not_active_player: bool,
    caster_is_active_player: bool,
    own_turn: bool,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> bool {
    let Some(EventKind::SpellCast { seat, targets, .. }) = event_kind_at(state, event) else {
        return false;
    };
    if !caster.matches(trigger_controller, *seat) {
        return false;
    }
    if caster_is_active_player && event_active_player(state, event) != Some(*seat) {
        return false;
    }
    if off_turn || own_turn || caster_not_active_player {
        let active = crate::events::event_time(state, event)
            .and_then(|ts| ts.active_player)
            .unwrap_or_else(|| active_player(state));
        if off_turn && active == trigger_controller {
            return false;
        }
        if own_turn && active != trigger_controller {
            return false;
        }
        if caster_not_active_player && active == *seat {
            return false;
        }
    }
    if targets_source
        && !targets.contains(&crate::game::wire::Target::Object {
            object: trigger_source,
        })
    {
        return false;
    }
    if spell_number.is_some() || spell_number_min.is_some() {
        if spell_number == Some(0) || spell_number_min == Some(0) {
            return false;
        }
        let count = if let Some(target_time) = crate::events::event_time(state, event) {
            let turn_sequence = target_time.turn_sequence;
            crate::events::journal(state)
                .iter()
                .take_while(|row| row.id <= event)
                .filter(|row| {
                    matches!(
                        row.kind,
                        EventKind::SpellCast { seat: cast_seat, .. } if cast_seat == *seat
                    ) && crate::events::event_time(state, row.id)
                        .is_some_and(|ts| ts.turn_sequence == turn_sequence)
                })
                .count()
        } else {
            let mut turn_count = 0usize;
            for row in crate::events::journal(state).iter().take_while(|row| row.id <= event) {
                if matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
                ) {
                    turn_count = 0;
                } else if matches!(
                    row.kind,
                    EventKind::SpellCast { seat: cast_seat, .. } if cast_seat == *seat
                ) {
                    turn_count = turn_count.saturating_add(1);
                }
            }
            turn_count
        };
        let Ok(spell_count) = u32::try_from(count) else {
            return false;
        };
        if let Some(expected) = spell_number
            && spell_count != expected
        {
            return false;
        }
        if let Some(min) = spell_number_min
            && spell_count < min
        {
            return false;
        }
    }
    true
}

pub(super) fn validate_counter_placed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::CounterPlaced {
        event: bound,
        subject,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let Some(EventKind::CounterPlaced {
        subject: actual,
        counter,
        amount,
        actor,
        ..
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != subject || *amount == 0 {
        return Ok(false);
    }
    if matches!(event, TriggerEvent::SagaChapter { .. }) && catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
        return Ok(false);
    };
    Ok(Occurrence::CounterPlaced {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range: None,
        actor: *actor,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

pub(super) fn validate_counter_removed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::CounterRemoved {
        event: bound,
        subject,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let Some(EventKind::CounterRemoved {
        subject: actual,
        counter,
        amount,
        ..
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != subject || *amount == 0 {
        return Ok(false);
    }
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
        return Ok(false);
    };
    let counter_range = counter_removed_range(host, state, bound, subject, counter, *amount);
    Ok(Occurrence::CounterRemoved {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

pub(super) fn matches_damage_predicate(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
    predicate: &crate::game::artifacts::ObjectPredicate,
    relative: MatchContext,
) -> bool {
    let owned;
    let effective = if predicate.zones.is_empty() {
        let mut with_zone = predicate.clone();
        with_zone.zones.push(Zone::Battlefield);
        owned = with_zone;
        &owned
    } else {
        predicate
    };
    if let Some(card) = state
        .card(facts.reference.id)
        .filter(|card| card.reference() == facts.reference)
    {
        host.matches_with_state(state, catalog, card, facts, effective, relative)
    } else if effective.state_predicate.is_some() {
        false
    } else {
        host.matches_facts(facts, effective, relative)
    }
}

pub(super) fn any_damage_recipient_permanent_matches(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    recipient: &crate::game::artifacts::DamageRecipientFilter,
    facts: &CharacteristicFacts,
    relative: MatchContext,
) -> bool {
    match recipient {
        crate::game::artifacts::DamageRecipientFilter::Permanent { predicate } => {
            matches_damage_predicate(host, state, catalog, facts, predicate, relative)
        }
        crate::game::artifacts::DamageRecipientFilter::AnyOf { filters } => filters
            .iter()
            .any(|inner| any_damage_recipient_permanent_matches(host, state, catalog, inner, facts, relative)),
        _ => false,
    }
}

pub(super) fn damage_source_is_opponent_by_zone(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    damage_source: DamageSource,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let Some(dmg_src) = damage_source.object else {
        return Ok(false);
    };
    let live_card = state
        .card(dmg_src.id)
        .filter(|card| card.reference() == dmg_src);
    let (zone, owner) = if let Some(card) = live_card {
        (card.zone, Some(card.owner))
    } else if let Some(receipt) = crate::events::departure(state, dmg_src) {
        (receipt.before.origin, Some(receipt.before.owner))
    } else if let Some(facts) = current_or_departed_facts(host, state, catalog, dmg_src)? {
        (facts.zone, state.card(dmg_src.id).map(|card| card.owner))
    } else {
        return Ok(false);
    };
    Ok(match zone {
        Zone::Battlefield | Zone::Stack => damage_source.controller != trigger_controller,
        Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Hand | Zone::Library => {
            owner.is_some_and(|seat| seat != trigger_controller)
        }
        Zone::Outside => false,
    })
}

pub(super) fn has_damage_recipient_permanent_predicate(
    recipient: &crate::game::artifacts::DamageRecipientFilter,
) -> bool {
    match recipient {
        crate::game::artifacts::DamageRecipientFilter::Permanent { .. } => true,
        crate::game::artifacts::DamageRecipientFilter::AnyOf { filters } => {
            filters.iter().any(has_damage_recipient_permanent_predicate)
        }
        _ => false,
    }
}

pub(super) fn matches_damage_dealt_filtered(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    event: EventId,
    filter: &crate::game::artifacts::DamageDealtFilter,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let Some(EventKind::Damage {
        source,
        target,
        dealt,
        combat,
        combat_source,
        equipment,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(false);
    };
    if *dealt == 0 {
        return Ok(false);
    }
    let relative = MatchContext {
        controller: trigger_controller,
        source: Some(trigger_source),
    };
    let sealed_dealer_attachment = *filter == crate::game::artifacts::DamageDealtFilter::attached_creature_hits_opponent();
    let damage_source_attached_to_trigger_source = source.object.is_some_and(|dmg_src| {
        if sealed_dealer_attachment {
            return crate::events::damage_dealer_attachment_observed(state, event, dmg_src, trigger_source);
        }
        equipment.iter().any(|link| {
            link.equipment == trigger_source
                && link.controller == trigger_controller
                && link.wearer == dmg_src
        }) || state
            .object(trigger_source)
            .ok()
            .and_then(|card| card.attached_to)
            == Some(AttachmentTarget::Object(dmg_src))
    });
    let damage_source_matches_predicate = match (
        &filter.source_predicate, filter.combat_dealer_characteristics(),
    ) {
        _ if sealed_dealer_attachment => source.protection_creature == Some(true),
        (None, _) => true,
        (_, Some((creature, subtype))) => {
            source.object.is_some() && combat_source.as_ref().is_some_and(|facts| {
                (!creature || facts.creature)
                    && subtype.is_none_or(|expected| {
                        (facts.creature && facts.all_creature_types)
                            || facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case(expected))
                    })
            })
        }
        (Some(predicate), None) => match source.object {
            None => false,
            Some(dmg_src) => current_or_departed_facts(host, state, catalog, dmg_src)?.is_some_and(
                |facts| matches_damage_predicate(host, state, catalog, &facts, predicate, relative),
            ),
        },
    };
    let damage_source_is_opponent_by_zone =
        if filter.source_relation == crate::game::artifacts::DamageSourceRelation::OpponentByZone {
            damage_source_is_opponent_by_zone(host, state, catalog, *source, trigger_controller)?
        } else {
            false
        };
    let damage_source_power_above_base = if filter.source_power_above_base.is_some() {
        match source.object {
            None => false,
            Some(dmg_src) => {
                let current = current_or_departed_facts(host, state, catalog, dmg_src)?
                    .and_then(|facts| facts.power);
                let base = host.base_power(state, catalog, dmg_src)
                    .map_err(facts_error)?;
                matches!((current, base), (Some(cur), Some(b)) if cur > b)
            }
        }
    } else {
        false
    };
    let (target_is_player, target_seat, target_is_creature, target_matches_predicate) =
        match *target {
            DamageTarget::Player(seat) => (true, Some(seat), false, false),
            DamageTarget::Object(target_ref) => {
                let (is_creature, _, _) = damage_target_types(host, state, catalog, *target)?;
                let receipt_matches = filter.recipient.includes_attached_creature()
                    && matches!(crate::events::events_after(state, event).first(),
                        Some(Event {
                            cause: Some(cause),
                            kind: EventKind::DamageRecipientAttachments { creature, providers },
                            ..
                        }) if *cause == event && *creature == target_ref && providers.contains(&trigger_source));
                let soulbond = filter.recipient == crate::game::artifacts::DamageRecipientFilter::SourceOrSoulbondPartner
                    && (target_ref == trigger_source || crate::events::events_after(state, event).iter().any(|row| {
                        row.cause == Some(event) && matches!(row.kind, EventKind::DamageRecipientSoulbond { recipient, partner }
                            if recipient == target_ref && partner == trigger_source)
                    }));
                let matches_pred = if receipt_matches || soulbond {
                    true
                } else if has_damage_recipient_permanent_predicate(&filter.recipient) {
                    current_or_departed_facts(host, state, catalog, target_ref)?.is_some_and(|facts| {
                        any_damage_recipient_permanent_matches(host, 
                            state,
                            catalog,
                            &filter.recipient,
                            &facts,
                            relative,
                        )
                    })
                } else {
                    false
                };
                (false, None, is_creature, matches_pred)
            }
        };
    let ctx = crate::game::artifacts::DamageDealtContext {
        trigger_source,
        trigger_controller,
        damage_source: source.object,
        damage_source_controller: Some(source.controller),
        damage_source_attached_to_trigger_source,
        damage_source_matches_predicate,
        damage_source_is_opponent_by_zone,
        damage_source_is_commander:source.keywords.commander.is_some(),
        damage_source_power_above_base,
        target_is_player,
        target_seat,
        target_is_creature,
        target_matches_predicate,
        is_combat: *combat,
        amount: *dealt,
    };
    Ok(filter.matches(&ctx))
}

/// Returns true if an earlier `EventKind::Damage` event sharing the same
/// causal batch parent already discovered a trigger for this exact observer
/// `(source, controller, ability)`.
pub(super) fn damage_batch_already_discovered(
    state: &State,
    event: EventId,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
    ability: &AbilityDefinition,
    exclude_trigger_id: Option<TriggerId>,
) -> bool {
    use crate::game::artifacts::{TargetRequirement, object_predicate::ControllerSeatBinding};

    let Some(damage) = crate::events::event_at(state, event) else { return false };
    let Some(batch_cause) = damage.cause else { return false };
    // An authored "that player controls" target binds a separate trigger to
    // each hit player. Other batch observers still coalesce the entire event.
    let binds_hit_player = ability.targets.iter()
        .chain(ability.target_groups.iter().map(|group| &group.requirement))
        .any(|requirement| matches!(requirement,
            TargetRequirement::Object { predicate }
                if predicate.controller_seat == Some(ControllerSeatBinding::TargetPlayer)));
    let player = match &damage.kind {
        EventKind::Damage { target: DamageTarget::Player(seat), combat: true, .. }
            if binds_hit_player => Some(*seat),
        _ => None,
    };
    for row in crate::events::journal(state).iter().rev() {
        if row.id.0 < batch_cause.0 {
            break;
        }
        let EventKind::TriggerDiscovered { occurrence } = &row.kind else {
            continue;
        };
        if occurrence.source != Some(trigger_source)
            || occurrence.controller != trigger_controller
            || occurrence.ability != ability.id
            || occurrence.cause == event
        {
            continue;
        }
        if exclude_trigger_id.is_some_and(|tid| occurrence.id.0 >= tid.0) {
            continue;
        }
        if matches!(
            crate::events::event_at(state, occurrence.cause),
            Some(Event {
                cause: Some(other_cause),
                kind: EventKind::Damage { dealt, target, .. },
                ..
            }) if *other_cause == batch_cause && *dealt > 0
                && player.is_none_or(|seat| *target == DamageTarget::Player(seat))
        ) {
            return true;
        }
    }
    false
}

pub(super) fn validate_attachment_changed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::AttachmentChanged {
        event: bound,
        attachment,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let (target_is_player, had_previous) = match event_kind_at(state, bound) {
        Some(EventKind::AttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment => (false, previous.is_some()),
        Some(EventKind::PlayerAttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment => (true, previous.is_some()),
        _ => return Ok(false),
    };
    let Some(facts) = current_or_departed_facts(host, state, catalog, attachment)? else {
        return Ok(false);
    };
    Ok(Occurrence::AttachmentChanged {
        attachment: &facts,
        target_is_player,
        had_previous,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

pub(super) fn validate_mutated_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::Mutated {
        event: bound,
        permanent,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause || catalog.schema_version() < 6 || permanent != source {
        return Ok(false);
    }
    if !matches!(event, TriggerEvent::SelfMutated) {
        return Ok(false);
    }
    if !matches!(
        event_kind_at(state, bound),
        Some(EventKind::Mutated {
            permanent: actual, ..
        }) if *actual == permanent
    ) {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::Mutated(&facts).matches_legacy(host, event, source, trigger.controller))
}

pub(super) fn validate_class_level_changed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::ClassLevelChanged {
        event: bound,
        permanent,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause || catalog.schema_version() < 6 || permanent != source {
        return Ok(false);
    }
    let TriggerEvent::SelfClassLevelChanged { level } = *event else {
        return Ok(false);
    };
    if !matches!(level, 2 | 3) {
        return Ok(false);
    }
    let Some(EventKind::ClassLevelChanged {
        permanent: actual,
        controller,
        level: actual_level,
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != permanent || *actual_level != level || *controller != trigger.controller {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::ClassLevelChanged {
        facts: &facts,
        level: *actual_level,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

pub(super) fn validate_card_discarded_legacy(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::Discard { event: bound } = trigger.context else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    match event {
        TriggerEvent::CardDiscarded { player, predicate } => {
            let Some((owner, discarded_facts)) = discard_member_facts(host, state, catalog, bound)?
            else {
                return Ok(false);
            };
            let relative = MatchContext {
                controller: trigger.controller,
                source: Some(source),
            };
            Ok(player.matches(trigger.controller, owner)
                && predicate.as_ref().is_none_or(|pred| {
                    discarded_facts
                        .as_ref()
                        .is_some_and(|facts| host.matches_facts(facts, pred, relative))
                }))
        }
        TriggerEvent::SelfDiscardedByOpponentEffect => {
            Ok(catalog.schema_version() >= 6
                && host.discard_receipt(state, bound)
                    .is_some_and(|(owner, arrivals)| {
                        owner == trigger.controller && arrivals.contains(&source)
                    }))
        }
        TriggerEvent::SelfCardDiscarded => {
            if catalog.schema_version() < 6 {
                return Ok(false);
            }
            let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to: Some(actual),
                ..
            }) = event_kind_at(state, bound)
            else {
                return Ok(false);
            };
            let owner = host.hand_change_owner(state, bound)
                .or_else(|| state.object(*actual).ok().map(|card| card.owner));
            Ok(*actual == source && owner == Some(trigger.controller))
        }
        TriggerEvent::SelfMutated | TriggerEvent::EncodedCombatDamage => Ok(false),
        _ => Ok(false),
    }
}

pub(super) fn bound_occurrence<'a>(
    host: &dyn EventOccurrencesHost, state: &'a State,
    catalog: &Catalog,
    cause: EventId,
    context: TriggerContext,
) -> Result<Option<Occurrence<'a>>, EventError> {
    let Some(kind) = event_kind(state, cause) else {
        return Ok(None);
    };
    Ok(match (context, kind) {
        (
            TriggerContext::Entry { permanent },
            EventKind::ZoneChanged {
                to: Some(to),
                destination: Zone::Battlefield,
                entry: Some(facts),
                ..
            },
        ) if permanent == *to && permanent == facts.reference => Some(Occurrence::Entry(facts)),
        (
            TriggerContext::Cast { spell, caster },
            EventKind::SpellCast {
                source,
                seat,
                facts: Some(facts),
                ..
            },
        ) if spell == *source
            && caster == *seat
            && facts.reference == spell
            && facts.controller == caster =>
        {
            Some(Occurrence::Cast(facts))
        }
        (
            TriggerContext::Attack {
                declaration,
                member,
                attacker,
                recipient,
            },
            kind,
        ) if declaration == cause => attack_declaration(kind).and_then(|decl| {
            let members = &decl.members;
            let row = members.get(member as usize)?;
            (attacker == row.facts.reference && recipient == row.recipient)
                .then_some(Occurrence::Attack(row, member, members.len()))
        }),
        (
            TriggerContext::Damage { event },
            EventKind::Damage {
                source,
                dealt,
                combat,
                affected: Some(recipient),
                target,
                equipment,
                ..
            },
        ) if event == cause && *dealt > 0 => {
            let (target_is_creature, target_is_planeswalker, target_is_battle) =
                damage_target_types(host, state, catalog, *target)?;
            Some(Occurrence::Damage {
                recipient: *recipient,
                combat: *combat,
                target: *target,
                damage_source: source.object,
                target_is_creature,
                target_is_planeswalker,
                target_is_battle,
                equipment,
            })
        }
        (TriggerContext::Life { event }, EventKind::LifeGained { seat, amount, .. })
            if event == cause && *amount > 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Gain,
                amount: *amount,
            })
        }
        (
            TriggerContext::Life { event },
            EventKind::LifeLost { seat, amount, .. }
            | EventKind::EntryLifePaid { seat, amount }
            | EventKind::ActivationLifePaid { seat, amount, .. },
        ) if event == cause && *amount > 0 => Some(Occurrence::Life {
            seat: *seat,
            direction: LifeDirection::Loss,
            amount: *amount,
        }),
        (TriggerContext::Life { event }, EventKind::LifeChanged { seat, delta })
            if event == cause && *delta < 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Loss,
                amount: delta.unsigned_abs(),
            })
        }
        _ => None,
    })
}

pub fn has_waiting_triggers(state: &State) -> bool {
    crate::events::triggers::has_waiting_triggers(state)
}

pub fn validate_waiting_trigger_receipts(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    for trigger in state.events.triggers.waiting() {
        validate_trigger_receipt(host, state, catalog, trigger)?;
    }
    let mut observations = std::collections::BTreeSet::new();
    let mut answers = std::collections::BTreeSet::new();
    for row in crate::events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::WardObserved { .. }) => {
                let next = row.id.0.checked_add(1).and_then(|value| event_at(state, EventId(value)));
                let Some(Event { kind: EventKind::TriggerDiscovered { occurrence }, .. }) = next else {
                    return Err(EventError::Invalid("Ward observation lacks its queued discovery"));
                };
                if occurrence.cause != row.id || !observations.insert(occurrence.id) {
                    return Err(EventError::Invalid("Ward observation repeats or changes its trigger"));
                }
                validate_trigger_receipt(host, state, catalog, occurrence)?;
            }
            EventKind::Scheduler(SchedulerEvent::WardAnswered { ward, against, payer, .. }) => {
                if !answers.insert(*ward) || ward <= against || state.player(*payer).is_err()
                    || !row.cause.and_then(|cause| event_at(state, cause)).is_some_and(|parent| {
                        matches!(parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                            if stack == *ward)
                    })
                {
                    return Err(EventError::Invalid("Ward answer lacks its unique resolving placement"));
                }
            }
            _ => {}
        }
    }
    Ok(())
}


