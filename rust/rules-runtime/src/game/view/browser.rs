//! Protocol 3.0 presentation built only from a scoped native observation.

use super::{CardView, Observation, PlayerView};
use crate::game::Game;
use crate::game::scheduler::{StackKind, Step};
use crate::game::state::{GameResult, ObjectRef, SeatId, StackId};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceSlot, ChoiceValue, Command, Decision, DecisionId, DecisionKind,
    Error, ErrorCode, Offer, OfferId, Selection, Target, Viewer,
};
use serde::Deserialize;
use serde_json::{Map, Value, json};

pub fn capture(observation: &Observation) -> Result<Value, Error> {
    let viewer = match observation.viewer {
        Viewer::Seat(seat) => Some(seat),
        Viewer::Spectator => None,
    };
    let principal = viewer
        .and_then(|seat| observation.player(seat))
        .map_or_else(
            || "spectator".into(),
            |player| format!("pilot:{}", player.label),
        );
    let turn = &observation.turn;
    let (phase, step) = step_name(turn.step);
    let active = label(observation, turn.active);
    let priority = turn.priority.and_then(|seat| label(observation, seat));
    let winner = match observation.result {
        Some(GameResult::Winner(seat)) => label(observation, seat),
        _ => None,
    };
    let over = observation.result.is_some();
    let draw = observation.result == Some(GameResult::Draw);
    let decision = observation
        .decision
        .as_ref()
        .map(|decision| project_decision(observation, decision))
        .transpose()?;
    let stack = observation.stack.iter().map(|item| json!({
        "id": stack_ref(item.id),
        "kind": match item.kind {
            StackKind::Spell => "spell",
            StackKind::ActivatedAbility => "ability",
            StackKind::TriggeredAbility => "trigger",
        },
        "ctl": label(observation, item.controller),
        "n": item.name.as_deref().unwrap_or("Stack item"),
        "source": item.source.and_then(|object| observation.visible_card(object)).map(|card| &card.public_ref),
        "targets": item.targets.iter().filter_map(|target| target_ref(observation, target)).collect::<Vec<_>>(),
    })).collect::<Vec<_>>();
    let players = observation
        .players
        .iter()
        .map(|player| {
            (
                player.label.clone(),
                project_player(observation, player, viewer),
            )
        })
        .collect::<Map<_, _>>();
    let attacks = observation
        .attacks
        .iter()
        .filter_map(|assignment| {
            let card = observation.visible_card(assignment.attacker)?;
            let defender = label(observation, assignment.defender)?;
            Some((card.public_ref.clone(), json!(defender)))
        })
        .collect::<Map<_, _>>();
    let mut blockers: Map<String, Value> = Map::new();
    for assignment in &observation.blocks {
        if let (Some(attacker), Some(blocker)) = (
            observation.visible_card(assignment.attacker),
            observation.visible_card(assignment.blocker),
        ) {
            let assigned = blockers
                .entry(attacker.public_ref.clone())
                .or_insert_with(|| json!([]));
            assigned
                .as_array_mut()
                .expect("blocker groups are arrays")
                .push(json!(blocker.public_ref));
        }
    }
    let lifecycle = json!({
        "game_id": observation.game_id,
        "status": if over {"complete"} else {"active"},
        "state_revision": observation.revision,
        "turn_sequence": turn.number,
        "active_player": active,
        "phase": phase,
        "step": step,
        "active_seats": observation.players.iter().filter(|player| !player.eliminated)
            .map(|player| &player.label).collect::<Vec<_>>(),
        "game_over": over,
        "winner": winner,
        "draw": draw,
        "pause_reason": null,
    });
    Ok(json!({
        "principal": principal,
        "state": {
            "rev": observation.revision,
            "event": observation.event,
            "game": {"id": observation.game_id, "over": over, "winner": winner, "draw": draw},
            "turn": {
                "seq": turn.number, "number": turn.number, "active": active,
                "phase": phase, "step": step, "priority": priority, "passes": observation.passes,
            },
            "players": players,
            "stack": stack,
            "combat": {"atk": attacks, "blk": blockers, "damage_step": 0, "first_strike_step": 0},
        },
        "decision": decision,
        "lifecycle": lifecycle,
    }))
}

