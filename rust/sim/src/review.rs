//! Private, local review context computed from the exact acting observation.
//! No state, catalog or opponent observation is accepted here.
use _np_rules_native::game::{
    Command, Observation,
    scheduler::Direction,
    state::SeatId,
    wire::{Action, ChoiceValue, Decision, Target},
};
use serde_json::{Value, json};
use std::collections::BTreeSet;

pub(super) fn chosen_index(decision: &Decision, cmd: &Command) -> Result<usize, String> {
    if cmd.pilot != decision.actor
        || cmd.expected_revision != decision.revision
        || cmd.decision_id != decision.id
    {
        return Err("command belongs to another actor or decision".into());
    }
    let mut seen = BTreeSet::new();
    let mut chosen = None;
    for (index, offer) in decision.offers.iter().enumerate() {
        if !seen.insert(offer.id) {
            return Err("ambiguous offer ID".into());
        }
        if offer.id == cmd.offer_id {
            chosen = Some(index);
        }
    }
    chosen.ok_or_else(|| "unissued offer".into())
}

pub(super) fn check_shadow(
    scores: &np_ai::Explanation,
    offers: usize,
    seats: usize,
) -> Result<(), String> {
    if scores.version != np_ai::COACH_VERSION
        || scores.logits.len() != offers
        || scores.offers.len() != offers
        || scores.seat_values.len() != seats
        || scores.seats.len() != seats
        || scores.logits.iter().any(|v| !v.is_finite())
        || scores.seat_values.iter().any(|v| !(-1.0..=1.0).contains(v))
    {
        return Err("invalid coach output".into());
    }
    Ok(())
}

fn order(mut seats: Vec<SeatId>, actor: SeatId, direction: Direction) -> Vec<SeatId> {
    // encode() already verified actor and the contiguous seat order.
    seats.rotate_left(usize::from(actor.0));
    if direction == Direction::Reverse {
        seats[1..].reverse();
    }
    seats
}

fn source_name<'a>(view: &'a Observation, action: &Action) -> Option<&'a str> {
    let source = match action {
        Action::Cast { source, .. }
        | Action::Activate { source, .. }
        | Action::ExileForLater { source, .. }
        | Action::TurnFaceUp { source, .. }
        | Action::UnlockRoom { source, .. }
        | Action::CommanderZone { source }
        | Action::UndoMana { source }
        | Action::PlayLand { source } => *source,
        _ => return None,
    };
    view.visible_card(source)?.name.as_deref()
}

// Symbolic ranges stay symbolic. The selected command separately retains
// exact values and ordering, including any repeated choices.
fn option(view: &Observation, value: &ChoiceValue) -> Value {
    match value {
        ChoiceValue::Target {
            target: Target::Object { object },
        }
        | ChoiceValue::CostObject { object }
        | ChoiceValue::ManaSource { source: object, .. }
        | ChoiceValue::ManaSourceMode { source: object, .. }
        | ChoiceValue::PaidManaSource { source: object, .. } => {
            let card = view.visible_card(*object);
            json!({"value":value, "name":card.and_then(|c| c.name.as_deref()),
                "controller":card.map(|c| c.controller),
                "power":card.and_then(|c|c.power), "toughness":card.and_then(|c|c.toughness)})
        }
        ChoiceValue::Target {
            target: Target::Stack { stack },
        } => {
            let entry = view.stack.iter().find(|s| s.id == *stack);
            json!({"value":value, "name":entry.and_then(|s| s.name.as_deref()),
                "controller":entry.map(|s|s.controller)})
        }
        _ => json!({"value":value}),
    }
}

/// Full tactical context is deliberately opt-in. The recorder only receives a
/// reconstructed observation for this seat, never a state, catalog or opponent view.
fn position(view: &Observation, actor: SeatId) -> Value {
    let zone =
        |cards: &[_np_rules_native::game::view::CardView]| -> Vec<Value> {
            cards.iter().map(|card|json!({
            "object":card.reference, "owner":card.owner, "controller":card.controller,
            "name":card.name, "types":card.card_types, "keywords":card.keywords,
            "colors":card.colors, "power":card.power, "toughness":card.toughness,
            "marked_damage":card.marked_damage, "tapped":card.tapped,
            "face_down":card.face_down,"held_since_start":card.controlled_since_turn_start,
            "attached_to":card.attached_to,
        })).collect()
        };
    let players: Vec<_> = view
        .players
        .iter()
        .map(|p| {
            let mut player = json!({
                "seat":p.seat,"land_plays_remaining":p.land_plays_remaining,"energy":p.energy
            });
            player["hand"] = Value::Array(if p.seat == actor {
                zone(&p.hand)
            } else {
                Vec::new()
            });
            for (key, cards) in [
                ("battlefield", &p.battlefield),
                ("command", &p.command),
                ("graveyard", &p.graveyard),
                ("exile", &p.exile),
                ("known_library_top", &p.known_library_top),
            ] {
                player[key] = Value::Array(zone(cards));
            }
            player
        })
        .collect();
    let stack: Vec<_> = view
        .stack
        .iter()
        .map(|s| {
            json!({
                "id":s.id,"name":s.name,"controller":s.controller,"targets":s.targets,
                "source":s.source,
            })
        })
        .collect();
    let mut result = json!({"attacks":view.attacks,"blocks":view.blocks});
    result["players"] = Value::Array(players);
    result["stack"] = Value::Array(stack);
    result
}

