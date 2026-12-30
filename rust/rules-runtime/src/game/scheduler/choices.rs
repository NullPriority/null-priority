use super::placement;
use super::types::{PendingDecision, PendingKind};
use super::{invalid_state, turn};
use crate::game::actions::{self, PriorityContext};
use crate::game::artifacts::Catalog;
use crate::game::combat;
use crate::game::events::{
    ReplacementChoice, ReplacementSelection, TriggerId, TriggerOrder, ZoneSelection,
};
use crate::game::sba::{self, SbaChoice, SbaSelection};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Decision, DecisionKind, Error, ErrorCode, ErrorContext, Offer,
    OfferId, Selection, Target,
};
use std::collections::BTreeSet;

pub(super) fn decision_for(
    catalog: &Catalog,
    state: &State,
    pending: &PendingDecision,
) -> Result<Decision, Error> {
    let seat = pending.actor;
    let offers = match &pending.kind {
        PendingKind::Opening => {
            let penalty = mulligan_penalty(state, seat)?;
            let choices = if penalty == 0 {
                Vec::new()
            } else {
                vec![hand_slot(state, seat, "bottom", penalty)?]
            };
            let mut offers = vec![offer(0, Action::Keep, choices)];
            if penalty < state.config().opening_hand_size {
                offers.push(offer(1, Action::Mulligan, Vec::new()));
            }
            offers
        }
        PendingKind::Priority => {
            let mut offers = vec![offer(0, Action::Pass, Vec::new())];
            offers.extend(actions::priority_offers(
                state,
                catalog,
                &seat,
                priority_context(state, seat),
            )?);
            // Action offer IDs remain intact; concession occupies a reserved slot.
            offers.push(offer(
                u32::MAX,
                Action::Concede,
                vec![choice_slot("concede", 1, [option("confirm")])],
            ));
            super::policies::append_pass_choices(state, catalog, seat, &mut offers);
            offers
        }
        PendingKind::CleanupDiscard { count } => {
            vec![offer(
                0,
                Action::Choose,
                vec![hand_slot(state, seat, "discard", *count)?],
            )]
        }
        PendingKind::Combat { prompt, .. } => {
            vec![combat::offer(catalog, state, seat, *prompt)?]
        }
        PendingKind::CombatReplacement(continuation) => {
            vec![offer(
                0,
                Action::Choose,
                vec![damage_replacement_slot(continuation.choice())],
            )]
        }
        PendingKind::Effect(continuation) => {
            vec![offer(0, Action::Choose, continuation.choice_slots())]
        }
        PendingKind::CommanderZone { request, .. } => vec![commander_offer(request.object)],
        PendingKind::StateBased { continuation, .. } => match sba::choice(continuation) {
            SbaChoice::Commander(request) => vec![commander_offer(request.object)],
            SbaChoice::Legend { candidates, .. } => vec![offer(
                0,
                Action::Choose,
                vec![choice_slot(
                    "keep_legend",
                    1,
                    candidates.iter().copied().map(object_option),
                )],
            )],
        },
        PendingKind::TriggerTarget { trigger, .. } => {
            let slots = placement::target_slots(catalog, state, trigger)?
                .filter(|slots| !slots.is_empty())
                .ok_or_else(|| invalid_state("Trigger nomination no longer has legal choices"))?;
            vec![offer(
                0,
                Action::ChooseTriggerTargets {
                    ability: trigger.ability.clone(),
                },
                slots,
            )]
        }
        PendingKind::TriggerOrder { request, .. } => {
            let count = slot_count(request.triggers.len())?;
            vec![offer(
                0,
                Action::Choose,
                vec![choice_slot(
                    "trigger_order",
                    count,
                    request
                        .triggers
                        .iter()
                        .map(|trigger| trigger_option(trigger.id)),
                )],
            )]
        }
    };
    if offers.is_empty()
        || offers
            .iter()
            .map(|offer| offer.id)
            .collect::<BTreeSet<_>>()
            .len()
            != offers.len()
    {
        return Err(invalid_state("Decision offer identities are inconsistent"));
    }
    Ok(Decision {
        id: pending.id,
        actor: seat,
        revision: state.revision(),
        kind: if matches!(pending.kind, PendingKind::Priority) {
            DecisionKind::Priority
        } else {
            DecisionKind::Choice
        },
        offers,
    })
}

pub(crate) fn priority_context(state: &State, actor: SeatId) -> PriorityContext {
    let turn = turn(state);
    PriorityContext {
        is_active_player: turn.active == actor,
        in_main_phase: matches!(
            turn.step,
            super::Step::PrecombatMain | super::Step::PostcombatMain
        ),
        stack_is_empty: state.scheduler.stack.is_empty(),
    }
}

