//! Stage a real land play without consuming its quota or scoped permission.

use super::{PriorityContext, definition, live_player, reject};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{
    EventKind, ZoneContinuation, ZoneDraft, ZoneProgress, ZoneProposal,
    commit_permitted_zone_change, commit_zone_change, prepare_zone_change,
};
use crate::game::state::{Card, ObjectRef, PlayPermissionId, Player, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Persist only the exact live grant ID. State re-prepares it against its
/// current ledger on the actual commit, including entry-choice continuations.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LandAnnouncement {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub permission: Option<PlayPermissionId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PendingLandPlay {
    pub announcement: LandAnnouncement,
    pub continuation: ZoneContinuation,
}

pub(super) fn prepare_land_play(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<(LandAnnouncement, ZoneProgress), Error> {
    let grant = land_announcement(state, catalog, actor, context, source)?;
    let proposal = ZoneProposal::for_object(state, source, Zone::Battlefield, Some(actor))?;
    let progress = prepare_zone_change(state, catalog, vec![proposal])?;
    Ok((grant, progress))
}

pub(crate) fn commit_land_play(
    state: &mut State,
    catalog: &Catalog,
    context: PriorityContext,
    announcement: LandAnnouncement,
    ready: ZoneDraft,
) -> Result<EventKind, Error> {
    let current = land_announcement(
        state,
        catalog,
        announcement.actor,
        context,
        announcement.source,
    )?;
    if current != announcement {
        return Err(reject(
            "Land-play grant changed before it could be committed",
        ));
    }
    state.clear_mana_reversibility(current.actor)?;
    let arrivals = if let Some(id) = current.permission {
        let prepared = state.prepare_play_permission(current.actor, current.source, id)?;
        let consumed = state.consume_play_permission(prepared)?;
        commit_permitted_zone_change(state, catalog, ready, consumed)?
    } else {
        commit_zone_change(state, catalog, ready)?
    };
    let [arrival] = arrivals.as_slice() else {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Land play did not produce one exact entry receipt",
        ));
    };
    if arrival.previous != current.source || arrival.destination != Zone::Battlefield {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Committed entry does not match its land announcement",
        ));
    }
    state.spend_land_play(current.actor)?;
    Ok(EventKind::LandPlayed {
        seat: current.actor,
        land: arrival.object,
    })
}

fn land_announcement(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<LandAnnouncement, Error> {
    let player = live_player(state, actor)?;
    let card = state.object(source)?;
    let printed = definition(catalog, card)?;
    eligible_land_play(state, player, context, card, printed)
        .ok_or_else(|| reject("The selected land cannot be played in this window"))
}

pub(super) fn eligible_land_play(
    state: &State,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &crate::game::artifacts::CardDefinition,
) -> Option<LandAnnouncement> {
    if !context.sorcery_timing()
        || player.land_plays_remaining == 0
        || card.physical.is_none()
        || card.face_down
        || !printed.has_type(CardType::Land)
    {
        return None;
    }
    let actor = player.id;
    let source = card.reference();
    let permission = match card.zone {
        Zone::Hand if card.owner == actor => None,
        Zone::Exile => Some(state.play_permission(actor, source)?.id),
        _ => return None,
    };
    Some(LandAnnouncement {
        actor,
        source,
        permission,
    })
}