/// Decode current *advertised* presentation aliases into the same typed selection
/// consumed by the direct native engine. Coupled legality stays in the scheduler.
fn selection(
    observation: &Observation,
    offer: &Offer,
    raw: Map<String, Value>,
) -> Result<Selection, Error> {
    let mut selected = Vec::with_capacity(raw.len());
    for (key, input) in raw {
        let (_, slot) = offer
            .choices
            .iter()
            .enumerate()
            .find(|(index, _)| key == slot_ref(*index))
            .ok_or_else(invalid_selection)?;
        let values = if let [ChoiceValue::NumberRange { .. }] = slot.options.as_slice() {
            let value = input
                .as_u64()
                .and_then(|value| u32::try_from(value).ok())
                .ok_or_else(invalid_selection)?;
            vec![ChoiceValue::Number { value }]
        } else {
            let parsed = input.as_array().ok_or_else(invalid_selection)?;
            let options = options(observation, slot)?;
            parsed
                .iter()
                .map(|token| {
                    options
                        .iter()
                        .find(|(wire, _, _)| token.as_str() == Some(wire.as_str()))
                        .map(|(_, _, value)| (*value).clone())
                        .ok_or_else(invalid_selection)
                })
                .collect::<Result<_, _>>()?
        };
        selected.push(ChoiceInput {
            slot: slot.id.clone(),
            values,
        });
    }
    Ok(Selection { choices: selected })
}

fn project_player(observation: &Observation, player: &PlayerView, viewer: Option<SeatId>) -> Value {
    let cards = |cards: &[CardView]| {
        cards
            .iter()
            .map(|card| project_card(observation, card))
            .collect::<Vec<_>>()
    };
    let mana = ["W", "U", "B", "R", "G", "C"]
        .into_iter()
        .zip(player.mana)
        .filter(|(_, value)| *value != 0)
        .map(|(color, value)| (color.to_owned(), json!(value)))
        .collect::<Map<_, _>>();
    let mut value = json!({
        "life": player.life, "poison": player.poison, "energy": player.energy,
        "in": u8::from(!player.eliminated), "turns_begun": player.turns_begun,
        "lands": player.land_plays_remaining, "mana": mana,
        "hand_n": player.hand_count, "lib_n": player.library_count,
        "bf": cards(&player.battlefield), "gy": cards(&player.graveyard),
        "ex": cards(&player.exile), "cmd": cards(&player.command),
    });
    if viewer == Some(player.seat) {
        value["hand"] = json!(cards(&player.hand));
    } else if !player.hand.is_empty() {
        value["known_hand"] = json!(cards(&player.hand));
    }
    if !player.known_library_top.is_empty() {
        value["known_top"] = json!(cards(&player.known_library_top));
    }
    value
}

fn project_card(observation: &Observation, card: &CardView) -> Value {
    let mut value = json!({
        "id": card.public_ref,
        "owner": label(observation, card.owner),
        "ctl": label(observation, card.controller),
        "tap": u8::from(card.tapped),
        "fd": u8::from(card.face_down),
    });
    if let Some(name) = &card.name {
        value["n"] = json!(name);
        value["cid"] = json!(
            card.definition
                .as_ref()
                .map(|identity| identity.chars().take(8).collect::<String>())
        );
        value["t"] = json!(
            card.card_types
                .iter()
                .map(|kind| format!("{kind:?}"))
                .collect::<Vec<_>>()
                .join(" ")
        );
        value["k"] = json!(
            card.keywords
                .iter()
                .map(|kind| format!("{kind:?}"))
                .collect::<Vec<_>>()
        );
        if let Some(power) = card.power {
            value["p"] = json!(power);
        }
        if let Some(toughness) = card.toughness {
            value["q"] = json!(toughness);
        }
    }
    value
}

