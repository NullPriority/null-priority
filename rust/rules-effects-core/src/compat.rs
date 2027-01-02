//! Pure-data extension helpers over `np-rules-state-data` / `np-card-program`
//! used internally across `np-rules-effects-core`. Zero rules execution logic.

use np_card_program::artifacts::{AbilityDefinition, CardDefinition, CardType, CounterKind};
use np_rules_state_data::events::departures::{DepartureHistory, DepartureReceipt, DepartureRow};
use np_rules_state_data::events::{Event, EventId, SourceColors};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{StackEntry, TurnState};
use np_rules_state_data::state::{Card, ObjectId, ObjectRef, Player, SeatId, State, Zone};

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

pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let rows = &state.events.journal;
    &rows[rows.partition_point(|row| row.id <= cursor)..]
}

pub fn stack_entries(state: &State) -> &[StackEntry] {
    &state.scheduler.stack
}

pub fn active_player(state: &State) -> SeatId {
    state.scheduler.turn.active
}

pub fn turn_state(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub trait StateDataExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn is_live_battlefield(&self, reference: ObjectRef) -> bool;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn is_night(&self) -> bool;
    fn is_saddled(&self, object: ObjectRef) -> bool;
    fn object_mut(&mut self, reference: ObjectRef) -> Result<&mut Card, np_rules_state_data::state::StateError>;
    fn ability_resolution_count(&self, source: ObjectRef, ability: &str) -> u32;
    fn player_experience(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError>;
    fn object_lki(&self, reference: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, np_rules_state_data::state::StateError>;
    fn dungeon_journey(&self, seat: SeatId) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney>;
}

impl StateDataExt for State {
    fn players(&self) -> &[Player] { &self.players }
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ { self.players.iter().filter(|p| p.in_game).map(|p| p.id) }

    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> {
        self.card(object)
            .map(|card| card.owner)
            .or_else(|| self.tombstones.get(&object).map(|last| last.owner))
    }

    fn retained_object_definition(&self, object: ObjectId) -> Option<&str> {
        self.card(object)
            .map(|card| card.definition.as_str())
            .or_else(|| self.tombstones.get(&object).map(|last| last.definition.as_str()))
    }

    fn is_live_battlefield(&self, reference: ObjectRef) -> bool {
        self.card(reference.id).is_some_and(|card| {
            card.incarnation == reference.incarnation
                && card.zone == Zone::Battlefield
                && !card.phased_out
        })
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn is_night(&self) -> bool {
        matches!(self.designations.day_night, Some(np_rules_state_data::effects::designations::DayNightDesignation::Night))
    }

    fn is_saddled(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|card| card.permanent_statuses.saddled)
    }

    fn object_mut(&mut self, reference: ObjectRef) -> Result<&mut Card, np_rules_state_data::state::StateError> {
        self.object(reference)?;
        self.cards.get_mut(&reference.id).ok_or(np_rules_state_data::state::StateError::InvalidMutation("missing verified object"))
    }
    fn ability_resolution_count(&self, source: ObjectRef, ability: &str) -> u32 {
        self.ability_resolutions_this_turn.iter().find(|e| e.source == source && e.ability == ability).map_or(0, |e| e.count)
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

pub trait CardDefExt {
    fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_>;
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CardDefExt for CardDefinition {
    fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_> {
        let secondary = self
            .secondary_face
            .as_ref()
            .map(|face| face.abilities.iter())
            .into_iter()
            .flatten();
        Box::new(self.abilities.iter().chain(secondary))
    }

    fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }
}

pub trait FactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool;
}
impl FactsExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool { self.types.contains(&card_type) }
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool { self.keywords.contains(&keyword) }
}
pub trait DungeonJourneyExt { fn has_completed_any(&self) -> bool; }
impl DungeonJourneyExt for np_rules_state_data::effects::dungeon::DungeonJourney {
    fn has_completed_any(&self) -> bool { self.completed > 0 }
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
pub trait ZoneContinuationExt {
    fn proposals(&self) -> &[np_rules_state_data::events::ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions;
}
impl ZoneContinuationExt for np_rules_state_data::events::ZoneContinuation {
    fn proposals(&self) -> &[np_rules_state_data::events::ZoneProposal] { &self.proposals }
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions { &self.options }
}

pub trait DepartureHistoryExt {
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt>;
    fn at_event(&self, reference: ObjectRef, event: EventId) -> Option<&DepartureReceipt>;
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

    fn at_event(&self, reference: ObjectRef, event: EventId) -> Option<&DepartureReceipt> {
        self.get(reference).filter(|receipt| receipt.event == event)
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

pub trait SourceColorsBitExt: Sized {
    fn from_colors(colors: &[np_card_program::artifacts::ManaColor]) -> Self;
    fn contains_color(self, color: np_card_program::artifacts::ManaColor) -> bool;
}
impl SourceColorsBitExt for SourceColors {
    fn from_colors(colors: &[np_card_program::artifacts::ManaColor]) -> Self {
        let mut bits = 0;
        for c in colors.iter().filter(|&&c| c != np_card_program::artifacts::ManaColor::Colorless) { bits |= 1 << c.index(); }
        Self(bits)
    }
    fn contains_color(self, color: np_card_program::artifacts::ManaColor) -> bool {
        color != np_card_program::artifacts::ManaColor::Colorless && (self.0 & (1 << color.index())) != 0
    }
}

pub trait DepartureReceiptExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>>;
    fn quantity(&self, demand: &np_rules_state_data::events::departures::QuantityDemand) -> Option<&np_rules_state_data::events::departures::QuantitySeal>;
}

impl DepartureReceiptExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> { self.facts.effective.as_ref() }
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>> { self.facts.counters_before.as_ref() }
    fn quantity(&self, demand: &np_rules_state_data::events::departures::QuantityDemand) -> Option<&np_rules_state_data::events::departures::QuantitySeal> {
        self.facts.quantities.iter().find(|s| s.demand == *demand)
    }
}

pub trait LibraryRevealReceiptExt {
    fn event(&self) -> EventId;
    fn owner(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn card(&self) -> &np_card_program::artifacts::CardId;
}

impl LibraryRevealReceiptExt for np_rules_state_data::events::LibraryRevealReceipt {
    fn event(&self) -> EventId { self.event }
    fn owner(&self) -> SeatId { self.owner }
    fn object(&self) -> ObjectRef { self.object }
    fn card(&self) -> &np_card_program::artifacts::CardId { &self.card }
}

pub trait CostDeclarationExt {
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32>;
    fn modes(&self) -> &[np_card_program::artifacts::cost::ModeId];
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> bool;
}

impl CostDeclarationExt for np_rules_state_data::artifacts::cost::CostDeclaration {
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }

    fn modes(&self) -> &[np_card_program::artifacts::cost::ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }

    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> bool {
        if self.bargain_sacrifice.is_none() { return false; }
        match instance_id {
            None => true,
            Some(id) => cost.and_then(|s| s.bargain.as_ref()).is_some_and(|b| b.instance_id == id),
        }
    }
}

pub trait PaidCostReceiptExt {
    fn total_mana_spent(&self) -> Result<u32, np_rules_state_data::wire::Error>;
    fn mana_colors_spent(&self) -> Vec<np_card_program::artifacts::ManaColor>;
    fn paid_addon_count(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32>;
    fn checked_addon_count(&self, cost: Option<&np_card_program::artifacts::cost::CostSpec>, slot: np_card_program::artifacts::cost::CostSlotId) -> Result<u32, np_rules_state_data::wire::Error>;
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> bool;
    fn validate_for(&self, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), np_rules_state_data::wire::Error>;
    fn object_for_slot(
        &self,
        slot: np_card_program::artifacts::cost::CostSlotId,
    ) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost>;
    fn departure_for_source(&self) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost>;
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

    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> bool {
        self.declaration.is_bargained(instance_id, cost)
    }

    fn validate_for(&self, _cost: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), np_rules_state_data::wire::Error> {
        if self.ability.is_empty() {
            return Err(np_rules_state_data::wire::Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, "Paid cost receipt lacks its ability id"));
        }
        Ok(())
    }

    fn object_for_slot(
        &self,
        slot: np_card_program::artifacts::cost::CostSlotId,
    ) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost> {
        let mut payments = self.objects.iter().filter(|paid| paid.slot == slot);
        let payment = payments.next()?;
        payments.next().is_none().then_some(payment)
    }

    fn departure_for_source(&self) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| {
            self.objects
                .iter()
                .find(|paid| paid.object == self.announced_source)
        })
    }
}

pub trait AllocatedDamageExt: Sized {
    fn validate_declared_cohort(
        &self,
        declaration: &np_rules_state_data::artifacts::cost::CostDeclaration,
        count: u16,
    ) -> Result<(), np_rules_state_data::wire::Error>;

    fn doses(
        &self,
        declaration: &np_rules_state_data::artifacts::cost::CostDeclaration,
        count: u16,
        resolve_amount: impl FnOnce(&np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error>,
    ) -> Result<Vec<u32>, np_rules_state_data::wire::Error>;
}

impl AllocatedDamageExt for np_card_program::artifacts::allocated_damage::AllocatedDamage {
    fn validate_declared_cohort(
        &self,
        declaration: &np_rules_state_data::artifacts::cost::CostDeclaration,
        count: u16,
    ) -> Result<(), np_rules_state_data::wire::Error> {
        use np_rules_state_data::wire::{Error, ErrorCode};
        let invalid = |detail: &str| Error::new(ErrorCode::InvalidSelection, detail);
        let group = self
            .group()
            .ok_or_else(|| invalid("allocated damage requires a single target group"))?;
        let [declared] = declaration.target_groups.as_slice() else {
            return Err(invalid("allocated damage requires its exact declared target group"));
        };
        if declared.group != group || declared.count != count {
            return Err(invalid("allocated damage has a different announced target cohort"));
        }
        Ok(())
    }

    fn doses(
        &self,
        declaration: &np_rules_state_data::artifacts::cost::CostDeclaration,
        count: u16,
        resolve_amount: impl FnOnce(&np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error>,
    ) -> Result<Vec<u32>, np_rules_state_data::wire::Error> {
        use np_card_program::artifacts::action_targets::{TargetDivision, TargetDivisionKind};
        use np_rules_state_data::wire::{Error, ErrorCode};
        let invalid = |detail: &str| Error::new(ErrorCode::InvalidSelection, detail);
        self.validate_declared_cohort(declaration, count)?;
        match self {
            Self::Split { .. } => Ok(declaration.damage_shares.iter().map(|s| s.amount).collect()),
            Self::SplitAmount { group, total } => {
                let expected = resolve_amount(total)?;
                Self::validate_split_shares(*group, count, expected, &declaration.damage_shares)
            }
            Self::SplitByAnnouncedX { group, total } => {
                let division = TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: total.clone(),
                    min_per_target: 1,
                };
                let expected = division.eval_total(declaration.announced_x).map_err(invalid)?;
                Self::validate_split_shares(*group, count, expected, &declaration.damage_shares)
            }
            Self::MultiKickerEach { kicker_slot, amount, .. } => {
                let paid = declaration
                    .repetitions(*kicker_slot)
                    .ok_or_else(|| invalid("multikicker count was never authorized"))?;
                if paid.checked_add(1) != Some(u32::from(count)) || !declaration.damage_shares.is_empty() {
                    return Err(invalid("multi-target damage contradicts its paid target count"));
                }
                Ok(vec![resolve_amount(amount)?; usize::from(count)])
            }
            Self::EachTarget { amount, .. } => {
                if !declaration.damage_shares.is_empty() {
                    return Err(invalid("uniform per-target damage cannot carry split shares"));
                }
                Ok(vec![resolve_amount(amount)?; usize::from(count)])
            }
            Self::FixedTargetRoles { .. } => {
                Err(invalid("fixed target role damage resolves per role group"))
            }
        }
    }
}

pub trait StateExtraExt {
    fn player_energy(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError>;
    fn remove_player_counters(&mut self, seat: SeatId, name: &np_rules_state_data::state::PlayerCounterName, amount: u32) -> Result<u32, np_rules_state_data::state::StateError>;
    fn has_finality_counter(&self, object: ObjectRef) -> bool;
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError>;
    fn linked_exile_return_targets(&self, source: ObjectRef, lifetime: np_rules_state_data::state::ExileLinkLifetime) -> Vec<(ObjectRef, SeatId)>;
    fn drain_exile_links_for_source(&mut self, source: ObjectRef, lifetime: np_rules_state_data::state::ExileLinkLifetime) -> Vec<np_rules_state_data::state::ExileLink>;
}
impl StateExtraExt for State {
    fn player_energy(&self, seat: SeatId) -> Result<u32, np_rules_state_data::state::StateError> { Ok(self.player(seat)?.energy) }
    fn remove_player_counters(&mut self, seat: SeatId, name: &np_rules_state_data::state::PlayerCounterName, amount: u32) -> Result<u32, np_rules_state_data::state::StateError> {
        let p = self.players.iter_mut().find(|p| p.id == seat).ok_or(np_rules_state_data::state::StateError::InvalidMutation("missing player"))?;
        if name.as_str() == "energy" {
            p.energy = p.energy.checked_sub(amount).ok_or(np_rules_state_data::state::StateError::InvalidMutation("insufficient energy"))?;
            return Ok(p.energy);
        }
        let cur = p.player_counters.get(name).copied().unwrap_or(0);
        let next = cur.checked_sub(amount).ok_or(np_rules_state_data::state::StateError::InvalidMutation("insufficient player counters"))?;
        if next == 0 { p.player_counters.remove(name); } else { p.player_counters.insert(name.clone(), next); }
        Ok(next)
    }
    fn has_finality_counter(&self, object: ObjectRef) -> bool { self.object(object).is_ok_and(|c| c.counters.get("finality").copied().unwrap_or(0) > 0) }
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError> {
        self.player(owner)?;
        self.objects_in(owner, Zone::Hand).iter().map(|&id| self.card(id).map(|c| c.reference()).ok_or(np_rules_state_data::state::StateError::InvalidMutation("missing hand card"))).collect()
    }
    fn linked_exile_return_targets(&self, source: ObjectRef, lifetime: np_rules_state_data::state::ExileLinkLifetime) -> Vec<(ObjectRef, SeatId)> {
        self.exile_links.iter().filter(|l| l.source == source && l.lifetime == lifetime).filter_map(|l| self.object(l.subject).ok().filter(|c| c.zone == Zone::Exile).map(|c| (l.subject, c.owner))).collect()
    }
    fn drain_exile_links_for_source(&mut self, source: ObjectRef, lifetime: np_rules_state_data::state::ExileLinkLifetime) -> Vec<np_rules_state_data::state::ExileLink> {
        let mut drained = Vec::new();
        self.exile_links.retain(|l| if l.source == source && l.lifetime == lifetime { drained.push(l.clone()); false } else { true });
        drained
    }
}
pub trait DepartureReceiptDamageExt { fn damage_source(&self) -> Option<np_rules_state_data::events::DamageSource>; }
impl DepartureReceiptDamageExt for DepartureReceipt { fn damage_source(&self) -> Option<np_rules_state_data::events::DamageSource> { self.facts.damage } }
pub trait ZoneProposalDiscardExt: Sized { fn with_discard_actor(self, actor: SeatId) -> Result<Self, np_rules_state_data::events::EventError>; }
impl ZoneProposalDiscardExt for np_rules_state_data::events::ZoneProposal {
    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, np_rules_state_data::events::EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard { return Err(np_rules_state_data::events::EventError::Invalid("discard actor requires hand-to-graveyard")); }
        self.discard_actor = Some(actor); Ok(self)
    }
}
pub trait AttackRecipientExt { fn defending_player(self) -> SeatId; }
impl AttackRecipientExt for np_rules_state_data::combat::AttackRecipient {
    fn defending_player(self) -> SeatId { match self { Self::Player(s) => s, Self::Object(obj) => obj.defending_player } }
}
