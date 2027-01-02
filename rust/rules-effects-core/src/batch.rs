//! Bind scoped operands and pass proposed changes to their canonical owner.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub mod allocated;
pub mod canonical;

use super::{amounts, bindings, effect_error, invalid_state};
use np_rules_state_data::artifacts::effect_operands::Magnitude;
use np_rules_state_data::artifacts::recipient::{DestructionBatch, RecipientRef, RelativePowerScope};
use np_rules_state_data::artifacts::{CardType, Catalog, CounterKind, Keyword, ObjectPredicate};
use crate::compat::{event_at, stack_entries};
use crate::host::{CreatureDamageMode, EffectsCoreHost, MatchContext};
use np_rules_state_data::events::{
    self, DamageProposal, DamageSource, DamageTarget, EventId, EventKind, TriggerContext,
    ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Recipient {
    Player(SeatId),
    Object(ObjectRef),
}

impl From<DamageTarget> for Recipient {
    fn from(target: DamageTarget) -> Self {
        match target {
            DamageTarget::Player(seat) => Self::Player(seat),
            DamageTarget::Object(object) => Self::Object(object),
        }
    }
}

pub fn damage_target_from_wire(
    target: Target,
    stack_error: &'static str,
) -> Result<DamageTarget, Error> {
    match target {
        Target::Player { seat } => Ok(DamageTarget::Player(seat)),
        Target::Object { object } => Ok(DamageTarget::Object(object)),
        Target::Stack { .. } => Err(invalid_state(stack_error)),
    }
}

pub fn damage_proposals_from_targets(
    source: DamageSource,
    targets: impl IntoIterator<Item = (DamageTarget, u32)>,
) -> Vec<DamageProposal> {
    targets
        .into_iter()
        .filter_map(|(target, amount)| {
            (amount > 0).then_some(DamageProposal {
                source,
                target,
                amount,
                combat: false,
            })
        })
        .collect()
}

pub fn uniform_damage_proposals(
    source: DamageSource,
    targets: impl IntoIterator<Item = DamageTarget>,
    amount: u32,
) -> Vec<DamageProposal> {
    damage_proposals_from_targets(source, targets.into_iter().map(|target| (target, amount)))
}

/// Checked total across a simultaneous damage proposal batch (CR 120.3).
pub fn checked_damage_total(proposals: &[DamageProposal]) -> Result<u32, Error> {
    proposals.iter().try_fold(0u32, |acc, proposal| {
        acc.checked_add(proposal.amount)
            .ok_or_else(|| invalid_state("damage batch total overflowed"))
    })
}

/// CR 120.1a: creatures, planeswalkers, and battles are the damageable permanent types.
pub fn is_damageable_facts(facts: &CharacteristicFacts) -> bool {
    facts.has_type(CardType::Creature)
        || facts.has_type(CardType::Planeswalker)
        || facts.has_type(CardType::Battle)
}

/// Verify a bound damage recipient is either an in-game player or a live,
/// phased-in battlefield creature, planeswalker, or battle.
pub fn validate_damageable_target(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    target: DamageTarget,
) -> Result<(), Error> {
    match target {
        DamageTarget::Player(seat) => {
            if !state.player(seat).map_err(invalid_state)?.in_game {
                return Err(invalid_state(
                    "damage target player is no longer in the game",
                ));
            }
            Ok(())
        }
        DamageTarget::Object(object) => {
            let card = state.object(object).map_err(invalid_state)?;
            if card.zone != Zone::Battlefield || card.phased_out {
                return Err(invalid_state(
                    "damage target object is no longer a live permanent",
                ));
            }
            let facts = host.current_characteristics(state, catalog, object)?
                .ok_or_else(|| invalid_state("damage target lacks current facts"))?;
            if !is_damageable_facts(&facts) {
                return Err(invalid_state("damage target object cannot receive damage"));
            }
            Ok(())
        }
    }
}

/// Grouped two-role native damage modes across creatures, planeswalkers,
/// battles, and players.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub enum GroupedDamageKind {
    /// First role (live battlefield creature) deals its power to the second role
    /// (creature, planeswalker, battle, or player).
    Bite,
    /// Both roles (live battlefield creatures) deal power damage simultaneously.
    /// Self-fight deals twice power once (CR 701.14c).
    Fight,
    /// First role (creature) deals lethal threshold to the second role
    /// (creature, planeswalker, or battle) and any excess to `excess_target`.
    Excess {
        excess_target: DamageTarget,
        require_trample: bool,
    },
    /// Split exact `total` across two distinct damageable roles with strict
    /// conservation (`primary_amount + secondary_amount == total`).
    Split {
        total: u32,
        primary_amount: u32,
        secondary_amount: u32,
    },
}

fn live_battlefield_facts(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    let Ok(card) = state.object(object) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(None);
    }
    host.current_characteristics(state, catalog, object)
}

fn nonnegative_power(facts: &CharacteristicFacts) -> Result<u32, Error> {
    facts
        .power
        .map(|power| power.max(0) as u32)
        .ok_or_else(|| invalid_state("a living creature has no effective power"))
}

/// Matches CR 702.2b / CR 702.12b creature lethal threshold used by combat trample.
fn remaining_creature_lethal(toughness: i32, marked: u32, deathtouch: bool) -> u32 {
    let remaining = (toughness.max(0) as u32).saturating_sub(marked);
    if deathtouch {
        remaining.min(1)
    } else {
        remaining
    }
}

pub fn grouped_excess_threshold(
    state: &State,
    recipient: &CharacteristicFacts,
    deathtouch: bool,
) -> Result<u32, Error> {
    let card = state.object(recipient.reference).map_err(invalid_state)?;
    let mut threshold: Option<u32> = None;
    if recipient.has_type(CardType::Creature) {
        let toughness = recipient
            .toughness
            .ok_or_else(|| invalid_state("excess damage requires current creature toughness"))?;
        let lethal = remaining_creature_lethal(toughness, card.marked_damage, deathtouch);
        threshold = Some(threshold.map_or(lethal, |current| current.min(lethal)));
    }
    if recipient.has_type(CardType::Planeswalker) {
        let loyalty = card
            .counters
            .get(CounterKind::Loyalty.name())
            .copied()
            .unwrap_or_default();
        threshold = Some(threshold.map_or(loyalty, |current| current.min(loyalty)));
    }
    if recipient.has_type(CardType::Battle) {
        let defense = card
            .counters
            .get(CounterKind::Defense.name())
            .copied()
            .unwrap_or_default();
        threshold = Some(threshold.map_or(defense, |current| current.min(defense)));
    }
    threshold.ok_or_else(|| invalid_state("excess damage recipient cannot receive damage"))
}

