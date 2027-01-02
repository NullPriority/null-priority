use super::*;

pub fn capture_entry(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    Ok(host.current_characteristics(state, catalog, reference)
        .map_err(facts_error)?
        .filter(|facts| facts.zone == Zone::Battlefield))
}

pub(super) struct ZoneObserver {
    pub(super) source: Observer,
    pub(super) card: String,
    pub(super) ability: String,
    pub(super) subscription: crate::events::Subscription,
    pub(super) old_entry_wire: bool,
    pub(super) source_damage: Option<DamageSource>,
    pub(super) granted_body: Option<Vec<crate::game::artifacts::Operation>>,
}

pub(super) fn zone_observers(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    window: ObservationWindow,
) -> Result<Vec<ZoneObserver>, EventError> {
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    for card in state.battlefield() {
        if !state.player(card.controller)?.in_game {
            continue;
        }
        let printed = active_programs(&read, catalog, card)?;
        let granted = active_granted_trigger_programs(&read, catalog, card)?;
        if printed.is_none() && granted.is_empty() {
            continue;
        }
        let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
        let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
        for (ability, is_granted) in printed_programs
            .iter()
            .map(|ability| (ability, false))
            .chain(granted.iter().map(|ability| (ability, true)))
        {
            if !is_granted
                && let Some((definition, _)) = printed
                && (!host.station_ability_active(card, definition, &ability.id)
                    || !host.component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ))
            {
                continue;
            }
            if !is_granted && !source_trigger_enabled(host, state, catalog, card, printed_programs, &ability.id)? { continue; }
            let AbilityKind::Triggered { event } = &ability.kind else {
                continue;
            };
            let legacy = normalize_shipped_entry(event);
            for subscription in
                event
                    .subscriptions()
                    .iter()
                    .chain(legacy.iter())
                    .filter(|subscription| {
                        (matches!(
                            subscription.timing,
                            crate::events::Timing::Zone { .. }
                                | crate::events::Timing::ZoneFiltered { .. }
                                | crate::events::Timing::ChosenTypeEntry { .. }
                                | crate::events::Timing::LandEnteredOutsideOwnHand
                                | crate::events::Timing::OwnedAttackingSubtypeDeath { .. }
                                | crate::events::Timing::KickedEntry
                                | crate::events::Timing::FaceDownEntry { .. }
                                | crate::events::Timing::PaidEntryCopyEntry { .. }
                        ) || (catalog.schema_version() >= 6
                            && matches!(
                                subscription.timing,
                                crate::events::Timing::Sacrificed { .. }
                                    | crate::events::Timing::LeaveGraveyard { .. }
                            )))
                            && subscription.window() == window
                    })
            {
                let source = card.reference();
                if !subscription.intervening.as_ref().is_some_and(|cond| {
                    cond.needs_entry_member()
                        || matches!(
                            cond,
                            crate::events::InterveningCondition::SourceEntryCast { .. }
                                | crate::events::InterveningCondition::SourceEntryDeclaredCastCost { .. }
                        )
                })
                    && !condition_holds(host, state, catalog, subscription, card.controller, Some(source))?
                {
                    continue;
                }
                let spec_card = if is_granted {
                    card.definition.clone()
                } else {
                    printed_card_id
                        .unwrap_or(card.definition.as_str())
                        .to_string()
                };
                observers.push(ZoneObserver {
                    source: Observer {
                        source,
                        owner: card.owner,
                        controller: card.controller,
                        zone: card.zone,
                    },
                    card: spec_card,
                    ability: ability.id.clone(),
                    subscription: subscription.clone(),
                    old_entry_wire: legacy.is_some(),
                    source_damage: damage_source_for_object(host, state, catalog, source)?,
                    granted_body: is_granted.then(|| pack_granted_trigger_body(ability)),
                });
            }
        }
    }
    if catalog.schema_version() >= 6 {
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Graveyard) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("zone observer roster is stale"))?;
                if !state.player(card.controller)?.in_game {
                    continue;
                }
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, Zone::Graveyard)?
                else {
                    continue;
                };
                for ability in programs {
                    let AbilityKind::Triggered { event } = &ability.kind else {
                        continue;
                    };
                    for subscription in event.subscriptions().iter().filter(|subscription| {
                        subscription.window() == window
                            && (subscription.is_graveyard_clue_sacrifice_return()
                                || subscription.source == crate::events::SourceRoster::Graveyard
                            && matches!(
                                subscription.timing,
                                crate::events::Timing::Zone {
                                    transition: crate::events::ZoneTiming::Enter
                                        | crate::events::ZoneTiming::EnterGraveyard,
                                    ..
                                } | crate::events::Timing::ZoneFiltered {
                                    transition: crate::events::ZoneTiming::EnterGraveyard,
                                    ..
                                }
                            ))
                    }) {
                        let source = card.reference();
                        if !subscription.intervening.as_ref().is_some_and(|cond| {
                            cond.needs_entry_member()
                                || matches!(
                                    cond,
                                    crate::events::InterveningCondition::SourceEntryCast { .. }
                                        | crate::events::InterveningCondition::SourceEntryDeclaredCastCost { .. }
                                )
                        })
                            && !condition_holds(host, 
                                state,
                                catalog,
                                subscription,
                                card.controller,
                                Some(source),
                            )?
                        {
                            continue;
                        }
                        observers.push(ZoneObserver {
                            source: Observer {
                                source,
                                owner: card.owner,
                                controller: card.controller,
                                zone: Zone::Graveyard,
                            },
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                            subscription: subscription.clone(),
                            old_entry_wire: false,
                            source_damage: damage_source_for_object(host, state, catalog, source)?,
                            granted_body: None,
                        });
                    }
                }
            }
        }
    }
    Ok(observers)
}

