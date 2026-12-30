use super::subscriptions::{
    ObservationWindow, Observer, SubscriptionContext, ZoneMember, match_actual_step,
    match_zone_batch, matches_draw, normalize_shipped_entry,
};
use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture, emit, emit_caused, tail,
};
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, Catalog, TriggerEvent};
use crate::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
    DeclaredBlockPair,
};
use crate::game::layers::{CharacteristicFacts, MatchContext, current_characteristics, matches};
use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerContext {
    #[default]
    None,
    Cast {
        spell: ObjectRef,
        caster: SeatId,
    },
    Entry {
        permanent: ObjectRef,
    },
    Attack {
        declaration: EventId,
        member: u32,
        attacker: ObjectRef,
        recipient: AttackRecipient,
    },
    Damage {
        event: EventId,
    },
    BlockPair {
        event: EventId,
        pair: u32,
    },
    CombatHits {
        event: EventId,
        recipient: SeatId,
    },
    Life {
        event: EventId,
    },
    SubscribedZone {
        subject: ObjectRef,
        event: EventId,
    },
    ActualStep {
        event: EventId,
        turn: u64,
        source_owner: SeatId,
    },
    Draw {
        event: EventId,
    },
    Tap {
        event: EventId,
    },
    Library {
        event: EventId,
    },
    Delayed {
        event: EventId,
    },
}

impl TriggerContext {
    pub fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerReceiptId {
    pub id: TriggerId,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery: Option<EventId>,
}

#[derive(Clone, Copy)]
enum Occurrence<'a> {
    Cast(&'a CharacteristicFacts),
    Entry(&'a CharacteristicFacts),
    Attack(&'a DeclaredAttack, u32),
    Damage {
        recipient: SeatId,
        combat: bool,
        target: DamageTarget,
        equipment: &'a [crate::game::attachments::AttachedCombatObserver],
    },
    Life {
        seat: SeatId,
        direction: LifeDirection,
    },
}

impl Occurrence<'_> {
    fn context(self, event: EventId) -> TriggerContext {
        match self {
            Self::Cast(facts) => TriggerContext::Cast {
                spell: facts.reference,
                caster: facts.controller,
            },
            Self::Entry(facts) => TriggerContext::Entry {
                permanent: facts.reference,
            },
            Self::Attack(attack, member) => TriggerContext::Attack {
                declaration: event,
                member,
                attacker: attack.facts.reference,
                recipient: attack.recipient,
            },
            Self::Damage { .. } => TriggerContext::Damage { event },
            Self::Life { .. } => TriggerContext::Life { event },
        }
    }

    fn matches(self, event: &TriggerEvent, source: ObjectRef, controller: SeatId) -> bool {
        let relative = MatchContext {
            controller,
            source: Some(source),
        };
        match (self, event) {
            (Self::Entry(facts), TriggerEvent::SelfEnteredBattlefield) => facts.reference == source,
            (Self::Cast(facts), TriggerEvent::SelfSpellCast) => facts.reference == source,
            (Self::Attack(attack, _), TriggerEvent::SelfAttacked) => {
                attack.facts.reference == source
            }
            (Self::Cast(facts), TriggerEvent::SpellCast { predicate })
            | (Self::Entry(facts), TriggerEvent::EnteredBattlefield { predicate }) => {
                matches(facts, predicate, relative)
            }
            (Self::Attack(attack, _), TriggerEvent::Attacked { predicate }) => {
                matches(&attack.facts, predicate, relative)
            }
            (
                Self::Damage {
                    recipient, combat, ..
                },
                TriggerEvent::DamageDealt {
                    recipient: relation,
                    combat: required,
                },
            ) => {
                relation.matches(controller, recipient)
                    && required.is_none_or(|value| value == combat)
            }
            (
                Self::Life { seat, direction },
                TriggerEvent::LifeChanged {
                    recipient,
                    direction: required,
                },
            ) => direction == *required && recipient.matches(controller, seat),
            _ => event.subscriptions().iter().any(|subscription| {
                self.matches_combat_subscription(subscription, source, controller)
            }),
        }
    }

    fn matches_combat_subscription(
        self,
        subscription: &super::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        use super::{AttackSubject, Timing};
        match (self, &subscription.timing) {
            (
                Self::Attack(attack, _),
                Timing::Attack {
                    subject: AttackSubject::OwnedCommander,
                },
            ) => attack
                .commander
                .is_some_and(|designation| designation.owner == controller),
            (
                Self::Attack(attack, _),
                Timing::Attack {
                    subject: AttackSubject::Source,
                },
            ) => attack.facts.reference == source,
            (
                Self::Attack(attack, _),
                Timing::Attack {
                    subject: AttackSubject::EquippedCreature,
                },
            ) => attack.equipment.iter().any(|observer| {
                observer.equipment == source
                    && observer.controller == controller
                    && observer.wearer == attack.facts.reference
            }),
            (
                Self::Damage {
                    combat: true,
                    target: DamageTarget::Player(_),
                    equipment,
                    ..
                },
                Timing::EquippedCombatDamageToPlayer,
            ) => equipment
                .iter()
                .any(|observer| observer.equipment == source && observer.controller == controller),
            _ => false,
        }
    }
}

fn facts_error(error: crate::game::wire::Error) -> EventError {
    EventError::Dependency(error)
}

pub(super) fn source_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, EventError> {
    if catalog.schema_version() >= 6 {
        return Ok(crate::game::layers::active_source_abilities(read, card.reference())
            .map_err(facts_error)?
            .map(|active| (active.registry_owner, active.programs)));
    }
    let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
        "trigger source has no loaded definition",
    ))?;
    Ok(Some((definition, &definition.abilities)))
}

