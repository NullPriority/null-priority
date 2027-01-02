//! Pure extension traits over `np-rules-state-data` types used by
//! `np-rules-actions-payment`.
//!
//! Contains only field accessors and trivial local queries — no cross-module
//! rules execution (those go through [`crate::host::ActionsPaymentHost`]).

use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardLayout, CardType, Keyword, ManaColor,
    ManaSpendRestriction,
};
use np_rules_state_data::artifacts::cost::{
    CasualtyPayment, ConspirePayment, CostDeclaration, CostSpec, ModeId,
};
use np_rules_state_data::events::{DepartureReceipt, EventError, EventId, EventKind, ZoneProposal};
use np_rules_state_data::layers::CharacteristicFacts;
use np_game_state::mana::ManaSourceLot;
use np_rules_state_data::state::play_permissions::Permission;
use np_rules_state_data::state::{
    Card, FaceState, ManaPool, ObjectId, ObjectRef, PlayPermissionId, RoomDoor, SeatId, State,
    StateError, SyntheticTokenForm, Zone,
};

pub trait CharacteristicFactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: Keyword) -> bool;
}

impl CharacteristicFactsExt for CharacteristicFacts {
    #[inline]
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }

    #[inline]
    fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

pub trait DepartureReceiptExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
}

impl DepartureReceiptExt for DepartureReceipt {
    #[inline]
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
}

pub trait EventKindExt {
    fn matches_cast_arrival(&self, origin: Zone, announced: ObjectRef, spell: ObjectRef) -> bool;
}

fn public_object_zone(zone: Zone) -> bool {
    // Exile can contain face-down objects. The shared journal has no
    // explicit reveal receipt for those incarnations yet.
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Command | Zone::Stack
    )
}

impl EventKindExt for EventKind {
    fn matches_cast_arrival(&self, origin: Zone, announced: ObjectRef, spell: ObjectRef) -> bool {
        announced.id == spell.id
            && announced.incarnation.checked_add(1) == Some(spell.incarnation)
            && matches!(self, Self::ZoneChanged {
                origin: actual_origin,
                from,
                to: Some(arrived),
                destination: Zone::Stack,
                ..
            } if *actual_origin == origin
                && *arrived == spell
                && *from == public_object_zone(origin).then_some(announced))
    }
}

fn checked_add_mana_pool(a: ManaPool, b: ManaPool, err: StateError) -> Result<ManaPool, StateError> {
    let mut out = [0u32; 6];
    for i in 0..6 {
        out[i] = a[i].checked_add(b[i]).ok_or(err.clone())?;
    }
    Ok(out)
}