pub(super) struct DiesObserver {
    pub(super) source: Observer,
    pub(super) card: String,
    pub(super) ability: String,
    pub(super) filter: crate::game::events::death_observers::DiesObserverFilter,
    pub(super) intervening: Option<crate::events::InterveningCondition>,
    pub(super) chosen_creature_type: Option<String>,
    pub(super) source_damage: Option<DamageSource>,
}

pub(super) fn dies_observers(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<DiesObserver>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    for seat in state.live_seats() {
        for zone in [Zone::Battlefield, Zone::Graveyard] {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("dies observer roster is stale"))?;
                if !state.player(card.controller)?.in_game {
                    continue;
                }
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, zone)?
                else {
                    continue;
                };
                for ability in programs {
                    let AbilityKind::Triggered {
                        event:
                            TriggerEvent::DiesObserverFiltered {
                                source: roster,
                                filter,
                                intervening,
                            },
                    } = &ability.kind
                    else {
                        continue;
                    };
                    if !source_trigger_enabled(host, state, catalog, card, programs, &ability.id)? { continue; }
                    if !dies_observer_eligible(
                        card.zone,
                        zone,
                        card.face_down,
                        card.phased_out,
                        *roster,
                        filter,
                    ) {
                        continue;
                    }
                    let reference = card.reference();
                    observers.push(DiesObserver {
                        source: Observer {
                            source: reference,
                            owner: card.owner,
                            controller: card.controller,
                            zone,
                        },
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                        filter: filter.clone(),
                        intervening: intervening.clone(),
                        chosen_creature_type: state
                            .chosen_creature_type(reference)
                            .map(str::to_owned),
                        source_damage: damage_source_for_object(host, state, catalog, reference)?,
                    });
                }
            }
        }
    }
    Ok(observers)
}

pub struct ZoneBeforeWindow {
    pub(super) observers: Vec<ZoneObserver>,
    pub(super) dies_observers: Vec<DiesObserver>,
    facts: std::collections::BTreeMap<ObjectRef, CharacteristicFacts>,
    equipped: std::collections::BTreeMap<ObjectRef, bool>,
}

impl ZoneBeforeWindow {
    pub fn needs_departure_counters(&self) -> bool {
        self.observers.iter().any(|observer| match &observer.subscription.timing {
            crate::events::Timing::Zone { predicate, .. } | crate::events::Timing::ZoneFiltered { predicate, .. } =>
                predicate.state_predicate.as_ref().is_some_and(|state|
                    state.has_any_counter.is_some() || state.counter_minimum.is_some()),
            _ => false,
        })
    }

    pub fn retain_death_facts(
        &mut self, host: &dyn EventOccurrencesHost, state: &State, catalog: &Catalog, object: ObjectRef,
    ) -> Result<(), EventError> {
        if let std::collections::btree_map::Entry::Vacant(slot) = self.facts.entry(object) {
            let facts = host.current_characteristics(state, catalog, object)
                .map_err(facts_error)?
                .ok_or(EventError::Invalid("history death lacks pre-commit characteristics"))?;
            slot.insert(facts);
        }
        Ok(())
    }

    pub fn facts(&mut self, subject: ObjectRef) -> Option<CharacteristicFacts> {
        self.facts.remove(&subject)
    }

    pub fn needs_prior_blocking(&self, subject: ObjectRef) -> bool {
        self.observers.iter().any(|observer| observer.source.source == subject
            && matches!(observer.subscription.timing, crate::events::Timing::Zone {
                transition: crate::events::ZoneTiming::Dies, subject: crate::events::SubjectRelation::SourceNotBlocking, ..
            }))
    }

    pub fn equipped(&self, subject: ObjectRef) -> Option<bool> {
        self.equipped.get(&subject).copied()
    }
}

/// A spell or step condition can read earlier departures even if no observer was present.
/// Demand follows authored programs, never the contents of a hidden hand.
pub fn catalog_counts_filtered_deaths(catalog: &Catalog) -> bool {
    use crate::game::artifacts::quantity::{AmountExpr, PublicCondition, QueryDomain, TurnMetric};
    catalog.cards().any(|card| card.abilities.iter()
        .chain(card.secondary_face.iter().flat_map(|face| &face.abilities)).any(|ability| {
        if matches!(&ability.kind, AbilityKind::Triggered { event } if event.subscriptions().iter().any(
            |sub| matches!(sub.intervening, Some(crate::events::InterveningCondition::Public {
                condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. },
            }))
        )) {
            return true;
        }
        if matches!(ability.kind, AbilityKind::CastPermission {
            permission: crate::game::artifacts::CastPermission::GraveyardAfterDifferentNameDeath,
        }) {
            return true;
        }
        ability.instructions.iter().any(|operation| {
            if matches!(operation, crate::game::artifacts::Operation::DrawFromResult {
                result: crate::game::artifacts::instruction::DrawResultSource::OtherCreatureDiedThisTurn,
            }) {
                return true;
            }
            operation.amount_operands().any(|mut amount| {
            while let AmountExpr::Adjusted { expr, .. } = amount {
                amount = expr.as_ref();
            }
            matches!(amount, AmountExpr::PublicQuery { quantity, .. }
                if matches!(&quantity.domain, QueryDomain::TurnHistory(
                    TurnMetric::CreaturesDied { .. } |
                    TurnMetric::NontokenCreaturesDied
                    | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
                    | TurnMetric::PermanentsOfSubtypeDied { .. }
                )))
            })
        })
    }))
}

