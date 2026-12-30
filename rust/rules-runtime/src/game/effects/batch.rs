//! Bind scoped operands and pass proposed changes to their canonical owner.

pub(super) mod allocated;
pub(super) mod canonical;

use super::{bindings, effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::recipient::{DestructionBatch, RecipientRef};
use crate::game::events::{self, DamageSource, DamageTarget, ZoneProposal};
use crate::game::layers::{self, MatchContext};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Recipient {
    Player(SeatId),
    Object(ObjectRef),
}

struct Binding<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    entry: &'a StackEntry,
}

impl<'a> Binding<'a> {
    fn unsupported(&self, capability: &str, detail: &str) -> Error {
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

    fn bind(&self, recipient: &RecipientRef) -> Result<Vec<Recipient>, Error> {
        let actor = self.entry.object.controller;
        match recipient {
            RecipientRef::Controller => self.player(actor),
            RecipientRef::AnnouncedTarget { slot } => {
                let Some(target) =
                    bindings::current_bound_target(self.state, self.entry, usize::from(*slot))?
                else {
                    return Ok(Vec::new());
                };
                let bound = match target {
                    Target::Player { seat } => Recipient::Player(seat),
                    Target::Object { object } => Recipient::Object(object),
                    Target::Stack { .. } => {
                        return Err(invalid_state(
                            "a stack item is not a recipient for this instruction",
                        ));
                    }
                };
                Ok(vec![bound])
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
                    bindings::declared_attack_recipient(self.state, self.entry)?.map(|recipient| {
                        match recipient {
                            DamageTarget::Player(seat) => Recipient::Player(seat),
                            DamageTarget::Object(object) => Recipient::Object(object),
                        }
                    });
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

    fn source(&self) -> Result<DamageSource, Error> {
        bindings::source_facts(self.state, self.catalog, self.entry)?.ok_or_else(|| {
            self.unsupported(
                "damage.source.stack_current_or_lki",
                "missing exact current or sealed source",
            )
        })
    }

    fn controller(&self, recipient: &RecipientRef) -> Result<Option<SeatId>, Error> {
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
    let binding = Binding {
        state,
        catalog,
        entry,
    };
    let mut moves = Vec::new();
    for recipient in binding.bind(&batch.recipients)? {
        let Recipient::Object(object) = recipient else {
            return Err(invalid_state("destruction cannot move a player"));
        };
        let facts = layers::current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("destruction recipient lacks current characteristics"))?;
        if facts.zone != Zone::Battlefield {
            return Err(invalid_state(
                "destruction recipient is no longer a permanent",
            ));
        }
        if !facts.has_keyword(crate::game::artifacts::Keyword::Indestructible) {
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
    Binding {
        state,
        catalog,
        entry,
    }
    .controller(recipient)
}

pub(super) fn bound_player(
    state:&State,catalog:&Catalog,entry:&StackEntry,recipient:&RecipientRef,
) -> Result<Option<SeatId>,Error> {
    Binding {state,catalog,entry}.controller(recipient)
}
