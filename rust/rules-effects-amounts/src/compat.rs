//! Pure-data extension helpers over `np-rules-state-data` / `np-card-program`
//! used internally by `np-rules-effects-amounts`. Zero rules execution logic.

use np_card_program::artifacts::{CardType, CounterKind};
use np_rules_state_data::events::departures::{DepartureHistory, DepartureReceipt, DepartureRow};
use np_rules_state_data::events::{Event, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{Card, ObjectRef, Player, SeatId, State, Zone};

pub fn counter_name(kind: CounterKind) -> &'static str {
    kind.name()
}

pub fn event_journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    let rows = &state.events.journal;
    let index = rows.binary_search_by_key(&id, |row| row.id).ok()?;
    rows.get(index)
}

pub trait StateDataExt {
    fn players(&self) -> &[Player];
    fn player_experience(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError>;
    fn object_lki(&self, reference: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, np_rules_state_data::state::StateError>;
    fn dungeon_journey(&self, seat: SeatId) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney>;
}

impl StateDataExt for State {
    fn players(&self) -> &[Player] {
        &self.players
    }
    fn player_experience(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError> {
        Ok(self.player(seat)?.player_counters.get(&np_rules_state_data::state::PlayerCounterName::new("experience")?).copied().unwrap_or(0))
    }
    fn object_lki(&self, reference: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, np_rules_state_data::state::StateError> {
        match self.object(reference) {
            Ok(card) => Ok(np_rules_state_data::state::ObjectLki::from(card)),
            Err(error) => self.tombstones.get(&reference.id).filter(|last| last.reference == reference).cloned().ok_or(error),
        }
    }
    fn dungeon_journey(&self, seat: SeatId) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney> {
        self.dungeon_state.as_ref().and_then(|d| d.journeys.get(&seat))
    }
}

pub trait FactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
}
impl FactsExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}

pub trait DungeonJourneyExt {
    fn has_completed_any(&self) -> bool;
}
impl DungeonJourneyExt for np_rules_state_data::effects::dungeon::DungeonJourney {
    fn has_completed_any(&self) -> bool {
        self.completed > 0
    }
}

pub trait ZoneProposalExt: Sized {
    fn for_object(state: &State, object: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<Self, np_rules_state_data::events::EventError>;
}
impl ZoneProposalExt for np_rules_state_data::events::ZoneProposal {
    fn for_object(state: &State, object: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<Self, np_rules_state_data::events::EventError> {
        let card = state.object(object)?;
        Ok(Self { object, origin: card.zone, owner: card.owner, destination, controller, discard_actor: None })
    }
}

pub trait DepartureHistoryExt {
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt>;
}

impl DepartureHistoryExt for DepartureHistory {
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt> {
        let index = self
            .0
            .binary_search_by_key(&reference, |row| match row {
                DepartureRow::Committed(receipt) => receipt.before.object,
                DepartureRow::Legacy(legacy) => legacy.subject,
            })
            .ok()?;
        match self.0.get(index)? {
            DepartureRow::Committed(receipt) => Some(receipt),
            DepartureRow::Legacy(_) => None,
        }
    }
}

pub trait CardRefExt {
    fn reference(&self) -> ObjectRef;
}

impl CardRefExt for Card {
    fn reference(&self) -> ObjectRef {
        ObjectRef {
            id: self.id,
            incarnation: self.incarnation,
        }
    }
}

pub trait DepartureReceiptExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>>;
    fn quantity(&self, demand: &np_rules_state_data::events::departures::QuantityDemand) -> Option<&np_rules_state_data::events::departures::QuantitySeal>;
}

impl DepartureReceiptExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>> {
        self.facts.counters_before.as_ref()
    }
    fn quantity(&self, demand: &np_rules_state_data::events::departures::QuantityDemand) -> Option<&np_rules_state_data::events::departures::QuantitySeal> {
        self.facts.quantities.iter().find(|s| s.demand == *demand)
    }
}

pub trait CostDeclarationExt {
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32>;
}

impl CostDeclarationExt for np_rules_state_data::artifacts::cost::CostDeclaration {
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }
}

pub trait PaidCostReceiptExt {
    fn total_mana_spent(&self) -> Result<u32, np_rules_state_data::wire::Error>;
    fn mana_colors_spent(&self) -> Vec<np_card_program::artifacts::ManaColor>;
    fn checked_addon_count(&self, cost: Option<&np_card_program::artifacts::cost::CostSpec>, slot: np_card_program::artifacts::cost::CostSlotId) -> Result<u32, np_rules_state_data::wire::Error>;
    fn validate_for(&self, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), np_rules_state_data::wire::Error>;
    fn object_for_slot(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost>;
    fn paid_addon_count(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32>;
}

impl PaidCostReceiptExt for np_rules_state_data::artifacts::cost::PaidCostReceipt {
    fn total_mana_spent(&self) -> Result<u32, np_rules_state_data::wire::Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units).ok_or_else(|| {
                np_rules_state_data::wire::Error::new(
                    np_rules_state_data::wire::ErrorCode::InvalidState,
                    "Paid mana total overflow",
                )
            })
        })
    }

    fn mana_colors_spent(&self) -> Vec<np_card_program::artifacts::ManaColor> {
        np_card_program::artifacts::ManaColor::ALL
            .into_iter()
            .filter(|&color| {
                color != np_card_program::artifacts::ManaColor::Colorless
                    && self.mana_spent[color.index()] != 0
            })
            .collect()
    }

    fn paid_addon_count(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32> {
        (!self.ability.is_empty())
            .then(|| self.declaration.repetitions(slot))
            .flatten()
    }

    fn checked_addon_count(&self, cost: Option<&np_card_program::artifacts::cost::CostSpec>, slot: np_card_program::artifacts::cost::CostSlotId) -> Result<u32, np_rules_state_data::wire::Error> {
        self.validate_for(cost)?;
        if !cost.is_some_and(|spec| spec.addons.iter().any(|addon| addon.slot == slot)) {
            return Err(np_rules_state_data::wire::Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, "Requested repeatable addon slot is not authored on this cost"));
        }
        self.paid_addon_count(slot).ok_or_else(|| np_rules_state_data::wire::Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, "Paid cost receipt is missing the requested repeatable addon count"))
    }

    fn validate_for(&self, _cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), np_rules_state_data::wire::Error> {
        if self.ability.is_empty() {
            return Err(np_rules_state_data::wire::Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, "Paid cost receipt lacks its ability id"));
        }
        Ok(())
    }

    fn object_for_slot(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost> {
        let mut payments = self.objects.iter().filter(|paid| paid.slot == slot);
        let payment = payments.next()?;
        payments.next().is_none().then_some(payment)
    }
}

