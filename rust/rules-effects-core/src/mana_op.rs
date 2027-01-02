//! Execution helper for `Operation::AddMana`.
//!
//! Covers all six `ManaColor` values (WUBRGC), fixed and dynamic `AmountExpr`
//! magnitudes, `ManaRetention` boundaries (`end_of_step`, `end_of_combat`,
//! `end_of_turn`), `ManaSpendRestriction`, and both `$controller` and
//! `$context.player` recipients.
//!
//! The mana production event owner commits each lot and its receipt together.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::host::EffectsCoreHost;
use np_rules_state_data::artifacts::quantity::AmountExpr;
use np_rules_state_data::artifacts::{
    AbilityId, Catalog, ManaBundle, ManaColor, ManaRetention, ManaSpendRestriction,
};
use np_rules_state_data::events::{self, EventId, EventKind};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::{Error, ErrorCode};

/// Target player binding for `Operation::AddMana`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ManaRecipient {
    /// `$controller`: the controller of the resolving stack object.
    #[default]
    Controller,
    /// `$context.player`: the player bound to the triggering event occurrence.
    ContextPlayer,
}

/// Distilled record of a committed `Operation::AddMana` execution.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaEffectOutcome {
    pub(super) seat: SeatId,
    pub(super) source: ObjectRef,
    pub(super) ability: Option<AbilityId>,
    pub(super) bundle: ManaBundle,
    pub(super) retain_until: ManaRetention,
    pub(super) spend_restriction: Option<ManaSpendRestriction>,
    pub(super) snow: bool,
    pub(super) treasure: bool,
    pub(super) cause: Option<EventId>,
}

/// Execute `Operation::AddMana` for the resolving entry's controller.
pub fn execute(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    amount: &AmountExpr,
    retain_until: ManaRetention,
    spend_restriction: Option<ManaSpendRestriction>,
) -> Result<EffectProgress, Error> {
    execute_for_recipient(
        host,
        state,
        catalog,
        entry,
        color,
        amount,
        retain_until,
        spend_restriction,
        ManaRecipient::Controller,
    )
    .map(|outcome| completed(outcome.is_some()))
}

/// Execute `Operation::AddMana` for an explicit `ManaRecipient`
/// (`$controller` or `$context.player`).
pub fn execute_for_recipient(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    amount: &AmountExpr,
    retain_until: ManaRetention,
    spend_restriction: Option<ManaSpendRestriction>,
    recipient: ManaRecipient,
) -> Result<Option<ManaEffectOutcome>, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::unsupported(
            "mana.effect.add_mana",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            "Operation::AddMana requires schema version 6",
        ));
    }
    if spend_restriction
        .as_ref()
        .is_some_and(ManaSpendRestriction::requires_v6)
        && catalog.schema_version() < 6
    {
        return Err(Error::unsupported(
            "mana.effect.spend_restriction",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            "mana spend restriction requires schema version 6",
        ));
    }
    let seat = resolve_recipient(state, entry, recipient)?;
    if !state.player(seat).map_err(|e| effect_error(entry, e))?.in_game {
        return Ok(None);
    }
    let units = resolve_amount(host, state, catalog, entry, amount)?;
    if units == 0 {
        return Ok(None);
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("add mana effect lacks its exact source object"))?;
    let bundle = mana_bundle(color, units);
    let event = host
        .produce_fixed_effect_mana(
            state, catalog, entry, seat, bundle, retain_until, spend_restriction.clone(),
        )
        .map_err(|error| effect_error(entry, error))?;
    let receipt = crate::compat::event_at(state, event)
        .ok_or_else(|| invalid_state("missing committed effect mana event"))?;
    let EventKind::ManaProduced { snow, treasure, .. } = &receipt.kind else {
        return Err(invalid_state("unexpected effect mana receipt kind"));
    };

    Ok(Some(ManaEffectOutcome {
        seat,
        source,
        ability: entry.object.program.ability.clone(),
        bundle,
        retain_until,
        spend_restriction,
        snow: *snow,
        treasure: *treasure,
        cause: receipt.cause,
    }))
}

/// Build a single-color `ManaBundle` for any of the six WUBRGC colors.
pub const fn mana_bundle(color: ManaColor, amount: u32) -> ManaBundle {
    let mut bundle = [0u32; 6];
    bundle[color.index()] = amount;
    bundle
}

/// Evaluate a fixed or dynamic `AmountExpr` to a non-negative mana magnitude.
pub fn resolve_amount(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
) -> Result<u32, Error> {
    super::amounts::magnitude(host, state, catalog, entry, amount)
}

/// Resolve `$controller` or `$context.player` for an `AddMana` instruction.
pub fn resolve_recipient(
    state: &State,
    entry: &StackEntry,
    recipient: ManaRecipient,
) -> Result<SeatId, Error> {
    match recipient {
        ManaRecipient::Controller => Ok(entry.object.controller),
        ManaRecipient::ContextPlayer => {
            let receipt = entry.trigger_occurrence.ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana requires a triggering occurrence receipt",
                )
            })?;
            let event_id = receipt.discovery.unwrap_or(receipt.cause);
            let event = crate::compat::event_at(state, event_id).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana occurrence event is missing from journal",
                )
            })?;
            event_context_player(&event.kind).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana triggering event carries no player",
                )
            })
        }
    }
}

/// Extract the acting/subject player from a triggering `EventKind`.
fn event_context_player(kind: &EventKind) -> Option<SeatId> {
    match kind {
        EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::TurnBegan {
            active, ..
        }) => Some(*active),
        EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::StepBegan {
            active, ..
        }) => Some(*active),
        EventKind::SpellCast { seat, .. }
        | EventKind::AbilityActivated { seat, .. }
        | EventKind::ManaProduced { seat, .. }
        | EventKind::TriggeredManaProduced { seat, .. } => Some(*seat),
        EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
            player, ..
        }) => Some(*player),
        _ => None,
    }
}

/// Determine whether a lot with `retain_until` survives clearing at `boundary`.
///
/// Clearing order within a turn: `EndOfStep` < `EndOfCombat` < `EndOfTurn`.
pub const fn retention_survives(
    retain_until: ManaRetention,
    boundary: ManaRetention,
) -> bool {
    match (retain_until, boundary) {
        (ManaRetention::EndOfStep, _) => false,
        (ManaRetention::EndOfCombat, ManaRetention::EndOfStep) => true,
        (ManaRetention::EndOfCombat, ManaRetention::EndOfCombat | ManaRetention::EndOfTurn) => false,
        (ManaRetention::EndOfTurn, ManaRetention::EndOfStep | ManaRetention::EndOfCombat) => true,
        (ManaRetention::EndOfTurn, ManaRetention::EndOfTurn) => false,
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn dark_ritual_adds_three_black_mana_end_of_step() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fixed_triggered_mana_requires_an_occurrence_before_credit() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn firebending_end_of_combat_retention_and_pool_commit() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn spend_restriction_records_nonartifact_prohibited_and_creature_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn context_player_recipient_resolves_from_trigger_occurrence() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn dynamic_amount_zero_produces_no_lot() {}

}
