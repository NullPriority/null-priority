//! Standalone `execute_grant_cast_permission` body moved from
//! `rules-runtime/src/game/effects/cast_permissions_grant.rs` into
//! `np-rules-effects-permissions`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::instruction::{
    CastPermissionGrant, LinkedDeathCastPhase, TemporaryCastTimingScope,
};
use np_card_program::artifacts::RecipientRef;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

/// Host callbacks required by [`execute_grant_cast_permission`].
pub trait CastPermissionGrantHost {
    fn current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error>;
    fn declared_attack_defending_player(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error>;
    fn bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error>;
    fn engage_creature_cast_lock_this_turn(&self, state: &mut State, actor: SeatId);
    fn engage_spell_cast_lock_this_turn(&self, state: &mut State, actor: SeatId);
    fn engage_noncreature_cast_lock_this_turn(&self, state: &mut State, actor: SeatId);
    fn grant_temporary_cast_timing(
        &self,
        state: &mut State,
        actor: SeatId,
        scope: TemporaryCastTimingScope,
        chosen_subtype: Option<String>,
        until_controller_next_turn: bool,
    ) -> Result<(), Error>;
    fn grant_graveyard_play_with_exile(
        &self,
        state: &mut State,
        actor: SeatId,
    ) -> Result<(), Error>;
    fn grant_graveyard_cast_with_exile(
        &self,
        state: &mut State,
        actor: SeatId,
    ) -> Result<(), Error>;
    fn grant_current_legendary_graveyard_cards(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error>;
    fn grant_one_owned_graveyard_creature_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error>;
    fn publish_graveyard_flashback(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        chosen: Option<ObjectRef>,
    ) -> Result<bool, Error>;
    fn grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        obey_timing_rules: bool,
    ) -> Result<(), Error>;
    fn grant_library_top_life_play_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error>;
    fn grant_linked_exile_creature_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error>;
}

fn execute_bound_cast_prohibition(
    host: &dyn CastPermissionGrantHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    grant: &CastPermissionGrant,
) -> Result<crate::EffectProgress, Error> {
    if state.turn_sequence() == 0 {
        return Err(crate::invalid_state(
            "temporary cast prohibition requires an active turn",
        ));
    }
    let (player, creatures) = match grant {
        CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { creature_only } => (
            match host.current_bound_target(state, entry, 0)? {
                Some(Target::Player { seat }) => Some(seat),
                None => None,
                _ => {
                    return Err(crate::invalid_state(
                        "cast prohibition lost its announced player",
                    ))
                }
            },
            *creature_only,
        ),
        CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn => {
            (host.declared_attack_defending_player(state, entry)?, false)
        }
        CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn => (
            host.bound_player(state, catalog, entry, &RecipientRef::TargetController { slot: 0 })?,
            false,
        ),
        _ => {
            return Err(crate::invalid_state(
                "unsupported bound casting prohibition",
            ))
        }
    };
    let Some(player) = player.filter(|seat| state.player(*seat).is_ok_and(|candidate| candidate.in_game))
    else {
        return Ok(crate::completed(false));
    };
    if creatures {
        host.engage_creature_cast_lock_this_turn(state, player);
    } else {
        host.engage_spell_cast_lock_this_turn(state, player);
    }
    Ok(crate::completed(true))
}

/// Execute non-zone-change `Operation::GrantCastPermission` variants.
///
/// `LinkedSubtypeDeathCast { phase: Exile }` runs through the ordinary
/// `start_zone_change` / `finish_zone_change` pipeline in `effects.rs`.
pub fn execute_grant_cast_permission(
    host: &dyn CastPermissionGrantHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    grant: &CastPermissionGrant,
) -> Result<crate::EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(crate::invalid_state(
            "grant_cast_permission requires artifact schema 6",
        ));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(crate::completed(false));
    }
    match grant {
        CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { .. }
        | CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn
        | CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn => {
            execute_bound_cast_prohibition(host, state, catalog, entry, grant)
        }
        CastPermissionGrant::ProhibitOpponentSpellsThisTurn
        | CastPermissionGrant::ProhibitOpponentNoncreatureSpellsThisTurn
        | CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn => {
            if state.turn_sequence() == 0 {
                return Err(crate::invalid_state(
                    "temporary casting prohibition requires an active turn",
                ));
            }
            let everyone = matches!(
                grant,
                CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn
            );
            let any_spell = matches!(grant, CastPermissionGrant::ProhibitOpponentSpellsThisTurn);
            let players: Vec<_> = state
                .players()
                .iter()
                .filter(|p| p.in_game && (everyone || p.id != actor))
                .map(|p| p.id)
                .collect();
            for player in players {
                if any_spell {
                    host.engage_spell_cast_lock_this_turn(state, player);
                } else {
                    host.engage_noncreature_cast_lock_this_turn(state, player);
                }
            }
            Ok(crate::completed(true))
        }
        CastPermissionGrant::TemporaryTiming {
            scope,
            until_controller_next_turn,
        } => {
            let chosen_subtype = if *scope == TemporaryCastTimingScope::NextChosenType {
                let Some(source) = entry.object.source else {
                    return Ok(crate::completed(true));
                };
                let Some(chosen) = state.chosen_creature_type(source).map(str::to_owned) else {
                    return Ok(crate::completed(true));
                };
                Some(chosen)
            } else {
                None
            };
            host.grant_temporary_cast_timing(
                state,
                actor,
                *scope,
                chosen_subtype,
                *until_controller_next_turn,
            )
            .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::OwnedGraveyardTurnWithExile => {
            host.grant_graveyard_play_with_exile(state, actor)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::OwnedGraveyardCastTurnWithExile => {
            host.grant_graveyard_cast_with_exile(state, actor)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards => {
            let changed = host
                .grant_current_legendary_graveyard_cards(state, catalog, actor)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(changed))
        }
        CastPermissionGrant::OneOwnedGraveyardCreature => {
            let Some(source) = entry.object.source else {
                return Ok(crate::completed(false));
            };
            host.grant_one_owned_graveyard_creature_cast(state, actor, source)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::GrantOwnGraveyardFlashback { target } => {
            let chosen = if let Some(slot) = target {
                let Some(Target::Object { object }) =
                    host.current_bound_target(state, entry, usize::from(*slot))?
                else {
                    return Ok(crate::completed(false));
                };
                Some(object)
            } else {
                None
            };
            host.publish_graveyard_flashback(state, catalog, entry, chosen)
                .map(crate::completed)
        }
        CastPermissionGrant::OwnedGraveyardCard { target, types_any } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Ok(crate::completed(false));
            };
            let Ok(card) = state.object(*object) else {
                return Ok(crate::completed(false));
            };
            if card.zone != Zone::Graveyard || card.owner != actor || card.face_down {
                return Ok(crate::completed(false));
            }
            let Some(card_def) = catalog.card(&card.definition) else {
                return Ok(crate::completed(false));
            };
            if !types_any.iter().any(|&ty| card_def.has_type(ty)) {
                return Ok(crate::completed(false));
            }
            host.grant_resolution_graveyard_cast(
                state, actor, *object, false, false, false, false, false, true,
            )
            .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::LibraryTopLifePlayTurn => {
            let Some(source) = entry.object.source else {
                return Ok(crate::completed(false));
            };
            host.grant_library_top_life_play_turn(state, actor, source)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::LinkedSubtypeDeathCast {
            phase: LinkedDeathCastPhase::Grant,
            ..
        } => {
            let Some(source) = entry.object.source else {
                return Ok(crate::completed(false));
            };
            host.grant_linked_exile_creature_cast(state, actor, source)
                .map_err(|error| crate::effect_error(entry, error))?;
            Ok(crate::completed(true))
        }
        CastPermissionGrant::LinkedSubtypeDeathCast {
            phase: LinkedDeathCastPhase::Exile,
            ..
        } => Err(crate::invalid_state(
            "linked subtype death exile must execute via start_zone_change",
        )),
    }
}
