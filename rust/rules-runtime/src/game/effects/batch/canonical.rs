//! Bind Catalog-normalized operands through the single recipient/event path.

use super::{Binding, Recipient, destruction_proposals};
use crate::game::artifacts::effect_operands::{
    CanonicalEffect, DamageAuthority, LifeOperand, Magnitude,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::CompanionGain;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::combat::creature_damage::prepare_creature_damage;
use crate::game::effects::{amounts, bindings, invalid_state};
use crate::game::events::{self, DamageProposal, DamageTarget, EventId, LifeGainPlan};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub(crate) enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(events::LifeBatch),
    Draw {
        seat: crate::game::state::SeatId,
        amount: u32,
    },
    Destruction(Vec<events::DestructionProposal>),
}

fn magnitude(binding: &Binding<'_>, value: &Magnitude) -> Result<u32, Error> {
    match value {
        Magnitude::Fixed(amount) => Ok(*amount),
        Magnitude::Expression(expr) => {
            amounts::magnitude(binding.state, binding.catalog, binding.entry, expr)
        }
    }
}

pub(crate) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &CanonicalEffect,
    cause: Option<EventId>,
) -> Result<Option<PreparedCanonicalEffect>, Error> {
    let binding = Binding {
        state,
        catalog,
        entry,
    };
    Ok(match effect {
        CanonicalEffect::AllocatedDamage(operand) => Some(PreparedCanonicalEffect::Damage(
            super::allocated::prepare(state, catalog, entry, operand)?,
        )),
        CanonicalEffect::Damage(operand) => {
            match operand.source {
                DamageAuthority::TargetedSource => {
                    bindings::validate_targeted_damage_source(entry)?
                }
                DamageAuthority::TappedSourceController => {
                    bindings::validate_tapped_controller_source(entry)?
                }
                DamageAuthority::DeclaredAttack | DamageAuthority::FixedSetSource => {}
            }
            let amount = magnitude(&binding, &operand.amount)?;
            if amount == 0 {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let mut targets = Vec::new();
            for scope in &operand.recipients {
                for subject in binding.bind(scope)? {
                    targets.push(match subject {
                        Recipient::Player(seat) => DamageTarget::Player(seat),
                        Recipient::Object(object) => {
                            let facts = layers::current_characteristics(state, catalog, object)?
                                .ok_or_else(|| {
                                    invalid_state("normalized damage target lacks current facts")
                                })?;
                            if !facts.has_type(CardType::Creature) {
                                return Err(binding.unsupported(
                                    "damage.result.noncreature",
                                    "the declared recipient requires an unsupported damage result",
                                ));
                            }
                            DamageTarget::Object(object)
                        }
                    });
                }
            }
            if targets.is_empty() {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let source = binding.source()?;
            Some(PreparedCanonicalEffect::Damage(
                targets
                    .into_iter()
                    .map(|target| DamageProposal {
                        source,
                        target,
                        amount,
                        combat: false,
                    })
                    .collect(),
            ))
        }
        CanonicalEffect::CreaturePowerDamage {
            source,
            recipient,
            mode,
        } => {
            let striker =
                bindings::legal_damage_object(state, catalog, entry, usize::from(*source))?;
            let other =
                bindings::legal_damage_object(state, catalog, entry, usize::from(*recipient))?;
            Some(PreparedCanonicalEffect::Damage(prepare_creature_damage(
                state, catalog, striker, other, *mode,
            )?))
        }
        CanonicalEffect::Draw { amount, recipient } => {
            binding
                .controller(recipient)?
                .map(|seat| PreparedCanonicalEffect::Draw {
                    seat,
                    amount: *amount,
                })
        }
        CanonicalEffect::Life(LifeOperand::Gain { amount, recipient }) => {
            let gain = binding
                .controller(recipient)?
                .map_or(Ok(LifeGainPlan::None), |seat| {
                    magnitude(&binding, amount).map(|amount| LifeGainPlan::Fixed { seat, amount })
                })?;
            // Preserve old scalar gain attribution, including historical
            // records without an occurrence cause or physical source seal.
            let source = bindings::source_facts(state, catalog, entry)?;
            let gain_cause = match amount {
                Magnitude::Expression(AmountExpr::Captured(
                    BoundAmountRef::PriorZoneTargetStat { slot, .. },
                )) => Some(bindings::prior_zone_target(state, entry, usize::from(*slot))?.event),
                _ => None,
            };
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source,
                losses: Vec::new(),
                gain,
                cause: gain_cause,
            }))
        }
        CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount,
            recipients,
            gain: companion,
        }) => {
            let amount = magnitude(&binding, amount)?;
            let losses = binding
                .bind(recipients)?
                .into_iter()
                .map(|recipient| match recipient {
                    Recipient::Player(seat) => Ok((seat, amount)),
                    Recipient::Object(_) => Err(invalid_state(
                        "normalized life loss requires an affected player",
                    )),
                })
                .collect::<Result<Vec<_>, _>>()?;
            let gain = match companion {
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
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain,
                cause,
            }))
        }
        CanonicalEffect::Destruction(operand) => Some(PreparedCanonicalEffect::Destruction(
            destruction_proposals(state, catalog, entry, operand)?
                .into_iter()
                .map(|movement| events::DestructionProposal {
                    subject: movement.object,
                    cause: events::DestructionCause::Effect { event: cause },
                    regeneration: operand.regeneration,
                })
                .collect(),
        )),
        CanonicalEffect::Other => None,
    })
}
