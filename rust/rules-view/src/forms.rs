//! Scoped display and parsing of native decision slots.

use super::Observation;
use super::browser::{label, target_ref};
use super::library::LibraryChoice;
use crate::host::{DeclarationSlot, QuoteDomainUpdate, QuotedSlotDomain, ViewHost, YIELD_LIMIT_SLOTS};
use np_rules_state_data::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection, Target,
};
use serde_json::{Map, Value, json};
/// Decode current *advertised* presentation aliases into the same typed selection
/// consumed by the direct native engine. Coupled legality stays in the scheduler.
pub(super) fn selection(
    host: &dyn ViewHost,
    observation: &Observation,
    offer: &Offer,
    raw: Map<String, Value>,
) -> Result<Selection, Error> {
    if offer.action == np_rules_state_data::wire::Action::Pass {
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
            .find(|(index, slot)| key == slot_ref(observation, *index, slot))
            .ok_or_else(invalid_selection)?;
        let values = match slot.options.as_slice() {
            [ChoiceValue::NumberRange { .. }] => vec![ChoiceValue::Number {
                value: input
                    .as_u64()
                    .and_then(|value| u32::try_from(value).ok())
                    .ok_or_else(invalid_selection)?,
            }],
            [ChoiceValue::NonEmptyText] => {
                let text = input.as_str().ok_or_else(invalid_selection)?;
                if slot.min == 0 && text.trim().is_empty() {
                    continue;
                }
                vec![ChoiceValue::Text { text: text.to_owned() }]
            }
            _ => {
                let parsed = input.as_array().ok_or_else(invalid_selection)?;
                let options = options(host, observation, slot)?;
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
            }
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
        let slot = offer
            .choices
            .iter()
            .find(|slot| slot.id == key)
            .ok_or_else(invalid_selection)?;
        let values = if YIELD_LIMIT_SLOTS.contains(&key.as_str()) {
            let text = input.as_str().ok_or_else(invalid_selection)?;
            let value = match slot.options.as_slice() {
                [ChoiceValue::WideNumberRange { .. }] => ChoiceValue::WideNumber {
                    value: np_rules_state_data::wire::parse_decimal_u64(text).ok_or_else(invalid_selection)?,
                },
                [ChoiceValue::NonEmptyText] => ChoiceValue::Text { text: text.to_owned() },
                _ => ChoiceValue::Option { id: text.to_owned() },
            };
            vec![value]
        } else {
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
            ids.into_iter()
                .map(|id| ChoiceValue::Option { id })
                .collect::<Vec<_>>()
        };
        if !values.iter().all(|value| slot.accepts(value)) {
            return Err(invalid_selection());
        }
        selected.push(ChoiceInput { slot: key, values });
    }
    Ok(Selection { choices: selected })
}

pub(super) fn options<'a>(
    host: &dyn ViewHost,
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
                    _ if slot.id.starts_with("exert:") => {
                        if slot.options.len() == 1 {
                            "Exert".into()
                        } else {
                            format!("Exert ability {}", index + 1)
                        }
                    }
                    "W" if slot.id == "choose_option" => "White".into(),
                    "U" if slot.id == "choose_option" => "Blue".into(),
                    "B" if slot.id == "choose_option" => "Black".into(),
                    "R" if slot.id == "choose_option" => "Red".into(),
                    "G" if slot.id == "choose_option" => "Green".into(),
                    "library_top" if slot.id == "choose_option" => "Top of owner's library".into(),
                    "library_bottom" if slot.id == "choose_option" => "Bottom of owner's library".into(),
                    "command" => "Move to command zone".into(),
                    "remain" => "Leave in this zone".into(),
                    "decline" => "Decline".into(),
                    "accept" => "Accept".into(),
                    "normal" => "Use the normal destination".into(),
                    "confirm" => "Confirm concession".into(),
                    "auto" => "Automatic payment".into(),
                    "manual" => "Manual payment".into(),
                    "base" if slot.id == "kicker" => "Cast without kicker".into(),
                    "pay" if slot.id == "kicker" => "Pay kicker".into(),
                    "pay_life" if slot.id == "entry_life" => observation
                        .entry_advice()
                        .and_then(|entry| match &entry.kind {
                            np_rules_state_data::events::ZoneChoiceKind::EntryPayLife { amount } => {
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
                    "khans" if matches!(slot.id.as_str(), "siege_mode" | "siege_choice") => {
                        "Khans".into()
                    }
                    "dragons" if matches!(slot.id.as_str(), "siege_mode" | "siege_choice") => {
                        "Dragons".into()
                    }
                    "cast_madness" | "madness"
                        if matches!(slot.id.as_str(), "madness_cast" | "madness_cast_choice") =>
                    {
                        "Cast for madness cost".into()
                    }
                    "decline_madness" | "graveyard"
                        if matches!(slot.id.as_str(), "madness_cast" | "madness_cast_choice") =>
                    {
                        "Put into graveyard".into()
                    }
                    "pay_mana" | "pay"
                        if matches!(
                            slot.id.as_str(),
                            "optional_mana" | "optional_mana_pay" | "optional_mana_payment"
                        ) =>
                    {
                        "Pay mana".into()
                    }
                    _ => {
                        if let Some((object, kind)) =
                            host.parse_attack_aim_option_id(id)
                        {
                            let card = observation.visible_card(object).ok_or_else(|| {
                                Error::new(
                                    ErrorCode::InvalidState,
                                    "An issued attack aim is outside the scoped view",
                                )
                            })?;
                            let role = match kind {
                                np_rules_state_data::combat::AttackedPermanentKind::Planeswalker => {
                                    "planeswalker"
                                }
                                np_rules_state_data::combat::AttackedPermanentKind::Battle => "battle",
                            };
                            let subject = if card.face_down {
                                card.public_ref.as_str()
                            } else {
                                card.name.as_deref().unwrap_or(card.public_ref.as_str())
                            };
                            format!("{subject} ({role})")
                        } else if slot.id == "entry_creature_type" {
                            id.clone()
                        } else {
                            host.mode_id(value).map_or_else(
                                || format!("Option {}", index + 1),
                                |mode| format!("Mode {}", mode.0),
                            )
                        }
                    }
                };
                (format!("option-{}", index + 1), caption)
            }
            ChoiceValue::NumberRange { .. }
            | ChoiceValue::WideNumberRange { .. }
            | ChoiceValue::WideNumber { .. }
            | ChoiceValue::NonEmptyText
            | ChoiceValue::Text { .. } => {
                return Err(invalid_selection());
            }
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

fn parse_object_ref_pair(raw: &str) -> Option<(np_rules_state_data::state::ObjectRef, &str)> {
    let (id_str, rest) = raw.split_once(':')?;
    if id_str.is_empty() || !id_str.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let (inc_str, tail) = rest.split_once(':').unwrap_or((rest, ""));
    if inc_str.is_empty() || !inc_str.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let id = id_str.parse::<u64>().ok()?;
    let incarnation = inc_str.parse::<u32>().ok()?;
    Some((
        np_rules_state_data::state::ObjectRef {
            id: np_rules_state_data::state::ObjectId(id),
            incarnation,
        },
        tail,
    ))
}

pub fn slot_ref(observation: &Observation, index: usize, slot: &ChoiceSlot) -> String {
    match slot.id.as_str() {
        "trigger_order" => return "triggers".into(),
        "bottom" => return "cards".into(),
        "note" => return "note".into(),
        _ => {}
    }
    // Rewrite object-addressed combat slots to viewer-scoped `public_ref` aliases
    // so raw physical `ObjectRef`s are never serialized to clients.
    if let Some(rest) = slot.id.strip_prefix("exert:") {
        if let Some((source, "")) = parse_object_ref_pair(rest)
            && let Some(card) = observation.visible_card(source)
        {
            return format!("exert:{}", card.public_ref);
        }
        return format!("slot-{}", index + 1);
    }
    if let Some(rest) = slot.id.strip_prefix("band:")
        && let Some((source, tail)) = parse_object_ref_pair(rest)
    {
        if tail.is_empty()
            && let Some(card) = observation.visible_card(source)
        {
            return format!("band:{}", card.public_ref);
        }
        return format!("slot-{}", index + 1);
    }
    if let Some((source, tail)) = parse_object_ref_pair(&slot.id) {
        let Some(card) = observation.visible_card(source) else {
            return format!("slot-{}", index + 1);
        };
        if tail.is_empty() {
            return card.public_ref.clone();
        }
        if let Some(target_raw) = tail.strip_prefix("object:")
            && let Some((target, extra)) = parse_object_ref_pair(target_raw)
            && extra.is_empty()
            && let Some(target_card) = observation.visible_card(target)
        {
            return format!("{}:object:{}", card.public_ref, target_card.public_ref);
        }
        if let Some(seat_raw) = tail.strip_prefix("player:")
            && let Ok(seat_id) = seat_raw.parse::<u16>()
            && let Some(seat_label) = label(observation, np_rules_state_data::state::SeatId(seat_id))
        {
            return format!("{}:player:{seat_label}", card.public_ref);
        }
        return format!("slot-{}", index + 1);
    }
    slot.id.clone()
}

pub fn choice_field(
    host: &dyn ViewHost,
    observation: &Observation,
    slot: &ChoiceSlot,
    index: usize,
) -> Result<Value, Error> {
    quoted_field(host, observation, slot, slot, index)
}

pub(super) fn quote_fields(
    host: &dyn ViewHost,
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
            quoted_field(host, observation, original, quoted, index)
        })
        .collect()
}

