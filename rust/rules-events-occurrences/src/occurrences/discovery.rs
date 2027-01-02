use super::*;

pub(super) fn facts_error(error: crate::game::wire::Error) -> EventError {
    EventError::Dependency(error)
}

pub(super) fn active_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if card.face_down || card.phased_out {
        return Ok(None);
    }
    source_programs(read, catalog, card)
}

/// Resolve trigger source programs for a roster zone that explicitly supports
/// non-battlefield observation (`Zone::Graveyard`, or `Zone::Command` under
/// schema-v6). Battlefield sources still go through `source_programs`
/// (`layers::active_source_abilities`, including ability-loss checks);
/// graveyard and v6 command sources mirror `events::zone`'s lookup and exclude
/// face-down, phased-out, mismatched-zone, and synthetic tokens.
pub(super) fn observer_programs<'a>(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
    zone: Zone,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if card.zone != zone || card.face_down || card.phased_out {
        return Ok(None);
    }
    if zone == Zone::Battlefield {
        return source_programs(read, catalog, card);
    }
    if zone == Zone::Graveyard {
        if catalog.schema_version() >= 6 {
            if state.synthetic_token_form(card.reference()).is_some() {
                return Ok(None);
            }
            return Ok(catalog
                .card(&card.definition)
                .map(|definition| (definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
        }
        let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
            "trigger source has no loaded definition",
        ))?;
        return Ok(Some((definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
    }
    if zone == Zone::Command {
        if catalog.schema_version() < 6 || state.synthetic_token_form(card.reference()).is_some() {
            return Ok(None);
        }
        return Ok(catalog
            .card(&card.definition)
            .map(|definition| (definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
    }
    Ok(None)
}

pub fn dies_observer_eligible(
    card_zone: Zone,
    scan_zone: Zone,
    face_down: bool,
    phased_out: bool,
    roster: crate::events::SourceRoster,
    filter: &crate::game::events::death_observers::DiesObserverFilter,
) -> bool {
    if card_zone != scan_zone || face_down || phased_out || roster.zone() != scan_zone {
        return false;
    }
    if scan_zone == Zone::Graveyard
        && matches!(
            filter.subject,
            crate::game::events::death_observers::DiesSubjectFilter::AttachedToSource
                | crate::game::events::death_observers::DiesSubjectFilter::SelfIncarnation
        )
    {
        return false;
    }
    true
}

pub fn source_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if catalog.schema_version() >= 6 {
        return Ok(read.host().active_source_abilities(read, card.reference())
            .map_err(facts_error)?
            .map(|active| (active.registry_owner, active.programs)));
    }
    let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
        "trigger source has no loaded definition",
    ))?;
    Ok(Some((definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))))
}

pub fn source_trigger_enabled(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    card: &crate::game::state::Card,
    programs: crate::game::artifacts::LiveAbilityPrograms<'_>,
    ability_id: &str,
) -> Result<bool, EventError> {
    for program in programs {
        if let AbilityKind::ConditionalTriggerGrant { ability, condition } = &program.kind
            && ability == ability_id
        {
            return host.public_condition_holds(
                state, catalog, condition,
                MatchContext { controller: card.controller, source: Some(card.reference()) },
                Some(card.reference()),
            ).map_err(facts_error);
        }
    }
    Ok(true)
}

pub(super) fn has_granted_trigger_body(
    granted: &[crate::game::artifacts::continuous::GrantedAbility],
) -> bool {
    granted.iter().any(|ability| {
        matches!(
            ability,
            crate::game::artifacts::continuous::GrantedAbility::Triggered {
                body: Some(_),
                ..
            }
        )
    })
}

pub(super) fn ability_grants_trigger_body(ability: &AbilityDefinition) -> bool {
    match &ability.kind {
        AbilityKind::Continuous { modifier } => {
            has_granted_trigger_body(&modifier.modifier.granted_abilities)
        }
        AbilityKind::QualifiedContinuous { modifier }
        | AbilityKind::GraveyardContinuous { modifier } => {
            has_granted_trigger_body(&modifier.granted_abilities)
                || has_granted_trigger_body(&modifier.base.modifier.granted_abilities)
        }
        AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(|modifier| {
            has_granted_trigger_body(&modifier.granted_abilities)
                || has_granted_trigger_body(&modifier.base.modifier.granted_abilities)
        }),
        _ => false,
    }
}

pub fn active_granted_trigger_programs<'a>( 
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Vec<AbilityDefinition>, EventError> {
    if catalog.schema_version() < 6 || card.face_down || card.phased_out {
        return Ok(Vec::new());
    }
    let state = read.state();
    let target = card.reference();
    let mut may_have_granted_trigger = state
        .continuous_effects
        .iter()
        .any(|effect| effect.grants_trigger_body_to(target));
    // Timed effects above are recipient-specific. Only the absence of
    // battlefield, graveyard and emblem grants is common to this read.
    if !may_have_granted_trigger && read.no_static_trigger_grants.get() {
        return Ok(Vec::new());
    }
    if !may_have_granted_trigger {
        for source in state.battlefield() {
            if let Some((_, programs)) = active_programs(read, catalog, source)?
                && programs.iter().any(ability_grants_trigger_body)
            {
                may_have_granted_trigger = true;
                break;
            }
        }
    }
    if !may_have_granted_trigger {
        'graveyards: for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Graveyard) {
                let Some(source) = state.card(id) else {
                    continue;
                };
                if source.face_down {
                    continue;
                }
                if let Some(def) = catalog.card(&source.definition)
                    && def.abilities.iter().any(|ability| {
                        matches!(&ability.kind, AbilityKind::GraveyardContinuous { .. })
                            && ability_grants_trigger_body(ability)
                    })
                {
                    may_have_granted_trigger = true;
                    break 'graveyards;
                }
            }
        }
    }
    if !may_have_granted_trigger {
        'emblems: for emblem in &state.emblems {
            let Some(emblem_def) = catalog.emblem(&emblem.emblem_id) else {
                continue;
            };
            for ability in &emblem_def.abilities {
                if !emblem.ability_ids.is_empty()
                    && !emblem.ability_ids.iter().any(|id| id == &ability.id)
                {
                    continue;
                }
                if ability_grants_trigger_body(ability) {
                    may_have_granted_trigger = true;
                    break 'emblems;
                }
            }
        }
    }
    if !may_have_granted_trigger {
        read.no_static_trigger_grants.set(true);
        return Ok(Vec::new());
    }
    read.host().active_granted_triggers(read, target).map_err(facts_error)
}

pub(super) fn pack_granted_trigger_body(
    def: &AbilityDefinition,
) -> Vec<crate::game::artifacts::Operation> {
    if def.targets.is_empty() && def.target_groups.is_empty() {
        def.instructions.clone()
    } else {
        vec![crate::game::artifacts::Operation::ReflexiveTrigger {
            controller: crate::game::artifacts::RecipientRef::Controller,
            target_schema_present: !def.targets.is_empty(),
            targets: def.targets.clone(),
            target_groups: def.target_groups.clone(),
            body: def.instructions.clone(),
            paid_x_binding: false,
            mechanic_ids: Vec::new(),
        }]
    }
}