pub fn capture_zone_before(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    departures: &[ZoneDeparture],
) -> Result<ZoneBeforeWindow, EventError> {
    let prior: Vec<_> = departures
        .iter()
        .filter(|departure| {
            departure.origin == Zone::Battlefield || departure.origin == Zone::Graveyard
        })
        .collect();
    let has_battlefield = prior
        .iter()
        .any(|departure| departure.origin == Zone::Battlefield);
    let has_graveyard = prior
        .iter()
        .any(|departure| departure.origin == Zone::Graveyard);
    let mut observers = if prior.is_empty() {
        Vec::new()
    } else {
        zone_observers(host, state, catalog, ObservationWindow::BeforeDeparture)?
            .into_iter()
            .filter(|observer| match observer.subscription.timing {
                crate::events::Timing::LeaveGraveyard { .. } => has_graveyard,
                crate::events::Timing::Zone { .. }
                | crate::events::Timing::ZoneFiltered { .. }
                | crate::events::Timing::KickedEntry
                | crate::events::Timing::PaidEntryCopyEntry { .. }
                | crate::events::Timing::Sacrificed { .. }
                | crate::events::Timing::OwnedAttackingSubtypeDeath { .. } => has_battlefield,
                _ => false,
            })
            .collect()
    };
    if has_graveyard && catalog.schema_version() >= 6 {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for departure in prior.iter().filter(|departure| departure.origin == Zone::Graveyard) {
            let card = state.object(departure.object)?;
            if !state.player(card.owner)?.in_game {
                continue;
            }
            let Some((definition, programs)) =
                observer_programs(state, &read, catalog, card, Zone::Graveyard)?
            else {
                continue;
            };
            for ability in programs {
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                for subscription in event.subscriptions().iter().filter(|sub| sub.is_graveyard_self_return()) {
                    observers.push(ZoneObserver {
                        source: Observer {
                            source: departure.object,
                            owner: card.owner,
                            controller: card.owner,
                            zone: Zone::Graveyard,
                        },
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                        subscription: subscription.clone(),
                        old_entry_wire: false,
                        source_damage: damage_source_for_object(host, state, catalog, departure.object)?,
                        granted_body: None,
                    });
                }
            }
        }
    }
    let has_graveyard_observers = observers.iter().any(|observer| {
        matches!(
            observer.subscription.timing,
            crate::events::Timing::LeaveGraveyard { .. }
        )
    });
    let has_battlefield_observers = observers.iter().any(|observer| {
        !matches!(
            observer.subscription.timing,
            crate::events::Timing::LeaveGraveyard { .. }
        )
    });
    let check_equipped = observers.iter().any(|observer| {
        matches!(
            observer.subscription.timing,
            crate::events::Timing::Zone {
                equipped: Some(_),
                ..
            } | crate::events::Timing::ZoneFiltered {
                equipped: Some(_),
                ..
            }
        )
    });
    let has_exploit_observer = has_battlefield
        && state.live_seats().into_iter().any(|seat| {
            [Zone::Battlefield, Zone::Graveyard, Zone::Exile, Zone::Command]
                .into_iter()
                .any(|zone| {
                    state
                        .objects_in(seat, zone)
                        .iter()
                        .any(|&obj_id| {
                            let Some(card) = state.card(obj_id) else {
                                return false;
                            };
                            catalog.card(&card.definition).is_some_and(|def| {
                                def.abilities.iter().any(|ab| {
                                    matches!(
                                        ab.kind,
                                        AbilityKind::Triggered {
                                            event: TriggerEvent::Subscription(crate::events::Subscription {
                                                timing: crate::events::Timing::SelfExploited,
                                                ..
                                            }),
                                        }
                                    )
                                })
                            })
                        })
                })
        });
    let mut facts = std::collections::BTreeMap::new();
    let mut equipped = std::collections::BTreeMap::new();
    for departure in prior {
        let needs_facts = match departure.origin {
            Zone::Battlefield => {
                has_battlefield_observers
                    || has_exploit_observer
                    || (crate::events::has_event_time(state)
                        && host.needs_departure_names(
                            state,
                            catalog,
                            departure.object,
                        ))
            }
            Zone::Graveyard => has_graveyard_observers,
            _ => false,
        };
        if needs_facts
            && let Some(subject) =
                host.current_characteristics(state, catalog, departure.object).map_err(facts_error)?
        {
            facts.insert(departure.object, subject);
        }
        if check_equipped && departure.origin == Zone::Battlefield {
            let has_equipment =
                !attached_equipment_observers(host, state, catalog, departure.object)?.is_empty();
            equipped.insert(departure.object, has_equipment);
        }
    }
    let dies_observers = if has_battlefield && catalog.schema_version() >= 6 {
        dies_observers(host, state, catalog)?
    } else {
        Vec::new()
    };
    Ok(ZoneBeforeWindow {
        observers,
        dies_observers,
        facts,
        equipped,
    })
}

pub(super) fn event_active_player(state: &State, event: EventId) -> Option<SeatId> {
    if crate::events::has_event_time(state) {
        crate::events::event_time(state, event).and_then(|stamp| stamp.active_player)
    } else {
        (turn(state).number != 0).then_some(active_player(state))
    }
}

pub fn matches_sacrificed_details(host: &dyn EventOccurrencesHost, 
    subscription: &crate::events::Subscription,
    observer: Observer,
    prior: ObjectRef,
    details: &crate::events::ZoneDetails,
    active: Option<SeatId>,
) -> Option<ObjectRef> {
    let crate::events::Timing::Sacrificed {
        subject,
        predicate,
        previous_controller,
        token,
        during_own_turn,
    } = &subscription.timing
    else {
        return None;
    };
    if subscription.source.zone() != observer.zone
        || subscription.cardinality != crate::events::Cardinality::EachMember
        || *subject == crate::events::SubjectRelation::OwnedCommander
        || !details.sacrificed
    {
        return None;
    }
    let before = details.before.as_ref()?;
    if before.reference != prior
        || before.zone != Zone::Battlefield
        || token.is_some_and(|expected| expected != details.token)
        || !previous_controller.matches(observer.controller, before.controller)
        || (*during_own_turn && active != Some(observer.controller))
    {
        return None;
    }
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    (subject.matches(observer.source, before.reference) && host.matches_facts(before, predicate, relative))
        .then_some(before.reference)
}