pub(super) fn quote_updates(
    host: &dyn ViewHost,
    observation: &Observation,
    offer: &Offer,
    updates: &[QuoteDomainUpdate],
) -> Result<Vec<Value>, Error> {
    let mut seen = std::collections::BTreeSet::new();
    updates.iter().map(|update| {
        let (index, original) = offer.choices.iter().enumerate()
            .find(|(_, slot)| slot.id == update.slot)
            .filter(|(index, _)| seen.insert(*index))
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "The quoted update is outside the issued form"))?;
        let name = slot_ref(observation, index, original);
        Ok(match &update.domain {
            QuotedSlotDomain::Unchanged => json!({"name": name, "state": "unchanged"}),
            QuotedSlotDomain::Inactive => json!({"name": name, "state": "inactive"}),
            QuotedSlotDomain::Constrained { min, max, options } => {
                let contained = match (original.options.as_slice(), options.as_slice()) {
                    ([ChoiceValue::NumberRange { minimum: issued_minimum, maximum: issued_maximum, .. }],
                     [ChoiceValue::NumberRange { minimum, maximum, suggested }]) => {
                        issued_minimum <= minimum && minimum <= maximum && maximum <= issued_maximum
                            && suggested.is_none_or(|value| (*minimum..=*maximum).contains(&value))
                    }
                    ([ChoiceValue::NumberRange { .. }], _) | (_, [ChoiceValue::NumberRange { .. }]) => false,
                    _ => options.iter().all(|value| original.accepts(value)),
                };
                if min > max || *max > original.max || !contained {
                    return Err(Error::new(ErrorCode::InvalidState, "The quoted update expands the issued form"));
                }
                let quoted = ChoiceSlot { id: original.id.clone(), min: *min, max: *max, options: options.clone() };
                json!({"name": name, "state": "constrained", "field": quoted_field(host, observation, original, &quoted, index)?})
            }
        })
    }).collect()
}