/// Return a current, exact object acting as a damage source.
pub fn damage_source_for_object(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<DamageSource>, EventError> {
    let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(facts_error)?
    else {
        return Ok(None);
    };
    let card = state.object(reference)?;
    Ok(Some(DamageSource::from_facts_for_catalog(
        &facts,
        card.commander,
        catalog,
    )))
}

/// Resolve a damage source using its present incarnation or its last
/// authoritative departure. An older occurrence seal remains a fallback
/// for snapshots which predate recording the intervening departure.
pub fn damage_source_for_resolution(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    sealed: Option<DamageSource>,
) -> Result<Option<DamageSource>, EventError> {
    if sealed.is_some_and(|facts| facts.object != Some(reference)) {
        return Err(EventError::Invalid(
            "damage source seal names a different incarnation",
        ));
    }
    if let Some(current) = damage_source_for_object(host, state, catalog, reference)? {
        return Ok(Some(current));
    }
    if state.object(reference).is_ok_and(|card| card.phased_out)
        && let Some(source) = crate::events::journal(state).iter().rev().find_map(|row| match &row.kind {
            EventKind::PermanentPhased { phased_out, attached_damage_sources, .. }
                if phased_out.contains(&reference) => Some(
                    attached_damage_sources.iter().find(|source| source.object == Some(reference)).copied()
                ),
            _ => None,
        }).flatten()
    {
        return Ok(Some(source));
    }
    Ok(state.events.departures.damage_source(reference).or(sealed))
}
pub fn optional_trigger_result_available(state: &State, source: ObjectRef, ability: &str) -> bool {
    !state.events.trigger_usage.was_used(turn(state).number, source, ability)
}

pub fn claim_optional_trigger_result(
    state: &mut State, source: ObjectRef, ability: &str,
) -> Result<bool, EventError> {
    let number = turn(state).number;
    state.events.trigger_usage.claim(UsageLimit::OncePerTurnOptionalResult, number, source, None, ability)
}

pub(super) fn claim_observer_limit(
    state: &mut State,
    limit: Option<UsageLimit>,
    source: Observer,
    ability: &str,
) -> Result<bool, EventError> {
    let Some(limit) = limit else {
        return Ok(true);
    };
    if limit == UsageLimit::OncePerTurnOptionalResult {
        return Ok(true);
    }
    let live = state
        .object(source.source)
        .ok()
        .filter(|live| live.zone == source.zone)
        .map(|live| live.reference());
    let number = turn(state).number;
    state
        .events
        .trigger_usage
        .claim(limit, number, source.source, live, ability)
}

pub fn discover(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    occurrence: Occurrence<'_>,
) -> Result<(), EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.discover");
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("trigger source roster is stale"))?;
                let printed = active_programs(&read, catalog, card)?;
                let granted = active_granted_trigger_programs(&read, catalog, card)?;
                if printed.is_none() && granted.is_empty() {
                    continue;
                }
                let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
                let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
                let reference = card.reference();
                let observer = Observer {
                    source: reference,
                    owner: card.owner,
                    controller: card.controller,
                    zone: Zone::Battlefield,
                };
                let mut matched = Vec::new();
                for (ability, is_granted) in printed_programs
                    .iter()
                    .map(|ability| (ability, false))
                    .chain(granted.iter().map(|ability| (ability, true)))
                {
                    if !is_granted
                        && let Some((definition, _)) = printed
                        && (!host.station_ability_active(
                            card,
                            definition,
                            &ability.id,
                        ) || !host.component_ability_active(
                            state,
                            card,
                            definition,
                            &ability.id,
                        ))
                    {
                        continue;
                    }
                    if !is_granted && !source_trigger_enabled(host, state, catalog, card, printed_programs, &ability.id)? { continue; }
                    let AbilityKind::Triggered { event: trigger_event } = &ability.kind else {
                        continue;
                    };
                    if let Some(sub) = occurrence.matching_subscription_in_with_state(host, 
                        Some(state),
                        Some(catalog),
                        trigger_event,
                        reference,
                        card.controller,
                        crate::events::SourceRoster::Battlefield,
                    )
                    {
                        let first_ok = match occurrence {
                            Occurrence::Attack(_, member, _)
                                if matches!(sub.timing, crate::events::Timing::Attack { .. }) =>
                            {
                                is_first_matching_attack_member(
                                    host,
                                    state,
                                    catalog,
                                    event,
                                    member,
                                    sub,
                                    reference,
                                    card.controller,
                                )
                            }
                            _ => true,
                        };
                        if sub.limit == Some(UsageLimit::OncePerTurnOptionalResult)
                            && let Occurrence::CounterPlaced { subject, counter, actor, .. } = occurrence
                            && !matches!(event_kind(state, event), Some(EventKind::CounterPlaced {
                                was_creature, recipient_controller, ..
                            }) if optional_result_counter_receipt(&sub.timing, reference, card.controller,
                                subject.reference, counter, actor, *was_creature, *recipient_controller))
                        {
                            continue;
                        }
                        if first_ok
                            && condition_holds(host, state, catalog, sub, card.controller, Some(reference))?
                        {
                            // Expand only this observer, not the event. The receipt carries
                            // the actual post-replacement amount. A live usage limit can
                            // admit at most one discovery for this source and ability.
                            let count = match (occurrence, &sub.timing, sub.limit) {
                                (Occurrence::CounterPlaced { amount, .. },
                                 crate::events::Timing::CounterPlaced { per_counter: true, .. },
                                 None) => usize::try_from(amount).map_err(|_| {
                                    EventError::Invalid("counter trigger count exceeds usize")
                                 })?,
                                _ => 1,
                            };
                            matched.try_reserve(count).map_err(|_| {
                                EventError::Invalid("counter trigger expansion exceeds capacity")
                            })?;
                            for _ in 0..count {
                                matched.push((ability, sub.limit, is_granted));
                            }
                        }
                    } else if catalog.schema_version() >= 6
                        && let Occurrence::Attack(attack, member, _) = occurrence
                        && let Some(sub) = state_attack_subscription(host, 
                            state,
                            catalog,
                            event,
                            member,
                            attack.facts.reference,
                            reference,
                            card.controller,
                            trigger_event,
                        )?
                    {
                        if is_grouped_life_attack(sub)
                            && !opponent_has_more_life(state, card.controller, attack.recipient, true)?
                        {
                            continue;
                        }
                        if condition_holds(host, state, catalog, sub, card.controller, Some(reference))? {
                            matched.push((ability, sub.limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Cast(_))
                        && let Some(sub) = state_spell_cast_subscription(
                            state,
                            &read,
                            event,
                            reference,
                            card.controller,
                            crate::events::SourceRoster::Battlefield,
                            trigger_event,
                        )?
                    {
                        if condition_holds(host, state, catalog, sub, card.controller, Some(reference))? {
                            matched.push((ability, sub.limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Damage { .. })
                        && let TriggerEvent::DamageDealtFiltered {
                            filter,
                            batch,
                            limit,
                            intervening,
                        } = trigger_event
                    {
                        let intervening_ok = match intervening {
                            Some(condition) => condition.holds(
                                host,
                                state,
                                catalog,
                                MatchContext {
                                    controller: card.controller,
                                    source: Some(reference),
                                },
                            )?,
                            None => true,
                        };
                        if intervening_ok && !host.is_trample_damage_cohort(trigger_event)
                            && matches_damage_dealt_filtered(host, 
                                state,
                                catalog,
                                event,
                                filter,
                                reference,
                                card.controller,
                            )?
                            && (!*batch
                                || !damage_batch_already_discovered(
                                    state,
                                    event,
                                    reference,
                                    card.controller,
                                    ability,
                                    None,
                                ))
                        {
                            matched.push((ability, *limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && let Occurrence::Cast(facts) = occurrence
                        && matches!(trigger_event, TriggerEvent::ControllerCastTargetingPermanent)
                    {
                        if cast_targeted_a_permanent(state, event, facts.reference, card.controller) {
                            matched.push((ability, None, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Cast(_))
                        && let TriggerEvent::SpellCastObserved {
                            caster,
                            targets_source,
                            spell_number,
                            spell_number_min,
                            off_turn,
                            caster_not_active_player,
                            caster_is_active_player,
                            own_turn,
                        } = trigger_event
                    {
                        if matches_spell_cast_observed(
                            state,
                            event,
                            *caster,
                            *targets_source,
                            *spell_number,
                            *spell_number_min,
                            *off_turn,
                            *caster_not_active_player,
                            *caster_is_active_player,
                            *own_turn,
                            reference,
                            card.controller,
                        ) {
                            matched.push((ability, None, is_granted));
                        }
                    } else if (!matches!(
                        trigger_event,
                        TriggerEvent::SelfCardDiscarded
                            | TriggerEvent::SelfDiscardedByOpponentEffect
                            | TriggerEvent::SagaChapter { .. }
                            | TriggerEvent::CounterRemoved { .. }
                            | TriggerEvent::DamageDealtFiltered { .. }
                            | TriggerEvent::DiesObserverFiltered { .. }
                            | TriggerEvent::SpellCastObserved { .. }
                            | TriggerEvent::SelfMutated
                            | TriggerEvent::SelfClassLevelChanged { .. }
                            | TriggerEvent::SelfRoomUnlocked { .. }
                    ) || catalog.schema_version() >= 6)
                        && occurrence.matches_legacy_with_state(host, 
                            Some(state),
                            Some(catalog),
                            trigger_event,
                            reference,
                            card.controller,
                        )
                    {
                        matched.push((ability, None, is_granted));
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(host, state, catalog, reference)?;
                for (ability, limit, is_granted) in matched {
                    let spec_card = if is_granted {
                        card.definition.clone()
                    } else {
                        printed_card_id.unwrap_or(card.definition.as_str()).to_string()
                    };
                    let granted_body = is_granted.then(|| pack_granted_trigger_body(ability));
                    pending.push((
                        TriggerSpec {
                            source: Some(reference),
                            controller: card.controller,
                            card: spec_card,
                            ability: ability.id.clone(),
                        },
                        source_damage,
                        observer,
                        limit,
                        granted_body,
                    ));
                }
            }
        }
        if catalog.schema_version() >= 6
            && let Occurrence::Cast(facts) = occurrence
        {
            let spell = state.object(facts.reference)?;
            if spell.zone != Zone::Stack || spell.controller != facts.controller {
                return Err(EventError::Invalid(
                    "cast trigger lacks its exact announced spell",
                ));
            }
            let stack_programs = (!spell.face_down
                && !spell.phased_out
                && state.synthetic_token_form(spell.reference()).is_none())
            .then(|| catalog.card(&spell.definition))
            .flatten()
            .map(|def| (def, def.live_face_abilities(spell)));
            if let Some((definition, programs)) = stack_programs {
                let observer = Observer {
                    source: facts.reference,
                    owner: spell.owner,
                    controller: facts.controller,
                    zone: Zone::Stack,
                };
                let mut matched = Vec::new();
                for ability in programs {
                    match &ability.kind {
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfSpellCast,
                        } => matched.push((ability, None)),
                        AbilityKind::Triggered { event: TriggerEvent::SelfKickedSpellCast }
                            if self_kicked_spell_cast(state, event, facts.reference, facts.controller) =>
                        {
                            matched.push((ability, None));
                        }
                        AbilityKind::Triggered { event: TriggerEvent::SelfSpellCastAfterPriorCast }
                            if self_cast_after_prior_cast(state, event, facts.reference, facts.controller) =>
                        {
                            matched.push((ability, None));
                        }
                        AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(subscription),
                        } if matches!(
                            &subscription.timing,
                            crate::events::Timing::SpellCast {
                                subject: crate::events::SubjectRelation::Source,
                                ..
                            }
                        ) && matches_spell_cast_in_state(
                            state,
                            &read,
                            event,
                            &subscription.timing,
                            facts.reference,
                            facts.controller,
                        )? && condition_holds(host, 
                            state,
                            catalog,
                            subscription,
                            facts.controller,
                            Some(facts.reference),
                        )? =>
                        {
                            matched.push((ability, subscription.limit));
                        }
                        _ => {}
                    }
                }
                if !matched.is_empty() {
                    let source_damage =
                        damage_source_for_object(host, state, catalog, facts.reference)?;
                    for (ability, limit) in matched {
                        pending.push((
                            TriggerSpec {
                                source: Some(facts.reference),
                                controller: facts.controller,
                                card: definition.id.clone(),
                                ability: ability.id.clone(),
                            },
                            source_damage,
                            observer,
                            limit,
                            None,
                        ));
                    }
                }
            }
        }
        if catalog.schema_version() >= 6 && matches!(occurrence, Occurrence::Cast(_)) {
            for seat in state.live_seats() {
                for (zone, roster) in [
                    (Zone::Command, crate::events::SourceRoster::Command),
                    (Zone::Graveyard, crate::events::SourceRoster::Graveyard),
                ] {
                    for &id in state.objects_in(seat, zone) {
                        let card = state
                            .card(id)
                            .ok_or(EventError::Invalid("trigger source roster is stale"))?;
                        let Some((definition, programs)) =
                            observer_programs(state, &read, catalog, card, zone)?
                        else {
                            continue;
                        };
                        let reference = card.reference();
                        let observer = Observer {
                            source: reference,
                            owner: card.owner,
                            controller: card.controller,
                            zone,
                        };
                        let mut matched = Vec::new();
                        for ability in programs {
                            let AbilityKind::Triggered {
                                event: trigger_event,
                            } = &ability.kind
                            else {
                                continue;
                            };
                            let sub = match occurrence.matching_subscription_in(host, 
                                trigger_event,
                                reference,
                                card.controller,
                                roster,
                            ) {
                                Some(sub) => sub,
                                None => match state_spell_cast_subscription(
                                    state,
                                    &read,
                                    event,
                                    reference,
                                    card.controller,
                                    roster,
                                    trigger_event,
                                )? {
                                    Some(sub) => sub,
                                    None => continue,
                                },
                            };
                            if matches!(sub.timing, crate::events::Timing::SpellCast { .. })
                                && condition_holds(host, 
                                    state,
                                    catalog,
                                    sub,
                                    card.controller,
                                    Some(reference),
                                )?
                            {
                                matched.push((ability, sub.limit));
                            }
                        }
                        if matched.is_empty() {
                            continue;
                        }
                        let source_damage = damage_source_for_object(host, state, catalog, reference)?;
                        for (ability, limit) in matched {
                            pending.push((
                                TriggerSpec {
                                    source: Some(reference),
                                    controller: card.controller,
                                    card: definition.id.clone(),
                                    ability: ability.id.clone(),
                                },
                                source_damage,
                                observer,
                                limit,
                                None,
                            ));
                        }
                    }
                }
            }
        }
    }
    let context = occurrence.context(event);
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, source_damage, observer, limit, granted_body) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage, limit.is_none(), granted_body));
        }
    }
    enqueue_granted_discoveries_with_multipliers(host, state, catalog, event, admitted)
}

pub(super) fn cast_targeted_a_permanent(
    state: &State, event: EventId, spell: ObjectRef, controller: SeatId,
) -> bool {
    matches!(event_kind_at(state, event), Some(EventKind::SpellCast { seat, source, targets, .. })
        if *seat == controller && *source == spell && targets.iter().any(|target| {
            let crate::game::wire::Target::Object { object } = target else { return false; };
            state.object(*object).is_ok_and(|card| card.zone == Zone::Battlefield)
                || crate::events::departure(state, *object).is_some_and(|departure|
                    departure.before.origin == Zone::Battlefield && departure.event > event)
        }))
}

pub(super) fn self_kicked_spell_cast(
    state: &State, event: EventId, source: ObjectRef, controller: SeatId,
) -> bool {
    matches!(event_kind_at(state, event), Some(EventKind::SpellCast {
        seat, source: cast_source, kicker_paid: true, ..
    }) if *seat == controller && *cast_source == source)
}

/// Read the actual declared and paid X from this resolving cast trigger's occurrence.
pub fn bound_spell_x(state:&State,entry:&crate::game::scheduler::StackEntry)->Result<u32,EventError> {
    let TriggerContext::Cast {spell,caster}=entry.trigger_context else {
        return Err(EventError::Invalid("X result needs its exact cast occurrence"));
    };
    let receipt=entry.trigger_occurrence.ok_or(EventError::Invalid("X result lacks an actual cast trigger receipt"))?;
    if Some(spell)!=entry.object.source || caster!=entry.object.controller {
        return Err(EventError::Invalid("cast X differs from the trigger's own spell source"));
    }
    match event_kind(state,receipt.cause) {
        Some(EventKind::SpellCast {source,seat,announced_x:Some(x),..}) if (*source,*seat)==(spell,caster)=>Ok(*x),
        _=>Err(EventError::Invalid("cast X has no exact committed announcement")),
    }
}

pub fn bound_zone_cohort_count(state:&State,entry:&crate::game::scheduler::StackEntry)->Result<u32,EventError> {
    let TriggerContext::SubscribedZone {subject,event}=entry.trigger_context else {
        return Err(EventError::Invalid("counted result has no bound event cohort"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt|receipt.cause==event) {
        return Err(EventError::Invalid("counted result is not bound to the original occurrence"));
    }
    match event_kind(state,event) {
        Some(EventKind::ZoneCohort {members}) if members.first().is_some_and(|member|member.subject==subject) =>
            u32::try_from(members.len()).map_err(|_|EventError::Invalid("occurrence count overflow")),
        Some(EventKind::ZoneChanged {to:Some(to),destination:Zone::Battlefield,..}) if *to==subject => Ok(1),
        Some(EventKind::ZoneChanged {from:Some(prior),origin:Zone::Graveyard,destination:Zone::Exile,..})
            if *prior==subject => Ok(1),
        _=>Err(EventError::Invalid("counted occurrence has no actual arrival membership")),
    }
}

pub fn enqueue_suspend(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    event: EventId,
    context: TriggerContext,
) -> Result<(), EventError> {
    let object = state.object(source)?;
    if !host.has_live_suspended(state, object.owner, source) {
        return Ok(());
    }
    let Some(ability) = host.suspend_permission(catalog, &object.definition) else {
        return Ok(());
    };
    let spec = TriggerSpec {
        source: Some(source),
        controller: object.owner,
        card: object.definition.clone(),
        ability: ability.id.clone(),
    };
    enqueue_discoveries(state, event, vec![(spec, context, None)])
}

pub const WARD_ABILITY: &str = "ward";

pub fn enqueue_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
) -> Result<(), EventError> {
    enqueue_granted_discovery(state, event, spec, context, source_damage, None)
}

pub fn enqueue_granted_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
) -> Result<(), EventError> {
    let id = next_event_id(state, "trigger receipt IDs exhausted")?;
    let trigger = match granted_body {
        Some(body) => state.events.triggers.enqueue_granted_bound(
            spec,
            event,
            context,
            source_damage,
            id,
            body,
        )?,
        None => state
            .events
            .triggers
            .enqueue_bound(spec, event, context, source_damage, id)?,
    };
    emit_caused(
        state,
        event,
        EventKind::TriggerDiscovered {
            occurrence: trigger,
        },
    )?;
    Ok(())
}

pub fn enqueue_discoveries(
    state: &mut State,
    event: EventId,
    pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    state.events.triggers.reserve_ids(pending.len())?;
    reserve_event_ids(state, pending.len(), "trigger receipt IDs exhausted")?;
    for (spec, context, source_damage) in pending {
        enqueue_discovery(state, event, spec, context, source_damage)?;
    }
    Ok(())
}

pub(super) fn enqueue_granted_discoveries(
    state: &mut State,
    event: EventId,
    pending: Vec<(
        TriggerSpec,
        TriggerContext,
        Option<DamageSource>,
        Option<Vec<crate::game::artifacts::Operation>>,
    )>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    state.events.triggers.reserve_ids(pending.len())?;
    reserve_event_ids(state, pending.len(), "trigger receipt IDs exhausted")?;
    for (spec, context, source_damage, granted_body) in pending {
        enqueue_granted_discovery(state, event, spec, context, source_damage, granted_body)?;
    }
    Ok(())
}

// CR 603.2d and Panharmonicon ruling 2021-03-19 (row 37381): the entering
// artifact or creature may be controlled by any player; multiplier eligibility
// is governed by the controller of the triggered permanent.
pub(super) fn event_is_artifact_or_creature_entry(
    state: &State,
    cause: EventId,
    context: TriggerContext,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        matches!(
            event_kind_at(state, event),
            Some(EventKind::ZoneChanged {
                origin,
                destination: Zone::Battlefield,
                to: Some(to),
                entry: Some(facts),
                ..
            }) if *origin != Zone::Battlefield
                && expected.is_none_or(|subject| subject == *to)
                && facts.reference == *to
                && (facts.has_type(CardType::Artifact) || facts.has_type(CardType::Creature))
        )
    };
    match context {
        TriggerContext::Entry { permanent } => matches_zone_change(cause, Some(permanent)),
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => false,
    }
}

/// Compute the total additional times a triggered ability triggers under live
/// CR 603.2d static trigger multipliers (`AbilityKind::TriggerMultiplier`).
///
/// Multipliers are additive across all unphased, face-up battlefield permanents
/// controlled by `spec.controller` whose abilities have not been removed
/// (`layers::active_source_abilities`).
pub(super) fn trigger_multiplier_additional_count(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
) -> Result<u32, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(0);
    }
    let Some(trigger_source) = spec.source else {
        return Ok(0);
    };
    let source_on_battlefield = state
        .object(trigger_source)
        .ok()
        .is_some_and(|card| card.zone == Zone::Battlefield);
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    let mut additional: u32 = 0;
    let mut v2_rules: Vec<(ObjectRef, &crate::game::artifacts::TriggerMultiplierRuleV2)> =
        Vec::new();
    let mut cached_entry_match: Option<bool> = None;
    let mut cached_subject_facts: Option<Option<CharacteristicFacts>> = None;

    for &id in state.objects_in(spec.controller, Zone::Battlefield) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.zone != Zone::Battlefield
            || card.controller != spec.controller
            || card.face_down
            || card.phased_out
        {
            continue;
        }
        let mult_ref = card.reference();
        let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
            continue;
        };
        for ability in programs {
            if !host.component_ability_active(state, card, definition, &ability.id) {
                continue;
            }
            let (additional_count, exclude_self, predicate) = match &ability.kind {
                AbilityKind::TriggerMultiplier {
                    additional_count,
                    exclude_self,
                    predicate,
                } => (additional_count, exclude_self, predicate),
                AbilityKind::TriggerMultiplierV2 { rule } => {
                    v2_rules.push((mult_ref, rule));
                    continue;
                }
                _ => continue,
            };
            if *additional_count == 0 || (*exclude_self && trigger_source == mult_ref) {
                continue;
            }
            let applies = match predicate {
                TriggerMultiplierPredicate::ArtifactOrCreatureEnters => {
                    if !source_on_battlefield {
                        false
                    } else {
                        *cached_entry_match.get_or_insert_with(|| {
                            event_is_artifact_or_creature_entry(state, cause, context)
                        })
                    }
                }
                TriggerMultiplierPredicate::AnotherCreatureOfChosenType => {
                    let Some(chosen) = state.chosen_creature_type(mult_ref) else {
                        continue;
                    };
                    let subject_facts = match &cached_subject_facts {
                        Some(cached) => cached.as_ref(),
                        None => {
                            let loaded = if source_on_battlefield {
                                read.current(trigger_source).map_err(facts_error)?
                            } else {
                                state
                                    .events
                                    .departures
                                    .get(trigger_source)
                                    .and_then(|receipt| receipt.effective())
                                    .cloned()
                            };
                            cached_subject_facts = Some(loaded);
                            cached_subject_facts.as_ref().and_then(Option::as_ref)
                        }
                    };
                    subject_facts.is_some_and(|facts| {
                        facts.zone == Zone::Battlefield
                            && facts.controller == spec.controller
                            && facts.has_type(CardType::Creature)
                            && (facts
                                .subtypes
                                .iter()
                                .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
                                || facts.all_creature_types)
                    })
                }
            };
            if applies {
                additional = additional
                    .checked_add(*additional_count)
                    .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
            }
        }
    }
    if !v2_rules.is_empty() {
        let v2_additional =
            trigger_multiplier_v2_additional(host, state, catalog, spec, cause, context, &v2_rules)?;
        additional = additional
            .checked_add(v2_additional)
            .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
    }
    Ok(additional)
}

