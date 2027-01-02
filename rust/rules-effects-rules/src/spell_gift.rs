//! Receipt-backed promise and delivery for a spell that gives an opponent a tapped token.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::{
    CardId,
    instruction::DelayedScheduleTiming,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ExileLinkLifetime, SeatId, State};
use np_rules_state_data::wire::Error;
use crate::host::EffectsRulesHost;
use crate::{EffectProgress, completed, invalid_state};

pub use np_card_program::vocabulary::spell_gift::admitted;
pub use np_card_program::vocabulary::spell_gift::fish_token;

pub fn deliver(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    create_token: impl FnOnce(
        &mut State,
        &Catalog,
        &StackEntry,
        &CardId,
        SeatId,
    ) -> Result<bool, Error>,
) -> Result<EffectProgress, Error> {
    let ability = entry
        .object
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
        .ok_or_else(|| invalid_state("Gift lost its spell"))?;
    if !admitted(catalog, ability, token) {
        return Err(invalid_state("Gift changed its admitted spell or token"));
    }
    let Some(recipient) = host.paid_or_inherited_gift(state, catalog, entry)? else {
        return Ok(completed(false));
    };
    if !state.player(recipient).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    let created = create_token(state, catalog, entry, token, recipient)?;
    Ok(completed(created))
}

pub fn skip_return(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    timing: DelayedScheduleTiming,
) -> Result<bool, Error> {
    if timing != DelayedScheduleTiming::LinkedReturnNextEndStep
        || !entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|id| catalog.ability(id))
            .is_some_and(|ability| fish_token(ability).is_some())
        || host.paid_or_inherited_gift(state, catalog, entry)?.is_none()
    {
        return Ok(false);
    }
    if let Some(source) = entry.object.source {
        state
            .exile_links
            .retain(|link| !(link.source == source && link.lifetime == ExileLinkLifetime::LinkedSourceEffect));
    }
    Ok(true)
}
