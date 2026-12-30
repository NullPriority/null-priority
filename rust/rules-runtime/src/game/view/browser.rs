//! Protocol 3.0 presentation built only from a scoped native observation.

use super::decision::project_decision;
use super::forms::{quote_fields, quote_updates, selection};
use super::{CardView, Observation, PlayerView};
use crate::game::Game;
use crate::game::artifacts::Keyword;
use crate::game::events::{EventScope, event_scope};
use crate::game::scheduler::{PriorityEdit, PriorityHoldView, PriorityStatus, StackKind, Step};
use crate::game::state::{GameResult, SeatId, StackId};
use crate::game::wire::{
    Command, DecisionId, Error, ErrorCode, OfferId, PaymentQuoteRequest, Selection, Target, Viewer,
};
use crate::priority::window::{HoldStop, SeatStops};
use crate::priority::yield_policy::{Phase as PriorityPhase, Step as PriorityStep};
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PriorityPolicyInput {
    version: u8,
    expected_revision: String,
    request_id: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PriorityHoldsInput {
    steps: Vec<String>,
    #[serde(default)]
    seat_steps: BTreeMap<String, Vec<String>>,
    preserve_empty: bool,
    resume_turn_after: Option<u64>,
    #[serde(default)]
    concede_on_return: bool,
    policy: Option<PriorityPolicyInput>,
}

fn decode_priority_stop(value: &str) -> Result<HoldStop, Error> {
    let step = match value {
        "combat" => return Ok(HoldStop::Phase(PriorityPhase::Combat)),
        "precombat_main" => return Ok(HoldStop::Phase(PriorityPhase::PrecombatMain)),
        "postcombat_main" => return Ok(HoldStop::Phase(PriorityPhase::PostcombatMain)),
        "before_my_turn" => return Ok(HoldStop::BeforeOwnTurn),
        "end_step" => PriorityStep::End,
        "end" => return Err(invalid_priority_input()),
        _ => serde_json::from_value(json!(value)).map_err(|_| invalid_priority_input())?,
    };
    if matches!(step, PriorityStep::Opening | PriorityStep::Untap) {
        return Err(invalid_priority_input());
    }
    Ok(HoldStop::Step(step))
}

fn encode_priority_stop(stop: HoldStop) -> Result<Value, Error> {
    match stop {
        HoldStop::Phase(PriorityPhase::Combat) => Ok(json!("combat")),
        HoldStop::Phase(PriorityPhase::PrecombatMain) => Ok(json!("precombat_main")),
        HoldStop::Phase(PriorityPhase::PostcombatMain) => Ok(json!("postcombat_main")),
        HoldStop::BeforeOwnTurn => Ok(json!("before_my_turn")),
        HoldStop::Step(PriorityStep::End) => Ok(json!("end_step")),
        HoldStop::Step(step) if !matches!(step, PriorityStep::Opening | PriorityStep::Untap) => {
            serde_json::to_value(step).map_err(|_| invalid_priority_output())
        }
        _ => Err(invalid_priority_output()),
    }
}

fn encode_priority_holds(holds: &PriorityHoldView, seats: &[String]) -> Result<Value, Error> {
    let stops = |values: &[HoldStop]| {
        values
            .iter()
            .copied()
            .map(encode_priority_stop)
            .collect::<Result<Vec<_>, _>>()
    };
    let mut seat_steps = Map::new();
    for entry in &holds.seat_steps {
        let seat = seats
            .get(usize::from(entry.active_seat.0))
            .ok_or_else(invalid_priority_output)?;
        seat_steps.insert(seat.clone(), json!(stops(&entry.stops)?));
    }
    let mut result = json!({"steps": stops(&holds.steps)?, "seat_steps": seat_steps, "preserve_empty": holds.preserve_empty});
    if let Some(turn) = holds.resume_turn_after {
        result["resume_turn_after"] = json!(turn);
    }
    if holds.concede_on_return {
        result["concede_on_return"] = json!(true);
    }
    Ok(result)
}

fn priority_receipt(
    status: &PriorityStatus,
    seats: &[String],
    legacy: bool,
) -> Result<Value, Error> {
    let holds = status
        .holds
        .as_ref()
        .map(|holds| encode_priority_holds(holds, seats))
        .transpose()?;
    if legacy {
        return Ok(json!({"holds": holds}));
    }
    let seat = seats
        .get(usize::from(status.seat.0))
        .ok_or_else(invalid_priority_output)?;
    let boundary = status.applies_after;
    let mut applies_after =
        json!({"state_revision": boundary.state_revision, "turn_sequence": boundary.turn_sequence});
    if let Some(decision) = boundary.decision_id {
        applies_after["decision_id"] = json!(decision.0.to_string());
    }
    let mut policy = json!({
        "version": 1, "seat": seat, "revision": format!("{:032x}", status.policy_revision),
        "enforced_by": "match", "scopes": ["empty_windows"], "applies_after": applies_after,
    });
    if let Some(request_id) = &status.request_id {
        policy["request_id"] = json!(request_id);
    }
    Ok(json!({"holds": holds, "policy": policy}))
}

pub(crate) fn priority_holds_recorded(
    game: &mut Game,
    seat: SeatId,
    seats: &[String],
    body: Option<&[u8]>,
    legacy_nonce: &str,
) -> Result<(Value, Option<PriorityEdit>), Error> {
    let viewer = Viewer::Seat(seat);
    let current = game.priority_status(viewer)?;
    if !current.enabled {
        return Ok((
            json!({"ok": false, "code": "priority_controls_unavailable"}),
            None,
        ));
    }
    let Some(body) = body else {
        return Ok((
            json!({"ok": true, "changed": false, "receipt": priority_receipt(&current, seats, false)?}),
            None,
        ));
    };
    let input: PriorityHoldsInput =
        serde_json::from_slice(body).map_err(|_| invalid_priority_input())?;
    let legacy = input.policy.is_none();
    let (expected_policy_revision, request_id) = if let Some(policy) = input.policy {
        if policy.version != 1 || policy.expected_revision.len() != 32 {
            return Err(invalid_priority_input());
        }
        let revision = u64::from_str_radix(&policy.expected_revision, 16).map_err(|_| {
            Error::new(
                ErrorCode::StaleRevision,
                "Native priority revision is outside this match",
            )
        })?;
        (revision, policy.request_id)
    } else {
        (current.policy_revision, legacy_nonce.to_owned())
    };
    let stops = |values: Vec<String>| {
        values
            .into_iter()
            .map(|value| decode_priority_stop(&value))
            .collect::<Result<Vec<_>, _>>()
    };
    let seat_steps = input
        .seat_steps
        .into_iter()
        .map(|(label, values)| {
            let position = seats
                .iter()
                .position(|seat| seat == &label)
                .ok_or_else(invalid_priority_input)?;
            let active_seat =
                SeatId(u16::try_from(position).map_err(|_| invalid_priority_input())?);
            Ok(SeatStops {
                active_seat,
                stops: stops(values)?,
            })
        })
        .collect::<Result<_, Error>>()?;
    let edit = PriorityEdit {
        expected_policy_revision,
        request_id,
        holds: PriorityHoldView {
            preserve_empty: input.preserve_empty,
            steps: stops(input.steps)?,
            seat_steps,
            resume_turn_after: input.resume_turn_after,
            concede_on_return: input.concede_on_return,
        },
    };
    let receipt = game.edit_priority(viewer, &edit)?;
    let changed = receipt.policy_revision != current.policy_revision;
    Ok((
        json!({
            "ok": true, "changed": changed,
            "receipt": priority_receipt(&receipt, seats, legacy)?,
        }),
        changed.then_some(edit),
    ))
}

fn invalid_priority_input() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "Invalid native priority settings",
    )
}

