//! Evaluate typed quantities at the current instruction, with authenticated fallbacks.

use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead};
use crate::game::events::{self, PaidDepartureKind, QuantityDemand};
use crate::game::layers::{self, MatchContext, ReadStage};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

pub(super) fn magnitude(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expr: &AmountExpr,
) -> Result<u32, Error> {
    let value = match expr {
        AmountExpr::Fixed(value) => *value,
        AmountExpr::SourceStat {
            characteristic,
            read,
        } => {
            let source = entry
                .object
                .source
                .ok_or_else(|| invalid_state("source quantity has no exact source"))?;
            let current = layers::read_source_stat(state, catalog, source, *characteristic)?;
            current
                .or_else(|| {
                    if *read != ObjectRead::CurrentOrDeparture {
                        return None;
                    }
                    events::departure(state, source)
                        .and_then(|receipt| {
                            receipt.quantity(&QuantityDemand::SourceStat(*characteristic))
                        })
                        .and_then(|seal| seal.value)
                })
                .ok_or_else(|| {
                    invalid_state("source quantity lacks current or required departure facts")
                })?
        }
        AmountExpr::PublicQuery { quantity, read } => {
            let context = MatchContext {
                controller: entry.object.controller,
                source: entry.object.source,
            };
            let stage = if quantity.needs_completed_stats() {
                ReadStage::Complete
            } else {
                ReadStage::StablePublic
            };
            let current = layers::read_quantity(state, catalog, quantity, context, stage)?;
            current
                .or_else(|| {
                    if *read != ObjectRead::CurrentOrDeparture {
                        return None;
                    }
                    events::departure(state, entry.object.source?)
                        .and_then(|receipt| {
                            receipt.quantity(&QuantityDemand::AttachedQuery(quantity.clone()))
                        })
                        .and_then(|seal| seal.value)
                })
                .ok_or_else(|| {
                    invalid_state("public quantity lacks current or required departure facts")
                })?
        }
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot,
            characteristic,
        }) => {
            let paid = entry
                .paid_cost
                .as_ref()
                .ok_or_else(|| invalid_state("paid quantity lacks a cost receipt"))?;
            let object = paid
                .object_for_slot(*slot)
                .ok_or_else(|| invalid_state("paid quantity lacks its exact object slot"))?;
            let receipt = events::paid_departure(
                state,
                object.object,
                object.departure_event,
                entry.object.controller,
                entry
                    .object
                    .program
                    .ability
                    .as_deref()
                    .ok_or_else(|| invalid_state("paid quantity lacks an ability"))?,
                *slot,
                PaidDepartureKind::Sacrifice,
            )
            .map_err(|error| effect_error(entry, error))?;
            receipt
                .quantity(&QuantityDemand::SourceStat(*characteristic))
                .and_then(|seal| seal.value)
                .or_else(|| {
                    receipt.effective().and_then(|facts| match characteristic {
                        EffectiveStat::Power => facts.power,
                        EffectiveStat::Toughness => facts.toughness,
                    })
                })
                .ok_or_else(|| {
                    invalid_state("paid quantity lacks its pre-sacrifice characteristic")
                })?
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            if costs.x_units == 0 {
                return Err(invalid_state("X amount lacks its authored variable cost"));
            }
            return declaration
                .announced_x
                .ok_or_else(|| invalid_state("X quantity is missing its announced value"));
        }
        AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            characteristic,
        }) => {
            let departure = super::bindings::prior_zone_target(state, entry, usize::from(*slot))?;
            departure
                .quantity(&events::QuantityDemand::SourceStat(*characteristic))
                .and_then(|sealed| sealed.value)
                .ok_or_else(|| invalid_state("prior zone result has no authorized retained stat"))?
        }
        AmountExpr::Captured(_) => {
            return Err(Error::unsupported(
                "resolution.effect_amount.captured",
                entry
                    .object
                    .program
                    .ability
                    .as_deref()
                    .unwrap_or(&entry.object.program.card),
                "announced and paid cast quantity need their exact authorized input",
            ));
        }
    };
    // Damage, life magnitude and token counts use zero for negative results.
    Ok(value.max(0) as u32)
}
