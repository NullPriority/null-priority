use super::*;

pub(super) struct ExploitSourceFacts {
    definition: crate::game::artifacts::CardId,
    owner: SeatId,
    controller: SeatId,
    source_damage: Option<DamageSource>,
}

pub(super) fn validate_exploit_sacrifice(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    sacrificed: ObjectRef,
    controller: SeatId,
    zone_event: EventId,
) -> Result<Option<ExploitSourceFacts>, EventError> {
    let Some(EventKind::ZoneChanged {
        from: Some(from),
        origin: Zone::Battlefield,
        destination,
        details: Some(details),
        ..
    }) = event_kind_at(state, zone_event)
    else {
        return Err(EventError::Invalid(
            "exploit receipt does not cite a committed battlefield departure",
        ));
    };
    if *from != sacrificed || *destination == Zone::Battlefield {
        return Err(EventError::Invalid(
            "exploit receipt does not match the sacrificed creature departure",
        ));
    }
    let Some(before) = details.before.as_ref() else {
        return Err(EventError::Invalid(
            "exploit receipt is missing pre-departure creature facts",
        ));
    };
    if before.reference != sacrificed
        || before.zone != Zone::Battlefield
        || before.controller != controller
        || !before.has_type(CardType::Creature)
    {
        return Err(EventError::Invalid(
            "exploit receipt does not cite a sacrificed creature controlled by the actor",
        ));
    }
    if !state.player(controller)?.in_game {
        return Ok(None);
    }
    if source == sacrificed {
        // CR 702.110b/c: sacrificing the exploiting creature itself still
        // triggers its own "When this creature exploits a creature" ability.
        let Some(card) = state.card(sacrificed.id) else {
            return Ok(None);
        };
        let owner = details
            .participants
            .map(|p| p.owner)
            .unwrap_or(card.owner);
        let source_damage = Some(DamageSource::from_facts_for_catalog(
            before,
            details.commander.map(|c| c.designation),
            catalog,
        ));
        return Ok(Some(ExploitSourceFacts {
            definition: card.definition.clone(),
            owner,
            controller: before.controller,
            source_damage,
        }));
    }
    let Ok(card) = state.object(source) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || card.controller != controller
    {
        return Ok(None);
    }
    let source_damage = damage_source_for_object(host, state, catalog, source)?;
    Ok(Some(ExploitSourceFacts {
        definition: card.definition.clone(),
        owner: card.owner,
        controller: card.controller,
        source_damage,
    }))
}

/// Emit `EventKind::BecameMonstrous` and enqueue matching
/// `Timing::SelfBecameMonstrous` triggers when a permanent transitions from
/// `!monstrous` to `monstrous` (CR 701.31a).
///
/// Returns `Ok(None)` without emitting when schema version is below 6, when
/// the permanent is not live on the battlefield, when it is not marked
/// monstrous, or when this exact incarnation has already emitted
/// `EventKind::BecameMonstrous`.
pub fn publish_became_monstrous(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    amount: u32,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    if !state.is_monstrous(permanent) {
        return Ok(None);
    }
    let already_emitted = crate::events::journal(state).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::BecameMonstrous { permanent: prev, .. } if prev == permanent
        )
    });
    if already_emitted {
        return Ok(None);
    }
    let Ok(card) = state.object(permanent) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(None);
    }
    let controller = card.controller;
    let owner = card.owner;
    let definition_id = card.definition.clone();
    let monstrous_event = emit(
        state,
        EventKind::BecameMonstrous {
            permanent,
            controller,
            amount,
        },
    )?;
    let Some(definition) = catalog.card(&definition_id) else {
        return Ok(Some(monstrous_event));
    };
    let observer = Observer {
        source: permanent,
        owner,
        controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !host.matches_self_became_monstrous(subscription, observer, controller, permanent) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(monstrous_event));
    }
    let source_damage = damage_source_for_object(host, state, catalog, permanent)?;
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(permanent),
                    controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(host, state, catalog, monstrous_event, pending)?;
    Ok(Some(monstrous_event))
}

