//! Scoped display and parsing of native decision slots.

use super::Observation;
use super::browser::{label, target_ref};
use super::library::LibraryChoice;
use crate::game::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection, Target,
};
use serde_json::{Map, Value, json};
/// Decode current *advertised* presentation aliases into the same typed selection
/// consumed by the direct native engine. Coupled legality stays in the scheduler.
pub(super) fn selection(
    observation: &Observation,
    offer: &Offer,
    raw: Map<String, Value>,
) -> Result<Selection, Error> {
    if offer.action == crate::game::wire::Action::Pass {
        return pass_selection(offer, raw);
    }
    if let Some(advice) = observation.library_advice()
        && let Some(decision) = observation.decision.as_ref()
        && let Some(choice) = LibraryChoice::for_offer(decision.id, offer, advice)?
    {
        return choice.selection(raw);
    }
    if let Some(advice) = observation.private_selection_advice()
        && let Some(decision) = observation.decision.as_ref()
        && let Some(choice) = LibraryChoice::for_private_selection(decision.id, offer, advice)?
    {
        return choice.selection(raw);
    }
    let mut selected = Vec::with_capacity(raw.len());
    for (key, input) in raw {
        let (_, slot) = offer
            .choices
            .iter()
            .enumerate()
            .find(|(index, slot)| key == slot_ref(*index, slot))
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

fn pass_selection(offer: &Offer, raw: Map<String, Value>) -> Result<Selection, Error> {
    let mut selected = Vec::with_capacity(raw.len());
    for (key, input) in raw {
        let ids = match key.as_str() {
            "yield" => vec![input.as_str().ok_or_else(invalid_selection)?.to_owned()],
            "pass_turn_sequence" => vec![
                input
                    .as_u64()
                    .filter(|turn| *turn > 0 && *turn <= 9_007_199_254_740_991)
                    .ok_or_else(invalid_selection)?
                    .to_string(),
            ],
            "ignored_activation_ids" => input
                .as_array()
                .ok_or_else(invalid_selection)?
                .iter()
                .map(|value| {
                    value
                        .as_str()
                        .map(str::to_owned)
                        .ok_or_else(invalid_selection)
                })
                .collect::<Result<_, _>>()?,
            _ => return Err(invalid_selection()),
        };
        let slot = offer
            .choices
            .iter()
            .find(|slot| slot.id == key)
            .ok_or_else(invalid_selection)?;
        let values = ids
            .into_iter()
            .map(|id| ChoiceValue::Option { id })
            .collect::<Vec<_>>();
        if !values.iter().all(|value| slot.accepts(value)) {
            return Err(invalid_selection());
        }
        selected.push(ChoiceInput { slot: key, values });
    }
    Ok(Selection { choices: selected })
}

pub(super) fn options<'a>(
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
            ChoiceValue::CostObject { object } => {
                let card = observation.visible_card(*object).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "An issued cost object is outside the scoped view",
                    )
                })?;
                (
                    card.public_ref.clone(),
                    card.name.clone().unwrap_or_else(|| "Card".into()),
                )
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
                    "pay_life" if slot.id == "entry_life" => observation
                        .entry_advice()
                        .and_then(|entry| match entry.kind {
                            crate::game::events::ZoneChoiceKind::EntryPayLife { amount } => {
                                Some(format!("Pay {amount} life"))
                            }
                            _ => None,
                        })
                        .unwrap_or_else(|| "Pay life".into()),
                    "enter_tapped" if slot.id == "entry_life" => "Enter tapped".into(),
                    "W" if slot.id == "entry_color" => "White".into(),
                    "U" if slot.id == "entry_color" => "Blue".into(),
                    "B" if slot.id == "entry_color" => "Black".into(),
                    "R" if slot.id == "entry_color" => "Red".into(),
                    "G" if slot.id == "entry_color" => "Green".into(),
                    _ => crate::game::actions::mode_id(value).map_or_else(
                        || format!("Option {}", index + 1),
                        |mode| format!("Mode {}", mode.0),
                    ),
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
            ChoiceValue::ManaSourceMode { source, mode, .. } => {
                let card = observation.visible_card(*source).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "An issued mana source is outside the scoped view",
                    )
                })?;
                (
                    format!("{}-{}", card.public_ref, index + 1),
                    format!(
                        "{} · {}",
                        card.name.as_deref().unwrap_or("Mana source"),
                        mode_label(mode)
                    ),
                )
            }
            ChoiceValue::PaidManaSource {
                source,
                mode,
                input,
                ..
            } => {
                let card = observation.visible_card(*source).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "An issued mana source is outside the scoped view",
                    )
                })?;
                (
                    format!("{}-{}", card.public_ref, index + 1),
                    format!(
                        "{} · Spend {input:?} · {}",
                        card.name.as_deref().unwrap_or("Mana source"),
                        mode_label(mode)
                    ),
                )
            }
            ChoiceValue::ManaOutput { mode } => (format!("output-{}", index + 1), mode_label(mode)),
        };
        rows.push((key, caption, value));
    }
    Ok(rows)
}

