//! Thin shim forwarding to `np_rules_events_core::revealed_payment`.

use super::host_core::RuntimeEventsCoreHost;
use super::EventId;
use crate::game::artifacts::Catalog;
use crate::game::artifacts::cost::{CostSlotId, PaidCostReceipt, PaidObjectCost};
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::Error;

pub(crate) use np_rules_events_core::revealed_payment::{RevealedCreature, verify};

pub(crate) fn commit(
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    source: ObjectRef,
    ability: &str,
    slot: CostSlotId,
    object: ObjectRef,
    require_colorless: bool,
) -> Result<EventId, Error> {
    np_rules_events_core::revealed_payment::commit(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        owner,
        source,
        ability,
        slot,
        object,
        require_colorless,
    )
}