/// Return a current, exact object acting as a damage source.
pub fn damage_source_for_object(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<DamageSource>, EventError> {
    let Some(facts) = current_characteristics(state, catalog, reference).map_err(facts_error)?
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
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    sealed: Option<DamageSource>,
) -> Result<Option<DamageSource>, EventError> {
    if sealed.is_some_and(|facts| facts.object != Some(reference)) {
        return Err(EventError::Invalid(
            "damage source seal names a different incarnation",
        ));
    }
    if let Some(current) = damage_source_for_object(state, catalog, reference)? {
        return Ok(Some(current));
    }
    Ok(state.events.departures.damage_source(reference).or(sealed))
}
fn discover(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    occurrence: Occurrence<'_>,
) -> Result<(), EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.discover");
    let mut pending = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid("trigger source roster is stale"))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let Some((definition, programs)) = source_programs(&read, catalog, card)? else { continue };
            let reference = card.reference();
            let matches = programs.iter()
                .filter(|ability| matches!(
                    &ability.kind,
                    AbilityKind::Triggered { event } if occurrence.matches(event, reference, card.controller)
                ))
                .collect::<Vec<_>>();
            if matches.is_empty() {
                continue;
            }
            let source_damage = damage_source_for_object(state, catalog, reference)?;
            for ability in matches {
                pending.push((
                    TriggerSpec {
                        source: Some(reference),
                        controller: card.controller,
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                    },
                    source_damage,
                ));
            }
        }
    }
    if catalog.schema_version() >= 6
        && let Occurrence::Cast(facts) = occurrence
    {
        let spell = state.object(facts.reference)?;
        if spell.zone != Zone::Stack || spell.controller != facts.controller {
            return Err(EventError::Invalid("cast trigger lacks its exact announced spell"));
        }
        if let Some((definition, programs)) = source_programs(&read, catalog, spell)? {
            for ability in programs.iter().filter(|ability| matches!(ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast })) {
                pending.push((TriggerSpec {
                    source:Some(facts.reference),controller:facts.controller,card:definition.id.clone(),ability:ability.id.clone(),
                },damage_source_for_object(state,catalog,facts.reference)?));
            }
        }
    }
    state.events.triggers.reserve_ids(pending.len())?;
    tail(state)
        .0
        .checked_add(pending.len() as u64)
        .ok_or(EventError::Invalid("trigger receipt IDs exhausted"))?;
    for (spec, source_damage) in pending {
        let discovery = EventId(tail(state).0 + 1);
        let trigger = state.events.triggers.enqueue_bound(
            spec,
            event,
            occurrence.context(event),
            source_damage,
            discovery,
        )?;
        emit_caused(
            state,
            event,
            EventKind::TriggerDiscovered {
                occurrence: trigger,
            },
        )?;
    }
    Ok(())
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
        _=>Err(EventError::Invalid("counted occurrence has no actual arrival membership")),
    }
}

pub(super) fn enqueue_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
) -> Result<(), EventError> {
    let id = tail(state)
        .0
        .checked_add(1)
        .map(EventId)
        .ok_or(EventError::Invalid("trigger receipt IDs exhausted"))?;
    let trigger = state
        .events
        .triggers
        .enqueue_bound(spec, event, context, source_damage, id)?;
    emit_caused(
        state,
        event,
        EventKind::TriggerDiscovered {
            occurrence: trigger,
        },
    )?;
    Ok(())
}

pub(super) fn publish_timing_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &super::Subscription,
        Observer,
    ) -> Result<Option<TriggerContext>, EventError>,
) -> Result<(), EventError> {
    let mut pending = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for seat in state.live_seats() {
        for &zone in zones {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("timing roster has a stale member"))?;
                if card.face_down || card.phased_out {
                    continue;
                }
                let Some((definition, programs)) = source_programs(&read,catalog,card)? else { continue };
                let observer = Observer {
                    source: card.reference(),
                    owner: card.owner,
                    controller: card.controller,
                    zone,
                };
                for ability in programs {
                    let AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(subscription),
                    } = &ability.kind
                    else {
                        continue;
                    };
                    let Some(context) = resolve(subscription, observer)? else {
                        continue;
                    };
                    if !condition_holds(
                        state,
                        catalog,
                        subscription,
                        observer.controller,
                        Some(observer.source),
                    )? {
                        continue;
                    }
                    pending.push((
                        TriggerSpec {
                            source: Some(observer.source),
                            controller: observer.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        context,
                        damage_source_for_object(state, catalog, observer.source)?,
                    ));
                }
            }
        }
    }
    state.events.triggers.reserve_ids(pending.len())?;
    for (spec, context, source_damage) in pending {
        enqueue_discovery(state, event, spec, context, source_damage)?;
    }
    Ok(())
}