pub(super) fn matches_sacrificed_member(
    host: &dyn EventOccurrencesHost, state: &State,
    subscription: &crate::events::Subscription,
    observer: Observer,
    event: EventId,
) -> Option<crate::events::BoundMember> {
    let EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Battlefield,
        details: Some(details),
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    if subscription.is_graveyard_clue_sacrifice_return()
        && (state.retained_object_owner(observer.source.id) != Some(observer.controller)
            || (observer.source.incarnation != 0
                && !crate::events::journal(state).iter().take_while(|row| row.id < event).any(|row| {
                    matches!(row.kind, EventKind::ZoneChanged { to: Some(source), destination: Zone::Graveyard, .. }
                        if source == observer.source)
                })))
    {
        return None;
    }
    let subject = matches_sacrificed_details(host, 
        subscription,
        observer,
        *prior,
        details,
        event_active_player(state, event),
    )?;
    Some(crate::events::BoundMember { event, subject })
}

pub fn matches_leave_graveyard_details(host: &dyn EventOccurrencesHost, 
    subscription: &crate::events::Subscription,
    observer: Observer,
    prior: ObjectRef,
    destination: Zone,
    details: &crate::events::ZoneDetails,
    card_owner: SeatId,
    active: Option<SeatId>,
) -> Option<ObjectRef> {
    let crate::events::Timing::LeaveGraveyard {
        owner,
        predicate,
        active_player_only,
        destination: expected_destination,
    } = &subscription.timing
    else {
        return None;
    };
    if subscription.source.zone() != observer.zone
        || !matches!(
            subscription.cardinality,
            crate::events::Cardinality::EachMember | crate::events::Cardinality::OneOrMore
        )
        || destination == Zone::Graveyard
        || expected_destination.is_some_and(|expected| destination != expected)
    {
        return None;
    }
    let before = details.before.as_ref()?;
    if before.reference != prior
        || before.zone != Zone::Graveyard
        || !owner.matches(observer.controller, card_owner)
        || (*active_player_only && active != Some(observer.controller))
    {
        return None;
    }
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    host.matches_facts(before, predicate, relative).then_some(before.reference)
}

pub(super) fn matches_leave_graveyard_member(
    host: &dyn EventOccurrencesHost, state: &State,
    subscription: &crate::events::Subscription,
    observer: Observer,
    event: EventId,
) -> Option<crate::events::BoundMember> {
    let EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Graveyard,
        destination,
        details: Some(details),
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    let card_owner = details
        .participants
        .map(|participants| participants.owner)
        .or_else(|| state.retained_object_owner(prior.id))?;
    let subject = matches_leave_graveyard_details(host, 
        subscription,
        observer,
        *prior,
        *destination,
        details,
        card_owner,
        event_active_player(state, event),
    )?;
    Some(crate::events::BoundMember { event, subject })
}

pub(super) fn matches_enter_graveyard_member(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    subscription: &crate::events::Subscription,
    observer: Observer,
    event: EventId,
) -> Result<Option<crate::events::BoundMember>, EventError> {
    let (
        subject,
        predicate,
        token,
        from_zone,
        exclude_from_zone,
        to_zones,
        active_player_only,
    ) = match &subscription.timing {
        crate::events::Timing::Zone {
            transition: crate::events::ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            ..
        } => (*subject, predicate, *token, None, None, &[][..], false),
        crate::events::Timing::ZoneFiltered {
            transition: crate::events::ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            from_zone,
            exclude_from_zone,
            to_zones,
            active_player_only,
            ..
        } => (
            *subject,
            predicate,
            *token,
            *from_zone,
            *exclude_from_zone,
            to_zones.as_slice(),
            *active_player_only,
        ),
        _ => return Ok(None),
    };
    let Some(EventKind::ZoneChanged {
        origin,
        to: Some(to_ref),
        destination: Zone::Graveyard,
        details: Some(details),
        ..
    }) = event_kind(state, event)
    else {
        return Ok(None);
    };
    if subscription.source.zone() != observer.zone
        || *origin == Zone::Graveyard
        || from_zone.is_some_and(|expected| *origin != expected)
        || exclude_from_zone.is_some_and(|excluded| *origin == excluded)
        || (!to_zones.is_empty() && !to_zones.contains(&Zone::Graveyard))
        || (active_player_only && event_active_player(state, event) != Some(observer.controller))
        || token.is_some_and(|expected| expected != details.token)
        || !subject.matches(observer.source, *to_ref)
    {
        return Ok(None);
    }
    let card_owner = details
        .participants
        .map(|participants| participants.owner)
        .or_else(|| state.retained_object_owner(to_ref.id));
    if let Some(relation) = predicate.owner {
        let Some(actual_owner) = card_owner else {
            return Ok(None);
        };
        if !relation.matches(
            observer.controller,
            Some(observer.owner),
            None,
            actual_owner,
        ) {
            return Ok(None);
        }
    }
    let facts = match host.current_characteristics(state, catalog, *to_ref)
        .map_err(facts_error)?
        .filter(|facts| facts.reference == *to_ref && facts.zone == Zone::Graveyard)
    {
        Some(facts) => facts,
        None => match state
            .events
            .departures
            .get(*to_ref)
            .and_then(|receipt| receipt.effective())
            .cloned()
        {
            Some(facts) => facts,
            None => return Ok(None),
        },
    };
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    let matched = if predicate.owner.is_some() {
        let mut stripped = predicate.clone();
        stripped.owner = None;
        host.matches_facts(&facts, &stripped, relative)
    } else {
        host.matches_facts(&facts, predicate, relative)
    };
    Ok(matched.then_some(crate::events::BoundMember {
        event,
        subject: *to_ref,
    }))
}