fn project_decision(observation: &Observation, decision: &Decision) -> Result<Value, Error> {
    let mut actions = Vec::with_capacity(decision.offers.len());
    let mut allow = Vec::new();
    for offer in &decision.offers {
        let (action, caption, source) = presentation(&offer.action);
        if !allow.contains(&action) {
            allow.push(action);
        }
        let mut row = json!({"id": offer.id.0.to_string(), "action": action, "label": caption});
        if let Some(reference) = source {
            let card = observation.visible_card(reference).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "An issued offer's source is outside the scoped view",
                )
            })?;
            row["source"] = json!(card.public_ref);
            if let Some(name) = &card.name {
                row["label"] = json!(format!("{caption} {name}"));
            }
        }
        if !offer.choices.is_empty() {
            let fields = offer
                .choices
                .iter()
                .enumerate()
                .map(|(index, slot)| choice_field(observation, slot, index))
                .collect::<Result<Vec<Value>, Error>>()?;
            row["form"] = json!({"v": 1, "submit_label": caption, "fields": fields});
        }
        actions.push(row);
    }
    let kind = if decision.kind == DecisionKind::Priority {
        "priority"
    } else if observation.turn.step == Step::Opening && allow.contains(&"keep") {
        "mulligan.declare"
    } else {
        "native.choice"
    };
    Ok(json!({
        "id": decision.id.0.to_string(), "kind": kind, "actor": label(observation, decision.actor),
        "allow": allow, "legal_actions": actions, "sim": 0, "ctx": {},
    }))
}

fn presentation(action: &Action) -> (&'static str, &'static str, Option<ObjectRef>) {
    match action {
        Action::Pass => ("pass", "Pass priority", None),
        Action::Keep => ("keep", "Keep hand", None),
        Action::Mulligan => ("mulligan", "Mulligan", None),
        Action::Concede => ("concede", "Concede", None),
        Action::PlayLand { source } => ("play_land", "Play", Some(*source)),
        Action::Cast { source, .. } => ("cast", "Cast", Some(*source)),
        Action::Activate { source, .. } => ("activate", "Activate", Some(*source)),
        Action::DeclareAttackers => ("attack", "Declare attackers", None),
        Action::DeclareBlockers => ("block", "Declare blockers", None),
        Action::AssignCombatDamage => ("assign_damage", "Assign combat damage", None),
        Action::CommanderZone { source } => ("choose", "Choose destination for", Some(*source)),
        Action::Choose => ("choose", "Choose", None),
    }
}

fn options<'a>(
    observation: &Observation,
    slot: &'a ChoiceSlot,
) -> Result<Vec<(String, String, &'a ChoiceValue)>, Error> {
    let mut rows = Vec::with_capacity(slot.options.len());
    for (index, value) in slot.options.iter().enumerate() {
        let (key, caption) = match value {
            ChoiceValue::Target { target } => {
                let value = target_ref(observation, target).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "An issued target is outside the scoped view",
                    )
                })?;
                let caption = match target {
                    Target::Player { seat } => {
                        label(observation, *seat).map(|seat| format!("Seat {seat}"))
                    }
                    Target::Object { object } => observation
                        .visible_card(*object)
                        .and_then(|card| card.name.clone()),
                    Target::Stack { stack } => observation
                        .stack
                        .iter()
                        .find(|row| row.id == *stack)
                        .and_then(|row| row.name.clone()),
                };
                (value.clone(), caption.unwrap_or(value))
            }
            ChoiceValue::Number { value } => (value.to_string(), value.to_string()),
            ChoiceValue::Option { id } => {
                let caption = match id.as_str() {
                    "command" => "Move to command zone".into(),
                    "remain" => "Leave in this zone".into(),
                    "decline" => "Decline".into(),
                    "accept" => "Accept".into(),
                    "normal" => "Use the normal destination".into(),
                    "confirm" => "Confirm concession".into(),
                    "auto" => "Automatic payment".into(),
                    "manual" => "Manual payment".into(),
                    _ => format!("Option {}", index + 1),
                };
                (format!("option-{}", index + 1), caption)
            }
            ChoiceValue::NumberRange { .. } => return Err(invalid_selection()),
            ChoiceValue::ManaSource { source, .. } => {
                let card = observation.visible_card(*source).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "An issued mana source is outside the scoped view",
                    )
                })?;
                (
                    format!("{}-{}", card.public_ref, index + 1),
                    card.name.clone().unwrap_or_else(|| "Mana source".into()),
                )
            }
        };
        rows.push((key, caption, value));
    }
    Ok(rows)
}

fn slot_ref(index: usize) -> String {
    format!("slot-{}", index + 1)
}

