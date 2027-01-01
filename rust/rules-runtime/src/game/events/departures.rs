//! Capture exactly the facts still required after an authoritative departure.

use super::history::event_at_rows;
use super::occurrences::{ZoneBeforeWindow, capture_zone_before, publish_prior_zone_subscriptions};
use super::{DamageSource, DamageTarget, Event, EventError, EventId, EventKind, ZoneDeparture};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::instruction_path::EffectCondition;
use crate::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity,
};
use crate::game::artifacts::{AbilityId, CardDefinition, CardType, Catalog, Keyword, Operation};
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
    Exile,
    ReturnToOwnerHand,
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
    SelectedPaidCost {
        payer: SeatId,
        ability: AbilityId,
        cost_slot: CostSlotId,
        occurrence: u16,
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
    DestroyedTargetManaValue,
    GraveyardTargetManaValue,
    AttachedQuery(QueryQuantity),
}

/// These flags come from already-bound and supported source/observer
/// instructions. No full card or State copy is part of a departure.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
    #[serde(default)]
    pub counters: bool,
    #[serde(default)]
    pub modified: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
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
    damage_while_enchanted: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    attachments: Option<AttachmentFacts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    attack: Option<AttackFacts>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    quantities: Vec<QuantitySeal>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counters_before: Option<BTreeMap<String, u32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub modified_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    attacking_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tapped_before_return: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub offering_credit: Option<crate::game::artifacts::ManaCost>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ordinary_squad_source: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub chosen_creature_type: Option<String>,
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

/// Actual endpoints omitted from a public ZoneChanged. Stored solely in
/// the private event state and indexed by the sanitized public event.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PrivateZoneLink {
    owner: SeatId,
    prior: ObjectRef,
    arrival: ObjectRef,
    origin: Zone,
    destination: Zone,
}

impl PrivateZoneLink {
    fn hidden(zone: Zone) -> bool {
        matches!(zone, Zone::Library | Zone::Hand | Zone::Exile)
    }

    pub(super) fn validate_event(&self, event: &Event) -> bool {
        Self::hidden(self.origin)
            && Self::hidden(self.destination)
            && (self.origin != self.destination || self.origin == Zone::Exile && matches!(
                &event.kind, EventKind::ZoneChanged { details: Some(details), .. }
                    if details.participants.is_some()
            ))
            && self.prior.id == self.arrival.id
            && self.prior.incarnation.checked_add(1) == Some(self.arrival.incarnation)
            && matches!(&event.kind, EventKind::ZoneChanged {
                from: None, to: None, origin, destination, ..
            } if *origin == self.origin && *destination == self.destination)
    }

    pub(super) fn owned_draw_predecessor(&self, owner: SeatId) -> Option<ObjectRef> {
        (self.owner == owner && self.origin == Zone::Library && self.destination == Zone::Hand)
            .then_some(self.prior)
    }

    pub(super) fn validate_participants(&self, state: &State, event: EventId, owner: SeatId) -> bool {
        self.owner == owner
            && state.retained_object_owner(self.prior.id) == Some(owner)
            && state.recognized_incarnation(self.arrival)
            && departure(state, self.prior).is_some_and(|proof| {
                proof.event == event && self.matches_receipt(proof)
            })
    }

    fn matches_receipt(&self, receipt: &DepartureReceipt) -> bool {
        self.owner == receipt.before.owner
            && self.prior == receipt.before.object
            && self.arrival == receipt.arrival
            && self.origin == receipt.before.origin
            && self.destination == receipt.destination
    }
}

/// True when `definition` includes at least one permanent card type.
pub fn is_permanent_card_definition(definition: &CardDefinition) -> bool {
    definition.card_types.iter().any(|kind| {
        matches!(
            kind,
            CardType::Land
                | CardType::Creature
                | CardType::Artifact
                | CardType::Enchantment
                | CardType::Planeswalker
                | CardType::Battle
        )
    })
}

impl ZoneDeparture {
    /// True when this departure came from a physical card rather than a token/copy.
    #[allow(dead_code)]
    pub fn is_physical_card(&self) -> bool {
        self.physical.is_some()
    }

    /// True when this departure represents a physical card whose printed definition
    /// has a permanent card type (`PriorZonePermanentCard`).
    #[allow(dead_code)]
    pub fn is_permanent_card(&self, catalog: &Catalog) -> Result<bool, EventError> {
        if self.physical.is_none() {
            return Ok(false);
        }
        let definition = catalog
            .card(&self.definition)
            .ok_or(EventError::Invalid("departure source has no loaded definition"))?;
        Ok(is_permanent_card_definition(definition))
    }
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

    pub(crate) fn damage_while_enchanted(&self) -> Option<bool> {
        self.facts.damage_while_enchanted
    }

    pub fn attachments(&self) -> Option<&AttachmentFacts> {
        self.facts.attachments.as_ref()
    }

    pub fn counters_before(&self) -> Option<&BTreeMap<String, u32>> {
        self.facts.counters_before.as_ref()
    }

    pub fn attacking_before(&self) -> Option<bool> {
        self.facts.attacking_before
    }

    pub fn modified_before(&self) -> Option<bool> {
        self.facts.modified_before
    }