#[allow(dead_code)]
pub(super) fn w8_has_subtype(facts: &CharacteristicFacts, subtype: &str) -> bool {
    facts
        .subtypes
        .iter()
        .any(|existing| existing.eq_ignore_ascii_case(subtype))
        || (facts.all_creature_types && facts.has_type(CardType::Creature))
}

#[allow(dead_code)]
pub(super) fn w8_is_colorless(facts: &CharacteristicFacts) -> bool {
    !facts
        .colors
        .iter()
        .any(|&color| color != crate::game::artifacts::ManaColor::Colorless)
}

#[allow(dead_code)]
pub(super) fn w8_event_matches_zone_entry(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    predicate: impl Fn(&CharacteristicFacts) -> bool,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        matches!(
            event_kind_at(state, event),
            Some(EventKind::ZoneChanged {
                origin,
                destination: Zone::Battlefield,
                to: Some(to),
                entry: Some(facts),
                ..
            }) if *origin != Zone::Battlefield
                && expected.is_none_or(|subject| subject == *to)
                && facts.reference == *to
                && predicate(facts)
        )
    };
    match context {
        TriggerContext::Entry { permanent } => matches_zone_change(cause, Some(permanent)),
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => match event_kind_at(state, cause) {
            Some(EventKind::ZoneChanged { .. }) => matches_zone_change(cause, None),
            Some(EventKind::ZoneCohort { members }) => members
                .iter()
                .any(|member| matches_zone_change(member.event, Some(member.subject))),
            _ => false,
        },
    }
}