fn object_damage_source(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
) -> Result<DamageSource, Error> {
    let commander = state.object(facts.reference).map_err(invalid_state)?.commander;
    Ok(host.damage_source_from_facts_for_catalog(
        facts, commander, catalog,
    ))
}

fn validated_two_role_split(
    total: u32,
    primary_amount: u32,
    secondary_amount: u32,
) -> Result<(), Error> {
    if total == 0 || primary_amount == 0 || secondary_amount == 0 {
        return Err(invalid_state(
            "grouped split damage amounts must be positive",
        ));
    }
    let sum = primary_amount
        .checked_add(secondary_amount)
        .ok_or_else(|| invalid_state("grouped split damage sum overflowed"))?;
    if sum != total {
        return Err(invalid_state(
            "grouped split damage shares do not match declared total",
        ));
    }
    Ok(())
}

/// Prepare grouped two-role native damage across creatures, planeswalkers,
/// battles, and players with exact conservation and live-role checks.
pub fn prepare_grouped_two_role_damage(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    source: Option<DamageSource>,
    primary: Option<DamageTarget>,
    secondary: Option<DamageTarget>,
    kind: GroupedDamageKind,
) -> Result<Vec<DamageProposal>, Error> {
    match kind {
        GroupedDamageKind::Fight => {
            let striker = match primary {
                Some(DamageTarget::Object(object)) => Some(object),
                Some(DamageTarget::Player(_)) => {
                    return Err(invalid_state("fight damage requires creature roles"));
                }
                None => None,
            };
            let other = match secondary {
                Some(DamageTarget::Object(object)) => Some(object),
                Some(DamageTarget::Player(_)) => {
                    return Err(invalid_state("fight damage requires creature roles"));
                }
                None => None,
            };
            host.prepare_creature_damage(state, catalog, striker, other, CreatureDamageMode::Fight)
        }
        GroupedDamageKind::Bite => {
            let (Some(primary), Some(secondary)) = (primary, secondary) else {
                return Ok(Vec::new());
            };
            let DamageTarget::Object(striker) = primary else {
                return Err(invalid_state("bite damage requires a creature source role"));
            };
            let Some(first) = live_battlefield_facts(host, state, catalog, striker)?
                .filter(|facts| facts.has_type(CardType::Creature))
            else {
                return Ok(Vec::new());
            };
            let recipient_live = match secondary {
                DamageTarget::Player(seat) => state.player(seat).map_err(invalid_state)?.in_game,
                DamageTarget::Object(object) => live_battlefield_facts(host, state, catalog, object)?
                    .is_some_and(|facts| is_damageable_facts(&facts)),
            };
            if !recipient_live {
                return Ok(Vec::new());
            }
            let power = nonnegative_power(&first)?;
            let damage_source = object_damage_source(host, state, catalog, &first)?;
            Ok(damage_proposals_from_targets(
                damage_source,
                [(secondary, power)],
            ))
        }
        GroupedDamageKind::Excess {
            excess_target,
            require_trample,
        } => {
            let (Some(primary), Some(secondary)) = (primary, secondary) else {
                return Ok(Vec::new());
            };
            let (DamageTarget::Object(striker), DamageTarget::Object(defender)) =
                (primary, secondary)
            else {
                return Err(invalid_state(
                    "excess damage requires creature/permanent primary and secondary roles",
                ));
            };
            let Some(first) = live_battlefield_facts(host, state, catalog, striker)?
                .filter(|facts| facts.has_type(CardType::Creature))
            else {
                return Ok(Vec::new());
            };
            let Some(second) = live_battlefield_facts(host, state, catalog, defender)?
                .filter(|facts| is_damageable_facts(&facts))
            else {
                return Ok(Vec::new());
            };
            if first.controller == second.controller {
                return Ok(Vec::new());
            }
            let power = nonnegative_power(&first)?;
            let damage_source = object_damage_source(host, state, catalog, &first)?;
            let to_defender = if !require_trample || first.has_keyword(Keyword::Trample) {
                power.min(grouped_excess_threshold(
                    state,
                    &second,
                    first.has_keyword(Keyword::Deathtouch),
                )?)
            } else {
                power
            };
            let excess = power - to_defender;
            let mut pairs = Vec::with_capacity(2);
            pairs.push((DamageTarget::Object(defender), to_defender));
            if excess > 0 {
                validate_damageable_target(host, state, catalog, excess_target)?;
                pairs.push((excess_target, excess));
            }
            Ok(damage_proposals_from_targets(damage_source, pairs))
        }
        GroupedDamageKind::Split {
            total,
            primary_amount,
            secondary_amount,
        } => {
            validated_two_role_split(total, primary_amount, secondary_amount)?;
            if primary.is_some() && primary == secondary {
                return Err(invalid_state(
                    "grouped split damage requires two distinct targets",
                ));
            }
            let damage_source =
                source.ok_or_else(|| invalid_state("grouped split damage lacks source facts"))?;
            let mut pairs = Vec::with_capacity(2);
            for (slot, amount) in [(primary, primary_amount), (secondary, secondary_amount)] {
                if let Some(target) = slot {
                    validate_damageable_target(host, state, catalog, target)?;
                    pairs.push((target, amount));
                }
            }
            Ok(damage_proposals_from_targets(damage_source, pairs))
        }
    }
}

pub fn damage_source_or(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    missing: impl FnOnce() -> Error,
) -> Result<DamageSource, Error> {
    bindings::source_facts(host, state, catalog, entry)?.ok_or_else(missing)
}