/// Use only after the scheduler accepts the actual boundary, including any
/// skip/extra-step rules. Ordinary and delayed abilities reach the same queue.
pub fn publish_step(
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
    if step == Step::Untap && super::has_event_time(state) && state.player(active)?.in_game {
        commit_untap_phasing(state, catalog, event)?;
    }
    let records_upkeep = catalog.schema_version() >= 5
        && step == Step::Upkeep
        && state.player(active)?.in_game
        && state.rules_profile().state_modes().control_history.records_acquisition_timestamps();
    if records_upkeep {
        super::turn_occurrences::record_upkeep(state, catalog, active, event)?;
    }
    let echo_eligible = if records_upkeep {
        event
            .0
            .checked_add(1)
            .and_then(|id| event_kind(state, EventId(id)))
            .and_then(|kind| {
                let EventKind::UpkeepAnchored { echo_eligible, .. } = kind else {
                    return None;
                };
                Some(echo_eligible.clone())
            })
            .unwrap_or_default()
    } else {
        Vec::new()
    };
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| {
            if subscription.timing == super::Timing::Echo {
                return Ok((observer.controller == active
                    && echo_eligible.contains(&observer.source))
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }));
            }
            Ok(
                match_actual_step(subscription, observer, event, number, active, step)?.map(|_| {
                    TriggerContext::ActualStep {
                        event,
                        turn: number,
                        source_owner: observer.owner,
                    }
                }),
            )
        },
    )?;
    if super::has_event_time(state) {
        super::triggers::advance_delays_at(state, event)?;
        return Ok(event);
    }
    match step {
        Step::Upkeep => super::advance_delays(
            state,
            super::DelayClock::Upkeep {
                turn: number,
                active,
            },
        )?,
        Step::End => super::advance_delays(state, super::DelayClock::EndStep { turn: number })?,
        _ => {}
    }
    Ok(event)
}

/// Publish one actual goad designation from the current effect resolver.
pub fn commit_goad(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<Option<EventId>, EventError> {
    use crate::game::artifacts::CardType;
    use crate::game::state::GoadDesignation;

    let goader = entry.object.controller;
    let cause = crate::game::effects::cause(entry)
        .filter(|&cause| super::event_at(state, cause).is_some())
        .ok_or(EventError::Invalid("goad requires its originally announced effect"))?;
    if !super::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
        || !current_characteristics(state, catalog, permanent).map_err(facts_error)?
            .is_some_and(|facts| facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))
    {
        return Err(EventError::Invalid("goad requires a resolving effect and current creature"));
    }
    let Some(expiry) = state.prepare_goad_designation(permanent, goader, rest_of_game)? else {
        return Ok(None);
    };
    let created = emit_caused(state, cause, EventKind::PermanentGoaded { permanent, goader, expiry })?;
    state.commit_goad_designation(permanent, GoadDesignation { goader, expiry, created })?;
    Ok(Some(created))
}

/// Commit the exact current untap plan before any actual untapping.
pub fn commit_untap_phasing(
    state: &mut State,
    catalog: &Catalog,
    boundary: EventId,
) -> Result<(), EventError> {
    let active = active_player(state);
    if catalog.schema_version() < 6
        || !matches!(event_kind(state, boundary),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active: owner, step: Step::Untap }))
                if *owner == active)
        || super::event_time(state, boundary) != Some(super::EventTimeStamp::capture(state))
        || !super::events_after(state, boundary).is_empty()
    {
        return Err(EventError::Invalid("phasing requires the current untap boundary"));
    }

    let updates = crate::game::layers::plan_untap_phasing(state, catalog, active)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(());
    }
    tail(state).0.checked_add(1).ok_or(EventError::Invalid("event ID exhausted"))?;
    let phased_in = updates.iter().filter(|row| row.after.is_none()).map(|row| row.object).collect();
    let phased_out = updates.iter().filter(|row| row.after.is_some()).map(|row| row.object).collect();
    state.apply_phase_status_updates(&updates)?;
    emit_caused(state, boundary, EventKind::PermanentPhased { active, phased_in, phased_out })?;
    Ok(())
}

/// Public "draw" never discloses the drawn card. Opening draws and mulligans
/// are recorded without in-game ordinal or associated trigger publication.
pub fn publish_committed_draw(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: super::DrawMode,
) -> Result<EventId, EventError> {
    publish_committed_draw_with_cause(state, catalog, seat, mode, None)
}

pub(super) fn publish_committed_draw_with_cause(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: super::DrawMode,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("draw recipient is not live"));
    }
    let actual = turn(state);
    let number = actual.number;
    let own_step = actual.step == Step::Draw && active_player(state) == seat;
    if super::has_event_time(state) {
        super::draw_progress::validate_draw_arrival(state, seat, cause)?;
    }
    let facts = if mode == super::DrawMode::DuringPlay {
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
        publish_timing_subscribers(
            state,
            catalog,
            event,
            &[Zone::Battlefield],
            |subscription, observer| {
                Ok(matches_draw(subscription, observer, seat, facts)
                    .then_some(TriggerContext::Draw { event }))
            },
        )?;
    }
    Ok(event)
}