pub fn match_zone_subscription_batch(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: Option<&Catalog>,
    subscription: &crate::events::Subscription,
    observer: Observer,
    window: ObservationWindow,
    events: &[EventId],
    members: &[ZoneMember<'_>],
) -> Result<Vec<SubscriptionContext>, EventError> {
    match &subscription.timing {
        crate::events::Timing::Zone {
            transition: crate::events::ZoneTiming::Enter, subject: crate::events::SubjectRelation::Any,
            predicate, ..
        } if predicate.tapped.is_some() => {
            let mut normalized = subscription.clone();
            let crate::events::Timing::Zone { predicate, .. } = &mut normalized.timing else {
                return Err(EventError::Invalid("tapped entrant lost its declaration"));
            };
            let tapped = predicate.tapped.take();
            let members: Vec<_> = members.iter().filter_map(|member| {
                matches!(event_kind(state, member.event),
                    Some(EventKind::ZoneChanged { details: Some(details), to: Some(object),
                        destination: Zone::Battlefield, .. })
                    if details.entered_tapped == tapped && member.arrival.is_some_and(|facts|
                        facts.reference == *object)
                ).then(|| ZoneMember { ..*member })
            }).collect();
            host.match_zone_batch(&normalized, observer, window, &members)
        }
        crate::events::Timing::OwnedAttackingSubtypeDeath { subtypes } => {
            let mut exact = Vec::new();
            for member in members {
                if member.origin != Zone::Battlefield || member.destination != Zone::Graveyard
                    || !member.participants.is_some_and(|roles| roles.owner == observer.controller)
                {
                    continue;
                }
                let Some(prior) = member.before else { continue; };
                if !prior.all_creature_types && !subtypes.iter().any(|expected|
                    prior.subtypes.iter().any(|actual| actual.eq_ignore_ascii_case(expected)))
                {
                    continue;
                }
                let attacking = crate::events::departure(state, prior.reference)
                    .filter(|receipt| receipt.event == member.event)
                    .and_then(|receipt| receipt.attacking_before())
                    .ok_or(EventError::Invalid("attacking death lacks its exact departure snapshot"))?;
                if attacking {
                    exact.push(ZoneMember { ..*member });
                }
            }
            let mut normalized = subscription.clone();
            normalized.timing = crate::events::Timing::Zone {
                transition: crate::events::ZoneTiming::PutIntoGraveyard, subject: crate::events::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            host.match_zone_batch(&normalized, observer, window, &exact)
        }
        crate::events::Timing::LandEnteredOutsideOwnHand => {
            let members: Vec<_> = members.iter().filter_map(|member|
                member.arrival.is_some_and(|facts| {
                    facts.controller == observer.controller && facts.has_type(CardType::Land)
                        && (member.origin != Zone::Hand
                            || state.retained_object_owner(facts.reference.id)
                                .is_some_and(|owner| owner != observer.controller))
                }).then(|| ZoneMember { ..*member })
            ).collect();
            let mut normalized = subscription.clone();
            normalized.timing = crate::events::Timing::Zone {
                transition: crate::events::ZoneTiming::Enter, subject: crate::events::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            host.match_zone_batch(&normalized, observer, window, &members)
        }
        crate::events::Timing::ChosenTypeEntry { recipient } => {
            use crate::events::subscriptions::ChosenTypeEntryRecipient as Recipient;
            let members: Vec<_> = members.iter().filter_map(|member|
                member.arrival.is_some_and(|facts| {
                    (matches!(recipient, Recipient::Permanent) || facts.has_type(CardType::Creature))
                        && (!matches!(recipient, Recipient::AnotherCreature)
                            || facts.reference != observer.source)
                        && facts.controller == observer.controller
                        && host.chosen_type_matches(state, observer.source, facts)
                }).then(|| ZoneMember { ..*member })
            ).collect();
            let mut normalized = subscription.clone();
            normalized.timing = crate::events::Timing::Zone {
                transition: crate::events::ZoneTiming::Enter, subject: crate::events::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            host.match_zone_batch(&normalized, observer, window, &members)
        }
        crate::events::Timing::FaceDownEntry { predicate } => {
            let mut entry = subscription.clone();
            entry.timing = crate::events::Timing::Zone {
                transition: crate::events::ZoneTiming::Enter,
                subject: crate::events::SubjectRelation::Any,
                predicate: predicate.clone(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            let members: Vec<_> = members.iter().filter_map(|member| {
                matches!(event_kind(state, member.event),
                    Some(EventKind::ZoneChanged { details: Some(details), to: Some(object),
                        destination: Zone::Battlefield, .. })
                    if details.entered_face_down && member.arrival.is_some_and(|facts|
                        facts.reference == *object)
                ).then(|| ZoneMember { ..*member })
            }).collect();
            host.match_zone_batch(&entry, observer, window, &members)
        }
        crate::events::Timing::ZoneFiltered {
            transition: crate::events::ZoneTiming::Leave, predicate, ..
        } if predicate.is_source_attached_object == Some(true) => {
            if subscription.cardinality != crate::events::Cardinality::EachMember {
                return Err(EventError::Unsupported("attached departure requires a per-member trigger"));
            }
            // A live attachment lookup after the move loses the predeparture
            // link. Use the exact receipt both for discovery and replay.
            let mut ordinary = subscription.clone();
            let crate::events::Timing::ZoneFiltered { predicate, .. } = &mut ordinary.timing else {
                return Err(EventError::Invalid("attached departure lost its zone timing"));
            };
            predicate.is_source_attached_object = None;
            let mut contexts = host.match_zone_batch(&ordinary, observer, window, members)?;
            contexts.retain(|context| {
                let SubscriptionContext::Zone { members } = context else { return false };
                let [member] = members.as_slice() else { return false };
                crate::events::departures::departure(state, member.subject).is_some_and(|receipt| {
                    receipt.event == member.event && receipt.had_attachment(observer.source)
                })
            });
            Ok(contexts)
        }
        crate::events::Timing::Sacrificed { .. } => {
            if window != ObservationWindow::BeforeDeparture {
                return Ok(Vec::new());
            }
            let mut contexts = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_sacrificed_member(host, state, subscription, observer, event)
                {
                    contexts.push(SubscriptionContext::Zone {
                        members: vec![member],
                    });
                }
            }
            Ok(contexts)
        }
        crate::events::Timing::Zone {
            subject: relation @ (crate::events::SubjectRelation::ControlledByEnchantedPlayer
                | crate::events::SubjectRelation::SourceNotBlocking), ..
        } => {
            subscription.validate()?;
            let mut normalized = subscription.clone();
            let crate::events::Timing::Zone { subject, .. } = &mut normalized.timing else {
                return Err(EventError::Invalid("zone fact lost its subscription"));
            };
            *subject = if *relation == crate::events::SubjectRelation::SourceNotBlocking {
                crate::events::SubjectRelation::Source
            } else {
                crate::events::SubjectRelation::Any
            };
            let mut contexts = host.match_zone_batch(&normalized, observer, window, members)?;
            contexts.retain(|context| {
                let SubscriptionContext::Zone { members } = context else { return false };
                let [member] = members.as_slice() else { return false };
                let Some(EventKind::ZoneChanged { details: Some(details), .. }) = event_kind(state, member.event)
                    else { return false };
                match relation {
                    crate::events::SubjectRelation::SourceNotBlocking => details.blocking_before == Some(false),
                    crate::events::SubjectRelation::ControlledByEnchantedPlayer =>
                        details.controller_attachments.contains(&observer.source),
                    _ => false,
                }
            });
            Ok(contexts)
        }
        crate::events::Timing::LeaveGraveyard { .. } => {
            if window != ObservationWindow::BeforeDeparture {
                return Ok(Vec::new());
            }
            let mut matched = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_leave_graveyard_member(host, state, subscription, observer, event)
                {
                    matched.push(member);
                }
            }
            Ok(match subscription.cardinality {
                crate::events::Cardinality::EachMember => matched
                    .into_iter()
                    .map(|member| SubscriptionContext::Zone {
                        members: vec![member],
                    })
                    .collect(),
                crate::events::Cardinality::OneOrMore if !matched.is_empty() => {
                    vec![SubscriptionContext::Zone { members: matched }]
                }
                crate::events::Cardinality::OneOrMore => Vec::new(),
            })
        }
        crate::events::Timing::Zone {
            transition: crate::events::ZoneTiming::EnterGraveyard,
            ..
        }
        | crate::events::Timing::ZoneFiltered {
            transition: crate::events::ZoneTiming::EnterGraveyard,
            ..
        } => {
            if window != ObservationWindow::AfterCommit {
                return Ok(Vec::new());
            }
            let Some(catalog) = catalog else {
                return host.match_zone_batch(subscription, observer, window, members);
            };
            let mut matched = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_enter_graveyard_member(host, state, catalog, subscription, observer, event)?
                {
                    matched.push(member);
                }
            }
            Ok(match subscription.cardinality {
                crate::events::Cardinality::EachMember => matched
                    .into_iter()
                    .map(|member| SubscriptionContext::Zone {
                        members: vec![member],
                    })
                    .collect(),
                crate::events::Cardinality::OneOrMore if !matched.is_empty() => {
                    vec![SubscriptionContext::Zone { members: matched }]
                }
                crate::events::Cardinality::OneOrMore => Vec::new(),
            })
        }
        _ => host.match_zone_batch_with_counters(
            subscription, observer, window, members, &|event, prior| {
                let receipt = crate::events::departures::departure(state, prior)?;
                // Eliminated owners have one shared cause and separate public
                // ZoneChanged children. All other receipts bind the move itself.
                let exact = if matches!(receipt.cause, crate::events::departures::DepartureCause::EliminatedOwner { .. }) {
                    receipt.destination == Zone::Outside
                        && crate::events::history::event_cause_at(state, event) == Some(receipt.event)
                        && matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
                            from: Some(source), origin: Zone::Battlefield, destination: Zone::Outside, ..
                        }) if *source == prior)
                } else {
                    receipt.event == event
                };
                if exact { receipt.counters_before().cloned() } else { None }
            },
        ),
    }
}