    pub fn was_attached_to(&self, target: AttachmentTarget) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|facts| facts.attached_to == Some(target))
    }

    pub fn attached_object_before_departure(&self) -> Option<ObjectRef> {
        match self.facts.attachments.as_ref()?.attached_to? {
            AttachmentTarget::Object(object) => Some(object),
            AttachmentTarget::Player(_) => None,
        }
    }

    pub fn had_attachment(&self, attachment: ObjectRef) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|facts| facts.attachments.contains(&attachment))
    }

    /// Evaluates `EffectCondition::PriorZonePermanentCard` against this exact
    /// retained departure receipt. Tokens (no physical card) always return `false`.
    #[allow(dead_code)]
    pub fn is_prior_zone_permanent_card(
        &self,
        catalog: &Catalog,
        origin: Zone,
    ) -> Result<bool, EventError> {
        if self.before.origin != origin || self.before.physical.is_none() {
            return Ok(false);
        }
        if origin == Zone::Battlefield
            && let Some(facts) = &self.facts.effective
        {
            return Ok([
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Planeswalker,
                CardType::Battle,
            ]
            .into_iter()
            .any(|card_type| facts.has_type(card_type)));
        }
        self.before.is_permanent_card(catalog)
    }

    pub fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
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

    fn validate_link(
        &self,
        event: &Event,
        private: Option<&PrivateZoneLink>,
    ) -> Result<(), EventError> {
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
                DepartureCause::Move | DepartureCause::PaidCost { .. } | DepartureCause::SelectedPaidCost { .. },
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
                    && if from.is_none() && to.is_none() {
                        private.is_some_and(|link| {
                            link.validate_event(event) && link.matches_receipt(self)
                        })
                    } else {
                        private.is_none()
                            && from.is_none_or(|old| old == reference)
                            && to.is_none_or(|new| new == arrival)
                    }
            }
            _ => false,
        };
        if !linked {
            return Err(EventError::Invalid(
                "departure does not match its committed event",
            ));
        }

        if self.before.discard_actor.is_some() && self.before.origin != Zone::Hand {
            return Err(EventError::Invalid(
                "discard actor requires a hand departure",
            ));
        }
        if self.before.commander.is_some() && self.before.physical.is_none() {
            return Err(EventError::Invalid(
                "commander departure requires a physical card",
            ));
        }

        if let DepartureCause::PaidCost {
            payer,
            ability,
            operation,
            ..
        } | DepartureCause::SelectedPaidCost { payer, ability, operation, .. } = &self.cause
        {
            let subject_matches = match operation {
                PaidDepartureKind::Discard => origin == Zone::Hand && self.before.owner == *payer,
                PaidDepartureKind::Sacrifice => {
                    origin == Zone::Battlefield && self.before.controller == *payer
                }
                PaidDepartureKind::Exile => self.destination == Zone::Exile && match origin {
                    Zone::Hand | Zone::Graveyard => self.before.owner == *payer,
                    Zone::Battlefield => self.before.controller == *payer,
                    _ => false,
                },
                PaidDepartureKind::ReturnToOwnerHand => {
                    origin == Zone::Battlefield
                        && self.destination == Zone::Hand
                        && self.before.controller == *payer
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
        if self.facts.chosen_creature_type.as_ref().is_some_and(|kind| {
            origin != Zone::Battlefield || kind.trim() != kind.as_str()
                || kind.is_empty() || kind.chars().count() > 256 || kind.chars().any(char::is_control)
        }) {
            return Err(EventError::Invalid("departure has an invalid chosen creature type"));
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
        let keep_damage_characteristics = demand.damage && before.origin == Zone::Battlefield
            && catalog.cards().any(|definition| definition.abilities.iter().chain(
                definition.secondary_face.iter().flat_map(|face| &face.abilities),
            ).any(|ability| matches!(&ability.kind, crate::game::artifacts::AbilityKind::DamageRule { rule }
                if rule.reads_departed_source_characteristics())));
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
                QuantityDemand::DestroyedTargetManaValue | QuantityDemand::GraveyardTargetManaValue => {
                    let origin = if *query == QuantityDemand::GraveyardTargetManaValue {
                        Zone::Graveyard
                    } else {
                        Zone::Battlefield
                    };
                    if before.origin != origin || cause != DepartureCause::Move {
                        return Err(EventError::Invalid("target mana value needs its declared zone departure"));
                    }
                    let amount = crate::game::layers::predicates::mana_value_of(state, catalog, source)
                        .map_err(EventError::Dependency)?
                        .ok_or(EventError::Invalid("destroy target lacks a mana value"))?;
                    Some(i32::try_from(amount).map_err(|_| EventError::Invalid("target mana value overflow"))?)
                }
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
        let counters_before = demand.counters.then(|| card.counters.clone());
        let modified_before = demand.modified.then(|| {
            let (equipped, _enchanted, enchanted_by_controller_aura) =
                crate::game::layers::predicates::attachment_flags(state, catalog, card);
            card.zone == Zone::Battlefield
                && (equipped
                    || enchanted_by_controller_aura
                    || card.counters.values().any(|&count| count > 0))
        });
        let tapped_before_return = (demand.effective && matches!(
            &cause,
            DepartureCause::SelectedPaidCost {
                operation: PaidDepartureKind::ReturnToOwnerHand, ..
            }
        )).then_some(card.tapped);
        let offering_credit = if demand.offering_cost {
            if !demand.effective || !matches!(cause, DepartureCause::SelectedPaidCost {
                operation: PaidDepartureKind::Sacrifice, ..
            }) || before.origin != Zone::Battlefield {
                return Err(EventError::Invalid("Offering credit needs its exact paid sacrifice"));
            }
            Some(crate::game::layers::current_fixed_mana_cost(state, catalog, card)
                .map_err(EventError::Dependency)?
                .ok_or(EventError::Invalid("Offering sacrifice lacks an exact current mana cost"))?)
        } else {
            None
        };
        let ordinary_squad_source = demand.effective && before.origin == Zone::Battlefield
            && before.is_physical_card() && !card.face_down
            && card.face_state() == crate::game::state::FaceState::Front
            && state.copied_token_form(source).is_none() && state.synthetic_token_form(source).is_none()
            && catalog.card(&before.definition).is_some_and(|def| def.abilities.iter().any(|ability|
                ability.costs.as_ref().and_then(|cost| cost.squad_discard_slot()).is_some()));
        let chosen_creature_type = (demand.effective && before.origin == Zone::Battlefield
            && catalog.card(&before.definition).is_some_and(|definition|
                definition.all_face_abilities().any(|ability| ability.instructions.iter().any(|operation|
                    matches!(operation, Operation::ReanimateOwnCreatureWithRider {
                        rider: crate::game::artifacts::instruction::ReanimateCreatureRider::ChosenCreatureTypeFinality,
                    })))))
            .then(|| state.chosen_creature_type(source).map(str::to_owned)).flatten();
        Ok(Self {
            before,
            cause,
            facts: DepartureFacts {
                effective: if demand.effective || keep_damage_characteristics { full } else { None },
                damage,
                damage_while_enchanted: keep_damage_characteristics.then(||
                    crate::game::layers::predicates::attachment_flags(state, catalog, card).1),
                attachments,
                attack,
                quantities,
                counters_before,
                modified_before,
                attacking_before: demand.attacking.then(|| state.combat().attacks().any(|row| row.attacker == source)),
                tapped_before_return,
                offering_credit,
                ordinary_squad_source,
                chosen_creature_type,
            },
        })
    }

    pub fn bind(
        self,
        event: &Event,
        destination: Zone,
        arrival: ObjectRef,
    ) -> Result<DepartureReceipt, EventError> {
        self.bind_with_private(event, destination, arrival, None)
    }

    fn bind_with_private(
        self,
        event: &Event,
        destination: Zone,
        arrival: ObjectRef,
        private: Option<&PrivateZoneLink>,
    ) -> Result<DepartureReceipt, EventError> {
        let receipt = DepartureReceipt {
            before: self.before,
            cause: self.cause,
            facts: self.facts,
            event: event.id,
            destination,
            arrival,
        };
        receipt.validate_link(event, private)?;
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
        self.record_with_private(receipt, event, None)
    }

    fn record_with_private(
        &mut self,
        receipt: DepartureReceipt,
        event: &Event,
        private: Option<&PrivateZoneLink>,
    ) -> Result<(), EventError> {
        receipt.validate_link(event, private)?;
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
    /// Use the private ledger, never expose a hand reference in the public event.
    pub(super) fn discard_member(&self, event: EventId) -> Option<&DepartureReceipt> {
        let mut rows = self.0.iter().filter_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.event == event => Some(receipt),
            _ => None,
        });
        let row = rows.next()?;
        rows.next().is_none().then_some(row)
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

    pub(super) fn validate(
        &self,
        events: &[Event],
        private: &BTreeMap<EventId, PrivateZoneLink>,
    ) -> Result<(), EventError> {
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
                    receipt.validate_link(event, private.get(&receipt.event))?;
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
/// Match an already public movement ID without publishing a library reference.
pub(crate) fn is_library_departure_for(state: &State, event: &Event, seat: SeatId) -> bool {
    let EventKind::ZoneChanged { origin: Zone::Library, from, to, .. } = &event.kind else {
        return false;
    };
    if let Some(link) = state.events.private_zone_links.get(&event.id) {
        return link.owner == seat && link.validate_event(event);
    }
    to.or(*from).is_some_and(|object| state.retained_object_owner(object.id) == Some(seat))
}

/// Authorize an intrinsic Mayhem land only through its exact discard arrival.
pub(crate) fn is_current_turn_discard_arrival(
    state: &State,
    actor: crate::game::state::SeatId,
    arrival: ObjectRef,
) -> bool {
    use super::EventKind;
    use crate::game::scheduler::SchedulerEvent;

    if !state.object(arrival).is_ok_and(|card|
        card.zone == Zone::Graveyard && card.owner == actor && card.kind.is_card())
    {
        return false;
    }
    let Some(incarnation) = arrival.incarnation.checked_sub(1) else { return false; };
    let previous = ObjectRef { incarnation, ..arrival };
    let Some(receipt) = departure(state, previous) else { return false; };
    if receipt.arrival != arrival || receipt.destination != Zone::Graveyard
        || receipt.before.origin != Zone::Hand || receipt.before.owner != actor
    {
        return false;
    }

    let turn = state.turn_sequence();
    let journal = super::journal(state);
    let turn_start = journal.iter().rev().find_map(|event| match event.kind {
        EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) if number == turn => Some(event.id),
        _ => None,
    });
    if !super::event_time(state,receipt.event).map_or_else(
        || turn_start.map_or(turn == 0, |start| receipt.event > start),
        |stamp| stamp.turn_sequence == turn,
    ) {
        return false;
    }

    matches!(&receipt.cause,
        DepartureCause::PaidCost { payer, operation: PaidDepartureKind::Discard, .. }
        | DepartureCause::SelectedPaidCost { payer, operation: PaidDepartureKind::Discard, .. }
        if *payer == actor)
        || super::events_after(state, receipt.event).iter().any(|row| match &row.kind {
            EventKind::EffectDiscarded { owner, members, .. } =>
                *owner == actor && members.contains(&receipt.event),
            EventKind::Cycled { seat, discard_event, .. } =>
                *seat == actor && *discard_event == receipt.event,
            _ => false,
        })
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

/// Match the private payment to this exact casting window. The random
/// object is never an input choice or part of another player's offer.
pub(crate) fn validate_random_spell_discard(
    state: &State,
    spell: ObjectRef,
    payer: SeatId,
    ability: &str,
    cast: EventId,
) -> Result<(), EventError> {
    let arrival = super::journal(state).iter().rev().find(|row| {
        row.id < cast && matches!(row.kind,
            EventKind::ZoneChanged { to: Some(object), destination: Zone::Stack, .. }
            if object == spell)
    }).ok_or(EventError::Invalid("random discard lacks the exact spell arrival"))?;
    let count = state.events.departures.0.iter().filter(|row| {
        let DepartureRow::Committed(receipt) = row else { return false };
        receipt.event > arrival.id && receipt.event < cast
            && receipt.before.owner == payer && receipt.before.origin == Zone::Hand
            && receipt.before.object.id != spell.id
            && matches!(&receipt.cause, DepartureCause::SelectedPaidCost {
                payer: actor, ability: program, cost_slot: CostSlotId::RANDOM_DISCARD,
                occurrence: 0, operation: PaidDepartureKind::Discard,
            } if *actor == payer && program == ability)
    }).count();
    if count != 1 {
        return Err(EventError::Invalid("random spell discard lacks one committed hand payment"));
    }
    Ok(())
}

pub fn paid_selected_departure<'a>(
    state: &'a State, reference:ObjectRef, event:EventId, payer:SeatId,
    ability:&str, slot:CostSlotId, occurrence:u16, kind:PaidDepartureKind,
) -> Result<&'a DepartureReceipt,EventError> {
    let receipt = state.events.departures.at_event(reference,event)
        .ok_or(EventError::Invalid("selected payment has no exact committed departure"))?;
    if !matches!(&receipt.cause, DepartureCause::SelectedPaidCost {payer:actor,ability:program,cost_slot,occurrence:index,operation}
        if (*actor,program.as_str(),*cost_slot,*index,*operation)==(payer,ability,slot,occurrence,kind)) {
        return Err(EventError::Invalid("selected departure differs from the actual paid occurrence"));
    }
    Ok(receipt)
}

pub(super) type DepartureRequests = BTreeMap<ObjectRef, (DepartureCause, DepartureDemand)>;

pub(super) fn capture_batch(
    state: &State,
    catalog: &Catalog,
    prior: &[ZoneDeparture],
    mut requests: DepartureRequests,
) -> Result<BTreeMap<ObjectRef, CapturedDeparture>, EventError> {
    capture_cast_spell_colors(state, catalog, prior, &mut requests);
    if prior
        .iter()
        .any(|departure| departure.origin == Zone::Battlefield)
    {
        let refs: std::collections::BTreeSet<_> =
            prior.iter().map(|departure| departure.object).collect();
        let attached_departures: Vec<ObjectRef> = prior
            .iter()
            .filter(|departure| departure.origin == Zone::Battlefield)
            .filter(|departure| {
                state.object(departure.object).is_ok_and(|card| {
                    card.attached_to.is_some() || !card.attachments.is_empty()
                })
            })
            .map(|departure| departure.object)
            .collect();
        if !attached_departures.is_empty() {
            capture_attachment_demand(&mut requests, &refs, attached_departures);
        }
        // A self-dies trigger is published after this move. It isn't in the
    // waiting queue yet, so seal its requested last-known stats now.
    if catalog.schema_version() >= 6 {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for departure in prior.iter().filter(|d| d.origin == Zone::Battlefield) {
            let Ok(card) = state.object(departure.object) else { continue };
            let Some((_, programs)) = super::occurrences::source_programs(&read, catalog, card)?
                else { continue };
            for ability in programs {
                let crate::game::artifacts::AbilityKind::Triggered { event } = &ability.kind else { continue };
                if !event.subscriptions().iter().any(|sub| matches!(sub.timing,
                    super::Timing::Zone { transition: super::ZoneTiming::Dies,
                        subject: super::SubjectRelation::Source, .. })) { continue; }
                for op in &ability.instructions {
                    let body = match op {
                        Operation::OptionalControlled { optional } => optional.body.as_slice(),
                        _ => std::slice::from_ref(op),
                    };
                    for demand in body.iter().flat_map(Operation::amount_operands)
                        .filter_map(source_amount_departure_demand)
                    {
                        let quantities = &mut ensure_demand(&mut requests, departure.object).quantities;
                        if !quantities.contains(&demand) { quantities.push(demand); }
                    }
                }
            }
        }
    }
    // CR 702.43a: Modular (and counter-transfer triggers) need the pre-departure
        // counter snapshot on the receipt when a permanent leaves the battlefield with
        // counters, before zone transition clears `card.counters`.
        let mut read = None;
        for departure in prior
            .iter()
            .filter(|departure| departure.origin == Zone::Battlefield)
        {
            if requests
                .get(&departure.object)
                .is_some_and(|(_, demand)| demand.counters)
            {
                continue;
            }
            let Ok(card) = state.object(departure.object) else {
                continue;
            };
            if !card.counters.values().any(|&count| count > 0) {
                continue;
            }
            let read_ref = read.get_or_insert_with(|| {
                crate::game::layers::CharacteristicRead::new(state, catalog)
            });
            let needs_departure_counters =
                super::occurrences::source_programs(read_ref, catalog, card)?.is_some_and(
                    |(definition, programs)| {
                        definition.keywords.contains(&Keyword::Modular)
                            || programs.iter().any(|ability| {
                                instructions_use_departure_counters(&ability.instructions)
                            })
                    },
                );
            if needs_departure_counters {
                ensure_demand(&mut requests, departure.object).counters = true;
            }
        }
        for entry in stack(state) {
            note_attack(&mut requests, &refs, entry.trigger_context);
            if let Some(ability) = entry
                .object
                .program
                .ability
                .as_deref()
                .and_then(|id| catalog.ability(id))
            {
                note_defended_cohort(state, &mut requests, &refs, entry.trigger_context, ability);
                capture_attack_trigger_source_power(&mut requests, &refs, entry.object.source, ability);
                capture_mentor_power(&mut requests, &refs, entry.object.source, ability);
                capture_comparison_power(&mut requests, &refs, entry.trigger_context, ability);
                capture_counter_threshold(&mut requests, &refs, entry.trigger_context, ability);
                if let Some(remaining) = ability.instructions.get(entry.instruction..) {
                    if matches!(remaining, [Operation::Station])
                        && let Some(paid) = &entry.paid_cost
                        && Some(paid.announced_source) == entry.object.source
                    {
                        capture_station_creature(&mut requests, &refs, &paid.objects);
                    }
                    if let (Some(cause), Some(source)) = (entry.trigger_occurrence.map(|receipt| receipt.cause), entry.object.source) {
                        capture_enlist_donor(state, catalog, &mut requests, &refs, cause, source,
                            entry.object.controller, &entry.object.program.card, &ability.id);
                    }
                    capture_blocked_attacker_damage_lki(
                        state, &mut requests, &refs, entry.trigger_context,
                        entry.trigger_occurrence.map(|receipt| receipt.cause), remaining,
                    );
                    capture_event_object_lki(
                        state,
                        &mut requests,
                        &refs,
                        entry.trigger_context,
                        remaining,
                    );
                }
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
                note_defended_cohort(state, &mut requests, &refs, waiting.context, ability);
                capture_attack_trigger_source_power(&mut requests, &refs, waiting.source, ability);
                capture_mentor_power(&mut requests, &refs, waiting.source, ability);
                capture_comparison_power(&mut requests, &refs, waiting.context, ability);
                capture_counter_threshold(&mut requests, &refs, waiting.context, ability);
                if let Some(source) = waiting.source {
                    capture_enlist_donor(state, catalog, &mut requests, &refs, waiting.cause, source,
                        waiting.controller, &waiting.card, &waiting.ability);
                }
                capture_blocked_attacker_damage_lki(
                    state, &mut requests, &refs, waiting.context, Some(waiting.cause), &ability.instructions,
                );
                capture_event_object_lki(
                    state,
                    &mut requests,
                    &refs,
                    waiting.context,
                    &ability.instructions,
                );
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
        // A discard is published after the zone batch, and its publisher
        // authenticates each hand departure against this history. Retain the
        // exact incarnation even when no triggers or paid costs requested it.
        // Preserve any more specific cause already supplied by a cost.
        if departure.discard_actor.is_some() {
            ensure_demand(&mut requests, departure.object);
        }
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

fn ensure_demand(
    requests: &mut DepartureRequests,
    subject: ObjectRef,
) -> &mut DepartureDemand {
    &mut requests
        .entry(subject)
        .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
        .1
}

fn note_defended_cohort(
    state: &State,
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext,
    ability: &crate::game::artifacts::AbilityDefinition,
) {
    if !super::occurrences::tracks_defended_attack(ability) {
        return;
    }
    let super::TriggerContext::Attack { declaration, .. } = context else { return };
    let Some(EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(decl), .. })) =
        super::event_at(state, declaration).map(|row| &row.kind)
    else { return };
    for row in &decl.members {
        if refs.contains(&row.facts.reference) {
            ensure_demand(requests, row.facts.reference).attack_declaration = Some(declaration);
        }
    }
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
            ensure_demand(requests, attacker).attack_declaration = Some(declaration);
        }
    }
}

pub(crate) fn capture_attachment_demand(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    subjects: impl IntoIterator<Item = ObjectRef>,
) {
    for subject in subjects {
        if refs.contains(&subject) {
            ensure_demand(requests, subject).attachments = true;
        }
    }
}

/// CR 702.184: Station binds the creature tapped as payment, not the
/// permanent receiving counters. Keep that exact creature's last known
/// characteristics only if it leaves while the activation is pending.
fn capture_station_creature(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    payments: &[crate::game::artifacts::cost::PaidObjectCost],
) {
    let mut taps = payments.iter().filter(|paid| paid.tap_paid);
    if let Some(tap) = taps.next()
        && taps.next().is_none()
        && refs.contains(&tap.object)
    {
        ensure_demand(requests, tap.object).effective = true;
    }
}

fn capture_counter_threshold(
    requests: &mut DepartureRequests, refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext, ability: &crate::game::artifacts::AbilityDefinition,
) {
    if let super::TriggerContext::CounterPlaced { subject, .. } = context
        && refs.contains(&subject)
        && let crate::game::artifacts::AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(|sub|
            matches!(sub.timing, super::Timing::CounterPlaced { threshold: Some(_), .. }))
    {
        let demand = ensure_demand(requests, subject);
        demand.counters = true;
        demand.effective = true;
    }
    if let super::TriggerContext::CounterRemoved { subject, .. } = context
        && refs.contains(&subject)
        && let crate::game::artifacts::AbilityKind::Triggered { event } = &ability.kind
    {
        let last_defense = matches!(event, crate::game::artifacts::TriggerEvent::CounterRemoved {
            kind: Some(crate::game::artifacts::CounterKind::Defense), last_only: true, ..
        }) || event.subscriptions().iter().any(|sub| matches!(
            &sub.timing, super::Timing::CounterRemoved { counter: Some(counter), last_only: true, .. }
                if counter == "defense"
        ));
        let exile_removal = event.subscriptions().iter().any(|sub|
            matches!(sub.timing, super::Timing::CounterRemoved { exile_source: true, .. }));
        if last_defense || exile_removal {
            let demand = ensure_demand(requests, subject);
            demand.effective = true;
            demand.counters |= last_defense;
        }
    }
}

fn capture_comparison_power(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext,
    ability: &crate::game::artifacts::AbilityDefinition,
) {
    if let super::TriggerContext::SubscribedZone { subject, .. } = context
        && refs.contains(&subject)
        && let crate::game::artifacts::AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(|subscription| matches!(
            subscription.intervening,
            Some(super::InterveningCondition::EntryComparison {
                comparison: super::EntryComparison::OtherGreaterPower,
            })
        ))
    {
        ensure_demand(requests, subject).effective = true;
    }
}

fn capture_attack_trigger_source_power(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    source: Option<ObjectRef>,
    ability: &crate::game::artifacts::AbilityDefinition,
) {
    if let Some(source) = source.filter(|source| refs.contains(source))
        && let crate::game::artifacts::AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(|sub| matches!(&sub.intervening,
            Some(super::InterveningCondition::Public { condition })
            if super::subscriptions::exact_source_attack_power(condition).is_some()))
    {
        ensure_demand(requests, source).effective = true;
    }
}

fn capture_mentor_power(
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    source: Option<ObjectRef>,
    ability: &crate::game::artifacts::AbilityDefinition,
) {
    let Some(source) = source.filter(|source| refs.contains(source)) else {
        return;
    };
    if matches!(ability.instructions.as_slice(),
        [Operation::ReanimateWithSubtypeEntryCounter { .. }])
    {
        ensure_demand(requests, source).effective = true;
    }
    if ability
        .targets
        .contains(&crate::game::artifacts::TargetRequirement::MentorAttackingCreature)
    {
        ensure_demand(requests, source)
            .quantities
            .push(QuantityDemand::SourceStat(EffectiveStat::Power));
    }
}

fn trigger_context_event_subject(
    state: &State,
    context: super::TriggerContext,
) -> Option<ObjectRef> {
    match context {
        super::TriggerContext::Entry { permanent } => Some(permanent),
        super::TriggerContext::SubscribedZone { subject, .. } => Some(subject),
        super::TriggerContext::Cast { spell, .. } => Some(spell),
        super::TriggerContext::Attack { attacker, .. } => Some(attacker),
        super::TriggerContext::CounterPlaced { subject, .. }
        | super::TriggerContext::CounterRemoved { subject, .. } => Some(subject),
        super::TriggerContext::AttachmentChanged { attachment, .. } => Some(attachment),
        super::TriggerContext::Mutated { permanent, .. }
        | super::TriggerContext::TurnedFaceUp { permanent, .. }
        | super::TriggerContext::ClassLevelChanged { permanent, .. } => Some(permanent),
        super::TriggerContext::Tap { event } => {
            match event_at_rows(&state.events.journal, event).map(|row| &row.kind) {
                Some(EventKind::TapChanged { before, .. }) => Some(before.reference),
                _ => None,
            }
        }
        _ => None,
    }
}

fn source_amount_departure_demand(expr: &AmountExpr) -> Option<QuantityDemand> {
    match expr {
        AmountExpr::SourceStat { characteristic, read: ObjectRead::CurrentOrDeparture } =>
            Some(QuantityDemand::SourceStat(*characteristic)),
        AmountExpr::PublicQuery { quantity, read: ObjectRead::CurrentOrDeparture } =>
            Some(QuantityDemand::AttachedQuery(quantity.clone())),
        AmountExpr::Adjusted { expr, .. } => source_amount_departure_demand(expr),
        _ => None,
    }
}

fn amount_uses_event_object_departure(expr: &AmountExpr) -> bool {
    match expr {
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            read: ObjectRead::CurrentOrDeparture,
            ..
        }) => true,
        AmountExpr::Adjusted { expr, .. } => amount_uses_event_object_departure(expr),
        _ => false,
    }
}

