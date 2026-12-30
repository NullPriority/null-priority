//! Game Record v3 materialization of a committed ordinary hand cast.
//!
//! This writer never selects a target, prices, or performs a spell. It checks
//! the narrow supported wire shape against actual Game transition receipts.

use std::io;

use _quorune_rules_native::game::{
    artifacts::{CardType, Catalog},
    events::{EventId, EventKind},
    scheduler::stack as native_stack,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{Action, ChoiceSlot, ChoiceValue, Offer, Target, Transition},
};
use serde_json::{Map, Value, json};

use super::{
    dialect::LegacyDialect, legacy_ref, malformed, mana_symbol, money_map, raw_member, unsupported,
};
use crate::{CheckpointDraft, VerifiedCheckpoint};

pub(super) struct CommittedCast {
    cards: Map<String, Value>,
    turn_history: Value,
    name_ledger: Value,
    pub(super) stack: Vec<Value>,
    pub(super) event_row: Value,
    pub(super) previous_source: String,
    pub(super) targets: Vec<String>,
    pub(super) announcement_candidates: u64,
    pub(super) new_stack_counter: u64,
    pub(super) payload: Value,
}

impl CommittedCast {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("cards", &self.cards)?;
        draft.set("stack", &self.stack)?;
        draft.set(
            "timestamp_sequence",
            &self.event_row["details"]["wire_timestamp"],
        )?;
        draft.set("turn_history", &self.turn_history)?;
        draft.set("spell_resolution_name_ledger", &self.name_ledger)?;
        Ok(())
    }

    pub(super) fn trace_event(&self) -> Value {
        let mut event = self.event_row.clone();
        event["details"]
            .as_object_mut()
            .expect("cast details object")
            .remove("wire_timestamp");
        event
    }
}

pub(super) fn chosen_target(slot: &ChoiceSlot, seat: SeatId) -> io::Result<ChoiceValue> {
    let value = ChoiceValue::Target {
        target: Target::Player { seat },
    };
    if slot.id != "target_0" || slot.min != 1 || slot.max != 1 || !slot.accepts(&value) {
        return Err(malformed(
            "legacy chosen player is outside the actual native offer",
        ));
    }
    Ok(value)
}

pub(super) struct CastBoundary<'a> {
    pub verified: &'a VerifiedCheckpoint,
    pub catalog: &'a Catalog,
    pub state: &'a State,
    pub transition: &'a Transition,
    pub acting_seat: SeatId,
    pub offer: &'a Offer,
    pub offered_wire: &'a Value,
    pub dialect: &'a LegacyDialect,
    pub event_sequence: u64,
    pub prior_stack: &'a [Value],
}