#[allow(dead_code)]
pub(super) fn w8_event_matches_zone_departure(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    destination_filter: impl Fn(Zone) -> bool,
    predicate: impl Fn(&CharacteristicFacts) -> bool,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        match event_kind_at(state, event) {
            Some(EventKind::ZoneChanged {
                from,
                origin: Zone::Battlefield,
                destination,
                details,
                ..
            }) if destination_filter(*destination)
                && expected.is_none_or(|subject| *from == Some(subject)) =>
            {
                let before = details
                    .as_ref()
                    .and_then(|d| d.before.as_ref())
                    .or_else(|| {
                        from.and_then(|obj| state.events.departures.get(obj))
                            .and_then(|receipt| receipt.effective())
                    });
                before.is_some_and(&predicate)
            }
            _ => false,
        }
    };
    match context {
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => match event_kind_at(state, cause) {
            Some(EventKind::ZoneChanged { .. }) => matches_zone_change(cause, None),
            Some(EventKind::ZoneCohort { members }) => members
                .iter()
                .any(|member| matches_zone_change(member.event, Some(member.subject))),
            _ => false,
        },
    }
}

#[allow(dead_code)]
pub(super) fn w8_event_is_creature_dies(state: &State, cause: EventId, context: TriggerContext) -> bool {
    w8_event_matches_zone_departure(
        state,
        cause,
        context,
        |destination| destination == Zone::Graveyard,
        |facts| facts.has_type(CardType::Creature),
    )
}

