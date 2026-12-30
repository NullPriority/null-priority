//! Capture exactly the facts still required after an authoritative departure.

use super::history::event_at_rows;
use super::occurrences::{ZoneBeforeWindow, capture_zone_before, publish_prior_zone_subscriptions};
use super::{DamageSource, Event, EventError, EventId, EventKind, ZoneDeparture};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::quantity::{
    AmountExpr, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity,
};
use crate::game::artifacts::{AbilityId, Catalog, Operation};
use crate::game::combat::{self, AttackRecipient, CombatEvent};
use crate::game::layers::{
    CharacteristicFacts, MatchContext, ReadStage, current_characteristics, read_quantity,
    read_source_stat,
};
use crate::game::scheduler::{SchedulerEvent, stack};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Target;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidDepartureKind {
    Discard,
    Sacrifice,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DepartureCause {
    Move,
    PaidCost {
        payer: SeatId,
        ability: AbilityId,
        cost_slot: CostSlotId,
        operation: PaidDepartureKind,
    },
    EliminatedOwner {
        seat: SeatId,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "operand", rename_all = "snake_case")]
pub enum QuantityDemand {
    SourceStat(EffectiveStat),
    AttachedQuery(QueryQuantity),
}

/// These flags come from already-bound and supported source/observer
/// instructions. No full card or State copy is part of a departure.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DepartureDemand {
    pub effective: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachmentFacts {
    pub attached_to: Option<AttachmentTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_timestamp: Option<u64>,
    pub attachments: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackFacts {
    pub declaration: EventId,
    /// An explicit absent edge is different from an uncaptured relationship.
    pub recipient: Option<AttackRecipient>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuantitySeal {
    pub demand: QuantityDemand,
    /// Missing power is distinct from a valid zero count.
    pub value: Option<i32>,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct DepartureFacts {
    #[serde(skip_serializing_if = "Option::is_none")]
    effective: Option<CharacteristicFacts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    damage: Option<DamageSource>,
    #[serde(skip_serializing_if = "Option::is_none")]
    attachments: Option<AttachmentFacts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    attack: Option<AttackFacts>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    quantities: Vec<QuantitySeal>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DepartureReceipt {
    pub before: ZoneDeparture,
    pub event: EventId,
    pub destination: Zone,
    pub arrival: ObjectRef,
    pub cause: DepartureCause,
    pub facts: DepartureFacts,
}

impl DepartureReceipt {
    pub fn damage_source(&self) -> Option<DamageSource> {
        self.facts.damage.or_else(|| {
            self.facts
                .effective
                .as_ref()
                .map(|facts| DamageSource::from_facts(facts, self.before.commander))
        })
    }

    pub fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }

    pub fn attachments(&self) -> Option<&AttachmentFacts> {
        self.facts.attachments.as_ref()
    }

    pub fn attack(&self, declaration: EventId) -> Option<AttackFacts> {
        self.facts
            .attack
            .filter(|facts| facts.declaration == declaration)
    }

    pub fn quantity(&self, demand: &QuantityDemand) -> Option<&QuantitySeal> {
        self.facts
            .quantities
            .iter()
            .find(|sealed| sealed.demand == *demand)
    }

    fn validate_link(&self, event: &Event) -> Result<(), EventError> {
        let origin = self.before.origin;
        let reference = self.before.object;
        let arrival = self.arrival;
        if event.id != self.event
            || self.event.0 == 0
            || reference.id != arrival.id
            || reference.incarnation.checked_add(1) != Some(arrival.incarnation)
        {
            return Err(EventError::Invalid(
                "invalid departure event or arrival identity",
            ));
        }

        let linked = match (&self.cause, &event.kind) {
            (
                DepartureCause::EliminatedOwner { seat },
                EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: actual }),
            ) => *seat == self.before.owner && seat == actual && self.destination == Zone::Outside,
            (
                DepartureCause::Move | DepartureCause::PaidCost { .. },
                EventKind::ZoneChanged {
                    from,
                    origin: actual_origin,
                    to,
                    destination,
                    ..
                },
            ) => {
                origin == *actual_origin
                    && self.destination == *destination
                    && (from.is_some() || to.is_some())
                    && from.is_none_or(|old| old == reference)
                    && to.is_none_or(|new| new == arrival)
            }
            _ => false,
        };
        if !linked {
            return Err(EventError::Invalid(
                "departure does not match its committed event",
            ));
        }

        if let DepartureCause::PaidCost {
            payer,
            ability,
            operation,
            ..
        } = &self.cause
        {
            let subject_matches = match operation {
                PaidDepartureKind::Discard => origin == Zone::Hand && self.before.owner == *payer,
                PaidDepartureKind::Sacrifice => {
                    origin == Zone::Battlefield && self.before.controller == *payer
                }
            };
            if ability.is_empty() || !subject_matches {
                return Err(EventError::Invalid(
                    "paid departure has the wrong cost subject",
                ));
            }
        }

        if self.facts.effective.as_ref().is_some_and(|facts| {
            facts.reference != reference
                || facts.zone != origin
                || facts.controller != self.before.controller
        }) || self.facts.damage.is_some_and(|facts| {
            facts.object != Some(reference) || facts.controller != self.before.controller
        }) {
            return Err(EventError::Invalid(
                "departure characteristics have a different subject",
            ));
        }
        if let Some(attack) = self.facts.attack {
            if attack.declaration.0 == 0
                || attack.declaration >= self.event
                || origin != Zone::Battlefield
            {
                return Err(EventError::Invalid(
                    "departure has an invalid attack relationship",
                ));
            }
        }
        if self
            .facts
            .quantities
            .iter()
            .enumerate()
            .any(|(index, seal)| {
                self.facts.quantities[..index]
                    .iter()
                    .any(|previous| previous.demand == seal.demand)
            })
        {
            return Err(EventError::Invalid("departure repeats a quantity demand"));
        }
        Ok(())
    }
}

/// Stage the facts before attachment clearing, incarnation updates, or
/// elimination. This unpublished value is consumed into a real event receipt.
pub struct CapturedDeparture {
    before: ZoneDeparture,
    cause: DepartureCause,
    facts: DepartureFacts,
}

impl CapturedDeparture {
    pub fn capture(
        state: &State,
        catalog: &Catalog,
        before: ZoneDeparture,
        cause: DepartureCause,
        demand: &DepartureDemand,
    ) -> Result<Self, EventError> {
        let source = before.object;
        let card = state.object(source)?;
        if card.zone != before.origin
            || card.owner != before.owner
            || card.controller != before.controller
            || card.definition != before.definition
            || card.physical != before.physical
            || card.commander != before.commander
        {
            return Err(EventError::Invalid(
                "departure facts belong to an earlier object state",
            ));
        }
        let full = if demand.effective || demand.damage {
            Some(
                current_characteristics(state, catalog, source)
                    .map_err(EventError::Dependency)?
                    .ok_or(EventError::Invalid(
                        "departure requires sealed characteristics",
                    ))?,
            )
        } else {
            None
        };
        let damage = if demand.damage && (!demand.effective || catalog.schema_version() >= 4) {
            full.as_ref()
                .map(|facts| DamageSource::from_facts_for_catalog(facts, before.commander, catalog))
        } else {
            None
        };
        let mut quantities = Vec::with_capacity(demand.quantities.len());
        let context = MatchContext {
            controller: before.controller,
            source: Some(source),
        };
        for query in &demand.quantities {
            if quantities
                .iter()
                .any(|known: &QuantitySeal| known.demand == *query)
            {
                continue;
            }
            let value = match query {
                QuantityDemand::SourceStat(stat) => {
                    if let Some(facts) = &full {
                        match stat {
                            EffectiveStat::Power => facts.power,
                            EffectiveStat::Toughness => facts.toughness,
                        }
                    } else {
                        read_source_stat(state, catalog, source, *stat)
                            .map_err(EventError::Dependency)?
                    }
                }
                QuantityDemand::AttachedQuery(quantity) => {
                    if quantity.domain != QueryDomain::AttachedToSource {
                        return Err(EventError::Unsupported(
                            "departure query lacks an exact attachment domain",
                        ));
                    }
                    read_quantity(state, catalog, quantity, context, ReadStage::StablePublic)
                        .map_err(EventError::Dependency)?
                }
            };
            quantities.push(QuantitySeal {
                demand: query.clone(),
                value,
            });
        }
        // The canonical State validator owns reciprocal attachment integrity.
        // Copy the identities before its one commit detaches any member.
        let attachments = demand.attachments.then(|| AttachmentFacts {
            attached_to: card.attached_to,
            attachment_timestamp: card.attachment_timestamp,
            attachments: card.attachments.iter().copied().collect(),
        });
        let attack = demand
            .attack_declaration
            .map(|declaration| {
                combat::attack_recipient_for_declaration(state, declaration, source)
                    .map(|recipient| AttackFacts {
                        declaration,
                        recipient,
                    })
                    .map_err(EventError::Dependency)
            })
            .transpose()?;
        Ok(Self {
            before,
            cause,
            facts: DepartureFacts {
                effective: if demand.effective { full } else { None },
                damage,
                attachments,
                attack,
                quantities,
            },
        })
    }

    pub fn bind(
        self,
        event: &Event,
        destination: Zone,
        arrival: ObjectRef,
    ) -> Result<DepartureReceipt, EventError> {
        let receipt = DepartureReceipt {
            before: self.before,
            cause: self.cause,
            facts: self.facts,
            event: event.id,
            destination,
            arrival,
        };
        receipt.validate_link(event)?;
        Ok(receipt)
    }
}

/// One exact-incarnation lookup shared by delayed, attacking, paid, and
/// already-placed sources. Rows are sorted by typed incarnation identity for
/// JSON-safe storage, without repeating the key outside the receipt.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct DepartureHistory(Vec<DepartureRow>);

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "scope", content = "receipt", rename_all = "snake_case")]
enum DepartureRow {
    Committed(DepartureReceipt),
    Legacy(LegacyDeparture),
}