pub(super) fn mulligan_penalty(state: &State, seat: SeatId) -> Result<usize, Error> {
    let free = state
        .config()
        .effective_free_mulligans(state.players().len());
    let taken = state.player(seat)?.mulligans_taken;
    usize::try_from(taken.saturating_sub(free)).map_err(invalid_state)
}

pub(super) fn validate_selection(offer: &Offer, selection: &Selection) -> Result<(), Error> {
    check_offered_inputs(offer, selection, true)
}

pub(super) fn validate_prefix(offer: &Offer, selection: &Selection) -> Result<(), Error> {
    check_offered_inputs(offer, selection, false)
}

fn check_offered_inputs(offer: &Offer, selection: &Selection, complete: bool) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for input in &selection.choices {
        if !seen.insert(input.slot.as_str()) {
            return Err(selection_error("Repeated choice slot"));
        }
        let slot = offer
            .choices
            .iter()
            .find(|slot| slot.id == input.slot)
            .ok_or_else(|| selection_error("Choice slot was not offered"))?;
        if input.values.len() > usize::from(slot.max)
            || (complete && input.values.len() < usize::from(slot.min))
        {
            return Err(slot_error(slot, "Invalid number of choices for slot"));
        }
        for (index, selected) in input.values.iter().enumerate() {
            if input.values[..index].contains(selected) || !slot.accepts(selected) {
                return Err(slot_error(slot, "Choice was duplicated or not offered"));
            }
        }
    }
    if complete
        && let Some(slot) = offer
            .choices
            .iter()
            .find(|slot| slot.min > 0 && !seen.contains(slot.id.as_str()))
    {
        return Err(slot_error(slot, "Missing required choice slot"));
    }
    Ok(())
}

pub(super) fn objects_for(selection: &Selection, id: &str) -> Result<Vec<ObjectRef>, Error> {
    values(selection, id)
        .iter()
        .map(|value| match value {
            ChoiceValue::Target {
                target: Target::Object { object },
            } => Ok(*object),
            _ => Err(selection_error("Expected an object choice")),
        })
        .collect()
}

fn commander_offer(object: ObjectRef) -> Offer {
    offer(
        0,
        Action::CommanderZone { source: object },
        vec![choice_slot(
            "commander_zone",
            1,
            [option("remain"), option("command")],
        )],
    )
}

fn object_option(object: ObjectRef) -> ChoiceValue {
    ChoiceValue::Target {
        target: Target::Object { object },
    }
}

pub(super) fn selected_sba(
    choice: &SbaChoice,
    selection: &Selection,
) -> Result<SbaSelection, Error> {
    match choice {
        SbaChoice::Commander(_) => Ok(SbaSelection::CommanderZone {
            move_to_command: selected_commander_move(selection)?,
        }),
        SbaChoice::Legend { .. } => match objects_for(selection, "keep_legend")?.as_slice() {
            [object] => Ok(SbaSelection::KeepLegend { object: *object }),
            _ => Err(selection_error("Expected one legendary permanent to keep")),
        },
    }
}

pub(super) fn selected_commander_move(selection: &Selection) -> Result<bool, Error> {
    let selected = single_value(selection, "commander_zone")?;
    match selected {
        ChoiceValue::Option { id } if id == "command" => Ok(true),
        ChoiceValue::Option { id } if id == "remain" => Ok(false),
        _ => Err(selection_error("Expected a commander destination")),
    }
}

pub(crate) fn optional_effect_slot() -> ChoiceSlot {
    choice_slot("optional_effect", 1, [option("apply"), option("decline")])
}

pub(crate) fn decode_optional_effect(
    selection: &Selection,
) -> Result<crate::game::effects::OptionalAnswer, Error> {
    match single_value(selection, "optional_effect")? {
        ChoiceValue::Option { id } if id == "apply" => {
            Ok(crate::game::effects::OptionalAnswer::Apply)
        }
        ChoiceValue::Option { id } if id == "decline" => {
            Ok(crate::game::effects::OptionalAnswer::Decline)
        }
        _ => Err(selection_error(
            "Expected an offered optional effect response",
        )),
    }
}
const REPLACEMENT_SLOT: &str = "replacement";
const ZONE_REPLACEMENTS: [(&str, ZoneSelection); 2] = [
    ("normal", ZoneSelection::Normal),
    ("command", ZoneSelection::Command),
];

