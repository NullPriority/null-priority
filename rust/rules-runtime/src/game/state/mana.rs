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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaRetention {
    EndOfCombat,
    EndOfTurn,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ManaClearBoundary {
    StepEnd,
    EndOfCombat,
    Cleanup,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub retain_until: Option<ManaRetention>,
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

/// Breakdown of attributed restricted mana by spend restriction tier.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictedManaTiers {
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub creature_only: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub nonartifact_prohibited: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub spell_types_any: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub any_of: ManaPool,
}

fn is_empty_mana_pool(pool: &ManaPool) -> bool {
    *pool == ManaPool::default()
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

    /// Only lots usable for the announced purpose may pay. Keep snow
    /// attribution on that same subset, never on its disallowed complement.
    pub(crate) fn eligible_restricted_mana(
        &self,
        seat: SeatId,
        permits: &dyn Fn(&ManaSpendRestriction) -> bool,
    ) -> Result<(ManaPool, ManaPool), StateError> {
        let mut available = ManaPool::default();
        let mut snow = ManaPool::default();
        for lot in self.mana_source_lots(seat)? {
            if !lot.restriction.as_ref().is_some_and(permits) {
                continue;
            }
            available = checked_add_mana_pool(available, lot.bundle,
                StateError::InvalidSnapshot("eligible restricted mana overflow"))?;
            if lot.snow && lot.production_event.is_some_and(|event|
                self.mana_production_matches(seat, lot, event, false))
            {
                snow = checked_add_mana_pool(snow, lot.bundle,
                    StateError::InvalidSnapshot("eligible restricted snow mana overflow"))?;
            }
        }
        Ok((available, snow))
    }

    pub(crate) fn restricted_mana_tiers(
        &self,
        seat: SeatId,
    ) -> Result<RestrictedManaTiers, StateError> {
        restricted_tiers(self.player(seat)?)
    }

    pub(crate) fn nonartifact_prohibited_mana_pool(
        &self,
        seat: SeatId,
    ) -> Result<ManaPool, StateError> {
        Ok(self.restricted_mana_tiers(seat)?.nonartifact_prohibited)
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
            eligible = checked_add_mana_pool(
                eligible,
                restricted,
                StateError::InvalidSnapshot("Snow mana total overflow"),
            )?;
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
                *eligible = checked_add_mana_pool(
                    *eligible,
                    lot.bundle,
                    StateError::InvalidSnapshot("Snow mana total overflow"),
                )?;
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
            &|_| true,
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
            &|_| true,
        )
    }

    pub(crate) fn debit_mana(
        &mut self,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
        snow_unrestricted: ManaPool,
        snow_creature_only: ManaPool,
        collect_portions: bool,
        permits: &dyn Fn(&ManaSpendRestriction) -> bool,
    ) -> Result<Vec<SpentManaPortion>, StateError> {
        let player = self.require_live_seat(seat, "mana spender is out of the game")?;
        let restricted = restricted_total(player)?;
        let mut remaining = player.mana;
        let mut ordinary = ManaPool::default();
        let snow_required =
            snow_unrestricted != ManaPool::default() || snow_creature_only != ManaPool::default();
        let (eligible, restricted_snow) = if creature_only != ManaPool::default() {
            self.eligible_restricted_mana(seat, permits)?
        } else {
            (ManaPool::default(), ManaPool::default())
        };
        let ordinary_snow = if snow_required {
            self.snow_tiers(seat)?.0
        } else {
            ManaPool::default()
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
            if selected > eligible[color] || ordinary[color] > available - scoped {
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
                false,
                true,
                permits,
            );
            trim_lots(
                &mut player.mana_lots,
                &mut portions,
                snow_creature_only,
                true,
                true,
                permits,
            );
        }
        trim_lots(
            &mut player.mana_lots,
            &mut portions,
            std::array::from_fn(|color| ordinary[color] - snow_unrestricted[color]),
            false,
            false,
            permits,
        );
        trim_lots(
            &mut player.mana_lots,
            &mut portions,
            std::array::from_fn(|color| creature_only[color] - snow_creature_only[color]),
            true,
            false,
            permits,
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
        let player = self.require_live_seat(seat, "mana recipient is out of the game")?;
        if let Some(source) = paid_tap {
            let card = self.require_present_permanent(
                source,
                "mana cost needs an untapped controlled source",
            )?;
            if card.controller != seat || card.tapped {
                return Err(StateError::InvalidMutation(
                    "mana cost needs an untapped controlled source",
                ));
            }
        }
        for lot in additions {
            let provider = self.require_present_permanent(
                lot.source,
                "mana production lacks a live exact provider",
            )?;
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
            || !matches!(
                paid.cause,
                DepartureCause::PaidCost { payer, operation: PaidDepartureKind::Sacrifice, .. }
                    | DepartureCause::SelectedPaidCost { payer, operation: PaidDepartureKind::Sacrifice, .. }
                    if payer == seat
            )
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
        let produced = events::mana_bundle_before(self, id, None, produced);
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
        self.require_battlefield_object(source)?;
        self.object_mut(source)
            .expect("checked battlefield object")
            .last_activation_turn = Some(turn);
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
        let card = self.require_present_permanent(
            source,
            "reversible mana source is no longer eligible",
        )?;
        if card.controller != seat
            || !card.tapped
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

    /// An explicit instruction to lose unspent mana removes every lot.
    pub(crate) fn empty_mana_pool(&mut self, seat: SeatId) -> Result<(), StateError> {
        let player = self.player_mut(seat)?;
        player.mana = ManaPool::default();
        player.mana_lots.clear();
        Ok(())
    }

    /// Clears unretained mana for every player at a turn boundary while keeping
    /// lots whose `retain_until` window outlives `boundary` (CR 106.4 / CR 514.2).
    /// Recomputes `player.mana` strictly from surviving lots so pool and
    /// attribution stay in sync.
    pub(crate) fn clear_mana_at_boundary(
        &mut self,
        boundary: ManaClearBoundary,
        retained_colors: impl Fn(SeatId) -> [bool; 6],
    ) -> Result<(), StateError> {
        for player in &mut self.players {
            clear_mana_lots_with_rules(
                &mut player.mana, &mut player.mana_lots, boundary, retained_colors(player.id),
            )?;
        }
        Ok(())
    }

    /// Compute the otherwise-lost balance, including unattributed ordinary mana.
    pub(crate) fn mana_would_empty(
        &self, seat: SeatId, boundary: ManaClearBoundary, keep: [bool; 6],
    ) -> Result<bool, StateError> {
        let player = self.player(seat)?;
        let mut remaining = player.mana;
        for lot in player.mana_lots.iter().filter(|lot| lot_retained_at(lot, boundary)) {
            for (left, retained) in remaining.iter_mut().zip(lot.bundle) {
                *left = left.checked_sub(retained).ok_or(StateError::InvalidSnapshot("mana retention exceeds the pool"))?;
            }
        }
        Ok(remaining.into_iter().zip(keep).any(|(amount, keep)| amount > 0 && !keep))
    }

    /// Preserve the color-independent attributes and production identity of every lot.
    pub(crate) fn convert_mana_loss(
        &mut self, seat: SeatId, boundary: ManaClearBoundary, keep: [bool; 6],
        color: crate::game::artifacts::ManaColor,
    ) -> Result<Vec<ManaConversionLot>, StateError> {
        let player = self.player_mut(seat)?;
        let mut ambient = unattributed_mana(player.mana, &player.mana_lots)?;
        let mut lots = player.mana_lots.clone();
        let mut converted = Vec::new();
        recolor_mana(&mut ambient, keep, color)?;
        let mut balance = ambient;
        for lot in &mut lots {
            lot.reversible = None;
            if !lot_retained_at(lot, boundary) {
                lot.retain_until = None;
                let before = lot.bundle;
                recolor_mana(&mut lot.bundle, keep, color)?;
                if before != lot.bundle && let Some(production) = lot.production_event {
                    converted.push(ManaConversionLot { production, before, after: lot.bundle });
                }
            }
            balance = checked_add_mana_pool(balance, lot.bundle, StateError::Limit("converted mana pool"))?;
        }
        player.mana = balance;
        player.mana_lots = lots;
        Ok(converted)
    }

    pub(super) fn validate_mana_lots(&self, catalog: &super::Catalog) -> Result<(), StateError> {
        for event in events::journal(self) {
            if let EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::ManaRecolored {
                seat, source, ability, color, ..
            }) = &event.kind {
                let owner = catalog.card_for_ability(ability);
                if catalog.schema_version() != 6 || self.player(*seat).is_err()
                    || !self.recognized_incarnation(*source)
                    || crate::game::effects::static_payment::controller_at_payment(
                        self, event.id, *source,
                    ) != Some(*seat)
                    || owner.is_none_or(|card| self.retained_object_definition(source.id) != Some(card.id.as_str()))
                    || !catalog.ability(ability).is_some_and(|registered| matches!(registered.kind,
                        crate::game::artifacts::AbilityKind::ConvertControllerManaLoss { color: expected }
                        if expected == *color))
                {
                    return Err(StateError::InvalidSnapshot("mana conversion lacks its static authority"));
                }
            }
        }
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
                if lot.retain_until.is_some() && catalog.schema_version() < 6 {
                    return Err(StateError::Unsupported(
                        "mana retention requires the V6 contract",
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

pub(super) fn checked_add_mana_pool(
    mut base: ManaPool,
    delta: ManaPool,
    error: StateError,
) -> Result<ManaPool, StateError> {
    for (amount, more) in base.iter_mut().zip(delta) {
        *amount = amount.checked_add(more).ok_or_else(|| error.clone())?;
    }
    Ok(base)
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
        balance = checked_add_mana_pool(balance, lot.bundle, StateError::Limit("mana pool"))?;
    }
    Ok(balance)
}

/// Remove source attribution from the exact eligible tier in production order.
/// Unattributed ordinary mana has no lot to trim.
fn trim_lots(
    lots: &mut [ManaSourceLot],
    portions: &mut [ManaPool],
    mut spent: ManaPool,
    restricted: bool,
    snow: bool,
    permits: &dyn Fn(&ManaSpendRestriction) -> bool,
) {
    for (index, lot) in lots.iter_mut().enumerate().filter(|(_, lot)| {
        lot.restriction.is_some() == restricted
            && lot.restriction.as_ref().is_none_or(permits)
            && (!snow || (lot.snow && lot.production_event.is_some()))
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

fn restricted_tiers(player: &Player) -> Result<RestrictedManaTiers, StateError> {
    let mut tiers = RestrictedManaTiers::default();
    for lot in &player.mana_lots {
        let bucket = match lot.restriction {
            Some(ManaSpendRestriction::CreatureSpellOnly) => &mut tiers.creature_only,
            Some(ManaSpendRestriction::NonartifactSpellProhibited) => {
                &mut tiers.nonartifact_prohibited
            }
            Some(ManaSpendRestriction::SpellTypesAny(_)) => &mut tiers.spell_types_any,
            Some(
                ManaSpendRestriction::AbilityAny | ManaSpendRestriction::NoncastPayment
                | ManaSpendRestriction::AbilityTypesAny(_)
                | ManaSpendRestriction::BattlefieldAbilityTypesAny(_)
                | ManaSpendRestriction::KickedSpellOnly
                | ManaSpendRestriction::SpellSubtypesAny(_)
                | ManaSpendRestriction::PlaneswalkerSpellSubtypesAny(_)
                | ManaSpendRestriction::CreatureCastRider(_)
                | ManaSpendRestriction::CreatureSpellSubtype(_)
                | ManaSpendRestriction::AbilitySubtypesAny(_)
                | ManaSpendRestriction::ChosenMonocoloredSpell
                | ManaSpendRestriction::ChosenCreatureType(_)
                | ManaSpendRestriction::BoundCreatureType { .. }
                | ManaSpendRestriction::LegendarySpellUncounterable
                | ManaSpendRestriction::InstantOrSorceryUncounterable
                | ManaSpendRestriction::FaceUpPermanent
                | ManaSpendRestriction::FaceDownCastOrCreatureFaceUp
                | ManaSpendRestriction::EquipmentSpellOrEquip
                | ManaSpendRestriction::ColorlessEldraziSpellOrAbility
                | ManaSpendRestriction::SpellManaValueAtLeastFiveOrPrintedX
                | ManaSpendRestriction::CreatureSpellManaValueAtLeastFourOrPrintedX
                | ManaSpendRestriction::OwnCommanderSpell
                | ManaSpendRestriction::MonocoloredSpellOfColor(_)
                | ManaSpendRestriction::SpellTypesNone(_)
                | ManaSpendRestriction::LegendarySpell
                | ManaSpendRestriction::ColorlessSpell
                | ManaSpendRestriction::MulticoloredSpell
                | ManaSpendRestriction::DevoidSpell
                | ManaSpendRestriction::SpellFromZone(_)
                | ManaSpendRestriction::SpellNotFromHand
                | ManaSpendRestriction::SpellOwnedByAnother
                | ManaSpendRestriction::ProhibitSpellFromHand
                | ManaSpendRestriction::AnyOf(_),
            ) => &mut tiers.any_of,
            None => continue,
        };
        *bucket = checked_add_mana_pool(
            *bucket,
            lot.bundle,
            StateError::InvalidSnapshot("restricted mana total overflow"),
        )?;
    }
    let total = checked_add_mana_pool(
        tiers.creature_only,
        tiers.nonartifact_prohibited,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    let total = checked_add_mana_pool(
        total,
        tiers.spell_types_any,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    let total = checked_add_mana_pool(
        total,
        tiers.any_of,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    if total
        .iter()
        .zip(player.mana)
        .any(|(&restricted, balance)| restricted > balance)
    {
        return Err(StateError::InvalidSnapshot(
            "restricted mana exceeds the pool",
        ));
    }
    Ok(tiers)
}

fn restricted_total(player: &Player) -> Result<ManaPool, StateError> {
    let tiers = restricted_tiers(player)?;
    let total = checked_add_mana_pool(
        tiers.creature_only,
        tiers.nonartifact_prohibited,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    let total = checked_add_mana_pool(
        total,
        tiers.spell_types_any,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    checked_add_mana_pool(
        total,
        tiers.any_of,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )
}

fn lot_retained_at(lot: &ManaSourceLot, boundary: ManaClearBoundary) -> bool {
    match (lot.retain_until, boundary) {
        (
            Some(ManaRetention::EndOfTurn),
            ManaClearBoundary::StepEnd | ManaClearBoundary::EndOfCombat,
        ) => true,
        (Some(ManaRetention::EndOfCombat), ManaClearBoundary::StepEnd) => true,
        _ => false,
    }
}

fn clear_mana_lots_with_rules(
    mana: &mut ManaPool,
    mana_lots: &mut Vec<ManaSourceLot>,
    boundary: ManaClearBoundary,
    keep: [bool; 6],
) -> Result<(), StateError> {
    if !keep.iter().any(|&retain| retain) {
        return clear_mana_lots_at_boundary(mana, mana_lots, boundary);
    }
    check_total(*mana, mana_lots.iter())?;
    let mut retained = [0_u32; 6];
    for lot in mana_lots.iter_mut() {
        lot.reversible = None;
        if lot_retained_at(lot, boundary) {
            retained = checked_add_mana_pool(
                retained, lot.bundle, StateError::InvalidSnapshot("retained mana total overflow"),
            )?;
        } else {
            // A static rule can preserve mana past its own retention window.
            lot.retain_until = None;
            for (amount, retain) in lot.bundle.iter_mut().zip(keep) {
                if !retain {
                    *amount = 0;
                }
            }
        }
    }
    mana_lots.retain(|lot| lot.bundle != [0; 6]);
    // Some ordinary mana carries no attribution. Preserve its actual balance
    // for retained colors, without adding attributed lots a second time.
    for (i, retain) in keep.into_iter().enumerate() {
        if !retain {
            mana[i] = retained[i];
        }
    }
    Ok(())
}

fn clear_mana_lots_at_boundary(
    mana: &mut ManaPool,
    mana_lots: &mut Vec<ManaSourceLot>,
    boundary: ManaClearBoundary,
) -> Result<(), StateError> {
    let mut retained_pool = ManaPool::default();
    for lot in mana_lots
        .iter()
        .filter(|lot| lot_retained_at(lot, boundary))
    {
        retained_pool = checked_add_mana_pool(
            retained_pool,
            lot.bundle,
            StateError::InvalidSnapshot("retained mana total overflow"),
        )?;
    }
    mana_lots.retain(|lot| lot_retained_at(lot, boundary));
    for lot in mana_lots.iter_mut() {
        lot.reversible = None;
    }
    *mana = retained_pool;
    Ok(())
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaConversionLot {
    pub production: EventId,
    pub before: ManaPool,
    pub after: ManaPool,
}

fn recolor_mana(
    bundle: &mut ManaPool, keep: [bool; 6], color: crate::game::artifacts::ManaColor,
) -> Result<(), StateError> {
    let mut moved = 0u32;
    for (value, keep) in bundle.iter_mut().zip(keep) {
        if !keep {
            moved = moved.checked_add(std::mem::take(value)).ok_or(StateError::Limit("converted mana pool"))?;
        }
    }
    let output = &mut bundle[color.index()];
    *output = output.checked_add(moved).ok_or(StateError::Limit("converted mana pool"))?;
    Ok(())
}

fn check_total<'a>(
    pool: ManaPool, lots: impl IntoIterator<Item = &'a ManaSourceLot>,
) -> Result<(), StateError> {
    unattributed_mana(pool, lots).map(|_| ())
}

fn unattributed_mana<'a>(
    pool: ManaPool, lots: impl IntoIterator<Item = &'a ManaSourceLot>,
) -> Result<ManaPool, StateError> {
    let mut remaining = pool;
    for lot in lots {
        for (left, amount) in remaining.iter_mut().zip(lot.bundle) {
            *left = left.checked_sub(amount).ok_or(StateError::InvalidSnapshot(
                "mana attribution exceeds the resource pool",
            ))?;
        }
    }
    Ok(remaining)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mana_conversion_changes_only_the_balance_that_would_expire() {
        use crate::game::{artifacts::ManaColor, state::GameConfig};
        let seat = SeatId(0);
        let mut state = State::empty("retention-boundary".into(), 1, seat, GameConfig::default(),
            [("A".into(), 40), ("B".into(), 40)]).unwrap();
        let mut timed = test_lot(1, [0, 2, 0, 0, 0, 0], Some(ManaRetention::EndOfCombat));
        timed.restriction = Some(ManaSpendRestriction::CreatureSpellOnly);
        let ordinary = test_lot(2, [0, 0, 0, 0, 3, 0], None);
        let player = state.player_mut(seat).unwrap();
        player.mana = [0, 2, 0, 1, 3, 0];
        player.mana_lots = vec![timed, ordinary];
        let keep_red = [false, false, false, true, false, false];
        state.convert_mana_loss(seat, ManaClearBoundary::StepEnd, keep_red, ManaColor::Colorless).unwrap();
        let player = state.player(seat).unwrap();
        assert_eq!(player.mana, [0, 2, 0, 1, 0, 3]);
        assert_eq!(player.mana_lots[0].retain_until, Some(ManaRetention::EndOfCombat));
        state.convert_mana_loss(seat, ManaClearBoundary::EndOfCombat, keep_red, ManaColor::Colorless).unwrap();
        let player = state.player(seat).unwrap();
        assert_eq!(player.mana, [0, 0, 0, 1, 0, 5]);
        assert_eq!(player.mana_lots[0].retain_until, None);
        assert_eq!(player.mana_lots[0].restriction, Some(ManaSpendRestriction::CreatureSpellOnly));
        state.clear_mana_at_boundary(ManaClearBoundary::Cleanup, |_| [false; 6]).unwrap();
        assert_eq!(state.player(seat).unwrap().mana, [0; 6]);
        assert!(state.player(seat).unwrap().mana_lots.is_empty());
    }

    #[test]
    fn restricted_mana_tiers_default_and_skip_empty_nonartifact_prohibited() {
        let empty = RestrictedManaTiers::default();
        let json = serde_json::to_string(&empty).expect("serialize empty tiers");
        assert_eq!(json, "{}");

        let from_legacy: RestrictedManaTiers =
            serde_json::from_str("{}").expect("deserialize legacy empty tiers");
        assert_eq!(from_legacy, empty);
        assert_eq!(from_legacy.nonartifact_prohibited, ManaPool::default());

        let populated = RestrictedManaTiers {
            creature_only: [0, 0, 0, 0, 1, 0],
            nonartifact_prohibited: [0, 0, 0, 0, 0, 2],
            spell_types_any: [0; 6],
            any_of: [0; 6],
        };
        let populated_json =
            serde_json::to_string(&populated).expect("serialize populated tiers");
        assert!(populated_json.contains("nonartifact_prohibited"));
        let round_trip: RestrictedManaTiers =
            serde_json::from_str(&populated_json).expect("deserialize populated tiers");
        assert_eq!(round_trip, populated);
    }

    fn test_lot(id: u64, bundle: ManaPool, retain_until: Option<ManaRetention>) -> ManaSourceLot {
        ManaSourceLot {
            source: ObjectRef {
                id: super::super::ObjectId(id),
                incarnation: 0,
            },
            bundle,
            snow: false,
            production_event: None,
            restriction: None,
            reversible: None,
            retain_until,
        }
    }

    #[test]
    fn mana_source_lot_retain_until_is_v6_backward_compatible() {
        let unretained = test_lot(1, [0, 0, 0, 1, 0, 0], None);
        let json = serde_json::to_string(&unretained).expect("serialize unretained lot");
        assert!(!json.contains("retain_until"));

        let legacy: ManaSourceLot =
            serde_json::from_str(&json).expect("deserialize legacy lot without retain_until");
        assert_eq!(legacy.retain_until, None);

        for retention in [ManaRetention::EndOfCombat, ManaRetention::EndOfTurn] {
            let lot = test_lot(2, [0, 0, 0, 2, 0, 0], Some(retention));
            let encoded = serde_json::to_string(&lot).expect("serialize retained lot");
            assert!(encoded.contains("retain_until"));
            let decoded: ManaSourceLot =
                serde_json::from_str(&encoded).expect("deserialize retained lot");
            assert_eq!(decoded, lot);
        }
    }

    #[test]
    fn static_retention_preserves_partial_lots_and_expires_with_source() {
        let mut mana = [2, 1, 0, 5, 0, 1];
        let mut lots = vec![
            test_lot(1, [2, 0, 0, 3, 0, 0], None),
            test_lot(2, [0, 1, 0, 1, 0, 0], Some(ManaRetention::EndOfTurn)),
        ];
        let red = [false, false, false, true, false, false];
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::StepEnd, [true; 6]).unwrap();
        assert_eq!(mana, [2, 1, 0, 5, 0, 1]);
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::EndOfCombat, red).unwrap();
        assert_eq!(mana, [0, 1, 0, 5, 0, 0]);
        assert_eq!(lots[0].bundle, [0, 0, 0, 3, 0, 0]);
        assert_eq!(lots[1].retain_until, Some(ManaRetention::EndOfTurn));
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::Cleanup, red).unwrap();
        assert_eq!(mana, [0, 0, 0, 5, 0, 0]);
        assert_eq!(lots[1].bundle, [0, 0, 0, 1, 0, 0]);
        assert_eq!(lots[1].retain_until, None);
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::StepEnd, [false; 6]).unwrap();
        assert_eq!(mana, [0; 6]);
        assert!(lots.is_empty());
    }

    #[test]
    fn clear_mana_lots_at_boundary_respects_retention_windows() {
        let plain = [1, 0, 0, 0, 0, 0];
        let combat = [0, 0, 0, 2, 0, 0];
        let turn = [0, 0, 3, 0, 0, 0];

        let mut mana = [1, 0, 3, 2, 0, 0];
        let mut lots = vec![
            test_lot(1, plain, None),
            test_lot(2, combat, Some(ManaRetention::EndOfCombat)),
            test_lot(3, turn, Some(ManaRetention::EndOfTurn)),
        ];

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::StepEnd)
            .expect("step end clears only unretained mana");
        assert_eq!(mana, [0, 0, 3, 2, 0, 0]);
        assert_eq!(lots.len(), 2);
        assert_eq!(lots[0].retain_until, Some(ManaRetention::EndOfCombat));
        assert_eq!(lots[1].retain_until, Some(ManaRetention::EndOfTurn));

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::EndOfCombat)
            .expect("end of combat clears combat-retained mana");
        assert_eq!(mana, [0, 0, 3, 0, 0, 0]);
        assert_eq!(lots.len(), 1);
        assert_eq!(lots[0].retain_until, Some(ManaRetention::EndOfTurn));

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::Cleanup)
            .expect("cleanup clears all remaining mana");
        assert_eq!(mana, ManaPool::default());
        assert!(lots.is_empty());
    }

    #[test]
    fn trim_lots_debits_any_of_restricted_lot_without_orphan_attribution() {
        use crate::game::artifacts::CardType;
        let union = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ]);
        let mut lots = vec![ManaSourceLot {
            source: ObjectRef {
                id: super::super::ObjectId(7),
                incarnation: 0,
            },
            bundle: [0, 0, 0, 0, 0, 2],
            snow: false,
            production_event: None,
            restriction: Some(union),
            reversible: None,
            retain_until: None,
        }];
        let mut portions = vec![ManaPool::default()];
        trim_lots(&mut lots, &mut portions, [0, 0, 0, 0, 0, 2], true, false, &|_| true);
        assert_eq!(lots[0].bundle, ManaPool::default());
        assert_eq!(portions[0], [0, 0, 0, 0, 0, 2]);
        assert!(check_total(ManaPool::default(), &lots).is_ok());
    }
}
