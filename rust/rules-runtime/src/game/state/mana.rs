//! Source attribution for ordinary native mana and its exact reversible producer.

use serde::{Deserialize, Serialize};

use super::{ManaPool, ObjectRef, Player, SeatId, StackId, State, StateError, Zone};
use crate::game::{
    artifacts::{AbilityId, ManaSpendRestriction},
    events::{self, EventId, EventKind},
    scheduler::{StackKind, Step},
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReversibleManaStamp {
    pub ability: AbilityId,
    pub turn_sequence: u64,
    pub step: Step,
    pub priority_epoch: u64,
    pub before_pool: ManaPool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub previous_activation_turn: Option<u64>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaSourceLot {
    pub source: ObjectRef,
    pub bundle: ManaPool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub production_event: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub restriction: Option<ManaSpendRestriction>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reversible: Option<ReversibleManaStamp>,
}

/// The actual portion taken from a tracked lot by a single final mana debit.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpentManaPortion {
    pub source: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub production_event: Option<EventId>,
    pub amounts: ManaPool,
}

impl State {
    /// The pool is spend authority. These rows attribute tracked units to
    /// their actual production source, rather than supply a second balance.
    pub fn mana_source_lots(&self, seat: SeatId) -> Result<&[ManaSourceLot], StateError> {
        Ok(&self.player(seat)?.mana_lots)
    }

    pub(crate) fn record_mana_lot(
        &mut self,
        seat: SeatId,
        lot: ManaSourceLot,
    ) -> Result<(), StateError> {
        if !self.recognized_incarnation(lot.source)
            || lot.bundle == ManaPool::default()
            || lot.production_event.is_some()
            || lot.restriction.is_some() && lot.reversible.is_some()
        {
            return Err(StateError::InvalidMutation(
                "mana lot has no known source or amount",
            ));
        }
        let player = self.player_mut(seat)?;
        check_total(
            player.mana,
            player.mana_lots.iter().chain(std::iter::once(&lot)),
        )?;
        player.mana_lots.push(lot);
        Ok(())
    }

    pub(crate) fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError> {
        restricted_total(self.player(seat)?)
    }

    /// The action owner determines eligible spending. This method debits the
    /// exact attributed and unrestricted amounts as one resource mutation.
    pub(crate) fn spend_mana(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
    ) -> Result<(), StateError> {
        self.spend_mana_with_snow(
            seat,
            total,
            creature_only,
            ManaPool::default(),
            ManaPool::default(),
        )
    }

    pub(crate) fn spend_mana_with_receipt(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
    ) -> Result<Vec<SpentManaPortion>, StateError> {
        self.spend_mana_with_snow_receipt(
            seat,
            total,
            creature_only,
            ManaPool::default(),
            ManaPool::default(),
        )
    }

    pub(crate) fn snow_pool(
        &self,
        seat: SeatId,
        allow_creature_only: bool,
    ) -> Result<ManaPool, StateError> {
        let (mut eligible, restricted) = self.snow_tiers(seat)?;
        if allow_creature_only {
            for (total, more) in eligible.iter_mut().zip(restricted) {
                *total = total
                    .checked_add(more)
                    .ok_or(StateError::InvalidSnapshot("Snow mana total overflow"))?;
            }
        }
        Ok(eligible)
    }

    fn snow_tiers(&self, seat: SeatId) -> Result<(ManaPool, ManaPool), StateError> {
        let mut ordinary = ManaPool::default();
        let mut restricted = ManaPool::default();
        for lot in &self.player(seat)?.mana_lots {
            if lot.snow
                && lot
                    .production_event
                    .is_some_and(|event| self.mana_production_matches(seat, lot, event, false))
            {
                let eligible = if lot.restriction.is_some() {
                    &mut restricted
                } else {
                    &mut ordinary
                };
                for (total, units) in eligible.iter_mut().zip(lot.bundle) {
                    *total = total
                        .checked_add(units)
                        .ok_or(StateError::InvalidSnapshot("Snow mana total overflow"))?;
                }
            }
        }
        Ok((ordinary, restricted))
    }

    pub(crate) fn spend_mana_with_snow(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
        snow_unrestricted: ManaPool,
        snow_creature_only: ManaPool,
    ) -> Result<(), StateError> {
        self.debit_mana(
            seat,
            total,
            creature_only,
            snow_unrestricted,
            snow_creature_only,
            false,
        )
        .map(|_| ())
    }

    pub(crate) fn spend_mana_with_snow_receipt(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
        snow_unrestricted: ManaPool,
        snow_creature_only: ManaPool,
    ) -> Result<Vec<SpentManaPortion>, StateError> {
        self.debit_mana(
            seat,
            total,
            creature_only,
            snow_unrestricted,
            snow_creature_only,
            true,
        )
    }

    fn debit_mana(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
        snow_unrestricted: ManaPool,
        snow_creature_only: ManaPool,
        collect_portions: bool,
    ) -> Result<Vec<SpentManaPortion>, StateError> {
        let player = self.player(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "mana spender is out of the game",
            ));
        }
        let restricted = restricted_total(player)?;
        let mut remaining = player.mana;
        let mut ordinary = ManaPool::default();
        let snow_required =
            snow_unrestricted != ManaPool::default() || snow_creature_only != ManaPool::default();
        let (ordinary_snow, restricted_snow) = if snow_required {
            self.snow_tiers(seat)?
        } else {
            (ManaPool::default(), ManaPool::default())
        };
        for color in 0..remaining.len() {
            let available = remaining[color];
            let scoped = restricted[color];
            let selected = creature_only[color];
            ordinary[color] =
                total[color]
                    .checked_sub(selected)
                    .ok_or(StateError::InvalidMutation(
                        "restricted spend exceeds the declared payment",
                    ))?;
            if selected > scoped || ordinary[color] > available - scoped {
                return Err(StateError::InvalidMutation(
                    "payment exceeds its eligible mana tier",
                ));
            }
            if snow_unrestricted[color] > ordinary[color]
                || snow_creature_only[color] > selected
                || snow_unrestricted[color] > ordinary_snow[color]
                || snow_creature_only[color] > restricted_snow[color]
            {
                return Err(StateError::InvalidMutation(
                    "payment exceeds its authenticated Snow units",
                ));
            }
            remaining[color] -= total[color];
        }
        let player = self.player_mut(seat)?;
        let mut portions = if collect_portions {
            vec![ManaPool::default(); player.mana_lots.len()]
        } else {
            Vec::new()
        };
        if snow_required {
            trim_lots(
                &mut player.mana_lots,
                &mut portions,
                snow_unrestricted,
                None,
                true,
            );
            trim_lots(
                &mut player.mana_lots,
                &mut portions,
                snow_creature_only,
                Some(ManaSpendRestriction::CreatureSpellOnly),
                true,
            );
        }
        trim_lots(
            &mut player.mana_lots,
            &mut portions,
            std::array::from_fn(|color| ordinary[color] - snow_unrestricted[color]),
            None,
            false,
        );
        trim_lots(
            &mut player.mana_lots,
            &mut portions,
            std::array::from_fn(|color| creature_only[color] - snow_creature_only[color]),
            Some(ManaSpendRestriction::CreatureSpellOnly),
            false,
        );
        let receipt = player
            .mana_lots
            .iter()
            .zip(portions)
            .filter(|(_, amounts)| *amounts != ManaPool::default())
            .map(|(lot, amounts)| SpentManaPortion {
                source: lot.source,
                production_event: lot.production_event,
                amounts,
            })
            .collect();
        player
            .mana_lots
            .retain(|lot| lot.bundle != ManaPool::default());
        player.mana = remaining;
        Ok(receipt)
    }

    /// Commit a prepared mana production batch with at most one paid tap.
    /// Events validates the provider program and routes causal tap/production.
    pub(crate) fn commit_mana_production(
        &mut self,
        seat: SeatId,
        paid_tap: Option<ObjectRef>,
        additions: &[ManaSourceLot],
    ) -> Result<(), StateError> {
        let player = self.player(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "mana recipient is out of the game",
            ));
        }
        if let Some(source) = paid_tap {
            let card = self.object(source)?;
            if card.zone != Zone::Battlefield
                || card.controller != seat
                || card.phased_out
                || card.tapped
            {
                return Err(StateError::InvalidMutation(
                    "mana cost needs an untapped controlled source",
                ));
            }
        }
        for lot in additions {
            let provider = self.object(lot.source)?;
            if provider.zone != Zone::Battlefield || provider.phased_out {
                return Err(StateError::InvalidMutation(
                    "mana production lacks a live exact provider",
                ));
            }
            if let Some(stamp) = &lot.reversible {
                if additions.len() != 1
                    || paid_tap != Some(lot.source)
                    || stamp.before_pool != player.mana
                    || stamp.previous_activation_turn != provider.last_activation_turn
                    || stamp.turn_sequence != self.turn_sequence()
                    || stamp.step != self.scheduler.turn.step
                    || stamp.priority_epoch != self.scheduler.priority_epoch
                    || lot.restriction.is_some()
                {
                    return Err(StateError::InvalidMutation(
                        "production cannot carry this reversible grant",
                    ));
                }
            }
        }
        let balance = mana_after_production(player.mana, additions)?;
        if let Some(source) = paid_tap {
            self.set_tapped(source, true)?;
        }
        self.deposit_mana_lots(seat, balance, additions);
        Ok(())
    }

    /// Deposits from the exact pre-cost provider when its paid sacrifice has
    /// already changed its incarnation. Events owns the one producing action.
    pub(crate) fn commit_departed_mana_production(
        &mut self,
        seat: SeatId,
        additions: &[ManaSourceLot],
        source: ObjectRef,
        departure_event: crate::game::events::EventId,
    ) -> Result<(), StateError> {
        use crate::game::events::{DepartureCause, PaidDepartureKind, departure};
        let player = self.player(seat)?;
        let [lot] = additions else {
            return Err(StateError::InvalidMutation(
                "departed mana production requires its exact source lot",
            ));
        };
        let paid = departure(self, source).ok_or(StateError::InvalidMutation(
            "departed mana source has no paid departure",
        ))?;
        if !player.in_game
            || lot.source != source
            || lot.reversible.is_some()
            || paid.event != departure_event
            || paid.before.origin != Zone::Battlefield
            || paid.before.controller != seat
            || paid.destination == Zone::Battlefield
            || !matches!(paid.cause, DepartureCause::PaidCost {payer, operation:PaidDepartureKind::Sacrifice, ..} if payer == seat)
            || self.object(paid.arrival)?.zone != paid.destination
        {
            return Err(StateError::InvalidMutation(
                "departed mana production does not match its paid sacrifice",
            ));
        }
        let balance = mana_after_production(player.mana, additions)?;
        self.deposit_mana_lots(seat, balance, additions);
        Ok(())
    }

    /// An already resolving triggered instruction can retain its exact former source.
    pub(crate) fn commit_effect_mana_production(
        &mut self,
        seat: SeatId,
        stack: StackId,
        lot: ManaSourceLot,
    ) -> Result<(), StateError> {
        let player = self.player(seat)?;
        if !player.in_game
            || lot.production_event.is_some()
            || lot.reversible.is_some()
            || lot.restriction.is_some()
            || !self.recognized_incarnation(lot.source)
            || !crate::game::scheduler::stack(self)
                .last()
                .is_some_and(|entry| {
                    entry.id == stack
                        && entry.object.kind == StackKind::TriggeredAbility
                        && entry.object.controller == seat
                        && entry.object.source == Some(lot.source)
                })
        {
            return Err(StateError::InvalidMutation(
                "mana effect lacks its exact resolving trigger and source",
            ));
        }
        let additions = [lot];
        let balance = mana_after_production(player.mana, &additions)?;
        self.deposit_mana_lots(seat, balance, &additions);
        Ok(())
    }

    pub(crate) fn bind_mana_production_events(
        &mut self,
        seat: SeatId,
        first_new_lot: usize,
        events: &[EventId],
    ) -> Result<(), StateError> {
        let lots = self.mana_source_lots(seat)?;
        let tail = lots
            .get(first_new_lot..)
            .ok_or(StateError::InvalidMutation(
                "invalid first committed mana lot",
            ))?;
        if tail.len() != events.len()
            || events.windows(2).any(|pair| pair[0] >= pair[1])
            || lots[..first_new_lot]
                .iter()
                .any(|lot| lot.production_event.is_some_and(|id| events.contains(&id)))
            || tail.iter().zip(events).any(|(lot, event)| {
                lot.production_event.is_some()
                    || !self.mana_production_matches(seat, lot, *event, true)
            })
        {
            return Err(StateError::InvalidMutation(
                "mana production events do not match their new exact lots",
            ));
        }
        for (lot, event) in self.player_mut(seat)?.mana_lots[first_new_lot..]
            .iter_mut()
            .zip(events)
        {
            lot.production_event = Some(*event);
        }
        Ok(())
    }

    fn mana_production_matches(
        &self,
        seat: SeatId,
        lot: &ManaSourceLot,
        id: EventId,
        full: bool,
    ) -> bool {
        let Some(event) = events::event_at(self, id) else {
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

    fn deposit_mana_lots(&mut self, seat: SeatId, balance: ManaPool, additions: &[ManaSourceLot]) {
        let player = self.player_mut(seat).expect("preflighted mana recipient");
        player.mana = balance;
        if !additions.iter().any(|lot| lot.reversible.is_some()) {
            for lot in &mut player.mana_lots {
                lot.reversible = None;
            }
        }
        player.mana_lots.extend_from_slice(additions);
    }

    pub(crate) fn mark_permanent_activation(
        &mut self,
        source: ObjectRef,
    ) -> Result<(), StateError> {
        let turn = self.turn_sequence();
        let card = self.object_mut(source)?;
        if card.zone != Zone::Battlefield {
            return Err(StateError::WrongZone(card.zone));
        }
        card.last_activation_turn = Some(turn);
        Ok(())
    }

    /// Reverse only the last unspent ordinary mana activation in its exact
    /// checked window. The actions owner validates grant/ability/timing.
    pub(crate) fn undo_reversible_mana(
        &mut self,
        seat: SeatId,
        source: ObjectRef,
        expected: &ReversibleManaStamp,
    ) -> Result<ManaPool, StateError> {
        let player = self.player(seat)?;
        let lot = player.mana_lots.last().ok_or(StateError::InvalidMutation(
            "no latest reversible mana activation",
        ))?;
        if lot.source != source
            || lot.restriction.is_some()
            || lot.reversible.as_ref() != Some(expected)
            || self.turn_sequence() != expected.turn_sequence
            || self.scheduler.turn.step != expected.step
            || self.scheduler.priority_epoch != expected.priority_epoch
            || player
                .mana
                .iter()
                .zip(lot.bundle)
                .zip(expected.before_pool)
                .any(|((&current, produced), before)| current.checked_sub(produced) != Some(before))
        {
            return Err(StateError::InvalidMutation(
                "reversible mana receipt no longer matches current resources",
            ));
        }
        let card = self.object(source)?;
        if card.zone != Zone::Battlefield
            || card.controller != seat
            || !card.tapped
            || card.phased_out
            || card.last_activation_turn != Some(expected.turn_sequence)
        {
            return Err(StateError::InvalidMutation(
                "reversible mana source is no longer eligible",
            ));
        }
        let bundle = lot.bundle;
        self.set_tapped(source, false)?;
        let player = self.player_mut(seat)?;
        player.mana_lots.pop();
        player.mana = expected.before_pool;
        let card = self
            .object_mut(source)
            .expect("verified mana source remains in state");
        card.last_activation_turn = expected.previous_activation_turn;
        Ok(bundle)
    }

    pub(crate) fn clear_mana_reversibility(&mut self, seat: SeatId) -> Result<(), StateError> {
        for lot in &mut self.player_mut(seat)?.mana_lots {
            lot.reversible = None;
        }
        Ok(())
    }

    pub(super) fn validate_mana_lots(&self, catalog: &super::Catalog) -> Result<(), StateError> {
        for player in &self.players {
            check_total(player.mana, &player.mana_lots)?;
            let mut used = std::collections::BTreeSet::new();
            for lot in &player.mana_lots {
                if !self.recognized_incarnation(lot.source) || lot.bundle == ManaPool::default() {
                    return Err(StateError::InvalidSnapshot(
                        "invalid mana production source",
                    ));
                }
                if lot.snow && catalog.schema_version() < 5 {
                    return Err(StateError::Unsupported(
                        "Snow mana provenance requires its V5 provider contract",
                    ));
                }
                if lot.production_event.is_some_and(|event| {
                    catalog.schema_version() < 6
                        || !used.insert(event)
                        || !self.mana_production_matches(player.id, lot, event, false)
                }) || (catalog.schema_version() >= 6
                    && lot.snow
                    && lot.production_event.is_none())
                {
                    return Err(StateError::InvalidSnapshot(
                        "mana lot lacks its exact committed emission",
                    ));
                }
                if lot.reversible.as_ref().is_some_and(|receipt| {
                    receipt.ability.is_empty()
                        || receipt.turn_sequence > self.turn_sequence()
                        || lot.restriction.is_some()
                }) {
                    return Err(StateError::InvalidSnapshot(
                        "invalid reversible mana receipt",
                    ));
                }
            }
        }
        Ok(())
    }
}

fn mana_after_production(
    mut balance: ManaPool,
    additions: &[ManaSourceLot],
) -> Result<ManaPool, StateError> {
    for lot in additions {
        if lot.bundle == ManaPool::default() || lot.production_event.is_some() {
            return Err(StateError::InvalidMutation(
                "mana production requires a new nonzero unbound lot",
            ));
        }
        for (amount, produced) in balance.iter_mut().zip(lot.bundle) {
            *amount = amount
                .checked_add(produced)
                .ok_or(StateError::Limit("mana pool"))?;
        }
    }
    Ok(balance)
}

/// Remove source attribution from the exact eligible tier in production order.
/// Unattributed ordinary mana has no lot to trim.
fn trim_lots(
    lots: &mut [ManaSourceLot],
    portions: &mut [ManaPool],
    mut spent: ManaPool,
    restriction: Option<ManaSpendRestriction>,
    snow: bool,
) {
    for (index, lot) in lots.iter_mut().enumerate().filter(|(_, lot)| {
        lot.restriction == restriction && (!snow || (lot.snow && lot.production_event.is_some()))
    }) {
        let mut taken = ManaPool::default();
        for ((amount, remaining), units) in lot.bundle.iter_mut().zip(&mut spent).zip(&mut taken) {
            *units = (*amount).min(*remaining);
            *amount -= *units;
            *remaining -= *units;
        }
        if taken != ManaPool::default() {
            lot.reversible = None;
            if let Some(portion) = portions.get_mut(index) {
                for (paid, more) in portion.iter_mut().zip(taken) {
                    *paid += more;
                }
            }
        }
    }
}

fn restricted_total(player: &Player) -> Result<ManaPool, StateError> {
    let mut restricted = ManaPool::default();
    for lot in &player.mana_lots {
        if lot.restriction.is_some() {
            for (amount, tracked) in restricted.iter_mut().zip(lot.bundle) {
                *amount = amount
                    .checked_add(tracked)
                    .ok_or(StateError::InvalidSnapshot(
                        "restricted mana total overflow",
                    ))?;
            }
        }
    }
    if restricted
        .iter()
        .zip(player.mana)
        .any(|(&restricted, balance)| restricted > balance)
    {
        return Err(StateError::InvalidSnapshot(
            "restricted mana exceeds the pool",
        ));
    }
    Ok(restricted)
}

fn check_total<'a>(
    pool: ManaPool,
    lots: impl IntoIterator<Item = &'a ManaSourceLot>,
) -> Result<(), StateError> {
    let mut remaining = pool;
    for lot in lots {
        for (left, amount) in remaining.iter_mut().zip(lot.bundle) {
            *left = left.checked_sub(amount).ok_or(StateError::InvalidSnapshot(
                "mana attribution exceeds the resource pool",
            ))?;
        }
    }
    Ok(())
}