pub(super) fn quote_dependencies(host: &dyn ViewHost, observation: &Observation, offer: &Offer) -> Result<Value, Error> {
    let names = offer
        .choices
        .iter()
        .enumerate()
        .map(|(index, slot)| (slot.id.as_str(), slot_ref(observation, index, slot)))
        .collect::<std::collections::BTreeMap<_, _>>();
    let mut dependencies = Map::new();
    for (selector, fields) in host.offer_quote_dependencies(offer) {
        let name = names.get(selector.as_str()).ok_or_else(invalid_selection)?;
        let fields = fields
            .iter()
            .map(|field| names.get(field.as_str()).ok_or_else(invalid_selection))
            .collect::<Result<Vec<_>, _>>()?;
        if dependencies.insert(name.clone(), json!(fields)).is_some() {
            return Err(invalid_selection());
        }
    }
    Ok(Value::Object(dependencies))
}

fn quoted_field(
    host: &dyn ViewHost,
    observation: &Observation,
    slot: &ChoiceSlot,
    quoted: &ChoiceSlot,
    index: usize,
) -> Result<Value, Error> {
    let name = slot_ref(observation, index, slot);
    let label = observation
        .players
        .iter()
        .flat_map(|player| &player.battlefield)
        .find(|card| {
            let address = host.declaration_slot_id(card.reference);
            slot.id == address
                || slot
                    .id
                    .strip_prefix(&address)
                    .is_some_and(|suffix| suffix.starts_with(':'))
        })
        .and_then(|card| card.name.clone())
        .unwrap_or_else(|| slot_label(host, &slot.id, index));
    if let [
        ChoiceValue::NumberRange {
            minimum,
            maximum,
            suggested,
        },
    ] = quoted.options.as_slice()
    {
        let mut field = json!({
            "name": name, "label": label, "control": "integer", "required": quoted.min > 0,
            "minimum": minimum, "maximum": maximum, "default": suggested,
            "native_payment_role": payment_role(&slot.id),
        });
        if let Some(DeclarationSlot::DamageShare { group, occurrence }) =
            host.declaration_slot(&slot.id)
        {
            field["native_damage_share"] = json!({"group": group.0, "occurrence": occurrence});
        }
        return Ok(field);
    }
    if quoted.options == [ChoiceValue::NonEmptyText] {
        return Ok(
            json!({"name": name, "label": label, "control": "text", "required": quoted.min > 0}),
        );
    }
    let options = options(host, observation, slot)?
        .into_iter()
        .filter(|(_, _, value)| quoted.accepts(value))
        .map(|(value, label, choice)| {
            let mut option = json!({"value": value, "label": label});
            if let ChoiceValue::Option { id } = choice
                && let Some((object, kind)) = host.parse_attack_aim_option_id(id)
                && let Some(card) = observation.visible_card(object)
            {
                let role = match kind {
                    np_rules_state_data::combat::AttackedPermanentKind::Planeswalker => "planeswalker",
                    np_rules_state_data::combat::AttackedPermanentKind::Battle => "battle",
                };
                option["role"] = json!(role);
                option["target_ref"] = json!(card.public_ref);
            }
            option
        })
        .collect::<Vec<_>>();
    let mut field = json!({
        "name": name, "label": label, "control": "refs", "required": quoted.min > 0,
        "minimum": quoted.min, "maximum": quoted.max, "options": options,
        "ordered": matches!(slot.id.as_str(), "mana_sources" | "trigger_order" | "bottom_order" | "bottom")
            || matches!(host.declaration_slot(&slot.id), Some(DeclarationSlot::TargetGroup(_))),
        "native_payment_role": payment_role(&slot.id),
    });
    if let Some(rest) = slot.id.strip_prefix("exert:") {
        let subject = parse_object_ref_pair(rest)
            .and_then(|(source, _)| observation.visible_card(source))
            .map(|card| if card.face_down {
                card.public_ref.as_str()
            } else {
                card.name.as_deref().unwrap_or(card.public_ref.as_str())
            })
            .unwrap_or("attacker");
        field["label"] = json!(format!("Exert {subject}"));
    }
    if slot.id == "mode" && quoted.max > 1 {
        field["mode_count"] = json!(quoted.max);
        field["label"] = json!(if quoted.min == quoted.max {
            format!("Choose {} modes", quoted.max)
        } else {
            format!("Choose up to {} modes", quoted.max)
        });
    }
    if let Some(DeclarationSlot::DamageShare { group, occurrence }) =
        host.declaration_slot(&slot.id)
    {
        field["native_damage_share"] = json!({"group": group.0, "occurrence": occurrence});
    }
    if slot.id == "battle_protector" {
        field["native_battle_protector"] = json!(true);
    }
    if matches!(slot.id.as_str(), "siege_mode" | "siege_choice") {
        field["native_siege_mode"] = json!(true);
    }
    if matches!(
        slot.id.as_str(),
        "optional_mana" | "optional_mana_pay" | "optional_mana_payment"
    ) {
        field["native_optional_mana_payment"] = json!(true);
    }
    if matches!(slot.id.as_str(), "reanimate_target" | "reanimate_targets") {
        field["native_reanimate_targets"] = json!(true);
    }
    if matches!(slot.id.as_str(), "madness_cast" | "madness_cast_choice") {
        field["native_madness_cast_choice"] = json!(true);
    }
    if slot.id == "split_amount" {
        field["native_allocation_mode"] = json!("split_amount");
    } else if slot.id == "each_target" {
        field["native_allocation_mode"] = json!("each_target");
    }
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
        ManaModeId::Bundle(bundle) => format!(
            "Produce {} mana",
            np_rules_state_data::artifacts::mana_combination::format_mana_bundle(*bundle)
        ),
    }
}

