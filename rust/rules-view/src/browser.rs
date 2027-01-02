//! Protocol 3.0 presentation built only from a scoped native observation.

#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

use super::decision::project_decision;
use super::forms::{quote_fields, quote_updates, selection};
use super::{CardView, Observation, PlayerView, short_card_id, stack_ref, viewer_seat};
use crate::host::{BrowserGameHost, EventScope, ViewHost};
use np_rules_state_data::artifacts::{CardType, Keyword};

use np_rules_state_data::scheduler::{PriorityEdit, PriorityHoldView, PriorityStatus, StackKind, Step};
use np_rules_state_data::state::{ExileDesignationKind, FaceDownForm, GameResult, SeatId, SiegeMode};
use np_rules_state_data::wire::{
    Command, DecisionId, Error, ErrorCode, OfferId, PaymentQuoteRequest, Selection, Target, Viewer,
};
use np_rule_kernel::priority::window::{HoldStop, SeatStops};
use np_rule_kernel::priority::yield_policy::{Phase as PriorityPhase, Step as PriorityStep};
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

pub fn priority_holds_recorded(
    game: &mut impl BrowserGameHost,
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

pub fn capture(host: &dyn ViewHost, observation: &Observation) -> Result<Value, Error> {
    let viewer = viewer_seat(observation.viewer);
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
        .map(|decision| project_decision(host, observation, decision))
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
            row["cid"] = json!(short_card_id(definition));
        }
        if let Some(note) = &item.note {
            row["notes"] = json!(note);
        }
        if let Some(card) = item.source.and_then(|object| observation.visible_card(object)) {
            row["source"] = json!(card.public_ref);
            if item.kind != StackKind::Spell
                && !card.face_down
                && item.definition.is_some() && item.definition == card.definition
                && observation.battlefield_card(card.reference).is_some()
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
            let defender = match assignment.permanent {
                None => label(observation, assignment.defender)?,
                Some(permanent) => {
                    let target = observation
                        .battlefield_card(permanent.object)
                        .filter(|row| !row.phased_out)?;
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
                            .then(|| observation.battlefield_card(*member))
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
    if let Some(speed) = player.speed {
        value["speed"] = json!(speed);
    }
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

fn card_type_label(kind: CardType) -> &'static str {
    match kind {
        CardType::Land => "Land",
        CardType::Creature => "Creature",
        CardType::Artifact => "Artifact",
        CardType::Enchantment => "Enchantment",
        CardType::Instant => "Instant",
        CardType::Sorcery => "Sorcery",
        CardType::Planeswalker => "Planeswalker",
        CardType::Battle => "Battle",
        CardType::Kindred => "Kindred",
        CardType::Dungeon => "Dungeon",
    }
}

fn face_down_form_label(form: FaceDownForm) -> &'static str {
    match form {
        FaceDownForm::Manifest => "manifest",
        FaceDownForm::Morph => "morph",
        FaceDownForm::Disguise => "disguise",
        FaceDownForm::Cloak => "cloak",
        FaceDownForm::Megamorph => "megamorph",
    }
}

fn exile_designation_label(kind: ExileDesignationKind) -> &'static str {
    match kind {
        ExileDesignationKind::Suspend => "suspend",
        ExileDesignationKind::Madness => "madness",
        ExileDesignationKind::Foretell => "foretell",
        ExileDesignationKind::Plot => "plot",
        ExileDesignationKind::Warp => "warp",
        ExileDesignationKind::Rebound => "rebound",
        ExileDesignationKind::Adventure => "adventure",
    }
}

fn siege_mode_label(mode: SiegeMode) -> &'static str {
    match mode {
        SiegeMode::Khans => "khans",
        SiegeMode::Dragons => "dragons",
    }
}

