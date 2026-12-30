//! Bind authored zone-result operands without another zone mutation path.

use super::{effect_error, invalid_state, resolution_ability};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::events::{self, DepartureDemand, QuantityDemand, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};
use std::collections::BTreeMap;

/// The admissible follower of this ordinary zone operation identifies the
/// exact proposal whose pre-move characteristics the event owner must retain.
pub(super) fn departure_demands(
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error> {
    let Some(path) = path.filter(|path| path.children().is_empty()) else {
        return Ok(BTreeMap::new());
    };
    let Some(ability) = resolution_ability(catalog, entry)? else {
        return Ok(BTreeMap::new());
    };
    let body = crate::game::actions::bound_ability_body(ability, entry.paid_cost.as_ref())?;
    let [
        Operation::Exile { target },
        Operation::GainLifeAmount {
            recipient: RecipientRef::TargetController { slot },
            amount:
                AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                    slot: stat_slot,
                    characteristic,
                }),
        },
        ..,
    ] = body.instructions.get(path.root()..).unwrap_or_default()
    else {
        return Ok(BTreeMap::new());
    };
    if target != slot || slot != stat_slot {
        return Err(invalid_state(
            "prior zone result references a different target",
        ));
    }
    let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
        return Err(invalid_state("zone result demand has no announced object"));
    };
    Ok(BTreeMap::from([(
        *object,
        DepartureDemand {
            quantities: vec![QuantityDemand::SourceStat(*characteristic)],
            ..DepartureDemand::default()
        },
    )]))
}

pub(super) fn reanimate(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
) -> Result<(), Error> {
    let actor = entry.object.controller;
    let proposal = ZoneProposal::for_object(state, object, Zone::Battlefield, Some(actor))
        .map_err(|error| effect_error(entry, error))?;
    if proposal.origin != Zone::Graveyard || proposal.owner != actor {
        return Err(invalid_state(
            "reanimation lost its checked own graveyard target",
        ));
    }
    events::move_zone(state, catalog, proposal).map_err(|error| effect_error(entry, error))?;
    Ok(())
}