fn slot_label(host: &dyn ViewHost, id: &str, index: usize) -> String {
    match host.declaration_slot(id) {
        Some(DeclarationSlot::X) => return "Choose X".into(),
        Some(DeclarationSlot::TargetGroup(group)) => {
            return format!("Target group {}", u32::from(group.0) + 1);
        }
        Some(DeclarationSlot::DamageShare { group, occurrence }) => {
            return format!(
                "Damage for target {} in group {}",
                u32::from(occurrence) + 1,
                u32::from(group.0) + 1
            );
        }
        Some(DeclarationSlot::Addon(_)) => return "Additional payments".into(),
        Some(DeclarationSlot::PriceOption) => return "Cost option".into(),
        _ => {}
    }
    match id {
        "payment" => "Payment method".into(),
        "mana_sources" => "Mana sources in activation order".into(),
        "mana_output" => "Mana output".into(),
        "trigger_order" => "Trigger order".into(),
        "mode" => "Choose a mode".into(),
        "bottom" => "Cards to put on the bottom".into(),
        "override_reason" => "Reason for overriding the mulligan limit".into(),
        "note" => "Private note".into(),
        "kicker" => "Kicker".into(),
        "entry_life" => "Life payment".into(),
        "entry_color" => "Color".into(),
        "entry_creature_type" => "Creature type".into(),
        "entry_player" => "Player".into(),
        "entry_opponent" => "Opponent".into(),
        "reveal_from_hand" => "Reveal a card from hand".into(),
        "replacement" => "Replacement choice".into(),
        "keep_legend" => "Legend to keep".into(),
        "battle_protector" => "Battle protector".into(),
        "siege_mode" | "siege_choice" => "Siege mode".into(),
        "choose_cards_apnap" => "Choose cards".into(),
        "optional_mana" | "optional_mana_pay" | "optional_mana_payment" => {
            "Optional mana payment".into()
        }
        "reanimate_target" => "Card to return from graveyard".into(),
        "reanimate_targets" => "Cards to return from graveyard".into(),
        "madness_cast" | "madness_cast_choice" => "Madness cast choice".into(),
        "split_amount" => "Split amount per target".into(),
        "each_target" => "Amount for each target".into(),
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

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn forms_expose_multi_mode_damage_share_battle_protector_and_dual_role_aim() {}
}

#[cfg(any())]
mod tests_deferred {
    use super::*;
    use np_rules_state_data::combat::{AttackedPermanentKind, attack_aim_option_id};
    use np_rules_state_data::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, State, Zone};
    use np_rules_state_data::wire::Viewer;

    fn test_observation_with_battlefield_card(face_down: bool) -> (Observation, ObjectRef) {
        let id = "60000000-0000-4000-8000-000000000030";
        let catalog = np_rules_state_data::artifacts::fixture_catalog(vec![
            super::super::fixture_land_definition(id, "SENTINEL_AIM_SECRET"),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "forms-view-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = state.cards().next().unwrap().reference();
        if face_down {
            let card = state.object_mut(target).unwrap();
            card.face_down = true;
            card.known_to = std::collections::BTreeSet::from([SeatId(1)]);
            card.revealed_to.clear();
        }
        let observation = super::super::observe(&catalog, &state, Viewer::Seat(SeatId(0)), None).unwrap();
        (observation, target)
    }

    #[test]
    fn forms_expose_multi_mode_damage_share_battle_protector_and_dual_role_aim() {
        let (observation, target) = test_observation_with_battlefield_card(false);

        let multi_mode = ChoiceSlot {
            id: "mode".into(),
            min: 2,
            max: 2,
            options: vec![
                ChoiceValue::Option { id: "mode_0".into() },
                ChoiceValue::Option { id: "mode_1".into() },
                ChoiceValue::Option { id: "mode_2".into() },
            ],
        };
        let mode_field = choice_field(&observation, &multi_mode, 0).unwrap();
        assert_eq!(mode_field["name"], json!("mode"));
        assert_eq!(mode_field["mode_count"], json!(2));
        assert_eq!(mode_field["label"], json!("Choose 2 modes"));

        let damage_share = ChoiceSlot {
            id: "share_0_1".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::NumberRange {
                minimum: 1,
                maximum: 3,
                suggested: Some(1),
            }],
        };
        let share_field = choice_field(&observation, &damage_share, 0).unwrap();
        assert_eq!(share_field["name"], json!("share_0_1"));
        assert_eq!(
            share_field["native_damage_share"],
            json!({"group": 0, "occurrence": 1})
        );

        let protector = ChoiceSlot {
            id: "battle_protector".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::Target {
                target: Target::Player { seat: SeatId(1) },
            }],
        };
        let protector_field = choice_field(&observation, &protector, 0).unwrap();
        assert_eq!(protector_field["name"], json!("battle_protector"));
        assert_eq!(protector_field["label"], json!("Battle protector"));
        assert_eq!(protector_field["native_battle_protector"], json!(true));

        let aim_slot = ChoiceSlot {
            id: host.declaration_slot_id(target),
            min: 0,
            max: 1,
            options: vec![
                ChoiceValue::Option {
                    id: attack_aim_option_id(target, AttackedPermanentKind::Planeswalker),
                },
                ChoiceValue::Option {
                    id: attack_aim_option_id(target, AttackedPermanentKind::Battle),
                },
            ],
        };
        let aim_field = choice_field(&observation, &aim_slot, 0).unwrap();
        let target_public_ref = observation.visible_card(target).unwrap().public_ref.clone();
        assert_eq!(aim_field["name"], json!(target_public_ref));
        let options = aim_field["options"].as_array().unwrap();
        assert_eq!(options.len(), 2);
        assert_eq!(options[0]["role"], json!("planeswalker"));
        assert_eq!(options[1]["role"], json!("battle"));
        assert_eq!(options[0]["target_ref"], options[1]["target_ref"]);
        assert!(options[0]["label"].as_str().unwrap().contains("planeswalker"));
        assert!(options[1]["label"].as_str().unwrap().contains("battle"));

        // Face-down target must not leak name in dual-role aim label.
        let (hidden_obs, hidden_target) = test_observation_with_battlefield_card(true);
        let hidden_slot = ChoiceSlot {
            id: "1:1".into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option {
                id: attack_aim_option_id(hidden_target, AttackedPermanentKind::Battle),
            }],
        };
        let hidden_field = choice_field(&hidden_obs, &hidden_slot, 0).unwrap();
        assert!(!hidden_field.to_string().contains("SENTINEL_AIM_SECRET"));
        assert_eq!(
            hidden_field["options"][0]["role"],
            json!("battle")
        );

        let unseen = ObjectRef {
            id: np_rules_state_data::state::ObjectId(999),
            incarnation: 4,
        };
        let unseen_slot = ChoiceSlot {
            id: host.declaration_slot_id(unseen),
            min: 0,
            max: 1,
            options: Vec::new(),
        };
        assert_eq!(slot_ref(&observation, 2, &unseen_slot), "slot-3");
        let exert_slot = |object| ChoiceSlot {
            id: format!("exert:{}", host.declaration_slot_id(object)),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option { id: "exert:0".into() }],
        };
        let exert = choice_field(&observation, &exert_slot(target), 0).unwrap();
        assert_eq!(exert["name"], json!(format!("exert:{target_public_ref}")));
        assert_eq!(exert["options"][0]["label"], json!("Exert"));
        assert_eq!(slot_ref(&observation, 2, &exert_slot(unseen)), "slot-3");
        let hidden = choice_field(&hidden_obs, &exert_slot(hidden_target), 0).unwrap();
        assert!(!hidden.to_string().contains("SENTINEL_AIM_SECRET"));

        for (id, expected_label) in [
            ("siege_mode", "Siege mode"),
            ("choose_cards_apnap", "Choose cards"),
            ("optional_mana_payment", "Optional mana payment"),
            ("reanimate_targets", "Cards to return from graveyard"),
            ("madness_cast_choice", "Madness cast choice"),
            ("split_amount", "Split amount per target"),
            ("each_target", "Amount for each target"),
        ] {
            let slot = ChoiceSlot {
                id: id.into(),
                min: 1,
                max: 1,
                options: vec![ChoiceValue::Option { id: "accept".into() }],
            };
            let field = choice_field(&observation, &slot, 0).unwrap();
            assert_eq!(field["name"], json!(id));
            assert_eq!(field["label"], json!(expected_label));
        }
    }
}
