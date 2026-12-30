//! Present issued native offers without exposing physical identity.

use super::Observation;
use super::browser::label;
use super::forms::{choice_field, options, quote_dependencies};
use super::library::{LibraryChoice, unscoped_candidate};
use crate::game::events::ZoneChoiceKind;
use crate::game::scheduler::{OpeningDecisionKind, Step};
use crate::game::state::ObjectRef;
use crate::game::wire::{Action, ChoiceValue, Decision, DecisionKind, Error, ErrorCode};
use serde_json::{Value, json};
pub(super) fn project_decision(
    observation: &Observation,
    decision: &Decision,
) -> Result<Value, Error> {
    let mut actions = Vec::with_capacity(decision.offers.len());
    let mut allow = Vec::new();
    let mut context = json!({});
    let mut private_kind = None;
    let bottom = observation
        .opening_decision
        .filter(|opening| opening.kind == OpeningDecisionKind::Bottom);
    if let Some(opening) = observation.opening_decision {
        context["round"] = json!(opening.round);
        if bottom.is_some() {
            context["count"] = json!(opening.penalty);
        }
    }
    if decision.kind == DecisionKind::Priority && observation.manual_active_main {
        context["manual_main_priority"] = json!(true);
    }
    for offer in &decision.offers {
        let trigger_order = offer.choices.iter().find(|slot| slot.id == "trigger_order");
        let (action, caption, source) = if bottom.is_some() && offer.action == Action::Choose {
            ("bottom", "Put on the bottom", None)
        } else if trigger_order.is_some() {
            ("order", "Order triggers", None)
        } else {
            presentation(&offer.action)
        };
        if !allow.contains(&action) {
            allow.push(action);
        }
        let mut row = json!({"id": offer.id.0.to_string(), "action": action, "label": caption, "native_action": true});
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
        if offer.action == Action::Pass {
            for slot in &offer.choices {
                let ids = slot
                    .options
                    .iter()
                    .filter_map(|value| match value {
                        ChoiceValue::Option { id } => Some(id),
                        _ => None,
                    })
                    .collect::<Vec<_>>();
                match slot.id.as_str() {
                    "yield" => context["yield_modes"] = json!(ids),
                    "ignored_activation_ids" => row["native_waivable_activations"] = json!(ids),
                    "pass_turn_sequence" => {
                        if let Some(turn) = ids.first().and_then(|id| id.parse::<u64>().ok()) {
                            row["native_pass_turn_sequence"] = json!(turn);
                        }
                    }
                    key if crate::game::scheduler::YIELD_LIMIT_SLOTS.contains(&key) => {
                        let constraint = match slot.options.as_slice() {
                            [ChoiceValue::WideNumberRange { minimum, maximum, suggested }] => {
                                json!({"minimum": minimum.to_string(), "maximum": maximum.to_string(),
                                    "suggested": suggested.map(|turn| turn.to_string())})
                            }
                            [ChoiceValue::NonEmptyText] => json!({"control": "text"}),
                            _ => json!({"options": ids}),
                        };
                        context["yield_lifetime"][key] = constraint;
                    }
                    _ => {}
                }
            }
        } else if let Some(advice) = observation.library_advice()
            && let Some(choice) = LibraryChoice::for_offer(decision.id, offer, advice)?
        {
            let artwork_seat = label(observation, decision.actor).ok_or_else(unscoped_candidate)?;
            let (form, private_context) = choice.project(artwork_seat)?;
            private_kind = Some(choice.decision_kind());
            context = private_context;
            row["form"] = form;
        } else if let Some(advice) = observation.private_selection_advice()
            && let Some(choice) = LibraryChoice::for_private_selection(decision.id, offer, advice)?
        {
            let artwork_seat = label(observation, advice.owner).ok_or_else(unscoped_candidate)?;
            let (form, private_context) = choice.project(artwork_seat)?;
            private_kind = Some(choice.decision_kind());
            context = private_context;
            row["form"] = form;
        } else if !offer.choices.is_empty() {
            let mut fields = offer
                .choices
                .iter()
                .enumerate()
                .map(|(index, slot)| choice_field(observation, slot, index))
                .collect::<Result<Vec<Value>, Error>>()?;
            if let Some(entry) = observation
                .entry_advice()
                .filter(|entry| entry.offer == offer.id)
            {
                private_kind = Some("semantic.choice");
                let title = match entry.kind {
                    ZoneChoiceKind::EntryPayLife { .. } => "Choose how the permanent enters",
                    ZoneChoiceKind::EntryColor { .. } => "Choose a color",
                    ZoneChoiceKind::CommanderDestination => "Choose a destination",
                };
                context["presentation"] = json!({"title": title});
                if let Some(card) = entry
                    .visible_source
                    .and_then(|source| observation.visible_card(source))
                {
                    context["presentation"]["source"] = json!(card.public_ref);
                }
                row["label"] = json!(title);
            }
            if let Some(slot) = trigger_order {
                let choices = options(observation, slot)?;
                let field = fields.iter_mut().find(|field| field["name"] == "triggers");
                if let Some(field) = field {
                    let (previews, triggers) = trigger_context(observation, &choices, field);
                    if let Some(equivalent) =
                        observation.equivalent_trigger_order().and_then(|values| {
                            values
                                .iter()
                                .map(|value| {
                                    choices
                                        .iter()
                                        .find(|(_, _, choice)| *choice == value)
                                        .map(|(key, _, _)| key.clone())
                                })
                                .collect::<Option<Vec<_>>>()
                        })
                        && equivalent.len() == choices.len()
                        && previews.len() == choices.len()
                    {
                        context["equivalent_order"] = json!(equivalent);
                        field["default"] = json!(equivalent);
                    }
                    context["preview_cards"] = json!(previews);
                    context["triggers"] = json!(triggers);
                }
            }
            row["form"] = json!({"v": 1, "submit_label": caption, "fields": fields});
        }
        let staged = observation.catalog_schema >= 6
            && (matches!(offer.action, Action::ChooseTriggerTargets { .. })
                || matches!(offer.action, Action::Cast { .. } | Action::Activate { .. })
                    && crate::game::actions::requires_declaration_quote(offer));
        if staged || offer.choices.iter().any(|slot| slot.id == "payment") {
            row["native_payment_quote"] = json!(true);
        }
        if staged {
            row["native_quote_dependencies"] = quote_dependencies(offer)?;
        }
        actions.push(row);
    }
    let kind = if bottom.is_some() {
        "mulligan.bottom"
    } else if let Some(kind) = private_kind {
        kind
    } else if decision.kind == DecisionKind::Priority {
        "priority"
    } else if allow.contains(&"order") {
        "trigger.order"
    } else if observation.turn.step == Step::Opening && allow.contains(&"keep") {
        "mulligan.declare"
    } else {
        "native.choice"
    };
    Ok(json!({
        "id": decision.id.0.to_string(), "kind": kind, "actor": label(observation, decision.actor),
        "role": observation.decision_role, "allow": allow, "legal_actions": actions,
        "sim": u8::from(observation.opening_decision.is_some_and(|opening| opening.simultaneous)),
        "ctx": context,
    }))
}