#[allow(dead_code)]
pub(super) fn w8_event_is_creature_attack(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    controller_filter: Option<SeatId>,
) -> bool {
    let matches_member = |member: &DeclaredAttack| -> bool {
        member.facts.has_type(CardType::Creature)
            && controller_filter.is_none_or(|controller| member.facts.controller == controller)
    };
    match context {
        TriggerContext::Attack {
            declaration,
            member,
            ..
        } if declaration == cause => event_kind_at(state, declaration)
            .and_then(attack_declaration)
            .and_then(|decl| decl.members.get(member as usize))
            .is_some_and(matches_member),
        _ => event_kind_at(state, cause)
            .and_then(attack_declaration)
            .is_some_and(|decl| decl.members.iter().any(matches_member)),
    }
}

#[allow(dead_code)]
pub(super) fn w8_damage_event_is_controlled_combat_damage_player(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    event: EventId,
    controller: SeatId,
) -> Result<bool, EventError> {
    let Some(EventKind::Damage {
        source,
        target: DamageTarget::Player(_),
        dealt,
        combat: true,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(false);
    };
    if *dealt == 0 || source.controller != controller {
        return Ok(false);
    }
    if let Some(is_creature) = source.protection_creature {
        return Ok(is_creature);
    }
    let Some(source_ref) = source.object else {
        return Ok(false);
    };
    if let Some(facts) = read.current(source_ref).map_err(facts_error)?
        && facts.zone == Zone::Battlefield
    {
        return Ok(facts.has_type(CardType::Creature));
    }
    Ok(state
        .events
        .departures
        .get(source_ref)
        .and_then(|receipt| receipt.effective())
        .is_some_and(|facts| facts.has_type(CardType::Creature)))
}

#[allow(dead_code)]
pub(super) fn w8_event_is_controlled_combat_damage_player(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    cause: EventId,
    context: TriggerContext,
    controller: SeatId,
) -> Result<bool, EventError> {
    let event = match context {
        TriggerContext::Damage { event } | TriggerContext::CombatHits { event, .. } => event,
        _ => cause,
    };
    match event_kind_at(state, event) {
        Some(EventKind::Damage { .. }) => {
            w8_damage_event_is_controlled_combat_damage_player(state, read, event, controller)
        }
        Some(EventKind::Combat(CombatEvent::DamageCommitted { damage, .. })) => {
            for &dmg_event in damage {
                if w8_damage_event_is_controlled_combat_damage_player(
                    state, read, dmg_event, controller,
                )? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        _ => Ok(false),
    }
}

#[allow(dead_code)]
pub(super) fn w8_event_is_controlled_instant_or_sorcery_cast(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    cause: EventId,
    context: TriggerContext,
    controller: SeatId,
) -> Result<bool, EventError> {
    let (seat, spell_ref, facts) = match event_kind_at(state, cause) {
        Some(EventKind::SpellCast {
            seat,
            source,
            facts,
            ..
        }) => (*seat, *source, facts.as_ref()),
        _ => return Ok(false),
    };
    if seat != controller {
        return Ok(false);
    }
    if let TriggerContext::Cast { spell, caster } = context
        && (spell != spell_ref || caster != seat)
    {
        return Ok(false);
    }
    let is_instant_or_sorcery = |f: &CharacteristicFacts| {
        f.has_type(CardType::Instant) || f.has_type(CardType::Sorcery)
    };
    if let Some(spell_facts) = facts {
        return Ok(is_instant_or_sorcery(spell_facts));
    }
    Ok(read
        .current(spell_ref)
        .map_err(facts_error)?
        .is_some_and(|spell_facts| is_instant_or_sorcery(&spell_facts)))
}

#[allow(dead_code)]
pub(super) fn w8_event_is_player_draws_card(state: &State, cause: EventId, context: TriggerContext) -> bool {
    let event = match context {
        TriggerContext::Draw { event } => event,
        _ => cause,
    };
    matches!(event_kind_at(state, event), Some(EventKind::CardDrawn { .. }))
}

#[allow(dead_code)]
pub(super) fn w8_is_active_equipment_attached_to(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    equipment: ObjectRef,
    host: ObjectRef,
) -> Result<bool, EventError> {
    let Ok(card) = state.object(equipment) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
        || card.attached_to != Some(AttachmentTarget::Object(host))
    {
        return Ok(false);
    }
    let Some(facts) = read.current(equipment).map_err(facts_error)? else {
        return Ok(false);
    };
    Ok(facts.has_type(CardType::Artifact) && w8_has_subtype(&facts, "equipment"))
}

#[allow(dead_code)]
pub(super) fn w8_permanent_is_equipped(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    permanent: ObjectRef,
) -> Result<bool, EventError> {
    let Ok(card) = state.object(permanent) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    for &attachment in &card.attachments {
        if w8_is_active_equipment_attached_to(state, read, attachment, permanent)? {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Pure additive CR 603.2d evaluator for `game::artifacts::TriggerMultiplierRuleV2`
/// (`ability.static.trigger-participation.v2`).
///
/// Covers all 22 corpus rules including *Katara, the Fearless* (`SourceSubtype`),
/// *Twinflame Travelers* (`AnotherSourceSubtype`), *Echoes of Eternity*
/// (`ColorlessSpellOrAnotherPermanent`), *Harmonic Prodigy* (`ShamanOrAnotherWizard`),
/// *Ancient Greenwarden* (`LandEnters`), and *Cloud, Midgar Mercenary*
/// (`EquippedSourceOrAttachedEquipment`).
///
/// Note on incomplete upstream event/state hooks:
/// - `CastOrCopyInstantSorcery` (*Veyran*): evaluates `EventKind::SpellCast`; spell-copy
///   events will also match once a dedicated copy `EventKind` is emitted.
/// - `CreatureAttacks` with `required_faction: Some(Mardu)` (*Windcrag Siege*): fails
///   closed until `State` stores a distinct Mardu/Jeskai entry designation.
#[allow(dead_code)]
pub fn trigger_multiplier_v2_additional(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    active_rules: &[(ObjectRef, &crate::game::artifacts::TriggerMultiplierRuleV2)],
) -> Result<u32, EventError> {
    use crate::game::artifacts::{TriggerMultiplierFaction, TriggerMultiplierPredicateV2};

    if catalog.schema_version() < 6 || active_rules.is_empty() {
        return Ok(0);
    }
    let Some(trigger_source) = spec.source else {
        return Ok(0);
    };
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    let source_card = state.object(trigger_source).ok();
    let source_is_live_bf = source_card.is_some_and(|card| card.zone == Zone::Battlefield);
    let source_is_live_stack = source_card.is_some_and(|card| card.zone == Zone::Stack);
    let departure = state.events.departures.get(trigger_source);
    let source_facts = if source_is_live_bf || source_is_live_stack {
        read.current(trigger_source).map_err(facts_error)?
    } else {
        departure.and_then(|receipt| receipt.effective()).cloned()
    };
    let Some(source_facts) = source_facts else {
        return Ok(0);
    };
    let source_owner = source_card
        .map(|card| card.owner)
        .or_else(|| departure.map(|receipt| receipt.before.owner));
    let source_was_on_battlefield = source_facts.zone == Zone::Battlefield;
    let source_controlled_permanent =
        source_was_on_battlefield && source_facts.controller == spec.controller;

    let mut additional: u32 = 0;
    let mut cached_any_entry: Option<bool> = None;
    let mut cached_land_entry: Option<bool> = None;
    let mut cached_legendary_or_artifact_etb_ltb: Option<bool> = None;
    let mut cached_creature_dies: Option<bool> = None;
    let mut cached_any_creature_attack: Option<bool> = None;
    let mut cached_controlled_creature_attack: Option<bool> = None;
    let mut cached_controlled_combat_damage_player: Option<bool> = None;
    let mut cached_controlled_instant_sorcery_cast: Option<bool> = None;
    let mut cached_player_draws_card: Option<bool> = None;

    for &(mult_ref, rule_spec) in active_rules {
        let Ok(mult_card) = state.object(mult_ref) else {
            continue;
        };
        if mult_card.zone != Zone::Battlefield
            || mult_card.controller != spec.controller
            || mult_card.face_down
            || mult_card.phased_out
        {
            continue;
        }
        let applies = match rule_spec.rule {
            TriggerMultiplierPredicateV2::AnotherSourceSubtype => {
                source_controlled_permanent
                    && trigger_source != mult_ref
                    && rule_spec
                        .subtype
                        .as_deref()
                        .is_some_and(|sub| w8_has_subtype(&source_facts, sub))
            }
            TriggerMultiplierPredicateV2::BorrowedPermanentSource => {
                source_controlled_permanent
                    && source_owner.is_some_and(|owner| owner != spec.controller)
            }
            TriggerMultiplierPredicateV2::CastOrCopyInstantSorcery => {
                if !source_controlled_permanent {
                    false
                } else {
                    match cached_controlled_instant_sorcery_cast {
                        Some(cached) => cached,
                        None => {
                            let value = w8_event_is_controlled_instant_or_sorcery_cast(
                                state,
                                &read,
                                cause,
                                context,
                                spec.controller,
                            )?;
                            cached_controlled_instant_sorcery_cast = Some(value);
                            value
                        }
                    }
                }
            }
            TriggerMultiplierPredicateV2::ColorlessSpellOrAnotherPermanent => {
                source_facts.controller == spec.controller
                    && w8_is_colorless(&source_facts)
                    && (source_facts.zone == Zone::Stack
                        || (source_facts.zone == Zone::Battlefield && trigger_source != mult_ref))
            }
            TriggerMultiplierPredicateV2::ControlledCombatDamagePlayer => {
                if !source_controlled_permanent {
                    false
                } else {
                    match cached_controlled_combat_damage_player {
                        Some(cached) => cached,
                        None => {
                            let value = w8_event_is_controlled_combat_damage_player(
                                state,
                                &read,
                                cause,
                                context,
                                spec.controller,
                            )?;
                            cached_controlled_combat_damage_player = Some(value);
                            value
                        }
                    }
                }
            }
            TriggerMultiplierPredicateV2::ControlledCreatureAttacks => {
                source_controlled_permanent
                    && *cached_controlled_creature_attack.get_or_insert_with(|| {
                        w8_event_is_creature_attack(state, cause, context, Some(spec.controller))
                    })
            }
            TriggerMultiplierPredicateV2::ControlledEnteringLandOrSubtype => {
                source_controlled_permanent
                    && rule_spec.subtype.as_deref().is_some_and(|sub| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.controller == spec.controller
                                && (facts.has_type(CardType::Land) || w8_has_subtype(facts, sub))
                        })
                    })
            }
            TriggerMultiplierPredicateV2::ControlledPermanentSource => source_controlled_permanent,
            TriggerMultiplierPredicateV2::CreatureAttacks => {
                if !source_controlled_permanent {
                    false
                } else {
                    let faction_ok = match rule_spec.required_faction {
                        None => true,
                        // Fail closed until `State` stores a distinct Mardu/Jeskai designation
                        // separate from `SiegeMode::{Khans, Dragons}`.
                        Some(TriggerMultiplierFaction::Mardu) => false,
                    };
                    faction_ok
                        && *cached_any_creature_attack.get_or_insert_with(|| {
                            w8_event_is_creature_attack(state, cause, context, None)
                        })
                }
            }
            TriggerMultiplierPredicateV2::CreatureDies => {
                source_controlled_permanent
                    && *cached_creature_dies
                        .get_or_insert_with(|| w8_event_is_creature_dies(state, cause, context))
            }
            TriggerMultiplierPredicateV2::EnteringSubtype => {
                source_controlled_permanent
                    && rule_spec.subtype.as_deref().is_some_and(|sub| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.controller == spec.controller && w8_has_subtype(facts, sub)
                        })
                    })
            }
            TriggerMultiplierPredicateV2::EquippedCreatureSource => {
                if !source_was_on_battlefield {
                    false
                } else if source_is_live_bf {
                    mult_card.attached_to == Some(AttachmentTarget::Object(trigger_source))
                } else {
                    departure.is_some_and(|receipt| receipt.had_attachment(mult_ref))
                }
            }
            TriggerMultiplierPredicateV2::EquippedSourceOrAttachedEquipment => {
                if !source_was_on_battlefield
                    || !w8_permanent_is_equipped(state, &read, mult_ref)?
                {
                    false
                } else if trigger_source == mult_ref {
                    true
                } else if source_is_live_bf {
                    w8_is_active_equipment_attached_to(state, &read, trigger_source, mult_ref)?
                } else {
                    source_facts.has_type(CardType::Artifact)
                        && w8_has_subtype(&source_facts, "equipment")
                        && departure.is_some_and(|receipt| {
                            receipt.was_attached_to(AttachmentTarget::Object(mult_ref))
                        })
                }
            }
            TriggerMultiplierPredicateV2::LandEnters => {
                source_controlled_permanent
                    && *cached_land_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.has_type(CardType::Land)
                        })
                    })
            }
            TriggerMultiplierPredicateV2::LegendaryCreatureSource => {
                source_controlled_permanent
                    && source_facts.legendary
                    && source_facts.has_type(CardType::Creature)
            }
            TriggerMultiplierPredicateV2::LegendaryOrArtifactEntersLeaves => {
                source_controlled_permanent
                    && *cached_legendary_or_artifact_etb_ltb.get_or_insert_with(|| {
                        let matches_card = |facts: &CharacteristicFacts| {
                            facts.legendary || facts.has_type(CardType::Artifact)
                        };
                        w8_event_matches_zone_entry(state, cause, context, matches_card)
                            || w8_event_matches_zone_departure(
                                state,
                                cause,
                                context,
                                |dest| dest != Zone::Battlefield,
                                matches_card,
                            )
                    })
            }
            TriggerMultiplierPredicateV2::NinjaCreatureSource => {
                source_controlled_permanent
                    && source_facts.has_type(CardType::Creature)
                    && w8_has_subtype(&source_facts, "ninja")
            }
            TriggerMultiplierPredicateV2::PermanentEnters => {
                source_controlled_permanent
                    && *cached_any_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |_| true)
                    })
            }
            TriggerMultiplierPredicateV2::PlayerDrawsCard => {
                source_controlled_permanent
                    && *cached_player_draws_card
                        .get_or_insert_with(|| w8_event_is_player_draws_card(state, cause, context))
            }
            TriggerMultiplierPredicateV2::PowerAtMostTwoCreatureSource => {
                source_controlled_permanent
                    && source_facts.has_type(CardType::Creature)
                    && source_facts.power.is_some_and(|power| power <= 2)
            }
            TriggerMultiplierPredicateV2::ShamanOrAnotherWizard => {
                source_controlled_permanent
                    && (w8_has_subtype(&source_facts, "shaman")
                        || (trigger_source != mult_ref && w8_has_subtype(&source_facts, "wizard")))
            }
            TriggerMultiplierPredicateV2::SourceSubtype => {
                source_controlled_permanent
                    && rule_spec
                        .subtype
                        .as_deref()
                        .is_some_and(|sub| w8_has_subtype(&source_facts, sub))
            }
        };
        if applies {
            additional = additional
                .checked_add(1)
                .ok_or(EventError::Invalid("trigger multiplier v2 overflow"))?;
        }
    }
    Ok(additional)
}