pub(super) fn context(
    view: &Observation,
    decision: &Decision,
    command: &Command,
    include_position: bool,
) -> Value {
    let seats = order(
        view.players.iter().map(|p| p.seat).collect(),
        decision.actor,
        view.turn.direction,
    );
    let players: Vec<_> = view.players.iter().map(|player| json!({
        "seat":player.seat,"life":player.life,"poison":player.poison,"hand":player.hand_count,
        "library":player.library_count,"board":player.battlefield.len(),
        "mana":player.mana,"eliminated":player.eliminated
    })).collect();
    let offers: Vec<_> = decision
        .offers
        .iter()
        .map(|offer| {
            let slots: Vec<_> = offer
                .choices
                .iter()
                .map(|slot| {
                    let selected = command
                        .selection
                        .choices
                        .iter()
                        .find(|pick| offer.id == command.offer_id && pick.slot == slot.id);
                    let choices: Vec<_> = slot.options.iter().map(|v| option(view, v)).collect();
                    let selected: Vec<_> = selected
                        .into_iter()
                        .flat_map(|s| &s.values)
                        .map(|v| option(view, v))
                        .collect();
                    let mut row=json!({"id":slot.id,"min":slot.min,"max":slot.max});
                    row["options"]=Value::Array(choices);
                    row["selected"]=Value::Array(selected);
                    row
                })
                .collect();
            let mut row=json!({"id":offer.id,"action":offer.action,"source_name":source_name(view,&offer.action)});
            row["slots"]=Value::Array(slots);
            row
        })
        .collect();
    let mut result = json!({"kind":decision.kind,"active":view.turn.active, "priority":view.turn.priority,
        "stack_depth":view.stack.len(),"stack_top": view.stack.last().map(|s|
            json!({"name":s.name,"controller":s.controller})),
        "seats_actor_first":seats});
    // Move each already-encoded subtree exactly once. Re-serializing a Value
    // at every parent is especially expensive for wide targeting domains.
    result["players"] = Value::Array(players);
    result["offers"] = Value::Array(offers);
    if include_position {
        result["position"] = position(view, decision.actor);
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::wire::{DecisionId, DecisionKind, Offer, OfferId, Selection};

    fn example() -> (Decision, Command) {
        let decision = Decision {
            actor: SeatId(1),
            id: DecisionId(7),
            revision: 14,
            kind: DecisionKind::Priority,
            offers: vec![
                Offer {
                    id: OfferId(8),
                    action: Action::Pass,
                    choices: vec![],
                },
                Offer {
                    id: OfferId(2),
                    action: Action::Concede,
                    choices: vec![],
                },
            ],
        };
        let command = Command {
            pilot: decision.actor,
            decision_id: decision.id,
            expected_revision: decision.revision,
            offer_id: OfferId(2),
            selection: Selection::default(),
        };
        (decision, command)
    }

    #[test]
    fn matches_issued_order_and_rejects_foreign_stale_or_unknown() {
        let (decision, command) = example();
        assert_eq!(chosen_index(&decision, &command), Ok(1));
        for altered in [
            Command {
                pilot: SeatId(0),
                ..command.clone()
            },
            Command {
                expected_revision: 13,
                ..command.clone()
            },
            Command {
                decision_id: DecisionId(6),
                ..command.clone()
            },
            Command {
                offer_id: OfferId(1),
                ..command.clone()
            },
        ] {
            assert!(chosen_index(&decision, &altered).is_err());
        }
    }

    #[test]
    fn duplicate_offer_ids_never_grade_a_pick() {
        let (mut decision, command) = example();
        decision.offers.push(decision.offers[0].clone());
        assert!(chosen_index(&decision, &command).is_err());
    }

    #[test]
    fn seat_values_retain_actor_first_order_on_reverse_turns() {
        let seats = vec![SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        assert_eq!(
            order(seats.clone(), SeatId(1), Direction::Forward),
            [SeatId(1), SeatId(2), SeatId(3), SeatId(0)]
        );
        assert_eq!(
            order(seats, SeatId(1), Direction::Reverse),
            [SeatId(1), SeatId(0), SeatId(3), SeatId(2)]
        );
    }
}