fn slot_ref(index: usize, slot: &ChoiceSlot) -> String {
    if slot.id == "trigger_order" {
        "triggers".into()
    } else {
        format!("slot-{}", index + 1)
    }
}

pub(super) fn choice_field(
    observation: &Observation,
    slot: &ChoiceSlot,
    index: usize,
) -> Result<Value, Error> {
    quoted_field(observation, slot, slot, index)
}

pub(super) fn quote_fields(
    observation: &Observation,
    offer: &Offer,
    next: &[ChoiceSlot],
) -> Result<Vec<Value>, Error> {
    next.iter()
        .map(|quoted| {
            let (index, original) = offer
                .choices
                .iter()
                .enumerate()
                .find(|(_, slot)| slot.id == quoted.id)
                .ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "The quoted slot is outside the issued form",
                    )
                })?;
            quoted_field(observation, original, quoted, index)
        })
        .collect()
}

fn quoted_field(
    observation: &Observation,
    slot: &ChoiceSlot,
    quoted: &ChoiceSlot,
    index: usize,
) -> Result<Value, Error> {
    let name = slot_ref(index, slot);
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
        .unwrap_or_else(|| slot_label(&slot.id, index));
    if let [
        ChoiceValue::NumberRange {
            minimum,
            maximum,
            suggested,
        },
    ] = quoted.options.as_slice()
    {
        return Ok(json!({
            "name": name, "label": label, "control": "integer", "required": slot.min > 0,
            "minimum": minimum, "maximum": maximum, "default": suggested,
            "native_payment_role": payment_role(&slot.id),
        }));
    }
    let options = options(observation, slot)?
        .into_iter()
        .filter(|(_, _, value)| quoted.accepts(value))
        .map(|(value, label, _)| json!({"value": value, "label": label}))
        .collect::<Vec<_>>();
    let mut field = json!({
        "name": name, "label": label, "control": "refs", "required": slot.min > 0,
        "minimum": slot.min, "maximum": slot.max, "options": options,
        "ordered": matches!(slot.id.as_str(), "mana_sources" | "trigger_order" | "bottom_order"),
        "native_payment_role": payment_role(&slot.id),
    });
    if let [ChoiceValue::Option { id }] = slot.options.as_slice()
        && slot.id == "concede"
        && id == "confirm"
    {
        // The existing staged dialog always asks for an explicit click.
        field["default"] = json!(["option-1"]);
    }
    Ok(field)
}

fn mode_label(mode: &ManaModeId) -> String {
    match mode {
        ManaModeId::Fixed => "Produce the available mana".into(),
        ManaModeId::Zero => "Produce no mana".into(),
        ManaModeId::Color(color) => format!("Produce {color:?} mana"),
    }
}

fn slot_label(id: &str, index: usize) -> String {
    match id {
        "payment" => "Payment method".into(),
        "mana_sources" => "Mana sources in activation order".into(),
        "mana_output" => "Mana output".into(),
        "trigger_order" => "Trigger order".into(),
        "mode" => "Choose a mode".into(),
        "entry_life" => "Life payment".into(),
        "entry_color" => "Color".into(),
        "replacement" => "Replacement choice".into(),
        "keep_legend" => "Legend to keep".into(),
        id if id.starts_with("target_") => format!("Target {}", index + 1),
        id if id.starts_with("spend_") => format!("Spend {} mana", id[6..].to_uppercase()),
        id if id.starts_with("reserve_") => format!("Reserve {} mana", id[8..].to_uppercase()),
        _ => format!("Choice {}", index + 1),
    }
}

fn payment_role(id: &str) -> Option<&'static str> {
    if id == "payment" {
        Some("mode")
    } else if id == "mana_sources" || id.starts_with("spend_") || id.starts_with("reserve_") {
        Some("extension")
    } else {
        None
    }
}

fn invalid_selection() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "A choice does not match the issued form",
    )
}