fn instructions_use_event_object_departure(instructions: &[Operation]) -> bool {
    instructions.iter().any(|operation| {
        operation
            .amount_operands()
            .any(amount_uses_event_object_departure)
            || match operation {
                Operation::AddManaForEntryLandSubtype { .. } => true,
                Operation::EntrantPower { .. } => true,
                Operation::OptionalControlled { optional } => {
                    instructions_use_event_object_departure(&optional.body)
                }
                Operation::Sequence { body } => instructions_use_event_object_departure(body),
                Operation::Conditional {
                    then_body,
                    else_body,
                    ..
                } => {
                    instructions_use_event_object_departure(then_body)
                        || instructions_use_event_object_departure(else_body)
                }
                _ => false,
            }
    })
}

fn capture_enlist_donor(
    state: &State, catalog: &Catalog, requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>, cause: EventId, source: ObjectRef,
    controller: SeatId, definition: &str, ability: &str,
) {
    if let Some(donor) = super::bound_enlist_donor(state, catalog, cause, source, controller,
        definition, ability, true).filter(|object| refs.contains(object))
    {
        ensure_demand(requests, donor).quantities.push(QuantityDemand::SourceStat(EffectiveStat::Power));
    }
}

fn capture_blocked_attacker_damage_lki(
    state: &State,
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext,
    cause: Option<EventId>,
    instructions: &[Operation],
) {
    if !instructions.iter().any(|operation| matches!(operation, Operation::OptionalControlled { optional }
        if matches!(optional.body.as_slice(), [Operation::DamageFromBlockedAttacker { target: 0 },
            Operation::SuppressOccurrenceCombatDamage])))
    {
        return;
    }
    let Some(event) = cause.and_then(|id| event_at_rows(&state.events.journal, id)) else { return; };
    let attacker = match (context, &event.kind) {
        (super::TriggerContext::BlockPair { event: pair_event, pair },
            EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) if pair_event == event.id =>
            pairs.get(pair as usize).map(|row| row.attacker),
        (super::TriggerContext::None, EventKind::AttackerBecameBlocked { attacker, .. }) => Some(*attacker),
        _ => None,
    };
    if let Some(attacker) = attacker.filter(|attacker| refs.contains(attacker)) {
        let demand = ensure_demand(requests, attacker);
        demand.damage = true;
        demand.quantities.push(QuantityDemand::SourceStat(EffectiveStat::Power));
    }
}