/// Pure additive CR 603.2 evaluator for `game::artifacts::TriggerProhibitionRule`
/// (`ability.static.trigger-prohibition.v2`).
///
/// Suppresses matching ETB/LTB/dies triggers for *Torpor Orb*, *Hushwing Gryff*,
/// *Tocatli Honor Guard*, *Doorkeeper Thrull*, *Karn, Argent Defender*, *Hushbringer*,
/// and *Elesh Norn, Mother of Machines*.
#[allow(dead_code)]
pub fn trigger_prohibition_blocks(
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    active_rules: &[(ObjectRef, &crate::game::artifacts::TriggerProhibitionRule)],
) -> bool {
    use crate::game::artifacts::TriggerProhibitionKind;

    if catalog.schema_version() < 6 || active_rules.is_empty() {
        return false;
    }
    let source_is_permanent = spec.source.is_some_and(|source| {
        state
            .object(source)
            .ok()
            .is_some_and(|card| card.zone == Zone::Battlefield)
            || state
                .events
                .departures
                .get(source)
                .is_some_and(|receipt| receipt.before.origin == Zone::Battlefield)
    });

    let mut cached_any_permanent_entry: Option<bool> = None;
    let mut cached_creature_entry: Option<bool> = None;
    let mut cached_artifact_or_creature_entry: Option<bool> = None;
    let mut cached_creature_dies: Option<bool> = None;

    for &(prohibitor_ref, rule_spec) in active_rules {
        let Ok(prohibitor) = state.object(prohibitor_ref) else {
            continue;
        };
        if prohibitor.zone != Zone::Battlefield || prohibitor.face_down || prohibitor.phased_out {
            continue;
        }
        let blocked = match rule_spec.rule {
            TriggerProhibitionKind::PreventArtifactCreatureEnters => {
                *cached_artifact_or_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Artifact) || facts.has_type(CardType::Creature)
                    })
                })
            }
            TriggerProhibitionKind::PreventCreatureEnters => {
                *cached_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Creature)
                    })
                })
            }
            TriggerProhibitionKind::PreventCreatureEntersDies => {
                *cached_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Creature)
                    })
                }) || *cached_creature_dies
                    .get_or_insert_with(|| w8_event_is_creature_dies(state, cause, context))
            }
            TriggerProhibitionKind::PreventOpponentPermanentEnters => {
                source_is_permanent
                    && spec.controller != prohibitor.controller
                    && *cached_any_permanent_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |_| true)
                    })
            }
        };
        if blocked {
            return true;
        }
    }
    false
}