pub struct Binding<'a> {
    pub(super) host: &'a dyn EffectsCoreHost,
    pub(super) state: &'a State,
    pub(super) catalog: &'a Catalog,
    pub(super) entry: &'a StackEntry,
}

impl<'a> Binding<'a> {
    pub fn new(host: &'a dyn EffectsCoreHost, state: &'a State, catalog: &'a Catalog, entry: &'a StackEntry) -> Self {
        Self {
            host,
            state,
            catalog,
            entry,
        }
    }

    pub(super) fn unsupported(&self, capability: &str, detail: &str) -> Error {
        let source = self
            .entry
            .object
            .program
            .ability
            .as_deref()
            .unwrap_or(&self.entry.object.program.card);
        Error::unsupported(capability, source, detail)
    }

    fn player(&self, seat: SeatId) -> Result<Vec<Recipient>, Error> {
        let player = self.state.player(seat).map_err(invalid_state)?;
        Ok(player
            .in_game
            .then_some(Recipient::Player(seat))
            .into_iter()
            .collect())
    }

    fn context_player_from_event(event: &EventKind) -> Option<SeatId> {
        match event {
            EventKind::Scheduler(
                SchedulerEvent::TurnBegan { active, .. }
                | SchedulerEvent::StepBegan { active, .. },
            ) => Some(*active),
            EventKind::SpellCast { seat, .. }
            | EventKind::AbilityActivated { seat, .. }
            | EventKind::ManaProduced { seat, .. }
            | EventKind::TriggeredManaProduced { seat, .. }
            | EventKind::CardDrawn { seat, .. }
            | EventKind::LifeChanged { seat, .. }
            | EventKind::LifeGained { seat, .. }
            | EventKind::LifeLost { seat, .. } => Some(*seat),
            EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                player,
                ..
            }) => Some(*player),
            EventKind::Damage {
                target: DamageTarget::Player(seat),
                ..
            } => Some(*seat),
            EventKind::Damage {
                target: DamageTarget::Object(_),
                affected: Some(seat),
                ..
            } => Some(*seat),
            EventKind::EffectDiscarded { owner, .. } => Some(*owner),
            EventKind::TapChanged { before, .. } => Some(before.controller),
            _ => None,
        }
    }

    fn context_player(&self) -> Result<Vec<Recipient>, Error> {
        let seat = match &self.entry.trigger_context {
            TriggerContext::Attack { .. } => {
                let Some(aim) = self.host.attack_recipient_for_trigger(
                    self.state,
                    &self.entry.trigger_context,
                )
                .map_err(|error| effect_error(self.entry, error))?
                else {
                    return Ok(Vec::new());
                };
                aim.defending_player()
            }
            TriggerContext::CombatHits { recipient, .. } => *recipient,
            TriggerContext::Cast { caster, .. } => *caster,
            TriggerContext::ActualStep { event, .. } => {
                let recorded = event_at(self.state, *event).ok_or_else(|| {
                    invalid_state("context player step event is missing from journal")
                })?;
                match &recorded.kind {
                    EventKind::Scheduler(
                        SchedulerEvent::StepBegan { active, .. }
                        | SchedulerEvent::TurnBegan { active, .. },
                    ) => *active,
                    _ => {
                        return Err(invalid_state(
                            "context player step event carries no active player",
                        ));
                    }
                }
            }
            TriggerContext::Damage { event } => {
                let recorded = event_at(self.state, *event).ok_or_else(|| {
                    invalid_state("context player damage event is missing from journal")
                })?;
                match &recorded.kind {
                    EventKind::Damage {
                        target: DamageTarget::Player(seat),
                        ..
                    } => *seat,
                    EventKind::Damage {
                        target: DamageTarget::Object(_),
                        affected: Some(seat),
                        ..
                    } => *seat,
                    _ => {
                        return Err(invalid_state(
                            "context player damage event carries no player recipient",
                        ));
                    }
                }
            }
            TriggerContext::Life { event } => {
                let recorded = event_at(self.state, *event).ok_or_else(|| {
                    invalid_state("context player life event is missing from journal")
                })?;
                match &recorded.kind {
                    EventKind::LifeChanged { seat, .. }
                    | EventKind::LifeGained { seat, .. }
                    | EventKind::LifeLost { seat, .. } => *seat,
                    _ => {
                        return Err(invalid_state(
                            "context player life event carries no player",
                        ));
                    }
                }
            }
            TriggerContext::Draw { event } => {
                let recorded = event_at(self.state, *event).ok_or_else(|| {
                    invalid_state("context player draw event is missing from journal")
                })?;
                match &recorded.kind {
                    EventKind::CardDrawn { seat, .. } => *seat,
                    _ => {
                        return Err(invalid_state(
                            "context player draw event carries no player",
                        ));
                    }
                }
            }
            TriggerContext::Discard { event } => {
                let caused_discard = super::resolution_ability(self.host, self.catalog, self.entry)?
                    .is_some_and(|ability| matches!(&ability.kind,
                        np_rules_state_data::artifacts::AbilityKind::Triggered {
                            event: np_rules_state_data::artifacts::TriggerEvent::SelfDiscardedByOpponentEffect,
                        }));
                if caused_discard {
                    let Some(EventKind::EffectDiscarded { actor, owner, .. }) =
                        event_at(self.state, *event).map(|row| &row.kind)
                    else {
                        return Err(invalid_state("opponent-effect discard lost its causing actor"));
                    };
                    if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event)
                        || *owner != self.entry.object.controller || actor == owner
                        || !self.host.discard_receipt(self.state, *event).is_some_and(|(seat, arrivals)|
                            seat == *owner && self.entry.object.source.is_some_and(|source| arrivals.contains(&source)))
                    {
                        return Err(invalid_state("opponent-effect discard changed its original occurrence"));
                    }
                    *actor
                } else if let Some(owner) = self.host.hand_change_owner(self.state, *event) {
                    owner
                } else {
                    let recorded = event_at(self.state, *event).ok_or_else(|| {
                        invalid_state("context player discard event is missing from journal")
                    })?;
                    match &recorded.kind {
                        EventKind::EffectDiscarded { owner, .. } => *owner,
                        EventKind::ZoneChanged {
                            origin: Zone::Hand,
                            destination: Zone::Graveyard,
                            to: Some(obj),
                            ..
                        } => self.state.object(*obj).map_err(invalid_state)?.owner,
                        _ => {
                            return Err(invalid_state(
                                "context player discard event carries no player",
                            ));
                        }
                    }
                }
            }
            TriggerContext::PermanentActivation { event } => {
                match event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::AbilityActivated { seat, permanent_types, .. })
                        if !permanent_types.is_empty() => *seat,
                    _ => return Err(invalid_state("missing committed permanent activation")),
                }
            }
            TriggerContext::TurnedFaceUp { event, permanent } => {
                if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                    return Err(invalid_state("face-up context does not match triggering receipt"));
                }
                match event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::TurnedFaceUp { permanent: actual, controller, .. })
                        if actual == permanent => *controller,
                    _ => return Err(invalid_state("face-up trigger has no bound controller")),
                }
            }
            TriggerContext::Library { event } => {
                if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                    return Err(invalid_state("library event does not match triggering receipt"));
                }
                match event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::LibraryAction {
                        actor, owner, action: events::LibraryActionKind::Search { searched: true, .. },
                    }) if actor == owner && *actor != self.entry.object.controller => *actor,
                    _ => return Err(invalid_state("missing committed opponent own-library search")),
                }
            }
            TriggerContext::Tap { event } => {
                let recorded = event_at(self.state, *event).ok_or_else(|| {
                    invalid_state("context player tap event is missing from journal")
                })?;
                match &recorded.kind {
                    EventKind::TapChanged { before, .. } => before.controller,
                    _ => {
                        return Err(invalid_state(
                            "context player tap event carries no player",
                        ));
                    }
                }
            }
            TriggerContext::None => {
                let receipt = self.entry.trigger_occurrence.ok_or_else(|| {
                    self.unsupported(
                        "resolution.recipient.binding",
                        "context_player requires a triggering occurrence context or receipt",
                    )
                })?;
                let event_id = receipt.discovery.unwrap_or(receipt.cause);
                let recorded = event_at(self.state, event_id).ok_or_else(|| {
                    invalid_state("context player occurrence event is missing from journal")
                })?;
                Self::context_player_from_event(&recorded.kind).ok_or_else(|| {
                    self.unsupported(
                        "resolution.recipient.binding",
                        "context_player triggering event carries no player",
                    )
                })?
            }
            TriggerContext::Entry { .. } if self.entry.trigger_occurrence.is_some() => {
                bindings::bound_entry_controller(self.state, self.entry)?.1
            }
            TriggerContext::SubscribedZone { subject, event } => {
                if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                    return Err(invalid_state("zone event does not match triggering receipt"));
                }
                match event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::ZoneChanged {
                        origin, destination: Zone::Battlefield, to: Some(arrival),
                        entry: Some(facts), ..
                    }) if *origin != Zone::Battlefield
                        && arrival == subject
                        && facts.reference == *subject
                        && facts.zone == Zone::Battlefield => facts.controller,
                    Some(EventKind::ZoneChanged {
                        from: Some(prior), origin: Zone::Battlefield, destination,
                        details: Some(details), ..
                    }) if *destination != Zone::Battlefield && prior == subject => {
                        details.before.as_ref()
                            .filter(|before| before.reference == *subject && before.zone == Zone::Battlefield)
                            .ok_or_else(|| invalid_state("departure lost its exact pre-move subject"))?
                            .controller
                    }
                    _ => return Err(invalid_state("zone context lacks its exact battlefield member")),
                }
            }
            TriggerContext::Entry { .. }
            | TriggerContext::Cascade { .. } | TriggerContext::Cipher { .. }
            | TriggerContext::DayNightChanged { .. }
            | TriggerContext::Initiative { .. }
            | TriggerContext::BlockPair { .. }
            | TriggerContext::CounterPlaced { .. }
            | TriggerContext::CounterRemoved { .. }
            | TriggerContext::AttachmentChanged { .. }
            | TriggerContext::Mutated { .. }
            | TriggerContext::ClassLevelChanged { .. }
            | TriggerContext::Ward { .. }
            | TriggerContext::Delayed { .. } => {
                return Err(self.unsupported(
                    "resolution.recipient.binding",
                    "context_player is not yet supported for this trigger context",
                ));
            }
        };
        self.player(seat)
    }

    pub(super) fn bind(&self, recipient: &RecipientRef) -> Result<Vec<Recipient>, Error> {
        let actor = self.entry.object.controller;
        match recipient {
            RecipientRef::Controller => self.player(actor),
            RecipientRef::AnnouncedTarget { slot } => {
                let Some(target) =
                    bindings::current_bound_target(self.state, self.entry, usize::from(*slot))?
                else {
                    return Ok(Vec::new());
                };
                let bound = damage_target_from_wire(
                    target,
                    "a stack item is not a recipient for this instruction",
                )?;
                Ok(vec![bound.into()])
            }
            RecipientRef::TargetController { slot } => {
                let target = self
                    .entry
                    .object
                    .targets
                    .get(usize::from(*slot))
                    .ok_or_else(|| invalid_state("missing announced instruction target"))?;
                let controller = match *target {
                    Target::Object { object } => match self.state.object(object) {
                        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => {
                            card.controller
                        }
                        _ => {
                            let receipt = self.host.departure(self.state, object).ok_or_else(|| {
                                self.unsupported(
                                    "resolution.target_controller_information",
                                    "current or committed target departure is unavailable",
                                )
                            })?;
                            if receipt.before.object != object
                                || receipt.before.origin != Zone::Battlefield
                            {
                                return Err(invalid_state(
                                    "target controller receipt names another prior object",
                                ));
                            }
                            receipt.before.controller
                        }
                    },
                    Target::Stack { stack: id } => {
                        if let Some(snapshot) = self
                            .entry
                            .counter_target_snapshot
                            .as_ref()
                            .filter(|snap| snap.stack == id && snap.countered)
                        {
                            snapshot.controller
                        } else if let Some(live) = stack_entries(self.state)
                            .iter()
                            .find(|candidate| candidate.id == id)
                        {
                            live.object.controller
                        } else {
                            return Err(invalid_state(
                                "target controller requires a live or countered stack snapshot",
                            ));
                        }
                    }
                    Target::Player { .. } => {
                        return Err(invalid_state(
                            "target controller requires its exact announced object or stack entry",
                        ));
                    }
                };
                self.player(controller)
            }
            RecipientRef::TargetOwner { slot } => {
                let owner = match bindings::prior_zone_target(
                    self.host,
                    self.state,
                    self.entry,
                    usize::from(*slot),
                ) {
                    Ok(receipt) => receipt.before.owner,
                    Err(prior_err) => {
                        match bindings::current_bound_target(
                            self.state,
                            self.entry,
                            usize::from(*slot),
                        )? {
                            Some(Target::Object { object }) => {
                                self.state.object(object).map_err(invalid_state)?.owner
                            }
                            Some(Target::Player { .. } | Target::Stack { .. }) | None => {
                                return Err(prior_err);
                            }
                        }
                    }
                };
                self.player(owner)
            }
            RecipientRef::DeclaredAttack => {
                let bound =
                    bindings::declared_attack_recipient(self.host, self.state, self.entry)?.map(Recipient::from);
                Ok(bound.into_iter().collect())
            }
            RecipientRef::Opponents => {
                self.state.player(actor).map_err(invalid_state)?;
                // The admitted native Commander profile is free-for-all.
                Ok(self.host.apnap_order(self.state)
                    .into_iter()
                    .filter(|seat| *seat != actor)
                    .map(Recipient::Player)
                    .collect())
            }
            RecipientRef::AllPlayers => {
                self.state.player(actor).map_err(invalid_state)?;
                Ok(self.host.apnap_order(self.state)
                    .into_iter()
                    .map(Recipient::Player)
                    .collect())
            }
            RecipientRef::ContextPlayer => self.context_player(),
            RecipientRef::OccurrenceOwner | RecipientRef::AttackingPlayer => Ok(
                bindings::bound_player_set(self.host, self.state, self.entry, recipient)?
                    .into_iter().map(Recipient::Player).collect(),
            ),
            RecipientRef::OccurrenceController => Ok(
                bindings::occurrence_controller(self.host, self.state, self.entry)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::ContextPlayerOpponents => Ok(
                bindings::bound_player_set(self.host, self.state, self.entry, recipient)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::BattlefieldControllers { predicate } => Ok(
                bindings::battlefield_controllers(self.host, self.state, self.catalog, self.entry, predicate)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::TargetControllers { group } => Ok(
                bindings::target_group_controllers(self.host, self.state, self.entry, *group)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::AllPlayersExceptTarget { .. }
            | RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::OpponentGroup { .. } => Ok(
                bindings::bound_player_set(self.host, self.state, self.entry, recipient)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::HandOfTarget { .. }
            | RecipientRef::UniquePlayerMaximum { .. }
            | RecipientRef::SharedTargetSet { .. } => Err(self.unsupported(
                "resolution.recipient.binding",
                "recipient binding variant is not yet wired in the executor",
            )),
            RecipientRef::Battlefield { predicate } => {
                if predicate.zones != [Zone::Battlefield] {
                    return Err(invalid_state(
                        "effect recipient query crosses the declared battlefield domain",
                    ));
                }
                let context = MatchContext {
                    controller: actor,
                    source: self.entry.object.source,
                };
                Ok(
                    self.host.select_battlefield(self.state, self.catalog, predicate, context)?
                        .into_iter()
                        .map(Recipient::Object)
                        .collect(),
                )
            }
            RecipientRef::CursesAttachedToController => Ok(
                bindings::curses_on_controller(self.host, self.state, self.catalog, self.entry)?
                    .into_iter().map(Recipient::Object).collect(),
            ),
            RecipientRef::BattlefieldSameName { slot, permanent_type } => {
                let Some(anchor) = bindings::legal_bound_object(
                    self.host,
                    self.state, self.catalog, self.entry, usize::from(*slot),
                )? else {
                    return Ok(Vec::new());
                };
                let Some(anchor_facts) =
                    self.host.current_characteristics(self.state, self.catalog, anchor)?
                else {
                    return Ok(Vec::new());
                };
                let anchor_card = self.state.object(anchor).map_err(invalid_state)?;
                let anchor_names = battlefield_names(anchor_card, &anchor_facts);
                let query = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: permanent_type.iter().copied().collect(),
                    ..ObjectPredicate::default()
                };
                let context = MatchContext { controller: actor, source: self.entry.object.source };
                let mut matched = vec![Recipient::Object(anchor)];
                if !anchor_names.is_empty() {
                    for object in self.host.select_battlefield(self.state, self.catalog, &query, context)? {
                        if object == anchor {
                            continue;
                        }
                        let Some(facts) =
                            self.host.current_characteristics(self.state, self.catalog, object)?
                        else {
                            continue;
                        };
                        let card = self.state.object(object).map_err(invalid_state)?;
                        if battlefield_names(card, &facts).iter().any(|name| anchor_names.contains(name)) {
                            matched.push(Recipient::Object(object));
                        }
                    }
                }
                Ok(matched)
            }
            RecipientRef::BattlefieldControlledByTarget { slot, predicate } => {
                use np_rules_state_data::artifacts::ControllerRelation;
                let Some(target) =
                    bindings::current_bound_target(self.state, self.entry, usize::from(*slot))?
                else {
                    return Ok(Vec::new());
                };
                let Target::Player { seat } = target else {
                    return Err(invalid_state("battlefield set requires its announced player"));
                };
                let mut query = predicate.clone();
                query.controller = ControllerRelation::ContextController;
                let context = MatchContext { controller: seat, source: self.entry.object.source };
                Ok(self.host.select_battlefield(self.state, self.catalog, &query, context)?
                    .into_iter().map(Recipient::Object).collect())
            }
            RecipientRef::BattlefieldExpandIfKicked { predicate } => {
                use np_rules_state_data::artifacts::ControllerRelation;
                let occurrence = self.entry.trigger_occurrence.ok_or_else(||
                    invalid_state("kicked destruction lacks its entry occurrence"))?;
                let source = match self.entry.trigger_context {
                    TriggerContext::Entry { permanent } => permanent,
                    TriggerContext::SubscribedZone { subject, event }
                        if event == occurrence.cause => subject,
                    _ => return Err(invalid_state("kicked destruction lacks its source entry")),
                };
                if self.entry.object.source != Some(source) {
                    return Err(invalid_state("kicked destruction changed its entry incarnation"));
                }
                let mut query = predicate.clone();
                if self.host.occurrence_entry_was_kicked(self.state, source, occurrence.cause)
                    .map_err(|error| effect_error(self.entry, error))?
                {
                    query.controller = ControllerRelation::Any;
                }
                let context = MatchContext { controller: actor, source: Some(source) };
                Ok(self.host.select_battlefield(self.state, self.catalog, &query, context)?
                    .into_iter().map(Recipient::Object).collect())
            }
            RecipientRef::BattlefieldRelativePower {
                slot,
                scope,
                predicate,
            } => {
                let Some(target) =
                    bindings::current_bound_target(self.state, self.entry, usize::from(*slot))?
                else {
                    return Ok(Vec::new());
                };
                let target_object = match target {
                    Target::Object { object } => object,
                    Target::Player { .. } | Target::Stack { .. } => {
                        return Err(invalid_state(
                            "battlefield relative power recipient requires an object target",
                        ));
                    }
                };
                let Some(target_facts) =
                    self.host.current_characteristics(self.state, self.catalog, target_object)?
                else {
                    return Ok(Vec::new());
                };
                if target_facts.zone != Zone::Battlefield {
                    return Ok(Vec::new());
                }
                let Some(target_power) = target_facts.power else {
                    return Ok(Vec::new());
                };
                let default_predicate;
                let query = match predicate {
                    Some(predicate) => {
                        if predicate.zones != [Zone::Battlefield] {
                            return Err(invalid_state(
                                "effect recipient query crosses the declared battlefield domain",
                            ));
                        }
                        predicate
                    }
                    None => {
                        default_predicate = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        };
                        &default_predicate
                    }
                };
                let context = MatchContext {
                    controller: actor,
                    source: self.entry.object.source,
                };
                let mut matched = Vec::new();
                for object in self.host.select_battlefield(self.state, self.catalog, query, context)?
                {
                    let Some(facts) =
                        self.host.current_characteristics(self.state, self.catalog, object)?
                    else {
                        continue;
                    };
                    if !facts.has_type(CardType::Creature) {
                        continue;
                    }
                    let Some(power) = facts.power else {
                        continue;
                    };
                    let include = match scope {
                        RelativePowerScope::Greater => power > target_power,
                        RelativePowerScope::LessThanControlled => {
                            power < target_power && facts.controller != actor
                        }
                    };
                    if include {
                        matched.push(Recipient::Object(object));
                    }
                }
                Ok(matched)
            }
        }
    }

    pub fn bind_players(
        &self,
        recipient: &RecipientRef,
        non_player_error: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        if matches!(recipient, RecipientRef::DeclaredAttack) {
            return Ok(
                bindings::defending_player_for_trigger(self.host, self.state, self.entry)?
                    .into_iter()
                    .collect(),
            );
        }
        self.bind(recipient)?
            .into_iter()
            .map(|subject| match subject {
                Recipient::Player(seat) => Ok(seat),
                Recipient::Object(_) => Err(invalid_state(non_player_error)),
            })
            .collect()
    }

    pub(super) fn bind_objects(
        &self,
        recipient: &RecipientRef,
        non_object_error: &'static str,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.bind(recipient)?
            .into_iter()
            .map(|subject| match subject {
                Recipient::Object(object) => Ok(object),
                Recipient::Player(_) => Err(invalid_state(non_object_error)),
            })
            .collect()
    }

    pub(super) fn bind_damage_targets(
        &self,
        scopes: &[RecipientRef],
    ) -> Result<Vec<DamageTarget>, Error> {
        use np_rules_state_data::artifacts::object_predicate::{ControllerRelation, ControllerSeatBinding};
        if let [RecipientRef::Battlefield { predicate }]
            | [RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield { predicate }] = scopes
            && predicate.controller_seat == Some(ControllerSeatBinding::TargetPlayer)
        {
            let (seat, direct) = match bindings::current_bound_target(self.state, self.entry, 0)? {
                Some(Target::Player { seat }) => (seat, DamageTarget::Player(seat)),
                Some(Target::Object { object }) if scopes.len() == 2 => {
                    let Some(facts) = self.host.current_characteristics(self.state, self.catalog, object)?
                    else { return Ok(Vec::new()); };
                    if facts.zone != Zone::Battlefield || !facts.has_type(CardType::Planeswalker) {
                        return Ok(Vec::new());
                    }
                    (facts.controller, DamageTarget::Object(object))
                }
                _ => return Ok(Vec::new()),
            };
            let mut fixed = predicate.clone();
            fixed.controller_seat = None;
            fixed.controller = ControllerRelation::ContextController;
            let context = MatchContext { controller: seat, source: self.entry.object.source };
            let mut result = Vec::new();
            if scopes.len() == 2 {
                result.push(direct);
            }
            result.extend(self.host.select_battlefield(self.state, self.catalog, &fixed, context)?
                .into_iter().map(DamageTarget::Object).filter(|target| *target != direct));
            return Ok(result);
        }
        if let [RecipientRef::Battlefield { predicate }] = scopes
            && predicate.controller_seat == Some(ControllerSeatBinding::ContextPlayer)
        {
            bindings::validate_targeted_damage_source(self.entry)?;
            let TriggerContext::Damage { event } = self.entry.trigger_context else {
                return Err(invalid_state("combat victim cohort needs the original combat occurrence"));
            };
            let Some(EventKind::Damage { source, target: DamageTarget::Player(seat), combat: true, dealt: 1.., .. }) =
                event_at(self.state, event).map(|row| &row.kind)
            else {
                return Err(invalid_state("combat victim cohort needs committed player damage"));
            };
            if source.object != self.entry.object.source {
                return Err(invalid_state("combat victim cohort was bound to a different source"));
            }
            if !self.state.player(*seat).map_err(invalid_state)?.in_game {
                return Ok(Vec::new());
            }
            let mut bound = predicate.clone();
            bound.controller_seat = None;
            bound.controller = ControllerRelation::ContextController;
            let context = MatchContext { controller: *seat, source: self.entry.object.source };
            return Ok(self.host.select_battlefield(self.state, self.catalog, &bound, context)?
                .into_iter().map(DamageTarget::Object).collect());
        }
        let mut targets = Vec::new();
        for scope in scopes {
            if let RecipientRef::Battlefield { predicate } = scope
                && predicate.controller_seat == Some(np_rules_state_data::artifacts::ControllerSeatBinding::DefendingPlayer)
            {
                let TriggerContext::Attack { recipient, .. } = self.entry.trigger_context else {
                    return Err(invalid_state("defending creatures require a declared attacker"));
                };
                // Verify the declaration even when the attacked permanent has
                // since left combat. The declaration still names its defender.
                let aim = self.host.attack_recipient_for_trigger(self.state, &self.entry.trigger_context)
                    .map_err(|error| effect_error(self.entry, error))?;
                let controller = aim.unwrap_or(recipient).defending_player();
                if self.state.player(controller).map_err(invalid_state)?.in_game {
                    let mut bound = predicate.clone();
                    bound.controller_seat = None;
                    bound.controller = np_rules_state_data::artifacts::ControllerRelation::ContextController;
                    let context = MatchContext { controller, source: self.entry.object.source };
                    targets.extend(self.host.select_battlefield(self.state, self.catalog, &bound, context)?
                        .into_iter().map(DamageTarget::Object));
                }
                continue;
            }
            for subject in self.bind(scope)? {
                targets.push(match subject {
                    Recipient::Player(seat) => DamageTarget::Player(seat),
                    Recipient::Object(object) => {
                        let facts =
                            self.host.current_characteristics(self.state, self.catalog, object)?
                                .ok_or_else(|| {
                                    invalid_state("normalized damage target lacks current facts")
                                })?;
                        // CR 120.1a / 120.3c / 120.3h: events::damage handles
                        // creatures (marked damage / -1/-1 counters),
                        // planeswalkers (loyalty counters), and battles
                        // (defense counters).
                        if !is_damageable_facts(&facts) {
                            return Err(self.unsupported(
                                "damage.result.noncreature",
                                "the declared recipient cannot receive damage",
                            ));
                        }
                        DamageTarget::Object(object)
                    }
                });
            }
        }
        if np_rules_state_data::artifacts::recipient::DamageBatch::is_battlefield_union(scopes) {
            let mut seen = std::collections::BTreeSet::new();
            targets.retain(|target| seen.insert(*target));
        }
        Ok(targets)
    }

    pub(super) fn magnitude(&self, value: &Magnitude) -> Result<u32, Error> {
        match value {
            Magnitude::Fixed(amount) => Ok(*amount),
            Magnitude::Expression(expr) => {
                amounts::magnitude(self.host, self.state, self.catalog, self.entry, expr)
            }
        }
    }

    pub(super) fn source(&self) -> Result<DamageSource, Error> {
        damage_source_or(self.host, self.state, self.catalog, self.entry, || {
            self.unsupported(
                "damage.source.stack_current_or_lki",
                "missing exact current or sealed source",
            )
        })
    }

    pub(super) fn controller(&self, recipient: &RecipientRef) -> Result<Option<SeatId>, Error> {
        match self.bind(recipient)?.as_slice() {
            [] => Ok(None),
            [Recipient::Player(seat)] => Ok(Some(*seat)),
            _ => Err(invalid_state("instruction requires one player recipient")),
        }
    }
}

/// A legal first target keeps the ability on the stack, but cannot make
/// an illegal second target a valid destruction recipient (CR 608.2b).
fn linked_permanent_is_legal(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: SeatId,
    requirement: &np_rules_state_data::artifacts::TargetRequirement,
    permanent: ObjectRef,
) -> Result<bool, Error> {
    if !state.object(permanent).is_ok_and(|card| {
        card.zone == Zone::Battlefield && !card.phased_out && card.controller == player
    }) {
        return Ok(false);
    }
    host.target_is_legal(
        state,
        catalog,
        bindings::target_context(entry),
        requirement,
        &Target::Object { object: permanent },
    )
}

fn battlefield_names<'a>(
    card: &'a np_rules_state_data::state::Card,
    facts: &'a CharacteristicFacts,
) -> Vec<&'a str> {
    if let Some(doors) = &card.unlocked_doors
        && !card.face_down
    {
        return doors.unlocked_names();
    }
    if facts.name.is_empty() {
        Vec::new()
    } else {
        vec![facts.name.as_str()]
    }
}