fn capture_cast_spell_colors(
    state: &State,
    catalog: &Catalog,
    prior: &[ZoneDeparture],
    requests: &mut DepartureRequests,
) {
    use crate::game::artifacts::instruction::EventPlusOneCounterAmount;
    let departures: std::collections::BTreeSet<_> = prior.iter()
        .filter(|departure| departure.origin == Zone::Stack)
        .map(|departure| departure.object)
        .collect();
    if departures.is_empty() {
        return;
    }
    let mut inspect = |context, ability_id: &str, next: usize| {
        if let super::TriggerContext::Cast { spell, .. } = context
            && departures.contains(&spell)
            && catalog.ability(ability_id).is_some_and(|ability| matches!(
                ability.instructions.get(next..), Some([Operation::AddEventPlusOneCounters {
                    amount: EventPlusOneCounterAmount::CastSpellColors,
                }])
            ))
        {
            ensure_demand(requests, spell).effective = true;
        }
    };
    for entry in stack(state) {
        if let Some(ability) = entry.object.program.ability.as_deref() {
            inspect(entry.trigger_context, ability, entry.instruction);
        }
    }
    for trigger in state.events.triggers.waiting().chain(crate::game::scheduler::pending_trigger_frames(state)) {
        inspect(trigger.context, &trigger.ability, 0);
    }
}