fn choice_field(
    observation: &Observation,
    slot: &ChoiceSlot,
    index: usize,
) -> Result<Value, Error> {
    let name = slot_ref(index);
    let label = observation
        .players
        .iter()
        .flat_map(|player| &player.battlefield)
        .find(|card| {
            let address = crate::game::combat::declaration_slot_id(card.reference);
            slot.id == address
                || slot
                    .id
                    .strip_prefix(&address)
                    .is_some_and(|suffix| suffix.starts_with(':'))
        })
        .and_then(|card| card.name.clone())
        .unwrap_or_else(|| format!("Choice {}", index + 1));
    if let [
        ChoiceValue::NumberRange {
            minimum,
            maximum,
            suggested,
        },
    ] = slot.options.as_slice()
    {
        return Ok(json!({
            "name": name, "label": label, "control": "integer", "required": slot.min > 0,
            "min": minimum, "max": maximum, "default": suggested,
        }));
    }
    let options = options(observation, slot)?
        .into_iter()
        .map(|(value, label, _)| json!({"value": value, "label": label}))
        .collect::<Vec<_>>();
    Ok(json!({
        "name": name, "label": label, "control": "refs", "required": slot.min > 0,
        "minimum": slot.min, "maximum": slot.max, "options": options,
    }))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BrowserResponse {
    expected_revision: u64,
    decision_id: u64,
    offer_id: u32,
    choices: Map<String, Value>,
}

/// Apply one scoped external response through the same scheduler as a typed native command.
pub fn submit(game: &mut Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    let input: BrowserResponse = serde_json::from_slice(data).map_err(|_| {
        Error::new(
            ErrorCode::InvalidSelection,
            "Invalid native response encoding",
        )
    })?;
    let mut command = Command {
        pilot,
        expected_revision: input.expected_revision,
        decision_id: DecisionId(input.decision_id),
        offer_id: OfferId(input.offer_id),
        selection: Selection::default(),
    };
    if !input.choices.is_empty() && game.decision_owner() == Some(pilot) {
        let observation = game.observe(Viewer::Seat(pilot))?;
        if observation.revision == command.expected_revision
            && let Some(decision) = &observation.decision
            && decision.id == command.decision_id
            && let Some(offer) = decision
                .offers
                .iter()
                .find(|offer| offer.id == command.offer_id)
        {
            command.selection = selection(&observation, offer, input.choices)?;
        }
    }
    let transition = game.submit(&command)?;
    Ok(json!({
        "ok": true,
        "revision": transition.revision,
        "status": if game.is_over() {"complete"} else {"active"},
        "event_ids": transition.events.iter().map(|event| event.id.0).collect::<Vec<_>>(),
    }))
}

fn target_ref(observation: &Observation, target: &Target) -> Option<String> {
    match target {
        Target::Player { seat } => label(observation, *seat).map(str::to_owned),
        Target::Object { object } => observation
            .visible_card(*object)
            .map(|card| card.public_ref.clone()),
        Target::Stack { stack } => observation
            .stack
            .iter()
            .find(|item| item.id == *stack)
            .map(|item| stack_ref(item.id)),
    }
}

fn label(observation: &Observation, seat: SeatId) -> Option<&str> {
    observation.player(seat).map(|player| player.label.as_str())
}

fn stack_ref(stack: StackId) -> String {
    format!("S{}", stack.0)
}

fn invalid_selection() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "A choice does not match the issued form",
    )
}

pub(crate) fn step_name(step: Step) -> (&'static str, &'static str) {
    match step {
        Step::Opening => ("pregame", "mulligan"),
        Step::Untap => ("beginning", "untap"),
        Step::Upkeep => ("beginning", "upkeep"),
        Step::Draw => ("beginning", "draw"),
        Step::PrecombatMain => ("precombat_main", "main"),
        Step::BeginningCombat => ("combat", "beginning_combat"),
        Step::DeclareAttackers => ("combat", "declare_attackers"),
        Step::DeclareBlockers => ("combat", "declare_blockers"),
        Step::CombatDamage => ("combat", "combat_damage"),
        Step::EndCombat => ("combat", "end_combat"),
        Step::PostcombatMain => ("postcombat_main", "main"),
        Step::End => ("ending", "end"),
        Step::Cleanup => ("ending", "cleanup"),
    }
}