impl CastBoundary<'_> {
    pub(super) fn encode(self, players: &mut Map<String, Value>) -> io::Result<CommittedCast> {
        let CastBoundary {
            verified,
            catalog,
            state,
            transition,
            acting_seat,
            offer,
            offered_wire,
            dialect,
            event_sequence,
            prior_stack,
        } = self;
        let Action::Cast {
            source: original,
            ability,
        } = &offer.action
        else {
            return Err(malformed("cast boundary was not an authorized spell"));
        };
        let [slot] = offer
            .choices
            .iter()
            .filter(|slot| slot.id.starts_with("target_"))
            .collect::<Vec<_>>()
            .try_into()
            .map_err(|_| unsupported("legacy ordinary cast target form"))?;
        let announced = slot
            .options
            .iter()
            .map(|choice| match choice {
                ChoiceValue::Target { target } => Ok(*target),
                _ => Err(unsupported("legacy ordinary cast option operand")),
            })
            .collect::<io::Result<Vec<_>>>()?;
        let [(_, post_source, spent, target)] = transition
            .events
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::SpellCast {
                    seat,
                    source,
                    origin: Zone::Hand,
                    ability: committed,
                    targets,
                    spent,
                    ..
                } if *seat == acting_seat && committed == ability => {
                    let [Target::Player { seat: target }] = targets.as_slice() else {
                        return None;
                    };
                    Some((event.id, *source, *spent, *target))
                }
                _ => None,
            })
            .collect::<Vec<(EventId, ObjectRef, [u32; 6], SeatId)>>()
            .try_into()
            .map_err(|_| {
                unsupported("legacy cast needs one committed ordinary player-target spell")
            })?;
        if original.id != post_source.id || target == acting_seat {
            return Err(unsupported(
                "legacy cast does not have the witnessed opponent target form",
            ));
        }
        let [before @ .., entry] = native_stack(state) else {
            return Err(malformed("committed spell has no native stack membership"));
        };
        if before.len() != prior_stack.len() || entry.object.source != Some(post_source) {
            return Err(unsupported(
                "legacy cast emitted new stack work outside the ordinary writer",
            ));
        }
        let mut stack = prior_stack.to_vec();
        let game_id = state.game_id();
        let row = super::stack::project_committed_damage_spell(
            game_id,
            state,
            catalog,
            entry,
            *original,
            &transition.events,
            &announced,
            &dialect.ordinary_cast()?,
        )?;
        let projected = serde_json::to_value(row).map_err(io::Error::other)?;
        stack.push(projected.clone());
        let stack_id = projected["stack_id"]
            .as_str()
            .ok_or_else(|| malformed("cast stack id"))?;
        let stack_ref = projected["ref"]
            .as_str()
            .ok_or_else(|| malformed("cast stack ref"))?;
        let card = state.object(post_source).map_err(io::Error::other)?;
        let wire = card
            .legacy_identity()
            .ok_or_else(|| malformed("historical cast physical card"))?;
        let source_name = &wire.public_ref;
        let actor = &state.player(acting_seat).map_err(io::Error::other)?.label;
        let target = &state.player(target).map_err(io::Error::other)?.label;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| malformed("cast definition"))?;
        let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
        let old_card = cards
            .get_mut(&wire.object_id)
            .ok_or_else(|| malformed("previous physical card"))?;
        if old_card["zone"] != "hand"
            || old_card["ref"] != *source_name
            || old_card["zone_change_counter"].as_u64() != Some(u64::from(original.incarnation))
        {
            return Err(malformed("cast origin identity changed"));
        }
        old_card["zone"] = json!("stack");
        old_card["zone_change_counter"] = json!(post_source.incarnation);
        old_card["zone_timestamp"] = json!(card.timestamp);

        let player = players
            .get_mut(actor)
            .ok_or_else(|| malformed("cast player"))?;
        let hand = player["zones"]["hand"]
            .as_array_mut()
            .ok_or_else(|| malformed("cast hand"))?;
        let position = hand
            .iter()
            .position(|id| id == &wire.object_id)
            .ok_or_else(|| malformed("cast card not in legacy hand"))?;
        hand.remove(position);
        if transition.events.iter().any(|event| {
            matches!(
                event.kind,
                EventKind::ManaAdded { .. } | EventKind::ManaProduced { .. }
            )
        }) {
            return Err(unsupported(
                "legacy cast requires the exact already-pooled payment lane",
            ));
        }
        let live_player = state.player(acting_seat).map_err(io::Error::other)?;
        if !state
            .mana_source_lots(acting_seat)
            .map_err(io::Error::other)?
            .is_empty()
        {
            return Err(unsupported(
                "legacy cast left active mana attribution outside this writer's scope",
            ));
        }
        player["mana_pool"] = json!(money_map(live_player.mana, true));
        let stats = player["stats"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy player stats"))?;
        stats.remove("mana_provenance_v1");
        stats.remove("reversible_mana_activations");
        let count = stats["decision_optimization"]["target_candidates_generated"]
            .as_u64()
            .unwrap_or(0);
        // Stock validates the announced target domain during proposal and
        // its later live authorization. The ordinary form has one slot.
        let additions = (announced.len() as u64)
            .checked_mul(2)
            .ok_or_else(|| malformed("legacy target work exhausted"))?;
        stats
            .get_mut("decision_optimization")
            .ok_or_else(|| malformed("target diagnostics"))?["target_candidates_generated"] = json!(
            count
                .checked_add(additions)
                .ok_or_else(|| malformed("legacy target work exhausted"))?
        );

        let mut turn_history: Value = raw_member(verified, "turn_history")?;
        let history = turn_history["events"]
            .as_array_mut()
            .ok_or_else(|| malformed("legacy turn history"))?;
        let total: u64 = spent.iter().map(|&amount| u64::from(amount)).sum();
        let colors: Vec<&str> = crate::native_record::ManaColor::ALL
            .into_iter()
            .take(5)
            .filter(|color| spent[color.index()] > 0)
            .map(mana_symbol)
            .collect();
        let types = cast_types(definition.card_types.as_slice())?;
        let generation = format!("{}@{}", wire.object_id, post_source.incarnation);
        history.push(json!({"actor":actor,"amount":total,"kind":"spell_mana_spent",
            "object_incarnation":null,"target":null,"target_kind":null,"target_object_incarnation":null,"types":[]}));
        history.push(json!({"actor":actor,"amount":1,"kind":"spell_cast","object_incarnation":generation,
            "target":null,"target_kind":null,"target_object_incarnation":null,"types":types,"origin":"hand","spell_colors":colors}));
        // This v3 history projection is confined to the witnessed shape:
        // an actual cast whose sole committed target is another live player.
        history.push(json!({"actor":actor,"amount":1,"kind":"crime_committed","object_incarnation":null,
            "target":stack_id,"target_kind":"stack_object","target_object_incarnation":null,"types":[]}));
        let mut name_ledger: Value = raw_member(verified, "spell_resolution_name_ledger")?;
        let casters = name_ledger["cast_history"]["counts_by_caster"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy spell cast name ledger"))?;
        let spells = casters.entry(actor.clone()).or_insert_with(|| json!({}));
        let prior = spells[&definition.name].as_u64().unwrap_or(0);
        spells[&definition.name] = json!(
            prior
                .checked_add(1)
                .ok_or_else(|| malformed("legacy cast count exhausted"))?
        );

        let mut viewers: Vec<&str> = state
            .players()
            .iter()
            .map(|player| player.label.as_str())
            .collect();
        viewers.extend(["arbiter", "analyst", "spectator"]);
        let active = &state
            .player(state.active_player())
            .map_err(io::Error::other)?
            .label;
        let requirements = offered_wire["cost_options"]
            .as_array()
            .and_then(|options| match options.as_slice() {
                [one] => Some(one["requirements"].clone()),
                _ => None,
            })
            .filter(Value::is_object)
            .ok_or_else(|| unsupported("ordinary historical price encoding"))?;
        let phase: String = raw_member(verified, "phase")?;
        let step: String = raw_member(verified, "step")?;
        let empty_own_main = active == actor && prior_stack.is_empty() && step == "main";
        let event_row = json!({
            "id":event_sequence,"revision":transition.revision,"turn":state.turn_sequence(),
            "phase":phase,"step":step,"actor":actor,"active_player":active,
            "code":"stack.cast","summary":format!("{actor} cast {stack_ref} {}.",definition.name),
            "visibility":viewers,"importance":2,"changed_objects":[wire.object_id],"changed_players":[actor],
            "details":{"action_window":{"empty_own_main":empty_own_main,"has_priority":true,"schema_version":1},
                "additional_cost_objects":[],"colors":colors,"commander_tax":0,"cost_option":"normal",
                "exiled_for_cost":null,"from":"hand","mana_sources":[],"modes":[],"object":source_name,
                "payment":money_map(spent,false),"requirements":requirements,"stack":stack_ref,
                "tap_cost_objects":[],"targets":[target],"x":null,"wire_timestamp":card.timestamp},
        });
        let mut payload = offered_wire.clone();
        let body = payload
            .as_object_mut()
            .ok_or_else(|| malformed("authorized wire cast"))?;
        body.remove("action");
        body.remove("id");
        body.insert("targets".into(), json!([target]));
        body.insert("pay".into(), json!("auto"));

        Ok(CommittedCast {
            cards,
            turn_history,
            name_ledger,
            stack,
            event_row,
            previous_source: legacy_ref(state, post_source)?.to_owned(),
            targets: vec![target.clone()],
            announcement_candidates: announced.len() as u64,
            new_stack_counter: entry.id.0,
            payload,
        })
    }
}

pub(super) fn cast_types(types: &[CardType]) -> io::Result<Vec<&'static str>> {
    match types {
        [CardType::Instant] => Ok(vec!["instant"]),
        [CardType::Sorcery] => Ok(vec!["sorcery"]),
        _ => Err(unsupported("legacy ordinary cast type")),
    }
}