pub fn is_source_sacrifice_event(
    state: &State, event: EventId, source: ObjectRef, actor: SeatId,
) -> bool {
    matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
        from: Some(prior), origin: Zone::Battlefield, destination,
        details: Some(details), ..
    }) if *prior == source && *destination != Zone::Battlefield && details.sacrificed
        && details.participants.is_some_and(|participants| participants.controller == actor))
}

pub fn entry_was_kicked(
    state: &State,
    source: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    if !matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
        to: Some(entered), destination: Zone::Battlefield, origin, ..
    }) if *entered == source && *origin != Zone::Battlefield)
    {
        return Err(EventError::Invalid("kicked payment belongs to a different entry"));
    }
    Ok(zone_member_at(state, event).is_some_and(|member| member.kicked_entry))
}

pub fn zone_member_at(state: &State, event: EventId) -> Option<ZoneMember<'_>> {
    let EventKind::ZoneChanged {
        origin,
        destination,
        entry,
        details,
        from,
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    let details = details.as_ref();
    Some(ZoneMember {
        event,
        origin: *origin,
        destination: *destination,
        before: details.and_then(|bits| bits.before.as_ref()),
        arrival: entry.as_ref(),
        token: details.is_some_and(|bits| bits.token),
        mana_value: details.and_then(|bits| bits.mana_value),
        commander_owner: details
            .and_then(|bits| bits.commander.map(|commander| commander.owner)),
        kicked_entry: *origin == Zone::Stack
            && details
                .and_then(|bits| bits.kicked_entry)
                .is_some_and(|cast| {
                    matches!(
                        event_kind(state, cast),
                        Some(EventKind::SpellCast {
                            source,
                            kicker_paid: true,
                            ..
                        }) if *from == Some(*source)
                    )
                }),
        paid_entry_copy: if *origin == Zone::Stack {
            details
                .and_then(|bits| bits.paid_entry_copy.as_ref())
                .filter(|receipt| receipt.count > 0)
        } else {
            None
        },
        equipped: details.and_then(|bits| bits.equipped),
        active_player: event_active_player(state, event),
        participants: details.and_then(|bits| bits.participants),
        sacrificed: details.is_some_and(|bits| bits.sacrificed),
    })
}