pub fn bound_self_became_monstrous_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, crate::events::Timing::SelfBecameMonstrous)
    {
        return Ok(false);
    }
    let Some(EventKind::BecameMonstrous {
        permanent,
        controller,
        ..
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *permanent != source || *controller != trigger.controller {
        return Ok(false);
    }
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(*controller);
    Ok(host.matches_self_became_monstrous(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *permanent,
    ))
}

/// Emit `EventKind::PermanentExerted` and enqueue only the matching linked
/// `Timing::SelfExerted` trigger(s) for `permanent` (CR 701.39).
pub fn publish_exerted(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    linked_program: &str,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    if linked_program.is_empty() || linked_program != linked_program.trim() {
        return Ok(None);
    }
    let Ok(card) = state.object(permanent) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(None);
    }
    let controller = card.controller;
    let owner = card.owner;
    let definition_id = card.definition.clone();
    let exert_event = emit(
        state,
        EventKind::PermanentExerted {
            permanent,
            controller,
            linked_program: linked_program.to_owned(),
        },
    )?;
    let Some(definition) = catalog.card(&definition_id) else {
        return Ok(Some(exert_event));
    };
    let observer = Observer {
        source: permanent,
        owner,
        controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !host.matches_self_exerted(subscription, observer, controller, permanent, linked_program) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(exert_event));
    }
    let source_damage = damage_source_for_object(host, state, catalog, permanent)?;
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(permanent),
                    controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(host, state, catalog, exert_event, pending)?;
    Ok(Some(exert_event))
}

pub fn bound_self_exerted_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, crate::events::Timing::SelfExerted { .. })
    {
        return Ok(false);
    }
    let Some(EventKind::PermanentExerted {
        permanent,
        controller,
        linked_program,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *permanent != source || *controller != trigger.controller {
        return Ok(false);
    }
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(*controller);
    Ok(host.matches_self_exerted(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *permanent,
        linked_program,
    ))
}

/// Emit `EventKind::Exploited` and enqueue matching `Timing::SelfExploited`
/// triggers for a committed exploit sacrifice (CR 702.110b/c).
///
/// Returns `Ok(None)` without emitting when schema version is below 6 or when
/// the exploiting source had already left the battlefield (or phased out /
/// turned face down) before resolution.
pub fn publish_exploited(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    sacrificed: ObjectRef,
    controller: SeatId,
    zone_event: EventId,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    let Some(facts) =
        validate_exploit_sacrifice(host, state, catalog, source, sacrificed, controller, zone_event)?
    else {
        return Ok(None);
    };
    let exploit_event = emit_caused(
        state,
        zone_event,
        EventKind::Exploited {
            source,
            sacrificed,
            controller,
            zone_event,
        },
    )?;
    publish_exploited_subscribers(host, state, catalog, exploit_event, source, facts)?;
    Ok(Some(exploit_event))
}

pub(super) fn publish_exploited_subscribers(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    exploit_event: EventId,
    source: ObjectRef,
    facts: ExploitSourceFacts,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(definition) = catalog.card(&facts.definition) else {
        return Ok(());
    };
    let observer = Observer {
        source,
        owner: facts.owner,
        controller: facts.controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !host.matches_self_exploited(subscription, observer, facts.controller, source) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(source))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(());
    }
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(source),
                    controller: observer.controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                facts.source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(host, state, catalog, exploit_event, pending)
}

