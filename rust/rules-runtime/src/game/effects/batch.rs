//! Bind scoped operands and pass proposed changes to their canonical owner.

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, RecipientRef,
};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{
    self, DamageProposal, DamageSource, DamageTarget, LifeGainPlan, ZoneProposal,
};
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

pub(super) fn damage_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &DamageBatch,
) -> Result<Vec<DamageProposal>, Error> {
    if !batch.has_closed_groups() {
        return Err(invalid_state(
            "damage groups lack an independent supported recipient shape",
        ));
    }
    let binding = Binding {
        state,
        catalog,
        entry,
    };
    let amount = amounts::magnitude(state, catalog, entry, &batch.amount)?;
    if amount == 0 {
        return Ok(Vec::new());
    }
    let mut targets = Vec::new();
    for group in &batch.recipients {
        for recipient in binding.bind(group)? {
            targets.push(match recipient {
                Recipient::Player(seat) => DamageTarget::Player(seat),
                Recipient::Object(object) => {
                    let facts = layers::current_characteristics(state, catalog, object)?
                        .ok_or_else(|| {
                            invalid_state("damage recipient lacks current characteristics")
                        })?;
                    if !facts.has_type(CardType::Creature) {
                        return Err(binding.unsupported(
                            "damage.result.noncreature",
                            "declared recipient requires an unsupported damage result",
                        ));
                    }
                    DamageTarget::Object(object)
                }
            });
        }
    }
    if targets.is_empty() {
        return Ok(Vec::new());
    }
    let source = binding.source()?;
    Ok(targets
        .into_iter()
        .map(|target| DamageProposal {
            source,
            target,
            amount,
            combat: false,
        })
        .collect())
}

pub(super) fn apply_life(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    batch: &LifeBatch,
    cause: Option<events::EventId>,
) -> Result<(), Error> {
    if !batch.has_closed_recipients() {
        return Err(invalid_state(
            "life batch lacks a supported affected-player scope",
        ));
    }
    let binding = Binding {
        state,
        catalog,
        entry,
    };
    let amount = amounts::magnitude(state, catalog, entry, &batch.amount)?;
    let losses = binding
        .bind(&batch.losers)?
        .into_iter()
        .map(|recipient| match recipient {
            Recipient::Player(seat) => Ok((seat, amount)),
            Recipient::Object(_) => Err(invalid_state("life loss does not affect an object")),
        })
        .collect::<Result<_, _>>()?;
    let gain = match &batch.gain {
        CompanionGain::None => LifeGainPlan::None,
        CompanionGain::Simultaneous { amount, recipient } => {
            let amount = amounts::magnitude(state, catalog, entry, amount)?;
            binding
                .controller(recipient)?
                .map_or(LifeGainPlan::None, |seat| LifeGainPlan::Fixed {
                    seat,
                    amount,
                })
        }
        CompanionGain::CommittedLoss { recipient } => binding
            .controller(recipient)?
            .map_or(LifeGainPlan::None, |seat| LifeGainPlan::ActualLossSum {
                seat,
            }),
    };
    let source = Some(binding.source()?);
    events::apply_life_batch(
        state,
        catalog,
        events::LifeBatch {
            source,
            losses,
            gain,
            cause,
        },
    )
    .map_err(|error| effect_error(entry, error))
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