pub fn publish_zone_subscriptions(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    if events.is_empty() {
        return Ok(());
    }
    host.reconcile_static_ascend(catalog, state)
        .map_err(EventError::Dependency)?;
    let after = if events.iter().any(|&event| {
        zone_member_at(state, event).is_some_and(|member| {
            matches!(member.destination, Zone::Battlefield | Zone::Graveyard)
        })
    }) {
        zone_observers(host, state, catalog, ObservationWindow::AfterCommit)?
    } else {
        Vec::new()
    };
    publish_zone_windows(host, state, Some(catalog), before, after, events, |state, observer, members| {
        if let Some(guard @ (crate::events::InterveningCondition::EnteringOpponentHadOtherLand
            | crate::events::InterveningCondition::EnteringOpponentHasMoreLands)) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("land entry condition requires a single arrival"));
            };
            return opponent_land_condition(host, state, catalog, guard, observer.source.controller,
                member.subject, member.event);
        }
        if let Some(crate::events::InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("other-land condition requires a single arrival"));
            };
            return host.other_entered_land_subtype_count(
                state, catalog, observer.source.controller, member.subject, member.event, subtype, *minimum,
            );
        }
        if observer.subscription.intervening == Some(crate::events::InterveningCondition::EntrantNameAbsent) {
            let [member] = members else {
                return Err(EventError::Invalid("entry name check requires one exact arrival"));
            };
            return host.entrant_name_absent(
                state, catalog, observer.source.controller, member.subject, member.event, false,
            );
        }
        if let Some(crate::events::InterveningCondition::EntryComparison { comparison }) = &observer.subscription.intervening {
            let [member] = members else {
                return Err(EventError::Invalid("entry comparison requires one arrival"));
            };
            return entry_comparison_holds(host, state, catalog, *comparison, observer.source.source,
                observer.source.controller, member.subject, member.event);
        }
        if observer.subscription.intervening
            == Some(crate::events::InterveningCondition::EvolveEntrantLarger)
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "evolve check requires one exact arrival",
                ));
            };
            return evolve_entrant_larger_holds(host, 
                state,
                catalog,
                observer.source.source,
                member.subject,
            );
        }
        if let Some(crate::events::InterveningCondition::SourceEntryCastPopulation { population }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("entry cast population requires one exact arrival"));
            };
            return if member.subject == observer.source.source {
                host.entry_cast_population_holds(
                    state, catalog, observer.source.controller, member.subject, member.event, population,
                    &|s, ctrl, subj, ev, orig, caster| source_entry_cast_holds(host, s, ctrl, subj, ev, orig, caster, None, false),
                )
            } else {
                Ok(false)
            };
        }
        if let Some(crate::events::InterveningCondition::SourceEntryCast {
            origin,
            caster,
            spent_color,
            paid_treasure,
        }) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "entry cast check requires one exact arrival",
                ));
            };
            if member.subject != observer.source.source {
                return Ok(false);
            }
            return Ok(source_entry_cast_holds(host, 
                state,
                observer.source.controller,
                member.subject,
                member.event,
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
        | crate::events::InterveningCondition::SourceGiftPromised)) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("entry condition requires a single arrival"));
            };
            return Ok(member.subject == observer.source.source
                && entry_receipt_holds(state, guard, member.subject, member.event));
        }
        if let Some(crate::events::InterveningCondition::SourceEntryDeclaredCastCost { instance_ids }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "entry declared-cost check requires one exact arrival",
                ));
            };
            if member.subject != observer.source.source {
                return Ok(false);
            }
            return Ok(source_entry_bargained_holds(host, 
                state,
                catalog,
                member.subject,
                member.event,
                instance_ids,
            ));
        }
        let Some(other) = observer.subscription.intervening.as_ref()
            .and_then(crate::events::InterveningCondition::soulbond_other_entry)
        else {
            return Ok(true);
        };
        let [member] = members else {
            return Err(EventError::Invalid("soulbond requires a single actual entry occurrence"));
        };
        soulbond_available(host, state, catalog, observer.source.source, observer.source.controller,
            other.then_some(member.subject))
    })?;
    host.haunt_discover(state, catalog, events)?;
    let discards = events
        .iter()
        .copied()
        .filter_map(|event| {
            let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to,
                ..
            }) = event_kind_at(state, event)
            else {
                return None;
            };
            let owner = host.hand_change_owner(state, event)
                .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))?;
            Some((event, owner))
        })
        .collect::<Vec<_>>();
    for (event, owner) in discards {
        publish_timing_subscribers(host, 
            state,
            catalog,
            event,
            &[Zone::Battlefield],
            |subscription, observer| {
                Ok((subscription.cardinality == crate::events::Cardinality::EachMember
                    && host.matches_discard(subscription, observer, owner))
                    .then_some(TriggerContext::Discard { event }))
            },
        )?;
        publish_card_discarded_legacy(host, state, catalog, event)?;
    }
    Ok(())
}