fn capture_event_object_lki(
    state: &State,
    requests: &mut DepartureRequests,
    refs: &std::collections::BTreeSet<ObjectRef>,
    context: super::TriggerContext,
    instructions: &[Operation],
) {
    if let super::TriggerContext::Damage { event } = context
        && instructions.iter().any(|operation| matches!(operation,
            Operation::GainLifeForSliverDamageDealer | Operation::GiveControl {
                target: crate::game::artifacts::instruction::ControlTarget::Source,
                recipient: crate::game::artifacts::RecipientRef::OccurrenceController,
                duration: crate::game::layers::Duration::ZoneObject,
            }))
        && let Some(EventKind::Damage { source, .. }) =
            event_at_rows(&state.events.journal, event).map(|row| &row.kind)
        && let Some(dealer) = source.object.filter(|object| refs.contains(object))
    {
        let _ = ensure_demand(requests, dealer);
    }
    if let super::TriggerContext::Damage { event } = context
        && matches!(instructions,[Operation::RepeatCombatDamageToOtherOpponents])
        && let Some(EventKind::Damage {source,target:DamageTarget::Player(_),dealt:1..,combat:true,..}) =
            event_at_rows(&state.events.journal,event).map(|row|&row.kind)
        && let Some(dealer)=source.object.filter(|object| refs.contains(object))
    {
        ensure_demand(requests,dealer).damage=true;
    }
    if let super::TriggerContext::BlockPair { event, pair } = context
        && instructions.iter().any(|instruction| matches!(
            instruction,
            Operation::LifeBatch {
                batch: crate::game::artifacts::recipient::LifeBatch {
                    losers: crate::game::artifacts::RecipientRef::OccurrenceController,
                    ..
                }
            }
        ))
        && let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
            event_at_rows(&state.events.journal, event).map(|row| &row.kind)
        && let Some(member) = pairs.get(pair as usize)
        && refs.contains(&member.blocker)
    {
        let _ = ensure_demand(requests, member.blocker);
    }
    if let super::TriggerContext::Damage { event } = context
        && instructions.iter().any(|op| matches!(op, Operation::DamageFromOccurrence {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), ..
        }))
        && let Some(EventKind::Damage { target: DamageTarget::Object(subject), .. }) =
            event_at_rows(&state.events.journal, event).map(|row| &row.kind)
        && refs.contains(subject)
    {
        ensure_demand(requests, *subject).damage = true;
    }
    if let super::TriggerContext::Damage { event } = context
        && let Some(EventKind::Damage {
            target: super::DamageTarget::Object(subject), dealt: 1.., ..
        }) = event_at_rows(&state.events.journal, event).map(|row| &row.kind)
        && refs.contains(subject)
    {
        use crate::game::artifacts::RecipientRef;
        use crate::game::artifacts::recipient::LifeBatch;
        if instructions.iter().any(|operation| matches!(operation, Operation::DamageFromOccurrence { .. })) {
            ensure_demand(requests, *subject).damage = true;
        } else if instructions.iter().any(|operation| matches!(operation,
            Operation::DamageToDamagedCreatureController { .. }
            | Operation::DamageToAmount { recipient: RecipientRef::OccurrenceController, .. }
            | Operation::LifeBatch { batch: LifeBatch { losers: RecipientRef::OccurrenceController, .. }}
        )) {
            let _ = ensure_demand(requests, *subject);
        }
    }
    let Some(subject) = trigger_context_event_subject(state, context) else {
        return;
    };
    if refs.contains(&subject)
        && matches!(context, super::TriggerContext::Entry { .. } | super::TriggerContext::SubscribedZone { .. })
        && instructions.iter().any(|op| matches!(op, Operation::LifeBatch { batch }
            if batch.losers == crate::game::artifacts::RecipientRef::OccurrenceController))
    {
        let _ = ensure_demand(requests, subject);
    }
    if refs.contains(&subject) && instructions.iter().any(|op|
        matches!(op, Operation::DamageFromOccurrence { .. } | Operation::GoadedAttackerDamagesItsController
            | Operation::TappedCreatureDamageEachOpponent { .. }))
    {
        ensure_demand(requests, subject).damage = true;
    }
    if refs.contains(&subject) && matches!(context, super::TriggerContext::Attack { .. })
        && matches!(instructions, [Operation::AttackerDamageEachOpponent { .. }])
    {
        ensure_demand(requests, subject).damage = true;
    }
    let needs_shared_entry_type = matches!(
        context, super::TriggerContext::Entry { .. } | super::TriggerContext::SubscribedZone { .. }
    ) && instructions.iter().any(|op| matches!(op, Operation::ChooseCardsApnap { selection }
        if selection.action == crate::game::artifacts::ApnapAction::ReturnSharedEntryType));
    if refs.contains(&subject) && (instructions_use_event_object_departure(instructions) || needs_shared_entry_type) {
        ensure_demand(requests, subject).effective = true;
    }
    // A control change may occur between the tap and the permanent leaving.
    // Keep the departure controller for this incarnation even after detachment.
    if refs.contains(&subject) && matches!(context, super::TriggerContext::Tap { .. })
        && instructions.iter().any(|instruction| matches!(
            instruction,
            Operation::DamageTo {
                recipient: crate::game::artifacts::RecipientRef::OccurrenceController,
                ..
            } | Operation::LifeBatch {
                batch: crate::game::artifacts::recipient::LifeBatch {
                    losers: crate::game::artifacts::RecipientRef::OccurrenceController,
                    ..
                }
            }
        ))
    {
        let _ = ensure_demand(requests, subject);
    }
}