pub fn bound_self_exploited_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 || !matches!(subscription.timing, crate::events::Timing::SelfExploited)
    {
        return Ok(false);
    }
    let Some(EventKind::Exploited {
        source: ev_source,
        sacrificed,
        controller,
        zone_event,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *ev_source != source || *controller != trigger.controller {
        return Ok(false);
    }
    let Some(EventKind::ZoneChanged {
        from: Some(from),
        origin: Zone::Battlefield,
        destination,
        details: Some(details),
        ..
    }) = event_kind_at(state, *zone_event)
    else {
        return Ok(false);
    };
    if *from != *sacrificed || *destination == Zone::Battlefield {
        return Ok(false);
    }
    let Some(before) = details.before.as_ref() else {
        return Ok(false);
    };
    if before.reference != *sacrificed
        || before.zone != Zone::Battlefield
        || before.controller != *controller
        || !before.has_type(CardType::Creature)
    {
        return Ok(false);
    }
    let owner = details
        .participants
        .map(|p| p.owner)
        .or_else(|| state.card(source.id).map(|card| card.owner))
        .unwrap_or(*controller);
    Ok(host.matches_self_exploited(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *ev_source,
    ))
}

pub(super) fn land_played_origin_and_legendary(
    state: &State,
    land: ObjectRef,
    before_event: Option<EventId>,
) -> (Zone, Option<bool>) {
    for row in crate::events::journal(state).iter().rev() {
        if before_event.is_some_and(|limit| row.id.0 >= limit.0) {
            continue;
        }
        if let EventKind::ZoneChanged {
            origin,
            destination: Zone::Battlefield,
            to: Some(to),
            entry,
            ..
        } = &row.kind
            && *to == land
        {
            return (*origin, entry.as_ref().map(|facts| facts.legendary));
        }
    }
    (Zone::Hand, None)
}

pub(super) fn publish_land_played_subscribers(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    land_event: EventId,
    actor: SeatId,
    land: ObjectRef,
    origin: Zone,
    legendary: bool,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for card in state.battlefield() {
            if !state.player(card.controller)?.in_game {
                continue;
            }
            let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                continue;
            };
            let observer = Observer {
                source: card.reference(),
                owner: card.owner,
                controller: card.controller,
                zone: Zone::Battlefield,
            };
            for ability in programs {
                if !host.station_ability_active(card, definition, &ability.id)
                    || !host.component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    )
                {
                    continue;
                }
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                for subscription in event.subscriptions() {
                    if !host.matches_land_played(subscription, observer, actor, land, origin, legendary)
                    {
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
                    let source_damage =
                        damage_source_for_object(host, state, catalog, observer.source)?;
                    pending.push((
                        TriggerSpec {
                            source: Some(observer.source),
                            controller: observer.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::None,
                        source_damage,
                        false,
                    ));
                }
            }
        }
    }
    if pending.is_empty() {
        return Ok(());
    }
    enqueue_discoveries_with_multipliers(host, state, catalog, land_event, pending)
}

pub fn observes_transformation(host: &dyn EventOccurrencesHost, 
    subscription: &crate::events::Subscription,
    source: ObjectRef,
    controller: SeatId,
    after: &CharacteristicFacts,
    transformed_face: Option<&str>,
) -> bool {
    subscription.source == crate::events::SourceRoster::Battlefield && match &subscription.timing {
        crate::events::Timing::Transformed { predicate } => {
            host.matches_facts(after, predicate, MatchContext { source: Some(source), controller })
        }
        crate::events::Timing::SourceTransformedInto { name } => {
            source == after.reference && controller == after.controller
                && transformed_face == Some(name.as_str())
        }
        _ => false,
    }
}

pub(super) fn observed_transform_face_programs<'a>(
    definition: &'a CardDefinition,
    face: crate::game::state::FaceState,
    facts: &CharacteristicFacts,
) -> Option<(&'a str, &'a [AbilityDefinition])> {
    let (name, programs) = definition.transform_face_programs(face)?;
    let presented = if face.is_back() { name } else { definition.name.as_str() };
    (facts.name == presented || facts.name == name).then_some((name, programs))
}