pub trait StatePaymentExt {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError>;
    fn snow_pool(&self, seat: SeatId, allow_creature_only: bool) -> Result<ManaPool, StateError>;
    fn eligible_restricted_mana(
        &self,
        seat: SeatId,
        permits: &dyn Fn(&ManaSpendRestriction) -> bool,
    ) -> Result<(ManaPool, ManaPool), StateError>;
    fn mana_production_matches(&self, seat: SeatId, lot: &ManaSourceLot, id: EventId, full: bool) -> bool;
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn player_counter_total(&self, seat: SeatId) -> Result<u64, StateError>;
    fn has_live_next_spell_cost_grants(&self, actor: SeatId) -> bool;
    fn has_live_suspended(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn clear_mana_reversibility(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn play_permission_entry(&self, id: PlayPermissionId) -> Option<&Permission>;
    fn play_permission_for(&self, actor: SeatId, object: ObjectRef) -> Option<(PlayPermissionId, np_rules_state_data::state::PermittedPlayPrice)>;
    fn turn_sequence(&self) -> u64;
}

impl StatePaymentExt for State {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        let player = self.player(owner)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "private hand owner is out of the game",
            ));
        }
        self.objects_in(owner, Zone::Hand)
            .iter()
            .map(|&id| {
                let card = self
                    .card(id)
                    .ok_or(StateError::InvalidMutation("private hand object is missing"))?;
                if card.owner != owner || card.zone != Zone::Hand {
                    return Err(StateError::InvalidMutation(
                        "private hand membership is invalid",
                    ));
                }
                Ok(card.reference())
            })
            .collect()
    }

    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError> {
        let mut total = ManaPool::default();
        for lot in &self.player(seat)?.mana_lots {
            if lot.restriction.is_some() {
                total = checked_add_mana_pool(
                    total,
                    lot.bundle,
                    StateError::InvalidSnapshot("restricted mana total overflow"),
                )?;
            }
        }
        Ok(total)
    }

    fn mana_production_matches(
        &self,
        seat: SeatId,
        lot: &ManaSourceLot,
        id: EventId,
        full: bool,
    ) -> bool {
        let Some(event) = crate::events::event_at(self, id) else {
            return false;
        };
        let (actor, provider, produced, snow, restriction) = match &event.kind {
            EventKind::ManaProduced {
                seat,
                source,
                bundle,
                snow,
                restriction,
                ..
            } => (*seat, *source, *bundle, *snow, restriction.clone()),
            EventKind::TriggeredManaProduced {
                seat,
                provider,
                bundle,
                snow,
                ..
            } => (*seat, *provider, *bundle, *snow, None),
            _ => return false,
        };
        actor == seat
            && provider == lot.source
            && snow == lot.snow
            && restriction == lot.restriction
            && lot.bundle.iter().zip(produced).all(|(&active, original)| {
                if full {
                    active == original
                } else {
                    active <= original
                }
            })
    }

    fn snow_pool(&self, seat: SeatId, allow_creature_only: bool) -> Result<ManaPool, StateError> {
        let mut ordinary = ManaPool::default();
        let mut restricted = ManaPool::default();
        for lot in &self.player(seat)?.mana_lots {
            if lot.snow
                && lot
                    .production_event
                    .is_some_and(|event| self.mana_production_matches(seat, lot, event, false))
            {
                if lot.restriction.is_none() {
                    ordinary = checked_add_mana_pool(
                        ordinary,
                        lot.bundle,
                        StateError::InvalidSnapshot("Snow mana total overflow"),
                    )?;
                } else {
                    restricted = checked_add_mana_pool(
                        restricted,
                        lot.bundle,
                        StateError::InvalidSnapshot("Snow mana total overflow"),
                    )?;
                }
            }
        }
        if allow_creature_only {
            checked_add_mana_pool(
                ordinary,
                restricted,
                StateError::InvalidSnapshot("Snow mana total overflow"),
            )
        } else {
            Ok(ordinary)
        }
    }

    fn eligible_restricted_mana(
        &self,
        seat: SeatId,
        permits: &dyn Fn(&ManaSpendRestriction) -> bool,
    ) -> Result<(ManaPool, ManaPool), StateError> {
        let mut available = ManaPool::default();
        let mut snow = ManaPool::default();
        for lot in &self.player(seat)?.mana_lots {
            if !lot.restriction.as_ref().is_some_and(permits) {
                continue;
            }
            available = checked_add_mana_pool(
                available,
                lot.bundle,
                StateError::InvalidSnapshot("eligible restricted mana overflow"),
            )?;
            if lot.snow
                && lot
                    .production_event
                    .is_some_and(|event| self.mana_production_matches(seat, lot, event, false))
            {
                snow = checked_add_mana_pool(
                    snow,
                    lot.bundle,
                    StateError::InvalidSnapshot("eligible restricted snow mana overflow"),
                )?;
            }
        }
        Ok((available, snow))
    }

    fn retained_object_definition(&self, object: ObjectId) -> Option<&str> {
        self.card(object)
            .map(|card| card.definition.as_str())
            .or_else(|| {
                self.tombstones
                    .get(&object)
                    .map(|last| last.definition.as_str())
            })
    }

    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    fn player_counter_total(&self, seat: SeatId) -> Result<u64, StateError> {
        let player = self.player(seat)?;
        let mut total = u64::from(player.poison) + u64::from(player.energy);
        for &count in player.player_counters.values() {
            total = total.saturating_add(u64::from(count));
        }
        Ok(total)
    }

    fn has_live_next_spell_cost_grants(&self, actor: SeatId) -> bool {
        self.play_permissions
            .next_spell_cost_grants
            .iter()
            .any(|g| g.actor == actor)
    }

    fn has_live_suspended(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .is_some_and(|designation| {
                designation.actor == actor
                    && designation.object == object
                    && designation.kind
                        == np_rules_state_data::state::ExileDesignationKind::Suspend
            })
    }

    fn clear_mana_reversibility(&mut self, seat: SeatId) -> Result<(), StateError> {
        let player = self
            .players
            .iter_mut()
            .find(|p| p.id == seat)
            .ok_or(StateError::InvalidMutation("unknown seat"))?;
        for lot in &mut player.mana_lots {
            lot.reversible = None;
        }
        Ok(())
    }

    fn play_permission_entry(&self, id: PlayPermissionId) -> Option<&Permission> {
        self.play_permissions.active.get(&id)
    }

    fn play_permission_for(
        &self,
        actor: SeatId,
        object: ObjectRef,
    ) -> Option<(PlayPermissionId, np_rules_state_data::state::PermittedPlayPrice)> {
        self.play_permissions
            .active
            .iter()
            .find_map(|(&id, permission)| {
                (permission.actor == actor && permission.object == object)
                    .then_some((id, permission.price))
            })
    }

    fn turn_sequence(&self) -> u64 {
        self.scheduler.turn.number
    }
}

