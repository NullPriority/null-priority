//! Thin forwarding shim for `np_rules_combat::combat::enlist`.

use super::runtime_host::RuntimeCombatHost;
use crate::game::artifacts::Catalog;
use crate::game::combat::CombatError;
use crate::game::state::State;

pub use np_rules_combat::combat::enlist::{EnlistReceipt, receipt_is_valid};

pub(crate) fn validate_restored(catalog: &Catalog, state: &State) -> Result<(), CombatError> {
    np_rules_combat::combat::enlist::validate_restored(&RuntimeCombatHost, catalog, state)
}