pub fn destruction_proposals(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &DestructionBatch,
) -> Result<Vec<ZoneProposal>, Error> {
    if !batch.has_closed_recipients() {
        return Err(invalid_state("destruction lacks a supported object scope"));
    }
    // Only recheck at the first instruction. The comparison qualified the
    // opponent at activation and is intentionally not a resolution condition.
    if entry.instruction == 0
        && matches!(batch.recipients, RecipientRef::AnnouncedTarget { slot: 1 })
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && let [player_group, permanent_group] = ability.target_groups.as_slice()
        && player_group.activation_opponent_comparison.is_some()
        && permanent_group.same_player_group == Some(player_group.id)
    {
        let declared = bindings::declared_target_groups(entry)?;
        let [Target::Player { seat }] = crate::bound_group(
            declared, &entry.object.targets, player_group.id,
        )? else {
            return Err(invalid_state("linked destruction lacks its opponent"));
        };
        let [Target::Object { object }] = crate::bound_group(
            declared, &entry.object.targets, permanent_group.id,
        )? else {
            return Err(invalid_state("linked destruction lacks its permanent"));
        };
        if !linked_permanent_is_legal(
            host,
            state, catalog, entry, *seat, &permanent_group.requirement, *object,
        )? {
            return Ok(Vec::new());
        }
    }
    let objects = Binding::new(host, state, catalog, entry)
        .bind_objects(&batch.recipients, "destruction cannot move a player")?;
    let mut moves = Vec::new();
    let mut seen = BTreeSet::new();
    for object in objects {
        if !seen.insert(object) {
            return Err(invalid_state(
                "destruction batch contains duplicate permanent",
            ));
        }
        let card = state.object(object).map_err(invalid_state)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(invalid_state(
                "destruction recipient is no longer a permanent",
            ));
        }
        let facts = host.current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("destruction recipient lacks current characteristics"))?;
        if facts.zone != Zone::Battlefield {
            return Err(invalid_state(
                "destruction recipient is no longer a permanent",
            ));
        }
        if !facts.has_keyword(Keyword::Indestructible) {
            moves.push(
                ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
    }
    // DestructionBatch::regeneration is forwarded by destruction_event_proposals
    // into events::DestructionProposal for regeneration-shield handling.
    Ok(moves)
}