fn instructions_use_departure_counters(instructions: &[Operation]) -> bool {
    instructions.iter().any(|operation| match operation {
        Operation::OfferModularCounterTransfer { .. }
        | Operation::PlaceSourceDepartureCounters { .. }
        | Operation::DrawForSourceDeathCounter { .. } => true,
        Operation::OptionalControlled { optional } => {
            instructions_use_departure_counters(&optional.body)
        }
        Operation::Sequence { body } => instructions_use_departure_counters(body),
        Operation::Conditional {
            then_body,
            else_body,
            ..
        } => {
            instructions_use_departure_counters(then_body)
                || instructions_use_departure_counters(else_body)
        }
        _ => false,
    })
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
            if matches!(operation, Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(crate::game::state::LibraryPosition::Shuffle),
            }) {
                // If the source leaves during a pending shuffle trigger, the
                // effect still shuffles its original owner's library.
                ensure_demand(requests, source);
            }
            if matches!(operation, Operation::CreateTokenCopy {
                amount: AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
                origin: crate::game::artifacts::instruction::CopySpecOrigin::Source, ..
            }) {
                ensure_demand(requests, source).effective = true;
            }
            if matches!(operation, Operation::ReanimateOwnCreatureWithRider {
                rider: crate::game::artifacts::instruction::ReanimateCreatureRider::ChosenCreatureTypeFinality,
            }) {
                ensure_demand(requests, source).effective = true;
            }
            if matches!(operation, Operation::Library {
                instruction: crate::game::artifacts::LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals,
            } | Operation::DamageSourceAttachmentController { .. }) {
                ensure_demand(requests, source).attachments = true;
            }
            if operation.uses_damage_source() {
                ensure_demand(requests, source).damage = true;
            }
            if operation.uses_source_power_damage()
                || matches!(operation, Operation::AddOneMana
                    | Operation::AddManaForEntryLandSubtype { .. }
                    | Operation::AddMana { spend_restriction: Some(crate::game::artifacts::ManaSpendRestriction::NoncastPayment), .. }
                    | Operation::EntrantPower { effect: crate::game::artifacts::instruction::EntrantPowerEffect::CounterOnEntrantIfLessOtherwiseSource, } | Operation::OfferManaForOpponentsIslands | Operation::Explore
                    | Operation::Library {
                        instruction: crate::game::artifacts::library::LibraryInstruction::Explore { target: None }
                    })
            {
                ensure_demand(requests, source).effective = true;
            }
            if matches!(operation, Operation::CreateTokenBySourceCounterThreshold { .. }
                | Operation::OfferModularCounterTransfer { .. }
                | Operation::PlaceSourceDepartureCounters { .. }
                | Operation::DrawForSourceDeathCounter { .. }
                | Operation::WinOnAttackTotals
                | Operation::DestroyByManaValue {
                    bound: crate::game::artifacts::instruction::SweepManaValue::SourceCounter { .. }, ..
                })
            {
                ensure_demand(requests, source).counters = true;
            }
            if let Operation::GrantNextSpellCostReduction { grants } = operation {
                use crate::game::artifacts::{NextSpellCostAmount, SourceCostCharacteristic};
                for grant in grants {
                    if let NextSpellCostAmount::SourceCharacteristic { characteristic } = &grant.amount {
                        let stat = match characteristic {
                            SourceCostCharacteristic::Power => EffectiveStat::Power,
                            SourceCostCharacteristic::Toughness => EffectiveStat::Toughness,
                        };
                        ensure_demand(requests, source).quantities.push(QuantityDemand::SourceStat(stat));
                    }
                }
            }
            if matches!(operation, Operation::Library {
                instruction: crate::game::artifacts::LibraryInstruction::Selection {
                    selection: crate::game::artifacts::LibrarySelection::SearchLibrary { filter, .. },
                },
            } if filter.search_rule == Some(crate::game::artifacts::LibrarySearchRule::LegendaryPermanentBelowSourcePower))
            {
                ensure_demand(requests, source).quantities.push(QuantityDemand::SourceStat(EffectiveStat::Power));
            }
            for demand in operation.amount_operands().filter_map(source_amount_departure_demand) {
                ensure_demand(requests, source).quantities.push(demand);
            }
        }
        if let Some(Target::Object { object }) = operation
            .target_controller_slot()
            .and_then(|slot| targets.get(slot))
        {
            if refs.contains(object) {
                let _ = ensure_demand(requests, *object);
            }
        }
        match operation {
            Operation::OptionalControlled { optional } => {
                add_program_demands(requests, refs, source, targets, optional.body.iter());
            }
            Operation::Sequence { body } => {
                add_program_demands(requests, refs, source, targets, body.iter());
            }
            Operation::Conditional {
                condition,
                then_body,
                else_body,
            } => {
                if let EffectCondition::PriorZoneCardType { slot, origin, .. }
                | EffectCondition::PriorZonePermanentCard { slot, origin } = condition
                    && let Some(Target::Object { object }) = targets.get(usize::from(*slot))
                    && refs.contains(object)
                {
                    let demand = ensure_demand(requests, *object);
                    if *origin == Zone::Battlefield {
                        demand.effective = true;
                    }
                }
                add_program_demands(requests, refs, source, targets, then_body.iter());
                add_program_demands(requests, refs, source, targets, else_body.iter());
            }
            _ => {}
        }
    }
}