pub trait ChildManaExt {
    fn is_printed_face(self) -> bool;
    fn printed_symbol(self) -> Option<np_rules_state_data::artifacts::cost::PrintedSymbolPayment>;
}

impl ChildManaExt for np_rules_state_data::scheduler::child_cast::ChildMana {
    fn is_printed_face(self) -> bool {
        matches!(self, Self::PrintedFace { .. })
    }

    fn printed_symbol(self) -> Option<np_rules_state_data::artifacts::cost::PrintedSymbolPayment> {
        match self {
            Self::PrintedFace { symbol, .. } => symbol,
            _ => None,
        }
    }
}

#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub fn iter(
        self,
    ) -> std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    > {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    >;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

pub trait CardDefinitionExt: Sized {
    fn live_secondary_face(
        &self,
        card: &Card,
    ) -> Option<&np_card_program::artifacts::CardFaceDefinition>;
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
    fn spell_ability(&self) -> Option<&AbilityDefinition>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(
        &self,
        card: &Card,
    ) -> Option<&np_card_program::artifacts::CardFaceDefinition> {
        if card.face_state != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(
                self.layout,
                CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
            ),
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a> {
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |face| face.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else {
                    return LiveAbilityPrograms::single(&[]);
                };
                let left = if doors.is_unlocked(RoomDoor::Left) {
                    self.abilities.as_slice()
                } else {
                    &[]
                };
                let right = if doors.is_unlocked(RoomDoor::Right) {
                    secondary
                } else {
                    &[]
                };
                return LiveAbilityPrograms([left, right]);
            }
            return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
        }
        LiveAbilityPrograms::single(
            self.live_secondary_face(card)
                .map_or(&self.abilities, |face| &face.abilities),
        )
    }

    fn spell_ability(&self) -> Option<&AbilityDefinition> {
        self.abilities
            .iter()
            .find(|ability| matches!(ability.kind, np_card_program::artifacts::AbilityKind::Spell))
    }
}

pub trait ZoneProposalExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError>;
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, EventError>;
}

impl ZoneProposalExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }

    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(EventError::Invalid(
                "discard actor requires a hand-to-graveyard move",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }
}

pub trait CostDeclarationExt {
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), np_rules_state_data::wire::Error>;
    fn repetitions(&self, slot: np_rules_state_data::artifacts::cost::CostSlotId) -> Option<u32>;
    fn modes(&self) -> &[ModeId];
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool;
    fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment>;
    fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment>;
}