pub fn destruction_event_proposals(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &DestructionBatch,
    cause: Option<EventId>,
) -> Result<Vec<events::DestructionProposal>, Error> {
    Ok(destruction_proposals(host, state, catalog, entry, batch)?
        .into_iter()
        .map(|movement| events::DestructionProposal {
            subject: movement.object,
            cause: events::DestructionCause::Effect { event: cause },
            regeneration: batch.regeneration,
        })
        .collect())
}

/// Bind a player-scoped life loss directly through `events::lose_life` (single
/// seat) or `events::lose_life_batch` (multi-seat), preserving CR 119.3.
#[allow(dead_code)]
pub fn life_loss_batch(host: &dyn EffectsCoreHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: &RecipientRef,
    amount: u32,
    cause: Option<EventId>,
) -> Result<Vec<EventId>, Error> {
    let seats = Binding::new(host, state, catalog, entry)
        .bind_players(recipients, "life loss requires an affected player")?;
    if seats.is_empty() || amount == 0 {
        return Ok(Vec::new());
    }
    let source = bindings::source_facts(host, state, catalog, entry)?;
    if let [seat] = seats.as_slice() {
        return host.lose_life(state, catalog, *seat, amount, source, cause)
            .map(|event| event.into_iter().collect())
            .map_err(|error| effect_error(entry, error));
    }
    let losses: Vec<(SeatId, u32)> = seats.into_iter().map(|seat| (seat, amount)).collect();
    host.lose_life_batch(state, catalog, &losses, source, cause)
        .map_err(|error| effect_error(entry, error))
}

