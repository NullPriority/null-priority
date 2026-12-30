//! Protocol 3.0 presentation built only from a scoped native observation.

use super::decision::project_decision;
use super::forms::{quote_fields, selection};
use super::{CardView, Observation, PlayerView};
use crate::game::Game;
use crate::game::scheduler::{StackKind, Step};
use crate::game::state::{GameResult, SeatId, StackId};
use crate::game::wire::{
    Command, DecisionId, Error, ErrorCode, OfferId, PaymentQuoteRequest, Selection, Target, Viewer,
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
    let stack = observation.stack.iter().map(|item| {
        let mut row = json!({
        "id": stack_ref(item.id),
        "kind": match item.kind {
            StackKind::Spell => "spell",
            StackKind::ActivatedAbility => "ability",
            StackKind::TriggeredAbility => "trigger",
        },
        "ctl": label(observation, item.controller),
        "label": item.name.as_deref().unwrap_or("Stack item"),
        "targets": item.targets.iter().filter_map(|target| target_ref(observation, target)).collect::<Vec<_>>(),
        });
        if let (Some(definition), Some(name)) = (&item.definition, &item.name) {
            row["n"] = json!(name);
            row["cid"] = json!(definition.chars().take(8).collect::<String>());
        }
        if let Some(card) = item.source.and_then(|object| observation.visible_card(object)) {
            row["source"] = json!(card.public_ref);
        }
        row
    }).collect::<Vec<_>>();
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
        "pending_principals": observation.decision_owner.and_then(|actor| label(observation, actor))
            .map(|seat| vec![format!("pilot:{seat}")]).unwrap_or_default(),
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BrowserResponse {
    expected_revision: u64,
    decision_id: u64,
    offer_id: u32,
    choices: Map<String, Value>,
}

pub fn quote_payment(game: &Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    let input: BrowserResponse = serde_json::from_slice(data).map_err(|_| {
        Error::new(
            ErrorCode::InvalidSelection,
            "Invalid payment quote encoding",
        )
    })?;
    let viewer = Viewer::Seat(pilot);
    let observation = game.observe(viewer)?;
    if input.expected_revision != observation.revision {
        return Err(Error::new(
            ErrorCode::StaleRevision,
            "The view revision changed",
        ));
    }
    let decision = observation
        .decision
        .as_ref()
        .ok_or_else(|| Error::new(ErrorCode::ForeignPilot, "This pilot has no current offer"))?;
    if decision.id != DecisionId(input.decision_id) {
        return Err(Error::new(ErrorCode::StaleDecision, "The decision changed"));
    }
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.id == OfferId(input.offer_id))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::UnknownOffer,
                "The action is outside the active catalog",
            )
        })?;
    let request = PaymentQuoteRequest {
        expected_revision: input.expected_revision,
        decision_id: decision.id,
        offer_id: offer.id,
        prefix: selection(&observation, offer, input.choices)?,
    };
    let quote = game.quote_payment(viewer, &request)?;
    Ok(json!({
        "ok": true, "can_finish": quote.can_finish,
        "fields": quote_fields(&observation, offer, &quote.next)?,
    }))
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

pub(super) fn target_ref(observation: &Observation, target: &Target) -> Option<String> {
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

pub(super) fn label(observation: &Observation, seat: SeatId) -> Option<&str> {
    observation.player(seat).map(|player| player.label.as_str())
}

fn stack_ref(stack: StackId) -> String {
    format!("S{}", stack.0)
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