fn condition_holds(
    state: &State,
    catalog: &Catalog,
    subscription: &super::Subscription,
    controller: SeatId,
    source: Option<ObjectRef>,
) -> Result<bool, EventError> {
    match &subscription.intervening {
        Some(condition) => condition.holds(state, catalog, MatchContext { controller, source }),
        None => Ok(true),
    }
}

/// Check a represented intervening-if against current state at the actual
/// resolution boundary; use the original controller and source binding.
pub fn intervening_condition_holds(
    state: &State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<bool, EventError> {
    let Some(key) = entry.object.program.ability.as_deref() else {
        return Ok(true);
    };
    let ability = catalog
        .ability(key)
        .ok_or(EventError::Invalid("resolving trigger ability is absent"))?;
    let AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    } = &ability.kind
    else {
        return Ok(true);
    };
    if subscription.timing == super::Timing::Echo {
        return Ok(
            matches!(entry.trigger_context, TriggerContext::ActualStep { event, .. }
            if entry.object.source.is_some_and(|source| super::turn_occurrences::echo_upkeep_condition_holds(
                state, event, entry.object.controller, source,
            ))),
        );
    }
    if subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry name check lacks its exact originating event"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("entry name check differs from its actual trigger occurrence"));
        }
        return super::entry_observers::entrant_name_absent(
            state, catalog, entry.object.controller, subject, event, true,
        );
    }
    if subscription.intervening.as_ref().is_some_and(|condition| condition.soulbond_other_entry().is_some()) {
        let Some(source) = entry.object.source else { return Ok(false) };
        let entrant = bound_soulbond_entry(state, entry)?;
        return soulbond_available(state, catalog, source, entry.object.controller, entrant);
    }
    condition_holds(
        state,
        catalog,
        subscription,
        entry.object.controller,
        entry.object.source,
    )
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

fn soulbond_available(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    entrant: Option<ObjectRef>,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    crate::game::layers::soulbond_candidates(&read, source, controller, entrant)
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
    let rows = super::journal(state);
    if !super::has_event_time(state) || !state.soulbond_pairs().contains(&pair)
        || soulbond_pair_trigger(rows, cause, first, second, pair.controller).is_none()
        || super::events_after(state, cause).iter().any(|row| {
            matches!(row.kind, EventKind::SoulbondPaired { pair: existing, .. } if existing == pair.id)
                || (row.cause == Some(cause) && matches!(row.kind, EventKind::SoulbondPaired { .. }))
        })
    {
        return Err(EventError::Invalid("soulbond publication requires one actual triggered pairing"));
    }
    emit_caused(state, cause, EventKind::SoulbondPaired { first, second, controller: pair.controller, pair: pair.id })
}

fn soulbond_pair_trigger(
    rows: &[Event],
    discovery: EventId,
    first: ObjectRef,
    second: ObjectRef,
    controller: SeatId,
) -> Option<(&Trigger, bool)> {
    let row = super::event_at_rows(rows, discovery)?;
    let EventKind::TriggerDiscovered { occurrence } = &row.kind else { return None };
    let TriggerContext::SubscribedZone { subject, event } = occurrence.context else { return None };
    if first == second || occurrence.source != Some(first) || occurrence.controller != controller
        || occurrence.discovery != Some(discovery) || row.cause != Some(event)
        || occurrence.cause != event || (subject != first && subject != second)
        || !matches!(super::event_at_rows(rows, event)?.kind, EventKind::ZoneChanged {
            origin, destination: Zone::Battlefield, to: Some(object), ..
        } if origin != Zone::Battlefield && object == subject)
    {
        return None;
    }
    Some((occurrence, subject != first))
}

