//! Tokens controlled by the attacking seat of a committed direct declaration.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{
    AttackRecipient, CardId, Catalog, Error, StackEntry, State, effect_error,
    finalize_created_tokens, require_token, resolve_token_creation_count,
};
use crate::events;
use crate::host::EffectsPermanentsHost;
use crate::{EffectProgress, completed, invalid_state};
use crate::scheduler::{StackKind, Step};
use crate::state::SeatId;

fn original_attack(
    host: &dyn EffectsPermanentsHost,
    state: &State,
    entry: &StackEntry,
) -> Result<(events::EventId, SeatId, SeatId), Error> {
    let committed = host
        .direct_attack_seats(state, entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || (!entry.is_copy
            && !entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == committed.0))
    {
        return Err(invalid_state(
            "declared attacker token is missing its occurrence",
        ));
    }
    Ok(committed)
}

pub fn actor(
    host: &dyn EffectsPermanentsHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let (_, attacker, _) = original_attack(host, state, entry)?;
    Ok(state
        .player(attacker)
        .map_err(invalid_state)?
        .in_game
        .then_some(attacker))
}

pub fn execute(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    attacking: bool,
) -> Result<EffectProgress, Error> {
    let (declaration, attacker, defender) = original_attack(host, state, entry)?;
    if !state.player(attacker).map_err(invalid_state)?.in_game {
        return Ok(completed(false));
    }

    // CR 508.4: an invalid original attack aim leaves the token tapped and
    // nonattacking. It must never choose another defender or a later combat.
    let aim = if attacking
        && state.active_player() == attacker
        && state.player(defender).map_err(invalid_state)?.in_game
        && host.declaration_id(state) == Some(declaration)
        && matches!(
            state.scheduler.turn.step,
            Step::DeclareAttackers | Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat
        ) {
        host.beginning_combat_receipt(state)
            .map(|combat| (combat, AttackRecipient::Player(defender)))
    } else {
        None
    };

    let definition = require_token(catalog, token)?;
    let count = resolve_token_creation_count(
        host,
        state,
        catalog,
        attacker,
        1,
        definition.card_types.clone(),
        definition.subtypes.clone(),
    )?;
    let mut created = Vec::new();
    for _ in 0..count {
        created.push(
            host.create_token(state, token.clone(), attacker)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    let created = finalize_created_tokens(
        host, state, catalog, entry, attacker, created, true, aim, None, false,
    )?;
    Ok(completed(!created.is_empty()))
}
