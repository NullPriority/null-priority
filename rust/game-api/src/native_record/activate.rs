//! Legacy projection of an actual immediate ordinary mana activation.

use std::io;

use _quorune_rules_native::game::{
    artifacts::Catalog,
    events::EventKind,
    state::{SeatId, State, Zone},
    wire::{Action, Offer, Transition},
};
use serde_json::{Map, Value, json};

use super::{fixed_basic_source, malformed, money_map, raw_member, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

pub(super) struct CommittedMana {
    cards: Map<String, Value>,
    pub(super) event_row: Value,
    pub(super) source_ref: String,
    pub(super) payload: Value,
}

impl CommittedMana {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("cards", &self.cards)
    }
}

pub(super) struct ManaBoundary<'a> {
    pub verified: &'a VerifiedCheckpoint,
    pub catalog: &'a Catalog,
    pub state: &'a State,
    pub transition: &'a Transition,
    pub acting_seat: SeatId,
    pub offer: &'a Offer,
    pub offered_wire: &'a Value,
    pub event_sequence: u64,
}

impl ManaBoundary<'_> {
    pub(super) fn encode(self, players: &mut Map<String, Value>) -> io::Result<CommittedMana> {
        let ManaBoundary {
            verified,
            catalog,
            state,
            transition,
            acting_seat,
            offer,
            offered_wire,
            event_sequence,
        } = self;
        let Action::Activate { source, ability } = &offer.action else {
            return Err(malformed("committed mana command has no native source"));
        };
        let [event] = transition.events.as_slice() else {
            return Err(unsupported(
                "v3 mana activation with additional action work",
            ));
        };
        let EventKind::ManaProduced {
            seat,
            source: produced_source,
            ability: produced_ability,
            bundle,
            input_spent,
            ..
        } = &event.kind
        else {
            return Err(unsupported(
                "v3 immediate activation must produce actual mana",
            ));
        };
        if *seat != acting_seat
            || source != produced_source
            || ability != produced_ability
            || input_spent.is_some_and(|pool| pool.iter().any(|count| *count != 0))
        {
            return Err(unsupported(
                "legacy mana production does not carry witnessed basic cost/identity",
            ));
        }
        let card = state.object(*source).map_err(io::Error::other)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| malformed("legacy mana source definition"))?;
        let program = catalog
            .ability(ability)
            .ok_or_else(|| malformed("legacy mana program"))?;
        let (wire_ability, _) = fixed_basic_source(definition, program)
            .ok_or_else(|| unsupported("legacy mana activation of a non-intrinsic source"))?;
        let wire = card
            .legacy_identity()
            .ok_or_else(|| malformed("legacy mana source identity"))?;
        let logical = format!("{}@{}", wire.object_id, card.incarnation);
        let actor = state.player(acting_seat).map_err(io::Error::other)?;
        let lots = state
            .mana_source_lots(acting_seat)
            .map_err(io::Error::other)?;
        let [lot] = lots else {
            return Err(unsupported(
                "legacy activation with multiple or missing production lots",
            ));
        };
        let reversal = lot.reversible.as_ref().ok_or_else(|| {
            unsupported("native activation did not retain a genuine reversible receipt")
        })?;
        if lot.source != *source
            || &lot.bundle != bundle
            || reversal.ability != *ability
            || card.zone != Zone::Battlefield
            || !card.tapped
            || card.last_activation_turn != Some(state.turn_sequence())
        {
            return Err(malformed(
                "legacy mana activation identity, balance or reversible receipt",
            ));
        }
        let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
        let old_card = cards
            .get_mut(&wire.object_id)
            .ok_or_else(|| malformed("legacy previous source"))?;
        if old_card["tapped"] != false
            || old_card["zone"] != "battlefield"
            || old_card["zone_change_counter"].as_u64() != Some(u64::from(card.incarnation))
        {
            return Err(malformed("legacy mana activation source changed"));
        }
        old_card["tapped"] = json!(true);
        old_card["annotations"]["last_permanent_activation"] =
            json!([logical, state.turn_sequence()]);

        let legacy_actor = players
            .get_mut(&actor.label)
            .ok_or_else(|| malformed("legacy mana player"))?;
        legacy_actor["mana_pool"] = json!(money_map(actor.mana, true));
        let stats = legacy_actor["stats"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy mana player stats"))?;
        let phase: String = raw_member(verified, "phase")?;
        let step: String = raw_member(verified, "step")?;
        let mut receipt = json!({"ability_id":wire_ability,"bundle":money_map(*bundle,false),
            "phase":phase,"priority_epoch":reversal.priority_epoch,"source_logical_object_id":logical,
            "source_object_id":wire.object_id,"source_ref":wire.public_ref,"step":step,
            "turn_sequence":reversal.turn_sequence});
        if let Some(prior) = reversal.previous_activation_turn {
            receipt["previous_activation"] = json!([logical, prior]);
        }
        stats.insert("mana_provenance_v1".into(),json!([{"bundle":money_map(*bundle,false),
            "producer_identity":[wire.object_id,logical],"restriction":null,"snow":false,"source_ref":wire.public_ref}]));
        stats.insert("reversible_mana_activations".into(), json!([receipt]));

        let mut audience: Vec<&str> = state
            .players()
            .iter()
            .map(|player| player.label.as_str())
            .collect();
        audience.extend(["arbiter", "analyst", "spectator"]);
        let active = &state
            .player(state.active_player())
            .map_err(io::Error::other)?
            .label;
        let event_row = json!({
            "id":event_sequence,"revision":transition.revision,"turn":state.turn_sequence(),
            "phase":phase,"step":step,"actor":actor.label,"active_player":active,"code":"mana.ability",
            "importance":0,"changed_objects":[wire.object_id],"changed_players":[actor.label],"visibility":audience,
            "details":{"ability":wire_ability,"bundle":money_map(*bundle,false),"cost_objects":[],
                "from":"battlefield","source":wire.public_ref},
        });

        let mut payload = offered_wire.clone();
        let body = payload
            .as_object_mut()
            .ok_or_else(|| malformed("authorized v3 mana offer"))?;
        body.remove("id");
        body.remove("action");
        Ok(CommittedMana {
            cards,
            event_row,
            source_ref: wire.public_ref.clone(),
            payload,
        })
    }
}