pub fn publish_transformation(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    before: CharacteristicFacts,
    from_face: crate::game::state::FaceState,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    let object = before.reference;
    let to_face = state.face_state(object).ok_or(EventError::Invalid(
        "transformed permanent no longer has its committed incarnation",
    ))?;
    let after = host.current_characteristics(state, catalog, object)
        .map_err(facts_error)?
        .ok_or(EventError::Invalid("transformed permanent lacks committed facts"))?;
    if from_face.toggled() != to_face || after.zone != Zone::Battlefield
        || before.zone != Zone::Battlefield || before.controller != after.controller
    {
        return Err(EventError::Invalid("invalid transformation before/after facts"));
    }
    let transformed_face = {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        source_programs(&read, catalog, state.object(object)?)?
            .and_then(|(definition, _)| observed_transform_face_programs(definition, to_face, &after))
            .map(|(name, _)| name.to_owned())
    };
    let committed = EventKind::PermanentTransformed {
        before,
        after: after.clone(),
        from_face,
        to_face,
    };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, committed)?,
        None => emit(state, committed)?,
    };
    publish_timing_subscribers_with_read(host, 
        state, catalog, event, &[Zone::Battlefield],
        |_, _, subscription, observer| {
            Ok(observes_transformation(host, 
                subscription, observer.source, observer.controller, &after, transformed_face.as_deref(),
            ).then_some(TriggerContext::None))
        },
    )
}

pub(super) fn bound_land_played_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, crate::events::Timing::LandPlayed { .. })
    {
        return Ok(false);
    }
    let Some(EventKind::LandPlayed { seat, land }) = event_kind_at(state, trigger.cause) else {
        return Ok(false);
    };
    let (origin, entry_legendary) =
        land_played_origin_and_legendary(state, *land, Some(trigger.cause));
    let legendary = match entry_legendary {
        Some(flag) => flag,
        None => host.current_characteristics(state, catalog, *land)
            .map_err(facts_error)?
            .is_some_and(|facts| facts.legendary),
    };
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(trigger.controller);
    Ok(host.matches_land_played(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *seat,
        *land,
        origin,
        legendary,
    ))
}

pub fn publish_discard_subscribers(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let (owner, opponents) = host.discard_receipt(state, event)
        .ok_or(EventError::Invalid("discard action differs from retained members"))?;
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok((subscription.cardinality == crate::events::Cardinality::OneOrMore
            && host.matches_discard(subscription, observer, owner))
            .then_some(TriggerContext::Discard { event }))
    })?;
    let mut pending = Vec::new();
    for source in opponents {
        let Ok(card) = state.object(source) else { continue };
        if card.owner != owner || card.face_down || card.phased_out {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else { continue };
        for ability in &definition.abilities {
            if !matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::SelfDiscardedByOpponentEffect
            }) {
                continue;
            }
            pending.push((
                TriggerSpec {
                    source: Some(source),
                    controller: owner,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::Discard { event },
                damage_source_for_object(host, state, catalog, source)?,
                true,
            ));
        }
    }
    enqueue_discoveries_with_multipliers(host, state, catalog, event, pending)
}