impl DepartureRow {
    fn subject(&self) -> ObjectRef {
        match self {
            Self::Committed(row) => row.before.object,
            Self::Legacy(row) => row.subject,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LegacyAttackDeparture {
    pub declaration: EventId,
    pub attacker: ObjectRef,
    pub recipient: Option<AttackRecipient>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LegacyDamageDeparture {
    pub source: DamageSource,
    pub event: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct LegacyDeparture {
    subject: ObjectRef,
    damage: Option<LegacyDamageDeparture>,
    attack: Option<AttackFacts>,
}

impl DepartureHistory {
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub fn record(&mut self, receipt: DepartureReceipt, event: &Event) -> Result<(), EventError> {
        receipt.validate_link(event)?;
        let index = match self
            .0
            .binary_search_by_key(&receipt.before.object, DepartureRow::subject)
        {
            Ok(_) => return Err(EventError::Invalid("one incarnation has two departures")),
            Err(index) => index,
        };
        self.0.insert(index, DepartureRow::Committed(receipt));
        Ok(())
    }

    fn index(&self, reference: ObjectRef) -> Result<usize, usize> {
        self.0
            .binary_search_by_key(&reference, DepartureRow::subject)
    }

    pub fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => Some(receipt),
            DepartureRow::Legacy(_) => None,
        }
    }

    pub(super) fn damage_source(&self, reference: ObjectRef) -> Option<DamageSource> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => receipt.damage_source(),
            DepartureRow::Legacy(legacy) => legacy.damage.map(|receipt| receipt.source),
        }
    }

    pub(super) fn attack(&self, reference: ObjectRef, declaration: EventId) -> Option<AttackFacts> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => receipt.attack(declaration),
            DepartureRow::Legacy(legacy) => legacy
                .attack
                .filter(|facts| facts.declaration == declaration),
        }
    }

    pub(super) fn restore_legacy(
        &mut self,
        attacks: Vec<LegacyAttackDeparture>,
        damages: Vec<LegacyDamageDeparture>,
    ) -> Result<(), EventError> {
        for row in attacks {
            let exact = self.legacy_row(row.attacker)?;
            if exact
                .attack
                .replace(AttackFacts {
                    declaration: row.declaration,
                    recipient: row.recipient,
                })
                .is_some()
            {
                return Err(EventError::Invalid("duplicate legacy attack departure"));
            }
        }
        for row in damages {
            let subject = row
                .source
                .object
                .ok_or(EventError::Invalid("legacy departure lacks exact subject"))?;
            if self.legacy_row(subject)?.damage.replace(row).is_some() {
                return Err(EventError::Invalid("duplicate legacy damage departure"));
            }
        }
        Ok(())
    }

    fn legacy_row(&mut self, subject: ObjectRef) -> Result<&mut LegacyDeparture, EventError> {
        let index = match self.index(subject) {
            Ok(index) => index,
            Err(index) => {
                self.0.insert(
                    index,
                    DepartureRow::Legacy(LegacyDeparture {
                        subject,
                        damage: None,
                        attack: None,
                    }),
                );
                index
            }
        };
        let DepartureRow::Legacy(row) = &mut self.0[index] else {
            return Err(EventError::Invalid(
                "legacy departure duplicates a committed exact subject",
            ));
        };
        Ok(row)
    }
    pub fn at_event(&self, reference: ObjectRef, event: EventId) -> Option<&DepartureReceipt> {
        self.get(reference).filter(|receipt| receipt.event == event)
    }

    pub fn paid(
        &self,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        cost_slot: CostSlotId,
        operation: PaidDepartureKind,
    ) -> Result<&DepartureReceipt, EventError> {
        let receipt = self.at_event(reference, event).ok_or(EventError::Invalid(
            "paid cost has no exact departure receipt",
        ))?;
        if !matches!(&receipt.cause, DepartureCause::PaidCost {
            payer: actual_payer, ability: actual_ability, cost_slot: actual_slot, operation: actual_kind
        } if (*actual_payer, actual_ability.as_str(), *actual_slot, *actual_kind)
            == (payer, ability, cost_slot, operation))
        {
            return Err(EventError::Invalid(
                "departure is not the offered paid cost",
            ));
        }
        Ok(receipt)
    }

    pub fn retain_referenced(&mut self, mut referenced: impl FnMut(ObjectRef) -> bool) {
        self.0.retain(|row| referenced(row.subject()));
    }

    pub fn validate(&self, events: &[Event]) -> Result<(), EventError> {
        let mut prior = None;
        for row in &self.0 {
            let subject = row.subject();
            if prior.is_some_and(|reference| reference >= subject) {
                return Err(EventError::Invalid(
                    "departures are duplicated or out of order",
                ));
            }
            let attack = match row {
                DepartureRow::Committed(receipt) => {
                    let event = event_at_rows(events, receipt.event).ok_or(EventError::Invalid(
                        "departure event is outside the retained history",
                    ))?;
                    receipt.validate_link(event)?;
                    receipt.facts.attack
                }
                DepartureRow::Legacy(legacy) => {
                    if let Some(damage) = legacy.damage {
                        let exact = damage.source.object == Some(subject)
                            && matches!(
                                event_at_rows(events, damage.event),
                                Some(Event { kind: EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, .. }, .. })
                                    if *from == subject
                            );
                        if !exact {
                            return Err(EventError::Invalid(
                                "legacy damage departure has no exact event",
                            ));
                        }
                    }
                    legacy.attack
                }
            };
            if let Some(attack) = attack {
                let declared = event_at_rows(events, attack.declaration).is_some_and(|row| {
                    matches!(&row.kind, EventKind::Combat(CombatEvent::AttackersDeclared {
                        declaration: Some(declaration), ..
                    }) if declaration.members.iter().any(|member| member.facts.reference == subject))
                });
                if !declared {
                    return Err(EventError::Invalid(
                        "departure attack receipt names a different attacker",
                    ));
                }
            }
            prior = Some(subject);
        }
        Ok(())
    }
}
pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
    state.events.departures.get(reference)
}