fn invalid_priority_output() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "Native priority settings are outside the application format",
    )
}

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
            StackKind::ActivatedAbility => "activated_ability",
            StackKind::TriggeredAbility => "triggered_ability",
        },
        "ctl": label(observation, item.controller),
        "label": item.name.as_deref().unwrap_or("Stack item"),
        "targets": item.targets.iter().filter_map(|target| target_ref(observation, target)).collect::<Vec<_>>(),
        });
        if let (Some(definition), Some(name)) = (&item.definition, &item.name) {
            row["n"] = json!(name);
            row["cid"] = json!(definition.chars().take(8).collect::<String>());
        }
        if let Some(note) = &item.note {
            row["notes"] = json!(note);
        }
        if let Some(card) = item.source.and_then(|object| observation.visible_card(object)) {
            row["source"] = json!(card.public_ref);
            if item.kind != StackKind::Spell
                && !card.face_down
                && item.definition.is_some() && item.definition == card.definition
                && observation.players.iter().flat_map(|player| &player.battlefield).any(|entry| entry.reference == card.reference)
            {
                row["trace"] = json!({"source": {"ref": card.public_ref}});
            }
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
            let defender = match assignment.recipient() {
                crate::game::combat::AttackRecipient::Player(seat) => label(observation, seat)?,
                crate::game::combat::AttackRecipient::Object(recipient) => {
                    let target = observation
                        .players
                        .iter()
                        .flat_map(|player| &player.battlefield)
                        .find(|row| {
                            row.reference == recipient.permanent.object && !row.phased_out
                        })?;
                    target.public_ref.as_str()
                }
            };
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
    let mut capture = json!({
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
            "combat": {
                "atk": attacks, "blk": blockers, "damage_step": observation.combat_damage_step,
                "first_strike_step": u8::from(observation.first_strike_step),
            },
        },
        "decision": decision,
        "lifecycle": lifecycle,
    });
    if observation.priority_controls {
        capture["lifecycle"]["native_priority_controls"] = json!(true);
        if observation.priority_auto_pass_empty {
            capture["state"]["turn"]["fast_empty_priority"] = json!(true);
        }
    }
    if let Some(active) = &observation.active_yield {
        capture["lifecycle"]["active_yield"] = json!(active);
    }
    if !observation.attack_bands.is_empty() {
        let bands = observation
            .attack_bands
            .iter()
            .map(|band| {
                band.members
                    .iter()
                    .filter_map(|member| {
                        observation
                            .attacks
                            .iter()
                            .any(|attack| attack.attacker == *member)
                            .then(|| observation.visible_card(*member))
                            .flatten()
                            .filter(|card| !card.phased_out)
                            .map(|card| &card.public_ref)
                    })
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        capture["state"]["combat"]["bands"] = json!(bands);
    }
    Ok(capture)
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
    if card.phased_out {
        value["phased_out"] = json!(true);
    }
    if let Some(protector) = card
        .battle_protector
        .and_then(|seat| label(observation, seat))
    {
        value["protect"] = json!(protector);
    }
    if let Some(name) = &card.name {
        value["n"] = json!(name);
        value["cid"] = json!(
            card.definition
                .as_ref()
                .map(|identity| identity.chars().take(8).collect::<String>())
        );
        if let Some(printing) = &card.printing {
            value["printing"] = json!(printing);
        }
    }
    if card.name.is_some() || card.current_characteristics {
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
                .copied()
                .map(keyword_label)
                .collect::<Vec<_>>()
        );
        if let Some(power) = card.power {
            value["p"] = json!(power);
        }
        if let Some(toughness) = card.toughness {
            value["q"] = json!(toughness);
        }
    }
    if !card.counters.is_empty() {
        value["ctr"] = json!(card.counters);
    }
    if card.marked_damage > 0 {
        value["dmg"] = json!(card.marked_damage);
    }
    if let Some(host) = card
        .attached_to
        .and_then(|object| observation.visible_card(object))
    {
        value["at"] = json!(host.public_ref);
    }
    if let Some(partner) = card.paired_with.and_then(|reference| {
        observation
            .players
            .iter()
            .flat_map(|player| &player.battlefield)
            .find(|candidate| candidate.reference == reference)
    }) {
        value["paired_with"] = json!(partner.public_ref);
    }
    value
}