pub fn project_card(observation: &Observation, card: &CardView) -> Value {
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
    if card.prepared {
        value["prepared"] = json!(true);
    }
    if let Some(form) = card.face_down_form {
        value["face_down_form"] = json!(face_down_form_label(form));
    }
    if let Some(designation) = card.exile_designation {
        value["exile_designation"] = json!(exile_designation_label(designation));
    }
    if let Some(protector) = card
        .battle_protector
        .and_then(|seat| label(observation, seat))
    {
        value["protect"] = json!(protector);
    }
    if let Some(mode) = card.siege_mode {
        value["siege_mode"] = json!(siege_mode_label(mode));
    }
    if card.ward_two {
        value["ward"] = json!(2);
    }
    if card.has_equip_grant {
        value["equip_grant"] = json!(true);
    }
    if card.is_copy {
        value["is_copy"] = json!(true);
    }
    if card.world {
        value["world"] = json!(true);
    }
    if card.case_solved {
        value["case_solved"] = json!(true);
    }
    if let Some(chapter) = card.saga_chapter {
        value["saga_chapter"] = json!(chapter);
    }
    if let Some(doors) = &card.unlocked_doors {
        value["room_doors"] = json!({
            "faces": &doors.faces,
            "unlocked": doors.unlocked_names(),
        });
    }
    if let Some(leveler) = &card.leveler_progress {
        let mut payload = json!({
            "level": leveler.level,
        });
        if let Some(band) = leveler.active_band {
            payload["active_band"] = json!(band);
        }
        if let Some(min) = leveler.minimum_level {
            payload["min_level"] = json!(min);
        }
        if let Some(max) = leveler.maximum_level {
            payload["max_level"] = json!(max);
        }
        if let Some(power) = leveler.power {
            payload["p"] = json!(power);
        }
        if let Some(toughness) = leveler.toughness {
            payload["q"] = json!(toughness);
        }
        if !leveler.keywords.is_empty() {
            payload["k"] = json!(
                leveler
                    .keywords
                    .iter()
                    .copied()
                    .map(Keyword::label)
                    .collect::<Vec<_>>()
            );
        }
        value["leveler"] = payload;
    }
    if let Some(name) = &card.name {
        value["n"] = json!(name);
        value["cid"] = json!(card.definition.as_deref().map(short_card_id));
        if let Some(printing) = &card.printing {
            value["printing"] = json!(printing);
        }
    }
    if card.name.is_some() || card.current_characteristics() {
        value["t"] = json!(
            card.card_types
                .iter()
                .copied()
                .map(card_type_label)
                .collect::<Vec<_>>()
                .join(" ")
        );
        value["k"] = json!(
            card.keywords
                .iter()
                .copied()
                .map(Keyword::label)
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
    if let Some(host) = card.encoded_on.and_then(|reference| observation.battlefield_card(reference)) {
        value["encoded_on"] = json!(host.public_ref);
    }
    if let Some(partner) = card
        .paired_with
        .and_then(|reference| observation.battlefield_card(reference))
    {
        value["paired_with"] = json!(partner.public_ref);
    }
    value
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BrowserResponse {
    pub expected_revision: u64,
    pub decision_id: DecisionId,
    pub offer_id: OfferId,
    choices: Map<String, Value>,
}

impl BrowserResponse {
    pub fn decode(data: &[u8], invalid: &'static str) -> Result<Self, Error> {
        serde_json::from_slice(data).map_err(|_| Error::new(ErrorCode::InvalidSelection, invalid))
    }
}

pub fn quote_payment(game: &impl BrowserGameHost, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    quote_payment_input(
        game,
        pilot,
        BrowserResponse::decode(data, "Invalid payment quote encoding")?,
    )
}

pub fn quote_payment_input(
    game: &impl BrowserGameHost,
    pilot: SeatId,
    input: BrowserResponse,
) -> Result<Value, Error> {
    let viewer = Viewer::Seat(pilot);
    let observation = game.observe_viewer(viewer)?;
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
        prefix: selection(game.view_host(), &observation, offer, input.choices)?,
    };
    let quote = game.quote_payment(viewer, &request)?;
    let mut response = json!({
        "ok": true, "can_finish": quote.can_finish,
        "fields": quote_fields(game.view_host(), &observation, offer, &quote.next)?,
    });
    if let Some(price) = quote.price {
        response["price"] = json!({"generic": price.generic.to_string(), "colored": price.colored});
    }
    if !quote.updates.is_empty() {
        response["updates"] = json!(quote_updates(game.view_host(), &observation, offer, &quote.updates)?);
    }
    Ok(response)
}

/// Apply one scoped external response through the same scheduler as a typed native command.
pub fn submit(game: &mut impl BrowserGameHost, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    submit_recorded(game, pilot, data).map(|(value, _)| value)
}

pub fn submit_recorded(
    game: &mut impl BrowserGameHost,
    pilot: SeatId,
    data: &[u8],
) -> Result<(Value, Command), Error> {
    submit_recorded_input(
        game,
        pilot,
        BrowserResponse::decode(data, "Invalid native response encoding")?,
    )
}

pub fn submit_recorded_input(
    game: &mut impl BrowserGameHost,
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
        let observation = game.observe_viewer(Viewer::Seat(pilot))?;
        if observation.revision == command.expected_revision
            && let Some(decision) = &observation.decision
            && decision.id == command.decision_id
            && let Some(offer) = decision
                .offers
                .iter()
                .find(|offer| offer.id == command.offer_id)
        {
            command.selection = selection(game.view_host(), &observation, offer, input.choices)?;
        }
    }
    let transition = game.submit_command(&command)?;
    Ok((
        json!({
            "ok": true,
            "revision": transition.revision,
            "status": if game.is_over() {"complete"} else {"active"},
            "event_ids": transition.events.iter().filter_map(|event| match game.view_host().event_scope(event) {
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

pub fn step_name(step: Step) -> (&'static str, &'static str) {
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

#[cfg(test)]
mod tests {
    use super::*;
    use np_rules_state_data::artifacts::CardType;
    use np_rules_state_data::state::{FaceDownForm, ObjectId, ObjectRef};

    #[test]
    fn browser_keyword_labels_delegate_directly_to_enum_labels() {
        let all = [
            Keyword::Flying,
            Keyword::Reach,
            Keyword::Vigilance,
            Keyword::Haste,
            Keyword::Defender,
            Keyword::FirstStrike,
            Keyword::DoubleStrike,
            Keyword::Trample,
            Keyword::Deathtouch,
            Keyword::Lifelink,
            Keyword::Menace,
            Keyword::Hexproof,
            Keyword::Shroud,
            Keyword::Indestructible,
            Keyword::Phasing,
            Keyword::Banding,
            Keyword::Annihilator,
            Keyword::BattleCry,
            Keyword::Cascade,
            Keyword::Changeling,
            Keyword::Convoke,
            Keyword::Decayed,
            Keyword::Delve,
            Keyword::Dethrone,
            Keyword::Devoid,
            Keyword::Exalted,
            Keyword::Extort,
            Keyword::Fear,
            Keyword::Flanking,
            Keyword::Flash,
            Keyword::Forestwalk,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Intimidate,
            Keyword::Islandwalk,
            Keyword::ArtifactLandwalk,
            Keyword::LegendaryLandwalk,
            Keyword::Melee,
            Keyword::Modular,
            Keyword::Mountainwalk,
            Keyword::Myriad,
            Keyword::Persist,
            Keyword::Plainswalk,
            Keyword::Protection,
            Keyword::Prowess,
            Keyword::Rebound,
            Keyword::Riot,
            Keyword::Shadow,
            Keyword::Skulk,
            Keyword::SplitSecond,
            Keyword::Storm,
            Keyword::Sunburst,
            Keyword::Swampwalk,
            Keyword::Toxic,
            Keyword::Training,
            Keyword::Undying,
            Keyword::Ward,
            Keyword::Wither,
        ];
        let mut seen = std::collections::BTreeSet::new();
        for keyword in all {
            let label = keyword.label();
            assert!(!label.is_empty());
            assert!(seen.insert(label), "duplicate keyword label: {label}");
        }
        assert_eq!(seen.len(), 58);
        assert_eq!(Keyword::ArtifactLandwalk.label(), "Artifact landwalk");
        assert_eq!(Keyword::LegendaryLandwalk.label(), "Legendary landwalk");
        assert_eq!(Keyword::FirstStrike.label(), "First strike");
        assert_eq!(Keyword::DoubleStrike.label(), "Double strike");
        assert_eq!(Keyword::Banding.label(), "Banding");
        assert_eq!(Keyword::BattleCry.label(), "Battle cry");
        assert_eq!(Keyword::SplitSecond.label(), "Split second");
        assert_eq!(Keyword::Ward.label(), "Ward");
        assert_eq!(Keyword::Toxic.label(), "Toxic");
        assert_eq!(Keyword::Wither.label(), "Wither");
    }

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn project_card_exposes_ward_equip_grant_and_protector_without_leaking_face_down_identity() {}

    #[cfg(any())]
    fn project_card_exposes_ward_equip_grant_and_protector_without_leaking_face_down_identity_deferred() {
        let observation = super::super::observe(
            &np_rules_state_data::artifacts::fixture_catalog(vec![super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000020",
                "View Browser Fixture Land",
            )])
            .unwrap(),
            &np_rules_state_data::state::State::from_fixture(
                &np_rules_state_data::artifacts::fixture_catalog(vec![super::super::fixture_land_definition(
                    "60000000-0000-4000-8000-000000000020",
                    "View Browser Fixture Land",
                )])
                .unwrap(),
                np_rules_state_data::state::Fixture {
                    game_id: "browser-card-fields".into(),
                    seed: 5,
                    first_player: SeatId(0),
                    config: np_rules_state_data::state::GameConfig::default(),
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| np_rules_state_data::state::FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: Vec::new(),
                },
            )
            .unwrap(),
            Viewer::Spectator,
            None,
        )
        .unwrap();

        let disguise = CardView {
            reference: ObjectRef {
                id: ObjectId(90),
                incarnation: 1,
            },
            public_ref: "O90".into(),
            definition: None,
            name: None,
            printing: None,
            owner: SeatId(0),
            controller: SeatId(0),
            tapped: false,
            face_down: true,
            phased_out: false,
            prepared: false,
            case_solved: false,
            card_types: vec![CardType::Creature],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![Keyword::Flying],
            attached_to: None,
            paired_with: None,
            encoded_on: None,
            battle_protector: None,
            face_down_form: Some(FaceDownForm::Disguise),
            ward_two: true,
            has_equip_grant: false,
            is_copy: false,
            world: false,
            saga_chapter: None,
            exile_designation: None,
            siege_mode: None,
            leveler_progress: None,
            unlocked_doors: None,
            colors: Vec::new(),
            protection: Vec::new(),
            current_characteristics: true,
            counters: BTreeMap::new(),
            marked_damage: 0,
            controlled_since_turn_start: false,
        };
        let rendered = project_card(&observation, &disguise);
        assert_eq!(rendered["fd"], json!(1));
        assert_eq!(rendered["face_down_form"], json!("disguise"));
        assert_eq!(rendered["ward"], json!(2));
        assert_eq!(rendered["p"], json!(2));
        assert_eq!(rendered["q"], json!(2));
        assert_eq!(rendered["k"], json!(["Flying"]));
        assert!(rendered.get("n").is_none());
        assert!(rendered.get("cid").is_none());
        assert!(rendered.get("printing").is_none());
        assert!(rendered.get("equip_grant").is_none());
        assert!(rendered.get("is_copy").is_none());
        assert!(rendered.get("world").is_none());
        assert!(rendered.get("saga_chapter").is_none());
        assert!(rendered.get("siege_mode").is_none());
        assert!(rendered.get("leveler").is_none());
        assert!(rendered.get("exile_designation").is_none());

        let mut grantor = disguise.clone();
        grantor.face_down = false;
        grantor.ward_two = false;
        grantor.face_down_form = None;
        grantor.name = Some("Puresteel Paladin".into());
        grantor.definition = Some("60000000-0000-4000-8000-000000000021".into());
        grantor.card_types = vec![CardType::Kindred, CardType::Enchantment];
        grantor.has_equip_grant = true;
        grantor.is_copy = true;
        grantor.world = true;
        grantor.saga_chapter = Some(2);
        grantor.siege_mode = Some(SiegeMode::Dragons);
        grantor.battle_protector = Some(SeatId(1));
        grantor.leveler_progress = Some(super::super::LevelerProgressView {
            level: 3,
            active_band: Some(1),
            minimum_level: Some(3),
            maximum_level: None,
            power: Some(5),
            toughness: Some(5),
            keywords: vec![Keyword::Flying, Keyword::Ward],
        });
        let rendered_grantor = project_card(&observation, &grantor);
        assert_eq!(rendered_grantor["t"], json!("Kindred Enchantment"));
        assert_eq!(rendered_grantor["equip_grant"], json!(true));
        assert_eq!(rendered_grantor["is_copy"], json!(true));
        assert_eq!(rendered_grantor["world"], json!(true));
        assert_eq!(rendered_grantor["saga_chapter"], json!(2));
        assert_eq!(rendered_grantor["siege_mode"], json!("dragons"));
        assert_eq!(rendered_grantor["protect"], json!("B"));
        assert_eq!(rendered_grantor["leveler"]["level"], json!(3));
        assert_eq!(rendered_grantor["leveler"]["active_band"], json!(1));
        assert_eq!(rendered_grantor["leveler"]["min_level"], json!(3));
        assert!(rendered_grantor["leveler"].get("max_level").is_none());
        assert_eq!(rendered_grantor["leveler"]["p"], json!(5));
        assert_eq!(rendered_grantor["leveler"]["q"], json!(5));
        assert_eq!(rendered_grantor["leveler"]["k"], json!(["Flying", "Ward"]));
        assert!(rendered_grantor.get("ward").is_none());

        let mut foretold = disguise.clone();
        foretold.face_down_form = None;
        foretold.ward_two = false;
        foretold.current_characteristics = false;
        foretold.card_types.clear();
        foretold.power = None;
        foretold.toughness = None;
        foretold.keywords.clear();
        foretold.exile_designation = Some(ExileDesignationKind::Foretell);
        let rendered_foretold = project_card(&observation, &foretold);
        assert_eq!(rendered_foretold["fd"], json!(1));
        assert_eq!(rendered_foretold["exile_designation"], json!("foretell"));
        assert!(rendered_foretold.get("n").is_none());
        assert!(rendered_foretold.get("cid").is_none());
        assert!(rendered_foretold.get("t").is_none());
        assert!(rendered_foretold.get("k").is_none());
        assert!(rendered_foretold.get("p").is_none());
        assert!(rendered_foretold.get("q").is_none());
    }
}