pub fn paid_departure<'a>(
    state: &'a State,
    reference: ObjectRef,
    event: EventId,
    payer: SeatId,
    ability: &str,
    slot: CostSlotId,
    kind: PaidDepartureKind,
) -> Result<&'a DepartureReceipt, EventError> {
    state
        .events
        .departures
        .paid(reference, event, payer, ability, slot, kind)
}

pub(super) type DepartureRequests = BTreeMap<ObjectRef, (DepartureCause, DepartureDemand)>;

pub(super) fn capture_batch(
    state: &State,
    catalog: &Catalog,
    prior: &[ZoneDeparture],
    mut requests: DepartureRequests,
) -> Result<BTreeMap<ObjectRef, CapturedDeparture>, EventError> {
    if prior
        .iter()
        .any(|departure| departure.origin == Zone::Battlefield)
    {
        let refs: std::collections::BTreeSet<_> =
            prior.iter().map(|departure| departure.object).collect();
        for entry in stack(state) {
            note_attack(&mut requests, &refs, entry.trigger_context);
            if let Some(ability) = entry
                .object
                .program
                .ability
                .as_deref()
                .and_then(|id| catalog.ability(id))
            {
                add_program_demands(
                    &mut requests,
                    &refs,
                    entry.object.source,
                    &entry.object.targets,
                    ability.instructions.iter().skip(entry.instruction),
                );
            }
        }
        for waiting in state
            .events
            .triggers
            .waiting()
            .chain(crate::game::scheduler::pending_trigger_frames(state))
        {
            note_attack(&mut requests, &refs, waiting.context);
            if let Some(ability) = catalog.ability(&waiting.ability) {
                add_program_demands(
                    &mut requests,
                    &refs,
                    waiting.source,
                    &[],
                    ability.instructions.iter(),
                );
            }
        }
    }
    let mut captured = BTreeMap::new();
    for departure in prior {
        if let Some((cause, demand)) = requests.remove(&departure.object) {
            captured.insert(
                departure.object,
                CapturedDeparture::capture(state, catalog, departure.clone(), cause, &demand)?,
            );
        }
    }
    if !requests.is_empty() {
        return Err(EventError::Invalid(
            "departure requests do not match the committed cohort",
        ));
    }
    Ok(captured)
}

