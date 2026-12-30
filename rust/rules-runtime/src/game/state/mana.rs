//! Source attribution for ordinary native mana and its exact reversible producer.

use serde::{Deserialize, Serialize};

use super::{ManaPool, ObjectRef, Player, SeatId, State, StateError, Zone};
use crate::game::{artifacts::AbilityId, scheduler::Step};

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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reversible: Option<ReversibleManaStamp>,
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
        if !self.recognized_incarnation(lot.source) || lot.bundle == ManaPool::default() {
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
        let player = self.player_mut(seat)?;
        player.mana_lots.pop();
        player.mana = expected.before_pool;
        let card = self
            .object_mut(source)
            .expect("verified mana source remains in state");
        card.tapped = false;
        card.last_activation_turn = expected.previous_activation_turn;
        Ok(bundle)
    }

    pub(crate) fn clear_mana_reversibility(&mut self, seat: SeatId) -> Result<(), StateError> {
        for lot in &mut self.player_mut(seat)?.mana_lots {
            lot.reversible = None;
        }
        Ok(())
    }

    pub(super) fn validate_mana_lots(&self) -> Result<(), StateError> {
        for player in &self.players {
            check_total(player.mana, &player.mana_lots)?;
            for lot in &player.mana_lots {
                if !self.recognized_incarnation(lot.source) || lot.bundle == ManaPool::default() {
                    return Err(StateError::InvalidSnapshot(
                        "invalid mana production source",
                    ));
                }
                if lot.reversible.as_ref().is_some_and(|receipt| {
                    receipt.ability.is_empty() || receipt.turn_sequence > self.turn_sequence()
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

/// Retire attribution for ordinary unrestricted units in production order.
/// Restricted allocations are a separate typed contract and cannot use this
/// path until the payment planner consumes exact source units.
pub(super) fn trim_lots(player: &mut Player, next: ManaPool) {
    if player.mana_lots.is_empty() {
        return;
    }
    let mut spent = std::array::from_fn::<_, 6, _>(|i| player.mana[i].saturating_sub(next[i]));
    for lot in &mut player.mana_lots {
        let mut consumed = false;
        for (amount, remaining) in lot.bundle.iter_mut().zip(&mut spent) {
            let units = (*amount).min(*remaining);
            *amount -= units;
            *remaining -= units;
            consumed |= units > 0;
        }
        if consumed {
            lot.reversible = None;
        }
    }
    player
        .mana_lots
        .retain(|row| row.bundle != ManaPool::default());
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