pub(crate) fn damage_replacement_slot(choice: &ReplacementChoice) -> ChoiceSlot {
    replacement_slot((0..choice.alternatives.len()).map(damage_replacement_id))
}

pub(crate) fn zone_replacement_slot() -> ChoiceSlot {
    replacement_slot(ZONE_REPLACEMENTS.iter().map(|(id, _)| (*id).to_owned()))
}

pub(crate) fn decode_damage_replacement(
    choice: &ReplacementChoice,
    selection: &Selection,
) -> Result<ReplacementSelection, Error> {
    let id = replacement_id(selection)?;
    choice
        .alternatives
        .iter()
        .enumerate()
        .find(|(index, _)| damage_replacement_id(*index) == id)
        .map(|(_, option)| option.selection.clone())
        .ok_or_else(|| selection_error("Replacement is no longer offered"))
}

pub(crate) fn decode_zone_replacement(selection: &Selection) -> Result<ZoneSelection, Error> {
    let id = replacement_id(selection)?;
    ZONE_REPLACEMENTS
        .into_iter()
        .find(|(offered, _)| *offered == id)
        .map(|(_, choice)| choice)
        .ok_or_else(|| selection_error("Replacement is no longer offered"))
}

/// Return only an opaque decision-local key. Rules owners bind the resulting
/// typed value to the saved proposal, affected seat, and current incarnation.
fn replacement_id(selection: &Selection) -> Result<&str, Error> {
    if let [input] = selection.choices.as_slice()
        && input.slot == REPLACEMENT_SLOT
        && let [ChoiceValue::Option { id }] = input.values.as_slice()
    {
        return Ok(id);
    }
    Err(selection_error("Expected exactly one replacement option"))
}

fn replacement_slot(ids: impl IntoIterator<Item = String>) -> ChoiceSlot {
    choice_slot(
        REPLACEMENT_SLOT,
        1,
        ids.into_iter().map(|id| ChoiceValue::Option { id }),
    )
}

fn damage_replacement_id(index: usize) -> String {
    format!("replacement:{index}")
}
pub(super) fn selected_trigger_order(
    request: &TriggerOrder,
    selection: &Selection,
) -> Result<Vec<TriggerId>, Error> {
    values(selection, "trigger_order")
        .iter()
        .map(|value| {
            request
                .triggers
                .iter()
                .find(|trigger| trigger_option(trigger.id) == *value)
                .map(|trigger| trigger.id)
                .ok_or_else(|| selection_error("Trigger is no longer offered"))
        })
        .collect()
}

pub(super) fn trigger_option(id: TriggerId) -> ChoiceValue {
    option(&format!("trigger:{}", id.0))
}

fn option(id: &str) -> ChoiceValue {
    ChoiceValue::Option { id: id.into() }
}

fn hand_slot(state: &State, seat: SeatId, id: &str, count: usize) -> Result<ChoiceSlot, Error> {
    let count = slot_count(count)?;
    let objects = state
        .objects_in(seat, Zone::Hand)
        .iter()
        .map(|id| {
            let object = state
                .card(*id)
                .ok_or_else(|| invalid_state("Hand refers to a missing card"))?
                .reference();
            Ok(ChoiceValue::Target {
                target: Target::Object { object },
            })
        })
        .collect::<Result<Vec<_>, Error>>()?;
    Ok(choice_slot(id, count, objects))
}

fn slot_count(size: usize) -> Result<u16, Error> {
    u16::try_from(size).map_err(invalid_state)
}

fn choice_slot(id: &str, count: u16, values: impl IntoIterator<Item = ChoiceValue>) -> ChoiceSlot {
    ChoiceSlot {
        id: id.into(),
        min: count,
        max: count,
        options: values.into_iter().collect(),
    }
}

fn offer(id: u32, action: Action, choices: Vec<ChoiceSlot>) -> Offer {
    Offer {
        id: OfferId(id),
        action,
        choices,
    }
}

fn values<'a>(selection: &'a Selection, id: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|choice| choice.slot == id)
        .map_or(&[], |choice| choice.values.as_slice())
}

fn single_value<'a>(selection: &'a Selection, slot: &str) -> Result<&'a ChoiceValue, Error> {
    match values(selection, slot) {
        [value] => Ok(value),
        _ => Err(selection_error("Expected exactly one choice")),
    }
}

fn slot_error(slot: &ChoiceSlot, detail: &str) -> Error {
    selection_error(detail).with_context(ErrorContext {
        slot: Some(slot.id.clone()),
        ..ErrorContext::default()
    })
}
fn selection_error(message: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}