fn note_attack(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext,
) {
    if let super::TriggerContext::Attack {
        attacker,
        declaration,
        ..
    } = context
    {
        if refs.contains(&attacker) {
            requests
                .entry(attacker)
                .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
                .1
                .attack_declaration = Some(declaration);
        }
    }
}

fn add_program_demands<'a>(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    source: Option<ObjectRef>,
    targets: &[Target],
    instructions: impl Iterator<Item = &'a Operation>,
) {
    for operation in instructions {
        if let Some(source) = source.filter(|reference| refs.contains(reference)) {
            if operation.uses_damage_source() {
                requests
                    .entry(source)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
                    .1
                    .damage = true;
            }
            for expression in operation.amount_operands() {
                let demand = match expression {
                    AmountExpr::SourceStat {
                        characteristic,
                        read: ObjectRead::CurrentOrDeparture,
                    } => Some(QuantityDemand::SourceStat(*characteristic)),
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::CurrentOrDeparture,
                    } => Some(QuantityDemand::AttachedQuery(quantity.clone())),
                    _ => None,
                };
                if let Some(demand) = demand {
                    requests
                        .entry(source)
                        .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
                        .1
                        .quantities
                        .push(demand);
                }
            }
        }
        if let Some(Target::Object { object }) = operation
            .target_controller_slot()
            .and_then(|slot| targets.get(slot))
        {
            if refs.contains(object) {
                requests
                    .entry(*object)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()));
            }
        }
        if let Operation::OptionalControlled { optional } = operation {
            add_program_demands(requests, refs, source, targets, optional.body.iter());
        }
    }
}

