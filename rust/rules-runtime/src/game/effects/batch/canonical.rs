//! Bind Catalog-normalized operands through the single recipient/event path.

use super::{Binding, destruction_event_proposals, uniform_damage_proposals};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::effect_operands::{
    CanonicalEffect, DamageAuthority, LifeOperand, Magnitude,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::CompanionGain;
use crate::game::combat::creature_damage::prepare_creature_damage;
use crate::game::effects::{amounts, bindings};
use crate::game::events::{self, DamageProposal, EventId, LifeGainPlan};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub(crate) enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(events::LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    Destruction(Vec<events::DestructionProposal>),
}

fn gain_cause(binding: &Binding<'_>, amount: &Magnitude) -> Result<Option<EventId>, Error> {
    match amount {
        Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            ..
        })) => Ok(Some(
            bindings::prior_zone_target(binding.state, binding.entry, usize::from(*slot))?.event,
        )),
        _ => Ok(None),
    }
}

fn companion_gain(binding: &Binding<'_>, companion: &CompanionGain) -> Result<LifeGainPlan, Error> {
    match companion {
        CompanionGain::None => Ok(LifeGainPlan::None),
        CompanionGain::Simultaneous { amount, recipient } => {
            let amount = amounts::magnitude(binding.state, binding.catalog, binding.entry, amount)?;
            Ok(binding
                .controller(recipient)?
                .map_or(LifeGainPlan::None, |seat| LifeGainPlan::Fixed {
                    seat,
                    amount,
                }))
        }
        CompanionGain::CommittedLoss { recipient } => Ok(binding
            .controller(recipient)?
            .map_or(LifeGainPlan::None, |seat| LifeGainPlan::ActualLossSum {
                seat,
            })),
    }
}

pub(crate) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &CanonicalEffect,
    cause: Option<EventId>,
) -> Result<Option<PreparedCanonicalEffect>, Error> {
    let binding = Binding::new(state, catalog, entry);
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
            let amount = binding.magnitude(&operand.amount)?;
            if amount == 0 {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let targets = binding.bind_damage_targets(&operand.recipients)?;
            if targets.is_empty() {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let source = binding.source()?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                source, targets, amount,
            )))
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
        CanonicalEffect::Draw { amount, recipient } => binding
            .controller(recipient)?
            .map(|seat| PreparedCanonicalEffect::Draw {
                seat,
                amount: *amount,
            }),
        CanonicalEffect::Life(LifeOperand::Gain { amount, recipient }) => {
            let gain = binding
                .controller(recipient)?
                .map_or(Ok(LifeGainPlan::None), |seat| {
                    binding
                        .magnitude(amount)
                        .map(|amount| LifeGainPlan::Fixed { seat, amount })
                })?;
            // Preserve old scalar gain attribution, including historical
            // records without an occurrence cause or physical source seal.
            let source = bindings::source_facts(state, catalog, entry)?;
            let cause = gain_cause(&binding, amount)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source,
                losses: Vec::new(),
                gain,
                cause,
            }))
        }
        CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount,
            recipients,
            gain: companion,
        }) => {
            let amount = binding.magnitude(amount)?;
            let losses = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?
                .into_iter()
                .map(|seat| (seat, amount))
                .collect();
            let gain = companion_gain(&binding, companion)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain,
                cause,
            }))
        }
        CanonicalEffect::Destruction(operand) => Some(PreparedCanonicalEffect::Destruction(
            destruction_event_proposals(state, catalog, entry, operand, cause)?,
        )),
        CanonicalEffect::Other => None,
    })
}
