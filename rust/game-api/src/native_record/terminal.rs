//! Stock v3 projection of a verified native ordinary terminal result.

use std::io;

use _quorune_rules_native::game::{
    events::EventKind,
    scheduler::SchedulerEvent,
    state::{GameResult, SeatId, State, Zone},
    wire::Transition,
};
use serde_json::{Map, Value, json};

use super::{malformed, raw_member, shuffle_counts, unsupported};
use crate::{EncodedCheckpoint, VerifiedCheckpoint};

pub(super) struct ConcessionProjection {
    pub checkpoint: EncodedCheckpoint,
    pub payload: Value,
    pub trace: Vec<Value>,
    pub shuffle_counts: Map<String, Value>,
    pub winner: String,
}

pub(super) fn encode_concession(
    verified: &VerifiedCheckpoint,
    state: &State,
    leaving: SeatId,
    transition: &Transition,
    mut offered: Value,
) -> io::Result<ConcessionProjection> {
    let Some(GameResult::Winner(winner)) = state.result() else {
        return Err(unsupported(
            "no closed stock codec for this terminal result",
        ));
    };
    let [left, ended] = transition.events.as_slice() else {
        return Err(unsupported(
            "legacy concession emitted additional unconverted work",
        ));
    };
    if !matches!(left.kind, EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == leaving)
        || !matches!(ended.kind, EventKind::Scheduler(SchedulerEvent::GameEnded { result: GameResult::Winner(seat) }) if seat == winner)
        || !raw_member::<Vec<Value>>(verified, "stack")?.is_empty()
    {
        return Err(unsupported(
            "legacy concession needs the exact empty-stack terminal roster",
        ));
    }
    let quitter = state.player(leaving).map_err(io::Error::other)?;
    let survivor = state.player(winner).map_err(io::Error::other)?;
    if quitter.in_game
        || !survivor.in_game
        || quitter.mana != [0; 6]
        || state.active_player() != leaving
    {
        return Err(malformed(
            "terminal concession did not commit its actual departing active player",
        ));
    }
    let actor = &quitter.label;
    let winner = &survivor.label;
    let mut players: Map<String, Value> = raw_member(verified, "players")?;
    let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
    let mut history: Value = raw_member(verified, "turn_history")?;
    let mut refs: Map<String, Value> = raw_member(verified, "ref_counters")?;
    let cursor: u64 = raw_member(verified, "event_sequence")?;
    let stamp: u64 = raw_member(verified, "timestamp_sequence")?;
    let life = players[actor]["life"]
        .as_i64()
        .ok_or_else(|| malformed("immediate terminal life"))?;
    if life != i64::from(quitter.life) {
        return Err(malformed(
            "concession changed the actual departing life total",
        ));
    }
    let before_mana = players[actor]["mana_pool"]
        .as_object()
        .ok_or_else(|| malformed("departing mana pool"))?;
    if before_mana
        .values()
        .any(|amount| amount.as_u64() != Some(0))
    {
        return Err(unsupported(
            "terminal v3 mana expiry with unsettled resources",
        ));
    }
    let events = history["events"]
        .as_array_mut()
        .ok_or_else(|| malformed("terminal turn events"))?;
    let mut action_counts = Map::new();
    for event in events.iter().filter(|event| event["actor"] == *actor) {
        let Some(kind @ ("spell_cast" | "land_played")) = event["kind"].as_str() else {
            continue;
        };
        let count = action_counts.get(kind).and_then(Value::as_u64).unwrap_or(0);
        action_counts.insert(
            kind.into(),
            json!(
                count
                    .checked_add(1)
                    .ok_or_else(|| malformed("departed turn count"))?
            ),
        );
    }
    let rows = players
        .get_mut(actor)
        .ok_or_else(|| malformed("departing seat row"))?;
    rows["in_game"] = json!(false);
    for members in rows["zones"]
        .as_object_mut()
        .ok_or_else(|| malformed("departing seat zones"))?
        .values_mut()
    {
        members
            .as_array_mut()
            .ok_or_else(|| malformed("departing zone membership"))?
            .clear();
    }
    let stats = rows["stats"]
        .as_object_mut()
        .ok_or_else(|| malformed("departing seat stats"))?;
    stats.remove("reversible_mana_activations");
    stats.insert(
        "last_active_turn_actions".into(),
        Value::Object(action_counts),
    );

    // Stock v3 assigns terminal wire timestamps in sorted historic-ref order.
    // Verify every such row against the actual native successor before writing.
    let mut departures = Vec::new();
    for card in state.cards() {
        let wire = card
            .legacy_identity()
            .ok_or_else(|| malformed("terminal physical identity"))?;
        let before = cards
            .get(&wire.object_id)
            .ok_or_else(|| malformed("terminal original object"))?;
        let old_zone: Zone =
            serde_json::from_value(before["zone"].clone()).map_err(io::Error::other)?;
        let old_incarnation = before["zone_change_counter"]
            .as_u64()
            .ok_or_else(|| malformed("terminal original incarnation"))?;
        if card.owner != leaving || old_zone == Zone::Outside {
            let controller = &state
                .player(card.controller)
                .map_err(io::Error::other)?
                .label;
            if old_zone != card.zone
                || old_incarnation != u64::from(card.incarnation)
                || before["controller"] != *controller
            {
                return Err(unsupported(
                    "terminal v3 custody changed an unconverted surviving object",
                ));
            }
            continue;
        }
        if old_zone == Zone::Stack
            || card.zone != Zone::Outside
            || old_incarnation.checked_add(1) != Some(u64::from(card.incarnation))
        {
            return Err(malformed(
                "terminal v3 departure lacks its exact native successor",
            ));
        }
        departures.push((
            wire.public_ref.as_str(),
            wire.object_id.as_str(),
            old_zone,
            old_incarnation,
            card,
        ));
    }
    departures.sort_by_key(|(reference, id, ..)| (*reference, *id));
    for (offset, (_, id, old_zone, old_incarnation, card)) in departures.iter().enumerate() {
        let row = cards.get_mut(*id).expect("verified terminal departure row");
        let timestamp = stamp
            .checked_add(offset as u64 + 1)
            .ok_or_else(|| malformed("terminal zone timestamp exhausted"))?;
        row["zone"] = json!("outside");
        row["zone_change_counter"] = json!(card.incarnation);
        row["zone_timestamp"] = json!(timestamp);
        row["tapped"] = json!(card.tapped);
        row["marked_damage"] = json!(card.marked_damage);
        row["deathtouch_damage"] = json!(card.deathtouch_damage);
        row["counters"] = json!(card.counters);
        row["annotations"] = if matches!(old_zone, Zone::Library | Zone::Hand) {
            row["known_to"] = json!([actor]);
            row["revealed_to"] = json!([]);
            json!({"hidden_after_owner_left":true})
        } else {
            json!({})
        };
        if *old_zone == Zone::Graveyard {
            events.push(
                json!({"actor":actor,"amount":0,"kind":"card_left_graveyard",
                "object_incarnation":format!("{id}@{old_incarnation}"),"target":null,
                "target_kind":null,"target_object_incarnation":null,"types":[]}),
            );
        }
    }
    let final_stamp = stamp
        .checked_add(departures.len() as u64)
        .ok_or_else(|| malformed("terminal zone timestamp exhausted"))?;
    if departures
        .iter()
        .map(|(_, _, _, _, card)| card.timestamp)
        .max()
        .unwrap_or(stamp)
        != final_stamp
    {
        return Err(malformed(
            "committed terminal departures consumed unexpected timestamps",
        ));
    }
    let event = cursor
        .checked_add(3)
        .ok_or_else(|| malformed("terminal event id exhausted"))?;
    let public_epoch = refs
        .get("yield_change:public")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    // The committed elimination changes stock public yield state. The
    // following win is logged separately without advancing this epoch.
    refs.insert(
        "yield_change:public".into(),
        json!(
            public_epoch
                .checked_add(1)
                .ok_or_else(|| malformed("terminal public epoch exhausted"))?
        ),
    );
    let phase: String = raw_member(verified, "phase")?;
    let step: String = raw_member(verified, "step")?;
    let mut visibility = state
        .players()
        .iter()
        .map(|player| player.label.as_str())
        .collect::<Vec<_>>();
    visibility.extend(["arbiter", "analyst", "spectator"]);
    let trace = vec![
        json!({"id":event-1,"revision":transition.revision,"turn":state.turn_sequence(),"phase":phase,"step":step,
            "active_player":actor,"actor":actor,"code":"player.eliminated","changed_objects":[],"changed_players":[actor],
            "visibility":visibility,"importance":3,"details":{"reason":"conceded"}}),
        json!({"id":event,"revision":transition.revision,"turn":state.turn_sequence(),"phase":phase,"step":step,
            "active_player":actor,"actor":winner,"code":"game.win","changed_objects":[],"changed_players":[winner],
            "visibility":visibility,"importance":3,"details":{},"summary":format!("{winner} won the game.")}),
    ];
    let body = offered
        .as_object_mut()
        .ok_or_else(|| malformed("confirmed concession payload"))?;
    body.remove("id");
    body.remove("action");
    body.insert("confirm_concede".into(), json!(true));
    let mut draft = verified.draft();
    draft.set("cards", &cards)?;
    draft.set("players", &players)?;
    draft.set("departed_life", &json!({(actor):life}))?;
    draft.set("eliminated_players", &json!([actor]))?;
    draft.set("event_sequence", &event)?;
    draft.set("game_over", &true)?;
    draft.set("pending_decision", &Value::Null)?;
    draft.set("priority_player", &Value::Null)?;
    draft.set("priority_passes", &json!([]))?;
    draft.set("ref_counters", &refs)?;
    draft.set("revision", &transition.revision)?;
    draft.set("timestamp_sequence", &final_stamp)?;
    draft.set("turn_history", &history)?;
    draft.set("winner", winner)?;
    Ok(ConcessionProjection {
        checkpoint: draft.encode()?,
        payload: offered,
        trace,
        shuffle_counts: shuffle_counts(&players),
        winner: winner.clone(),
    })
}