pub(super) fn publish_card_discarded_legacy(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let Some((owner, discarded_facts)) = discard_member_facts(host, state, catalog, event)? else {
        return Ok(());
    };
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("discard trigger roster is stale"))?;
                let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                    continue;
                };
                let reference = card.reference();
                let relative = MatchContext {
                    controller: card.controller,
                    source: Some(reference),
                };
                let mut matched = Vec::new();
                for ability in programs {
                    if !host.station_ability_active(
                        card,
                        definition,
                        &ability.id,
                    ) || !host.component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ) {
                        continue;
                    }
                    let AbilityKind::Triggered {
                        event: TriggerEvent::CardDiscarded { player, predicate },
                    } = &ability.kind
                    else {
                        continue;
                    };
                    if player.matches(card.controller, owner)
                        && predicate.as_ref().is_none_or(|pred| {
                            discarded_facts
                                .as_ref()
                                .is_some_and(|facts| host.matches_facts(facts, pred, relative))
                        })
                    {
                        matched.push(ability);
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(host, state, catalog, reference)?;
                for ability in matched {
                    pending.push((
                        TriggerSpec {
                            source: Some(reference),
                            controller: card.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::Discard { event },
                        source_damage,
                    ));
                }
            }
        }
        if catalog.schema_version() >= 6
            && let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to: Some(discarded),
                ..
            }) = event_kind_at(state, event)
            && let Ok(card) = state.object(*discarded)
            && card.zone == Zone::Graveyard
            && !card.face_down
            && !card.phased_out
            && state.player(card.owner)?.in_game
            && let Some(definition) = catalog.card(&card.definition)
        {
            let mut self_matched = Vec::new();
            for ability in &definition.abilities {
                if matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfCardDiscarded
                    }
                ) {
                    self_matched.push(ability);
                }
            }
            if !self_matched.is_empty() {
                let source_damage = damage_source_for_object(host, state, catalog, *discarded)?;
                for ability in self_matched {
                    pending.push((
                        TriggerSpec {
                            source: Some(*discarded),
                            controller: card.owner,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::Discard { event },
                        source_damage,
                    ));
                }
            }
        }
    }
    enqueue_discoveries_with_multipliers(host, 
        state,
        catalog,
        event,
        pending
            .into_iter()
            .map(|(spec, context, source_damage)| (spec, context, source_damage, true))
            .collect(),
    )
}

pub fn publish_prior_zone_subscriptions(
    host: &dyn EventOccurrencesHost, state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    publish_zone_windows(host, state, None, before, Vec::new(), events, |_, _, _| Ok(true))
}

