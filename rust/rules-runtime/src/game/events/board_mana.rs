//! Thin shim forwarding to np_rules_events_domains::board_mana.

use crate::game::artifacts::activation::BoardManaAmount;
use crate::game::wire::Error;
use crate::game::artifacts::Catalog;
use crate::game::state::{SeatId, State};


pub fn public_board_amount(state: &State, catalog: &Catalog, actor: SeatId, rule: &BoardManaAmount) -> Result<u32, Error> {
    np_rules_events_domains::board_mana::public_board_amount(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, actor, rule)
}