pub(super) fn record_captured(
    state: &mut State,
    capture: CapturedDeparture,
    event: EventId,
    destination: Zone,
    arrival: ObjectRef,
) -> Result<(), EventError> {
    let row = event_at_rows(&state.events.journal, event)
        .ok_or(EventError::Invalid("actual departure event is absent"))?;
    let receipt = capture.bind(row, destination, arrival)?;
    state.events.departures.record(receipt, row)
}

pub(crate) struct EliminationDeparturePlan {
    before: ZoneBeforeWindow,
    prior: Vec<ZoneDeparture>,
    captures: BTreeMap<ObjectRef, CapturedDeparture>,
}

pub(crate) fn capture_elimination_departures(
    state: &State,
    catalog: &Catalog,
    seats: &[SeatId],
) -> Result<EliminationDeparturePlan, EventError> {
    let prior: Vec<_> = state
        .cards()
        .filter(|card| {
            seats.contains(&card.owner) && card.zone == Zone::Battlefield && !card.phased_out
        })
        .map(|card| ZoneDeparture {
            object: card.reference(),
            origin: card.zone,
            definition: card.definition.clone(),
            owner: card.owner,
            controller: card.controller,
            physical: card.physical,
            commander: card.commander,
        })
        .collect();
    let before = capture_zone_before(state, catalog, &prior)?;
    let mut captures = capture_batch(state, catalog, &prior, BTreeMap::new())?;
    for capture in captures.values_mut() {
        capture.cause = DepartureCause::EliminatedOwner {
            seat: capture.before.owner,
        };
    }
    Ok(EliminationDeparturePlan {
        before,
        prior,
        captures,
    })
}