pub(super) fn publish_zone_windows(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: Option<&Catalog>,
    before: ZoneBeforeWindow,
    after: Vec<ZoneObserver>,
    events: &[EventId],
    mut admit: impl FnMut(&State, &ZoneObserver, &[crate::events::BoundMember]) -> Result<bool, EventError>,
) -> Result<(), EventError> {
    let (pending, dies_pending) = {
        let members = events
            .iter()
            .map(|&event| {
                let mut member = zone_member_at(state, event).ok_or(EventError::Invalid(
                    "zone cohort has an absent actual member",
                ))?;
                if member.equipped.is_none()
                    && let Some(EventKind::ZoneChanged {
                        from: Some(prior),
                        origin: Zone::Battlefield,
                        ..
                    }) = event_kind(state, event)
                {
                    member.equipped = before.equipped(*prior);
                }
                Ok(member)
            })
            .collect::<Result<Vec<_>, EventError>>()?;
        let mut pending = Vec::new();
        for observer in before.observers.into_iter().chain(after) {
            let contexts = match_zone_subscription_batch(host, 
                state,
                catalog,
                &observer.subscription,
                observer.source,
                observer.subscription.window(),
                events,
                &members,
            )?;
            for context in contexts {
                let SubscriptionContext::Zone { members } = context else {
                    return Err(EventError::Invalid(
                        "zone matcher produced another occurrence kind",
                    ));
                };
                if !admit(state, &observer, &members)? {
                    continue;
                }
                pending.push((
                    observer.source,
                    observer.card.clone(),
                    observer.ability.clone(),
                    observer.subscription.limit,
                    observer.source_damage,
                    observer.old_entry_wire,
                    observer.granted_body.clone(),
                    members,
                ));
            }
        }
        let mut dies_pending = Vec::new();
        if !before.dies_observers.is_empty() {
            for &event in events {
                let Some(EventKind::ZoneChanged {
                    from: Some(prior),
                    origin: Zone::Battlefield,
                    destination: Zone::Graveyard,
                    ..
                }) = event_kind_at(state, event)
                else {
                    continue;
                };
                let Some(receipt) = crate::events::departures::departure(state, *prior) else {
                    continue;
                };
                if receipt.event != event {
                    continue;
                }
                for observer in &before.dies_observers {
                    let intervening_ok = match &observer.intervening {
                        Some(condition) => match catalog {
                            Some(catalog) => condition.holds(
                                host,
                                state,
                                catalog,
                                MatchContext {
                                    controller: observer.source.controller,
                                    source: Some(observer.source.source),
                                },
                            )?,
                            None => false,
                        },
                        None => true,
                    };
                    if intervening_ok
                        && host.matches_dies_observer_with_chosen_type(
                            receipt,
                            observer.source,
                            &observer.filter,
                            receipt.counters_before(),
                            observer.chosen_creature_type.as_deref(),
                        )
                        && observer.filter.matches_damage_history(
                            &state.damage_pairs_this_turn,
                            observer.source.source,
                            *prior,
                        )
                    {
                        dies_pending.push((
                            observer.source,
                            observer.card.clone(),
                            observer.ability.clone(),
                            observer.source_damage,
                            event,
                            *prior,
                        ));
                    }
                }
            }
        }
        (pending, dies_pending)
    };
    for (source, card, ability, damage, cause, subject) in dies_pending {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        if let Some(catalog) = catalog {
            enqueue_discovery_with_multipliers(host, 
                state,
                catalog,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                TriggerContext::SubscribedZone {
                    subject,
                    event: cause,
                },
                damage,
                true,
            )?;
        } else {
            enqueue_discovery(
                state,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                TriggerContext::SubscribedZone {
                    subject,
                    event: cause,
                },
                damage,
            )?;
        }
    }
    for (source, card, ability, limit, damage, old_wire, granted_body, members) in pending {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        if !claim_observer_limit(state, limit, source, &ability)? {
            continue;
        }
        let first = *members
            .first()
            .ok_or(EventError::Invalid("empty matching zone occurrence"))?;
        let (cause, context) = if old_wire {
            (
                first.event,
                TriggerContext::Entry {
                    permanent: first.subject,
                },
            )
        } else {
            let cause = if members.len() > 1 {
                emit_caused(state, first.event, EventKind::ZoneCohort { members })?
            } else {
                first.event
            };
            (
                cause,
                TriggerContext::SubscribedZone {
                    subject: first.subject,
                    event: cause,
                },
            )
        };
        if let Some(catalog) = catalog {
            enqueue_granted_discovery_with_multipliers(host, 
                state,
                catalog,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                context,
                damage,
                limit.is_none(),
                granted_body,
            )?;
        } else {
            enqueue_granted_discovery(
                state,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                context,
                damage,
                granted_body,
            )?;
        }
    }
    Ok(())
}

pub(super) fn matches_zone_receipt(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    event: EventId,
    subject: ObjectRef,
    subscription: &crate::events::Subscription,
    observer: Observer,
) -> Result<bool, EventError> {
    let mut members = Vec::new();
    let claimed = match event_kind(state, event) {
        Some(EventKind::ZoneCohort { members: ids }) => {
            for claim in ids {
                members.push(
                    zone_member_at(state, claim.event)
                        .ok_or(EventError::Invalid("zone cohort lost an actual member"))?,
                );
            }
            ids.clone()
        }
        Some(EventKind::ZoneChanged { .. }) => {
            let Some(row) = zone_member_at(state, event) else {
                return Ok(false);
            };
            members.push(row);
            vec![crate::events::BoundMember { event, subject }]
        }
        _ => return Ok(false),
    };
    let event_ids: Vec<EventId> = claimed.iter().map(|claim| claim.event).collect();
    let expected = match_zone_subscription_batch(host, 
        state,
        Some(catalog),
        subscription,
        observer,
        subscription.window(),
        &event_ids,
        &members,
    )?;
    Ok(claimed
        .first()
        .is_some_and(|first| first.subject == subject)
        && expected == vec![SubscriptionContext::Zone { members: claimed }])
}