impl CostDeclarationExt for CostDeclaration {
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), np_rules_state_data::wire::Error> {
        use np_card_program::artifacts::cost::AlternativeCostOption;
        use np_rules_state_data::artifacts::cost::ObjectCost;
        use np_rules_state_data::wire::{Error, ErrorCode};
        use std::collections::BTreeSet;
        let has_alternative = cost.is_some_and(CostSpec::has_alternative);
        if let Some(idx) = self.alternative_option {
            if idx > 1 {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option must be 0 or 1",
                ));
            }
            if !has_alternative {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option requires an authored Alternative cost",
                ));
            }
        } else if has_alternative {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Alternative cost requires alternative_option to be 0 or 1",
            ));
        }
        let x_count = if cost.is_some_and(|spec| spec.announced_x_objects) {
            Some(self.announced_x.and_then(|x| u16::try_from(x).ok()).ok_or_else(|| {
                Error::new(ErrorCode::InvalidSelection, "selected X price needs a bounded announced X")
            })?)
        } else {
            None
        };
        let authored: Vec<(usize, u16)> = cost
            .into_iter()
            .flat_map(|spec| spec.objects.iter().chain(spec.kicker_object.as_deref().filter(|_| self.kicker_paid)))
            .enumerate()
            .flat_map(|(slot, term)| {
                let count = match (term, self.alternative_option) {
                    (ObjectCost::Alternative { options }, Some(idx)) => options
                        .get(usize::from(idx))
                        .map_or(0, AlternativeCostOption::count),
                    _ => x_count.unwrap_or_else(|| term.count()),
                };
                (0..count).map(move |occurrence| (slot, occurrence))
            })
            .collect();
        let addons = cost
            .into_iter()
            .flat_map(|spec| spec.addons.iter())
            .map(|addon| addon.slot);
        let escape_slot = cost.map_or(0, |spec| spec.objects.len());
        let has_remove_counter = cost.is_some_and(|spec| {
            spec.objects
                .iter()
                .any(|term| matches!(term, ObjectCost::RemoveCounter { .. }))
        });
        let objects_match = if let Some(slot) = cost.and_then(CostSpec::squad_discard_slot) {
            authored.is_empty() && self.repetitions(slot).is_some_and(|count|
                usize::try_from(count).ok() == Some(self.objects.len())
                && count <= u16::MAX as u32
                && self.objects.iter().enumerate().all(|(i, choice)|
                    choice.slot == slot && usize::from(choice.occurrence) == i))
        } else if has_remove_counter {
            let spec = cost.expect("checked above");
            let mut expected = Vec::new();
            let mut ok = true;
            for (slot_idx, term) in spec.objects.iter().enumerate() {
                if let ObjectCost::RemoveCounter { distributed, .. } = term {
                    let chosen: Vec<_> = self
                        .objects
                        .iter()
                        .filter(|c| usize::from(c.slot.0) == slot_idx)
                        .collect();
                    let len_ok = if *distributed {
                        matches!(chosen.len(), 1 | 2)
                    } else {
                        chosen.len() == 1
                    };
                    if !len_ok {
                        ok = false;
                        break;
                    }
                    for occ in 0..chosen.len() {
                        expected.push((slot_idx, occ as u16));
                    }
                } else {
                    let count = match (term, self.alternative_option) {
                        (ObjectCost::Alternative { options }, Some(idx)) => options
                            .get(usize::from(idx))
                            .map_or(0, AlternativeCostOption::count),
                        _ => term.count(),
                    };
                    for occ in 0..count {
                        expected.push((slot_idx, occ));
                    }
                }
            }
            ok && self
                .objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(expected)
        } else if self.cast_method == np_rules_state_data::artifacts::cast_permissions::CastMethod::Escape
            && self.objects.len() > authored.len()
        {
            let (prefix, escape_choices) = self.objects.split_at(authored.len());
            prefix
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
                && escape_choices
                    .iter()
                    .enumerate()
                    .all(|(occurrence, choice)| {
                        usize::from(choice.slot.0) == escape_slot
                            && usize::from(choice.occurrence) == occurrence
                    })
        } else {
            self.objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
        };
        let mut physical_sources = BTreeSet::new();
        use np_rules_state_data::artifacts::cast_permissions::CastMethod;
        if self.resolution_parent.is_some_and(|id| id.0 == 0
            || !matches!(self.cast_method, CastMethod::WithoutManaCost | CastMethod::Printed | CastMethod::Awaken)
            || self.play_permission.is_some())
            || (self.cast_method == CastMethod::WithoutManaCost
                && self.play_permission.is_none()
                && self.resolution_parent.is_none())
            || (matches!(self.cast_method, CastMethod::Flashback | CastMethod::Escape | CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Aftermath | CastMethod::Harmonize | CastMethod::Offering | CastMethod::Sneak)
                && self.play_permission.is_some())
            || (!self.cast_method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some()
                != cost.is_some_and(|spec| spec.x_units > 0 || spec.loyalty_x || spec.has_announced_x_life() || spec.announced_x_objects)
            || cost.is_some_and(|spec| {
                spec.x_min > 0 && self.announced_x.is_some_and(|x| x < u32::from(spec.x_min))
            })
            || self.kicker_paid && !cost.is_some_and(CostSpec::has_kicker)
            || self.entwine_paid && !cost.is_some_and(|spec| spec.entwine.is_some())
            || self.gift_recipient.is_some() && !cost.is_some_and(|spec| spec.gift.is_some())
            || self.mode.is_some() && !self.declared_modes.is_empty()
            || !self.addons.iter().map(|addon| addon.slot).eq(addons)
            || !objects_match
            || self
                .objects
                .iter()
                .any(|choice| !physical_sources.insert(choice.object.id))
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Additional price choices do not bind the exact object cost slots",
            ));
        }
        if let Some(pec) = cost.and_then(|spec| spec.paid_entry_copy.as_ref())
            && let Some(max) = pec.keyword.max_repetitions()
            && self.repetitions(pec.slot).is_some_and(|count| count > max)
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Offspring additional cost may be paid at most once",
            ));
        }
        if let Some(bargain_obj) = self.bargain_sacrifice {
            if !cost.is_some_and(CostSpec::has_bargain) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice requires an authored Bargain cost",
                ));
            }
            if !physical_sources.insert(bargain_obj.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice cannot reuse a permanent committed to another cost slot",
                ));
            }
        }
        if !self.casualty_paid.is_empty() {
            let mut seen_casualty = BTreeSet::new();
            for payment in &self.casualty_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.casualty
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid names an unauthored Casualty instance_id",
                    ));
                }
                if !seen_casualty.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid contains a duplicate instance_id",
                    ));
                }
                if !physical_sources.insert(payment.creature.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Casualty payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.conspire_paid.is_empty() {
            let mut seen_conspire = BTreeSet::new();
            for payment in &self.conspire_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.conspire
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid names an unauthored Conspire instance_id",
                    ));
                }
                if !seen_conspire.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid contains a duplicate instance_id",
                    ));
                }
                if payment.creatures[0].id == payment.creatures[1].id {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment requires two distinct creatures",
                    ));
                }
                if !physical_sources.insert(payment.creatures[0].id)
                    || !physical_sources.insert(payment.creatures[1].id)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.splice_paid.is_empty() {
            let mut seen_splice = BTreeSet::new();
            for payment in &self.splice_paid {
                if payment.card.trim().is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "splice_paid requires a non-empty card definition id",
                    ));
                }
                if !seen_splice.insert(payment.source.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "The same card cannot be spliced onto a spell more than once",
                    ));
                }
                for &cost_obj in &payment.cost_objects {
                    if !physical_sources.insert(cost_obj.id) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Splice cost payment cannot reuse an object already committed to a cost",
                        ));
                    }
                }
            }
        }
        let modes = self.modes();
        if self.entwine_paid {
            let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) else {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "entwine_paid requires an authored Entwine cost",
                ));
            };
            if modes != entwine.mode_ids.as_slice() {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Declared modes must match all entwine mode_ids in order when entwine is paid",
                ));
            }
        }
        if !modes.is_empty() {
            if let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) {
                if !self.entwine_paid && modes.iter().any(|mode| !entwine.mode_ids.contains(mode)) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes must belong to entwine mode_ids",
                    ));
                }
            }
            if let Some(limit) = cost.and_then(|spec| spec.cast_mode_limit.as_ref()) {
                let mut seen = BTreeSet::new();
                if modes.len() > usize::from(limit.max_modes())
                    || modes.iter().any(|mode| !seen.insert(*mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate cast_mode_limit bounds or distinctness",
                    ));
                }
            }
            if let Some(repeatable) = cost.and_then(|spec| spec.repeatable_modes.as_ref()) {
                if modes.len() > usize::from(repeatable.count)
                    || modes.iter().any(|mode| !repeatable.mode_ids.contains(mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate repeatable_modes count or allowed mode_ids",
                    ));
                }
            }
            if let Some(prices) = cost.and_then(|spec| spec.mode_mana_prices.as_ref()) {
                if modes.len() > usize::from(prices.max_modes)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= prices.mode_costs.len())
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate mode_mana_prices max_modes or mode_costs bounds",
                    ));
                }
            }
            if let Some(escalate) = cost.and_then(|spec| spec.escalate.as_ref()) {
                if modes.len() > usize::from(escalate.mode_count)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= usize::from(escalate.mode_count))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate escalate mode_count bounds",
                    ));
                }
            }
        }
        Ok(())
    }

    fn repetitions(&self, slot: np_rules_state_data::artifacts::cost::CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }

    fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }

    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        if self.bargain_sacrifice.is_none() {
            return false;
        }
        match instance_id {
            None => true,
            Some(id) => cost
                .and_then(|spec| spec.bargain.as_ref())
                .is_some_and(|bargain| bargain.instance_id == id),
        }
    }

    fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment> {
        self.conspire_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }

    fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment> {
        self.casualty_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }
}
