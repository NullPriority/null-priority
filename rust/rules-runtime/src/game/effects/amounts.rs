//! Evaluate typed quantities at the current instruction, with authenticated fallbacks.

use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryQuantity, QueryReduction,
};
use crate::game::events::{self, PaidDepartureKind, QuantityDemand};
use crate::game::layers::{self, ReadStage};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

/// Resolution-time snapshot receipt for a typed public quantity read.
/// Preserves the signed raw value alongside the CR 107.1b clamped magnitude.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct QuantitySnapshot {
    pub(super) raw: i32,
    pub(super) magnitude: u32,
    pub(super) from_departure: bool,
    pub(super) stage: ReadStage,
}

pub(super) fn snapshot_public_query(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QueryQuantity,
    read: ObjectRead,
) -> Result<QuantitySnapshot, Error> {
    quantity.validate()?;
    if read == ObjectRead::CurrentOrDeparture && !quantity.can_seal_attachment_count() {
        return Err(invalid_state(
            "only a stable attached count can read a departure quantity",
        ));
    }
    let context = super::match_context(entry);
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    if let Some(raw) = layers::read_quantity(state, catalog, quantity, context, stage)? {
        return Ok(QuantitySnapshot {
            raw,
            magnitude: raw.max(0) as u32,
            from_departure: false,
            stage,
        });
    }
    if read == ObjectRead::CurrentOrDeparture
        && let Some(source) = entry.object.source
        && let Some(raw) = events::departure(state, source)
            .and_then(|receipt| receipt.quantity(&QuantityDemand::AttachedQuery(quantity.clone())))
            .and_then(|seal| seal.value)
    {
        return Ok(QuantitySnapshot {
            raw,
            magnitude: raw.max(0) as u32,
            from_departure: true,
            stage,
        });
    }
    Err(invalid_state(
        "public quantity lacks current or required departure facts",
    ))
}

/// Snapshot a live maximum creature characteristic (e.g., greatest power among
/// creatures you control) at `ReadStage::Complete`, failing closed on any other
/// reduction or invalid domain.
pub(super) fn snapshot_maximum_stat(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QueryQuantity,
) -> Result<QuantitySnapshot, Error> {
    if !matches!(quantity.reduction, QueryReduction::Maximum(_)) {
        return Err(invalid_state(
            "maximum stat snapshot requires a maximum reduction",
        ));
    }
    snapshot_public_query(state, catalog, entry, quantity, ObjectRead::Current)
}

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
            return Ok(snapshot_public_query(state, catalog, entry, quantity, *read)?.magnitude);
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
        AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
            let (costs, _declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            let paid = entry
                .paid_cost
                .as_ref()
                .ok_or_else(|| invalid_state("paid addon quantity has no paid cast receipt"))?;
            return paid.checked_addon_count(Some(costs), *slot);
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