pub(super) fn discard_member_facts(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    event: EventId,
) -> Result<Option<(SeatId, Option<CharacteristicFacts>)>, EventError> {
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        to,
        details,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(None);
    };
    let Some(owner) = host.hand_change_owner(state, event)
        .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))
    else {
        return Ok(None);
    };
    let facts = match (*to)
        .map(|obj| current_or_departed_facts(host, state, catalog, obj))
        .transpose()?
        .flatten()
    {
        Some(facts) => Some(facts),
        None => details.as_ref().and_then(|bits| bits.before.clone()),
    };
    Ok(Some((owner, facts)))
}

pub(super) fn publish_cycled_subscribers(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    cycle_event: EventId,
    seat: SeatId,
    hand_source: ObjectRef,
    discard_event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        from: Some(from),
        to: Some(discarded),
        ..
    }) = event_kind_at(state, discard_event)
    else {
        return Ok(());
    };
    if *from != hand_source {
        return Ok(());
    }
    let discarded = *discarded;
    let mut pending = Vec::new();
    if let Ok(card) = state.object(discarded)
        && card.zone == Zone::Graveyard
        && !card.face_down
        && !card.phased_out
        && card.owner == seat
        && state.player(card.owner)?.in_game
        && state.synthetic_token_form(card.reference()).is_none()
        && let Some(definition) = catalog.card(&card.definition)
    {
        let observer = Observer {
            source: discarded,
            owner: card.owner,
            controller: card.owner,
            zone: Zone::Graveyard,
        };
        let mut matched = Vec::new();
        for ability in &definition.abilities {
            let AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            } = &ability.kind
            else {
                continue;
            };
            if !host.matches_cycled(subscription, observer, seat, discarded) {
                continue;
            }
            if !condition_holds(host, state, catalog, subscription, observer.controller, Some(discarded))? {
                continue;
            }
            matched.push(ability);
        }
        if !matched.is_empty() {
            let source_damage = damage_source_for_object(host, state, catalog, discarded)?;
            pending.extend(matched.into_iter().map(|ability| {
                (
                    TriggerSpec {
                        source: Some(discarded),
                        controller: observer.controller,
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                    },
                    // Hub wire-up pending: switch to `TriggerContext::Cycled { event: cycle_event }`
                    // once exhaustive matches in `targets.rs`, `batch.rs`, and `bindings.rs` are updated.
                    TriggerContext::None,
                    source_damage,
                    false,
                )
            }));
        }
    }
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
        for live_seat in state.live_seats() {
            for &id in state.objects_in(live_seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("timing roster has a stale member"))?;
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, Zone::Battlefield)?
                else {
                    continue;
                };
                let observer = Observer {
                    source: card.reference(),
                    owner: card.owner,
                    controller: card.controller,
                    zone: Zone::Battlefield,
                };
                for ability in programs {
                    let AbilityKind::Triggered {
                        event: trigger_event,
                    } = &ability.kind
                    else {
                        continue;
                    };
                    for subscription in trigger_event.subscriptions() {
                        if !host.matches_card_cycled(subscription, observer, seat, hand_source) {
                            continue;
                        }
                        if matches!(
                            subscription.timing,
                            crate::events::Timing::CardCycled { exclude_self: true, .. }
                        ) && observer.source == discarded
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
    }
    if pending.is_empty() {
        return Ok(());
    }
    enqueue_discoveries_with_multipliers(host, state, catalog, cycle_event, pending)
}

pub(super) fn bound_cycled_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(
            subscription.timing,
            crate::events::Timing::Cycled | crate::events::Timing::CardCycled { .. }
        )
    {
        return Ok(false);
    }
    let Some(EventKind::Cycled {
        seat,
        source: hand_source,
        ability,
        discard_event,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    let Ok(paid) = host.paid_departure(
        state,
        *hand_source,
        *discard_event,
        *seat,
        ability,
        crate::game::artifacts::cost::CostSlotId::SOURCE,
        crate::events::PaidDepartureKind::Discard,
    ) else {
        return Ok(false);
    };
    let source_program = catalog
        .card(&paid.before.definition)
        .and_then(|card| card.abilities.iter().find(|program| program.id == *ability));
    if !matches!(
        source_program.map(|program| &program.kind),
        Some(AbilityKind::Activated { activation })
            if activation.access == crate::game::artifacts::ActivationAccess::CyclingHand
    ) {
        return Ok(false);
    }
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        from: Some(from),
        to: Some(discarded),
        ..
    }) = event_kind_at(state, *discard_event)
    else {
        return Ok(false);
    };
    if *from != *hand_source {
        return Ok(false);
    }
    match subscription.timing {
        crate::events::Timing::Cycled => {
            if *discarded != source {
                return Ok(false);
            }
            Ok(host.matches_cycled(
                subscription,
                Observer {
                    source,
                    owner: trigger.controller,
                    controller: trigger.controller,
                    zone: Zone::Graveyard,
                },
                *seat,
                *discarded,
            ))
        }
        crate::events::Timing::CardCycled { exclude_self, .. } => {
            if exclude_self && source == *discarded {
                return Ok(false);
            }
            Ok(host.matches_card_cycled(
                subscription,
                Observer {
                    source,
                    owner: trigger.controller,
                    controller: trigger.controller,
                    zone: Zone::Battlefield,
                },
                *seat,
                *hand_source,
            ))
        }
        _ => Ok(false),
    }
}

