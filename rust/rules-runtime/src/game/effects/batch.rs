//! Bind scoped operands and pass proposed changes to their canonical owner.

pub(super) mod allocated;
pub(super) mod canonical;

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::effect_operands::Magnitude;
use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef};
use crate::game::artifacts::{CardType, Catalog, CounterKind, Keyword};
use crate::game::combat::creature_damage::{CreatureDamageMode, prepare_creature_damage};
use crate::game::events::{
    self, DamageProposal, DamageSource, DamageTarget, EventId, ZoneProposal,
};
use crate::game::layers::{self, CharacteristicFacts, MatchContext};
use crate::game::scheduler::{self, StackEntry};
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

fn grouped_excess_threshold(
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
                let receipt =
                    bindings::prior_zone_target(self.state, self.entry, usize::from(*slot))?;
                self.player(receipt.before.owner)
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
            RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::ContextPlayer
            | RecipientRef::OpponentGroup { .. }
            | RecipientRef::TargetControllers { .. }
            | RecipientRef::HandOfTarget { .. }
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
        }
    }

    pub(super) fn bind_players(
        &self,
        recipient: &RecipientRef,
        non_player_error: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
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
        let mut targets = Vec::new();
        for scope in scopes {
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

pub(super) fn destruction_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &DestructionBatch,
) -> Result<Vec<ZoneProposal>, Error> {
    if !batch.has_closed_recipients() {
        return Err(invalid_state("destruction lacks a supported object scope"));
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
    use super::{token_controller, token_controllers};
    use crate::game::artifacts::recipient::RecipientRef;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog,
        ManaColor, ManaCost, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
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
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(SPELL, CardType::Sorcery),
                fixture_def(CREATURE, CardType::Creature),
            ],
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
}