pub(super) fn record_captured(
    state: &mut State,
    capture: CapturedDeparture,
    event: EventId,
    destination: Zone,
    arrival: ObjectRef,
    permit_private: bool,
) -> Result<(), EventError> {
    let row = event_at_rows(&state.events.journal, event)
        .ok_or(EventError::Invalid("actual departure event is absent"))?;
    let private = if permit_private
        && matches!(
            row.kind,
            EventKind::ZoneChanged {
                from: None,
                to: None,
                ..
            }
        ) {
        let card = state.object(arrival)?;
        let link = PrivateZoneLink {
            owner: card.owner,
            prior: capture.before.object,
            arrival,
            origin: capture.before.origin,
            destination,
        };
        if card.zone != destination
            || card.owner != capture.before.owner
            || !link.validate_event(row)
            || state.events.private_zone_links.contains_key(&event)
        {
            return Err(EventError::Invalid(
                "hidden departure does not match its exact canonical arrival",
            ));
        }
        Some(link)
    } else {
        None
    };
    let receipt = capture.bind_with_private(row, destination, arrival, private.as_ref())?;
    state
        .events
        .departures
        .record_with_private(receipt, row, private.as_ref())?;
    if let Some(link) = private {
        state.events.private_zone_links.insert(event, link);
    }
    Ok(())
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
        .map(|card| ZoneDeparture::from_card(card, None))
        .collect();
    let before = capture_zone_before(state, catalog, &prior)?;
    let mut requests = BTreeMap::new();
    if before.needs_departure_counters() {
        for departure in &prior {
            ensure_demand(&mut requests, departure.object).counters = true;
        }
    }
    let mut captures = capture_batch(state, catalog, &prior, requests)?;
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
            record_captured(state, capture, *owner_event, Zone::Outside, *arrival, false)?;
        }
        if ongoing {
            let participants = super::has_event_time(state).then_some(
                super::event_context::ZoneChangeParticipants {
                    owner: before.owner,
                    controller: before.controller,
                },
            );
            let before_facts = plan.before.facts(before.object);
            let before_equipped = plan.before.equipped(before.object);
            leaves.push(super::emit_caused(
                state,
                *owner_event,
                EventKind::ZoneChanged {
                    from: Some(before.object),
                    origin: Zone::Battlefield,
                    to: None,
                    destination: Zone::Outside,
                    entry: None,
                    details: Some(super::ZoneDetails::departure(
                        participants,
                        before_facts,
                        token,
                        before_equipped,
                    )),
                },
            )?);
        }
    }
    super::destruction_regeneration::prune_regeneration_shields(state);
    publish_prior_zone_subscriptions(state, plan.before, &leaves)
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{ObjectId, PhysicalCardId};

    #[test]
    fn adjusted_source_power_retains_only_an_authorized_departure_read() {
        use crate::game::artifacts::quantity::AmountArithmetic;

        let modifier = |read| Operation::ModifyTargetDynamic {
            target: 0, power: AmountExpr::Fixed(0),
            toughness: AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read }),
                arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() },
            },
            keywords: Vec::new(), up_to: None, condition: None,
        };
        let reads = |operation: &Operation| operation.amount_operands()
            .filter_map(source_amount_departure_demand).collect::<Vec<_>>();
        assert_eq!(reads(&modifier(ObjectRead::CurrentOrDeparture)),
            vec![QuantityDemand::SourceStat(EffectiveStat::Power)]);
        assert!(reads(&modifier(ObjectRead::Current)).is_empty());
    }

    #[test]
    fn hidden_draw_retains_private_exact_binding_without_publishing_either_end() {
        let owner = SeatId(0);
        let prior = ObjectRef {
            id: ObjectId(8),
            incarnation: 2,
        };
        let arrival = ObjectRef {
            incarnation: 3,
            ..prior
        };
        let event = Event {
            id: EventId(9),
            cause: None,
            kind: EventKind::ZoneChanged {
                from: None,
                origin: Zone::Library,
                to: None,
                destination: Zone::Hand,
                entry: None,
                details: None,
            },
        };
        let receipt = DepartureReceipt {
            before: ZoneDeparture {
                object: prior,
                origin: Zone::Library,
                definition: "private-card".into(),
                owner,
                controller: owner,
                physical: None,
                commander: None,
                discard_actor: None,
            },
            cause: DepartureCause::Move,
            facts: DepartureFacts::default(),
            event: event.id,
            destination: Zone::Hand,
            arrival,
        };
        let link = PrivateZoneLink {
            owner,
            prior,
            arrival,
            origin: Zone::Library,
            destination: Zone::Hand,
        };
        assert!(receipt.validate_link(&event, None).is_err());
        assert!(receipt.validate_link(&event, Some(&link)).is_ok());
        for wrong in [
            PrivateZoneLink {
                owner: SeatId(1),
                ..link
            },
            PrivateZoneLink {
                arrival: ObjectRef {
                    id: ObjectId(9),
                    ..arrival
                },
                ..link
            },
        ] {
            assert!(receipt.validate_link(&event, Some(&wrong)).is_err());
        }
        assert_eq!(
            serde_json::to_value(&event.kind).unwrap()["data"]["from"],
            serde_json::Value::Null
        );
        assert_eq!(
            serde_json::to_value(&event.kind).unwrap()["data"]["to"],
            serde_json::Value::Null
        );
    }

    #[test]
    fn station_retains_only_the_exact_departing_tap_payment() {
        use crate::game::artifacts::cost::PaidObjectCost;
        let creature = ObjectRef { id: ObjectId(12), incarnation: 2 };
        let newer = ObjectRef { incarnation: 3, ..creature };
        let mut paid = PaidObjectCost {
            slot: CostSlotId(0), occurrence: 0, object: creature,
            departure_event: EventId(1), tap_paid: true,
        };
        let mut requests = DepartureRequests::new();
        let refs = std::collections::BTreeSet::from([creature]);
        capture_station_creature(&mut requests, &std::collections::BTreeSet::from([newer]),
            std::slice::from_ref(&paid));
        assert!(requests.is_empty());
        capture_station_creature(&mut requests, &refs, &[paid, paid]);
        assert!(requests.is_empty());
        paid.tap_paid = false;
        capture_station_creature(&mut requests, &refs, std::slice::from_ref(&paid));
        assert!(requests.is_empty());
        paid.tap_paid = true;
        ensure_demand(&mut requests, creature).counters = true;
        capture_station_creature(&mut requests, &refs, &[paid]);
        let demand = &requests[&creature].1;
        assert!(demand.effective && demand.counters);
        assert_eq!(requests.len(), 1);
    }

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
            discard_actor: None,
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
            .validate(&[first_event.clone(), later_event], &BTreeMap::new())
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

    #[test]
    fn prior_zone_permanent_card_rejects_tokens_and_checks_origin() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaCost, fixture_catalog_v6,
        };

        const BEAR_ID: &str = "50000000-0000-0000-0000-000000000001";
        const BOLT_ID: &str = "50000000-0000-0000-0000-000000000002";
        let provenance = || CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        };
        let creature = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: BEAR_ID.into(),
            name: "bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{BEAR_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            saga_final_chapter: None,
        };
        let instant = CardDefinition {
            id: BOLT_ID.into(),
            name: "bolt".into(),
            card_types: vec![CardType::Instant],
            power: None,
            toughness: None,
            abilities: vec![AbilityDefinition {
                id: format!("{BOLT_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            ..creature.clone()
        };
        let catalog = fixture_catalog_v6(vec![creature, instant]).unwrap();
        let object = ObjectRef {
            id: ObjectId(40),
            incarnation: 1,
        };
        let token_receipt = DepartureReceipt {
            before: ZoneDeparture {
                object,
                origin: Zone::Battlefield,
                definition: BEAR_ID.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                physical: None,
                commander: None,
                discard_actor: None,
            },
            event: EventId(5),
            destination: Zone::Graveyard,
            arrival: ObjectRef {
                incarnation: 2,
                ..object
            },
            cause: DepartureCause::Move,
            facts: DepartureFacts::default(),
        };
        assert!(!token_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
        assert!(!token_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Hand)
            .unwrap());

        let permanent_receipt = DepartureReceipt {
            before: ZoneDeparture {
                physical: Some(PhysicalCardId(9)),
                ..token_receipt.before.clone()
            },
            ..token_receipt.clone()
        };
        assert!(permanent_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
        assert!(!permanent_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Graveyard)
            .unwrap());

        let instant_receipt = DepartureReceipt {
            before: ZoneDeparture {
                definition: BOLT_ID.into(),
                physical: Some(PhysicalCardId(10)),
                ..token_receipt.before
            },
            ..token_receipt
        };
        assert!(!instant_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
    }
}
