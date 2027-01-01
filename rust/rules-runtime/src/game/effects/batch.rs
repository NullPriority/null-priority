//! Bind scoped operands and pass proposed changes to their canonical owner.

pub(super) mod allocated;
pub(super) mod canonical;

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::effect_operands::Magnitude;
use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef, RelativePowerScope};
use crate::game::artifacts::{CardType, Catalog, CounterKind, Keyword, ObjectPredicate};
use crate::game::combat::creature_damage::{CreatureDamageMode, prepare_creature_damage};
use crate::game::events::{
    self, DamageProposal, DamageSource, DamageTarget, EventId, EventKind, TriggerContext,
    ZoneProposal,
};
use crate::game::layers::{self, CharacteristicFacts, MatchContext};
use crate::game::scheduler::{self, SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Recipient {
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

pub(super) fn damage_target_from_wire(
    target: Target,
    stack_error: &'static str,
) -> Result<DamageTarget, Error> {
    match target {
        Target::Player { seat } => Ok(DamageTarget::Player(seat)),
        Target::Object { object } => Ok(DamageTarget::Object(object)),
        Target::Stack { .. } => Err(invalid_state(stack_error)),
    }
}

pub(super) fn damage_proposals_from_targets(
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

pub(super) fn uniform_damage_proposals(
    source: DamageSource,
    targets: impl IntoIterator<Item = DamageTarget>,
    amount: u32,
) -> Vec<DamageProposal> {
    damage_proposals_from_targets(source, targets.into_iter().map(|target| (target, amount)))
}

/// Checked total across a simultaneous damage proposal batch (CR 120.3).
pub(super) fn checked_damage_total(proposals: &[DamageProposal]) -> Result<u32, Error> {
    proposals.iter().try_fold(0u32, |acc, proposal| {
        acc.checked_add(proposal.amount)
            .ok_or_else(|| invalid_state("damage batch total overflowed"))
    })
}

/// CR 120.1a: creatures, planeswalkers, and battles are the damageable permanent types.
pub(super) fn is_damageable_facts(facts: &CharacteristicFacts) -> bool {
    facts.has_type(CardType::Creature)
        || facts.has_type(CardType::Planeswalker)
        || facts.has_type(CardType::Battle)
}

/// Verify a bound damage recipient is either an in-game player or a live,
/// phased-in battlefield creature, planeswalker, or battle.
pub(super) fn validate_damageable_target(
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
            let facts = layers::current_characteristics(state, catalog, object)?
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
pub(super) enum GroupedDamageKind {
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
    layers::current_characteristics(state, catalog, object)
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

pub(super) fn grouped_excess_threshold(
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
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
) -> Result<DamageSource, Error> {
    let commander = state.object(facts.reference).map_err(invalid_state)?.commander;
    Ok(DamageSource::from_facts_for_catalog(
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
pub(super) fn prepare_grouped_two_role_damage(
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
            prepare_creature_damage(state, catalog, striker, other, CreatureDamageMode::Fight)
        }
        GroupedDamageKind::Bite => {
            let (Some(primary), Some(secondary)) = (primary, secondary) else {
                return Ok(Vec::new());
            };
            let DamageTarget::Object(striker) = primary else {
                return Err(invalid_state("bite damage requires a creature source role"));
            };
            let Some(first) = live_battlefield_facts(state, catalog, striker)?
                .filter(|facts| facts.has_type(CardType::Creature))
            else {
                return Ok(Vec::new());
            };
            let recipient_live = match secondary {
                DamageTarget::Player(seat) => state.player(seat).map_err(invalid_state)?.in_game,
                DamageTarget::Object(object) => live_battlefield_facts(state, catalog, object)?
                    .is_some_and(|facts| is_damageable_facts(&facts)),
            };
            if !recipient_live {
                return Ok(Vec::new());
            }
            let power = nonnegative_power(&first)?;
            let damage_source = object_damage_source(state, catalog, &first)?;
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
            let Some(first) = live_battlefield_facts(state, catalog, striker)?
                .filter(|facts| facts.has_type(CardType::Creature))
            else {
                return Ok(Vec::new());
            };
            let Some(second) = live_battlefield_facts(state, catalog, defender)?
                .filter(|facts| is_damageable_facts(&facts))
            else {
                return Ok(Vec::new());
            };
            if first.controller == second.controller {
                return Ok(Vec::new());
            }
            let power = nonnegative_power(&first)?;
            let damage_source = object_damage_source(state, catalog, &first)?;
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
                validate_damageable_target(state, catalog, excess_target)?;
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
                    validate_damageable_target(state, catalog, target)?;
                    pairs.push((target, amount));
                }
            }
            Ok(damage_proposals_from_targets(damage_source, pairs))
        }
    }
}

pub(super) fn damage_source_or(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    missing: impl FnOnce() -> Error,
) -> Result<DamageSource, Error> {
    bindings::source_facts(state, catalog, entry)?.ok_or_else(missing)
}

pub(super) struct Binding<'a> {
    pub(super) state: &'a State,
    pub(super) catalog: &'a Catalog,
    pub(super) entry: &'a StackEntry,
}

impl<'a> Binding<'a> {
    pub(super) fn new(state: &'a State, catalog: &'a Catalog, entry: &'a StackEntry) -> Self {
        Self {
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
            EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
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
                let Some(aim) = events::attack_recipient_for_trigger(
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
                let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                let caused_discard = super::resolution_ability(self.catalog, self.entry)?
                    .is_some_and(|ability| matches!(&ability.kind,
                        crate::game::artifacts::AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::SelfDiscardedByOpponentEffect,
                        }));
                if caused_discard {
                    let Some(EventKind::EffectDiscarded { actor, owner, .. }) =
                        events::event_at(self.state, *event).map(|row| &row.kind)
                    else {
                        return Err(invalid_state("opponent-effect discard lost its causing actor"));
                    };
                    if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event)
                        || *owner != self.entry.object.controller || actor == owner
                        || !events::discard_receipt(self.state, *event).is_some_and(|(seat, arrivals)|
                            seat == *owner && self.entry.object.source.is_some_and(|source| arrivals.contains(&source)))
                    {
                        return Err(invalid_state("opponent-effect discard changed its original occurrence"));
                    }
                    *actor
                } else if let Some(owner) = events::hand_change_owner(self.state, *event) {
                    owner
                } else {
                    let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                match events::event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::AbilityActivated { seat, permanent_types, .. })
                        if !permanent_types.is_empty() => *seat,
                    _ => return Err(invalid_state("missing committed permanent activation")),
                }
            }
            TriggerContext::TurnedFaceUp { event, permanent } => {
                if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                    return Err(invalid_state("face-up context does not match triggering receipt"));
                }
                match events::event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::TurnedFaceUp { permanent: actual, controller, .. })
                        if actual == permanent => *controller,
                    _ => return Err(invalid_state("face-up trigger has no bound controller")),
                }
            }
            TriggerContext::Library { event } => {
                if !self.entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                    return Err(invalid_state("library event does not match triggering receipt"));
                }
                match events::event_at(self.state, *event).map(|row| &row.kind) {
                    Some(EventKind::LibraryAction {
                        actor, owner, action: events::LibraryActionKind::Search { searched: true, .. },
                    }) if actor == owner && *actor != self.entry.object.controller => *actor,
                    _ => return Err(invalid_state("missing committed opponent own-library search")),
                }
            }
            TriggerContext::Tap { event } => {
                let recorded = events::event_at(self.state, *event).ok_or_else(|| {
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
                let recorded = events::event_at(self.state, event_id).ok_or_else(|| {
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
                match events::event_at(self.state, *event).map(|row| &row.kind) {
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
                            let receipt = events::departure(self.state, object).ok_or_else(|| {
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
                        } else if let Some(live) = scheduler::stack(self.state)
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
                    bindings::declared_attack_recipient(self.state, self.entry)?.map(Recipient::from);
                Ok(bound.into_iter().collect())
            }
            RecipientRef::Opponents => {
                self.state.player(actor).map_err(invalid_state)?;
                // The admitted native Commander profile is free-for-all.
                Ok(scheduler::apnap_order(self.state)
                    .into_iter()
                    .filter(|seat| *seat != actor)
                    .map(Recipient::Player)
                    .collect())
            }
            RecipientRef::AllPlayers => {
                self.state.player(actor).map_err(invalid_state)?;
                Ok(scheduler::apnap_order(self.state)
                    .into_iter()
                    .map(Recipient::Player)
                    .collect())
            }
            RecipientRef::ContextPlayer => self.context_player(),
            RecipientRef::OccurrenceOwner | RecipientRef::AttackingPlayer => Ok(
                bindings::bound_player_set(self.state, self.entry, recipient)?
                    .into_iter().map(Recipient::Player).collect(),
            ),
            RecipientRef::OccurrenceController => Ok(
                bindings::occurrence_controller(self.state, self.entry)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::ContextPlayerOpponents => Ok(
                bindings::bound_player_set(self.state, self.entry, recipient)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::BattlefieldControllers { predicate } => Ok(
                bindings::battlefield_controllers(self.state, self.catalog, self.entry, predicate)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::TargetControllers { group } => Ok(
                bindings::target_group_controllers(self.state, self.entry, *group)?
                    .into_iter()
                    .map(Recipient::Player)
                    .collect(),
            ),
            RecipientRef::AllPlayersExceptTarget { .. }
            | RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::OpponentGroup { .. } => Ok(
                bindings::bound_player_set(self.state, self.entry, recipient)?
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
                    layers::select_battlefield(self.state, self.catalog, predicate, context)?
                        .into_iter()
                        .map(Recipient::Object)
                        .collect(),
                )
            }
            RecipientRef::CursesAttachedToController => Ok(
                bindings::curses_on_controller(self.state, self.catalog, self.entry)?
                    .into_iter().map(Recipient::Object).collect(),
            ),
            RecipientRef::BattlefieldSameName { slot, permanent_type } => {
                let Some(anchor) = bindings::legal_bound_object(
                    self.state, self.catalog, self.entry, usize::from(*slot),
                )? else {
                    return Ok(Vec::new());
                };
                let Some(anchor_facts) =
                    layers::current_characteristics(self.state, self.catalog, anchor)?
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
                    for object in layers::select_battlefield(self.state, self.catalog, &query, context)? {
                        if object == anchor {
                            continue;
                        }
                        let Some(facts) =
                            layers::current_characteristics(self.state, self.catalog, object)?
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
                use crate::game::artifacts::ControllerRelation;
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
                Ok(layers::select_battlefield(self.state, self.catalog, &query, context)?
                    .into_iter().map(Recipient::Object).collect())
            }
            RecipientRef::BattlefieldExpandIfKicked { predicate } => {
                use crate::game::artifacts::ControllerRelation;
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
                if events::occurrences::entry_was_kicked(self.state, source, occurrence.cause)
                    .map_err(|error| effect_error(self.entry, error))?
                {
                    query.controller = ControllerRelation::Any;
                }
                let context = MatchContext { controller: actor, source: Some(source) };
                Ok(layers::select_battlefield(self.state, self.catalog, &query, context)?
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
                    layers::current_characteristics(self.state, self.catalog, target_object)?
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
                for object in layers::select_battlefield(self.state, self.catalog, query, context)?
                {
                    let Some(facts) =
                        layers::current_characteristics(self.state, self.catalog, object)?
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

    pub(super) fn bind_players(
        &self,
        recipient: &RecipientRef,
        non_player_error: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        if matches!(recipient, RecipientRef::DeclaredAttack) {
            return Ok(
                bindings::defending_player_for_trigger(self.state, self.entry)?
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
        use crate::game::artifacts::object_predicate::{ControllerRelation, ControllerSeatBinding};
        if let [RecipientRef::Battlefield { predicate }]
            | [RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield { predicate }] = scopes
            && predicate.controller_seat == Some(ControllerSeatBinding::TargetPlayer)
        {
            let (seat, direct) = match bindings::current_bound_target(self.state, self.entry, 0)? {
                Some(Target::Player { seat }) => (seat, DamageTarget::Player(seat)),
                Some(Target::Object { object }) if scopes.len() == 2 => {
                    let Some(facts) = layers::current_characteristics(self.state, self.catalog, object)?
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
            result.extend(layers::select_battlefield(self.state, self.catalog, &fixed, context)?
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
                events::event_at(self.state, event).map(|row| &row.kind)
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
            return Ok(layers::select_battlefield(self.state, self.catalog, &bound, context)?
                .into_iter().map(DamageTarget::Object).collect());
        }
        let mut targets = Vec::new();
        for scope in scopes {
            if let RecipientRef::Battlefield { predicate } = scope
                && predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer)
            {
                let TriggerContext::Attack { recipient, .. } = self.entry.trigger_context else {
                    return Err(invalid_state("defending creatures require a declared attacker"));
                };
                // Verify the declaration even when the attacked permanent has
                // since left combat. The declaration still names its defender.
                let aim = events::attack_recipient_for_trigger(self.state, &self.entry.trigger_context)
                    .map_err(|error| effect_error(self.entry, error))?;
                let controller = aim.unwrap_or(recipient).defending_player();
                if self.state.player(controller).map_err(invalid_state)?.in_game {
                    let mut bound = predicate.clone();
                    bound.controller_seat = None;
                    bound.controller = crate::game::artifacts::ControllerRelation::ContextController;
                    let context = MatchContext { controller, source: self.entry.object.source };
                    targets.extend(layers::select_battlefield(self.state, self.catalog, &bound, context)?
                        .into_iter().map(DamageTarget::Object));
                }
                continue;
            }
            for subject in self.bind(scope)? {
                targets.push(match subject {
                    Recipient::Player(seat) => DamageTarget::Player(seat),
                    Recipient::Object(object) => {
                        let facts =
                            layers::current_characteristics(self.state, self.catalog, object)?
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
        if crate::game::artifacts::recipient::DamageBatch::is_battlefield_union(scopes) {
            let mut seen = std::collections::BTreeSet::new();
            targets.retain(|target| seen.insert(*target));
        }
        Ok(targets)
    }

    pub(super) fn magnitude(&self, value: &Magnitude) -> Result<u32, Error> {
        match value {
            Magnitude::Fixed(amount) => Ok(*amount),
            Magnitude::Expression(expr) => {
                amounts::magnitude(self.state, self.catalog, self.entry, expr)
            }
        }
    }

    pub(super) fn source(&self) -> Result<DamageSource, Error> {
        damage_source_or(self.state, self.catalog, self.entry, || {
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: SeatId,
    requirement: &crate::game::artifacts::TargetRequirement,
    permanent: ObjectRef,
) -> Result<bool, Error> {
    if !state.object(permanent).is_ok_and(|card| {
        card.zone == Zone::Battlefield && !card.phased_out && card.controller == player
    }) {
        return Ok(false);
    }
    crate::game::actions::target_is_legal(
        state,
        catalog,
        bindings::target_context(entry),
        requirement,
        &Target::Object { object: permanent },
    )
}

fn battlefield_names<'a>(
    card: &'a crate::game::state::Card,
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

pub(super) fn destruction_proposals(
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
        let [Target::Player { seat }] = crate::game::actions::bound_group(
            declared, &entry.object.targets, player_group.id,
        )? else {
            return Err(invalid_state("linked destruction lacks its opponent"));
        };
        let [Target::Object { object }] = crate::game::actions::bound_group(
            declared, &entry.object.targets, permanent_group.id,
        )? else {
            return Err(invalid_state("linked destruction lacks its permanent"));
        };
        if !linked_permanent_is_legal(
            state, catalog, entry, *seat, &permanent_group.requirement, *object,
        )? {
            return Ok(Vec::new());
        }
    }
    let objects = Binding::new(state, catalog, entry)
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
        let facts = layers::current_characteristics(state, catalog, object)?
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

pub(super) fn destruction_event_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &DestructionBatch,
    cause: Option<EventId>,
) -> Result<Vec<events::DestructionProposal>, Error> {
    Ok(destruction_proposals(state, catalog, entry, batch)?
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
pub(super) fn life_loss_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: &RecipientRef,
    amount: u32,
    cause: Option<EventId>,
) -> Result<Vec<EventId>, Error> {
    let seats = Binding::new(state, catalog, entry)
        .bind_players(recipients, "life loss requires an affected player")?;
    if seats.is_empty() || amount == 0 {
        return Ok(Vec::new());
    }
    let source = bindings::source_facts(state, catalog, entry)?;
    if let [seat] = seats.as_slice() {
        return events::lose_life(state, catalog, *seat, amount, source, cause)
            .map(|event| event.into_iter().collect())
            .map_err(|error| effect_error(entry, error));
    }
    let losses: Vec<(SeatId, u32)> = seats.into_iter().map(|seat| (seat, amount)).collect();
    events::lose_life_batch(state, catalog, &losses, source, cause)
        .map_err(|error| effect_error(entry, error))
}

pub(super) fn token_controllers(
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
        super::amounts::committed_cast_mana_value(state, entry)?;
        return Binding::new(state, catalog, entry).bind_players(
            recipient, "token creation requires a player recipient",
        );
    }
    if let RecipientRef::TargetOwner { slot } = recipient {
        if catalog.schema_version() < 6 || *slot != 0 {
            return Err(invalid_state("token creation lacks a supported controller binding"));
        }
        let departure = bindings::prior_zone_target_in(state, entry, 0, Zone::Graveyard)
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
    Binding::new(state, catalog, entry)
        .bind_players(recipient, "token creation requires a player recipient")
}

pub(super) fn token_controller(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: Option<&RecipientRef>,
) -> Result<Option<SeatId>, Error> {
    match token_controllers(state, catalog, entry, recipient)?.as_slice() {
        [] => Ok(None),
        [seat] => Ok(Some(*seat)),
        _ => Err(invalid_state("instruction requires one player recipient")),
    }
}

pub(super) fn bound_player(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Option<SeatId>, Error> {
    Binding::new(state, catalog, entry).controller(recipient)
}

#[cfg(test)]
mod tests {
    use super::{Binding, canonical, token_controller, token_controllers};
    use crate::game::artifacts::ObjectPredicate;
    use crate::game::events::{DamageTarget, ZoneProposal};
    use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
    use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
    use crate::game::artifacts::recipient::RecipientRef;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog,
        CounterKind, ManaColor, ManaCost, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::combat::{
        self, AttackAssignment, AttackRecipient, AttackedObject, AttackedPermanent,
        AttackedPermanentKind,
    };
    use crate::game::events::{self, EventId, TriggerContext, TriggerId, TriggerReceiptId};
    use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject, Step};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, State, Zone,
    };
    use crate::game::wire::{ErrorCode, Target};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "91000000-0000-0000-0000-000000000001";
    const CREATURE: &str = "91000000-0000-0000-0000-000000000002";

    fn fixture_def(id: &str, card_type: CardType) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature { "Creature" } else { "Spell" }.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: if is_creature {
                    Vec::new()
                } else {
                    vec![Operation::Draw { amount: 1 }]
                },
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup() -> (Catalog, State, ObjectRef, ObjectRef) {
        setup_with_creature(fixture_def(CREATURE, CardType::Creature))
    }

    fn setup_with_creature(creature: CardDefinition) -> (Catalog, State, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![fixture_def(SPELL, CardType::Sorcery), creature],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-token-controllers".into(),
                seed: 17,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let creature_id = state.objects_in(OPPONENT, Zone::Battlefield)[0];
        let creature_ref = state.card(creature_id).unwrap().reference();
        (catalog, state, stack_source, creature_ref)
    }

    fn make_entry(source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn token_controllers_admits_announced_player_target_and_skips_departed_player() {
        let (catalog, mut state, stack_source, _creature) = setup();
        let entry = make_entry(stack_source, vec![Target::Player { seat: OPPONENT }]);
        let recipient = RecipientRef::AnnouncedTarget { slot: 0 };

        assert_eq!(
            token_controllers(&state, &catalog, &entry, Some(&recipient)).unwrap(),
            vec![OPPONENT]
        );
        assert_eq!(
            token_controller(&state, &catalog, &entry, Some(&recipient)).unwrap(),
            Some(OPPONENT)
        );

        state.player_mut(OPPONENT).unwrap().in_game = false;
        assert_eq!(
            token_controllers(&state, &catalog, &entry, Some(&recipient)).unwrap(),
            Vec::<SeatId>::new()
        );
        assert_eq!(
            token_controller(&state, &catalog, &entry, Some(&recipient)).unwrap(),
            None
        );
    }

    #[test]
    fn token_controllers_rejects_non_player_missing_and_unsupported_announced_targets() {
        let (catalog, mut state, stack_source, creature) = setup();
        let slot0 = RecipientRef::AnnouncedTarget { slot: 0 };
        let slot1 = RecipientRef::AnnouncedTarget { slot: 1 };

        // Live object target fails closed.
        let obj_entry = make_entry(stack_source, vec![Target::Object { object: creature }]);
        let err = token_controllers(&state, &catalog, &obj_entry, Some(&slot0)).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
        assert!(err.detail.contains("player recipient"));

        // Phased-out (non-existent) object target still fails closed rather than skipping.
        state.object_mut(creature).unwrap().phased_out = true;
        let err = token_controllers(&state, &catalog, &obj_entry, Some(&slot0)).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
        assert!(err.detail.contains("player recipient"));

        // Stack target fails closed.
        let stack_entry = make_entry(stack_source, vec![Target::Stack { stack: StackId(99) }]);
        let err = token_controllers(&state, &catalog, &stack_entry, Some(&slot0)).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
        assert!(err.detail.contains("player recipient"));

        // Missing slot fails closed.
        let player_entry = make_entry(stack_source, vec![Target::Player { seat: OPPONENT }]);
        let err = token_controllers(&state, &catalog, &player_entry, Some(&slot1)).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
        assert!(err.detail.contains("missing announced instruction target"));

        // Empty targets fail closed.
        let empty_entry = make_entry(stack_source, Vec::new());
        let err = token_controllers(&state, &catalog, &empty_entry, Some(&slot0)).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
        assert!(err.detail.contains("missing announced instruction target"));

        // Unsupported variants remain rejected.
        for unsupported in [
            RecipientRef::TargetOwner { slot: 0 },
            RecipientRef::DeclaredAttack,
            RecipientRef::AnnouncedPlayerSet { group: 0 },
        ] {
            let err =
                token_controllers(&state, &catalog, &player_entry, Some(&unsupported)).unwrap_err();
            assert_eq!(err.code, ErrorCode::InvalidState);
            assert!(err.detail.contains("supported controller binding"));
        }
    }

    #[test]
    fn tap_controller_damage_follows_the_same_permanent_after_control_changes() {
        use crate::game::events::{CommittedTapCause, DamageTarget, EventKind};

        let (catalog, mut state, source, creature) = setup();
        let mut before = crate::game::layers::current_characteristics(&state, &catalog, creature)
            .unwrap().unwrap();
        // Earlier tap under CASTER, same incarnation currently controlled by OPPONENT.
        before.controller = CASTER;
        let event = events::emit(&mut state, EventKind::TapChanged {
            before,
            tapped: true,
            cause: CommittedTapCause::Effect,
            payment: None,
        }).unwrap();
        let mut entry = make_entry(source, Vec::new());
        entry.trigger_context = TriggerContext::Tap { event };
        let binding = Binding::new(&state, &catalog, &entry);
        assert_eq!(binding.bind_damage_targets(&[RecipientRef::OccurrenceController]).unwrap(),
                   vec![DamageTarget::Player(OPPONENT)]);
        assert_eq!(binding.bind_damage_targets(&[RecipientRef::ContextPlayer]).unwrap(),
                   vec![DamageTarget::Player(CASTER)]);
    }

    #[test]
    fn context_player_resolves_occurrence_players_and_skips_departed_seats() {
        let (catalog, mut state, stack_source, creature) = setup();
        let recipient = RecipientRef::ContextPlayer;

        // CombatHits resolves to the hit defending player and skips departed seats.
        let mut hits_entry = make_entry(stack_source, Vec::new());
        hits_entry.trigger_context = TriggerContext::CombatHits {
            event: EventId(1),
            recipient: OPPONENT,
        };
        assert_eq!(
            Binding::new(&state, &catalog, &hits_entry)
                .bind_players(&recipient, "context player")
                .unwrap(),
            vec![OPPONENT]
        );

        // Cast resolves to the caster.
        let mut cast_entry = make_entry(stack_source, Vec::new());
        cast_entry.trigger_context = TriggerContext::Cast {
            spell: stack_source,
            caster: OPPONENT,
        };
        assert_eq!(
            Binding::new(&state, &catalog, &cast_entry)
                .bind_players(&recipient, "context player")
                .unwrap(),
            vec![OPPONENT]
        );

        // ActualStep resolves to the active player of the committed StepBegan event.
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = OPPONENT;
        state.scheduler.turn.step = Step::Upkeep;
        state.scheduler.step_occurrence = 1;
        state.begin_player_upkeep(OPPONENT, 1, 1).unwrap();
        let step_event =
            events::publish_step(&mut state, &catalog, 1, OPPONENT, Step::Upkeep).unwrap();
        let mut step_entry = make_entry(stack_source, Vec::new());
        step_entry.trigger_context = TriggerContext::ActualStep {
            event: step_event,
            turn: 1,
            source_owner: CASTER,
        };
        assert_eq!(
            Binding::new(&state, &catalog, &step_entry)
                .bind_players(&recipient, "context player")
                .unwrap(),
            vec![OPPONENT]
        );

        // TriggerContext::None falls back to the trigger occurrence receipt event.
        let mut occurrence_entry = make_entry(stack_source, Vec::new());
        occurrence_entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1),
            cause: step_event,
            discovery: None,
        });
        assert_eq!(
            Binding::new(&state, &catalog, &occurrence_entry)
                .bind_players(&recipient, "context player")
                .unwrap(),
            vec![OPPONENT]
        );

        // Departed context player yields an empty recipient list.
        state.player_mut(OPPONENT).unwrap().in_game = false;
        assert_eq!(
            Binding::new(&state, &catalog, &hits_entry)
                .bind_players(&recipient, "context player")
                .unwrap(),
            Vec::<SeatId>::new()
        );
        state.player_mut(OPPONENT).unwrap().in_game = true;

        // Attack context without a matching committed declaration fails closed.
        let mut attack_entry = make_entry(stack_source, Vec::new());
        attack_entry.trigger_context = TriggerContext::Attack {
            declaration: EventId(99),
            member: 0,
            attacker: creature,
            recipient: AttackRecipient::Player(OPPONENT),
        };
        assert!(
            Binding::new(&state, &catalog, &attack_entry)
                .bind_players(&recipient, "context player")
                .is_err()
        );

        // Missing occurrence context and unsupported context variants fail closed.
        let empty_entry = make_entry(stack_source, Vec::new());
        let err = Binding::new(&state, &catalog, &empty_entry)
            .bind_players(&recipient, "context player")
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        let mut etb_entry = make_entry(stack_source, Vec::new());
        etb_entry.trigger_context = TriggerContext::Entry {
            permanent: creature,
        };
        let err = Binding::new(&state, &catalog, &etb_entry)
            .bind_players(&recipient, "context player")
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn entry_loss_distinguishes_arrival_player_from_current_controller() {
        let (catalog, mut state, source, creature) = setup();
        let mut entry = make_entry(source, Vec::new());
        let mut facts = crate::game::layers::current_characteristics(&state, &catalog, creature)
            .unwrap().unwrap();
        facts.controller = CASTER;
        let event = events::emit(&mut state, events::EventKind::ZoneChanged {
            from: None, origin: Zone::Hand, destination: Zone::Battlefield, to: Some(creature),
            entry: Some(facts), details: None,
        }).unwrap();
        entry.trigger_context = TriggerContext::SubscribedZone { event, subject: creature };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        let binding = Binding::new(&state, &catalog, &entry);
        assert_eq!(binding.bind_players(&RecipientRef::ContextPlayer, "arrival").unwrap(), vec![CASTER]);
        assert_eq!(binding.bind_players(&RecipientRef::OccurrenceController, "current").unwrap(), vec![OPPONENT]);
        entry.trigger_context = TriggerContext::SubscribedZone { event, subject: source };
        assert!(Binding::new(&state, &catalog, &entry).bind_players(&RecipientRef::ContextPlayer, "arrival").is_err());
    }

    #[test]
    fn linked_destruction_rechecks_controller_and_individual_creature_eligibility() {
        use crate::game::artifacts::{ObjectPredicate, TargetRequirement};
        let (catalog, state, source, creature) = setup();
        let entry = make_entry(source, vec![
            Target::Player { seat: OPPONENT }, Target::Object { object: creature }
        ]);
        let requirement = |excluded| TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                colors_none: vec![excluded],
                ..ObjectPredicate::default()
            },
        };
        let legal = |seat, excluded| super::linked_permanent_is_legal(
            &state, &catalog, &entry, seat, &requirement(excluded), creature,
        ).unwrap();
        assert!(legal(OPPONENT, ManaColor::Black));
        assert!(!legal(CASTER, ManaColor::Black));
        assert!(!legal(OPPONENT, ManaColor::Green));
    }

    #[test]
    fn library_searcher_binding_requires_the_committed_own_search_receipt() {
        let (catalog, mut state, source, _) = setup();
        let publish = |state: &mut State, actor, library_owner, searched| {
            events::publish_library_result(state, &catalog, events::CommittedLibraryAction {
                actor, library_owner,
                kind: events::LibraryActionKind::Search { searched, moved: 0, shuffled: true },
                cause: None,
            }).unwrap()
        };
        let search = publish(&mut state, OPPONENT, OPPONENT, true);
        let other_library = publish(&mut state, OPPONENT, CASTER, true);
        let skipped = publish(&mut state, OPPONENT, OPPONENT, false);
        let own = publish(&mut state, CASTER, CASTER, true);
        let recipients = |entry: &StackEntry| Binding::new(&state, &catalog, entry)
            .bind_players(&RecipientRef::ContextPlayer, "searcher");
        let mut entry = make_entry(source, Vec::new());
        entry.trigger_context = TriggerContext::Library { event: search };
        assert!(recipients(&entry).is_err());
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: events::TriggerId(1), cause: search, discovery: None,
        });
        assert_eq!(recipients(&entry).unwrap(), vec![OPPONENT]);
        for event in [other_library, skipped, own] {
            entry.trigger_context = TriggerContext::Library { event };
            entry.trigger_occurrence.as_mut().unwrap().cause = event;
            assert!(recipients(&entry).is_err());
        }
    }

    #[test]
    fn context_player_requires_the_committed_zone_subject_and_receipt() {
        use crate::game::artifacts::{ObjectPredicate, TriggerEvent};
        use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

        let mut card = fixture_def(CREATURE, CardType::Creature);
        for (key, transition) in [("leave", ZoneTiming::Leave), ("enter", ZoneTiming::Enter)] {
            let mut watcher = card.abilities[0].clone();
            watcher.id = format!("{CREATURE}:{key}");
            watcher.kind = AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            };
            watcher.instructions = vec![Operation::Draw { amount: 1 }];
            card.abilities.push(watcher);
        }
        let (catalog, mut state, _, creature) = setup_with_creature(card);
        let leave = events::ZoneProposal::for_object(&state, creature, Zone::Graveyard, None).unwrap();
        let left = events::move_zone(&mut state, &catalog, leave).unwrap();
        let enter = events::ZoneProposal::for_object(
            &state, left.object, Zone::Battlefield, Some(CASTER),
        ).unwrap();
        let entered = events::move_zone(&mut state, &catalog, enter).unwrap();

        // The same card returned under a different controller. Each occurrence
        // must resolve against its own incarnation, even after both moves.
        for (subject, event, controller) in [
            (creature, left.event, OPPONENT),
            (entered.object, entered.event, CASTER),
        ] {
            let waiting = events::waiting_triggers_for_source(&state, subject);
            let [trigger] = waiting.as_slice() else { panic!("expected one bound zone trigger") };
            assert_eq!(trigger.context, TriggerContext::SubscribedZone { subject, event });
            let mut entry = make_entry(subject, Vec::new());
            entry.trigger_context = trigger.context;
            let recipients = |entry: &StackEntry| Binding::new(&state, &catalog, entry)
                .bind_players(&RecipientRef::ContextPlayer, "zone change");
            assert!(recipients(&entry).is_err());
            entry.trigger_occurrence = Some(TriggerReceiptId {
                id: trigger.id,
                cause: trigger.cause,
                discovery: trigger.discovery,
            });
            assert_eq!(recipients(&entry).unwrap(), vec![controller]);
            entry.trigger_context = TriggerContext::SubscribedZone { subject: left.object, event };
            assert!(recipients(&entry).is_err());
            entry.trigger_context = trigger.context;
            entry.trigger_occurrence.as_mut().unwrap().cause =
                if event == left.event { entered.event } else { left.event };
            assert!(recipients(&entry).is_err());
        }
    }

    #[test]
    fn graveyard_owner_loss_tracks_the_original_owner_of_a_stolen_permanent() {
        let (catalog, mut state, source, creature) = setup();
        let leave = events::ZoneProposal::for_object(&state, creature, Zone::Graveyard, None).unwrap();
        let left = events::move_zone(&mut state, &catalog, leave).unwrap();
        let steal = events::ZoneProposal::for_object(&state, left.object, Zone::Battlefield, Some(CASTER)).unwrap();
        let stolen = events::move_zone(&mut state, &catalog, steal).unwrap().object;
        assert_eq!(state.object(stolen).unwrap().controller, CASTER);
        let leave = events::ZoneProposal::for_object(&state, stolen, Zone::Graveyard, None).unwrap();
        let event = events::move_zone(&mut state, &catalog, leave).unwrap().event;
        let mut entry = make_entry(source, vec![]);
        entry.trigger_context = TriggerContext::SubscribedZone { subject: stolen, event };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        let resolve = |entry: &StackEntry| Binding::new(&state, &catalog, entry)
            .bind_players(&RecipientRef::OccurrenceOwner, "owner loss");
        assert_eq!(resolve(&entry).unwrap(), vec![OPPONENT]);
        entry.trigger_context = TriggerContext::SubscribedZone { subject: creature, event };
        assert!(resolve(&entry).is_err());
    }

    #[test]
    fn target_controllers_resolves_group_controllers_and_fails_closed() {
        let (catalog, mut state, stack_source, creature) = setup();
        let recipient = RecipientRef::TargetControllers { group: 0 };

        let mut entry = make_entry(stack_source, vec![Target::Object { object: creature }]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: vec![OPPONENT],
        }];
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(&recipient, "target controllers")
                .unwrap(),
            vec![OPPONENT]
        );

        // Departed controller is skipped.
        state.player_mut(OPPONENT).unwrap().in_game = false;
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(&recipient, "target controllers")
                .unwrap(),
            Vec::<SeatId>::new()
        );
        state.player_mut(OPPONENT).unwrap().in_game = true;

        // Missing group fails closed.
        let err = Binding::new(&state, &catalog, &entry)
            .bind_players(
                &RecipientRef::TargetControllers { group: 3 },
                "target controllers",
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        // Non-object target in the group fails closed.
        let mut player_group_entry =
            make_entry(stack_source, vec![Target::Player { seat: OPPONENT }]);
        player_group_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: Vec::new(),
        }];
        let err = Binding::new(&state, &catalog, &player_group_entry)
            .bind_players(&recipient, "target controllers")
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }

    #[test]
    fn declared_attack_bind_players_targets_defending_player_and_preserves_object_damage() {
        const PLANESWALKER: &str = "91000000-0000-0000-0000-000000000003";
        let mut pw_def = fixture_def(PLANESWALKER, CardType::Planeswalker);
        pw_def.name = "Planeswalker".into();
        pw_def.abilities = vec![
            AbilityDefinition {
                id: format!("{PLANESWALKER}:spell:front"),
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
            },
            AbilityDefinition {
                id: format!("{PLANESWALKER}:entry:loyalty"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(SPELL, CardType::Sorcery),
                fixture_def(CREATURE, CardType::Creature),
                pw_def,
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-declared-attack-bind-players".into(),
                seed: 23,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: PLANESWALKER.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let attacker_id = state.objects_in(CASTER, Zone::Battlefield)[0];
        let attacker = state.card(attacker_id).unwrap().reference();
        let pw_id = state.objects_in(OPPONENT, Zone::Battlefield)[0];
        let pw = state.card(pw_id).unwrap().reference();

        let attacked_pw = AttackedPermanent {
            object: pw,
            kind: AttackedPermanentKind::Planeswalker,
        };
        state.begin_player_turn(CASTER).unwrap();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            CASTER,
            &[AttackAssignment {
                attacker,
                defender: OPPONENT,
                permanent: Some(attacked_pw),
            }],
        )
        .unwrap();
        let declaration = combat::attack_scope_receipt(&state).unwrap();
        let mut entry = make_entry(stack_source, Vec::new());
        entry.trigger_context = TriggerContext::Attack {
            declaration,
            member: 0,
            attacker,
            recipient: AttackRecipient::Object(AttackedObject {
                permanent: attacked_pw,
                defending_player: OPPONENT,
            }),
        };

        let defenders = [RecipientRef::Battlefield { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer),
            types_all: vec![CardType::Creature],
            ..Default::default()
        }}];
        let guard = state.battlefield().find(|card| card.definition == CREATURE
            && card.controller == OPPONENT).unwrap().reference();
        assert_eq!(Binding::new(&state, &catalog, &entry).bind_damage_targets(&defenders).unwrap(),
                   vec![crate::game::events::DamageTarget::Object(guard)]);
        assert!(Binding::new(&state, &catalog, &make_entry(stack_source, vec![]))
            .bind_damage_targets(&defenders).is_err());

        let mut triggered = entry.clone();
        triggered.object.source = Some(attacker);
        triggered.object.kind = crate::game::scheduler::StackKind::TriggeredAbility;
        triggered.trigger_source_damage = events::damage_source_for_object(&state, &catalog, attacker).unwrap();
        triggered.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: declaration, discovery: Some(EventId(declaration.0 + 1)),
        });
        let damage = crate::game::artifacts::effect_operands::CanonicalEffect::DamageToDefendingPlayer {
            amount: crate::game::artifacts::quantity::AmountExpr::Fixed(1),
        };
        let Some(canonical::PreparedCanonicalEffect::Damage(proposals)) =
            canonical::prepare(&state, &catalog, &triggered, &damage, Some(declaration)).unwrap()
        else { panic!("missing defending player damage"); };
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].target, DamageTarget::Player(OPPONENT));

        // Player-scoped consumers (LifeBatch / Campaign of Vengeance / Agate-Blade Assassin)
        // receive the defending player even when attacking a planeswalker (CR 508.5).
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(
                    &RecipientRef::DeclaredAttack,
                    "life loss requires an affected player",
                )
                .unwrap(),
            vec![OPPONENT]
        );
        // General recipient binding (Hellrider damage) still preserves the planeswalker object.
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind(&RecipientRef::DeclaredAttack)
                .unwrap(),
            vec![super::Recipient::Object(pw)]
        );

        // Phasing out the planeswalker stops object binding. Because
        // `combat::attack_recipient` returns `None` for non-live attacked permanents,
        // `bind_players` also observes `None` here while preserving the defending-player
        // projection for any live planeswalker/battle attack above.
        state.object_mut(pw).unwrap().phased_out = true;
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(
                    &RecipientRef::DeclaredAttack,
                    "life loss requires an affected player",
                )
                .unwrap(),
            Vec::<SeatId>::new()
        );
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind(&RecipientRef::DeclaredAttack)
                .unwrap(),
            Vec::<super::Recipient>::new()
        );
        state.object_mut(pw).unwrap().phased_out = false;

        // Departed defending player yields an empty seat list.
        state.player_mut(OPPONENT).unwrap().in_game = false;
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(
                    &RecipientRef::DeclaredAttack,
                    "life loss requires an affected player",
                )
                .unwrap(),
            Vec::<SeatId>::new()
        );
    }

    #[test]
    fn grouped_damage_binds_only_the_target_players_live_permanents() {
        use crate::game::artifacts::{ObjectPredicate, object_predicate::ControllerSeatBinding};
        let (catalog, mut state, source, creature) = setup();
        let recipients = vec![RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                controller_seat: Some(ControllerSeatBinding::TargetPlayer), ..Default::default()
            },
        }];
        let entry = make_entry(source, vec![Target::Player { seat: OPPONENT }]);
        let controlled = make_entry(source, vec![Target::Player { seat: CASTER }]);
        let bind = |state: &State, entry: &StackEntry| {
            Binding::new(state, &catalog, entry).bind_damage_targets(&recipients).unwrap()
        };
        assert_eq!(bind(&state, &entry), [DamageTarget::Player(OPPONENT), DamageTarget::Object(creature)]);
        assert_eq!(bind(&state, &controlled), [DamageTarget::Player(CASTER)]);
        state.object_mut(creature).unwrap().phased_out = true;
        assert_eq!(bind(&state, &entry), [DamageTarget::Player(OPPONENT)]);
    }

    #[test]
    fn graveyard_token_owner_uses_exact_departure_not_current_controller() {
        let (catalog,mut state,source,object) = setup();
        let owner = RecipientRef::TargetOwner { slot:0 };
        let entry = make_entry(source,vec![Target::Object { object }]);
        assert!(token_controllers(&state,&catalog,&entry,Some(&owner)).is_err());
        let grave = state.move_object(object,Zone::Graveyard,None).unwrap();
        let entry = make_entry(source,vec![Target::Object { object:grave }]);
        assert!(token_controllers(&state,&catalog,&entry,Some(&owner)).is_err());
        let proposal = ZoneProposal::for_object(&state,grave,Zone::Exile,None).unwrap();
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_change(
            &state,&catalog,vec![proposal]).unwrap() else { panic!("unexpected replacement") };
        events::commit_zone_change_with_demands(&mut state,&catalog,draft,
            std::collections::BTreeMap::from([(grave,events::DepartureDemand::default())])).unwrap();
        assert_eq!(token_controllers(&state,&catalog,&entry,Some(&owner)).unwrap(),vec![OPPONENT]);
    }

    #[test]
    fn target_owner_binding_uses_live_owner_when_unmoved_and_fails_closed_on_player_or_stale() {
        let (catalog, mut state, source, creature) = setup();
        // Transfer control so controller (CASTER) != owner (OPPONENT).
        state.object_mut(creature).unwrap().controller = CASTER;
        let entry = make_entry(source, vec![Target::Object { object: creature }]);
        assert_eq!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(
                    &RecipientRef::TargetOwner { slot: 0 },
                    "owner choice requires a player",
                )
                .unwrap(),
            vec![OPPONENT]
        );

        // Player target fails closed when no prior zone receipt exists.
        let player_entry = make_entry(source, vec![Target::Player { seat: OPPONENT }]);
        assert!(
            Binding::new(&state, &catalog, &player_entry)
                .bind_players(
                    &RecipientRef::TargetOwner { slot: 0 },
                    "owner choice requires a player",
                )
                .is_err()
        );

        // Phased-out / stale target fails closed when no prior zone receipt exists.
        state.object_mut(creature).unwrap().phased_out = true;
        assert!(
            Binding::new(&state, &catalog, &entry)
                .bind_players(
                    &RecipientRef::TargetOwner { slot: 0 },
                    "owner choice requires a player",
                )
                .is_err()
        );
    }
}