fn keyword_label(keyword: Keyword) -> &'static str {
    match keyword {
        Keyword::Flying => "Flying",
        Keyword::Reach => "Reach",
        Keyword::Vigilance => "Vigilance",
        Keyword::Haste => "Haste",
        Keyword::Defender => "Defender",
        Keyword::FirstStrike => "First strike",
        Keyword::DoubleStrike => "Double strike",
        Keyword::Trample => "Trample",
        Keyword::Deathtouch => "Deathtouch",
        Keyword::Lifelink => "Lifelink",
        Keyword::Menace => "Menace",
        Keyword::Hexproof => "Hexproof",
        Keyword::Shroud => "Shroud",
        Keyword::Indestructible => "Indestructible",
        Keyword::Phasing => "Phasing",
        Keyword::Banding => "Banding",
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BrowserResponse {
    pub(crate) expected_revision: u64,
    pub(crate) decision_id: DecisionId,
    pub(crate) offer_id: OfferId,
    choices: Map<String, Value>,
}

impl BrowserResponse {
    pub(crate) fn decode(data: &[u8], invalid: &'static str) -> Result<Self, Error> {
        serde_json::from_slice(data).map_err(|_| Error::new(ErrorCode::InvalidSelection, invalid))
    }
}

pub fn quote_payment(game: &Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    quote_payment_input(
        game,
        pilot,
        BrowserResponse::decode(data, "Invalid payment quote encoding")?,
    )
}

pub(crate) fn quote_payment_input(
    game: &Game,
    pilot: SeatId,
    input: BrowserResponse,
) -> Result<Value, Error> {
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
    if decision.id != input.decision_id {
        return Err(Error::new(ErrorCode::StaleDecision, "The decision changed"));
    }
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.id == input.offer_id)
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
    let mut response = json!({
        "ok": true, "can_finish": quote.can_finish,
        "fields": quote_fields(&observation, offer, &quote.next)?,
    });
    if let Some(price) = quote.price {
        response["price"] = json!({"generic": price.generic.to_string(), "colored": price.colored});
    }
    if !quote.updates.is_empty() {
        response["updates"] = json!(quote_updates(&observation, offer, &quote.updates)?);
    }
    Ok(response)
}

/// Apply one scoped external response through the same scheduler as a typed native command.
pub fn submit(game: &mut Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    submit_recorded(game, pilot, data).map(|(value, _)| value)
}

pub(crate) fn submit_recorded(
    game: &mut Game,
    pilot: SeatId,
    data: &[u8],
) -> Result<(Value, Command), Error> {
    submit_recorded_input(
        game,
        pilot,
        BrowserResponse::decode(data, "Invalid native response encoding")?,
    )
}

pub(crate) fn submit_recorded_input(
    game: &mut Game,
    pilot: SeatId,
    input: BrowserResponse,
) -> Result<(Value, Command), Error> {
    let mut command = Command {
        pilot,
        expected_revision: input.expected_revision,
        decision_id: input.decision_id,
        offer_id: input.offer_id,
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
    Ok((
        json!({
            "ok": true,
            "revision": transition.revision,
            "status": if game.is_over() {"complete"} else {"active"},
            "event_ids": transition.events.iter().filter_map(|event| match event_scope(event) {
                EventScope::Public => Some(event.id.0),
                EventScope::Seat(seat) if seat == pilot => Some(event.id.0),
                _ => None,
            }).collect::<Vec<_>>(),
        }),
        command,
    ))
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