fn trigger_context(
    observation: &Observation,
    choices: &[(String, String, &crate::game::wire::ChoiceValue)],
    field: &mut Value,
) -> (Vec<Value>, Vec<Value>) {
    let mut previews = Vec::new();
    let mut triggers = Vec::new();
    if let Some(options) = field["options"].as_array_mut() {
        for ((alias, generic, choice), option) in choices.iter().zip(options) {
            let source = observation
                .trigger_order_previews
                .iter()
                .find(|(value, _)| value == *choice)
                .and_then(|(_, reference)| observation.visible_card(*reference));
            let label = if let Some(card) = source
                && let (Some(definition), Some(name)) = (&card.definition, &card.name)
                && let Some(artwork_seat) = label(observation, card.owner)
            {
                previews.push(json!({"id": alias, "cid": definition.chars().take(8).collect::<String>(), "n": name, "artwork_seat": artwork_seat}));
                format!("{name} trigger")
            } else {
                generic.clone()
            };
            triggers.push(json!({"id": alias, "label": label}));
            option["label"] = json!(label);
        }
    }
    (previews, triggers)
}

fn presentation(action: &Action) -> (&'static str, &'static str, Option<ObjectRef>) {
    match action {
        Action::Pass => ("pass", "Pass priority", None),
        Action::Keep => ("keep", "Keep hand", None),
        Action::Mulligan => ("mulligan", "Mulligan", None),
        Action::Concede => ("concede", "Concede", None),
        Action::UndoMana { source } => ("undo_mana", "Undo mana from", Some(*source)),
        Action::PlayLand { source } => ("play_land", "Play", Some(*source)),
        Action::Cast { source, .. } => ("cast", "Cast", Some(*source)),
        Action::Activate { source, .. } => ("activate", "Activate", Some(*source)),
        Action::DeclareAttackers => ("attack", "Declare attackers", None),
        Action::DeclareBlockers => ("block", "Declare blockers", None),
        Action::AssignCombatDamage => ("assign_damage", "Assign combat damage", None),
        Action::CommanderZone { source } => ("choose", "Choose destination for", Some(*source)),
        Action::ChooseTriggerTargets { .. } => ("choose", "Choose trigger targets", None),
        Action::Choose => ("choose", "Choose", None),
    }
}