pub(super) fn validate_soulbond_pair_events(rows: &[Event], catalog: &Catalog) -> Result<(), EventError> {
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

fn matches_library_timing(
    subscription: &super::Subscription,
    observer: Observer,
    actor: SeatId,
    owner: SeatId,
    action: super::LibraryActionKind,
) -> bool {
    let super::Timing::Library {
        action: timing,
        player,
    } = &subscription.timing
    else {
        return false;
    };
    timing
        .actor(actor, owner, action)
        .is_some_and(|seat| player.matches(observer.controller, seat))
}

pub(super) fn publish_library_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: super::CommittedLibraryAction,
) -> Result<(), EventError> {
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        |subscription, observer| {
            Ok(matches_library_timing(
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

fn bound_timing_subscription(
    state: &State,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    let event = trigger.cause;
    if subscription.timing == super::Timing::Echo {
        return Ok(
            matches!(trigger.context, TriggerContext::ActualStep { event: actual, .. }
            if actual == event && super::turn_occurrences::echo_upkeep_qualified(state, event, trigger.controller, source)),
        );
    }
    if matches!(
        subscription.timing,
        super::Timing::Attack { .. } | super::Timing::EquippedCombatDamageToPlayer
    ) {
        return Ok(
            bound_occurrence(state, event, trigger.context).is_some_and(|occurrence| {
                occurrence.matches_combat_subscription(subscription, source, trigger.controller)
            }),
        );
    }
    if matches!(trigger.context, TriggerContext::Tap { .. }) {
        return Ok(super::tap::validate_tap_subscription(
            state,
            trigger,
            subscription,
            source,
        ));
    }
    if let TriggerContext::Library { event: bound } = trigger.context {
        return Ok(bound == event
            && matches!(event_kind(state, event),
                Some(EventKind::LibraryAction { actor, owner, action }) if matches_library_timing(
                    subscription,
                    Observer { source, controller: trigger.controller, owner: trigger.controller, zone: Zone::Battlefield },
                    *actor, *owner, *action
                )
            ));
    }
    let zone = match subscription.source {
        super::SourceRoster::Battlefield => Zone::Battlefield,
        super::SourceRoster::Graveyard => Zone::Graveyard,
    };
    let observer = |owner| Observer {
        source,
        owner,
        zone,
        controller: trigger.controller,
    };
    if let TriggerContext::SubscribedZone {
        subject,
        event: actual,
    } = trigger.context
    {
        return Ok(actual == event
            && matches_zone_receipt(
                state,
                event,
                subject,
                subscription,
                observer(trigger.controller),
            )?);
    }
    Ok(match (trigger.context, event_kind(state, event)) {
        (
            TriggerContext::ActualStep {
                event: context,
                turn,
                source_owner,
            },
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step })),
        ) if context == event => match_actual_step(
            subscription,
            observer(source_owner),
            event,
            turn,
            *active,
            *step,
        )?
        .is_some(),
        (
            TriggerContext::Draw { event: context },
            Some(EventKind::CardDrawn {
                seat,
                facts: Some(facts),
            }),
        ) if context == event => {
            matches_draw(subscription, observer(trigger.controller), *seat, *facts)
        }
        _ => false,
    })
}
pub fn publish_action_event(
    state: &mut State,
    catalog: &Catalog,
    mut kind: EventKind,
) -> Result<EventId, EventError> {
    if let EventKind::Cycled {
        seat,
        source,
        ability,
        discard_event,
    } = &kind
    {
        let paid = super::paid_departure(
            state,
            *source,
            *discard_event,
            *seat,
            ability,
            crate::game::artifacts::cost::CostSlotId::SOURCE,
            super::PaidDepartureKind::Discard,
        )?;
        let source_program = catalog
            .card(&paid.before.definition)
            .and_then(|card| card.abilities.iter().find(|program| program.id == *ability));
        if !matches!(source_program.map(|program| &program.kind),
            Some(AbilityKind::Activated { activation })
                if activation.access == crate::game::artifacts::ActivationAccess::CyclingHand)
        {
            return Err(EventError::Invalid(
                "cycle receipt did not pay the exact ordinary Cycling ability",
            ));
        }
        let parent = *discard_event;
        return emit_caused(state, parent, kind);
    }
    let cast = if let EventKind::SpellCast {
        source,
        seat,
        facts,
        ..
    } = &mut kind
    {
        if facts.is_some() {
            return Err(EventError::Invalid(
                "cast producer supplied untrusted occurrence facts",
            ));
        }
        let actual = current_characteristics(state, catalog, *source)
            .map_err(facts_error)?
            .ok_or(EventError::Invalid(
                "cast occurrence has no committed spell incarnation",
            ))?;
        if actual.zone != Zone::Stack || actual.controller != *seat {
            return Err(EventError::Invalid(
                "cast occurrence does not match the committed spell",
            ));
        }
        *facts = Some(actual.clone());
        Some(actual)
    } else {
        None
    };
    let event = emit(state, kind)?;
    if let Some(facts) = cast.as_ref() {
        crate::game::effects::spell_names::record_cast(state, catalog, event)
            .map_err(EventError::Dependency)?;
        discover(state, catalog, event, Occurrence::Cast(facts))?;
    }
    Ok(event)
}

pub(super) fn capture_entry(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    Ok(current_characteristics(state, catalog, reference)
        .map_err(facts_error)?
        .filter(|facts| facts.zone == Zone::Battlefield))
}

struct ZoneObserver {
    source: Observer,
    card: String,
    ability: String,
    subscription: super::Subscription,
    old_entry_wire: bool,
    source_damage: Option<DamageSource>,
}

fn zone_observers(
    state: &State,
    catalog: &Catalog,
    window: ObservationWindow,
) -> Result<Vec<ZoneObserver>, EventError> {
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.face_down || card.phased_out || !state.player(card.controller)?.in_game {
            continue;
        }
        let Some((definition, programs)) = source_programs(&read,catalog,card)? else { continue };
        for ability in programs {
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
                        matches!(
                            subscription.timing,
                            super::Timing::Zone { .. } | super::Timing::KickedEntry
                        ) && subscription.window() == window
                    })
            {
                let source = card.reference();
                if !subscription.intervening.as_ref().is_some_and(super::InterveningCondition::needs_entry_member)
                    && !condition_holds(state, catalog, subscription, card.controller, Some(source))?
                {
                    continue;
                }
                observers.push(ZoneObserver {
                    source: Observer {
                        source,
                        owner: card.owner,
                        controller: card.controller,
                        zone: card.zone,
                    },
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                    subscription: subscription.clone(),
                    old_entry_wire: legacy.is_some(),
                    source_damage: damage_source_for_object(state, catalog, source)?,
                });
            }
        }
    }
    Ok(observers)
}

