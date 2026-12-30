use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture, emit, emit_caused, tail,
};
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::artifacts::{AbilityKind, Catalog, Operation, TriggerEvent};
use crate::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent,
};
use crate::game::layers::{CharacteristicFacts, MatchContext, current_characteristics, matches};
use crate::game::scheduler::stack;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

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
    Life {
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct AttackDeparture {
    declaration: EventId,
    attacker: ObjectRef,
    recipient: Option<AttackRecipient>,
}

/// Last-known damage traits for an exact incarnation that actually departed.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DamageDeparture {
    pub source: DamageSource,
    pub event: EventId,
}
#[derive(Clone, Copy)]
enum Occurrence<'a> {
    Cast(&'a CharacteristicFacts),
    Entry(&'a CharacteristicFacts),
    Attack(&'a CharacteristicFacts, AttackRecipient, u32),
    Damage {
        recipient: SeatId,
        combat: bool,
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
            Self::Attack(facts, recipient, member) => TriggerContext::Attack {
                declaration: event,
                member,
                attacker: facts.reference,
                recipient,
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
            (Self::Entry(facts), TriggerEvent::SelfEnteredBattlefield)
            | (Self::Attack(facts, ..), TriggerEvent::SelfAttacked) => facts.reference == source,
            (Self::Cast(facts), TriggerEvent::SpellCast { predicate })
            | (Self::Entry(facts), TriggerEvent::EnteredBattlefield { predicate })
            | (Self::Attack(facts, ..), TriggerEvent::Attacked { predicate }) => {
                matches(facts, predicate, relative)
            }
            (
                Self::Damage { recipient, combat },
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
            _ => false,
        }
    }
}

fn facts_error(error: impl std::fmt::Display) -> EventError {
    EventError::Dependency(error.to_string())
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
    Ok(Some(DamageSource::from_facts(&facts, card.commander)))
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
    let departure = state
        .events
        .damage_departures
        .iter()
        .find(|receipt| receipt.source.object == Some(reference))
        .map(|receipt| receipt.source);
    Ok(departure.or(sealed))
}

fn damage_instruction(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::Damage { .. } | Operation::DamageTo { .. }
    )
}

/// Capture only departures needed by existing stack and waiting frames.
/// This reads before any simultaneous move or layer invalidation.
pub(super) fn capture_damage_departures(
    state: &State,
    catalog: &Catalog,
    departures: &[ZoneDeparture],
) -> Result<BTreeMap<ObjectRef, DamageSource>, EventError> {
    if !departures
        .iter()
        .any(|departure| departure.origin == Zone::Battlefield)
    {
        return Ok(BTreeMap::new());
    }
    let mut demanded = BTreeSet::new();
    for entry in stack(state) {
        if let Some(ability) = entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|id| catalog.ability(id))
        {
            if ability
                .instructions
                .iter()
                .skip(entry.instruction)
                .any(damage_instruction)
            {
                demanded.extend(entry.object.source);
            }
        }
    }
    for trigger in state.events.triggers.waiting() {
        if catalog
            .ability(&trigger.ability)
            .is_some_and(|ability| ability.instructions.iter().any(damage_instruction))
        {
            demanded.extend(trigger.source);
        }
    }
    let mut captured = BTreeMap::new();
    for departure in departures {
        if departure.origin == Zone::Battlefield && demanded.contains(&departure.object) {
            let facts = damage_source_for_object(state, catalog, departure.object)?.ok_or(
                EventError::Invalid("departing damage source lacks current characteristics"),
            )?;
            captured.insert(departure.object, facts);
        }
    }
    Ok(captured)
}

pub(super) fn validate_damage_departure_history(
    state: &super::EventState,
) -> Result<(), EventError> {
    let mut distinct = BTreeSet::new();
    for receipt in &state.damage_departures {
        let reference = receipt
            .source
            .object
            .ok_or(EventError::Invalid("damage departure lacks an incarnation"))?;
        if !distinct.insert(reference)
            || !matches!(
                event_at(state, receipt.event),
                Some(Event {
                    kind: EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, .. },
                    ..
                }) if *from == reference
            )
        {
            return Err(EventError::Invalid(
                "damage departure differs from its committed zone event",
            ));
        }
    }
    Ok(())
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
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid("trigger source roster is stale"))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
                "trigger source has no loaded definition",
            ))?;
            let reference = card.reference();
            let matches = definition.abilities.iter()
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
                        card: card.definition.clone(),
                        ability: ability.id.clone(),
                    },
                    source_damage,
                ));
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