pub(super) fn trigger_is_prohibited(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    let mut active_rules: Vec<(ObjectRef, &crate::game::artifacts::TriggerProhibitionRule)> =
        Vec::new();
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let Some(card) = state.card(id) else {
                continue;
            };
            if card.zone != Zone::Battlefield || card.face_down || card.phased_out {
                continue;
            }
            let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                continue;
            };
            for ability in programs {
                if !host.component_ability_active(
                    state,
                    card,
                    definition,
                    &ability.id,
                ) {
                    continue;
                }
                if let AbilityKind::TriggerProhibition { rule } = &ability.kind {
                    active_rules.push((card.reference(), rule));
                }
            }
        }
    }
    Ok(trigger_prohibition_blocks(
        state,
        catalog,
        spec,
        cause,
        context,
        &active_rules,
    ))
}

pub fn enqueue_discovery_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
) -> Result<(), EventError> {
    enqueue_granted_discovery_with_multipliers(host, 
        state,
        catalog,
        event,
        spec,
        context,
        source_damage,
        multipliable,
        None,
    )
}

#[allow(clippy::too_many_arguments)]
pub(super) fn enqueue_granted_discovery_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
) -> Result<(), EventError> {
    if trigger_is_prohibited(host, state, catalog, &spec, event, context)? {
        return Ok(());
    }
    let additional = if multipliable {
        trigger_multiplier_additional_count(host, state, catalog, &spec, event, context)?
    } else {
        0
    };
    let copies = 1usize
        .checked_add(
            usize::try_from(additional)
                .map_err(|_| EventError::Invalid("trigger multiplier overflow"))?,
        )
        .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
    state.events.triggers.reserve_ids(copies)?;
    reserve_event_ids(state, copies, "trigger receipt IDs exhausted")?;
    for _ in 0..copies {
        enqueue_granted_discovery(
            state,
            event,
            spec.clone(),
            context,
            source_damage,
            granted_body.clone(),
        )?;
    }
    Ok(())
}

pub fn enqueue_discoveries_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>, bool)>,
) -> Result<(), EventError> {
    enqueue_granted_discoveries_with_multipliers(host, 
        state,
        catalog,
        event,
        pending
            .into_iter()
            .map(|(spec, context, source_damage, multipliable)| {
                (spec, context, source_damage, multipliable, None)
            })
            .collect(),
    )
}

pub(super) fn enqueue_granted_discoveries_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    pending: Vec<(
        TriggerSpec,
        TriggerContext,
        Option<DamageSource>,
        bool,
        Option<Vec<crate::game::artifacts::Operation>>,
    )>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    let mut expanded = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, multipliable, granted_body) in pending {
        if trigger_is_prohibited(host, state, catalog, &spec, event, context)? {
            continue;
        }
        let additional = if multipliable {
            trigger_multiplier_additional_count(host, state, catalog, &spec, event, context)?
        } else {
            0
        };
        let copies = 1usize
            .checked_add(
                usize::try_from(additional)
                    .map_err(|_| EventError::Invalid("trigger multiplier overflow"))?,
            )
            .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
        for _ in 0..copies {
            expanded.push((spec.clone(), context, source_damage, granted_body.clone()));
        }
    }
    enqueue_granted_discoveries(state, event, expanded)
}