pub(super) struct ZoneBeforeWindow {
    observers: Vec<ZoneObserver>,
    facts: std::collections::BTreeMap<ObjectRef, CharacteristicFacts>,
}

impl ZoneBeforeWindow {
    pub(super) fn facts(&mut self, subject: ObjectRef) -> Option<CharacteristicFacts> {
        self.facts.remove(&subject)
    }
}

pub(super) fn capture_zone_before(
    state: &State,
    catalog: &Catalog,
    departures: &[ZoneDeparture],
) -> Result<ZoneBeforeWindow, EventError> {
    let prior: Vec<_> = departures
        .iter()
        .filter(|departure| departure.origin == Zone::Battlefield)
        .collect();
    let observers = if prior.is_empty() {
        Vec::new()
    } else {
        zone_observers(state, catalog, ObservationWindow::BeforeDeparture)?
    };
    let mut facts = std::collections::BTreeMap::new();
    for departure in prior {
        if (!observers.is_empty() || super::has_event_time(state)
            && super::entry_observers::needs_departure_names(state, catalog, departure.object))
            && let Some(subject) = current_characteristics(state, catalog, departure.object).map_err(facts_error)?
        {
            facts.insert(departure.object, subject);
        }
    }
    Ok(ZoneBeforeWindow { observers, facts })
}

fn zone_member_at(state: &State, event: EventId) -> Option<ZoneMember<'_>> {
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
    Some(ZoneMember {
        event,
        origin: *origin,
        destination: *destination,
        before: details.as_ref().and_then(|bits| bits.before.as_ref()),
        arrival: entry.as_ref(),
        token: details.as_ref().is_some_and(|bits| bits.token),
        mana_value: details.as_ref().and_then(|bits| bits.mana_value),
        commander_owner: details
            .as_ref()
            .and_then(|bits| bits.commander.map(|commander| commander.owner)),
        kicked_entry: *origin == Zone::Stack && details.as_ref().and_then(|bits| bits.kicked_entry)
            .is_some_and(|cast| matches!(event_kind(state, cast),
                Some(EventKind::SpellCast { source, kicker_paid: true, .. }) if *from == Some(*source))),
    })
}

pub(super) fn publish_zone_subscriptions(
    state: &mut State,
    catalog: &Catalog,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    if events.is_empty() {
        return Ok(());
    }
    let after = if events.iter().any(|&event| {
        zone_member_at(state, event).is_some_and(|member| member.destination == Zone::Battlefield)
    }) {
        zone_observers(state, catalog, ObservationWindow::AfterCommit)?
    } else {
        Vec::new()
    };
    publish_zone_windows(state, before, after, events, |state, observer, members| {
        if observer.subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
            let [member] = members else {
                return Err(EventError::Invalid("entry name check requires one exact arrival"));
            };
            return super::entry_observers::entrant_name_absent(
                state, catalog, observer.source.controller, member.subject, member.event, false,
            );
        }
        let Some(other) = observer.subscription.intervening.as_ref()
            .and_then(super::InterveningCondition::soulbond_other_entry)
        else {
            return Ok(true);
        };
        let [member] = members else {
            return Err(EventError::Invalid("soulbond requires a single actual entry occurrence"));
        };
        soulbond_available(state, catalog, observer.source.source, observer.source.controller,
            other.then_some(member.subject))
    })
}

pub(super) fn publish_prior_zone_subscriptions(
    state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    publish_zone_windows(state, before, Vec::new(), events, |_, _, _| Ok(true))
}

fn publish_zone_windows(
    state: &mut State,
    before: ZoneBeforeWindow,
    after: Vec<ZoneObserver>,
    events: &[EventId],
    mut admit: impl FnMut(&State, &ZoneObserver, &[super::BoundMember]) -> Result<bool, EventError>,
) -> Result<(), EventError> {
    let pending = {
        let members = events
            .iter()
            .map(|&event| {
                zone_member_at(state, event).ok_or(EventError::Invalid(
                    "zone cohort has an absent actual member",
                ))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let mut pending = Vec::new();
        for observer in before.observers.into_iter().chain(after) {
            let contexts = match_zone_batch(
                &observer.subscription,
                observer.source,
                observer.subscription.window(),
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
                    members,
                ));
            }
        }
        pending
    };
    for (source, card, ability, limit, damage, old_wire, members) in pending {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        if let Some(limit) = limit {
            let live = state
                .object(source.source)
                .ok()
                .filter(|live| live.zone == source.zone)
                .map(|live| live.reference());
            let number = turn(state).number;
            if !state
                .events
                .trigger_usage
                .claim(limit, number, source.source, live, &ability)?
            {
                continue;
            }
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
        enqueue_discovery(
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
        )?;
    }
    Ok(())
}

fn matches_zone_receipt(
    state: &State,
    event: EventId,
    subject: ObjectRef,
    subscription: &super::Subscription,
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
            vec![super::BoundMember { event, subject }]
        }
        _ => return Ok(false),
    };
    let expected = match_zone_batch(subscription, observer, subscription.window(), &members)?;
    Ok(claimed
        .first()
        .is_some_and(|first| first.subject == subject)
        && expected == vec![SubscriptionContext::Zone { members: claimed }])
}
pub fn publish_attack_declaration(
    state: &mut State,
    catalog: &Catalog,
    mut declaration: AttackDeclaration,
    attackers: Vec<AttackAssignment>,
) -> Result<EventId, EventError> {
    if declaration.members.len() > u32::MAX as usize
        || declaration.members.len() != attackers.len()
        || declaration
            .members
            .iter()
            .zip(&attackers)
            .any(|(member, attack)| {
                member.facts.reference != attack.attacker
                    || member.facts.controller != declaration.active
                    || member.recipient != attack.recipient()
            })
    {
        return Err(EventError::Invalid(
            "attack facts do not match the committed declaration",
        ));
    }
    for member in &mut declaration.members {
        if !member.equipment.is_empty() {
            return Err(EventError::Invalid(
                "attack producer supplied untrusted equipment facts",
            ));
        }
        member.equipment = attached_equipment_observers(state, catalog, member.facts.reference)?;
    }
    let event = emit(
        state,
        EventKind::Combat(CombatEvent::AttackersDeclared {
            player: declaration.active,
            attackers,
            declaration: Some(declaration.clone()),
        }),
    )?;
    for (index, member) in declaration.members.iter().enumerate() {
        discover(
            state,
            catalog,
            event,
            Occurrence::Attack(member, index as u32),
        )?;
    }
    Ok(event)
}