pub trait StateExtraExt {
    fn player_energy(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError>;
    fn remove_player_counters(&mut self, seat: SeatId, name: &np_rules_state_data::state::PlayerCounterName, amount: u32) -> Result<u32, np_rules_state_data::state::StateError>;
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError>;
}

impl StateExtraExt for State {
    fn player_energy(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError> {
        Ok(self.player(seat)?.energy)
    }
    fn remove_player_counters(&mut self, seat: SeatId, name: &np_rules_state_data::state::PlayerCounterName, amount: u32) -> Result<u32, np_rules_state_data::state::StateError> {
        let p = self.players.iter_mut().find(|p| p.id == seat).ok_or(np_rules_state_data::state::StateError::InvalidMutation("missing player"))?;
        if name.as_str() == "energy" {
            p.energy = p.energy.checked_sub(amount).ok_or(np_rules_state_data::state::StateError::InvalidMutation("insufficient energy"))?;
            return Ok(p.energy);
        }
        let cur = p.player_counters.get(name).copied().unwrap_or(0);
        let next = cur.checked_sub(amount).ok_or(np_rules_state_data::state::StateError::InvalidMutation("insufficient player counters"))?;
        if next == 0 {
            p.player_counters.remove(name);
        } else {
            p.player_counters.insert(name.clone(), next);
        }
        Ok(next)
    }
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError> {
        self.player(owner)?;
        self.objects_in(owner, Zone::Hand).iter().map(|&id| self.card(id).map(|c| c.reference()).ok_or(np_rules_state_data::state::StateError::InvalidMutation("missing hand card"))).collect()
    }
}

pub trait ZoneProposalDiscardExt: Sized {
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, np_rules_state_data::events::EventError>;
}

impl ZoneProposalDiscardExt for np_rules_state_data::events::ZoneProposal {
    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, np_rules_state_data::events::EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(np_rules_state_data::events::EventError::Invalid("discard actor requires hand-to-graveyard"));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }
}
