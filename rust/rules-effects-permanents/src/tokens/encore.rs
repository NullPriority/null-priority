//! CR 702.141a (Encore): create one token copy per living opponent with
//! zone-object haste, a per-turn mandatory attack duty against that opponent,
//! and delayed sacrifice at the beginning of the next end step.

pub use np_rules_state_data::effects::tokens::encore::ForcedAttackTarget;
use super::{CopyPlan, finalize_created_tokens, plan_graveyard_copy, resolve_token_creation_count, verified_graveyard_exile_departure};
use crate::artifacts::instruction::{TokenCleanup, TokenCopyException};
use crate::artifacts::{Catalog, Keyword};
use crate::host::EffectsPermanentsHost;
use crate::{EffectProgress, completed, effect_error, invalid_state};
use crate::scheduler::StackEntry;
use crate::state::{CopiedTokenForm, ObjectKind, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};

pub fn execute_encore_tokens(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "encore_tokens requires catalog schema v6 or newer")); }
    if entry.object.source.is_none() { return Err(invalid_state("encore_tokens requires source provenance")); }
    let Some(receipt) = verified_graveyard_exile_departure(host, state, entry) else { return Err(Error::new(ErrorCode::UnsupportedCapability, "encore_tokens requires a verified paid graveyard-to-exile departure receipt")); };
    let exiled_ref = receipt.arrival;
    let exiled = state.object(exiled_ref).map_err(|e| effect_error(entry, e))?;
    if exiled.zone != Zone::Exile || exiled.kind != ObjectKind::Card || exiled.face_down || exiled.definition != receipt.before.definition {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "encore_tokens departed graveyard card is no longer available in exile"));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|p| p.in_game) { return Ok(completed(false)); }
    let opponents: Vec<SeatId> = state.players.iter().filter(|p| p.id != actor && p.in_game).map(|p| p.id).collect();
    if opponents.is_empty() { return Ok(completed(false)); }
    let form = CopiedTokenForm { definition: exiled.definition.clone(), source: exiled_ref, additional_type: None, exception: Some(TokenCopyException { add_keywords: vec![Keyword::Haste], ..Default::default() }) };
    let CopyPlan::GraveyardCopiedForm(form) = plan_graveyard_copy(host, state, catalog, entry, form)? else { return Err(invalid_state("encore_tokens expected GraveyardCopiedForm copy plan")); };
    let (card_types, subtypes) = catalog.card(&form.definition).map(|d| (d.card_types.clone(), d.subtypes.clone())).unwrap_or_default();
    let per_opponent = resolve_token_creation_count(host, state, catalog, actor, 1, card_types, subtypes)?;
    if per_opponent == 0 { return Ok(completed(false)); }
    let mut created = Vec::new();
    let mut assigned = Vec::new();
    for opponent in opponents {
        for _ in 0..per_opponent {
            let token = host.create_copied_token(state, catalog, actor, actor, form.clone()).map_err(|e| effect_error(entry, e))?;
            created.push(token);
            assigned.push((token, opponent));
        }
    }
    let created = finalize_created_tokens(host, state, catalog, entry, actor, created, false, None, Some(TokenCleanup::SacrificeAtEndStep), false)?;
    let current_turn = state.scheduler.turn.number;
    for (token, defender) in assigned {
        if created.contains(&token) && state.object(token).is_ok_and(|c| c.zone == Zone::Battlefield && c.controller == actor) {
            state.forced_attack_targets.push(ForcedAttackTarget { attacker: token, defender, turn: current_turn });
        }
    }
    Ok(completed(!created.is_empty()))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn encore_creates_hasted_forced_attacker_per_living_opponent_with_end_step_sacrifice() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn encore_skips_eliminated_opponents_and_rolls_end_step_cleanup_past_end_step() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn encore_returns_false_with_zero_living_opponents() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn encore_rejects_missing_paid_departure_source_and_schema_v5() {}

}