pub fn publish_blocking_pairs(
    state: &mut State,
    catalog: &Catalog,
    declaration: EventId,
    mut pairs: Vec<DeclaredBlockPair>,
) -> Result<EventId, EventError> {
    use crate::game::combat::rule_modes::BlockCounterpartFacts;

    if state.rules_profile().combat_modes().block_counterparts != BlockCounterpartFacts::Sealed
        || !matches!(event_kind(state, declaration), Some(EventKind::Combat(CombatEvent::AttackersDeclared { .. })))
    {
        return Err(EventError::Invalid("blocking pairs require an admitted attack declaration"));
    }
    let expected = combat::finalized_block_pairs(state, declaration).map_err(EventError::Dependency)?;
    if expected.len() != pairs.len()
        || expected.iter().zip(&pairs).any(|(expected, actual)| {
            expected.attacker != actual.attacker || expected.blocker != actual.blocker
        })
    {
        return Err(EventError::Invalid("blocking pairs differ from the finalized cohort"));
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for pair in &mut pairs {
        let attacker = read.current(pair.attacker).map_err(EventError::Dependency)?;
        let blocker = read.current(pair.blocker).map_err(EventError::Dependency)?;
        if attacker.is_none() || blocker.is_none()
            || attacker != pair.attacker_facts || blocker != pair.blocker_facts
            || !pair.equipment.is_empty()
        {
            return Err(EventError::Invalid("blocking pair counterpart facts are not current"));
        }
        pair.equipment = attached_equipment_observers(state, catalog, pair.attacker)?;
        pair.equipment.extend(attached_equipment_observers(state, catalog, pair.blocker)?);
    }
    let event = emit_caused(state, declaration, EventKind::Combat(CombatEvent::BlockingPairs { declaration, pairs }))?;
    if super::has_event_time(state) {
        super::combat_observers::publish_blocks(state, catalog, event)?;
    }
    Ok(event)
}

pub(super) fn attached_equipment_observers(
    state: &State,
    catalog: &Catalog,
    wearer: ObjectRef,
) -> Result<Vec<crate::game::attachments::AttachedCombatObserver>, EventError> {
    if catalog.schema_version() < 5 {
        return Ok(Vec::new());
    }
    let Ok(card) = state.object(wearer) else {
        return Ok(Vec::new());
    };
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut equipment = Vec::new();
    for &source in &card.attachments {
        if let Some(observer) = crate::game::attachments::current_equipment_observer(&read, source)
            .map_err(EventError::Dependency)?
        {
            if observer.wearer != wearer {
                return Err(EventError::Invalid(
                    "committed combat equipment link is not reciprocal",
                ));
            }
            equipment.push(observer);
        }
    }
    Ok(equipment)
}

pub(super) fn discover_dealt(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    target: DamageTarget,
    combat: bool,
) -> Result<(), EventError> {
    let recipient = match target {
        DamageTarget::Player(seat) => seat,
        DamageTarget::Object(reference) => state.object(reference)?.controller,
    };
    let equipment = match event_kind(state, event) {
        Some(EventKind::Damage { equipment, .. }) => equipment.clone(),
        _ => {
            return Err(EventError::Invalid(
                "damage trigger lacks actual committed damage",
            ));
        }
    };
    discover(
        state,
        catalog,
        event,
        Occurrence::Damage {
            recipient,
            combat,
            target,
            equipment: &equipment,
        },
    )
}

pub(super) fn discover_life(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    seat: SeatId,
    direction: LifeDirection,
) -> Result<(), EventError> {
    discover(state, catalog, event, Occurrence::Life { seat, direction })
}

fn event_kind(state: &State, event: EventId) -> Option<&EventKind> {
    super::event_at(state, event).map(|actual| &actual.kind)
}

fn attack_declaration(kind: &EventKind) -> Option<&AttackDeclaration> {
    if let EventKind::Combat(CombatEvent::AttackersDeclared { declaration, .. }) = kind {
        declaration.as_ref()
    } else {
        None
    }
}

fn declared_member(
    state: &State,
    event: EventId,
    member: u32,
    attacker: ObjectRef,
    recipient: AttackRecipient,
) -> bool {
    matches!(
        event_kind(state, event).and_then(attack_declaration),
        Some(declaration)
            if declaration.members.get(member as usize).is_some_and(|member|
                member.facts.reference == attacker && member.recipient == recipient)
    )
}

pub fn attack_recipient_for_trigger(
    state: &State,
    context: &TriggerContext,
) -> Result<Option<AttackRecipient>, EventError> {
    let TriggerContext::Attack {
        declaration,
        member,
        attacker,
        recipient,
    } = *context
    else {
        return Err(EventError::Invalid(
            "attack result lacks an occurrence binding",
        ));
    };
    if !declared_member(state, declaration, member, attacker, recipient) {
        return Err(EventError::Invalid(
            "attack result does not match the original declaration",
        ));
    }
    if state
        .object(attacker)
        .is_ok_and(|card| card.zone == Zone::Battlefield)
    {
        return combat::attack_recipient_for_declaration(state, declaration, attacker)
            .map_err(facts_error);
    }
    state
        .events
        .departures
        .attack(attacker, declaration)
        .map(|entry| entry.recipient)
        .ok_or(EventError::Invalid(
            "attack result has no saved departure relationship",
        ))
}

pub fn validate_trigger_receipt(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    if trigger.id.0 == 0 || trigger.id.0 > state.events.triggers.last_id() {
        return Err(EventError::Invalid(
            "trigger occurrence ID is not allocated",
        ));
    }
    let definition = catalog
        .card(&trigger.card)
        .ok_or(EventError::Invalid("trigger definition is absent"))?;
    let ability = definition
        .abilities
        .iter()
        .find(|ability| ability.id == trigger.ability)
        .ok_or(EventError::Invalid(
            "trigger ability does not belong to that card",
        ))?;
    if trigger.source_damage.is_some_and(|source| {
        source.object != trigger.source || source.controller != trigger.controller
    }) {
        return Err(EventError::Invalid("trigger source receipt diverged"));
    }
    let cause = trigger.cause;
    if !trigger.context.is_none() && !trigger.discovery.is_some_and(|id| {
        matches!(super::event_at(state, id),
            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *parent == cause && occurrence == trigger)
    }) {
        return Err(EventError::Invalid("trigger discovery receipt does not match this stack occurrence"));
    }
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Err(EventError::Invalid(
            "receipt does not identify a triggered ability",
        ));
    };
    let bound = if let TriggerContext::Delayed { event } = trigger.context {
        super::triggers::valid_delayed_binding(state, trigger, event)
    } else if trigger.context.is_none() {
        trigger.discovery.is_none()
            && event == &TriggerEvent::SelfEnteredBattlefield
            && event_kind(state, cause).is_some()
    } else if let Some(source) = trigger.source.filter(|_| !event.subscriptions().is_empty()) {
        let mut bound = false;
        for subscription in event.subscriptions() {
            if matches!(subscription.timing,
                super::Timing::EquippedBlockedByCreature | super::Timing::ControlledCombatDamageToPlayer { .. })
            {
                bound |= super::combat_observers::matches_receipt(state, trigger, subscription, source)?;
            } else {
                bound |= bound_timing_subscription(state, trigger, subscription, source)?;
            }
        }
        bound
    } else {
        trigger.source.is_some_and(|source| {
            bound_occurrence(state, cause, trigger.context)
                .is_some_and(|occurrence| occurrence.matches(event, source, trigger.controller))
        })
    };
    if !bound {
        return Err(EventError::Invalid(
            "trigger context differs from its committed event",
        ));
    }
    Ok(())
}