pub(crate) fn publish_elimination_departures(
    state: &mut State,
    mut plan: EliminationDeparturePlan,
    actual: &[(ObjectRef, ObjectRef)],
    eliminated: &[(SeatId, EventId)],
) -> Result<(), EventError> {
    let ongoing = state.live_seats().count() > 1;
    let mut leaves = Vec::new();
    for before in plan.prior {
        let (_, arrival) =
            actual
                .iter()
                .find(|(old, _)| *old == before.object)
                .ok_or(EventError::Invalid(
                    "actual elimination is missing a battlefield departure",
                ))?;
        let (_, owner_event) = eliminated
            .iter()
            .find(|(owner, _)| *owner == before.owner)
            .ok_or(EventError::Invalid(
                "owner loss has no committed causal event",
            ))?;
        let outside = state.object(*arrival)?;
        if outside.zone != Zone::Outside
            || outside.owner != before.owner
            || arrival.id != before.object.id
            || before.object.incarnation.checked_add(1) != Some(arrival.incarnation)
        {
            return Err(EventError::Invalid(
                "elimination arrival has a different owner or incarnation",
            ));
        }
        let token = outside.kind == crate::game::state::ObjectKind::Token;
        if let Some(capture) = plan.captures.remove(&before.object) {
            record_captured(state, capture, *owner_event, Zone::Outside, *arrival)?;
        }
        if ongoing {
            leaves.push(super::emit_caused(
                state,
                *owner_event,
                EventKind::ZoneChanged {
                    from: Some(before.object),
                    origin: Zone::Battlefield,
                    to: None,
                    destination: Zone::Outside,
                    entry: None,
                    details: Some(super::ZoneDetails {
                        before: plan.before.facts(before.object),
                        token,
                        mana_value: None,
                    }),
                },
            )?);
        }
    }
    publish_prior_zone_subscriptions(state, plan.before, &leaves)
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{ObjectId, PhysicalCardId};

    #[test]
    fn paid_and_later_departures_of_same_physical_card_remain_distinct() {
        let owner = SeatId(1);
        let controller = SeatId(0);
        let reference = |incarnation| ObjectRef {
            id: ObjectId(12),
            incarnation,
        };
        let before = |incarnation| ZoneDeparture {
            object: reference(incarnation),
            origin: Zone::Battlefield,
            definition: "test-definition".into(),
            owner,
            controller,
            physical: Some(PhysicalCardId(45)),
            commander: None,
        };
        let committed = |event, incarnation, destination, to| Event {
            id: EventId(event),
            cause: None,
            kind: EventKind::ZoneChanged {
                from: Some(reference(incarnation)),
                origin: Zone::Battlefield,
                to,
                destination,
                entry: None,
                details: None,
            },
        };
        let first_event = committed(19, 0, Zone::Graveyard, Some(reference(1)));
        let later_event = committed(20, 2, Zone::Hand, None);
        let paid = DepartureReceipt {
            before: before(0),
            event: first_event.id,
            destination: Zone::Graveyard,
            arrival: reference(1),
            cause: DepartureCause::PaidCost {
                payer: controller,
                ability: "test-ability".into(),
                cost_slot: CostSlotId(0),
                operation: PaidDepartureKind::Sacrifice,
            },
            facts: DepartureFacts {
                quantities: vec![QuantitySeal {
                    demand: QuantityDemand::SourceStat(EffectiveStat::Power),
                    value: Some(6),
                }],
                ..Default::default()
            },
        };
        let later = DepartureReceipt {
            before: before(2),
            event: later_event.id,
            destination: Zone::Hand,
            arrival: reference(3),
            cause: DepartureCause::Move,
            facts: DepartureFacts {
                quantities: vec![QuantitySeal {
                    demand: QuantityDemand::SourceStat(EffectiveStat::Power),
                    value: Some(2),
                }],
                ..Default::default()
            },
        };
        let mut history = DepartureHistory::default();
        history.record(paid.clone(), &first_event).unwrap();
        history.record(later, &later_event).unwrap();
        history
            .validate(&[first_event.clone(), later_event])
            .unwrap();
        assert!(history.record(paid, &first_event).is_err());

        let first = history
            .paid(
                reference(0),
                EventId(19),
                controller,
                "test-ability",
                CostSlotId(0),
                PaidDepartureKind::Sacrifice,
            )
            .unwrap();
        let power = QuantityDemand::SourceStat(EffectiveStat::Power);
        assert_eq!(first.quantity(&power).unwrap().value, Some(6));
        assert_eq!(
            history
                .get(reference(2))
                .unwrap()
                .quantity(&power)
                .unwrap()
                .value,
            Some(2)
        );
        assert!(history.at_event(reference(2), EventId(19)).is_none());
        assert!(history.get(reference(1)).is_none());
        assert!(
            history
                .paid(
                    reference(0),
                    EventId(19),
                    owner,
                    "test-ability",
                    CostSlotId(0),
                    PaidDepartureKind::Sacrifice,
                )
                .is_err()
        );
        history.retain_referenced(|subject| subject == reference(2));
        assert!(history.get(reference(0)).is_none());
        assert!(history.get(reference(2)).is_some());
    }
}