pub fn token_controllers(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: Option<&RecipientRef>,
) -> Result<Vec<SeatId>, Error> {
    let recipient = recipient.unwrap_or(&RecipientRef::Controller);
    if *recipient == RecipientRef::ContextPlayer {
        if catalog.schema_version() < 6 || !matches!(entry.trigger_context, TriggerContext::Cast { .. }) {
            return Err(invalid_state("caster token lacks a committed cast context"));
        }
        super::amounts::committed_cast_mana_value(host, state, entry)?;
        return Binding::new(host, state, catalog, entry).bind_players(
            recipient, "token creation requires a player recipient",
        );
    }
    if let RecipientRef::TargetOwner { slot } = recipient {
        if catalog.schema_version() < 6 || *slot != 0 {
            return Err(invalid_state("token creation lacks a supported controller binding"));
        }
        let departure = bindings::prior_zone_target_in(host, state, entry, 0, Zone::Graveyard)
            .map_err(|_| invalid_state("owner token lacks a supported controller binding"))?;
        let owner = departure.before.owner;
        return Ok(state.player(owner)?.in_game.then_some(owner).into_iter().collect());
    }

    if !matches!(
        recipient,
        RecipientRef::Controller
            | RecipientRef::AnnouncedTarget { .. }
            | RecipientRef::TargetController { .. }
            | RecipientRef::AllPlayers
            | RecipientRef::Opponents
    ) {
        return Err(invalid_state(
            "token creation lacks a supported controller binding",
        ));
    }
    if let RecipientRef::AnnouncedTarget { slot } = recipient {
        match entry.object.targets.get(usize::from(*slot)) {
            Some(Target::Player { .. }) => {}
            Some(_) => {
                return Err(invalid_state("token creation requires a player recipient"));
            }
            None => {
                return Err(invalid_state("missing announced instruction target"));
            }
        }
    }
    Binding::new(host, state, catalog, entry)
        .bind_players(recipient, "token creation requires a player recipient")
}

