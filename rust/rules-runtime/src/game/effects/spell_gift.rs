//! Receipt-backed promise and delivery for a spell that gives an opponent a tapped token.

use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, ManaColor, Operation,
    cost::{CostSpec, GiftCostSpec, GiftKind},
    instruction::{DelayedScheduleTiming, LinkedBlinkSubject, LinkedExileSubject},
};
use crate::game::effects::{EffectProgress, completed, invalid_state, resolution_ability, tokens};
use crate::game::scheduler::{StackEntry, copied_choices::paid_or_inherited_gift};
use crate::game::state::{ExileLinkLifetime, State};
use crate::game::wire::Error;

pub(crate) use np_card_program::vocabulary::spell_gift::fish_token;

pub(crate) use np_card_program::vocabulary::spell_gift::admitted;

pub(super) fn deliver(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &crate::game::artifacts::CardId,
) -> Result<EffectProgress, Error> {
    let ability = resolution_ability(catalog, entry)?.ok_or_else(|| invalid_state("Gift lost its spell"))?;
    if !admitted(catalog, ability, token) {
        return Err(invalid_state("Gift changed its admitted spell or token"));
    }
    let Some(recipient) = paid_or_inherited_gift(catalog, state, entry)? else { return Ok(completed(false)); };
    if !state.player(recipient).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    let created = tokens::create_with_flags(
        state, catalog, entry, token, recipient, 1, true, false, None, false,
    )?;
    Ok(completed(!created.is_empty()))
}

pub(super) fn skip_return(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming,
) -> Result<bool, Error> {
    if timing != DelayedScheduleTiming::LinkedReturnNextEndStep
        || !resolution_ability(catalog, entry)?.is_some_and(|ability| fish_token(ability).is_some())
        || paid_or_inherited_gift(catalog, state, entry)?.is_none()
    {
        return Ok(false);
    }
    if let Some(source) = entry.object.source {
        state.drain_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect);
    }
    Ok(true)
}