pub fn publish_action_event(
    state: &mut State,
    catalog: &Catalog,
    mut kind: EventKind,
) -> Result<EventId, EventError> {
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

pub(super) fn discover_entry(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    facts: &CharacteristicFacts,
) -> Result<(), EventError> {
    discover(state, catalog, event, Occurrence::Entry(facts))
}

pub fn publish_attack_declaration(
    state: &mut State,
    catalog: &Catalog,
    declaration: AttackDeclaration,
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
                    || member.recipient != AttackRecipient::Player(attack.defender)
            })
    {
        return Err(EventError::Invalid(
            "attack facts do not match the committed declaration",
        ));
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
            Occurrence::Attack(&member.facts, member.recipient, index as u32),
        )?;
    }
    Ok(event)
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
    discover(
        state,
        catalog,
        event,
        Occurrence::Damage { recipient, combat },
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

fn event_at(state: &super::EventState, event: EventId) -> Option<&Event> {
    let index = usize::try_from(event.0.checked_sub(1)?).ok()?;
    let actual = state.journal.get(index)?;
    (actual.id == event).then_some(actual)
}

fn event_kind(state: &State, event: EventId) -> Option<&EventKind> {
    event_at(&state.events, event).map(|actual| &actual.kind)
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

/// Record the current relation of every departing declared attacker. A stored
/// None is a real previous result, distinct from an absent receipt.
pub(super) fn capture_attack_departures(
    state: &State,
    departures: &[ZoneDeparture],
) -> Vec<AttackDeparture> {
    let Some(declaration_id) = combat::declaration_id(state) else {
        return Vec::new();
    };
    let Some(declaration) = event_kind(state, declaration_id).and_then(attack_declaration) else {
        return Vec::new();
    };
    departures
        .iter()
        .filter(|departure| departure.origin == Zone::Battlefield)
        .filter(|departure| {
            declaration
                .members
                .iter()
                .any(|member| member.facts.reference == departure.object)
        })
        .map(|departure| AttackDeparture {
            declaration: declaration_id,
            attacker: departure.object,
            recipient: combat::attack_recipient(state, departure.object),
        })
        .collect()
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
        .attack_departures
        .iter()
        .find(|entry| entry.declaration == declaration && entry.attacker == attacker)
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
        matches!(event_at(&state.events, id),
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
    let bound = if trigger.context.is_none() {
        trigger.discovery.is_none()
            && event == &TriggerEvent::SelfEnteredBattlefield
            && event_kind(state, cause).is_some()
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
                .then_some(Occurrence::Attack(&row.facts, recipient, member))
        }
        (
            TriggerContext::Damage { event },
            EventKind::Damage {
                dealt,
                combat,
                affected: Some(recipient),
                ..
            },
        ) if event == cause && *dealt > 0 => Some(Occurrence::Damage {
            recipient: *recipient,
            combat: *combat,
        }),
        (TriggerContext::Life { event }, EventKind::LifeGained { seat, amount, .. })
            if event == cause && *amount > 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Gain,
            })
        }
        (TriggerContext::Life { event }, EventKind::LifeLost { seat, amount, .. })
            if event == cause && *amount > 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Loss,
            })
        }
        _ => None,
    }
}

pub(super) fn validate_attack_history(state: &super::EventState) -> Result<(), EventError> {
    let history = |id| event_at(state, id).and_then(|row| attack_declaration(&row.kind));
    if state.attack_departures.iter().any(|departure| {
        history(departure.declaration).is_none_or(|declaration| {
            !declaration
                .members
                .iter()
                .any(|member| member.facts.reference == departure.attacker)
        })
    }) {
        return Err(EventError::Invalid(
            "attack relationship checkpoint is invalid",
        ));
    }
    Ok(())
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