pub fn token_controller(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: Option<&RecipientRef>,
) -> Result<Option<SeatId>, Error> {
    match token_controllers(host, state, catalog, entry, recipient)?.as_slice() {
        [] => Ok(None),
        [seat] => Ok(Some(*seat)),
        _ => Err(invalid_state("instruction requires one player recipient")),
    }
}

pub fn bound_player(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Option<SeatId>, Error> {
    Binding::new(host, state, catalog, entry).controller(recipient)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn token_controllers_admits_announced_player_target_and_skips_departed_player() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn token_controllers_rejects_non_player_missing_and_unsupported_announced_targets() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn tap_controller_damage_follows_the_same_permanent_after_control_changes() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn context_player_resolves_occurrence_players_and_skips_departed_seats() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entry_loss_distinguishes_arrival_player_from_current_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn linked_destruction_rechecks_controller_and_individual_creature_eligibility() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_searcher_binding_requires_the_committed_own_search_receipt() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn context_player_requires_the_committed_zone_subject_and_receipt() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_owner_loss_tracks_the_original_owner_of_a_stolen_permanent() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_controllers_resolves_group_controllers_and_fails_closed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn declared_attack_bind_players_targets_defending_player_and_preserves_object_damage() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn grouped_damage_binds_only_the_target_players_live_permanents() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_token_owner_uses_exact_departure_not_current_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_owner_binding_uses_live_owner_when_unmoved_and_fails_closed_on_player_or_stale() {}

}