fn bound_occurrence(
    state: &State,
    cause: EventId,
    context: TriggerContext,
) -> Option<Occurrence<'_>> {
    let kind = event_kind(state, cause)?;
    match (context, kind) {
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
        ) if declaration == cause => {
            let row = attack_declaration(kind)?.members.get(member as usize)?;
            (attacker == row.facts.reference && recipient == row.recipient)
                .then_some(Occurrence::Attack(row, member))
        }
        (
            TriggerContext::Damage { event },
            EventKind::Damage {
                dealt,
                combat,
                affected: Some(recipient),
                target,
                equipment,
                ..
            },
        ) if event == cause && *dealt > 0 => Some(Occurrence::Damage {
            recipient: *recipient,
            combat: *combat,
            target: *target,
            equipment,
        }),
        (TriggerContext::Life { event }, EventKind::LifeGained { seat, amount, .. })
            if event == cause && *amount > 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Gain,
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
        }),
        (TriggerContext::Life { event }, EventKind::LifeChanged { seat, delta })
            if event == cause && *delta < 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Loss,
            })
        }
        _ => None,
    }
}

pub fn has_waiting_triggers(state: &State) -> bool {
    state.events.triggers.waiting().next().is_some()
}

pub fn validate_waiting_trigger_receipts(
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    for trigger in state.events.triggers.waiting() {
        validate_trigger_receipt(state, catalog, trigger)?;
    }
    Ok(())
}
