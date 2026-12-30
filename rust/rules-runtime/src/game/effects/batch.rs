//! Bind scoped operands and pass proposed changes to their canonical owner.

pub(super) mod allocated;
pub(super) mod canonical;

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::effect_operands::Magnitude;
use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef};
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{
    self, DamageProposal, DamageSource, DamageTarget, EventId, ZoneProposal,
};
use crate::game::layers::{self, MatchContext};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};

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
                let Some(Target::Object { object }) =
                    self.entry.object.targets.get(usize::from(*slot))
                else {
                    return Err(invalid_state(
                        "target controller requires its exact announced object",
                    ));
                };
                let controller = match self.state.object(*object) {
                    Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => {
                        card.controller
                    }
                    _ => {
                        let receipt = events::departure(self.state, *object).ok_or_else(|| {
                            self.unsupported(
                                "resolution.target_controller_information",
                                "current or committed target departure is unavailable",
                            )
                        })?;
                        if receipt.before.object != *object
                            || receipt.before.origin != Zone::Battlefield
                        {
                            return Err(invalid_state(
                                "target controller receipt names another prior object",
                            ));
                        }
                        receipt.before.controller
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
                        // Multitype permanents that include Creature use marked damage.
                        // Noncreature damage (planeswalker loyalty / battle defense)
                        // awaits result support in events::damage.
                        if !facts.has_type(CardType::Creature) {
                            return Err(self.unsupported(
                                "damage.result.noncreature",
                                "the declared recipient requires an unsupported damage result",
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
    for object in objects {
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
    // No native card-program carrier installs regeneration in this profile.
    // Retain the authored prohibition in DestructionBatch for a future owner.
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

pub(super) fn token_controller(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: Option<&RecipientRef>,
) -> Result<Option<SeatId>, Error> {
    let recipient = recipient.unwrap_or(&RecipientRef::Controller);
    if !matches!(
        recipient,
        RecipientRef::Controller | RecipientRef::TargetController { .. }
    ) {
        return Err(invalid_state(
            "token creation lacks a supported controller binding",
        ));
    }
    Binding::new(state, catalog, entry).controller(recipient)
}

pub(super) fn bound_player(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Option<SeatId>, Error> {
    Binding::new(state, catalog, entry).controller(recipient)
}
